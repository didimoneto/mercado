"""Partes comuns das fontes da CVM: os ZIPs anuais de `dados.cvm.gov.br` e a leitura dos CSVs deles.

Os dados abertos das companhias (`CIA_ABERTA/DOC/<CONJUNTO>/DADOS/<conjunto>_cia_aberta_<ano>.zip`; licença
ODbL) vêm num ZIP por ano: DFP (desde 2010), ITR (desde 2011), FCA (desde 2010) e IPE (desde 2003; a base usa
desde 2010). A CVM regrava esses ZIPs toda semana (reapresentações sobrescrevem os números, entregas novas
entram no ano corrente), então:

- ano **recente** (o ano de `ate` e o anterior, `ano_recente`): cópia datada a cada carga
  (`<conjunto>/<conjunto>_cia_aberta_<ano>_AAAA-MM-DD.zip`), que dá vintages exatos daqui em diante;
- ano **antigo**: uma cópia só, sem data, baixada uma vez. Reapresentações tardias de anos antigos só entram
  se essa cópia for apagada (fica para a atualização incremental, Tarefa 9.0).

De cada (conjunto, ano) vale a cópia sem data; sem ela, a datada mais recente; uma cópia que não está no disco
ou não é o ZIP esperado (não contém o CSV índice do ano) é pulada (`ZipsAnuaisCvm.disponiveis`). Os CSVs
são lidos do ZIP em memória (`Armazem.ler_do_zip`, com os limites de segurança da extração): só os usados,
sem extrair as DMPL de centenas de MB.

Os CSVs são latin-1, separados por `;`, sem aspas (há `"` soltas em textos do IPE: o leitor não trata aspas)
e com CRLF. Tudo é lido como texto e convertido explicitamente (`ler_csv_cvm`).
"""

from __future__ import annotations

import io
import logging
import re
from abc import ABC, abstractmethod
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import ClassVar

import polars as pl

from mercado.fontes import ItemDownload, baixar_item
from mercado.raw.armazem import Armazem, LinhaManifesto, ResultadoDownload
from mercado.raw.extracao import ZipRecusado
from mercado.regras.calendario import Calendario
from mercado.regras.liberacao import liberacoes_por_data, liberado_entrega_cvm
from mercado.tabelas.registro import REGISTRO, Tabela
from mercado.tabelas.schemas import (
    CAPITAL,
    COLUNAS_COMUNS,
    COLUNAS_DE_ORIGEM,
    DEMONSTRACOES,
    TIPO_QUALIDADE,
    quadro,
)

log = logging.getLogger(__name__)

URL_DADOS = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC"
_CAMINHO = re.compile(r"^([a-z_]+)/([A-Z]+)/([a-z]+)_cia_aberta_(\d{4})(?:_(\d{4}-\d{2}-\d{2}))?\.zip$")
_CNPJ = re.compile(r"^\d{14}$")

SALDOS = ("BPA", "BPP")  # demonstrações de saldo (sem DT_INI_EXERC)
COM_TRIMESTRE = ("DRE",)  # só a DRE do ITR traz o trimestre isolado além do acumulado

# Colunas próprias (sem as comuns e sem `id_doc`, que vem do índice) das contas e da composição do capital lidas de
# um documento, CSV ou XML, nos tipos do schema canônico.
_SEM_DOCUMENTO = {*COLUNAS_COMUNS, "id_doc"}
SCHEMA_CONTAS = pl.Schema({c: t for c, t in DEMONSTRACOES.items() if c not in _SEM_DOCUMENTO})
SCHEMA_CAPITAL_DOCUMENTO = pl.Schema({c: t for c, t in CAPITAL.items() if c not in _SEM_DOCUMENTO})
# O índice de um ZIP DFP/ITR (uma linha por versão entregue): a identificação da versão nos tipos de `demonstracoes`.
SCHEMA_INDICE = pl.Schema(
    {
        **{c: DEMONSTRACOES[c] for c in ("cnpj", "tipo", "dt_refer", "versao", "id_doc")},
        "dt_receb": DEMONSTRACOES["publicado_em"],
        "denominacao": pl.String(),
    }
)


class ErroFormatoCvm(ValueError):
    """Um arquivo da CVM fora do formato esperado (CSV sem coluna, data ou número inválido...)."""


