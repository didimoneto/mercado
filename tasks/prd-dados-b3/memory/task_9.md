# Memoria da Tarefa: task_9.md

## Snapshot do Objetivo
Fechar o PRD: `mercado dados carregar|atualizar` orquestrando todas as fontes, derivados e a qualidade (0/2/1), idempotente
e retomável; carga real completa em `data/`; testes `-m rede` dos pontos a validar.

## Decisoes Importantes
- **`mercado.orquestrador`**: `Etapa(nome, tabelas, executar(ctx) -> Relato)`; `ETAPAS` na ordem cotahist → b3_indices →
  b3_proventos → macro → universo → gregas → cvm_cadastro → cvm_ipe → cvm_demonstracoes (nomes = valores de `--fontes`).
  `rodar_etapas` captura `Exception` por etapa (crítico `etapa_falhou` em `<etapa>/<tabelas>`) e deixa passar
  `KeyboardInterrupt` (CLI sai com 130). `Relato.problemas` = só o que a qualidade não vê: `ano_nao_regravado`
  (`Resumo*.erros`), `fonte_nao_normalizada` (macro), `DiagnosticoProventos.problemas()`, `versao_cvm_ilegivel`.
  Falha de download não vira problema na carga (o check `downloads` lê o manifesto).
- `Contexto.calendario` é preguiçoso e refeito depois do COTAHIST (`recarregar_calendario`).
- Fim de carga = `fechar_com_qualidade` (`executar_qualidade(..., manifesto=armazem.manifesto(), problemas_da_carga=)` +
  `gravar_qualidade`). Testes trocam `orquestrador.ETAPAS` e `orquestrador.gravar_qualidade` por monkeypatch e
  `cli._agora` para fixar o dia.
- **"pregão D ainda não publicado"** (interpretação): D = `pregao_esperado(cal, hoje)` (último pregão até hoje pelo
  calendário de antes da carga); as demais fontes rodam assim mesmo (ETTJ do dia, cópias datadas) e a mensagem sai na
  última linha, sem mudar o código (0 se apta, 2 se não apta). Pendência para o usuário confirmar.
- **atualizar x carregar**: só os derivados mudam. Universo a partir de 1º/jan do último ano gravado
  (`_desde_incremental`); gregas por `derivados.opcoes_gregas.atualizar_gregas` (só pregões depois do último gravado,
  juntados à partição do ano; nada novo = não regrava). Fontes usam sempre `desde` = 2010 (idempotentes pelo armazém).
- Versões da CVM por carga: `cvm.versoes_por_carga` (padrão 40, `CvmConfig`); prioridade = CNPJs que já estiveram no
  Universo (`cnpjs_do_universo`, via `BaseEm.sql` sobre `empresas_versoes` x `universo`).
- m8 (review 4.0): `Armazem.ultimos_ok(fonte, prefixo=)` (QUALIFY no DuckDB) usado por
  `B3ProventosFonte._copias_que_valem` e `conferir_integridade`; índice `downloads_caminho` (uma coluna: o DuckDB 1.5.6
  só usa índice ART com igualdade numa coluna e sem outros filtros; `_ultimo_ok`/`_dono_do_caminho` buscam por caminho
  e filtram url/status em Python). Medido com manifesto sintético de 1 ano (610 mil linhas): `_copias_que_valem
  ("empresas")` 7,7 s → 0,26 s; 1.672 `tem_ok` 15,2 s → 1,1 s.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); DuckDB (índices) conferido por EXPLAIN/experimento.
- Processo lançado em background por esta shell (`setsid nohup ... &`) herda SIGINT ignorado (Python mostra
  `SIG_IGN`): `kill -INT` não interrompe; usar `kill -TERM` (sem limpeza, o manifesto é auto-commit) ou rodar em
  foreground para testar Ctrl+C.
