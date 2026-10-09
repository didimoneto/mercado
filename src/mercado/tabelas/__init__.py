"""Tabelas normalizadas em Parquet particionado por ano (`data/parquet/<tabela>/ano=AAAA/`).

`schemas` (schemas canônicos e colunas comuns), `registro` (chave, partição e versionamento de cada
tabela) e `escrita` (gravação idempotente). A leitura é só por `mercado.pit.base_em.BaseEm`.
"""
