"""Fonte `anbima_ettj`: estrutura a termo das taxas de juros da ANBIMA -> tabelas `ettj` e `ettj_svensson`.

`POST https://www.anbima.com.br/informacoes/est-termo/CZ-down.asp` com `Idioma=PT`, `Dt_Ref=dd/mm/aaaa` e
`saida=csv`, sem cadastro. A ANBIMA só responde as últimas ~3 semanas: o histórico só existe coletando
todo dia daqui em diante (techspec). Um arquivo por Dt_Ref (`anbima_ettj/ettj/AAAA-MM-DD.csv`, imutável;
a URL é a mesma para todos os dias, então a data vai no nome). Dia sem curva (fim de semana, feriado, fora
da janela) volta HTTP 200 com corpo vazio. `pendentes` só pede pregões anteriores a `ate` dentro de
`JANELA`, onde sempre há curva: um corpo vazio ali é instabilidade ou publicação atrasada, então o download
falha (`ItemDownload(aceita_vazio=False)`) e o pregão continua pendente, pedido de novo a cada carga
enquanto estiver na janela (a ETTJ só tem histórico pela coleta diária).

Pendente é o pregão da janela sem arquivo **válido**, não só sem arquivo `ok`: uma resposta 200 fora do
formato (página HTML de erro, CSV truncado, bloco faltando) fica gravada `ok`, mas o pregão é pedido de novo
a cada carga numa cópia datada (`ettj/AAAA-MM-DD_<dia do download>.csv`, `datado=True`), e o arquivo ruim
fica no armazém para análise. De cada Dt_Ref vale a cópia válida mais recente (`copias_que_valem`, sem
reserva: um arquivo fora do formato nunca chega à normalização).

O CSV (latin-1, `;`, vírgula decimal, ponto de milhar nos vértices) tem blocos separados por linha vazia:

1. `dd/mm/aaaa;Beta 1;Beta 2;Beta 3;Beta 4;Lambda 1;Lambda 2` e as linhas `PREFIXADOS` e `IPCA` com os
   parâmetros Svensson (notação científica) -> `ettj_svensson`;
2. `ETTJ Inflação Implicita (IPCA)`: `Vertices;ETTJ IPCA;ETTJ PREF;Inflação Implícita` por dia útil (as
   colunas PRE e inflação acabam antes da IPCA: célula vazia = sem vértice) -> `ettj`;
3. `PREFIXADOS (CIRCULAR 3.361)`: `Vertices;Taxa (%a.a.)` -> `ettj` (`pre_circular_3361`);
4. `Erro Título a Título`: ignorado (diagnóstico do ajuste, não é curva).

Liberação: Dt_Ref, fim do dia -> próximo pregão (`liberado_em(data, FIM_DO_DIA)`), `qualidade='original'`.

Desvio da techspec: ela põe a ETTJ na tabela `curva` (data, título, vencimento), mas os vértices da
ANBIMA são prazos em dias úteis (até ~40 anos, além de qualquer calendário de pregões conhecido) e os
parâmetros Svensson não têm vencimento; por isso as duas tabelas próprias.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import polars as pl

from mercado.fontes import ItemDownload, baixar_item
from mercado.fontes.copias import Lidos, copias_que_valem
from mercado.fontes.formato_macro import (
    ErroFormatoMacro,
    cientifico_virgula,
    data_br,
    decimal_virgula,
    inteiro_milhar,
)
from mercado.raw.armazem import Armazem, ResultadoDownload
from mercado.regras.calendario import Calendario
from mercado.regras.liberacao import FIM_DO_DIA, liberado_em
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import CASAS_TAXA, quadro

if TYPE_CHECKING:
    from mercado.fontes import Fonte

FONTE = "anbima_ettj"
URL = "https://www.anbima.com.br/informacoes/est-termo/CZ-down.asp"
JANELA = timedelta(days=21)  # a ANBIMA guarda ~3 semanas (conferido: 22 dias corridos ainda respondem)
VERTICES = REGISTRO["ettj"]
SVENSSON = REGISTRO["ettj_svensson"]

_PARAMETROS = ("Beta 1", "Beta 2", "Beta 3", "Beta 4", "Lambda 1", "Lambda 2")
_CURVAS_SVENSSON = {"PREFIXADOS": "pre", "IPCA": "ipca"}
_TITULO_ETTJ = "ETTJ Inflação Implicita (IPCA)"
_COLUNAS_ETTJ = {"ETTJ IPCA": "ipca", "ETTJ PREF": "pre", "Inflação Implícita": "inflacao_implicita"}
_TITULO_CIRCULAR = "PREFIXADOS (CIRCULAR 3.361)"
_CURVA_CIRCULAR = "pre_circular_3361"
_CAMINHO = re.compile(rf"^{FONTE}/ettj/(\d{{4}}-\d{{2}}-\d{{2}})(?:_(\d{{4}}-\d{{2}}-\d{{2}}))?\.csv$")


@dataclass(frozen=True, order=True)
class DiaEttj:
    """Uma Dt_Ref: a consulta da fonte (a chave de `disponiveis`) e o nome do seu primeiro arquivo."""

    dia: date

    @property
    def nome(self) -> str:
        return f"ettj/{self.dia.isoformat()}.csv"

    @property
    def formulario(self) -> tuple[tuple[str, str], ...]:
        return (("Idioma", "PT"), ("Dt_Ref", self.dia.strftime("%d/%m/%Y")), ("saida", "csv"))


@dataclass(frozen=True, order=True)
class CopiaEttj:
    """Um arquivo da curva no armazém: o primeiro download da Dt_Ref (`baixado_em` None, `ettj/AAAA-MM-DD.csv`)
    ou um novo pedido datado, feito porque não havia cópia válida (`ettj/AAAA-MM-DD_<download>.csv`)."""

    dia: DiaEttj
    baixado_em: date | None = None

    @property
    def preferencia(self) -> int:
        """Da mais nova para a mais antiga: os pedidos datados (feitos depois) antes do primeiro download."""
        return -(self.baixado_em or date.min).toordinal()

    @classmethod
    def do_caminho(cls, caminho: str) -> CopiaEttj | None:
        casamento = _CAMINHO.fullmatch(caminho)
        if casamento is None:
            return None
        dia, baixado = casamento.groups()
        return cls(DiaEttj(date.fromisoformat(dia)), date.fromisoformat(baixado) if baixado else None)


@dataclass(frozen=True)
class Ettj:
    """O conteúdo de um arquivo: (curva, vértice em dias úteis, taxa) e (curva, 6 parâmetros Svensson)."""

    vertices: list[tuple[str, int, Any]]
    svensson: list[tuple[str, tuple[float, ...]]]


def ler_ettj(conteudo: bytes, dia: date, onde: str) -> Ettj:
    """Lê o CSV da Dt_Ref `dia`; corpo vazio (dia sem curva) é erro: só pregões da janela são pedidos."""
    if not conteudo.strip():
        raise ErroFormatoMacro(f"{onde}: resposta vazia (sem curva para {dia:%d/%m/%Y})")
    blocos = _blocos(conteudo.decode("latin-1"))
    if len(blocos) < 3:
        raise ErroFormatoMacro(f"{onde}: esperados ao menos 3 blocos, vieram {len(blocos)}")
    svensson = _svensson(blocos[0], dia, onde)
    por_titulo = {bloco[0][0]: bloco for bloco in blocos[1:]}
    if _TITULO_ETTJ not in por_titulo or _TITULO_CIRCULAR not in por_titulo:
        raise ErroFormatoMacro(f"{onde}: blocos {sorted(por_titulo)} sem {_TITULO_ETTJ!r} ou {_TITULO_CIRCULAR!r}")
    vertices = _vertices(por_titulo[_TITULO_ETTJ], list(_COLUNAS_ETTJ), list(_COLUNAS_ETTJ.values()), onde)
    vertices += _vertices(por_titulo[_TITULO_CIRCULAR], ["Taxa (%a.a.)"], [_CURVA_CIRCULAR], onde)
    return Ettj(vertices, svensson)


def _blocos(texto: str) -> list[list[list[str]]]:
    """Blocos de linhas não vazias, cada linha já separada por `;`."""
    blocos: list[list[list[str]]] = [[]]
    for linha in texto.splitlines():
        if linha.strip():
            blocos[-1].append(linha.split(";"))
        elif blocos[-1]:
            blocos.append([])
    return [b for b in blocos if b]


def _svensson(bloco: list[list[str]], dia: date, onde: str) -> list[tuple[str, tuple[float, ...]]]:
    cabecalho, *linhas = bloco
    if data_br(cabecalho[0], onde) != dia or tuple(cabecalho[1:]) != _PARAMETROS:
        raise ErroFormatoMacro(f"{onde}: cabeçalho dos parâmetros {cabecalho} (esperado {dia:%d/%m/%Y};Beta 1;...)")
    curvas = []
    for linha in linhas:
        if linha[0] not in _CURVAS_SVENSSON or len(linha) != 1 + len(_PARAMETROS):
            raise ErroFormatoMacro(f"{onde}: linha de parâmetros inesperada: {linha}")
        curvas.append((_CURVAS_SVENSSON[linha[0]], tuple(cientifico_virgula(v, onde) for v in linha[1:])))
    if sorted(c for c, _ in curvas) != sorted(_CURVAS_SVENSSON.values()):
        raise ErroFormatoMacro(f"{onde}: parâmetros sem PREFIXADOS e IPCA: {[c for c, _ in curvas]}")
    return curvas


def _vertices(bloco: list[list[str]], colunas: list[str], curvas: list[str], onde: str) -> list[tuple[str, int, Any]]:
    """(curva, vértice, taxa) de um bloco `título / Vertices;<colunas> / linhas`; célula vazia = sem vértice."""
    if len(bloco) < 3 or bloco[1] != ["Vertices", *colunas]:
        raise ErroFormatoMacro(f"{onde}: bloco {bloco[0][0]!r} sem o cabeçalho Vertices;{';'.join(colunas)}")
    resultado = []
    for linha in bloco[2:]:
        if len(linha) != 1 + len(colunas):
            raise ErroFormatoMacro(f"{onde}: linha com {len(linha)} colunas no bloco {bloco[0][0]!r}: {linha}")
        vertice = inteiro_milhar(linha[0], onde)
        for curva, texto in zip(curvas, linha[1:], strict=True):
            if texto.strip():
                resultado.append((curva, vertice, decimal_virgula(texto, CASAS_TAXA, onde)))
    return resultado


class AnbimaEttjFonte:
    """ETTJ da ANBIMA integrada ao armazém: pendentes -> baixar -> disponíveis -> normalizar."""

    nome = FONTE

    def __init__(self, armazem: Armazem, *, calendario: Calendario):
        self._armazem = armazem
        self._cal = calendario
        self._lidos: Lidos[Ettj] = Lidos()

    def pendentes(self, ate: date) -> list[ItemDownload]:
        """Pregões de `ate − JANELA` até a véspera de `ate` sem arquivo válido (a curva do dia sai à noite).

        Sem nenhum arquivo `ok`, o pedido é o primeiro (`ettj/AAAA-MM-DD.csv`); com um `ok` fora do formato, é
        uma cópia datada do dia do download, uma por carga diária (já pedida hoje, espera a próxima carga).
        """
        validos = self.disponiveis()
        itens = []
        for pregao in self._cal.pregoes_entre(ate - JANELA, ate - timedelta(days=1)):
            dia = DiaEttj(pregao)
            if dia in validos:
                continue
            de_novo = self._armazem.tem_ok(FONTE, URL, dia.nome)
            if de_novo and self._armazem.tem_ok(FONTE, URL, dia.nome, datado=True):
                continue
            itens.append(
                ItemDownload(FONTE, URL, dia.nome, datado=de_novo, formulario=dia.formulario, aceita_vazio=False)
            )
        return itens

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        return baixar_item(self._armazem, item)

    def disponiveis(self) -> dict[DiaEttj, ResultadoDownload]:
        """O arquivo ok e válido mais recente de cada Dt_Ref. Fora do formato é pulado com aviso, sem reserva:
        devolvê-lo travaria `ettj`; o pregão fica pendente e é pedido de novo (`pendentes`)."""
        escolhidas = copias_que_valem(
            self._armazem,
            FONTE,
            do_caminho=CopiaEttj.do_caminho,
            consultas=lambda copia: (copia.dia,),
            preferencia=lambda copia: copia.preferencia,
            valida=lambda bruto, copia: self._ler(bruto, copia.dia),
            reserva=False,
        )
        return {dia: bruto for dia, (_, bruto) in escolhidas.items()}

    def normalizar(self, brutos: Mapping[DiaEttj, ResultadoDownload]) -> dict[str, pl.DataFrame]:
        """Tabelas `ettj` (vértices) e `ettj_svensson` (parâmetros) dos arquivos recebidos."""
        vertices = [pl.DataFrame(schema=VERTICES.schema)]
        svensson = [pl.DataFrame(schema=SVENSSON.schema)]
        for dia, bruto in brutos.items():
            ettj = self._ler(bruto, dia)
            comuns = (dia.dia, liberado_em(dia.dia, FIM_DO_DIA, self._cal), "original")
            linhas_v = [(dia.dia, curva, vertice, taxa, *comuns) for curva, vertice, taxa in ettj.vertices]
            linhas_s = [(dia.dia, curva, *parametros, *comuns) for curva, parametros in ettj.svensson]
            vertices.append(quadro(VERTICES.schema, linhas_v, fonte=FONTE, carga_id=bruto.carga_id))
            svensson.append(quadro(SVENSSON.schema, linhas_s, fonte=FONTE, carga_id=bruto.carga_id))
        return {
            VERTICES.nome: pl.concat(vertices).sort(VERTICES.chave),
            SVENSSON.nome: pl.concat(svensson).sort(SVENSSON.chave),
        }

    def _ler(self, bruto: ResultadoDownload, dia: DiaEttj) -> Ettj:
        return self._lidos.ler(bruto, lambda conteudo: ler_ettj(conteudo, dia.dia, str(bruto.caminho)))


if TYPE_CHECKING:
    _conforme: type[Fonte[DiaEttj]] = AnbimaEttjFonte