@dataclass(frozen=True)
class Conjunto:
    """Um conjunto de dados abertos da CVM (DFP, ITR, FCA, IPE), o primeiro ano usado e a fonte que o baixa."""

    nome: str  # DFP, ITR, FCA, IPE (maiúsculas, como na URL)
    inicio: int
    fonte: str

    @property
    def prefixo(self) -> str:
        """`dfp_cia_aberta` (prefixo dos arquivos dentro e fora do ZIP)."""
        return f"{self.nome.lower()}_cia_aberta"

    def csv(self, ano: int, parte: str | None = None) -> str:
        """Nome de um CSV do ZIP: `dfp_cia_aberta_2025.csv` (índice) ou `dfp_cia_aberta_DRE_con_2025.csv`."""
        return f"{self.prefixo}_{ano}.csv" if parte is None else f"{self.prefixo}_{parte}_{ano}.csv"


@dataclass(frozen=True, order=True)
class ArquivoAnual:
    """A cópia de um ano de um conjunto: sem data (ano antigo, `dia` None) ou a cópia datada de `dia`."""

    conjunto: str
    ano: int
    dia: date | None = None

    @property
    def url(self) -> str:
        return f"{URL_DADOS}/{self.conjunto}/DADOS/{self.conjunto.lower()}_cia_aberta_{self.ano}.zip"

    @property
    def nome(self) -> str:
        """Nome pedido ao armazém (a cópia datada ganha a data no nome pelo próprio armazém)."""
        return f"{self.conjunto}/{self.conjunto.lower()}_cia_aberta_{self.ano}.zip"

    @classmethod
    def do_caminho(cls, fonte: str, caminho: str) -> ArquivoAnual | None:
        """`cvm_demonstracoes/DFP/dfp_cia_aberta_2025_2026-10-10.zip` -> (DFP, 2025, 10/10/2026)."""
        casamento = _CAMINHO.fullmatch(caminho)
        if casamento is None or casamento.group(1) != fonte:
            return None
        _, conjunto, prefixo, ano, dia = casamento.groups()
        if prefixo != conjunto.lower():
            return None
        return cls(conjunto, int(ano), date.fromisoformat(dia) if dia else None)


def ano_recente(ano: int, ate: date) -> bool:
    """Ano que a CVM ainda mexe com frequência (o de `ate` e o anterior): cópia datada a cada carga."""
    return ano >= ate.year - 1


def _prioridade(arquivo: ArquivoAnual) -> tuple[bool, int]:
    """A cópia sem data primeiro (baixada depois que o ano ficou antigo); depois as datadas, da mais nova à
    mais antiga."""
    return (arquivo.dia is not None, -(arquivo.dia or date.min).toordinal())


