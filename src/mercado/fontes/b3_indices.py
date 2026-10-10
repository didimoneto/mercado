"""Fonte `b3_indices`: histórico diário dos índices da B3 (IBOV, IFIX, setoriais) -> tabela `indices`.

Serviço `indexStatisticsProxy/IndexCall/GetPortfolioDay` (não documentado; docs/fontes-de-dados.md): um
índice e um ano por chamada. A resposta é uma matriz dia × mês: `results` tem uma linha por dia do mês
(`day` 1..31) e as colunas `rateValue1`..`rateValue12` com o fechamento de cada mês (nulo sem pregão);
`min`/`max` são agregados do ano e ficam de fora. Ano em que o índice não existia vem com `results` nulo
(zero linhas).

Brutos (`raw/b3_indices/<INDICE>/<ano>.json`):

- ano fechado (anterior ao ano de `ate`): uma cópia só, imutável, baixada depois do fim do ano;
- ano corrente: cópia datada a cada carga (`<ano>_AAAA-MM-DD.json`). Dela só entram os pregões
  **anteriores** ao dia da cópia: o valor do próprio dia pode ser parcial (baixado durante o pregão) e
  entra pela cópia do dia seguinte.

De cada (índice, ano) vale a cópia do ano fechado; sem ela (ou se ela sumiu do disco ou está fora do
formato), a cópia datada mais recente que está no disco e é válida (`B3IndicesFonte.disponiveis`).

Linhas: `data`, `indice`, `valor` (pontos, `Decimal(18, 2)`), publicadas e liberadas no próprio pregão
(`mercado.regras.liberacao.expr_liberado_no_pregao`), `qualidade` = `original`, `carga_id` do bruto.
"""

from __future__ import annotations

import calendar
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any

import polars as pl

from mercado.fontes import ItemDownload, baixar_item
from mercado.fontes.b3_json import ErroFormatoB3, ler_json, numero_br, url_b3
from mercado.raw.armazem import Armazem, LinhaManifesto, ResultadoDownload
from mercado.regras.liberacao import expr_liberado_no_pregao
from mercado.tabelas.escrita import ParticaoInvalida, escrever_tabelas
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import TIPO_QUALIDADE, SchemaInvalido

if TYPE_CHECKING:
    from mercado.fontes import Fonte

log = logging.getLogger(__name__)

FONTE = "b3_indices"
SERVICO = "indexStatisticsProxy/IndexCall/GetPortfolioDay"
INICIO_PADRAO = date(2010, 1, 1)
TABELA = REGISTRO["indices"]

_CAMINHO = re.compile(rf"^{FONTE}/([A-Z0-9]+)/(\d{{4}})(?:_(\d{{4}}-\d{{2}}-\d{{2}}))?\.json$")


@dataclass(frozen=True, order=True)
class ArquivoIndice:
    """Um ano de um índice: a cópia do ano fechado (`dia` None) ou a cópia datada de `dia`."""

    indice: str
    ano: int
    dia: date | None = None

    @property
    def url(self) -> str:
        return url_b3(SERVICO, {"index": self.indice, "language": "pt-br", "year": str(self.ano)})

    @property
    def nome(self) -> str:
        """Nome pedido ao armazém (a cópia datada ganha a data no nome pelo próprio armazém)."""
        return f"{self.indice}/{self.ano}.json"

    @classmethod
    def do_caminho(cls, caminho: str) -> ArquivoIndice | None:
        """`b3_indices/IBOV/2024.json` -> (IBOV, 2024); `.../2026_2026-10-09.json` -> cópia de 09/10."""
        casamento = _CAMINHO.fullmatch(caminho)
        if casamento is None:
            return None
        indice, ano, dia = casamento.groups()
        return cls(indice, int(ano), date.fromisoformat(dia) if dia else None)


def ler_matriz(conteudo: bytes, indice: str, ano: int, onde: str) -> list[tuple[date, Decimal]]:
    """(data, valor) de cada célula preenchida da matriz dia × mês, em ordem de data."""
    dados = ler_json(conteudo, onde)
    if not isinstance(dados, dict) or "results" not in dados:
        raise ErroFormatoB3(f"{onde}: esperado um objeto com 'results'")
    linhas = dados["results"]
    if linhas is None:
        log.info("%s: %s sem dados em %d", FONTE, indice, ano)
        return []
    if not isinstance(linhas, list):
        raise ErroFormatoB3(f"{onde}: 'results' não é lista")
    valores: dict[date, Decimal] = {}
    for linha in linhas:
        valores.update(_celulas(linha, ano, onde))
    return sorted(valores.items())


