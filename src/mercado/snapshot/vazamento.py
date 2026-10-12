"""Scanner de vazamento do Snapshot (RF-26): procura no texto de cada arquivo o que não pode existir em D.

Regras (cada ocorrência vira uma `Ocorrencia` com arquivo, linha, regra e trecho):

- `data_futura`: data posterior a D nos formatos `dd/mm/aaaa`, `aaaa-mm-dd` e "mês de aaaa" (por extenso, sem
  diferenciar maiúsculas; o mês inteiro precisa ser posterior ao mês de D). Datas inválidas (`2012-13-45`) e números
  colados a outros dígitos não contam. Exceção: as datas permitidas (`DatasFuturas.permitidas`, cada uma uma
  `DataFutura`), datas posteriores a D que eram
  conhecidas em D (vencimentos de séries já negociadas, data-com, data-ex e pagamento de proventos já anunciados,
  datas citadas em Eventos entregues até D; ver `snapshot.conhecidas`), cada uma **só nos locais dela**: o arquivo
  e, se dada, a seção (o último título `## ` antes da linha, pelo começo do texto; nenhum título de
  `snapshot.secoes` é começo de outro). Uma data permitida no
  `eventos.md` continua sendo vazamento num histórico de preços. "mês de aaaa" só passa se o próprio mês foi citado
  assim (`DataFutura.so_mes`) naquele local;
- `nota_oculta`: nome ou alias de nota do Vault oculta em D (`vault.materializar.termos_ocultos`), como palavra ou
  frase inteira entre hifens, sem diferenciar maiúsculas (a mesma regra da guarda da cópia do Vault);
- `canario`: marcador de canário dos testes (texto literal, sem diferenciar maiúsculas);
- só no modo anonimizado (`datas=ProibidosAnonimizado(...)` no lugar de `DatasFuturas`; a regra `data_futura` e as
  datas permitidas não valem lá, porque **toda** data é vazamento):
  - `data_absoluta` (`datas_absolutas_no_texto`, com `ProibidosAnonimizado.datas` = `DATAS_ABSOLUTAS`, o padrão; a
    cópia do Vault é varrida com `SEM_DATAS`): data nos três formatos acima
    (anterior ou posterior a D), mês `aaaa-mm` e `mm/aaaa`, trimestre (`4T11`, `1T2012`) e ano solto de 1900 a 2099
    (o número inteiro, sem dígito, ponto, vírgula, barra, hífen, sinal ou letra colados). O ano só não conta quando é
    um valor sozinho num lugar que os renderizadores usam para contagens: a célula inteira de uma coluna de contagem
    conhecida pelo cabeçalho (`COLUNAS_INTEIRAS`: negócios, pregões, dias, séries) ou de uma linha de contagem de
    uma tabela "Campo | Valor" (`ROTULOS_INTEIROS`), ou o número de um campo JSON do `manifesto.json`
    (`"bytes": 2004`). Um número desses não tem como ser distinguido de um ano. **Ponto cego** (aceito): um ano cru
    numa dessas células passaria sem acusação; os renderizadores nunca escrevem ano ali (o Focus usa `ano D`), e o
    teste de propriedade do Snapshot anonimizado confere o resto. Em qualquer outra célula ou valor JSON, o ano conta;
  - `ticker_real`: ticker real (da lista dada: os da Rodada, os da tabela `empresas` e as séries de D), como palavra
    inteira sem diferenciar maiúsculas, e qualquer palavra com a forma de ticker da B3 (`TICKER_FORMATO`: 4 letras
    maiúsculas, a letra da série opcional e 1 a 3 dígitos, como `PETR4`, `BOVA11`, `PETRC22`), diferenciando
    maiúsculas. Os códigos do anonimizado (`A07`, `O07-1a2b3c4d`, `T-1a2b3c4d`) nunca têm essa forma;
  - `nome_real`: denominação de companhia (tabela `empresas`, Eventos), frase inteira, sem diferenciar maiúsculas.

A regra de uma varredura é um parâmetro só, `datas: RegraDatas` (`DatasFuturas(permitidas)` no nomeado, o padrão sem
permitidas; `ProibidosAnonimizado` no anonimizado), escolhida antes de varrer as linhas: as duas regras nunca se
misturam. No anonimizado, os dois eixos ficam separados: a identidade real (`tickers`, `nomes`) e a regra de datas
(`datas: DatasAnonimizado`, `DatasAbsolutas` ou `SemDatas`), escolhida uma vez por arquivo, fora do laço das linhas.
Cada regra sabe também como varrer os caminhos dos arquivos (`do_caminho`). `escanear(pasta, d, ...)` varre todos os
arquivos de texto da pasta (inclusive `manifesto.json`), em ordem; a lista vazia é o Snapshot limpo. Uma ocorrência
na Rodada a invalida (techspec, "Integridade da Avaliação").
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

Regra = Literal["data_futura", "nota_oculta", "canario", "data_absoluta", "ticker_real", "nome_real"]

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
_ANO_MES = re.compile(r"(?<![\d-])(\d{4})-(\d{2})(?![\d-])")
_MES_ANO = re.compile(r"(?<![\d/])(\d{2})/(\d{4})(?![\d/])")
_TRIMESTRE = re.compile(r"(?<![\w])[1-4]T(?:\d{4}|\d{2})(?![\w])")
_ANO = re.compile(r"(?<![\w.,/+\-])(?:19|20)\d{2}(?![\w.,/%\-])")
TICKER_FORMATO = re.compile(r"(?<![\w-])[A-Z]{4}[A-Z]?\d{1,3}(?:[A-Z]\d?)?(?![\w-])")
"""A forma de um ticker da B3 (ação, unit, ETF ou série de opção; ver o módulo)."""


ARQUIVO_MANIFESTO = "manifesto.json"
"""O único arquivo em que um número de campo JSON pode ter a forma de um ano (bytes, tokens)."""
COLUNAS_INTEIRAS = frozenset({"Neg. 5p", "Neg. há", "Dias corridos", "Séries", "Pregões", "Dias"})
"""Cabeçalhos de coluna de contagem dos renderizadores (negócios, pregões, dias, séries): a célula inteira com um
número de 1900 a 2099 não é ano."""
ROTULOS_INTEIROS = frozenset({"Dias em aberto (pregões)", "Prazo (pregões)"})
"""Linhas de contagem das tabelas "Campo | Valor" (`carteira.md`)."""
_VALOR_JSON = re.compile(r'^\s*"[^"]+": (\d+),?\s*$')

Isento = Callable[[int, int], bool]
"""Se o trecho (início, fim) da linha é um valor de contagem em que um ano não conta (ver o módulo)."""


def _nada_isento(inicio: int, fim: int) -> bool:
    del inicio, fim
    return False


def _celulas(linha: str) -> list[tuple[int, int, str]]:
    """As células de uma linha de tabela markdown: (início, fim, conteúdo sem espaços) de cada uma."""
    barras = [i for i, c in enumerate(linha) if c == "|"]
    return [(a + 1, b, linha[a + 1 : b].strip()) for a, b in zip(barras, barras[1:], strict=False)]


def _isencao(linha: str, cabecalho: Sequence[str] | None, arquivo: str) -> Isento:
    """O que é contagem (`Isento`) nesta linha: o número de um campo JSON do `manifesto.json`, ou a célula inteira de
    uma coluna de `COLUNAS_INTEIRAS` (pelo `cabecalho` da tabela) ou da coluna `Valor` de uma linha de
    `ROTULOS_INTEIROS`."""
    if arquivo == ARQUIVO_MANIFESTO:
        json = _VALOR_JSON.match(linha)
        if json is not None:
            span = json.span(1)
            return lambda inicio, fim: (inicio, fim) == span
    if cabecalho is None:
        return _nada_isento
    celulas = _celulas(linha)
    rotulo = celulas[0][2] if celulas else ""
    contagens = {
        (a, b): conteudo
        for j, (a, b, conteudo) in enumerate(celulas)
        if j < len(cabecalho)
        and (cabecalho[j] in COLUNAS_INTEIRAS or (len(cabecalho) == 2 and j == 1 and rotulo in ROTULOS_INTEIROS))
    }

    def isento(inicio: int, fim: int) -> bool:
        return any(a <= inicio and fim <= b and conteudo == linha[inicio:fim] for (a, b), conteudo in contagens.items())

    return isento


def datas_absolutas_no_texto(texto: str, *, isento: Isento = _nada_isento) -> list[tuple[int, int]]:
    """Os trechos (início, fim) de `texto` com data absoluta (regra `data_absoluta`, ver o módulo). O ano em que
    `isento(início, fim)` é verdadeiro (uma contagem, `_isencao`, que só o scanner sabe pelo arquivo e pelo
    cabeçalho da tabela) não conta; o padrão não isenta nada (a limpeza de texto livre troca todos)."""
    trechos = [(a.inicio, a.inicio + len(a.trecho)) for a in datas_no_texto(texto)]
    trechos += [m.span() for m in _ANO_MES.finditer(texto) if 1 <= int(m.group(2)) <= 12]
    trechos += [m.span() for m in _MES_ANO.finditer(texto) if 1 <= int(m.group(1)) <= 12]
    trechos += [m.span() for m in _TRIMESTRE.finditer(texto)]
    for m in _ANO.finditer(texto):
        if isento(*m.span()):
            continue
        trechos.append(m.span())
    unidos: list[tuple[int, int]] = []
    for inicio, fim in sorted(trechos):
        if unidos and inicio < unidos[-1][1]:
            unidos[-1] = (unidos[-1][0], max(fim, unidos[-1][1]))
        else:
            unidos.append((inicio, fim))
    return unidos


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


@dataclass(frozen=True)
class DatasFuturas:
    """A regra de datas do modo nomeado: `data_futura`, menos as `permitidas` nos locais delas (ver o módulo)."""

    permitidas: tuple[DataFutura, ...] = ()

    @property
    def do_caminho(self) -> DatasFuturas:
        """O caminho de um arquivo nunca tem data permitida."""
        return SEM_DATAS_PERMITIDAS

    def linhas(self, d: date, arquivo: str) -> _LinhasNomeado:
        return _LinhasNomeado(self, d, arquivo)


SEM_DATAS_PERMITIDAS = DatasFuturas()
"""O nomeado sem nenhuma data permitida (o padrão; também a regra dos caminhos dos arquivos)."""


@dataclass(frozen=True)
class DatasAbsolutas:
    """A regra de datas do anonimizado no Snapshot: `data_absoluta` (toda data absoluta, ver o módulo), com as
    isenções de contagem do arquivo e da tabela corrente (`_isencao`)."""

    def ocorrencias(self, linha: str, n: int, arquivo: str, cabecalho: Sequence[str] | None) -> list[Ocorrencia]:
        trechos = datas_absolutas_no_texto(linha, isento=_isencao(linha, cabecalho, arquivo))
        return [Ocorrencia(arquivo, n, "data_absoluta", linha[i:f]) for i, f in trechos]


@dataclass(frozen=True)
class SemDatas:
    """O anonimizado sem regra de datas (a cópia do Vault: as Regras têm vigência e as fontes, a data de consulta; a
    prosa cita leis e anos; ver o módulo do orquestrador)."""

    def ocorrencias(self, linha: str, n: int, arquivo: str, cabecalho: Sequence[str] | None) -> list[Ocorrencia]:
        del linha, n, arquivo, cabecalho
        return []


DatasAnonimizado = DatasAbsolutas | SemDatas
"""A regra de datas do anonimizado, separada da identidade real (`ProibidosAnonimizado.tickers` e `.nomes`)."""
DATAS_ABSOLUTAS = DatasAbsolutas()
SEM_DATAS = SemDatas()


@dataclass(frozen=True)
class ProibidosAnonimizado:
    """O que não pode aparecer no modo anonimizado (ver o módulo): tickers e denominações reais (a identidade) e,
    pela regra `datas`, qualquer data absoluta (`DATAS_ABSOLUTAS`, o padrão) ou nenhuma (`SEM_DATAS`, a cópia do
    Vault)."""

    tickers: frozenset[str]
    nomes: frozenset[str]
    datas: DatasAnonimizado = DATAS_ABSOLUTAS

    @property
    def do_caminho(self) -> ProibidosAnonimizado:
        """O caminho de um arquivo tem as mesmas proibições do conteúdo."""
        return self

    def linhas(self, d: date, arquivo: str) -> _LinhasAnonimizado:
        del d  # no anonimizado toda data é vazamento: D não importa
        return _LinhasAnonimizado(self, arquivo)


RegraDatas = DatasFuturas | ProibidosAnonimizado
"""A regra de datas de uma varredura: a do nomeado (`DatasFuturas`) ou a do anonimizado (`ProibidosAnonimizado`)."""


class _LinhasNomeado:
    """`data_futura` linha a linha, com as datas permitidas da seção corrente do `arquivo`."""

    def __init__(self, regra: DatasFuturas, d: date, arquivo: str) -> None:
        self._d = d
        self._arquivo = arquivo
        self._do_arquivo = [
            (p, locais) for p in regra.permitidas if (locais := tuple(x for x in p.locais if x.arquivo == arquivo))
        ]
        self._permitidas = _na_secao(self._do_arquivo, "")

    def ocorrencias(self, linha: str, n: int) -> list[Ocorrencia]:
        if linha.startswith(PREFIXO_SECAO):
            self._permitidas = _na_secao(self._do_arquivo, linha)
        return [
            Ocorrencia(self._arquivo, n, "data_futura", achada.trecho)
            for achada in datas_no_texto(linha)
            if _posterior(achada, self._d) and not _permitida(achada, self._permitidas)
        ]


class _LinhasAnonimizado:
    """As regras do anonimizado linha a linha (`data_absoluta`, `ticker_real`, `nome_real`), com o cabeçalho da
    tabela corrente para as isenções de contagem (`_isencao`)."""

    def __init__(self, proibidos: ProibidosAnonimizado, arquivo: str) -> None:
        self._datas = proibidos.datas
        self._arquivo = arquivo
        self._tickers = _padrao_termos(proibidos.tickers)
        self._nomes = _padrao_termos(proibidos.nomes)
        self._cabecalho: list[str] | None = None  # a primeira linha `|` depois de uma que não é de tabela

    def ocorrencias(self, linha: str, n: int) -> list[Ocorrencia]:
        arquivo = self._arquivo
        de_tabela = linha.lstrip().startswith("|")
        corpo_da_tabela = self._cabecalho if de_tabela else None  # a própria linha do cabeçalho não isenta nada
        saida: list[Ocorrencia] = self._datas.ocorrencias(linha, n, arquivo, corpo_da_tabela)
        vistos: set[tuple[int, int]] = set()
        for padrao in (self._tickers, TICKER_FORMATO):
            for m in padrao.finditer(linha) if padrao is not None else ():
                if m.span() not in vistos:
                    vistos.add(m.span())
                    saida.append(Ocorrencia(arquivo, n, "ticker_real", m.group(0)))
        if self._nomes is not None:
            saida += [Ocorrencia(arquivo, n, "nome_real", m.group(0)) for m in self._nomes.finditer(linha)]
        if not de_tabela:
            self._cabecalho = None
        elif self._cabecalho is None:
            self._cabecalho = [conteudo for _, _, conteudo in _celulas(linha)]
        return saida


def escanear_texto(
    texto: str,
    d: date,
    *,
    notas_ocultas: Iterable[str] = (),
    canarios: Iterable[str] = (),
    datas: RegraDatas = SEM_DATAS_PERMITIDAS,
    arquivo: str = "",
) -> list[Ocorrencia]:
    """As ocorrências de `texto` (linha a linha) pelas regras do módulo; `arquivo` é o local do texto (para as datas
    permitidas de `DatasFuturas` e as isenções do anonimizado); `datas` é a regra de datas do modo (ver o módulo)."""
    regra = datas.linhas(d, arquivo)
    notas = _padrao_termos(notas_ocultas)
    marcas = _padrao_literal(canarios)
    saida: list[Ocorrencia] = []
    for n, linha in enumerate(texto.splitlines(), start=1):
        saida += regra.ocorrencias(linha, n)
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
    datas: RegraDatas = SEM_DATAS_PERMITIDAS,
) -> list[Ocorrencia]:
    """As ocorrências em todos os arquivos de `pasta` (caminho relativo e também o conteúdo), ordenadas. Arquivo que
    não é UTF-8 conta só pelo caminho; o caminho nunca tem data permitida (no nomeado, ele é varrido com
    `SEM_DATAS_PERMITIDAS`; no anonimizado, com as mesmas proibições do conteúdo)."""
    notas = tuple(notas_ocultas)
    marcas = tuple(canarios)
    do_caminho = datas.do_caminho
    saida: list[Ocorrencia] = []
    for caminho in sorted(p for p in pasta.rglob("*") if p.is_file()):
        relativo = caminho.relative_to(pasta).as_posix()
        saida += [
            Ocorrencia(relativo, 0, o.regra, o.trecho)
            for o in escanear_texto(relativo, d, notas_ocultas=notas, canarios=marcas, datas=do_caminho)
        ]
        try:
            texto = caminho.read_text(encoding="utf-8")
        except UnicodeDecodeError:  # arquivo que não é texto conta só pelo caminho
            continue
        saida += escanear_texto(texto, d, notas_ocultas=notas, canarios=marcas, datas=datas, arquivo=relativo)
    return sorted(saida)
