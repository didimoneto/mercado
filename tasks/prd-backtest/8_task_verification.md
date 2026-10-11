# Verification Report — Task 8

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado: PRD F9 (RF-35, RF-36), "Experiência do Usuário" e "Restrições" (≤ ~20 MB, offline, aviso)
batem com a techspec (Plotly `include_plotlyjs=True`, `relatorio/{dashboard,comparativo}.py`, `mercado backtest
comparar`, `dashboard.html` nos artefatos, `suspeita` em destaque). Dependência 6 está `completed` ([x] no tasks.md).

## Pre-Change Signal
- git diff --stat baseline: árvore limpa em `c516ab7` (`git status --short` vazio).
- Test baseline (`uv run pytest -q`): 2457 testes, 2452 passing, 5 failing (Vault real, pré-existentes:
  `test_vault_real_materializa` e 4× `test_vault_real_em_cada_data_sem_caso_futuro`).

## Execution Checklist
1. [x] 8.1 Dashboard por Rodada com testes (HTML válido; seções presentes; sem `<script src=http…>`) — `test_dashboard.py`, `test_backtest_dashboard.py`
2. [x] 8.2 Tabela de trades com filtro e paginação — `secao_trades` (busca, motivo, instrumento, situação, ordenação, 50/página); verificada no navegador
3. [x] 8.3 Comparativo com testes — `comparativo.py` + CLI `comparar`; testes de função e CLI
4. [x] 8.4 Verificação manual no navegador de uma Rodada real (registrada em `memory/task_8.md` e `MEMORY.md`)
5. [x] 8.5 Rodar todos os testes
6. [x] Dashboard abre offline com todos os gráficos — Chrome com rede "Offline": 4 gráficos renderizados, só o próprio arquivo requisitado, console limpo
7. [x] Comparativo de 3 Rodadas legível — 3 Rodadas reais (bh, cdi, momentum) conferidas por screenshot; legenda corrigida
8. [x] Testes de unidade: geração de cada seção (curvas, exposição, custos/IR por mês, trades, métricas, suspeita, documento, guarda de referências, tamanho)
9. [x] Testes de integração: dashboard e comparativo a partir de Rodadas do brinquedo (3 Rodadas; números batem com `metricas.json`; reprodutível; suspeita via `marcar_rodadas`)
10. [x] `relatorio/dashboard.py` (Plotly, `include_plotlyjs=True` na primeira figura): aviso, `suspeita` em destaque, métricas por Split, patrimônio vs IBOV e CDI, drawdown, exposição, IR e custos por mês, tabela de trades filtrável e paginada
11. [x] `relatorio/comparativo.py` + `mercado backtest comparar <rodada>…`: métricas lado a lado e curvas sobrepostas
12. [x] Nenhuma requisição externa; tamanho ≤ ~20 MB (Rodada real 5,4 MB; sintética 5.000 pregões + 20.000 trades < 20 MB)

## Etapa 4b — Integridade
- Leitura: o dashboard lê só artefatos já gravados da Rodada (`runs/backtest/<rodada>/*.parquet`, `metricas.json`,
  `config.json`), não dados de mercado; nenhum acesso à base fora de `BaseEm`/`PainelPIT`.
- Revisor: `dashboard.html` nunca entra em `revisor/` (lista de permissões inalterada; teste).
- Sem relógio do sistema nos artefatos: `div_id` fixos, tema explícito; reprodutibilidade byte a byte da Rodada
  (testes existentes, inclusive entre processos) cobre o `dashboard.html`.
- Dados da Tese entram no HTML como JSON (`</` escapado) e no DOM por `textContent`; sem credenciais, sem rede, sem
  ordens reais; regras de mercado intocadas.

## Verification
VERIFICATION REPORT
-------------------
Claim: dashboard por Rodada e comparativo implementados, testados e sem regressão.
Command: uv run pytest -q -p no:cacheprovider
Exit code: 1 (só as 5 falhas pré-existentes do Vault real, iguais ao baseline)
Output summary: 5 failed, 2477 passed, 36 deselected in 567.64s (+25 testes novos, todos passando); `uv run pytest
tests/unit/backtest tests/integracao/backtest`: 642 passed; ruff check/format e mypy (src) limpos.
Verdict: PASS