def _celulas(linha: Any, ano: int, onde: str) -> Iterable[tuple[date, Decimal]]:
    if not isinstance(linha, dict) or not isinstance(linha.get("day"), int) or not 1 <= linha["day"] <= 31:
        raise ErroFormatoB3(f"{onde}: linha da matriz sem 'day' entre 1 e 31: {linha!r}")
    dia = linha["day"]
    for mes in range(1, 13):
        valor = numero_br(_texto(linha.get(f"rateValue{mes}"), onde))
        if valor is None:
            continue
        if dia > calendar.monthrange(ano, mes)[1]:
            raise ErroFormatoB3(f"{onde}: valor em data inexistente {dia:02d}/{mes:02d}/{ano}")
        if valor <= 0:
            raise ErroFormatoB3(f"{onde}: valor não positivo em {dia:02d}/{mes:02d}/{ano}: {valor}")
        yield date(ano, mes, dia), valor


def _texto(valor: Any, onde: str) -> str | None:
    if valor is not None and not isinstance(valor, str):
        raise ErroFormatoB3(f"{onde}: valor de índice não é texto: {valor!r}")
    return valor


def _prioridade(arquivo: ArquivoIndice) -> tuple[bool, int]:
    """Ordem de preferência entre as cópias de um (índice, ano): a do ano fechado (sem data) primeiro,
    depois as datadas, da mais nova para a mais antiga."""
    return (arquivo.dia is not None, -(arquivo.dia or date.min).toordinal())


@dataclass
class ResumoIndices:
    """O que uma carga de índices fez (log e, na Tarefa 8.0, relatório de qualidade)."""

    baixados: list[ResultadoDownload] = field(default_factory=list)
    falhas: list[ResultadoDownload] = field(default_factory=list)
    anos_gravados: list[int] = field(default_factory=list)
    linhas: int = 0
    erros: dict[int, str] = field(default_factory=dict)  # ano -> motivo (o ano não foi regravado)


