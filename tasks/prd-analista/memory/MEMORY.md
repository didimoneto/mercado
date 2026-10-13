# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída (2026-10-11): `mercado.snapshot.{tecnicos,conta,formato,gerar,vazamento,isolado}`, base
  sintética `tests/fixtures/base_sintetica/` (com `com_canarios`), CLI `mercado analista snapshot`,
  `vault.materializar.termos_ocultos`. Base real ainda não apta: Snapshots reais só com `--permitir-nao-apta`.
- Tarefa 2.0 concluída (2026-10-11): `snapshot.opcoes` (análise pura), `snapshot.opcoes_md` (render),
  `leitura.ler_opcoes` → `Dados.opcoes`; `opcoes/<OBJETO>.md` para todo objeto de opções do Universo e `## Opções` no
  resumo.
- Tarefa 3.0 concluída (2026-10-12): `mercado.analista.{decisao,regras,conversao,render}`, `schemas/decisao.v1.json`
  (regenerar com `uv run python -m mercado.analista.decisao`).
- Tarefa 4.0 concluída (2026-10-12): `mercado.analista.{versao,workspace,chamar,isolada}`, CLI `mercado analista
  decidir` e `mercado analista versao nova|congelar|listar`; executor do PRD 2 com `--effort`, stream-json,
  `tentativas` e sinal de limite. Nenhuma Versão real existe ainda (v001 = tarefa 8, aprovação do usuário).
- Tarefa 5.0 concluída (2026-10-12): `mercado.rodada.{datas,compactar,orquestrador}`, CLI `mercado rodada
  rodar|retomar|status`, `backtest.rodada.rodar_decisor_e_gravar`. Nenhuma Rodada real rodou (falta v001, base apta,
  Vault real materializando).
- Tarefa 6.0 concluída (2026-10-12): `snapshot.{anonimizar,rotulos}`, `gerar.gerar_snapshot_anonimizado`, scanner do
  anonimizado (`vazamento.ProibidosAnonimizado`), Vault sem Casos (`casos=False`), `analista.conversao.Desanonimizacao`,
  `rodada.contaminacao`, `orquestrador.rodar_par`, CLI `--anonimizado`/`--semente`. Detalhes em `memory/task_6.md`.
- Tarefa 7.0 concluída (2026-10-12): `rodada.{relatorio,decisoes,referencias,reuso}`, `relatorio.md` +
  `referencias.json` no fim de toda execução, Decisões na visão do revisor (`backtest/revisor/`), CLI `mercado rodada
  relatorio <id>` e `mercado rodada rodar --reusar-decisoes <id>`. Detalhes em `memory/task_7.md`.
- Tarefa 8.0 (2026-10-13), parte de código: modelo da v001 como dado de pacote `src/mercado/analista/prompts/v001.md`
  (`prompt.MODELO_V001`, a única fonte do texto), `mercado.analista.prompt` (contrato das seções `ler_secoes`/`montar`
  + `conferir_prompt`, só invariantes do código), `congelar_versao` recusa prompt fora do contrato, CLI `mercado
  analista rascunhar-prompt` (copia o modelo para `prompts/analista/v001-rascunho.md`, sem sobrescrever) e `mercado
  analista conferir-prompt <arquivo>` (0 ok, 2 problemas). **A v001 não existe**:
  aprovação, `versao congelar v001`, calibração e Rodadas da linha de base são pendências do usuário
  (`[prd-analista #8]`). **Métrica-alvo da v001: ainda não medida.** Detalhes em `memory/task_8.md`.

## Decisoes Compartilhadas
- Snapshot: `gerar_snapshot(d, BaseEm(d), ContaView, "1", destino) -> Manifesto` (destino novo ou vazio; gravação
  atômica). Datas > D só as conhecidas em D, listadas em `Manifesto.datas_futuras`; o scanner as recebe em
  `datas_permitidas`. Nada da carga (id, datas da carga) entra no Snapshot.
- `ContaView` é a única forma da Conta chegar ao Snapshot: `conta_view(conta, d, precos_fechamento, cfg, pregoes=,
  teses={id_tese: texto})`; `id_posicao` = `id_tese` (é o id que a Decisão revisa).
- Números no Snapshot com ponto decimal e sem milhar; datas ISO; tokens ≈ chars/3 (orçamento resumo 8000, detalhe 3000).

