"""Schemas canônicos das tabelas normalizadas (techspec, "Modelos de Dados").

Toda tabela termina com as colunas comuns (`COLUNAS_COMUNS`): `publicado_em` (Data de publicação),
`liberado_em` (primeiro pregão em que o dado pode ser usado, de `mercado.regras.liberacao`),
`qualidade` (`original`, `revisado` ou `aproximado`), `fonte` e `carga_id` (a carga que trouxe o bruto
de origem para o armazém; ver `mercado.raw.armazem.ResultadoDownload.carga_id`).

`validar_schema` é a checagem usada na escrita: mesmas colunas, na mesma ordem, com os mesmos tipos,
colunas comuns sem nulos e `liberado_em >= publicado_em`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import polars as pl

from mercado.regras.lote import TIPO_PRECO

QUALIDADES = ("original", "revisado", "aproximado")
TIPO_QUALIDADE = pl.Enum(QUALIDADES)

# De onde veio a linha: acrescentadas por `quadro` a partir do bruto (o resto vem da própria fonte).
COLUNAS_DE_ORIGEM = pl.Schema({"fonte": pl.String(), "carga_id": pl.String()})

COLUNAS_COMUNS = pl.Schema(
    {
        "publicado_em": pl.Date(),
        "liberado_em": pl.Date(),
        "qualidade": TIPO_QUALIDADE,
        **COLUNAS_DE_ORIGEM,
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


# Valores das séries macro e das estatísticas do Focus: o SGS traz até 6 casas (CDI diário 0,032780), o
# SIDRA até 2 e o Focus até 4; 10 casas cobrem todos sem arredondar (as fontes recusam valor com mais casas).
CASAS_VALOR_MACRO = 10
TIPO_VALOR_MACRO = pl.Decimal(28, CASAS_VALOR_MACRO)

# As séries de `macro` (fontes `bcb`, SGS, e `ibge`, SIDRA): os nomes que as fontes gravam e que
# `BaseEm.macro` aceita.
SERIES_MACRO = (
    "cdi",
    "selic",
    "selic_meta",
    "ptax_venda",
    "ipca",
    "pib_var_trimestral",
    "pib_indice_dessaz",
    "desemprego_trimestral",
    "desemprego_movel",
)

MACRO = _com_colunas_comuns(
    {
        "serie": pl.String(),  # nome canônico (`cdi`, `ipca`, `pib_var_trimestral`...; ver as fontes bcb e ibge)
        "data_ref": pl.Date(),  # dia do valor (séries diárias) ou primeiro dia do período de referência
        "valor": TIPO_VALOR_MACRO,
    }
)

FOCUS = _com_colunas_comuns(
    {
        "indicador": pl.String(),  # `ipca`, `selic`, `pib`, `cambio`
        "data_coleta": pl.Date(),  # `Data` do Olinda
        "data_referencia": pl.String(),  # período projetado como o Olinda escreve (`2025` nas expectativas anuais)
        "mediana": TIPO_VALOR_MACRO,
        "media": TIPO_VALOR_MACRO,
        "desvio": TIPO_VALOR_MACRO,
        "minimo": TIPO_VALOR_MACRO,
        "maximo": TIPO_VALOR_MACRO,
        "respondentes": pl.Int32(),
    }
)

# Taxas em % a.a. (Tesouro com 2 casas, ANBIMA com 4) e PUs do Tesouro Direto em reais (2 casas).
CASAS_TAXA = 4
TIPO_TAXA = pl.Decimal(12, CASAS_TAXA)
TIPO_PU = pl.Decimal(18, 2)

CURVA = _com_colunas_comuns(
    {
        "data": pl.Date(),  # Data Base
        "titulo": pl.String(),  # Tipo Titulo do Tesouro Direto (`Tesouro Prefixado`, `Tesouro IPCA+`...)
        "vencimento": pl.Date(),
        "taxa_compra": TIPO_TAXA,
        "taxa_venda": TIPO_TAXA,
        "pu_compra": TIPO_PU,
        "pu_venda": TIPO_PU,
        "pu_base": TIPO_PU,
    }
)

ETTJ = _com_colunas_comuns(
    {
        "data": pl.Date(),  # Dt_Ref da ANBIMA
        "curva": pl.String(),  # `pre`, `ipca`, `inflacao_implicita`, `pre_circular_3361`
        "vertice_du": pl.Int32(),  # prazo em dias úteis
        "taxa": TIPO_TAXA,
    }
)

# Parâmetros do modelo Svensson ajustado pela ANBIMA (notação científica no CSV: número de modelo, não dinheiro).
ETTJ_SVENSSON = _com_colunas_comuns(
    {
        "data": pl.Date(),
        "curva": pl.String(),  # `pre`, `ipca`
        "beta1": pl.Float64(),
        "beta2": pl.Float64(),
        "beta3": pl.Float64(),
        "beta4": pl.Float64(),
        "lambda1": pl.Float64(),
        "lambda2": pl.Float64(),
    }
)


class SchemaInvalido(ValueError):
    """Linhas fora do schema canônico da tabela (colunas, tipos ou colunas comuns)."""


def quadro(
    schema: pl.Schema, linhas: pl.DataFrame | Sequence[Sequence[Any]], *, fonte: str, carga_id: str
) -> pl.DataFrame:
    """As linhas de um bruto no schema canônico `schema`, com `fonte` e `carga_id` acrescentados.

    `linhas` traz as colunas da tabela até `qualidade` (as próprias, `publicado_em`, `liberado_em` e
    `qualidade`), na ordem do schema: tuplas, ou um DataFrame já nesses tipos (nada é convertido em
    silêncio; tipo diferente é `SchemaInvalido`).
    """
    sem_origem = pl.Schema({c: t for c, t in schema.items() if c not in COLUNAS_DE_ORIGEM})
    if isinstance(linhas, pl.DataFrame):
        diferencas = diferencas_de_schema(linhas.schema, sem_origem)
        if diferencas:
            raise SchemaInvalido(f"linhas de {fonte} fora do schema: {'; '.join(diferencas)}")
        df = linhas
    else:
        df = pl.DataFrame(linhas, schema=sem_origem, orient="row")
    origem = {"fonte": fonte, "carga_id": carga_id}
    return df.with_columns(pl.lit(origem[c], tipo).alias(c) for c, tipo in COLUNAS_DE_ORIGEM.items())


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
