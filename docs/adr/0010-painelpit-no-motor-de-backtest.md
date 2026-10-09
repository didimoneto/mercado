# O motor de backtest lê dados por um PainelPIT com guarda anti-futuro

Consultar `BaseEm(t)` a cada pregão (~3.500 consultas DuckDB por Rodada) tornaria inviável a meta de uma Rodada em 5 minutos. O motor carrega os dados do Split uma vez via `BaseEm(fim do Split)` num `PainelPIT`. O painel tem um cursor que só avança e levanta `AcessoFuturoError` para qualquer linha com data ou `liberado_em` posterior ao pregão corrente. Isto é uma exceção controlada ao ADR 0007. A garantia equivalente vem de um teste de propriedade: adulterar os dados futuros não altera nenhum resultado passado.