---

# Verification Report — Task 8 (review thermo-nuclear, correções aplicadas) — 2026-10-11

## Itens da review
1. [x] (major) `sanidade.marcar_rodadas`: o dashboard é refeito sempre que **ele** está para trás, não só quando o
   `metricas.json` mudou. O dashboard leva `<meta name="mercado:suspeita" content="…">` (opção B da review;
   `dashboard.suspeita_no_dashboard`/`dashboard_em_dia`); falha ao montar (`RodadaIlegivel`/`OSError`) vai ao log
   com a Rodada e a marcação segue nas demais. Testes: `test_marcacao_refaz_o_dashboard_que_ficou_para_tras`,
   `test_dashboard_que_falha_nao_impede_a_marcacao_das_outras`.
2. [x] (major) Séries em `backtest.metricas`: `serie_drawdown`, `serie_cdi`, `normalizar_benchmark`,
   `serie_exposicao` → `SerieExposicao`; `drawdown`, `retorno_do_benchmark`, `exposicao_media` e o CDI acumulado
   reescritos sobre elas. Figuras únicas em `relatorio/figuras.py` (`figura_patrimonio(rodadas)`,
   `figura_drawdown(rodadas, limites)`): dashboard passa 1 item + BOVA11, comparativo passa N.
3. [x] (major) JS da tabela de trades em `relatorio/trades.js` (estático, lido por `importlib.resources`);
   `por_pagina` vai em `dados_trades`; teste `test_trades_js_vem_do_pacote`.
4. [x] (minor) CLI usa `pagina.AVISO` (`AVISO_SIMULACAO`) nos 4 lugares.
5. [x] (minor) `pagina.ao_centavo` sobre `regras.custos.CENTAVO` (usado em `fmt_reais` e `_valor_json`; `metricas`
   também importa `CENTAVO`).
6. [x] (minor) Guarda `referencias_externas` dentro de `pagina.documento()`.
7. [x] (minor) `SerieExposicao(por_classe, total)`; teste com classe chamada "total".
8. [x] (minor) `relatorio/artefatos.py` (`DadosRodada` com `versao: str`, `ler_rodada`, `RodadaIlegivel`; sem
   versão → `RodadaIlegivel`). Não foi para `persistencia` porque ela importa o dashboard (ciclo).
9. [x] (minor) Uma linha de limite por limite distinto das Rodadas (`test_drawdown_tem_uma_linha_por_limite_distinto`).
10. [x] (minor) `comparar` resolve primeiro `<runs>/<nome>`; teste com pasta local homônima.

## Verificação no navegador (chrome-devtools, contexto isolado)
- Cópia de `treino-596d0fc6fcb5` em scratchpad, dashboard refeito (5,39 MB, 0,57 s): meta com a suspeita, faixa
  RODADA SUSPEITA, 4 gráficos, tabela 1–50 de 291, página 2, ordenação por P&L, filtro "abertos" → 9; drawdown
  desenhado para baixo (mín −32,17%) com 1 linha de limite. Comparativo de 2 Rodadas: curvas + CDI/IBOV uma vez,
  console limpo.

## Verification
VERIFICATION REPORT
-------------------
Claim: todas as correções da review aplicadas, sem regressão.
Command: uv run pytest -q
Exit code: 1 (só as 5 falhas pré-existentes do Vault real, as mesmas do baseline: `test_vault_real_materializa` e
4× `test_vault_real_em_cada_data_sem_caso_futuro` — `VazamentoNaCopia` por 'drawdown' do Lote `risco-001` em
staging, sem relação com o backtest)
Output summary: 5 failed, 2490 passed, 36 deselected in 528s; `tests/unit/backtest tests/integracao/backtest`:
655 passed; ruff check/format e mypy (src) limpos.
Verdict: PASS

---

# Segunda review thermo-nuclear (2026-10-11) — 6 itens minor

