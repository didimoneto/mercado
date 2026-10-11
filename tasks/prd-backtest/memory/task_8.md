# Memoria da Tarefa: task_8.md

## Snapshot do Objetivo
Dashboard HTML interativo autocontido por Rodada (`runs/backtest/<rodada>/dashboard.html`) e o comparativo entre
Rodadas (`mercado backtest comparar <rodada>…`), abrindo offline (RF-35, RF-36).

## Decisoes Importantes
- **Montado só dos artefatos gravados** (`dashboard.ler_rodada(dir)` → `DadosRodada`: `config.json`, `metricas.json`
  via `Metricas.model_validate_json`, Parquets de patrimônio, posições, trades, execuções e IR). Então pode ser
  refeito a qualquer momento (`gerar_dashboard(dir)`). `persistencia.gravar_rodada` chama `gerar_dashboard(temporario)`
  como última escrita antes da visão do revisor; `ARQUIVOS` inclui `dashboard.html` (nunca vai para `revisor/`).
  `dashboard` não importa `persistencia` (que o importa).
- **Suspeita**: `sanidade.marcar_rodadas` refaz o `dashboard.html` da Rodada alterada (se ela já tem um; Rodadas
  sintéticas dos testes e Rodadas gravadas antes da Tarefa 8 não têm).
- **`relatorio/pagina.py`** (módulo novo, na techspec): `documento` (HTML5 + aviso de simulação), `html_da_figura`
  (`div_id` fixo, tema `plotly_white` explícito, legenda horizontal abaixo do título; `include_plotlyjs=True` só na
  primeira figura da página → plotly.js embutido uma vez), `tabela_metricas` (`LINHAS_METRICAS`, uma coluna por
  Split/Rodada, violação de drawdown em `td.viola`), `aviso_suspeita`, formatos pt-BR, `json_em_script` (escapa
  `</`), `referencias_externas` (HTMLParser: `src`/`href`/... para http/https/`//`) usada como guarda em
  `montar_dashboard`/`montar_comparativo` (RuntimeError).
- Curvas (`dashboard.curvas`) seguem `metricas`: carteira = P/capital; CDI acumulado com `cdi_diario` (sem o 1º
  pregão); IBOV/BOVA11 ÷ primeiro valor conhecido; drawdown ≤ 0. Exposição por classe + total (média = 
  `exposicao_media`). Custos/IR por mês: custos das execuções; IRRF no mês da apuração; DARF no mês do vencimento
  (do `ir.parquet`; os pagamentos efetivos não são persistidos).
- Tabela de trades: JSON (`<script type="application/json" id="trades-dados">`) + JS embutido; busca (Tese/ativo),
  filtros motivo/instrumento/situação, ordenação por coluna, paginação de 50; dados entram por `textContent`.
- Sem amostragem da curva: 5.000 pregões + 20.000 trades ficam bem abaixo de 20 MB (teste); Rodada real de 8 anos
  com 291 trades = 5,4 MB (o plotly.js é ~4,8 MB).
- Comparativo: ≥ 2 Rodadas distintas (`ComparacaoInvalida`), rótulo = `nome (versão da config)`, CDI/IBOV uma vez por
  período distinto, aviso se Splits diferentes. Padrão `<runs>/comparativos/comparativo-<sha12 dos nomes>.html`
  (sem `config.json` → `diretorios_de_rodadas` não o toma por Rodada). CLI: argumento = diretório ou nome em
  `--runs`; `--saida`; 0 gravado, 2 recusado (`RodadaIlegivel`/`ComparacaoInvalida`).
- `plotly>=7.1.0` (7.1.0, plotly.js 4.1.1) em `pyproject.toml`/`uv.lock`; override do mypy `plotly.*`
  (`ignore_missing_imports`).

## Aprendizados
- Context7 indisponível (ToolSearch sem "context7"); API do plotly 7.1 conferida por introspecção
  (`plotly.io.to_html(fig, full_html=False, include_plotlyjs=..., div_id=..., config=..., default_height=...)`).
  Com `div_id` fixo a saída é idêntica entre chamadas (o teste de reprodutibilidade byte a byte de `persistencia`
  agora cobre o `dashboard.html`).
- O plotly.js contém URLs no código: checar "sem requisição externa" pelos atributos das tags, não por `"http" in html`.
- Navegador (chrome-devtools, contexto isolado, rede emulada Offline): só o próprio arquivo é requisitado, console
  limpo; um erro "Unsafe attempt to load URL file://" aparece só quando a página é aberta por `new_page` do MCP
  (o MCP carrega o arquivo duas vezes); por `navigate_page`/reload o console fica limpo e só o arquivo é requisitado.
- Reprodutível entre processos: `gerar_dashboard` com PYTHONHASHSEED 1 e 2 → mesmo sha256 (36fadd95…).
- Dashboard reaberto após as correções: negativos "-R$ 555,53", 4 gráficos com legenda abaixo do título.

## Verificação manual no navegador (8.4) — 2026-10-11
- Rodadas reais (base NÃO apta, `--permitir-nao-apta`, carga 20261011T012826Z, Treino 2012–2019):
  bh_bova11 `treino-3965c6b44d0e`, cdi `treino-1abeb1e75bee`, momentum `treino-596d0fc6fcb5`; comparativo
  `runs/backtest/comparativos/comparativo-341f78b6b0dd.html`.
- Dashboard do momentum offline: 4 gráficos renderizados, faixa RODADA SUSPEITA no topo, métricas, 291 trades;
  filtro motivo=stop → 119 (= `motivos_saida.stop`), página 2 de 3, busca "PETR4" → 2, ordenação por P&L.