- Decisão: `v = validar(bruto, ctx, anon)` (porta única em `analista.regras`: schema → `Desanonimizador.desfazer`
  do modo anonimizado → regras de D; `v.decisao` é a Decisão real, `v.ctx` o contexto usado, `v.mensagem()` os erros
  para a nova tentativa) e `ordens = para_ordens(v)` (`analista.conversao`; converte no `v.ctx`, sem revalidar; tudo
  ou nada, `DecisaoInvalida`). `ContextoDecisao` (Conta + Universo + preço/série/prêmio de D + `cfg`) e
  `contexto_do_pregao` ficam em `analista.regras`; na Rodada, `contexto_do_pregao(motor.painel.em(t),
  conta_view(...), cfg)` (o mesmo `CfgBacktest` da Versão; o contexto recusa `ContaView` de outras Regras,
  `RiscoView.das_regras`). As regras usam as funções do motor (`risco`, `risco_opcoes`, `estruturas`) e as ações
  travadas por venda coberta vêm de `Conta.acoes_cobertas` (gravadas em `PosicaoView.acoes_cobertas`): mudar uma
  regra do motor muda a validação junto.
- `id_tese` das novas = `f"{D}-{n}-{ativo}"` (determinístico; leva data e ticker: remapear no anonimizado). Revisões
  usam `id_tese = id_posicao`; o texto da Ordem é a Tese (nova) ou a justificativa (revisão).

- Versão: `carregar_versao(id)` → `VersaoAnalista` (`.cfg()` = Regras do `risco.yaml`, `.arquivo_prompt`,
  `.dados.{modelo,esforco,vault_commit}`, `.congelada`). Rodadas exigem congelada: `conferir_congelada(v)` +
  `conferir_vault_da_versao(v, vault)`. O `ctx` da validação precisa ser montado com `v.cfg()` (`chamar` recusa outro).
- Decisão do analista: `r = chamar.decidir(versao, ws, ctx, registro=<pasta>, rotulo_data=..., repo=...)` →
  `ResultadoDecisao.status` ∈ `valida | sem_novas_posicoes | pausa | violacao` (nunca exceção), `r.ordens` (vazio fora
  de `valida`), `r.uso()`; o registro (`resultado.json` por último, `tentativas/`, `uso.json`, `notas_lidas.json`,
  `decisao.md`, `decisao.json`/`ordens.jsonl` se válida, `log/`) fica fora do `ws/`. Timeout (20 min) não tem nova
  tentativa; limite de uso pausa sem gastar a nova tentativa.
- Workspace: `criar_workspace(ws, copia_de_materializar)` (hardlinks somente leitura, sem `.origem.json`; mesmo
  sistema de arquivos que `runs/vault`) e o Snapshot em `ws.snapshot`; `conferir_workspace` exige só as 3 entradas.
- Rodada (`runs/<id>/`, id `<v>-<split>-<tipo>-<n>`): um `Motor.rodar` do Split com o analista como decisor;
  retomada = refazer do início com as Decisões gravadas (`decisoes/<D>/resultado.json` válido → `ordens.jsonl`),
  analista só a partir da 1ª Data sem Decisão concluída. `conta/` = Conta no último fechamento (formato Paper trading,
  só `estado.json` + `ordens.jsonl`); artefatos do motor em `backtest/`; `estado.json` com contagens/uso/
  `metrica_alvo`. Decisão na Rodada via `analista.isolada.contexto_de_d` (painel próprio: o do motor não pode ser
  lido, `acessos_painel` entra no `metricas.json`). Detalhes em `memory/task_5.md`.

- Modo anonimizado: renderizadores recebem `rot: Rotulos` (padrão `NOMEADOS`, bytes do nomeado inalterados);
  tradução por `MapaAnonimo` de D (`Anonimizador(semente, tickers).mapa(base, dados, conta)`) aplicada aos `Dados` e à
  `ContaView` antes de renderizar. Escala base 100 = fechamento bruto mais recente até D (stop/alvo voltam ×
  referência/100). Códigos `A07`/`O07` (mesmo número), séries `O07-<8hex>`, Teses `T-<8hex>`. O mapa nunca entra no
  `ws/` (`decisoes/<D>/anonimizacao.json`). Decisões gravadas (`decisao.json`, `ordens.jsonl`) são as reais.