class ZipsAnuaisCvm:
    """Os ZIPs anuais de alguns conjuntos da CVM no armazém: o que falta, baixar e a cópia que vale por ano."""

    def __init__(self, armazem: Armazem, fonte: str, conjuntos: Sequence[Conjunto], *, desde: int | None = None):
        if any(c.fonte != fonte for c in conjuntos):
            raise ValueError(f"todos os conjuntos precisam ser da fonte {fonte}")
        self._armazem = armazem
        self._fonte = fonte
        self._conjuntos = {c.nome: c for c in conjuntos}
        self._desde = desde

    def anos(self, conjunto: Conjunto, ate: date) -> range:
        inicio = conjunto.inicio if self._desde is None else max(conjunto.inicio, self._desde)
        return range(inicio, ate.year + 1)

    def pendentes(self, ate: date) -> list[ItemDownload]:
        """Anos antigos sem cópia e anos recentes sem a cópia de hoje."""
        itens = []
        for conjunto in self._conjuntos.values():
            for ano in self.anos(conjunto, ate):
                arquivo = ArquivoAnual(conjunto.nome, ano)
                datado = ano_recente(ano, ate)
                if not self._armazem.tem_ok(self._fonte, arquivo.url, arquivo.nome, datado=datado):
                    itens.append(ItemDownload(self._fonte, arquivo.url, arquivo.nome, datado=datado))
        return itens

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        return baixar_item(self._armazem, item)

    def disponiveis(self) -> dict[ArquivoAnual, ResultadoDownload]:
        """A cópia que vale de cada (conjunto, ano): no disco e com o CSV índice do ano dentro do ZIP.

        Confere na ordem de `_prioridade` e para na primeira boa (o custo não cresce com as cópias datadas
        acumuladas). Uma cópia que não é o ZIP esperado é pulada com aviso.
        """
        por_ano: dict[tuple[str, int], dict[ArquivoAnual, LinhaManifesto]] = defaultdict(dict)
        for linha in self._armazem.manifesto(self._fonte):
            if not linha.ok:
                continue
            arquivo = ArquivoAnual.do_caminho(self._fonte, linha.caminho)
            if arquivo is None:
                log.warning("%s: bruto com nome inesperado ignorado: %s", self._fonte, linha.caminho)
                continue
            conjunto = self._conjuntos.get(arquivo.conjunto)
            if conjunto is None or arquivo.ano not in self.anos(conjunto, date(arquivo.ano, 12, 31)):
                continue
            por_ano[(arquivo.conjunto, arquivo.ano)].setdefault(arquivo, linha)
        brutos: dict[ArquivoAnual, ResultadoDownload] = {}
        for (nome, ano), copias in sorted(por_ano.items()):
            indice = self._conjuntos[nome].csv(ano)
            for arquivo in sorted(copias, key=_prioridade):
                bruto = self._armazem.conferir(copias[arquivo])
                if bruto is None:
                    continue  # o armazém já avisou que o bruto sumiu ou mudou no disco
                if not self._zip_com(bruto, indice):
                    log.warning("%s: cópia sem %s pulada: %s", self._fonte, indice, bruto.caminho)
                    continue
                brutos[arquivo] = bruto
                break
        return brutos

    def ler_csv(self, bruto: ResultadoDownload, nome: str, colunas: Sequence[str]) -> pl.DataFrame:
        """O CSV `nome` do ZIP (lido em memória pelo armazém, com os limites de segurança; ver `ler_csv_cvm`).
        Entrada ausente ou ZIP recusado viram `ErroFormatoCvm`."""
        try:
            conteudo = self._armazem.ler_do_zip(bruto, nome)
        except ZipRecusado as erro:
            raise ErroFormatoCvm(str(erro)) from erro
        return ler_csv_cvm(conteudo, colunas, f"{bruto.caminho.name}/{nome}")

    def tem_csv(self, bruto: ResultadoDownload, nome: str) -> bool:
        """Se o ZIP tem o CSV `nome` (ex.: a composição do capital, que só existe desde 2020)."""
        return nome in self._armazem.listar_zip(bruto)

    def _zip_com(self, bruto: ResultadoDownload, nome: str) -> bool:
        try:
            return nome in self._armazem.listar_zip(bruto)
        except ZipRecusado:
            return False


def ler_csv_cvm(conteudo: bytes, colunas: Sequence[str], onde: str) -> pl.DataFrame:
    """As `colunas` de um CSV da CVM, todas como texto (vazio = nulo), sem linhas repetidas por inteiro (o IPE
    repete linhas idênticas).

    Coluna ausente é `ErroFormatoCvm`. Texto em latin-1, decodificado de fato (`ÚLTIMO` precisa do `Ú`).
    """
    try:
        df = pl.read_csv(
            io.BytesIO(conteudo.decode("latin-1").encode("utf-8")),
            separator=";",
            quote_char=None,
            infer_schema=False,
        )
    except pl.exceptions.PolarsError as erro:
        raise ErroFormatoCvm(f"{onde}: CSV ilegível ({erro})") from erro
    faltando = [c for c in colunas if c not in df.columns]
    if faltando:
        raise ErroFormatoCvm(f"{onde}: faltam as colunas {faltando}")
    return df.select(colunas).unique(maintain_order=True)


def conferir_cnpjs(df: pl.DataFrame, coluna: str, origem: str) -> None:
    """Levanta `ErroFormatoCvm` se algum CNPJ da coluna não tiver 14 dígitos."""
    invalidos = df.filter(~pl.col(coluna).str.contains(_CNPJ.pattern) | pl.col(coluna).is_null())
    if invalidos.height:
        exemplo = invalidos[coluna].head(3).to_list()
        raise ErroFormatoCvm(f"{origem}: {invalidos.height} CNPJ(s) inválido(s), ex.: {exemplo}")


def data_iso(coluna: str, origem: str) -> pl.Expr:
    """Texto `AAAA-MM-DD` -> Date (nulo continua nulo; texto inválido levanta na coleta)."""
    return pl.col(coluna).str.to_date("%Y-%m-%d", strict=True).alias(origem)