- ENET (rad.cvm.gov.br) tem timeouts intermitentes: um documento que não responde custa ~7 min (6 tentativas × 60 s).
  Minutos depois o mesmo documento baixou em 23 s.
- `-p no:logging` no pytest desliga o `caplog` (11 erros falsos); não usar na suíte.
- O teste antigo `test_subcomandos_vazios_avisam` chamava `carregar` de verdade depois da 9.0 e baixou 1,1 GB num tmp:
  todo teste de CLI de carga precisa trocar `orquestrador.ETAPAS` (feito em `tests/unit/test_cli.py`).
- Base real (10/10/2026): ver `MEMORY.md` (tempos, tamanho) e a seção abaixo.

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/orquestrador.py`, `tests/unit/test_orquestrador.py`, `tests/integracao/test_atualizar.py`,
  `tests/rede/test_pontos_a_validar_rede.py`.
- Alterados: `src/mercado/cli.py` (carregar/atualizar reais, `_agora`, `--no-conferir-yahoo`, saída 130),
  `src/mercado/derivados/opcoes_gregas.py` (`atualizar_gregas`, `ultimo_pregao_com_gregas`), `src/mercado/raw/armazem.py`
  (`ultimos_ok`, índice), `src/mercado/fontes/b3_proventos.py` (`_copias_que_valem`), `src/mercado/config.py` +
  `config/dados.yaml` (`cvm.versoes_por_carga`), testes de cli/config/armazem/gregas, `techspec.md` (componentes e CLI).

## Erros e Correcoes
- Teste de retomada: `indices` difere entre carga interrompida e contínua só no `carga_id` (é o da carga que baixou o
  bruto, por desenho) -> o teste compara bytes das outras tabelas e o conteúdo sem `carga_id` de `indices`.
- mypy: `DataFrame.cast(dict(Schema))` não tipa; `cast(Schema)` sim.

## Pronto para Proxima Execucao
- Rodar `uv run mercado dados atualizar` depois das ~21h45 de cada pregão (o agendamento é do PRD `modo-ao-vivo`).
- A base real continua **não apta** (conferência Yahoo ~90%): causas e opções em PENDENCIAS (#9).

## Follow-up Notes
- Proventos em dinheiro: a consulta `GetListedCashDividends` por `tradingName` volta 0 registros para nomes com "/"
  ("AMBEV S/A" -> 0; "AMBEV S.A." -> 40; "AMBEV" -> 134): KLBN, ABEV, OFSA, CURY; e também MRSA, LTEL, PSVM, LTLA, EQMA têm
  dinheiro no endpoint de eventos mas 0 na consulta. Corrigir na fonte da 4.0 (cuidado: mudar a URL exige mudar o
  `nome` do bruto, pela invariante caminho -> URL única).
- Eventos em ações da B3 incompletos no histórico (bonificações anuais de ITSA4/BBDC4/ITUB4, desdobramentos PRIO3
  2019, SBSP3 2013, WEGE3 2015) e evento falso ITUB 2011 (grupamento 0,01 sem o desdobramento simultâneo): candidato a
  check novo "salto do bruto sem evento / evento sem salto" (CheckPorConsulta) e a fonte complementar.
- ENET: timeout/tentativas por host (rad.cvm.gov.br) para não gastar ~7 min por documento que não responde.
- `[3/9] b3_proventos: 1 baixados` num `atualizar` sem nada novo: `carregar_proventos` chama `baixar_empresas()` sempre e o resumo conta `.ok`; contar `baixado_agora` no resumo de `_proventos` (cosmético, código da 4.0).
- Avisos "gregas de D com o Universo de nenhum mês" saem no stderr dos processos filhos (jan–abr/2010, sem janela).

## Review thermo-nuclear da 9.0 aplicada (10/10/2026)
- Proventos (major): `b3_proventos_brutos.nome_para_consulta` ("S/A" → "SA") aplicado em `item_dinheiro` na URL **e** no
  slug do caminho (`dinheiro/ABEV/AMBEV_SA/...`): a primeira tentativa com "S.A." mantinha o slug `AMBEV_S_A` e o armazém
  recusou ("já pertence a <outra URL>; use `nome` distinto", log `data/logs/carga_task9_review_proventos_falha_caminho.out`).
  Cópias antigas em `AMBEV_S_A` ficam como outra consulta do mesmo emissor (`_ler_emissor` escolhe a mais nova/maior).
  Fixtures reais `tests/fixtures/b3/ABEV_*` + teste com as duas respostas.
- Lista versionada `config/regras/correcoes_proventos.yaml` + `mercado.regras.correcoes` (pydantic, chave repetida
  é erro); `B3ProventosFonte(correcoes=...)` ignora o evento e conta em `DiagnosticoProventos.corrigidos` → informativo
  `provento_corrigido`. Primeiro item: ITUB3/ITUB4 grupamento 31/10/2011 (o bruto não muda).
- Recarga real: `mercado dados carregar --fontes b3_proventos` (carga `20261011T011922Z`, 21 s, 17 baixados, 18.273
  linhas de 836 emissores): Yahoo 90,0% → **91,9%**, ainda não apta; `-m rede` do Yahoo continua falhando. Gregas
  recalculadas em background (`data/logs/carga_task9_review_gregas.out`).
- Gregas (major): `_gravar_gregas(cfg, cal, pregoes_por_ano, *, preservar_resto_do_ano)` sobre `gravar_por_ano` +
  `ResumoGregas.somar`; `carregar_gregas`/`atualizar_gregas` só escolhem os pregões; sem `# type: ignore` nem `or inicio`.