class B3IndicesFonte:
    """Índices da B3 integrados ao armazém: pendentes -> baixar -> disponíveis -> normalizar."""

    nome = FONTE

    def __init__(self, armazem: Armazem, *, indices: tuple[str, ...], desde: date = INICIO_PADRAO):
        self._armazem = armazem
        self._indices = indices
        self._desde = desde

    def esperados(self, ate: date) -> list[ArquivoIndice]:
        """(índice, ano) de `desde` até o ano de `ate`; o ano de `ate` é o corrente (cópia datada)."""
        return [ArquivoIndice(i, ano) for i in self._indices for ano in range(self._desde.year, ate.year + 1)]

    def pendentes(self, ate: date) -> list[ItemDownload]:
        """Anos fechados sem cópia e o ano corrente sem a cópia de hoje."""
        itens = []
        for arquivo in self.esperados(ate):
            corrente = arquivo.ano == ate.year
            if not self._armazem.tem_ok(FONTE, arquivo.url, arquivo.nome, datado=corrente):
                itens.append(ItemDownload(FONTE, arquivo.url, arquivo.nome, datado=corrente))
        return itens

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        return baixar_item(self._armazem, item)

    def disponiveis(self) -> dict[ArquivoIndice, ResultadoDownload]:
        """A cópia que vale de cada (índice, ano) configurado, desde `desde`: uma por (índice, ano).

        Na ordem de `_prioridade` (a do ano fechado; depois as datadas, da mais nova para a mais antiga),
        confere cada cópia com o disco e valida o formato (`ler_matriz`) até achar uma boa: as demais nem
        são conferidas, então o custo não cresce com as cópias datadas que se acumulam. Uma cópia fora do
        formato é pulada (como em `B3ProventosFonte`); se nenhuma é válida, vale a primeira que está no
        disco, para `carregar_indices` registrar o motivo e não regravar o ano.
        """
        por_ano: dict[tuple[str, int], dict[ArquivoIndice, LinhaManifesto]] = defaultdict(dict)
        for linha in self._armazem.manifesto(FONTE):
            if not linha.ok:
                continue
            arquivo = ArquivoIndice.do_caminho(linha.caminho)
            if arquivo is None:
                log.warning("%s: bruto com nome inesperado ignorado: %s", FONTE, linha.caminho)
                continue
            if arquivo.indice in self._indices and arquivo.ano >= self._desde.year:
                # uma linha por cópia basta: `conferir` já usa a última linha ok do caminho
                por_ano[(arquivo.indice, arquivo.ano)].setdefault(arquivo, linha)
        brutos: dict[ArquivoIndice, ResultadoDownload] = {}
        for copias in por_ano.values():
            escolhida = self._copia_que_vale(copias)
            if escolhida is not None:
                brutos[escolhida[0]] = escolhida[1]
        return brutos

    def _copia_que_vale(
        self, copias: Mapping[ArquivoIndice, LinhaManifesto]
    ) -> tuple[ArquivoIndice, ResultadoDownload] | None:
        """A primeira cópia (na ordem de `_prioridade`) no disco e válida; sem nenhuma válida, a primeira no
        disco; None se nenhuma está no disco."""
        reserva: tuple[ArquivoIndice, ResultadoDownload] | None = None
        for arquivo in sorted(copias, key=_prioridade):
            bruto = self._armazem.conferir(copias[arquivo])
            if bruto is None:
                continue  # o armazém já avisou que o bruto sumiu ou mudou no disco
            try:
                ler_matriz(bruto.caminho.read_bytes(), arquivo.indice, arquivo.ano, str(bruto.caminho))
            except ErroFormatoB3 as erro:
                log.warning("%s: cópia fora do formato pulada: %s", FONTE, erro)
                reserva = reserva or (arquivo, bruto)
                continue
            return arquivo, bruto
        return reserva

    def normalizar(self, brutos: Mapping[ArquivoIndice, ResultadoDownload]) -> dict[str, pl.DataFrame]:
        """Tabela `indices` com os brutos recebidos, que devem ter uma cópia só por (índice, ano) (a que
        vale, escolhida por `disponiveis`); mais de uma é erro de uso (`ValueError`)."""
        contagem = Counter((arquivo.indice, arquivo.ano) for arquivo in brutos)
        repetidos = sorted(chave for chave, n in contagem.items() if n > 1)
        if repetidos:
            raise ValueError(f"{FONTE}: mais de uma cópia por (índice, ano) em {repetidos}")
        partes = [self._linhas(arquivo, bruto) for arquivo, bruto in brutos.items()]
        if not partes:
            return {TABELA.nome: pl.DataFrame(schema=TABELA.schema)}
        return {TABELA.nome: pl.concat(partes).sort(TABELA.chave)}

    @staticmethod
    def _linhas(arquivo: ArquivoIndice, bruto: ResultadoDownload) -> pl.DataFrame:
        valores = ler_matriz(bruto.caminho.read_bytes(), arquivo.indice, arquivo.ano, str(bruto.caminho))
        if arquivo.dia is not None:
            valores = [(d, v) for d, v in valores if d < arquivo.dia]
        df = pl.DataFrame(
            {"data": [d for d, _ in valores], "valor": [v for _, v in valores]},
            schema={"data": pl.Date(), "valor": TABELA.schema["valor"]},
        )
        return df.select(
            "data",
            pl.lit(arquivo.indice).alias("indice"),
            "valor",
            pl.col("data").alias("publicado_em"),
            expr_liberado_no_pregao(pl.col("data")).alias("liberado_em"),
            pl.lit("original", dtype=TIPO_QUALIDADE).alias("qualidade"),
            pl.lit(FONTE).alias("fonte"),
            pl.lit(bruto.carga_id).alias("carga_id"),
        )


if TYPE_CHECKING:
    _conforme: type[Fonte[ArquivoIndice]] = B3IndicesFonte


def carregar_indices(fonte: B3IndicesFonte, raiz_parquet: Path, ate: date) -> ResumoIndices:
    """Baixa o que falta até `ate` e regrava, ano a ano, as partições de `indices`.

    Um ano com bruto fora do formato ou com linhas que não viram partição válida não é regravado (o
    erro vai para `ResumoIndices.erros`; a partição gravada continua intacta) e a carga segue.
    """
    resumo = ResumoIndices()
    for item in fonte.pendentes(ate):
        resultado = fonte.baixar(item)
        (resumo.baixados if resultado.ok else resumo.falhas).append(resultado)
    por_ano: dict[int, dict[ArquivoIndice, ResultadoDownload]] = defaultdict(dict)
    for arquivo, bruto in fonte.disponiveis().items():
        por_ano[arquivo.ano][arquivo] = bruto
    for ano in sorted(por_ano):
        try:
            tabelas = fonte.normalizar(por_ano[ano])
            escrever_tabelas(tabelas, raiz_parquet, anos=[ano])
        except (ErroFormatoB3, ParticaoInvalida, SchemaInvalido, OSError) as erro:
            log.error("%s %d não regravado: %s", FONTE, ano, erro)
            resumo.erros[ano] = str(erro)
            continue
        resumo.anos_gravados.append(ano)
        resumo.linhas += tabelas[TABELA.nome].height
        log.info("%s %d: %d linhas", FONTE, ano, tabelas[TABELA.nome].height)
    return resumo