def com_liberacao(df: pl.DataFrame, cal: Calendario) -> pl.DataFrame:
    """`liberado_em` = próximo pregão após `publicado_em` (data de entrega na CVM, sem hora)."""
    return df.with_columns(
        liberacoes_por_data(df["publicado_em"], lambda d: liberado_entrega_cvm(d, cal)).alias("liberado_em")
    )


def finalizar_cvm(schema: pl.Schema, df: pl.DataFrame, *, fonte: str, carga_id: str, cal: Calendario) -> pl.DataFrame:
    """Linhas lidas de um bruto da CVM (colunas próprias + `publicado_em`, em qualquer ordem) -> schema canônico:
    `qualidade='original'` se ainda não houver, `liberado_em` (`com_liberacao`), `fonte` e `carga_id` (`quadro`)."""
    if "qualidade" not in df.columns:
        df = df.with_columns(pl.lit("original", dtype=TIPO_QUALIDADE).alias("qualidade"))
    df = com_liberacao(df, cal)
    return quadro(schema, df.select(c for c in schema if c not in COLUNAS_DE_ORIGEM), fonte=fonte, carga_id=carga_id)


def juntar(partes: Sequence[pl.DataFrame], schema: pl.Schema) -> pl.DataFrame:
    """As partes concatenadas, ou uma tabela vazia no `schema` se não houver nenhuma."""
    return pl.concat(partes) if partes else pl.DataFrame(schema=schema)


def uma_linha_por_conta(contas: pl.DataFrame) -> tuple[pl.DataFrame, int]:
    """Uma linha por conta (chave de `demonstracoes` sem `id_doc`) e quantas linhas repetidas saíram.

    A CVM publica, às vezes, a mesma conta duas vezes no mesmo documento (conta livre com duas descrições, em
    geral com valor zero). Fica a de menor (descrição, valor), a mesma regra no CSV e no XML, para que a
    validação cruzada compare a mesma linha. As contas dos indicadores são fixas e não se repetem.
    """
    chave = list(REGISTRO["demonstracoes"].chave)
    unicas = contas.sort([*chave, "ds_conta", "vl_conta"], nulls_last=True).unique(
        chave, keep="first", maintain_order=True
    )
    return unicas, contas.height - unicas.height


def por_ano(brutos: Mapping[ArquivoAnual, ResultadoDownload]) -> dict[int, dict[ArquivoAnual, ResultadoDownload]]:
    """Os brutos agrupados pelo ano (as cargas regravam ano a ano)."""
    grupos: dict[int, dict[ArquivoAnual, ResultadoDownload]] = defaultdict(dict)
    for arquivo, bruto in brutos.items():
        grupos[arquivo.ano][arquivo] = bruto
    return dict(sorted(grupos.items()))


class FonteZipsCvm:
    """Uma fonte que baixa ZIPs anuais da CVM (`conjuntos`): pendentes -> baixar -> disponíveis."""

    nome: str
    conjuntos: ClassVar[tuple[Conjunto, ...]]

    def __init__(self, armazem: Armazem, cal: Calendario, *, desde: int | None = None):
        self._zips = ZipsAnuaisCvm(armazem, self.nome, self.conjuntos, desde=desde)
        self._cal = cal

    def pendentes(self, ate: date) -> list[ItemDownload]:
        return self._zips.pendentes(ate)

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        return self._zips.baixar(item)

    def disponiveis(self) -> dict[ArquivoAnual, ResultadoDownload]:
        return self._zips.disponiveis()

    def _finalizar(self, schema: pl.Schema, df: pl.DataFrame, bruto: ResultadoDownload) -> pl.DataFrame:
        return finalizar_cvm(schema, df, fonte=self.nome, carga_id=bruto.carga_id, cal=self._cal)


class FonteAnualCvm(FonteZipsCvm, ABC):
    """Fonte de uma tabela só, lida ZIP a ZIP (FCA, IPE): cada subclasse diz como ler as linhas de um ZIP."""

    tabela: ClassVar[Tabela]

    def normalizar(self, brutos: Mapping[ArquivoAnual, ResultadoDownload]) -> dict[str, pl.DataFrame]:
        partes = [self._linhas(arquivo, bruto) for arquivo, bruto in sorted(brutos.items())]
        tabela = self.tabela
        return {tabela.nome: juntar(partes, tabela.schema).sort(tabela.chave)}

    @abstractmethod
    def _linhas(self, arquivo: ArquivoAnual, bruto: ResultadoDownload) -> pl.DataFrame:
        """As linhas de um ZIP no schema da tabela (use `_finalizar`)."""
