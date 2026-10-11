"""Vigências das regras de mercado (custos e tributação): qual tabela vale em cada data do backtest.

Uma vigência cobre de `inicio` a `fim`, inclusive as duas pontas; `fim` nulo = vale até hoje (sem data de
término conhecida). Um arquivo de regras com vigências precisa cobrir, sem lacuna e sem sobreposição,
de `INICIO_COBERTURA` em diante, e a última vigência fica aberta. "Até hoje" é a vigência aberta, nunca
o relógio do sistema, para o resultado não depender do dia em que a regra foi carregada.

`carregar_tabela(arquivo, modelo, nome)` lê um YAML `{vigencias: [...]}` e devolve uma `TabelaVigencias`
validada; cada módulo de regras só define o modelo da sua vigência. Percentuais do YAML (`Percentual`)
viram fração já na carga: dentro do código, toda taxa é fração (15% → 0,15). O `model_dump` faz o caminho de
volta (fração → texto em %, sob a chave `*_pct` do YAML), então carregar um dump devolve as mesmas regras.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Any, Literal, get_args, get_origin

import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    PlainSerializer,
    ValidationError,
    model_validator,
)
from pydantic_core import core_schema

INICIO_COBERTURA = date(2010, 1, 1)
"""Primeira data que toda tabela com vigência precisa cobrir (início da base de dados)."""

_UM_DIA = timedelta(days=1)
_CEM = Decimal(100)

Confianca = Literal["V", "?"]
"""Marca de confiança de um número das regras: "V" = fonte oficial; "?" = fonte secundária ou inferência."""


class ModeloRegra(BaseModel):
    """Base dos modelos de regras: imutável, sem campos estranhos e serializada pelas chaves do YAML (o nome
    `*_pct` e o valor em % andam juntos: um dump nunca escreve fração sob uma chave que diz percentual)."""

    model_config = ConfigDict(frozen=True, extra="forbid", serialize_by_alias=True)


class Vigencia(ModeloRegra):
    """Intervalo de datas em que uma regra vale (`fim` nulo = aberta)."""

    inicio: date
    fim: date | None

    @model_validator(mode="after")
    def _fim_depois_do_inicio(self) -> Vigencia:
        if self.fim is not None and self.fim < self.inicio:
            raise ValueError(f"vigência com fim ({self.fim}) antes do início ({self.inicio})")
        return self

    def contem(self, d: date) -> bool:
        return self.inicio <= d and (self.fim is None or d <= self.fim)


def decimal_de_texto(valor: object) -> object:
    """Validador "before" dos números das regras: exige texto no YAML (um float do YAML perderia exatidão:
    0.0345 não é representável em binário)."""
    if isinstance(valor, float):
        raise ValueError(f'escreva o número como texto entre aspas (ex.: "{valor}"), não como float do YAML')
    return valor


def _fracao_de_percentual(valor: object) -> Decimal:
    """Validador "before" de `Percentual`: texto em % do YAML → `Decimal` em fração ("0.0325" → 0,000325)."""
    valor = decimal_de_texto(valor)
    if isinstance(valor, bool) or not isinstance(valor, str | int | Decimal):
        raise ValueError(f"percentual precisa ser texto, veio {type(valor).__name__}")
    try:
        return Decimal(valor) / _CEM
    except InvalidOperation as erro:
        raise ValueError(f"percentual inválido: {valor!r}") from erro


DecimalTexto = Annotated[Decimal, BeforeValidator(decimal_de_texto)]
"""Número das regras em `Decimal` exato, escrito como texto no YAML."""


def _percentual_de_fracao(fracao: Decimal) -> str:
    """Serializador de `Percentual`: fração → texto em % como no YAML (0,000325 → "0.0325"; 1 → "100")."""
    return format((fracao * _CEM).normalize(), "f")


Percentual = Annotated[
    Decimal,
    BeforeValidator(_fracao_de_percentual),
    PlainSerializer(_percentual_de_fracao, return_type=str),
    Field(ge=0, le=1),
]
"""Taxa escrita em % no YAML (texto, de 0 a 100), guardada como fração exata (de 0 a 1) e serializada de volta
em % (texto)."""


@dataclass(frozen=True)
class MapaCompleto:
    """Metadado `Annotated` de um `Mapping` indexado por um `Literal`: exige todas as chaves do `Literal` (as
    estranhas o próprio tipo da chave já recusa), devolve o mapa só leitura (`MappingProxyType`, porque o pydantic
    o converte em `dict` e um modelo frozen não pode expor um `dict` mutável: as tabelas padrão ficam em `@cache`)
    e o serializa como o `dict` validado (o pydantic não serializa `mappingproxy`).

    As chaves vêm do próprio tipo anotado (`Annotated[Mapping[Categoria, X], MapaCompleto()]`); `TypeError` na
    montagem do schema se a chave não for um `Literal`."""

    def __get_pydantic_core_schema__(self, origem: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        argumentos = get_args(origem)
        chave = argumentos[0] if argumentos else None
        if get_origin(chave) is not Literal:
            raise TypeError(f"MapaCompleto espera um Mapping indexado por um Literal, veio {origem!r}")
        esperadas = frozenset(get_args(chave))

        def completo(mapa: Mapping[object, object]) -> Mapping[object, object]:
            faltam = esperadas - set(mapa)
            if faltam:
                raise ValueError(f"faltam as chaves {sorted(faltam, key=str)}")
            return MappingProxyType(dict(mapa))

        interno = handler(origem)
        return core_schema.no_info_after_validator_function(
            completo,
            interno,
            serialization=core_schema.wrap_serializer_function_ser_schema(
                lambda mapa, serializar: serializar(dict(mapa)), schema=interno
            ),
        )


def validar_vigencias(vigencias: Sequence[Vigencia]) -> None:
    """Levanta `ValueError` se as vigências não cobrirem `INICIO_COBERTURA` em diante, em ordem, contíguas,
    sem sobreposição e com só a última aberta."""
    if not vigencias:
        raise ValueError("lista de vigências vazia")
    for anterior, seguinte in zip(vigencias, vigencias[1:], strict=False):
        if seguinte.inicio < anterior.inicio:
            raise ValueError(f"vigências fora de ordem: {seguinte.inicio} vem depois de {anterior.inicio}")
        if anterior.fim is None:
            raise ValueError(
                f"só a última vigência pode ficar aberta (fim nulo); a de {anterior.inicio} não é a última"
            )
        if seguinte.inicio <= anterior.fim:
            raise ValueError(
                f"vigências se sobrepõem: {anterior.inicio}..{anterior.fim} e {seguinte.inicio}.."
                f"{seguinte.fim or 'aberta'}"
            )
        if seguinte.inicio != anterior.fim + _UM_DIA:
            raise ValueError(f"lacuna entre vigências: de {anterior.fim + _UM_DIA} a {seguinte.inicio - _UM_DIA}")
    if vigencias[0].inicio > INICIO_COBERTURA:
        raise ValueError(
            f"a primeira vigência começa em {vigencias[0].inicio}; precisa cobrir desde {INICIO_COBERTURA.isoformat()}"
        )
    if vigencias[-1].fim is not None:
        raise ValueError(
            f"a última vigência termina em {vigencias[-1].fim}; ela precisa ficar aberta (fim nulo) para valer até hoje"
        )


class TabelaVigencias[V: Vigencia]:
    """Vigências validadas (`validar_vigencias`) de um arquivo de regras; `em(d)` diz qual vale em `d`."""

    def __init__(self, vigencias: Collection[V], arquivo: Path | None = None):
        self.vigencias: tuple[V, ...] = tuple(vigencias)
        validar_vigencias(self.vigencias)
        self.arquivo = arquivo

    def em(self, d: date) -> V:
        """A vigência que contém `d`; `LookupError` antes de `INICIO_COBERTURA`."""
        encontrada = next((v for v in self.vigencias if v.contem(d)), None)
        if encontrada is None:
            raise LookupError(f"nenhuma vigência cobre {d.isoformat()}")
        return encontrada


def _validar_item[V: Vigencia](modelo: type[V], indice: int, item: object) -> V:
    """Valida um item de `vigencias`; o erro diz qual item da lista (o pydantic só vê o item)."""
    try:
        return modelo.model_validate(item)
    except ValidationError as erro:
        raise ValueError(f"vigencias[{indice}]: {erro}") from erro


def carregar_tabela[V: Vigencia](arquivo: Path, modelo: type[V], nome: str) -> TabelaVigencias[V]:
    """Lê o YAML `{vigencias: [...]}` de `arquivo`, valida cada item com `modelo` e a cobertura das vigências;
    `ValueError` com o caminho e `nome` (ex.: "tabela de custos") se algo for inválido."""
    try:
        conteudo = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    except yaml.YAMLError as erro:
        raise ValueError(f"{arquivo}: YAML inválido\n{erro}") from erro
    try:
        if not isinstance(conteudo, dict) or set(conteudo) != {"vigencias"}:
            raise ValueError("o arquivo precisa ter só a chave `vigencias` (lista de vigências)")
        itens = conteudo["vigencias"]
        if not isinstance(itens, list):
            raise ValueError("`vigencias` precisa ser uma lista de vigências")
        return TabelaVigencias([_validar_item(modelo, i, item) for i, item in enumerate(itens)], arquivo)
    except ValueError as erro:  # inclui pydantic.ValidationError
        raise ValueError(f"{arquivo}: {nome} inválida\n{erro}") from erro
