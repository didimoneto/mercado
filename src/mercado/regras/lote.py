"""Lote de cotação (FATCOT do COTAHIST): todo preço da base fica por unidade.

O COTAHIST publica preços em centavos por lote de FATCOT unidades (ex.: FNAM11 em 2024 tinha
FATCOT 1000 e PREMED 33, isto é, R$ 0,33 por mil cotas). O preço por unidade é
`centavos / (100 * FATCOT)`, exato em `Decimal` com 10 casas (2 do layout + até 8 do FATCOT).
Quantidade (QUATOT, em unidades) e volume financeiro (VOLTOT, em reais) não dependem do lote.
"""

from __future__ import annotations

import polars as pl

# Lotes aceitos: potências de 10 que cabem na escala de 10 casas. Observados: 1, 100 (opções de índice),
# 1000 (FINAM/FINOR e ações cotadas por lote de mil até ~2010) e 1.000.000 (AZUL53 em 2026).
FATCOT_VALIDOS = frozenset(10**k for k in range(9))
ESCALA_PRECO = 10
TIPO_PRECO = pl.Decimal(20, ESCALA_PRECO)  # 10 dígitos inteiros: até R$ 9.999.999.999 por unidade


def expr_preco_por_unidade(centavos: pl.Expr, fatcot: pl.Expr) -> pl.Expr:
    """Preço por unidade em `TIPO_PRECO` (nulo se `centavos` for nulo).

    `fatcot` precisa estar em `FATCOT_VALIDOS`; quem lê o arquivo valida antes (o COTAHIST recusa o resto).
    """
    return (centavos.cast(pl.Decimal(38, ESCALA_PRECO)) / (fatcot * 100)).cast(TIPO_PRECO)