- Orquestrador/CLI (major): `orquestrador.executar_carga(cfg, carga_id, pedido, etapas, *, agora, obter_yahoo,
  progresso) -> FimDaCarga` (abre Http/Armazem, etapas, qualidade, `pregao_nao_publicado`); a CLI só seleciona, trata
  exceções e imprime. `pregao_nao_publicado` só em `atualizar` com a etapa cotahist rodada sem erro, calculado com o
  calendário depois da carga. `ResultadoEtapa.desfecho: Relato | Falha` (`relato`/`erro` derivados). `Contexto` é
  `@dataclass` com `_calendario_ou_none()`. `_cvm_anual -> Callable[[Contexto], Relato]`, `CHECK_VERSAO_CVM_ILEGIVEL`,
  `TRECHO_MAXIMO`/`RESUMO_MAXIMO` (o corte dos exemplos das versões da CVM passou de 120 para 200).
- `carregar --desde` usa `orquestrador.INICIO`; `atualizar` começa em `desde_da_base` (1º/jan do ano do primeiro pregão gravado: as fontes de macro filtram por data exata, e o próprio pregão perderia as séries mensais datadas no dia 1º).
- Techspec: linha do `atualizar` com "(a confirmar, PENDENCIAS #9)" e "a partir do primeiro pregão já gravado".
- Status: `9_task.md` → `blocked` (9.5 desmarcada) e `tasks.md` → `[ ]` até a base ficar apta (decisão do usuário).

## Segunda review thermo-nuclear da 9.0 (7 menores), aplicada em 10/10/2026
- `Pedido` sem `fontes` (estado morto): a CLI calcula `frozenset(fontes)` uma vez, só para `selecionar`; o log de início
  registra os nomes das etapas selecionadas.
- `Contexto.calendario_ou_none()` público. `pregao_nao_publicado` virou `pregao_ausente(pedido, carga, cal: Calendario |
  None) -> PregaoAusente | None`: `cal` None → None; `CalendarioIndisponivel` (hoje num ano sem feriados em
  `config/feriados.yaml`, hoje até 2027) → `log.warning` e None. `executar_carga` calcula isso **antes** de
  `fechar_com_qualidade` (nada pode levantar depois de gravado o estado); saiu o fallback `Calendario([], feriados)`.
  `FimDaCarga.pregao_ausente`.