- Par completo: `ConfigRodada.par` liga nomeada ↔ anonimizada; a anonimizada espera `pausada` (`causa: agendada`);
  `contaminacao.json` sai quando as duas concluem (Δ = nomeada − anonimizada).

- Relatório/revisor/reuso (Tarefa 7): o revisor lê `runs/<id>/backtest/revisor/` (Treino: `decisoes.json` +
  `decisoes/<D>/{decisao.json,decisao.md,notas_lidas.json,snapshot.json}`; Validação: só `metricas.json` +
  `decisoes.json`; Teste: nada). A Rodada concluída roda as Estratégias de referência em `runs_backtest`
  (`Ambiente.runs_backtest`; na CLI, `<--runs>/backtest`) e o reuso compara `backtest/` com `runs/<id>/reuso/` byte a
  byte. Ler registros de Decisão sempre por `chamar.ler_registro`/`ler_tentativas`.

- Prompt do analista: seções `<!-- secao: <id> -->` + `## título` (ids kebab-case, únicos, estáveis); ler/editar
  só por `analista.prompt.ler_secoes`/`montar` (ida e volta exata). O prompt não traz números das Regras de risco
  (vêm do Snapshot, `carteira.md`), nem tickers/datas (vale nos dois modos). `analista.prompt.conferir_prompt(texto)`
  confere, em toda Versão, só invariantes do código (seções `IDS_V001`, campos e números da Decisão, checklists por
  `Instrumento`, sem ticker/ano/`%`, orçamento): mudou o schema → mudar o prompt. As frases da redação da v001 são
  conferidas só no modelo e nos rascunhos (teste), nunca numa Versão congelada que o revisor reescreveu.
  `versao congelar` exige o contrato das seções (`ler_secoes`), não o conteúdo; o conteúdo de um rascunho se confere
  com `mercado analista conferir-prompt <arquivo>`.

## Aprendizados Compartilhados
- Smoke real com o rascunho da v001 (sonnet/medium, Vault das fixtures, Conta vazia): 2 Decisões válidas na 1ª,
  8,9–13,5 s e US$ 0,06–0,08 cada → estimativa otimista Treino ≈ US$ 14/~40 min, Validação ≈ US$ 5/~15 min.
- Disco a 98%: a suíte inteira só roda em blocos (basetemp próprio apagado por bloco); de uma vez, o basetemp passa
  de 1,6 GB em 6% da suíte.
- **Claude Code 2.1.296 headless** (verificado com chamada real, tarefa 4): `--output-format stream-json` exige
  `--verbose`; eventos `system/init`, `assistant` (`tool_use` com `file_path` absoluto; com `--json-schema` aparece a
  ferramenta `StructuredOutput`), `user/tool_result`, `system/thinking_tokens`, `rate_limit_event` e o `result` final
  (igual ao do `json`, com `structured_output`). Limite do plano: `rate_limit_event.rate_limit_info.status`
  (`allowed`/`allowed_warning` observados; bloqueio `rejected` **inferido**, não visto) + `api_error_status` 429 +
  texto ("usage limit", "You've hit your limit"); fallback: mesmo erro de processo 2× → pausa. O plano estava a 82%
  da janela semanal no smoke de 2026-10-12: Rodadas de ~200 Decisões vão pausar.
- Decisão real de referência (sonnet/low, Snapshot de 2015 com Conta vazia): ~7,5 s e ~US$ 0,055 por Decisão, 3
  turnos (lê só o `resumo.md`). Estimar Rodadas a partir disso é otimista: com a v001 e carteira cheia o custo sobe.
- Base sintética do PRD: `from fixtures import base_sintetica as s` (`s.quadros()`, `s.gravar(dir, tabelas)`,
  `s.com_canarios(quadros, depois_de=D)`, `s.CANARIOS`, `s.PREGOES` = 2011 + brinquedo). Textos/ids de teste não podem
  conter "canario". Canários bons: o Snapshot de D sobre a base com canários é byte a byte igual ao da base limpa.
- Base real: `empresas` (FCA) só desde 2018 → antes disso, sem setor, fundamentos e Eventos no Snapshot.
- Context7 indisponível nas sessões autônomas: APIs conferidas por introspecção.
- `/tmp` pode lotar com `/tmp/pytest-of-<usuário>` (GBs de execuções antigas) e derrubar a captura do Bash: rodar o
  pytest com `--basetemp=<scratchpad>/bt` e apagar no fim. Suíte inteira ~12 min.
