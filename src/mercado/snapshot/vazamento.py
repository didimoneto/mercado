"""Scanner de vazamento do Snapshot (RF-26): procura no texto de cada arquivo o que não pode existir em D.

Regras (cada ocorrência vira uma `Ocorrencia` com arquivo, linha, regra e trecho):

- `data_futura`: data posterior a D nos formatos `dd/mm/aaaa`, `aaaa-mm-dd` e "mês de aaaa" (por extenso, sem
  diferenciar maiúsculas; o mês inteiro precisa ser posterior ao mês de D). Datas inválidas (`2012-13-45`) e números
  colados a outros dígitos não contam. Exceção: as `datas_permitidas` (`DataFutura`), datas posteriores a D que eram
  conhecidas em D (vencimentos de séries já negociadas, data-com, data-ex e pagamento de proventos já anunciados,
  datas citadas em Eventos entregues até D; ver `snapshot.conhecidas`), cada uma **só nos locais dela**: o arquivo
  e, se dada, a seção (o último título `## ` antes da linha, pelo começo do texto; nenhum título de
  `snapshot.secoes` é começo de outro). Uma data permitida no
  `eventos.md` continua sendo vazamento num histórico de preços. "mês de aaaa" só passa se o próprio mês foi citado
  assim (`DataFutura.so_mes`) naquele local;
- `nota_oculta`: nome ou alias de nota do Vault oculta em D (`vault.materializar.termos_ocultos`), como palavra ou
  frase inteira entre hifens, sem diferenciar maiúsculas (a mesma regra da guarda da cópia do Vault);
- `canario`: marcador de canário dos testes (texto literal, sem diferenciar maiúsculas);
- o modo anonimizado (tickers e nomes reais, qualquer data absoluta) chega na tarefa 6.

`escanear(pasta, d, ...)` varre todos os arquivos de texto da pasta (inclusive `manifesto.json`), em ordem; a lista
vazia é o Snapshot limpo. Uma ocorrência na Rodada a invalida (techspec, "Integridade da Avaliação").
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

Regra = Literal["data_futura", "nota_oculta", "canario"]

MESES = {
    "janeiro": 1,
    "fevereiro": 2,
    "março": 3,
    "marco": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}
_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_BR = re.compile(r"(?<!\d)(\d{2})/(\d{2})/(\d{4})(?!\d)")
_EXTENSO = re.compile(r"(?<![\w])(" + "|".join(MESES) + r")\s+de\s+(\d{4})(?!\d)", re.IGNORECASE)
PREFIXO_SECAO = "## "
"""Título que abre uma seção (os `###` de dentro não trocam a seção)."""


@dataclass(frozen=True, order=True)
class Local:
    """Onde uma `DataFutura` pode aparecer: o arquivo (caminho relativo à pasta do Snapshot) e a seção (o começo do
    último título `## ` antes da linha; vazia, o arquivo todo, porque toda seção começa com ela).

    Valor só em memória, como `DataFutura`: nada serializa os dois (o `manifesto.json` não leva as datas conhecidas,
    que o scanner consulta por conta própria em `snapshot.conhecidas`). Se um dia forem gravados (o `vazamento.json`
    da Rodada), a serialização fica com quem grava."""

    arquivo: str
    secao: str = ""


@dataclass(frozen=True, order=True)
class DataFutura:
    """Uma data posterior a D que já era conhecida em D e os únicos locais do Snapshot em que ela pode aparecer (ver
    `Local`)."""

    data: date
    origem: str
    locais: tuple[Local, ...]
    so_mes: bool = False
    """Citada como "mês de aaaa" (`data` é o primeiro dia do mês): só ela libera o "mês de aaaa" naquele local."""


@dataclass(frozen=True, order=True)
class Ocorrencia:
    arquivo: str
    linha: int
    regra: Regra
    trecho: str


@dataclass(frozen=True)
class DataNoTexto:
    inicio: int
    trecho: str
    data: date
    so_mes: bool
    """Formato "mês de aaaa": só ano e mês (o dia é o primeiro)."""


def datas_no_texto(texto: str) -> list[DataNoTexto]:
    """As datas válidas de `texto` nos três formatos, na ordem em que aparecem."""
    achadas: list[DataNoTexto] = []
    for m in _ISO.finditer(texto):
        achadas += _data(m.start(), m.group(0), int(m.group(1)), int(m.group(2)), int(m.group(3)))
    for m in _BR.finditer(texto):
        achadas += _data(m.start(), m.group(0), int(m.group(3)), int(m.group(2)), int(m.group(1)))
    for m in _EXTENSO.finditer(texto):
        achadas += _data(m.start(), m.group(0), int(m.group(2)), MESES[m.group(1).lower()], 1, so_mes=True)
    return sorted(achadas, key=lambda x: x.inicio)


def _data(inicio: int, trecho: str, ano: int, mes: int, dia: int, *, so_mes: bool = False) -> list[DataNoTexto]:
    try:
        return [DataNoTexto(inicio, trecho, date(ano, mes, dia), so_mes)]
    except ValueError:
        return []


def _permitida(achada: DataNoTexto, permitidas: Iterable[DataFutura]) -> bool:
    """`achada` bate com uma data permitida no local corrente (`permitidas` já são as do local): a mesma data (de uma
    permitida com dia), ou o mesmo mês citado por extenso (de uma permitida `so_mes`). Um formato não libera o outro:
    "abril de 2012" num Evento não libera `2012-04-01`, nem a data-com `2012-04-01` libera "abril de 2012"."""
    for p in permitidas:
        if p.so_mes != achada.so_mes:
            continue
        if achada.so_mes:
            if (p.data.year, p.data.month) == (achada.data.year, achada.data.month):
                return True
        elif p.data == achada.data:
            return True
    return False


def _posterior(achada: DataNoTexto, d: date) -> bool:
    if achada.so_mes:
        return (achada.data.year, achada.data.month) > (d.year, d.month)
    return achada.data > d


def _na_secao(do_arquivo: Iterable[tuple[DataFutura, tuple[Local, ...]]], secao: str) -> list[DataFutura]:
    """As datas permitidas na `secao` corrente; `do_arquivo` já traz só as do arquivo, cada uma com os locais dela
    nesse arquivo."""
    return [p for p, locais in do_arquivo if any(secao.startswith(x.secao) for x in locais)]


def _padrao_termos(termos: Iterable[str]) -> re.Pattern[str] | None:
    lista = sorted({t.strip() for t in termos if t.strip()}, key=lambda t: (-len(t), t))
    if not lista:
        return None
    return re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, lista)) + r")(?![\w-])", re.IGNORECASE)


def _padrao_literal(termos: Iterable[str]) -> re.Pattern[str] | None:
    lista = sorted({t for t in termos if t}, key=lambda t: (-len(t), t))
    if not lista:
        return None
    return re.compile("|".join(map(re.escape, lista)), re.IGNORECASE)


def escanear_texto(
    texto: str,
    d: date,
    *,
    notas_ocultas: Iterable[str] = (),
    canarios: Iterable[str] = (),
    datas_permitidas: Iterable[DataFutura] = (),
    arquivo: str = "",
) -> list[Ocorrencia]:
    """As ocorrências de `texto` (linha a linha) pelas regras do módulo; `arquivo` é o local do texto para as
    `datas_permitidas`."""
    do_arquivo = [
        (p, locais) for p in datas_permitidas if (locais := tuple(x for x in p.locais if x.arquivo == arquivo))
    ]
    notas = _padrao_termos(notas_ocultas)
    marcas = _padrao_literal(canarios)
    saida: list[Ocorrencia] = []
    secao = ""
    permitidas = _na_secao(do_arquivo, secao)
    for n, linha in enumerate(texto.splitlines(), start=1):
        if linha.startswith(PREFIXO_SECAO):
            secao = linha
            permitidas = _na_secao(do_arquivo, secao)
        for achada in datas_no_texto(linha):
            if _posterior(achada, d) and not _permitida(achada, permitidas):
                saida.append(Ocorrencia(arquivo, n, "data_futura", achada.trecho))
        if notas is not None:
            saida += [Ocorrencia(arquivo, n, "nota_oculta", m.group(0)) for m in notas.finditer(linha)]
        if marcas is not None:
            saida += [Ocorrencia(arquivo, n, "canario", m.group(0)) for m in marcas.finditer(linha)]
    return saida


def escanear(
    pasta: Path,
    d: date,
    *,
    notas_ocultas: Iterable[str] = (),
    canarios: Iterable[str] = (),
    datas_permitidas: Iterable[DataFutura] = (),
) -> list[Ocorrencia]:
    """As ocorrências em todos os arquivos de `pasta` (caminho relativo e também o conteúdo), ordenadas. Arquivo que
    não é UTF-8 conta só pelo caminho; o caminho nunca tem data permitida."""
    notas = tuple(notas_ocultas)
    marcas = tuple(canarios)
    permitidas = tuple(datas_permitidas)
    saida: list[Ocorrencia] = []
    for caminho in sorted(p for p in pasta.rglob("*") if p.is_file()):
        relativo = caminho.relative_to(pasta).as_posix()
        saida += [
            Ocorrencia(relativo, 0, o.regra, o.trecho)
            for o in escanear_texto(relativo, d, notas_ocultas=notas, canarios=marcas)
        ]
        try:
            texto = caminho.read_text(encoding="utf-8")
        except UnicodeDecodeError:  # arquivo que não é texto conta só pelo caminho
            continue
        saida += escanear_texto(
            texto, d, notas_ocultas=notas, canarios=marcas, datas_permitidas=permitidas, arquivo=relativo
        )
    return sorted(saida)
