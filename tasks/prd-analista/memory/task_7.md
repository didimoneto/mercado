# Memoria da Tarefa: task_7.md

## Snapshot do Objetivo
Fechar a Rodada do analista com o `relatorio.md` (Métrica-alvo, motor, Estratégias de referência no mesmo Split,
validade, uso, convicção, top erros, contaminação), estender a visão do revisor com as Decisões por Split (RF-25) e
refazer o backtest a partir das Decisões gravadas sem o LLM (`mercado rodada rodar --reusar-decisoes <id>`).

## Decisoes Importantes
- **Três módulos** (o primeiro rascunho tinha 840 linhas): `rodada/relatorio.py` (`DadosRelatorio`, `montar`,
  `relatorio_md`, `gerar_relatorio`, `por_conviccao`), `rodada/decisoes.py` (`decisoes_gravadas`, `validade`,
  `falhas_e_erros`, `codigos_das_decisoes`, `agregados` → `AgregadosDecisoes`, `referencia_do_snapshot`,
  `exportar_ao_revisor`) e `rodada/referencias.py` (`medir_referencias`, `referencias_da_rodada`, `Referencias` em
  `runs/<id>/referencias.json`). Tudo lido do disco por `chamar.ler_registro` e o novo `chamar.ler_tentativas`
  (`FalhaTentativa`: só número/falha/erro/erros_validacao, `extra="ignore"`).
- **Referências**: `config.json` das Rodadas do motor não diz a estratégia, então não dá para achar as já rodadas em
  `runs/backtest/`; o relatório roda as cinco (`backtest.referencia.rodar_referencia`, aleatória com
  `SEMENTES_ALEATORIA = 5`) com `runs=amb.runs_backtest` e guarda o resumo; reaproveita o `referencias.json` próprio
  ou o do par quando `Referencias.serve_para(config, sementes)` (Split, início, fim, `carga_id`, `incluir_teste`,
  sementes). Falha de uma estratégia → `Referencias.erros` (tupla `_ERROS_REFERENCIA`). Só na Rodada concluída.
- **Revisor**: em `backtest/revisor/` (a visão do motor), via `revisor.gravar_decisoes_revisor(dir_backtest, split,
  decisoes: [DecisaoParaRevisor(d, registro, snapshot_ref)], agregados)` — `backtest/` não importa `rodada`/`chamar`:
  recebe pastas e nomes; `VISIBILIDADE_DECISOES` (Treino: `decisao.json`, `decisao.md`, `notas_lidas.json`;
  Validação/Teste: nada) + `AGREGADOS_VISIVEIS` (Treino e Validação: `decisoes.json`). Teste não tem `revisor/`.
  Nomes do registro viraram constantes em `chamar` (`ARQUIVO_DECISAO`, `ARQUIVO_DECISAO_MD`, `ARQUIVO_NOTAS_LIDAS`,
  `PASTA_TENTATIVAS`); um teste confere que a lista do revisor usa esses nomes.
- **Orquestrador**: em `executar`, depois de `rodar_decisor_e_gravar`, `exportar_ao_revisor(diretorio, config,
  gravada.diretorio)` **antes** de gravar `concluida`; no fim de toda execução (concluída, `_Parada`, divergência)
  `gravar_relatorio(diretorio, amb)` (erro de leitura → linha no `rodada.log`, não muda o desfecho);
  `DesfechoRodada.relatorio`. `o.relatorio(id, amb, refazer_referencias=)` regenera dentro da trava (CLI
  `mercado rodada relatorio <id>`). `retomar` de concluída continua sem escrever nada.
- **Par**: `rodar_par`, com as duas concluídas, regenera o relatório da nomeada na trava dela (`RodadaEmUso` → log);
  num `retomar` à parte da anonimizada, a nomeada só mostra a contaminação depois de `mercado rodada relatorio`.
- **Reuso** (`rodada/reuso.py`, `reusar_decisoes(id, runs=, versoes=, runs_backtest=, cfg_dados=, destino=)`): não
  cria Rodada nova (o handoff da Tarefa 5 sugeria `_Execucao` com tudo decidido, mas isso exigiria Vault conferido e
  gravaria `conta/`/`estado.json`); decisor próprio que devolve o `ordens.jsonl` gravado por Data (o mesmo que a
  Rodada relê), na trava da Rodada; exige `concluida`, Versão congelada intacta, mesma base/pregões/Datas; grava em
  `runs/<id>/reuso/` (ou `destino`) + `exportar_ao_revisor` e compara `hashes_dos_artefatos` (`DesfechoReuso.identico`,
  `diferentes`, `so_no_original`, `so_no_reuso`). `.gitignore`: `/runs/v[0-9][0-9][0-9]-*/reuso/`.