- Sem calendário futuro no Snapshot: `config/feriados.yaml` só cobre 2025–2027, então `Calendario` não projeta datas
  históricas. Prazos de opções em pregões vêm de `opcoes_gregas.du_venc` (do pregão do cálculo) menos os pregões até D.
- Base sintética com opções ricas: `s.com_cadeia_ampla(s.quadros())`, `s.D_CADEIA`; o teste de canários roda sobre ela
  (canário de opção `s.CANARIO_SERIE`). Basenames de teste precisam ser únicos entre `unit/` e `integracao/`.

## Riscos Abertos
- O Vault real não materializa (`VazamentoNaCopia`: "drawdown" do Lote em staging `risco-001` citado em notas
  aprovadas): nenhuma Decisão/Rodada com `knowledge/` roda até o Lote ser resolvido (pendência do usuário).
- Scanner trata nomes de notas em staging (`knowledge/_lotes/`) como ocultos em toda D: palavras genéricas (delta,
  gama, theta, vega, rho...) em qualquer texto do Snapshot invalidam a Rodada. O Snapshot evita (Δ Γ Θ ν); pendência
  com o usuário sobre restringir a Casos (PRD RF-26).

## Handoffs
- Tarefa 8 → PRD `revisor`: ver `memory/task_8.md` "Pronto para Proxima Execucao" (ids da v001; `versao congelar`
  já recusa um `prompt.md` fora do contrato das seções, via `ler_secoes`; o conteúdo se confere com
  `mercado analista conferir-prompt <arquivo>`).
- Tarefa 7 → 8: ver `memory/task_7.md` "Pronto para Proxima Execucao" (cada Rodada concluída já sai com relatório,
  referências e visão do revisor; o relatório da nomeada de um par concluído à parte precisa de `mercado rodada
  relatorio`).
- Tarefa 6 → 7/8: ver `memory/task_6.md` "Pronto para Proxima Execucao" (o `relatorio.md` deve incluir o
  `contaminacao.json` do par; nas anonimizadas o Snapshot compactado é o que o analista viu).
- Tarefa 5 → 6/7: ver `memory/task_5.md` "Pronto para Proxima Execucao" (`anonimizado` recusado em `rodar`; id já
  aceita `-anon`; `--reusar-decisoes` = o caminho da retomada com todas as Datas decididas).
- Tarefa 3 → 4/5/6: ver `memory/task_3.md` "Pronto para Proxima Execucao" (mensagem da nova tentativa =
  `Validacao.mensagem()`; gancho `Desanonimizador.desfazer(Decisao)`; validar fora do motor ainda sem construtor de
  contexto a partir do Snapshot/BaseEm).
- Tarefa 2 → 3/4: as séries citáveis na Decisão são as de `opcoes/<OBJ>.md`; locais novos do scanner:
  `resumo.md`/`## Opções` (vencimentos) e `opcoes/<TICKER>.md`/`secoes.DIVIDENDOS_OPCOES` (proventos).
- Tarefa 2 → 6: `OpcoesObjeto`/`Vencimento` já trazem prazo em pregões e moneyness; o anonimizado precisa trocar as
  datas absolutas (vencimentos, data-com/ex, data do fechamento) e os preços/strikes absolutos de `opcoes/<OBJ>.md`.
- Tarefa 1 → 2: opções entram como `opcoes/<objeto>.md` em `snapshot.gerar._renderizar` (+ vencimentos das séries
  mostradas em `_datas_futuras`, mesmo orçamento de 3000 tokens).
- Tarefa 1 → 4/5: scanner da Rodada = `escanear(ws/snapshot, d, notas_ocultas=termos_ocultos(vault, d),
  datas_permitidas=datas_conhecidas_em_d(base, d))` (objetos `DataFutura`; o manifesto não tem mais
  `datas_futuras`); ocorrência → Rodada `invalida`.
- Tarefa 4 → 5: ver `memory/task_4.md` "Pronto para Proxima Execucao" e "Follow-up Notes" (a guarda de `git status`
  quebra quando `runs/<id>/decisoes/` sair do `.gitignore`).
- Tarefa 1 → 6 (feito): `Manifesto.modo` aceita "anonimizado" (com `d` nulo); o scanner do anonimizado recusa
  `datas_permitidas`.