## Itens da review
1. [x] `sanidade.marcar_rodadas`: `dashboard_em_dia` foi para dentro do `try`; o `except` passou a
   `(RodadaIlegivel, ValueError, OSError, pl.exceptions.PolarsError)` (Parquet fora do contrato →
   `ColumnNotFoundError`, `UnicodeDecodeError`). Além disso, `suspeita_no_dashboard` decodifica com
   `errors="replace"`: um dashboard corrompido conta como "para trás" e é **refeito** (em vez de só ir ao log).
   Testes: `test_parquet_fora_do_contrato_nao_impede_a_marcacao_das_outras`,
   `test_dashboard_corrompido_e_refeito_na_marcacao`.
2. [x] `suspeita_no_dashboard` lê só os primeiros 16 KiB (`_BYTES_CABECALHO`) e corta em `</head>`.
3. [x] `pagina.ler_metas(texto) -> dict[str, str]` (HTMLParser, como `referencias_externas`); o dashboard usa ela
   (saiu o `_RE_META_SUSPEITA`). Teste de ida e volta: `test_ler_metas_e_o_inverso_das_metas_do_documento`.
4. [x] `calcular_metricas`: `cdi_acumulado = math.prod(1 + x for x in c) - 1` (sem recalcular `cdi_diario`).
5. [x] `dashboard`: `_ZERO` removido; usa `mercado.backtest.conta.ZERO` (e saíram os `import html`/`re` mortos).
6. [x] Docstring de `marcar_rodadas`: alterada = algum `metricas.json` ou o `dashboard.html` regravado.

## Verification
VERIFICATION REPORT
-------------------
Claim: os 6 itens da segunda review aplicados, sem regressão.
Command: uv run pytest -q
Exit code: 1 (só as 5 falhas pré-existentes do Vault real — `test_vault_real_materializa` e 4×
`test_vault_real_em_cada_data_sem_caso_futuro`, `VazamentoNaCopia` por 'drawdown' do Lote `risco-001` em staging;
pendência `[backtest #1]` já registrada em tasks/PENDENCIAS.md, sem relação com o backtest)
Output summary: 5 failed, 2493 passed, 36 deselected in 522s (3 testes novos); dashboard/sanidade/metricas:
79 passed; ruff check/format e mypy (src) limpos.
Verdict: PASS

---

# Terceira review thermo-nuclear (2026-10-11) — 3 itens minor

## Itens da review
1. [x] `sanidade.marcar_rodadas`: novo `dashboard.precisa_refazer(diretorio, suspeita)` (há `dashboard.html` e ele
   não mostra a `suspeita`), chamado sozinho — saiu o `is_file()` duplicado e o import de `ARQUIVO_DASHBOARD`/
   `dashboard_em_dia` na sanidade. O `except` passou a `(ValueError, OSError, pl.exceptions.PolarsError)`, com
   comentário de que `RodadaIlegivel` e `UnicodeDecodeError` são `ValueError` (saiu o import de `RodadaIlegivel`).
   Teste: asserts de `precisa_refazer` em `test_dashboard_que_falha_nao_impede_a_marcacao_das_outras` (boa/quebrada e sem dashboard).
2. [x] `comparativo.nome_do_comparativo`: `"\n".join(nomes)` (em variável `chave`); hash idêntico.
3. [x] `metricas.drawdown`: docstring documenta o caso pico <= 0 (0, sem pico/vale e sem duração) e teste
   `test_drawdown_com_pico_nao_positivo_e_zero_e_sem_duracao`.

## Verification
VERIFICATION REPORT
-------------------
Claim: os 3 itens da terceira review aplicados, sem regressão.
Command: uv run pytest -q
Exit code: 1 (só as 5 falhas pré-existentes do Vault real — `test_vault_real_materializa` e 4×
`test_vault_real_em_cada_data_sem_caso_futuro`, `VazamentoNaCopia` por 'drawdown' do Lote `risco-001` em staging;
pendência `[backtest #1]` já registrada em tasks/PENDENCIAS.md, sem relação com o backtest)
Output summary: 5 failed, 2494 passed, 36 deselected in 538s (1 teste novo); após o último ajuste de formatação do
comparativo, `tests/unit/backtest tests/integracao/backtest`: 659 passed; ruff check/format e mypy (src) limpos.
Verdict: PASS
