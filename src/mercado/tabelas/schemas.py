"""Schemas canônicos das tabelas normalizadas (techspec, "Modelos de Dados").

Toda tabela termina com as colunas comuns (`COLUNAS_COMUNS`): `publicado_em` (Data de publicação),
`liberado_em` (primeiro pregão em que o dado pode ser usado, de `mercado.regras.liberacao`),
`qualidade` (`original`, `revisado` ou `aproximado`), `fonte` e `carga_id` (a carga que trouxe o bruto
de origem para o armazém; ver `mercado.raw.armazem.ResultadoDownload.carga_id`).

`validar_schema` é a checagem usada na escrita: mesmas colunas, na mesma ordem, com os mesmos tipos,
colunas comuns sem nulos e `liberado_em >= publicado_em`.
"""

from __future__ import annotations

import polars as pl

from mercado.regras.lote import TIPO_PRECO

QUALIDADES = ("original", "revisado", "aproximado")
TIPO_QUALIDADE = pl.Enum(QUALIDADES)

COLUNAS_COMUNS = pl.Schema(
    {
        "publicado_em": pl.Date(),
        "liberado_em": pl.Date(),
        "qualidade": TIPO_QUALIDADE,
        "fonte": pl.String(),
        "carga_id": pl.String(),
    }
)

TIPO_VOLUME = pl.Decimal(18, 2)

# Valores de negociação do COTAHIST, iguais em `precos` e `opcoes` (preços por unidade, FATCOT aplicado).
_NEGOCIACAO_COTAHIST = {
    "abertura": TIPO_PRECO,
    "maxima": TIPO_PRECO,
    "minima": TIPO_PRECO,
    "medio": TIPO_PRECO,
    "fechamento": TIPO_PRECO,
    "oferta_compra": TIPO_PRECO,
    "oferta_venda": TIPO_PRECO,
    "negocios": pl.Int64(),
    "quantidade": pl.Int64(),
    "vol_financeiro": TIPO_VOLUME,
    "fatcot": pl.Int32(),
}


def _com_colunas_comuns(colunas: dict[str, pl.DataType]) -> pl.Schema:
    repetidas = sorted(set(colunas) & set(COLUNAS_COMUNS))
    if repetidas:
        raise ValueError(f"colunas comuns não entram no schema próprio da tabela: {repetidas}")
    return pl.Schema({**colunas, **COLUNAS_COMUNS})


PREGOES = _com_colunas_comuns({"data": pl.Date()})

PRECOS = _com_colunas_comuns(
    {
        "data": pl.Date(),
        "ticker": pl.String(),
        "classe": pl.String(),
        "codbdi": pl.String(),
        "tpmerc": pl.String(),
        "especi": pl.String(),
        "nomres": pl.String(),
        "isin": pl.String(),
        **_NEGOCIACAO_COTAHIST,
    }
)

OPCOES = _com_colunas_comuns(
    {
        "data": pl.Date(),
        "ticker": pl.String(),
        "tipo": pl.String(),
        "estilo": pl.String(),
        "strike": TIPO_PRECO,
        "vencimento": pl.Date(),
        "objeto_isin": pl.String(),
        "objeto_ticker": pl.String(),
        "codbdi": pl.String(),
        "tpmerc": pl.String(),
        "especi": pl.String(),
        "nomres": pl.String(),
        **_NEGOCIACAO_COTAHIST,
    }
)


# Valor por ação (dinheiro) e razão de eventos dos proventos da B3: até 11 casas decimais no JSON.
TIPO_VALOR_PROVENTO = pl.Decimal(24, 12)

PROVENTOS = _com_colunas_comuns(
    {
        "emissor": pl.String(),  # código de 4 caracteres da B3 (PETR)
        "ticker": pl.String(),  # ticker do lote padrão do ISIN na data-com
        "isin": pl.String(),  # o ativo ajustado (o preço ajustado liga evento e preço pelo ISIN)
        "tipo": pl.String(),  # `mercado.regras.ajuste.TIPOS`
        "data_aprovacao": pl.Date(),
        "data_com": pl.Date(),
        "data_ex": pl.Date(),  # 1º pregão após a data-com; nulo se o calendário ainda não a conhece
        "data_pagamento": pl.Date(),  # quando a B3 informa (só eventos recentes)
        "valor": TIPO_VALOR_PROVENTO,  # dinheiro por ação (subscrição: preço de emissão); nulo nos eventos
        "fator": TIPO_VALOR_PROVENTO,  # razão do evento (ações depois ÷ antes); nulo no dinheiro
        "parcela": pl.Int32(),  # 1, 2... entre eventos iguais (a B3 repete o provento pago em parcelas)
        "liberado_apos_data_com": pl.Boolean(),  # alerta: ficou público depois da data-com
    }
)

INDICES = _com_colunas_comuns(
    {
        "data": pl.Date(),
        "indice": pl.String(),  # código da B3 (IBOV, IFIX, SMLL...)
        "valor": pl.Decimal(18, 2),  # pontos no fechamento
    }
)


class SchemaInvalido(ValueError):
    """Linhas fora do schema canônico da tabela (colunas, tipos ou colunas comuns)."""


def diferencas_de_schema(obtido: pl.Schema, esperado: pl.Schema) -> list[str]:
    """Descrição de cada diferença entre dois schemas (vazia se iguais, inclusive na ordem)."""
    diferencas = []
    faltando = [c for c in esperado if c not in obtido]
    sobrando = [c for c in obtido if c not in esperado]
    if faltando:
        diferencas.append(f"faltam {faltando}")
    if sobrando:
        diferencas.append(f"sobram {sobrando}")
    for coluna, tipo in esperado.items():
        if coluna in obtido and obtido[coluna] != tipo:
            diferencas.append(f"{coluna}: {obtido[coluna]} em vez de {tipo}")
    if not diferencas and list(obtido) != list(esperado):
        diferencas.append(f"ordem das colunas {list(obtido)} em vez de {list(esperado)}")
    return diferencas


def validar_schema(df: pl.DataFrame, tabela: str, esperado: pl.Schema) -> None:
    """Levanta `SchemaInvalido` se `df` não estiver exatamente no schema canônico `esperado`."""
    diferencas = diferencas_de_schema(df.schema, esperado)
    if diferencas:
        raise SchemaInvalido(f"{tabela}: fora do schema canônico: {'; '.join(diferencas)}")
    nulas = {c: n for c in COLUNAS_COMUNS if (n := df[c].null_count())}
    if nulas:
        raise SchemaInvalido(f"{tabela}: colunas comuns com nulos {nulas}")
    antes = df.filter(pl.col("liberado_em") < pl.col("publicado_em")).height
    if antes:
        raise SchemaInvalido(f"{tabela}: {antes} linha(s) com liberado_em antes de publicado_em")
