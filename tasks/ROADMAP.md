# Roadmap

Um PRD por fase, cada um em `tasks/prd-[slug]/` com prd.md → techspec.md → tasks.md.

| # | PRD | Depende de | Entrega |
|---|-----|------------|---------|
| 1 | `prd-dados-b3` | — | COTAHIST (ações, ETFs, opções), ajuste de proventos, CVM (DFP/ITR + Eventos), BCB/IBGE, Universo ponto-no-tempo, em DuckDB |
| 2 | `prd-memoria-vault` | — (paralelo ao 1) | Vault Obsidian com ~150 notas núcleo, MOCs, curador, Lotes de curadoria, testes de integridade |
| 3 | `prd-backtest` | 1 | Motor diário, Instrumentos permitidos, Regras de risco, IR simplificado mensal, métricas, Splits, baseline determinística |
| 4 | `prd-analista` | 1, 2, 3 | Snapshot (+ modo anonimizado), schema da Decisão, agente analista headless, Rodadas amostrada/completa |
| 5 | `prd-revisor` | 4 | Agente revisor, Lições, Propostas, Versões, Promoção, Ciclo de melhoria com teto |
| 6 | `prd-modo-ao-vivo` | 4 (5 desejável) | Job diário pós-fechamento, Notícias, Conta simulada de paper, Diário no vault |

## Status da documentação

Todos os 6 PRDs têm prd.md, techspec.md e tasks (48 tarefas no total).

## Ordem recomendada de implementação

1. `dados-b3` 1.0 (esqueleto do pacote, também usado pelo vault) → `dados-b3` 2.0–3.0 (COTAHIST + `BaseEm`), com `memoria-vault` 1.0–4.0 em paralelo.
2. `backtest` 1.0–3.0 usando o mercado de brinquedo, enquanto `dados-b3` 4.0–9.0 completa a base real.
3. `backtest` 4.0–9.0 (inclui as duas fases do motor exigidas pelo analista) e `memoria-vault` 5.0–7.0 (lotes reais do núcleo v1).
4. `analista` 1.0–8.0 → linha de base da v001.
5. `revisor` 1.0–7.0 e `modo-ao-vivo` 1.0–8.0 em paralelo (o ao vivo pode ligar com a v001 antes do primeiro Ciclo).

Dependências cruzadas registradas nas tasks:
- `backtest` 9.0 → duas fases do motor (`analista`).
- `analista` 8.0 → prompt seccionado (`revisor`).
- `memoria-vault` 2.0/3.0 → regra atemporal para Lições, exclusão de `_evidencia/` e do Diário (`revisor`, `modo-ao-vivo`).
