"""Fonte `tesouro`: preços e taxas históricos do Tesouro Direto -> tabela `curva` (curva de juros, RF-21).

Bruto: `PrecoTaxaTesouroDireto.csv` do Tesouro Transparente (CKAN), o histórico inteiro de 31/12/2004 até
D-1 num CSV só (`;`, vírgula decimal, datas `dd/mm/aaaa`; colunas em `CABECALHO`). O arquivo se
sobrescreve, então a fonte guarda uma cópia datada a cada carga (`tesouro/PrecoTaxaTesouroDireto_AAAA-MM-DD.csv`)
e normaliza a mais recente que está no disco e é válida.

Linhas: uma por (Data Base, título, vencimento), com as taxas (% a.a.) e os PUs da manhã. A taxa da Data
Base só é usada depois do pregão (techspec: "Tesouro / ANBIMA: Data Base, fim do dia -> próximo pregão"),
`liberado_em(data, FIM_DO_DIA)`; `qualidade='original'`.
"""

from __future__ import annotations

import io
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

import polars as pl

from mercado.fontes import ItemDownload, baixar_item
from mercado.fontes.copias import Lidos, copias_que_valem
from mercado.fontes.formato_macro import ErroFormatoMacro, serie_decimal_virgula
from mercado.raw.armazem import Armazem, ResultadoDownload
from mercado.regras.calendario import Calendario
from mercado.regras.liberacao import FIM_DO_DIA, liberado_em
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import TIPO_QUALIDADE, quadro

if TYPE_CHECKING:
    from mercado.fontes import Fonte

log = logging.getLogger(__name__)

FONTE = "tesouro"
INICIO_PADRAO = date(2010, 1, 1)
TABELA = REGISTRO["curva"]
URL = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/resource/"
    "796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv"
)
NOME = "PrecoTaxaTesouroDireto.csv"  # também a única consulta da fonte (a chave de `disponiveis`)
CABECALHO = {
    "Tipo Titulo": "titulo",
    "Data Vencimento": "vencimento",
    "Data Base": "data",
    "Taxa Compra Manha": "taxa_compra",
    "Taxa Venda Manha": "taxa_venda",
    "PU Compra Manha": "pu_compra",
    "PU Venda Manha": "pu_venda",
    "PU Base Manha": "pu_base",
}

_CAMINHO = re.compile(rf"^{FONTE}/PrecoTaxaTesouroDireto_(\d{{4}}-\d{{2}}-\d{{2}})\.csv$")


@dataclass(frozen=True, order=True)
class CopiaTesouro:
    """A cópia datada do CSV baixada em `dia`."""

    dia: date

    @classmethod
    def do_caminho(cls, caminho: str) -> CopiaTesouro | None:
        casamento = _CAMINHO.fullmatch(caminho)
        return None if casamento is None else cls(date.fromisoformat(casamento.group(1)))


def ler_tesouro(conteudo: bytes, onde: str) -> pl.DataFrame:
    """O CSV com as colunas renomeadas (`CABECALHO`), datas e números convertidos sem arredondar."""
    texto = conteudo.decode("latin-1")  # o arquivo é ASCII hoje; latin-1 nunca falha e preserva os bytes
    try:
        bruto = pl.read_csv(io.StringIO(texto), separator=";", infer_schema=False)
    except pl.exceptions.PolarsError as erro:
        raise ErroFormatoMacro(f"{onde}: CSV ilegível: {erro}") from erro
    if bruto.columns != list(CABECALHO):
        raise ErroFormatoMacro(f"{onde}: cabeçalho {bruto.columns} em vez de {list(CABECALHO)}")
    df = bruto.rename(CABECALHO)
    try:
        df = df.with_columns(pl.col("data", "vencimento").str.strip_chars().str.to_date("%d/%m/%Y", strict=True))
    except pl.exceptions.PolarsError as erro:
        raise ErroFormatoMacro(f"{onde}: data fora do formato dd/mm/aaaa: {erro}") from erro
    numeros = {c: TABELA.schema[c] for c in ("taxa_compra", "taxa_venda", "pu_compra", "pu_venda", "pu_base")}
    df = df.with_columns(
        serie_decimal_virgula(df[c], tipo, onde)  # type: ignore[arg-type]
        for c, tipo in numeros.items()
    )
    if df["titulo"].null_count() or df["titulo"].str.strip_chars().eq("").any():
        raise ErroFormatoMacro(f"{onde}: linha sem Tipo Titulo")
    return df.select("data", "titulo", "vencimento", *numeros)


class TesouroFonte:
    """Tesouro Direto integrado ao armazém: pendentes -> baixar -> disponíveis -> normalizar."""

    nome = FONTE

    def __init__(self, armazem: Armazem, *, calendario: Calendario, desde: date = INICIO_PADRAO):
        self._armazem = armazem
        self._cal = calendario
        self._desde = desde
        self._lidos: Lidos[pl.DataFrame] = Lidos()

    def pendentes(self, ate: date) -> list[ItemDownload]:
        """A cópia de hoje, se ainda não foi baixada (o CSV se sobrescreve; `ate` não muda nada)."""
        if self._armazem.tem_ok(FONTE, URL, NOME, datado=True):
            return []
        return [ItemDownload(FONTE, URL, NOME, datado=True)]

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        return baixar_item(self._armazem, item)

    def disponiveis(self) -> dict[str, ResultadoDownload]:
        """A cópia que vale (`{NOME: bruto}`): a mais recente no disco e válida (sem nenhuma válida, a mais
        recente no disco)."""
        escolhidas = copias_que_valem(
            self._armazem,
            FONTE,
            do_caminho=CopiaTesouro.do_caminho,
            consultas=lambda copia: (NOME,),
            preferencia=lambda copia: -copia.dia.toordinal(),
            valida=lambda bruto, _: self._ler(bruto),
        )
        return {consulta: bruto for consulta, (_, bruto) in escolhidas.items()}

    def normalizar(self, brutos: Mapping[str, ResultadoDownload]) -> dict[str, pl.DataFrame]:
        """Tabela `curva` (Data Base desde `desde`) da cópia que vale (`brutos[NOME]`)."""
        bruto = brutos.get(NOME)
        if bruto is None:
            return {TABELA.nome: pl.DataFrame(schema=TABELA.schema)}
        df = self._ler(bruto).filter(pl.col("data") >= self._desde)
        liberacao = {d: liberado_em(d, FIM_DO_DIA, self._cal) for d in df["data"].unique().to_list()}
        df = df.with_columns(
            pl.col("data").alias("publicado_em"),
            pl.col("data").replace_strict(liberacao, return_dtype=pl.Date()).alias("liberado_em"),
            pl.lit("original", dtype=TIPO_QUALIDADE).alias("qualidade"),
        )
        return {TABELA.nome: quadro(TABELA.schema, df, fonte=FONTE, carga_id=bruto.carga_id).sort(TABELA.chave)}

    def _ler(self, bruto: ResultadoDownload) -> pl.DataFrame:
        """O CSV interpretado (uma vez por bruto: a validação de `disponiveis` e a normalização dividem)."""
        return self._lidos.ler(bruto, lambda conteudo: ler_tesouro(conteudo, str(bruto.caminho)))


if TYPE_CHECKING:
    _conforme: type[Fonte[str]] = TesouroFonte
