"""Fonte `bcb`: séries do SGS (CDI, Selic, meta Selic, PTAX, IPCA) -> `macro`; expectativas Focus -> `focus`.

**python-bcb e o armazém.** A techspec manda reusar o python-bcb, mas as funções públicas dele
(`sgs.get`, `Expectativas...collect`) baixam pelo cliente httpx global da biblioteca, por fora do
`Armazem`: sem cópia do bruto nem manifesto (RF-29), sem o limite de taxa e o User-Agent do projeto e
sem o servidor falso dos testes. Prevalece a regra do projeto (todo download passa por `Armazem.obter`):
o armazém faz o HTTP e o python-bcb entra com o contrato das APIs — a URL e os parâmetros do SGS
(`bcb.sgs._get_url_and_payload`, o mesmo construtor que `sgs.get` usa; `test_url_sgs_vem_do_python_bcb`
quebra se ele mudar) e a URL base do Olinda (`bcb.Expectativas.BASE_URL`). O `$filter` do Focus é
escrito aqui: o construtor de consultas OData do python-bcb exige baixar os metadados do serviço. Os
números são lidos aqui como `Decimal` (o python-bcb devolve float em pandas).

**SGS.** Uma consulta por série e janela anual (`mercado.fontes.copias`): anos fechados numa cópia
só e a janela aberta (últimos 60 dias, até dois anos) datada a cada carga. Liberação:

- CDI (12), Selic diária (11), PTAX venda (1): valor do dia fechado só depois do pregão -> próximo pregão
  (`liberado_em(data, FIM_DO_DIA)`);
- meta Selic (432): a série é diária e traz a meta vigente até a próxima reunião do Copom, com datas
  futuras; vale a própria data, e linhas depois do dia da cópia são descartadas (`liberado_meta_selic`
  com `hoje` = dia da cópia aberta, nunca o relógio; a cópia de um ano fechado só é baixada depois do fim
  do ano, então `hoje` = 31/12 desse ano);
- IPCA (433): data de divulgação do calendário do IBGE (`DivulgacoesIbge`, da fonte `ibge`, passado no
  construtor), ou a defasagem fixa do RF-18a com `qualidade='aproximado'` quando o mês não está no calendário.

**Focus.** `ExpectativasMercadoAnuais` do Olinda para IPCA, Selic, PIB Total e Câmbio, só `baseCalculo`
0 (todas as respostas dos últimos 30 dias; o 1 repete a chave com os últimos 5 dias úteis). Uma consulta
por janela anual da data de coleta, como no SGS. Publicação no 1º pregão da semana seguinte à coleta, 8h30
(`publicacao_focus` + `HORA_FOCUS`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlencode

import httpx
import polars as pl
from bcb import Expectativas, sgs

from mercado.fontes import ItemDownload, baixar_item
from mercado.fontes.copias import AnoDaConsulta, Copia, Janela, Lidos, anos_que_valem, pendentes_anuais
from mercado.fontes.formato_macro import (
    ErroFormatoMacro,
    data_br,
    data_iso,
    decimal_exato,
    decimal_ponto,
    ler_json,
)
from mercado.fontes.ibge import DivulgacoesIbge
from mercado.raw.armazem import Armazem, ResultadoDownload
from mercado.regras.calendario import Calendario
from mercado.regras.liberacao import (
    FIM_DO_DIA,
    HORA_FOCUS,
    ProdutoIbge,
    fim_do_mes,
    liberado_em,
    liberado_meta_selic,
    publicacao_focus,
)
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import CASAS_VALOR_MACRO, SERIES_MACRO, quadro

if TYPE_CHECKING:
    from mercado.fontes import Fonte

log = logging.getLogger(__name__)

FONTE = "bcb"
INICIO_PADRAO = date(2010, 1, 1)
MACRO = REGISTRO["macro"]
FOCUS = REGISTRO["focus"]


# --- SGS -----------------------------------------------------------------------------------------


class RegraSgs(Enum):
    FIM_DO_DIA = "fim_do_dia"  # CDI, Selic diária, PTAX
    META_SELIC = "meta_selic"
    IPCA = "ipca"


@dataclass(frozen=True)
class SerieSgs:
    serie: str  # nome canônico em `macro`
    codigo: int
    regra: RegraSgs

    @property
    def chave(self) -> str:
        return f"sgs/{self.codigo}"

    def __post_init__(self) -> None:
        if self.serie not in SERIES_MACRO:
            raise ValueError(f"série {self.serie!r} fora de SERIES_MACRO (mercado.tabelas.schemas)")


SERIES_SGS = (
    SerieSgs("cdi", 12, RegraSgs.FIM_DO_DIA),
    SerieSgs("selic", 11, RegraSgs.FIM_DO_DIA),
    SerieSgs("selic_meta", 432, RegraSgs.META_SELIC),
    SerieSgs("ptax_venda", 1, RegraSgs.FIM_DO_DIA),
    SerieSgs("ipca", 433, RegraSgs.IPCA),
)


def url_sgs(codigo: int, inicio: date, fim: date) -> str:
    """URL do SGS de `inicio` a `fim`, montada pelo python-bcb (o mesmo construtor de `bcb.sgs.get`)."""
    url, parametros = sgs._get_url_and_payload(codigo, inicio, fim, 0)
    return str(httpx.URL(url, params=parametros))


def ler_sgs(conteudo: bytes, copia: Copia, onde: str) -> list[tuple[date, Any]]:
    """(data, valor) da resposta do SGS, em ordem; data fora dos anos da cópia ou repetida é erro."""
    dados = ler_json(conteudo, onde)
    if not isinstance(dados, list):
        raise ErroFormatoMacro(f"{onde}: esperada uma lista de {{data, valor}}")
    valores: dict[date, Any] = {}
    for linha in dados:
        if not isinstance(linha, dict) or not {"data", "valor"} <= set(linha):
            raise ErroFormatoMacro(f"{onde}: linha sem data/valor: {linha!r}")
        dia = data_br(linha["data"], onde)
        if not copia.cobre(dia.year) or dia in valores:
            raise ErroFormatoMacro(f"{onde}: data fora de {copia.inicio}–{copia.fim} ou repetida: {dia}")
        valores[dia] = decimal_ponto(linha["valor"], CASAS_VALOR_MACRO, onde)
    return sorted(valores.items())


class BcbSgsFonte:
    """Séries do SGS integradas ao armazém: pendentes -> baixar -> disponíveis -> normalizar.

    `divulgacoes` dá o calendário de divulgações do IBGE (`IbgeFonte.divulgacoes`), que data o IPCA; só é
    chamado quando há IPCA nos brutos.
    """

    nome = FONTE

    def __init__(
        self,
        armazem: Armazem,
        *,
        calendario: Calendario,
        divulgacoes: Callable[[], DivulgacoesIbge],
        desde: date = INICIO_PADRAO,
        series: tuple[SerieSgs, ...] = SERIES_SGS,
    ):
        self._armazem = armazem
        self._cal = calendario
        self._divulgacoes = divulgacoes
        self._desde = desde
        self._series = {s.chave: s for s in series}
        self._lidos: Lidos[list[tuple[date, Any]]] = Lidos()

    def pendentes(self, ate: date) -> list[ItemDownload]:
        """Anos fechados sem cópia válida e a janela aberta sem a cópia de hoje, de cada série
        (`copias.pendentes_anuais`)."""

        def url(chave: str, janela: Janela) -> str:
            return url_sgs(self._series[chave].codigo, date(janela.inicio, 1, 1), date(janela.fim, 12, 31))

        return pendentes_anuais(self._armazem, FONTE, self._series, self._desde, ate, url, self._ler)

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        return baixar_item(self._armazem, item)

    def disponiveis(self) -> dict[AnoDaConsulta, ResultadoDownload]:
        """A cópia que vale de cada (série, ano) desde `desde` (`copias.anos_que_valem`)."""
        return anos_que_valem(self._armazem, FONTE, self._series, self._desde, self._ler)

    def _ler(self, bruto: ResultadoDownload, copia: Copia) -> list[tuple[date, Any]]:
        return self._lidos.ler(bruto, lambda conteudo: ler_sgs(conteudo, copia, str(bruto.caminho)))

    def normalizar(self, brutos: Mapping[AnoDaConsulta, ResultadoDownload]) -> dict[str, pl.DataFrame]:
        """Tabela `macro` com as séries do SGS, uma cópia por (série, ano) (a que vale)."""
        tem_ipca = any(self._series[c.chave].regra is RegraSgs.IPCA for c in brutos)
        divulgacoes = self._divulgacoes() if tem_ipca else DivulgacoesIbge({})
        partes = [self._linhas(consulta, bruto, divulgacoes) for consulta, bruto in brutos.items()]
        return {MACRO.nome: pl.concat([pl.DataFrame(schema=MACRO.schema), *partes]).sort(MACRO.chave)}

    def _linhas(self, consulta: AnoDaConsulta, bruto: ResultadoDownload, divulgacoes: DivulgacoesIbge) -> pl.DataFrame:
        copia = consulta.copia
        serie = self._series[copia.chave]
        linhas = []
        for dia, valor in self._ler(bruto, copia):
            if dia.year != consulta.ano or dia < self._desde:
                continue
            liberacao = self._liberacao(serie, dia, copia, divulgacoes, str(bruto.caminho))
            if liberacao is not None:
                linhas.append((serie.serie, dia, valor, *liberacao))
        return quadro(MACRO.schema, linhas, fonte=FONTE, carga_id=bruto.carga_id)

    def _liberacao(
        self, serie: SerieSgs, dia: date, copia: Copia, divulgacoes: DivulgacoesIbge, onde: str
    ) -> tuple[date, date, str] | None:
        """(publicado_em, liberado_em, qualidade) do valor de `dia`; None = descartar (meta Selic futura)."""
        if serie.regra is RegraSgs.FIM_DO_DIA:
            return dia, liberado_em(dia, FIM_DO_DIA, self._cal), "original"
        if serie.regra is RegraSgs.META_SELIC:
            hoje = copia.dia or date(copia.fim, 12, 31)
            liberado = liberado_meta_selic(dia, hoje=hoje)
            return None if liberado is None else (dia, liberado, "original")
        if dia.day != 1:
            raise ErroFormatoMacro(f"{onde}: IPCA mensal com data que não é dia 1: {dia}")
        lib = divulgacoes.liberacao(ProdutoIbge.IPCA, fim_do_mes(dia.year, dia.month), self._cal)
        return lib.publicado_em, lib.liberado_em, "aproximado" if lib.aproximada else "original"


# --- Focus ---------------------------------------------------------------------------------------

ENDPOINT_FOCUS = "ExpectativasMercadoAnuais"
CHAVE_FOCUS = f"focus/{ENDPOINT_FOCUS}"
# Nome do indicador no Olinda -> nome canônico em `focus`.
INDICADORES_FOCUS = {"IPCA": "ipca", "Selic": "selic", "PIB Total": "pib", "Câmbio": "cambio"}
BASE_CALCULO = 0
_CAMPOS_FOCUS = (
    "Indicador",
    "IndicadorDetalhe",
    "Data",
    "DataReferencia",
    "Media",
    "Mediana",
    "DesvioPadrao",
    "Minimo",
    "Maximo",
    "numeroRespondentes",
    "baseCalculo",
)
_ESTATISTICAS = {
    "Mediana": "mediana",
    "Media": "media",
    "DesvioPadrao": "desvio",
    "Minimo": "minimo",
    "Maximo": "maximo",
}


def url_focus(ano_inicio: int, ano_fim: int) -> str:
    """Consulta OData das expectativas anuais dos indicadores, coletadas de `ano_inicio` a `ano_fim`."""
    indicadores = " or ".join(f"Indicador eq '{nome}'" for nome in INDICADORES_FOCUS)
    filtro = (
        f"({indicadores}) and baseCalculo eq {BASE_CALCULO} "
        f"and Data ge '{ano_inicio}-01-01' and Data le '{ano_fim}-12-31'"
    )
    parametros = {"$format": "json", "$filter": filtro, "$select": ",".join(_CAMPOS_FOCUS)}
    # Espaço como %20: o Olinda responde HTTP 400 ao `+` (que o httpx usaria em `params=`).
    return f"{Expectativas.BASE_URL}{ENDPOINT_FOCUS}?{urlencode(parametros, quote_via=quote)}"


@dataclass(frozen=True)
class Expectativa:
    indicador: str
    data_coleta: date
    data_referencia: str
    estatisticas: dict[str, Any]  # coluna de `focus` -> Decimal | None
    respondentes: int | None


def ler_focus(conteudo: bytes, copia: Copia, onde: str) -> list[Expectativa]:
    """Expectativas da resposta do Olinda (`value`); indicador desconhecido, outra base de cálculo ou coleta
    fora dos anos da cópia é erro."""
    dados = ler_json(conteudo, onde)
    if not isinstance(dados, dict) or not isinstance(dados.get("value"), list):
        raise ErroFormatoMacro(f"{onde}: esperado um objeto com a lista 'value'")
    return [_expectativa(linha, copia, onde) for linha in dados["value"]]


def _expectativa(linha: Any, copia: Copia, onde: str) -> Expectativa:
    if not isinstance(linha, dict) or not set(_CAMPOS_FOCUS) <= set(linha):
        raise ErroFormatoMacro(f"{onde}: expectativa sem os campos esperados: {linha!r}")
    indicador = INDICADORES_FOCUS.get(linha["Indicador"])
    if indicador is None or linha["IndicadorDetalhe"] is not None or linha["baseCalculo"] != BASE_CALCULO:
        raise ErroFormatoMacro(f"{onde}: expectativa fora da consulta: {linha!r}")
    coleta = data_iso(linha["Data"], onde)
    if not copia.cobre(coleta.year) or not isinstance(linha["DataReferencia"], str):
        raise ErroFormatoMacro(f"{onde}: coleta fora de {copia.inicio}–{copia.fim} ou referência inválida: {linha!r}")
    estatisticas = {
        coluna: None if linha[campo] is None else decimal_exato(linha[campo], CASAS_VALOR_MACRO, onde)
        for campo, coluna in _ESTATISTICAS.items()
    }
    respondentes = linha["numeroRespondentes"]
    if respondentes is not None and (isinstance(respondentes, bool) or not isinstance(respondentes, int)):
        raise ErroFormatoMacro(f"{onde}: numeroRespondentes não inteiro: {respondentes!r}")
    return Expectativa(indicador, coleta, linha["DataReferencia"], estatisticas, respondentes)


class BcbFocusFonte:
    """Expectativas Focus integradas ao armazém: pendentes -> baixar -> disponíveis -> normalizar."""

    nome = FONTE

    def __init__(self, armazem: Armazem, *, calendario: Calendario, desde: date = INICIO_PADRAO):
        self._armazem = armazem
        self._cal = calendario
        self._desde = desde
        self._lidos: Lidos[list[Expectativa]] = Lidos()

    def pendentes(self, ate: date) -> list[ItemDownload]:
        """Anos fechados sem cópia válida e a janela aberta sem a cópia de hoje (`copias.pendentes_anuais`)."""

        def url(_: str, janela: Janela) -> str:
            return url_focus(janela.inicio, janela.fim)

        return pendentes_anuais(self._armazem, FONTE, (CHAVE_FOCUS,), self._desde, ate, url, self._ler)

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        return baixar_item(self._armazem, item)

    def disponiveis(self) -> dict[AnoDaConsulta, ResultadoDownload]:
        """A cópia que vale de cada ano de coleta desde `desde` (`copias.anos_que_valem`)."""
        return anos_que_valem(self._armazem, FONTE, (CHAVE_FOCUS,), self._desde, self._ler)

    def _ler(self, bruto: ResultadoDownload, copia: Copia) -> list[Expectativa]:
        return self._lidos.ler(bruto, lambda conteudo: ler_focus(conteudo, copia, str(bruto.caminho)))

    def normalizar(self, brutos: Mapping[AnoDaConsulta, ResultadoDownload]) -> dict[str, pl.DataFrame]:
        """Tabela `focus` (coletas desde `desde`), uma cópia por ano de coleta (a que vale)."""
        partes = [self._linhas(consulta, bruto) for consulta, bruto in brutos.items()]
        return {FOCUS.nome: pl.concat([pl.DataFrame(schema=FOCUS.schema), *partes]).sort(FOCUS.chave)}

    def _linhas(self, consulta: AnoDaConsulta, bruto: ResultadoDownload) -> pl.DataFrame:
        linhas: list[tuple[Any, ...]] = []
        publicacoes: dict[date, date] = {}  # muitas expectativas por coleta: calcula uma vez por dia
        for e in self._ler(bruto, consulta.copia):
            if e.data_coleta.year != consulta.ano or e.data_coleta < self._desde:
                continue
            if e.data_coleta not in publicacoes:
                publicacoes[e.data_coleta] = publicacao_focus(e.data_coleta, self._cal)
            publicado = publicacoes[e.data_coleta]
            linhas.append(
                (
                    e.indicador,
                    e.data_coleta,
                    e.data_referencia,
                    *(e.estatisticas[c] for c in _ESTATISTICAS.values()),
                    e.respondentes,
                    publicado,
                    liberado_em(publicado, HORA_FOCUS, self._cal),
                    "original",
                )
            )
        return quadro(FOCUS.schema, linhas, fonte=FONTE, carga_id=bruto.carga_id)


if TYPE_CHECKING:
    _sgs_conforme: type[Fonte[AnoDaConsulta]] = BcbSgsFonte
    _focus_conforme: type[Fonte[AnoDaConsulta]] = BcbFocusFonte
