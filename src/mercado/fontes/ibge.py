"""Fonte `ibge`: PIB e desemprego do SIDRA e o calendário de divulgações -> tabela `macro`.

Brutos (todos com cópia datada a cada carga: o SIDRA e o calendário se sobrescrevem, e as cópias são a
base de vintages exatos daqui em diante, RF-29):

- `ibge/sidra/<tabela>_AAAA-MM-DD.json`: a série inteira de uma tabela do SIDRA
  (`apisidra.ibge.gov.br/values/t/<tabela>/n1/all/v/<variável>/p/all[/c11255/90707]`); a primeira linha
  é o cabeçalho, `V` é o valor (`..`, `...`, `-` e `X` = sem valor) e `D3C` o período (`AAAATT`
  trimestre civil, `AAAAMM` último mês do trimestre móvel);
- `ibge/calendario_AAAA-MM-DD.json`: `servicodados.ibge.gov.br/api/v3/calendario/?qtd=3000`, de 2017 até
  o ano seguinte, filtrado aqui por `tipo_id` 1 (divulgação de indicadores) e pelo produto
  (`PRODUTO_CALENDARIO`). Só a data de `data_divulgacao` é usada: a hora é inconsistente (03:00, 11:00,
  12:00, 13:00...) e a regra da techspec fixa 9h (`mercado.regras.liberacao.HORA_IBGE`).

De cada consulta vale a cópia mais recente que está no disco e é válida (`copias.copias_que_valem`).

Liberação (`DivulgacoesIbge.liberacao`, regras em `mercado.regras.liberacao`): período com divulgação no
calendário -> o pregão da divulgação; sem ela (antes de 2017, ou um período que o calendário não traz) ->
a defasagem fixa do RF-18a, liberada no pregão seguinte, com `qualidade='aproximado'`. Os valores do SIDRA
são os atuais (sem histórico de versões): fora os aproximados, ficam `qualidade='revisado'` (PRD,
"Revisões conhecidas e aceitas"); `aproximado` prevalece porque o enum guarda uma marca só.

Sem cópia do calendário, a fonte não rebaixa tudo para `aproximado` em silêncio: levanta
`CalendarioIbgeAusente` (e, com só cópias fora do formato, `ErroFormatoMacro`), e a carga não regrava
`macro` (a base gravada continua intacta). Só acontece se o calendário nunca foi baixado com sucesso, porque
uma cópia ruim cai para a anterior.

O IPCA vem do SGS 433 (fonte `bcb`), mas usa este calendário: `IbgeFonte.divulgacoes()`.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import TYPE_CHECKING, Any

import polars as pl

from mercado.fontes import ItemDownload, baixar_item
from mercado.fontes.copias import Lidos, copias_que_valem
from mercado.fontes.formato_macro import ErroFormatoMacro, data_br, decimal_ponto, ler_json
from mercado.raw.armazem import Armazem, ResultadoDownload
from mercado.regras.calendario import Calendario
from mercado.regras.liberacao import ProdutoIbge, divulgacao_aproximada_ibge, fim_do_mes, liberado_ibge
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import CASAS_VALOR_MACRO, SERIES_MACRO, quadro

if TYPE_CHECKING:
    from mercado.fontes import Fonte

log = logging.getLogger(__name__)

FONTE = "ibge"
INICIO_PADRAO = date(2010, 1, 1)
TABELA = REGISTRO["macro"]

URL_CALENDARIO = "https://servicodados.ibge.gov.br/api/v3/calendario/?qtd=3000"
URL_SIDRA = "https://apisidra.ibge.gov.br/values/"
PEDIDO_CALENDARIO = "calendario"

# produto_id do calendário -> produto da regra de liberação (IPCA 9256, PIB 9300, PNAD mensal 9171 e trimestral 9173).
PRODUTO_CALENDARIO = {
    9256: ProdutoIbge.IPCA,
    9300: ProdutoIbge.PIB,
    9171: ProdutoIbge.PNAD_MENSAL,
    9173: ProdutoIbge.PNAD_TRIMESTRAL,
}
TIPO_DIVULGACAO_DE_INDICADORES = 1
SEM_VALOR_SIDRA = frozenset({"..", "...", "-", "X"})


class Periodo(StrEnum):
    TRIMESTRE = "trimestre"  # D3C = AAAATT (trimestre civil)
    TRIMESTRE_MOVEL = "trimestre_movel"  # D3C = AAAAMM (último mês do trimestre móvel)


@dataclass(frozen=True)
class SerieSidra:
    """Uma série do SIDRA: nome canônico em `macro`, consulta da API e regra de divulgação."""

    serie: str
    tabela: int
    consulta: str  # caminho depois de `values/`
    produto: ProdutoIbge
    periodo: Periodo

    @property
    def pedido(self) -> str:
        return f"sidra/{self.tabela}"

    @property
    def url(self) -> str:
        return URL_SIDRA + self.consulta

    def __post_init__(self) -> None:
        if self.serie not in SERIES_MACRO:
            raise ValueError(f"série {self.serie!r} fora de SERIES_MACRO (mercado.tabelas.schemas)")


SERIES_SIDRA = (
    # PIB a preços de mercado: variação contra o trimestre anterior, com ajuste sazonal (%), e índice encadeado
    # com ajuste sazonal (média de 1995 = 100).
    SerieSidra(
        "pib_var_trimestral", 5932, "t/5932/n1/all/v/6564/p/all/c11255/90707", ProdutoIbge.PIB, Periodo.TRIMESTRE
    ),
    SerieSidra("pib_indice_dessaz", 1621, "t/1621/n1/all/v/584/p/all/c11255/90707", ProdutoIbge.PIB, Periodo.TRIMESTRE),
    # Taxa de desocupação (%), PNAD Contínua: trimestre civil e trimestre móvel (desde 2012).
    SerieSidra(
        "desemprego_trimestral", 4099, "t/4099/n1/all/v/4099/p/all", ProdutoIbge.PNAD_TRIMESTRAL, Periodo.TRIMESTRE
    ),
    SerieSidra(
        "desemprego_movel", 6381, "t/6381/n1/all/v/4099/p/all", ProdutoIbge.PNAD_MENSAL, Periodo.TRIMESTRE_MOVEL
    ),
)

_CAMINHO = re.compile(rf"^{FONTE}/(calendario|sidra/\d+)_(\d{{4}}-\d{{2}}-\d{{2}})\.json$")


@dataclass(frozen=True, order=True)
class ArquivoIbge:
    """Uma cópia datada de uma consulta (`calendario` ou `sidra/<tabela>`)."""

    pedido: str
    dia: date

    @classmethod
    def do_caminho(cls, caminho: str) -> ArquivoIbge | None:
        casamento = _CAMINHO.fullmatch(caminho)
        if casamento is None:
            return None
        return cls(casamento.group(1), date.fromisoformat(casamento.group(2)))


# --- calendário ----------------------------------------------------------------------------------


class CalendarioIbgeAusente(LookupError):
    """Nenhuma cópia do calendário do IBGE no armazém: sem ele, as divulgações não têm data oficial."""


@dataclass(frozen=True)
class LiberacaoIbge:
    publicado_em: date
    liberado_em: date
    aproximada: bool  # True = defasagem fixa (RF-18a), sem data oficial


@dataclass(frozen=True)
class DivulgacoesIbge:
    """Data oficial de divulgação de cada (produto, fim do período de referência) do calendário do IBGE."""

    datas: Mapping[tuple[ProdutoIbge, date], date]

    def liberacao(self, produto: ProdutoIbge, fim_periodo: date, cal: Calendario) -> LiberacaoIbge:
        """Publicação e liberação do período: pela data do calendário ou, sem ela, pela defasagem fixa."""
        oficial = self.datas.get((produto, fim_periodo))
        if oficial is not None:
            return LiberacaoIbge(oficial, liberado_ibge(oficial, aproximada=False, cal=cal), aproximada=False)
        aproximada = divulgacao_aproximada_ibge(produto, fim_periodo, cal)
        return LiberacaoIbge(aproximada, liberado_ibge(aproximada, aproximada=True, cal=cal), aproximada=True)

    @classmethod
    def do_calendario(cls, conteudo: bytes, onde: str) -> DivulgacoesIbge:
        """Lê o JSON do calendário (`items`) e guarda as divulgações de indicadores dos produtos conhecidos.

        Um produto com duas datas para o mesmo período (remarcação) fica com a mais tardia (conservador).
        Item sem mês de referência é ignorado (o calendário tem um assim, PNAD de 30/10/2018).
        """
        dados = ler_json(conteudo, onde)
        if not isinstance(dados, dict) or not isinstance(dados.get("items"), list):
            raise ErroFormatoMacro(f"{onde}: esperado um objeto com a lista 'items'")
        if dados.get("totalPages") not in (None, 0, 1):
            log.warning("%s: calendário com %s páginas; só a primeira foi baixada", onde, dados.get("totalPages"))
        datas: dict[tuple[ProdutoIbge, date], date] = {}
        for item in dados["items"]:
            chave_data = _divulgacao(item, onde)
            if chave_data is not None:
                chave, divulgacao = chave_data
                datas[chave] = max(divulgacao, datas.get(chave, divulgacao))
        return cls(datas)


def _divulgacao(item: Any, onde: str) -> tuple[tuple[ProdutoIbge, date], date] | None:
    if not isinstance(item, dict):
        raise ErroFormatoMacro(f"{onde}: item do calendário não é objeto: {item!r}")
    produto_id = item.get("produto_id")
    if isinstance(produto_id, bool) or not isinstance(produto_id, int):
        return None  # sem produto (ou não numérico): não é um dos indicadores de `PRODUTO_CALENDARIO`
    produto = PRODUTO_CALENDARIO.get(produto_id)
    if produto is None or item.get("tipo_id") != TIPO_DIVULGACAO_DE_INDICADORES:
        return None
    try:
        # Produtos mensais só preenchem o início; os trimestrais trazem o último mês do trimestre no fim.
        ano, mes = int(item["ano_referencia_fim"]), int(item["mes_referencia_fim"])
        if not ano:
            ano, mes = int(item["ano_referencia_inicio"]), int(item["mes_referencia_inicio"])
        texto = str(item["data_divulgacao"])
    except (KeyError, TypeError, ValueError) as erro:
        raise ErroFormatoMacro(f"{onde}: item do calendário incompleto: {item!r}") from erro
    if not 1 <= mes <= 12:
        log.warning("%s: divulgação sem mês de referência ignorada: %s %s", onde, item.get("titulo"), texto)
        return None
    return (produto, fim_do_mes(ano, mes)), data_br(texto[:10], onde)


# --- SIDRA ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ValorSidra:
    data_ref: date  # primeiro dia do período
    fim_periodo: date  # último dia do período (chave do calendário)
    valor: Any  # Decimal


def ler_sidra(conteudo: bytes, serie: SerieSidra, onde: str) -> list[ValorSidra]:
    """Valores com período da resposta do SIDRA, em ordem de período (os sem valor ficam de fora)."""
    dados = ler_json(conteudo, onde)
    if not isinstance(dados, list) or not dados or not isinstance(dados[0], dict) or dados[0].get("V") != "Valor":
        raise ErroFormatoMacro(f"{onde}: esperada uma lista com o cabeçalho do SIDRA na primeira linha")
    valores: dict[date, ValorSidra] = {}
    for linha in dados[1:]:
        if not isinstance(linha, dict) or not isinstance(linha.get("V"), str) or not isinstance(linha.get("D3C"), str):
            raise ErroFormatoMacro(f"{onde}: linha do SIDRA sem V/D3C: {linha!r}")
        if linha["V"].strip() in SEM_VALOR_SIDRA:
            continue
        data_ref, fim = _periodo(linha["D3C"], serie.periodo, onde)
        if data_ref in valores:
            raise ErroFormatoMacro(f"{onde}: período {linha['D3C']} repetido")
        valores[data_ref] = ValorSidra(data_ref, fim, decimal_ponto(linha["V"], CASAS_VALOR_MACRO, onde))
    return [valores[d] for d in sorted(valores)]


def _periodo(codigo: str, periodo: Periodo, onde: str) -> tuple[date, date]:
    """(primeiro dia, último dia) do período `AAAATT` (trimestre) ou `AAAAMM` (fim do trimestre móvel)."""
    if not re.fullmatch(r"\d{6}", codigo):
        raise ErroFormatoMacro(f"{onde}: período fora do formato: {codigo!r}")
    ano, numero = int(codigo[:4]), int(codigo[4:])
    if periodo is Periodo.TRIMESTRE:
        if not 1 <= numero <= 4:
            raise ErroFormatoMacro(f"{onde}: trimestre inválido: {codigo!r}")
        return date(ano, 3 * numero - 2, 1), fim_do_mes(ano, 3 * numero)
    if not 1 <= numero <= 12:
        raise ErroFormatoMacro(f"{onde}: mês inválido: {codigo!r}")
    inicio_ano, inicio_mes = (ano, numero - 2) if numero > 2 else (ano - 1, numero + 10)
    return date(inicio_ano, inicio_mes, 1), fim_do_mes(ano, numero)


# --- fonte ---------------------------------------------------------------------------------------


class IbgeFonte:
    """SIDRA + calendário integrados ao armazém: pendentes -> baixar -> disponíveis -> normalizar."""

    nome = FONTE

    def __init__(
        self,
        armazem: Armazem,
        *,
        calendario: Calendario,
        desde: date = INICIO_PADRAO,
        series: tuple[SerieSidra, ...] = SERIES_SIDRA,
    ):
        self._armazem = armazem
        self._cal = calendario
        self._desde = desde
        self._series = {s.pedido: s for s in series}
        # O bruto interpretado uma vez: validação (`disponiveis`), normalização e `divulgacoes()` dividem.
        self._calendarios: Lidos[DivulgacoesIbge] = Lidos()
        self._sidras: Lidos[list[ValorSidra]] = Lidos()

    def _url(self, pedido: str) -> str:
        return URL_CALENDARIO if pedido == PEDIDO_CALENDARIO else self._series[pedido].url

    @property
    def pedidos(self) -> tuple[str, ...]:
        return (PEDIDO_CALENDARIO, *self._series)

    def pendentes(self, ate: date) -> list[ItemDownload]:
        """Cada consulta sem a cópia de hoje (o SIDRA e o calendário se sobrescrevem; `ate` não muda nada)."""
        itens = []
        for pedido in self.pedidos:
            nome = f"{pedido}.json"
            if not self._armazem.tem_ok(FONTE, self._url(pedido), nome, datado=True):
                itens.append(ItemDownload(FONTE, self._url(pedido), nome, datado=True))
        return itens

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        return baixar_item(self._armazem, item)

    def disponiveis(self) -> dict[str, ResultadoDownload]:
        """A cópia que vale de cada consulta (`calendario`, `sidra/<tabela>`): a mais recente no disco e
        válida (sem nenhuma válida, a mais recente no disco, para a normalização registrar o erro)."""
        return self._copias(self.pedidos)

    def _copias(self, pedidos: Iterable[str]) -> dict[str, ResultadoDownload]:
        consultas = frozenset(pedidos)
        escolhidas = copias_que_valem(
            self._armazem,
            FONTE,
            do_caminho=ArquivoIbge.do_caminho,
            consultas=lambda arquivo: [arquivo.pedido] if arquivo.pedido in consultas else [],
            preferencia=lambda arquivo: -arquivo.dia.toordinal(),
            valida=lambda bruto, arquivo: (
                self._calendario(bruto) if arquivo.pedido == PEDIDO_CALENDARIO else self._sidra(bruto, arquivo.pedido)
            ),
        )
        return {pedido: bruto for pedido, (_, bruto) in escolhidas.items()}

    def _calendario(self, bruto: ResultadoDownload) -> DivulgacoesIbge:
        onde = str(bruto.caminho)
        return self._calendarios.ler(bruto, lambda conteudo: DivulgacoesIbge.do_calendario(conteudo, onde))

    def _sidra(self, bruto: ResultadoDownload, pedido: str) -> list[ValorSidra]:
        serie = self._series[pedido]
        return self._sidras.ler(bruto, lambda conteudo: ler_sidra(conteudo, serie, str(bruto.caminho)))

    def _divulgacoes(self, brutos: Mapping[str, ResultadoDownload]) -> DivulgacoesIbge:
        bruto = brutos.get(PEDIDO_CALENDARIO)
        if bruto is None:
            raise CalendarioIbgeAusente(f"{FONTE}: nenhuma cópia do calendário de divulgações no armazém")
        return self._calendario(bruto)

    def divulgacoes(self) -> DivulgacoesIbge:
        """As divulgações da cópia do calendário que vale no armazém (para o IPCA da fonte `bcb`)."""
        return self._divulgacoes(self._copias((PEDIDO_CALENDARIO,)))

    def normalizar(self, brutos: Mapping[str, ResultadoDownload]) -> dict[str, pl.DataFrame]:
        """Tabela `macro` com as séries do SIDRA (uma cópia por consulta, a que vale), desde `desde`; as datas
        vêm da cópia do calendário em `brutos` (`CalendarioIbgeAusente` se há SIDRA e não há calendário)."""
        sidra = {p: bruto for p, bruto in brutos.items() if p in self._series}
        divulgacoes = self._divulgacoes(brutos) if sidra else DivulgacoesIbge({})
        partes = [
            self._linhas(self._series[p], self._sidra(bruto, p), divulgacoes, bruto) for p, bruto in sidra.items()
        ]
        return {TABELA.nome: pl.concat([pl.DataFrame(schema=TABELA.schema), *partes]).sort(TABELA.chave)}

    def _linhas(
        self, serie: SerieSidra, valores: Iterable[ValorSidra], divulgacoes: DivulgacoesIbge, bruto: ResultadoDownload
    ) -> pl.DataFrame:
        linhas = []
        for v in valores:
            if v.data_ref < self._desde:
                continue
            lib = divulgacoes.liberacao(serie.produto, v.fim_periodo, self._cal)
            qualidade = "aproximado" if lib.aproximada else "revisado"
            linhas.append((serie.serie, v.data_ref, v.valor, lib.publicado_em, lib.liberado_em, qualidade))
        return quadro(TABELA.schema, linhas, fonte=FONTE, carga_id=bruto.carga_id)


if TYPE_CHECKING:
    _conforme: type[Fonte[str]] = IbgeFonte
