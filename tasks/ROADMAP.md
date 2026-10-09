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
