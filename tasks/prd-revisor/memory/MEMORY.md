# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída (2026-10-13): `mercado.revisor.selecao` (puro) + `revisor.contador` (contador de tentativas,
  `validacao/contador.json`) + `revisor.modelos` (`ModeloRevisor`) + `config/ciclo.yaml` (`revisor.config`).
  Detalhes em `memory/task_1.md`.

## Decisoes Compartilhadas
- Métrica-alvo indefinida (None) vale 0 em toda comparação de Versões (`selecao.sharpe_comparavel`); ΔSharpe
  arredondado a 9 casas antes da fronteira 0,10; drawdown comparado cru (como `violacao_drawdown`).
- Seleção só compara `Metricas` com `split == "validacao"` e mesmo período; o 20% do `ciclo.yaml` é travado igual a
  `backtest.metricas.LIMITE_DRAWDOWN` (a carga recusa outro valor).
- Contador de tentativas em `validacao/contador.json` (raiz do repo), por `carga_id`, idempotente por Versão.

## Aprendizados Compartilhados

## Riscos Abertos

## Handoffs
- Testes: `tests/fixtures/metricas_sinteticas.metricas(sharpe, drawdown, split=..., **trocas)` monta `Metricas` sintéticas (único builder do contrato nos testes; o dashboard do backtest também usa). Contador de tentativas em `revisor/contador.py`.
- Modelos novos do revisor herdam `revisor.modelos.ModeloRevisor` (congelado, `extra="forbid"`); não criar outra base.
