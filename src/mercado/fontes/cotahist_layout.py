"""Leitor do layout fixo do COTAHIST da B3 (SeriesHistoricas_Layout): registros de 245 posições.

- 00 cabeçalho: NOMARQ (3–15, "COTAHIST.AAAA"), CODORI (16–23, "BOVESPA"), DATGER (24–31).
- 01 cotação: campos de `CAMPOS` (posições 1-based, inclusivas).
- 99 trailer: mesmos campos do cabeçalho + TOTREG (32–42).

TOTREG: o layout manda contar também o cabeçalho e o trailer (anuais e mensais fazem isso), mas
arquivos diários reais de out/2026 contam só os registros 01. As duas convenções são aceitas e
registradas em `convencao_trailer`; qualquer outro total é `ErroLayout`.

Os registros saem crus (centavos e lote do arquivo, sem FATCOT aplicado), com o nome oficial do
campo em minúsculas; a interpretação (preço por unidade, classe, opções) fica em
`mercado.fontes.cotahist` e `mercado.regras`. O arquivo é tratado como não confiável: codificação,
tamanho de linha, tipos de registro, campos numéricos e datas são validados, e nada dele é executado.

Codificação: latin-1 (ISO-8859-1), um byte por posição. Quase todo arquivo real é ASCII puro, mas
os anuais de 2012 e 2014 trazem 0xC7 ("Ç" em "JOAÇABA") no NOMRES. A codificação é decidida antes da
leitura: um arquivo ASCII puro (conferido byte a byte, em blocos) é lido direto como UTF-8; qualquer
outro é transcodificado de latin-1 para UTF-8 num temporário ao lado dele e lido dali, de modo que
cada caractere continua sendo uma posição do layout e o tamanho da linha é conferido em caracteres.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Literal

import polars as pl

TAMANHO_REGISTRO = 245

# (campo, início, fim) — posições 1-based inclusivas do registro 01.
CAMPOS: tuple[tuple[str, int, int], ...] = (
    ("tipreg", 1, 2),
    ("data", 3, 10),
    ("codbdi", 11, 12),
    ("codneg", 13, 24),
    ("tpmerc", 25, 27),
    ("nomres", 28, 39),
    ("especi", 40, 49),
    ("prazot", 50, 52),
    ("modref", 53, 56),
    ("preabe", 57, 69),
    ("premax", 70, 82),
    ("premin", 83, 95),
    ("premed", 96, 108),
    ("preult", 109, 121),
    ("preofc", 122, 134),
    ("preofv", 135, 147),
    ("totneg", 148, 152),
    ("quatot", 153, 170),
    ("voltot", 171, 188),
    ("preexe", 189, 201),
    ("indopc", 202, 202),
    ("datven", 203, 210),
    ("fatcot", 211, 217),
    ("ptoexe", 218, 230),
    ("codisi", 231, 242),
    ("dismes", 243, 245),
)
_TEXTO = frozenset({"codbdi", "codneg", "tpmerc", "nomres", "especi", "prazot", "modref", "codisi"})
_DATAS = frozenset({"data", "datven"})

ConvencaoTrailer = Literal["com_cabecalho_e_trailer", "so_cotacoes"]


class ErroLayout(ValueError):
    """O arquivo não segue o layout do COTAHIST; a mensagem diz qual arquivo e o quê."""


@dataclass(frozen=True)
class ArquivoCotahist:
    nome_arquivo: str  # NOMARQ do cabeçalho, ex.: "COTAHIST.2024"
    data_geracao: date  # DATGER do cabeçalho
    total_trailer: int  # TOTREG do trailer
    convencao_trailer: ConvencaoTrailer
    registros: pl.DataFrame  # um registro 01 por linha, colunas de `CAMPOS` sem `tipreg`


def ler_cotahist(caminho: Path) -> ArquivoCotahist:
    """Lê e valida um TXT do COTAHIST (anual, mensal ou diário)."""
    nome = caminho.name
    if caminho.stat().st_size == 0:
        raise ErroLayout(f"{nome}: arquivo vazio")
    cabecalho, trailer = _primeira_e_ultima_linha(caminho)
    if _eh_ascii(caminho):
        return _ler(nome, caminho, cabecalho, trailer)
    with tempfile.TemporaryDirectory(prefix=".utf8-", dir=caminho.parent) as pasta:
        utf8 = Path(pasta) / nome
        _transcodificar_latin1(caminho, utf8)
        return _ler(nome, utf8, cabecalho, trailer)


def _eh_ascii(caminho: Path, bloco: int = 1 << 24) -> bool:
    with caminho.open("rb") as arquivo:
        while dados := arquivo.read(bloco):
            if not dados.isascii():
                return False
    return True


def _transcodificar_latin1(origem: Path, destino: Path, bloco: int = 1 << 24) -> None:
    # Latin-1 é um byte por caractere: cortar em qualquer byte não quebra caractere.
    with origem.open("rb") as entrada, destino.open("wb") as saida:
        while dados := entrada.read(bloco):
            saida.write(dados.decode("latin-1").encode("utf-8"))


def _ler(nome: str, caminho: Path, cabecalho: str, trailer: str) -> ArquivoCotahist:
    """Valida e lê `caminho`, já em UTF-8."""
    linhas = pl.scan_csv(
        caminho,
        has_header=False,
        separator="\x01",
        quote_char=None,
        schema={"linha": pl.String},
        encoding="utf8",  # estrito: bytes inválidos levantam
    ).select(pl.col("linha").str.strip_chars_end("\r"))
    tipreg = pl.col("linha").str.slice(0, 2)
    try:
        contagem = linhas.select(
            total=pl.len(),
            tamanho_errado=(pl.col("linha").str.len_chars() != TAMANHO_REGISTRO).sum(),
            cabecalhos=(tipreg == "00").sum(),
            cotacoes=(tipreg == "01").sum(),
            trailers=(tipreg == "99").sum(),
        ).collect()
    except pl.exceptions.PolarsError as erro:
        raise ErroLayout(f"{nome}: arquivo ilegível como texto ({erro})") from erro
    total, tamanho_errado, cabecalhos, cotacoes, trailers = contagem.row(0)
    if tamanho_errado:
        raise ErroLayout(f"{nome}: {tamanho_errado} linha(s) sem {TAMANHO_REGISTRO} posições")
    if not cabecalho.startswith("00") or cabecalhos != 1:
        raise ErroLayout(f"{nome}: esperado um único cabeçalho (00) na primeira linha")
    if not trailer.startswith("99") or trailers != 1:
        raise ErroLayout(f"{nome}: esperado um único trailer (99) na última linha")
    if cabecalhos + cotacoes + trailers != total:
        raise ErroLayout(
            f"{nome}: {total - cabecalhos - cotacoes - trailers} linha(s) com tipo de registro desconhecido"
        )

    nome_arquivo, data_geracao = _ler_cabecalho(nome, cabecalho)
    total_trailer = _inteiro(nome, "TOTREG do trailer", trailer[31:42])
    convencao = _convencao(nome, total_trailer, cotacoes)
    try:
        registros = linhas.filter(tipreg == "01").select(_colunas()).collect()
    except pl.exceptions.PolarsError as erro:
        raise ErroLayout(f"{nome}: campo numérico ou data inválida num registro 01 ({erro})") from erro
    return ArquivoCotahist(nome_arquivo, data_geracao, total_trailer, convencao, registros)


def _colunas() -> list[pl.Expr]:
    colunas = []
    for campo, inicio, fim in CAMPOS[1:]:
        bruto = pl.col("linha").str.slice(inicio - 1, fim - inicio + 1)
        if campo in _TEXTO:
            texto = bruto.str.strip_chars()
            colunas.append(pl.when(texto == "").then(None).otherwise(texto).alias(campo))
        elif campo in _DATAS:
            # Data zerada não é data (nunca vista no período carregado, mas aceita como nula).
            colunas.append(
                pl.when(bruto == "00000000").then(None).otherwise(bruto).str.to_date("%Y%m%d", strict=True).alias(campo)
            )
        else:
            colunas.append(bruto.str.to_integer(strict=True).cast(pl.Int64).alias(campo))
    return colunas


def _primeira_e_ultima_linha(caminho: Path) -> tuple[str, str]:
    with caminho.open("rb") as arquivo:
        primeira = arquivo.readline()
        tamanho = caminho.stat().st_size
        arquivo.seek(max(0, tamanho - 4 * (TAMANHO_REGISTRO + 2)))
        finais = [linha for linha in arquivo.read().splitlines() if linha.strip()]
    ultima = finais[-1] if finais else b""
    return primeira.decode("latin-1").rstrip("\r\n"), ultima.decode("latin-1").rstrip("\r\n")


def _ler_cabecalho(nome: str, cabecalho: str) -> tuple[str, date]:
    nome_arquivo, origem = cabecalho[2:15].strip(), cabecalho[15:23].strip()
    if not nome_arquivo.startswith("COTAHIST.") or origem != "BOVESPA":
        raise ErroLayout(f"{nome}: cabeçalho inesperado ({nome_arquivo!r}, {origem!r})")
    try:
        return nome_arquivo, datetime.strptime(cabecalho[23:31], "%Y%m%d").date()
    except ValueError as erro:
        raise ErroLayout(f"{nome}: data de geração inválida no cabeçalho ({cabecalho[23:31]!r})") from erro


def _inteiro(nome: str, campo: str, texto: str) -> int:
    if not texto.isdigit():
        raise ErroLayout(f"{nome}: {campo} não é numérico ({texto!r})")
    return int(texto)


def _convencao(nome: str, total_trailer: int, cotacoes: int) -> ConvencaoTrailer:
    if total_trailer == cotacoes + 2:
        return "com_cabecalho_e_trailer"
    if total_trailer == cotacoes:
        return "so_cotacoes"
    raise ErroLayout(f"{nome}: trailer informa {total_trailer} registros, o arquivo tem {cotacoes} cotações")