- Comparativo das 3 offline: 3 colunas, drawdown > 20% destacado (bh 45,78%, momentum 32,17%), curvas sobrepostas
  com CDI/IBOV; legenda inicialmente cobria o título → corrigido (legenda abaixo do título, margem 120).

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/backtest/relatorio/{pagina,dashboard,comparativo}.py`, `tests/unit/backtest/test_dashboard.py`,
  `tests/integracao/backtest/test_backtest_dashboard.py`.
- Modificados: `src/mercado/backtest/persistencia.py` (ARQUIVOS + geração), `src/mercado/backtest/sanidade.py`
  (`marcar_rodadas` refaz o dashboard), `src/mercado/backtest/relatorio/__init__.py`, `src/mercado/cli.py`
  (`backtest comparar`), `pyproject.toml`/`uv.lock` (plotly + override mypy), `tasks/prd-backtest/techspec.md`.

## Erros e Correcoes
- Negativos na tabela saíam "R$ -555,53" → "-R$ 555,53" (como no Python).
- Legenda horizontal sobre o título das figuras com várias Rodadas → layout comum em `html_da_figura`.

## Pronto para Proxima Execucao
- Tarefa 9 (Paper trading): se o `avancar` gravar uma Rodada/estado com os mesmos Parquets, `gerar_dashboard(dir)`
  serve; ele exige `config.json`, `metricas.json` e os 5 Parquets (`RodadaIlegivel` sem eles).

## Follow-up Notes
- O rótulo do comparativo não mostra a estratégia/Versão do analista (só nome + versão da config: bh e cdi ficam
  com o mesmo "benchmark-1+padrao-3"); um campo de rótulo/estratégia no `config.json` resolveria.
- Rodadas gravadas antes da Tarefa 8 (em `runs/backtest/`) não têm `dashboard.html`; não há comando para gerá-lo
  (bastaria `gerar_dashboard(dir)`; um `mercado backtest dashboard <rodada>` seria trivial).
- "IR por mês" usa o `ir.parquet` (IRRF apurado e DARF no vencimento); pagamentos efetivos/atrasados (`PagamentoIR`)
  e o IR retido no JCP por mês não são persistidos.
- A tabela de trades não exporta CSV.

## Review thermo-nuclear aplicada (2026-10-11)
- `relatorio/artefatos.py`: `DadosRodada(nome, versao: str, metricas, 5 quadros)`, `ler_rodada`, `RodadaIlegivel`
  (saíram do dashboard; `versao` lida uma vez, ausente → `RodadaIlegivel`). Fica em `relatorio` (persistencia importa
  o dashboard: ciclo).
- `metricas`: `serie_drawdown` (≥ 0), `serie_cdi`, `normalizar_benchmark` (valor ≤ 0 conta como ausente),
  `serie_exposicao` → `SerieExposicao(por_classe, total)`; `drawdown`/`retorno_do_benchmark`/`exposicao_media`/CDI
  acumulado sobre elas (testes de `test_metricas` intactos).
- `relatorio/figuras.py`: `Curvas` (drawdown agora ≥ 0, a figura nega), `curvas`, `figura_patrimonio(rodadas,
  titulo, com_bova11)`, `figura_drawdown(rodadas, limites)` (uma hline por limite distinto). Dashboard e
  comparativo usam as mesmas.
- `relatorio/trades.js` estático (`dashboard.script_trades()` via `importlib.resources`); `por_pagina` em
  `dados_trades`.
- `pagina.documento(titulo, corpo, metas=...)` aplica `referencias_externas` (RuntimeError) e põe `<meta>`;
  `pagina.ao_centavo` (CENTAVO de `regras.custos`).
- Dashboard leva `<meta name="mercado:suspeita">`; `marcar_rodadas` refaz quando `dashboard_em_dia` é falso (mesmo
  com o `metricas.json` já certo) e loga falha sem parar. Dashboards antigos (sem a meta) são refeitos na próxima
  marcação. Escolhida a opção B (meta) e não regerar todo dashboard: a sanidade marca dezenas de Rodadas e cada
  dashboard custa ~0,6 s + 5 MB de escrita.
- CLI: `AVISO_SIMULACAO = pagina.AVISO` nos 4 echos (texto do terminal mudou para o do HTML; testes conferem a
  constante); `comparar` prefere `<runs>/<nome>` a uma pasta local.
## Segunda review thermo-nuclear aplicada (2026-10-11)
- `pagina.ler_metas` (HTMLParser) é o inverso de `documento(..., metas=)`; `dashboard.suspeita_no_dashboard` lê só
  16 KiB do começo (`errors="replace"`, corta em `</head>`) e usa `ler_metas` — não há mais regex acoplada ao
  formato da `<meta>`. Dashboard corrompido → None → refeito na marcação.
- `marcar_rodadas`: checagem + geração do dashboard no mesmo `try`, capturando `ValueError`/`OSError`/`PolarsError`
  (Parquet legível mas sem colunas passa por `ler_rodada` e só falha ao montar). Alterada = `metricas.json` ou
  `dashboard.html` regravado.
- `metricas.calcular_metricas`: CDI acumulado = `math.prod(1 + c)` sobre o `cdi_diario` já calculado.
- `dashboard` usa `conta.ZERO`.
## Terceira review thermo-nuclear aplicada (2026-10-11)
- `dashboard.precisa_refazer(diretorio, suspeita)`: True só se existe `dashboard.html` e ele não mostra a
  `suspeita`; é o que `marcar_rodadas` chama (o `dashboard_em_dia` segue para os testes/uso externo). O `except`
  da marcação é `(ValueError, OSError, PolarsError)` — `RodadaIlegivel`/`UnicodeDecodeError` são `ValueError`.
- `nome_do_comparativo` usa `"\n".join` (mesmo hash).
- `drawdown` com pico <= 0: 0, sem pico/vale, sem duração (documentado e testado).
