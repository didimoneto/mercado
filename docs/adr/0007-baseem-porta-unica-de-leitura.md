# `BaseEm(D)` é a única porta de leitura dos dados

Backtest, Snapshot e modo ao vivo leem a base só pela API `BaseEm(D)`, que expõe views já filtradas por `liberado_em <= D` e escolhe a versão vigente de dados reapresentados. SQL direto sobre o DuckDB fica restrito a exploração manual. Views soltas ou consultas livres foram rejeitadas: bastaria um consumidor esquecer o filtro para introduzir lookahead sem que nenhuma métrica acusasse. Com uma porta só, um único teste de propriedade cobre o sistema inteiro.