- "Não publicado" × "não baixado": `ResultadoDownload.status_http` (só em memória, de `ErroHttp.status`; não vai ao
  manifesto) + `raw.http.resposta_definitiva(status)` (4xx fora de 408/429 ou 2xx vazio = a B3 respondeu; None/5xx/408/429
  = sem resposta). A etapa cotahist devolve `RelatoCotahist(Relato)` com `falhas_sem_resposta`; o resumo diz
  "N falhas (M sem resposta da B3)". `PregaoAusente(pregao, falhas_sem_resposta)`: 0 → CLI "pregão D ainda não
  publicado"; >0 → "pregão D não baixado: M download(s) do COTAHIST sem resposta da B3 (...); veja <log>". Código de
  saída inalterado nos dois casos. Conservador: qualquer falha sem resposta no COTAHIST (não só a do pregão esperado)
  vira "não baixado".
- `regras.correcoes`: `SEM_CORRECOES` removido; `_ArquivoCorrecoes.fonte` documentado como metadado (fica: o YAML usa
  `extra="forbid"`). `B3ProventosFonte(correcoes=...)` obrigatório; `orquestrador._proventos` passa
  `carregar_correcoes()` (como `carregar_etfs()` no cotahist); testes passam a lista versionada.
- `Armazem._linhas_do_caminho(relativo)` (comentário do índice ART) usado por `_ultimo_ok` e `_dono_do_caminho`.
- CLI: `_OPCAO_FONTES` compartilhada por `carregar` e `atualizar` (lista `orquestrador.NOMES`).
- `9_task_verification.md`: 9.5 e o critério "Base real apta" desmarcados no checklist principal (apontam para a review
  e PENDENCIAS #9). Novos testes: `test_download_sem_resposta_da_b3_nao_e_pregao_nao_publicado`,
  `test_pregao_ausente_sem_calendario_ou_fora_dos_feriados_nao_levanta`, `test_status_http_que_conta_como_resposta_da_b3`,
  caso `hoje=2099` em `test_executar_carga_*`, `test_relato_do_cotahist_separa_404_de_download_sem_resposta` (COTAHIST
  real com 404 e 503 via HTTP falso), `test_cotahist_sem_resposta_da_b3_avisa_nao_baixado_e_nao_nao_publicado`,
  `test_fontes_tem_a_mesma_ajuda_nos_dois_comandos`.

## Terceira review thermo-nuclear da 9.0 (4 menores), aplicada em 10/10/2026
- `correcoes_proventos.yaml`: `fonte: b3_proventos` (a procedência "conferência manual contra o COTAHIST" foi para o
  comentário do cabeçalho). `_ArquivoCorrecoes.fonte: Literal["b3_proventos"]`: outro valor é recusado
  (`test_lista_de_correcoes_de_outra_fonte_e_recusada`).
- `desde` do `atualizar` com uma fonte só: `Pedido.desde: date | None` (None = início da base); `Contexto.desde`
  (`field(init=False)`, resolvido em `__post_init__` por `desde_do_calendario(self.calendario_ou_none())`, o mesmo
  calendário cacheado que as etapas usam). `desde_da_base(cfg)` saiu (relia feriados e calendário); as etapas usam
  `ctx.desde`. O log "início de ... desde=" passou da CLI para `executar_carga` (registra o desde resolvido; o teste de
  integração `desde=2025-01-01` continua valendo).
- `test_fontes_tem_a_mesma_ajuda_nos_dois_comandos` agora compara o `--help` dos dois comandos (CliRunner, COLUMNS=300)
  em vez da identidade de `_OPCAO_FONTES`.
- `9_task_verification.md`: critério "Base real" cita 91,9% (carga `20261011T011922Z`). PENDENCIAS intocado (append-only).
