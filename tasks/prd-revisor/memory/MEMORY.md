# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída (2026-10-13): `mercado.revisor.selecao` (puro) + `revisor.contador` (contador de tentativas,
  `validacao/contador.json`) + `revisor.modelos` (`ModeloRevisor`) + `config/ciclo.yaml` (`revisor.config`).
  Detalhes em `memory/task_1.md`.
- Tarefa 2.0 concluída (2026-10-13): `revisor.treino` (leitura da visão do revisor de uma Rodada de Treino),
  `revisor.regimes` (regime/setor por `BaseEm(D)`), `revisor.raiox` e `revisor.amostra`; `config/ciclo.yaml` ciclo-2
  com seções `raiox`/`amostra`. Detalhes em `memory/task_2.md`.

## Decisoes Compartilhadas
- Métrica-alvo indefinida (None) vale 0 em toda comparação de Versões (`selecao.sharpe_comparavel`); ΔSharpe
  arredondado a 9 casas antes da fronteira 0,10; drawdown comparado cru (como `violacao_drawdown`).
- Seleção só compara `Metricas` com `split == "validacao"` e mesmo período; o 20% do `ciclo.yaml` é travado igual a
  `backtest.metricas.LIMITE_DRAWDOWN` (a carga recusa outro valor).
- Contador de tentativas em `validacao/contador.json` (raiz do repo), por `carga_id`, idempotente por Versão.

- Toda leitura de Rodada pelo revisor passa por `revisor.treino.ler_treino` (só `backtest/revisor/` + `rodada.yaml`,
  `estado.json`, `referencias.json`); Rodada fora do Treino → `RodadaForaDoTreino`. Não abrir `execucoes`/`posicoes`.
- "Invalidação não respeitada" no raio-X (`RaioX.teses_invalidadas`) = stop afrouxado numa revisão **e** o stop
  original rompido com a posição aberta (`raiox.stop_rompido`); todo o resto que afrouxou o stop (sem rompimento, ou
  sem como medir: estrutura de opções, sem `mae`) vai para `RaioX.stops_afrouxados_preventivamente`. O texto da
  invalidação é livre; o revisor o julga pela amostra.
- Trade do Treino se identifica por (id da Tese, instrumento) (`treino.chave_do_trade`): o objeto entregue num
  exercício leva o id da estrutura. O formato do id da Tese nova é lido só por `analista.conversao.ler_id_tese_nova`
  (inverso de `id_tese_nova`, com teste de ida e volta); nunca reparsear o id em outro pacote.

## Aprendizados Compartilhados
- Roteiros do Claude falso para Rodadas: toda Decisão precisa revisar exatamente as posições abertas no fechamento de
  D, e afrouxar stop no lucro é recusado pelo validador (risco da convicção). Rodada de Treino rica pronta em
  `tests/fixtures/rodada_treino.py` (9 trades, fixture de módulo `rodada_treino_gravada`).

## Riscos Abertos

## Handoffs
- Testes: `tests/fixtures/metricas_sinteticas.metricas(sharpe, drawdown, split=..., **trocas)` monta `Metricas` sintéticas (único builder do contrato nos testes; o dashboard do backtest também usa). Contador de tentativas em `revisor/contador.py`.
- Tarefa 4: `raiox.gravar_raiox(pasta, ws/"raiox", cfg_dados=..., ciclo=ciclo)` e
  `amostra.gravar_amostra(pasta, ws/"amostra", ciclo=ciclo)` (`ciclo: CfgCiclo` resolvido uma vez pelo Ciclo);
  `tests/fixtures/trades_sinteticos.trade(...)` monta `Trade` sintéticos e `ligado(trade, d, entrada, revisoes)` o
  `revisor.treino.TradeDoTreino`.
- Modelos novos do revisor herdam `revisor.modelos.ModeloRevisor` (congelado, `extra="forbid"`); não criar outra base.