- **CLI**: `--versao`/`--split` agora opcionais (exigidos sem `--reusar-decisoes`, saída 2); `--reusar-decisoes` não
  combina com as opções da Rodada nem `--destino` sem ele (2). `runs_backtest` da CLI = `<--runs>/backtest`
  (`_runs_backtest`; o padrão continua `runs/backtest/`) — antes as Rodadas da CLI liam a sanidade do `runs/backtest`
  do projeto; com as referências gravando lá, os testes da CLI sujariam o repositório.
- Resumo da CLI de uma concluída: depois de `artefatos:`, `referências no mesmo Split (Sharpe sobre o CDI): ...` e
  `relatório: <caminho>` (a ordem das linhas do teste do par foi mantida).

## Aprendizados
- Context7 indisponível (sessão autônoma): APIs de polars/pydantic conferidas por execução.
- Na base sintética as cinco referências (aleatória com 3 sementes) levam ~3 s no Treino: toda Rodada concluída dos
  testes ficou ~3–4 s mais lenta.
- O motivo de pausa do Claude falso tem `|` ("usage limit reached|1760000000"): célula de tabela markdown sempre por
  `snapshot.formato.texto` (troca `|` por `/`).
- O motor não loga nada da Decisão no `motor.log` (logger `mercado.backtest`), por isso o backtest do reuso sai byte a
  byte igual (inclusive `motor.log`, `dashboard.html` e `revisor/`).

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/rodada/{relatorio,decisoes,referencias,reuso}.py`;
  `tests/unit/backtest/test_visao_revisor_decisoes.py`, `tests/unit/rodada/test_rodada_relatorio_partes.py`,
  `tests/integracao/rodada/test_rodada_relatorio_reuso.py`.
- Modificados: `src/mercado/backtest/relatorio/revisor.py` (`gravar_decisoes_revisor`, `DecisaoParaRevisor`,
  `VISIBILIDADE_DECISOES`), `src/mercado/analista/chamar.py` (constantes de nomes, `FalhaTentativa`,
  `ler_tentativas`), `src/mercado/rodada/registro.py` (`registros` público), `src/mercado/rodada/orquestrador.py`
  (exportação, `gravar_relatorio`, `relatorio`, `DesfechoRodada.relatorio`), `src/mercado/rodada/par.py`,
  `src/mercado/cli_rodada.py`, `.gitignore`, `tasks/prd-analista/techspec.md` (desvio da Tarefa 7);
  testes: `tests/integracao/rodada/test_rodada_{cli,par_completo}.py`.

## Erros e Correcoes
- Tabela da Situação quebrada pelo `|` do motivo → `f.texto`.
- A linha nova das referências entre "Sharpe" e "artefatos" quebraria o teste do par na CLI (índices de linha): foi
  para depois de "artefatos".

## Pronto para Proxima Execucao
- Tarefa 8 (v001 e Rodadas da linha de base): ao concluir, cada Rodada já sai com `relatorio.md`, `referencias.json`
  e `backtest/revisor/` (Treino com as Decisões); a Métrica-alvo da v001 na Validação está no `estado.json` e no
  relatório. Contar alguns minutos a mais por Rodada na base real (as nove Rodadas de referência).
- PRD `revisor`: lê `runs/<id>/backtest/revisor/` (`decisoes.json` = `AgregadosDecisoes`; no Treino,
  `decisoes/<D>/{decisao.json,decisao.md,notas_lidas.json,snapshot.json}`); `snapshot.json.arquivo` é relativo à
  pasta da Rodada.

## Follow-up Notes
- `referencias.json` não guarda o código (commit) das Rodadas de referência: um motor mudado continua reaproveitando o
  resumo antigo até `--refazer-referencias` (ou outra base/período).
- As Rodadas de referência são regravadas em `runs/backtest/` a cada medição (mesmo nome pelo hash: só sobrescreve), e
  a sanidade pode marcá-las `suspeita` como qualquer outra.
- O relatório de uma Rodada em andamento só sai pela CLI quando ela não está travada (`relatorio` pega a trava):
  durante a execução, `status` é o caminho.
- Etapa 7 (review) foi pulada nesta execução autônoma por instrução do orquestrador do workflow.

## Review thermo-nuclear da Tarefa 7.0 — correções aplicadas
- **Regra única "Decisão concluída → Ordens"**: `rodada/registro.ordens_da_decisao(registro, status)` (valida →
  `ordens.jsonl` conferido; senão `[]`; `RodadaDivergente(em_decisao=True)` para Ordens ilegíveis ou com
  `data_decisao` ≠ D, agora também na Rodada/retomada). Usada por `_Execucao._decisao`, `_Execucao._decidir` e pelo
  reuso; `orquestrador._ler_ordens` apagado.
- **Base do reuso**: `orquestrador.pregoes_do_split` ficou público e o reuso usa a mesma consulta; `_conferir_base`
  apagado (a comparação `carga_id`/pregões/Datas ficou inline em `reusar_decisoes`, ainda `RodadaRecusada`).
- **Contratos tipados**: `ReferenciaSnapshot` (`snapshot.json`) em `rodada/decisoes.py`; `gravar_decisoes_revisor`
  recebe `pydantic.BaseModel` (snapshot e agregados) e grava com `texto_json(model_dump(mode="json"))` (o JSON
  canônico do projeto, determinístico; `model_dump_json` daria outro formato).
- **Agregados puros**: `AgregadosDecisoes` = `validade`, `taxa_validade`, `falhas` (sem `rodada`, `uso`,
  `tempo_medio_s`; `Validade` perdeu `pausas`, que o relatório lê de `estado.decisoes.pausas`).
  `agregados(decisoes, total)` recebe as Decisões já lidas. O `_comparaveis` do teste do orquestrador não exclui mais
  `revisor/decisoes.json` (continua × retomada idênticos, conferido). Atenção: tirar só uso/tempo não bastava — o
  `rodada` (ids diferentes) e `pausas` (0 × 1) também diferiam.
- **Exportação na Rodada**: `exportar_ao_revisor` converte `RegistroInvalido` em `RodadaDivergente` e é chamada dentro
  do `try` de `executar` (Rodada → `invalida`/`divergencia`, não presa em `rodando`); teste
  `test_registro_fora_do_formato_na_exportacao_deixa_a_rodada_invalida`.
- **Revisor**: `VisaoSplit(motor, decisoes, agregados)` em `VISIBILIDADE` (sumiram `VISIBILIDADE_DECISOES` e
  `AGREGADOS_VISIVEIS`); a parte das Decisões é gravada dentro de `gravacao_atomica(revisor/, copiar_atual=True)`;
  Data repetida → `ValueError`. Para isso `gravacao_atomica`, `trocar_diretorio`, `diretorio_afastado` e
  `recuperar_troca` foram de `backtest/persistencia.py` para `mercado/arquivos.py` (persistencia importa
  `revisor`: ciclo); importadores atualizados (`avanco`, `orquestrador`, dois testes).
- **Fechamento**: `rodada/fechamento.py` com `ERROS_RELATORIO`, `_gerar`, `gravar_relatorio` e `relatorio(id, amb)`
  (o `ler_config` antes da trava ficou, comentado: evita deixar `runs/.<id>.lock` de Rodada inexistente);
  `orquestrador.py` caiu de 879 para 831 linhas. `par.py`, a CLI e os testes usam `fechamento`.
- **Referências**: `sementes_aleatoria()` = `sanidade.sementes_sensibilidade` (5); `ERROS_REFERENCIA` = `SemPregoes`,
  `PregaoAusente`, `BaseNaoApta`, `duckdb.Error`, `OSError` (bugs sobem); `ler_referencias(pasta)` lido uma vez;
  `Referencias.por_estrategia()` / `metrica_alvo_por_estrategia()` + `media()` usados pela CLI e pelo relatório.
- **CLI**: `--tipo` com padrão `amostrada` na assinatura (exclusividade com `--reusar-decisoes` checa
  `tipo != "amostrada"`); `_runs_backtest = runs / persistencia.SUBPASTA_BACKTEST`; o efeito de `--runs` na sanidade
  está no docstring e no help.
- **Relatório fora do Treino** (ADR 0002): erros sem a coluna Exemplo e seção Código sem Datas.
- Pendências novas em `tasks/PENDENCIAS.md` (`[prd-analista #7]`, três itens "Review thermo-nuclear da Tarefa 7.0").

## Correções da 2ª review thermo-nuclear (5 itens minor, todos aplicados)
- **Base única dos modelos**: `rodada.modelos.ModeloRodada` (pública, `extra="forbid"`, `frozen`) substitui as cópias
  de `_Modelo` em `modelos`, `decisoes`, `referencias` e `relatorio`; por extensão, também `contaminacao.LadoDoPar` e
  `Contaminacao` (antes com `ConfigDict` próprio idêntico) — fora da lista da review, mesmo espírito.
- **Ciclo orquestrador ↔ fechamento desfeito**: `Ambiente` foi para `rodada/modelos.py` (que passou a importar
  `TIMEOUT_DECISAO_S`, `RUNS_BACKTEST` e os padrões de `mercado.config`); `fechamento` importa de `modelos` sem
  `TYPE_CHECKING`; `orquestrador` o reexporta em tempo de execução (os testes usam `o.Ambiente`), mas no `src` a CLI
  (`m.Ambiente`) e o `par` importam de `modelos` (o mypy não aceita reexport implícito).
- **Conferência única da base**: `orquestrador.divergencia_da_base(config, carga_id, pregoes, datas) -> str | None`
  (carga, depois pregões, depois Datas); `_conferir_config(gravada, preparo)` chama-a antes do diff geral e o `reuso`
  também. Muda mensagens: na retomada, pregões/Datas diferentes com a mesma carga agora dão "a base mudou desde a
  criação da Rodada (outros pregões no Split <s> | outras Datas de Decisão)" em vez de "a Rodada refeita difere do
  rodada.yaml (pregoes_sha256: ...)"; no reuso, "(carga X ≠ Y)" / "(outros pregões ...)" / "(outras Datas ...)" em
  vez da frase combinada. Exceções iguais (RodadaDivergente na retomada, RodadaRecusada no reuso).
- **Revisor**: `Counter` para as Datas repetidas e `if visao.decisoes:` explícito antes do laço.
- **Rótulo único das referências**: `referencias.semeada(lados)` (alguma Rodada com `semente`) e
  `Referencias.rotulo(nome)` ("aleatoria (média de N sementes)", senão o nome), usados pela CLI e pelas duas linhas da
  tabela do relatório; o relatório decide a linha agregada por `semeada`, não por `nome == "aleatoria"`. A CLI agora
  imprime "aleatoria (média de 5 sementes) 0.12" (antes "(média de 5)", e sem rótulo com 1 semente).
- Testes: `test_rotulo_da_semeada_diz_as_sementes_mesmo_com_uma_so` e
  `test_divergencia_da_base_confere_carga_pregoes_e_datas` em `tests/unit/rodada/test_rodada_relatorio_partes.py`;
  assert da CLI em `tests/integracao/rodada/test_rodada_cli.py` atualizado para "média de 5 sementes".

## Correções da 3ª review thermo-nuclear (5 itens minor, todos aplicados)
- **`Ambiente` em `rodada/ambiente.py`** (item opcional aplicado): `rodada.modelos` voltou a ter só os contratos em
  disco (não importa mais `analista.chamar`, `RUNS_BACKTEST` nem os padrões de `mercado.config` além de
  `RUNS_PADRAO`, usado por `listar_rodadas`). `orquestrador`, `fechamento`, `par` e `cli_rodada` importam
  `from mercado.rodada.ambiente import Ambiente`; o orquestrador não o reexporta mais (o `o.Ambiente` dos testes
  acabou: `tests/fixtures/rodada_analista.py` e o script de subprocesso de `test_rodada_orquestrador.py` importam
  de `rodada.ambiente`). Substitui o registro anterior de "Ambiente foi para `rodada/modelos.py`".
- **Relatório com uma leitura só**: `relatorio.montar(pasta, config, estado, *, runs, referencias)` recebe o
  `rodada.yaml` e o `estado.json` já lidos por `gerar_relatorio` (antes os dois eram lidos de novo e o relatório
  podia misturar dois estados).
- **`DesfechoReuso.so_procedencia`** (`rodada/reuso.py`, com `ARQUIVO_CONFIG_BACKTEST = "config.json"`): a regra
  "só a procedência do código mudou" (único diferente é o `config.json`, mesmos arquivos dos dois lados) saiu da CLI;
  `cli_rodada._reusar` só imprime a mensagem. Teste novo: `tests/unit/rodada/test_rodada_reuso.py` (8 casos).
- **Docstring** de `decisoes.exportar_ao_revisor` sem o nome privado `orquestrador._ler_registro` ("como na retomada
  do orquestrador").
