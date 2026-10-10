"""Leitura dos brutos das fontes macro (BCB, IBGE, Tesouro Direto, ANBIMA): JSON, números e datas.

Todo valor numérico vira `Decimal` sem arredondar: um número com mais casas do que a coluna aceita é erro
de formato (o polars arredondaria em silêncio ao converter). O bruto que não passa fica no armazém para
análise; a fonte devolve o erro para a carga decidir o que não regravar.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import polars as pl


class ErroFormatoMacro(ValueError):
    """Bruto de uma fonte macro fora do formato esperado."""


_NUMERO_PONTO = re.compile(r"^-?\d+(?:\.\d+)?$")
_NUMERO_VIRGULA = re.compile(r"^-?\d+(?:,\d+)?$")
_INTEIRO_MILHAR_BR = re.compile(r"^\d{1,3}(?:\.\d{3})*$")


def ler_json(conteudo: bytes, onde: str) -> Any:
    """JSON do bruto com números não inteiros em `Decimal`; corpo vazio ou inválido é erro de formato."""
    if not conteudo.strip():
        raise ErroFormatoMacro(f"{onde}: resposta vazia")
    try:
        return json.loads(conteudo, parse_float=Decimal)
    except (json.JSONDecodeError, UnicodeDecodeError) as erro:
        raise ErroFormatoMacro(f"{onde}: resposta não é JSON: {erro}") from erro


def decimal_exato(valor: Any, casas: int, onde: str) -> Decimal:
    """`valor` (Decimal ou int do JSON) como `Decimal` com no máximo `casas` decimais (senão erro)."""
    if isinstance(valor, bool) or not isinstance(valor, int | Decimal):
        raise ErroFormatoMacro(f"{onde}: valor não numérico {valor!r}")
    numero = Decimal(valor)
    expoente = numero.as_tuple().exponent
    if not isinstance(expoente, int) or (expoente < 0 and numero != numero.quantize(Decimal(1).scaleb(-casas))):
        raise ErroFormatoMacro(f"{onde}: {valor!r} tem mais de {casas} casas decimais")
    return numero


def decimal_ponto(texto: Any, casas: int, onde: str) -> Decimal:
    """`"0.032780"` (SGS, SIDRA) -> `Decimal`, com no máximo `casas` decimais."""
    if not isinstance(texto, str) or not _NUMERO_PONTO.fullmatch(texto.strip()):
        raise ErroFormatoMacro(f"{onde}: número fora do formato: {texto!r}")
    return decimal_exato(Decimal(texto.strip()), casas, onde)


def decimal_virgula(texto: str, casas: int, onde: str) -> Decimal:
    """`"12,5871"` (ANBIMA, Tesouro: vírgula decimal, sem milhar) -> `Decimal`."""
    if not _NUMERO_VIRGULA.fullmatch(texto.strip()):
        raise ErroFormatoMacro(f"{onde}: número fora do formato pt-BR: {texto!r}")
    return decimal_exato(Decimal(texto.strip().replace(",", ".")), casas, onde)


def cientifico_virgula(texto: str, onde: str) -> float:
    """`"1,61816403132344E-02"` (parâmetros Svensson da ANBIMA) -> float finito (NaN e infinito são erro)."""
    try:
        numero = float(Decimal(texto.strip().replace(",", ".")))
    except (InvalidOperation, ValueError) as erro:  # `float(Decimal("sNaN"))` levanta ValueError
        raise ErroFormatoMacro(f"{onde}: número fora do formato: {texto!r}") from erro
    if not math.isfinite(numero):
        raise ErroFormatoMacro(f"{onde}: número não finito: {texto!r}")
    return numero


def inteiro_milhar(texto: str, onde: str) -> int:
    """`"1.008"` (vértices da ANBIMA, com ponto de milhar) -> 1008."""
    if not _INTEIRO_MILHAR_BR.fullmatch(texto.strip()):
        raise ErroFormatoMacro(f"{onde}: inteiro fora do formato: {texto!r}")
    return int(texto.strip().replace(".", ""))


def data_br(texto: Any, onde: str) -> date:
    """`"25/04/2024"` -> `date(2024, 4, 25)`; outro formato é erro."""
    try:
        return datetime.strptime(str(texto).strip(), "%d/%m/%Y").date()
    except ValueError as erro:
        raise ErroFormatoMacro(f"{onde}: data fora do formato dd/mm/aaaa: {texto!r}") from erro


def data_iso(texto: Any, onde: str) -> date:
    """`"2024-02-05"` -> `date(2024, 2, 5)`; outro formato é erro."""
    try:
        return date.fromisoformat(str(texto))
    except ValueError as erro:
        raise ErroFormatoMacro(f"{onde}: data fora do formato aaaa-mm-dd: {texto!r}") from erro


def serie_decimal_virgula(serie: pl.Series, tipo: pl.Decimal, onde: str) -> pl.Series:
    """Coluna de texto com vírgula decimal (sem milhar) -> `tipo`, sem arredondar (versão vetorizada de
    `decimal_virgula`, para o CSV grande do Tesouro)."""
    texto = serie.str.strip_chars()
    invalidos = texto.filter(~texto.str.contains(r"^-?\d+(?:,\d+)?$") | texto.is_null())
    if invalidos.len():
        raise ErroFormatoMacro(f"{onde}: {serie.name} com número fora do formato: {invalidos.head(3).to_list()}")
    casas = texto.str.extract(r",(\d+)$").str.len_chars().fill_null(0)
    excesso = texto.filter(casas > (tipo.scale or 0))
    if excesso.len():
        raise ErroFormatoMacro(f"{onde}: {serie.name} com mais de {tipo.scale} casas: {excesso.head(3).to_list()}")
    return texto.str.replace(",", ".", literal=True).cast(tipo, strict=True)
