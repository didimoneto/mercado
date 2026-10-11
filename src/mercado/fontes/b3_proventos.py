"""Fonte `b3_proventos`: proventos e eventos societários das empresas listadas -> tabela `proventos`.

Os serviços da B3, as consultas, os nomes dos brutos e a leitura dos JSON estão em
`mercado.fontes.b3_proventos_brutos`. Aqui: quais emissores consultar, qual cópia de cada consulta vale,
a normalização e a carga.

Emissores consultados: os do tipo "1" (empresas) da lista da B3 e os emissores das ações do COTAHIST
(lote padrão; `mercado.regras.classes.expr_emissor_do_ticker`), com o nome de pregão da lista ou, para
os deslistados, o último NOMRES do COTAHIST. FIIs, ETFs e BDRs não estão nesses serviços.

Cada carga grava uma cópia datada de cada consulta; `baixar` de uma página 1 baixa as demais páginas da
mesma consulta (o total só se conhece depois da primeira). De cada consulta vale a cópia mais recente
**completa e válida** (todas as páginas do mesmo dia no disco, somando o total informado, no formato);
uma cópia ruim cai para a anterior. `disponiveis` devolve só essa cópia de cada consulta e confere os
dias do mais novo para o mais antigo, parando na primeira que vale: o custo não cresce com os dias.

Linhas (`mercado.tabelas.schemas.PROVENTOS`): o evento liga-se ao preço pelo **ISIN**. Nos proventos em
dinheiro o ISIN é o do ticker da espécie (`mercado.regras.classes.ticker_da_especie`: PETR + PN -> PETR4)
no último pregão até a data-com (ou, se o ticker só começou depois, no primeiro pregão dele: troca de
código com o mesmo ISIN); nos eventos, o ISIN informado. `ticker` é o do ISIN no lote padrão na data-com.
`valor` é por ação (`valueCash / quotedPerShares`; antes de ~2000 a B3 cotava por mil ações), `fator` é
a razão do evento (`mercado.regras.ajuste.razao_do_fator_b3`), `data_ex` o pregão seguinte à data-com,
`publicado_em` a data de aprovação e `liberado_em` o pregão seguinte
(`mercado.regras.liberacao.liberado_provento`); `liberado_apos_data_com` marca o alerta da Tarefa 8.0.
Eventos com data-com antes do primeiro pregão da base não mudam nenhum preço dela e ficam de fora, assim
como os eventos errados da B3 listados em `config/regras/correcoes_proventos.yaml` (`mercado.regras.correcoes`;
contados no diagnóstico como `provento_corrigido`).
"""

from __future__ import annotations

import bisect
import logging
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import polars as pl

from mercado.fontes import ItemDownload, baixar_item
from mercado.fontes.b3_json import ErroFormatoB3, data_br, numero_br
from mercado.fontes.b3_proventos_brutos import (
    FONTE,
    BrutoProvento,
    Consulta,
    Emissor,
    Endpoint,
    eh_pagina_1,
    item_dinheiro,
    item_empresas,
    item_eventos,
    ler_copia_eventos,
    ler_copia_paginada,
    ler_pagina,
    outra_pagina,
    validar_copia,
)
from mercado.problemas import Problema, Severidade
from mercado.raw.armazem import Armazem, LinhaManifesto, ResultadoDownload
from mercado.regras.ajuste import TIPOS_DE_RAZAO, TIPOS_SEM_AJUSTE, data_ex, razao_do_fator_b3
from mercado.regras.calendario import Calendario, CalendarioIndisponivel
from mercado.regras.classes import TPMERC_LOTE, expr_emissor_do_ticker, ticker_da_especie
from mercado.regras.correcoes import CorrecoesProventos
from mercado.regras.liberacao import liberado_provento, provento_liberado_depois_da_data_com
from mercado.tabelas.escrita import anos_gravados, caminho_particao, escrever_tabelas
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import TIPO_QUALIDADE, TIPO_VALOR_PROVENTO

if TYPE_CHECKING:
    from mercado.fontes import Fonte

log = logging.getLogger(__name__)

TABELA = REGISTRO["proventos"]
TIPO_EMPRESA = "1"  # `type` da lista da B3 para empresas (os demais: BDRs, emissores de dívida...)

# Rótulos da B3 -> `tipo` (`mercado.regras.ajuste.TIPOS`). Outros rótulos (ex.: "RESG TOTAL RV",
# "INCORPORACAO") não entram na tabela e são contados no diagnóstico.
ROTULOS = {
    "DIVIDENDO": "dividendo",
    "JRS CAP PROPRIO": "jcp",
    "RENDIMENTO": "rendimento",
    "DESDOBRAMENTO": "desdobramento",
    "GRUPAMENTO": "grupamento",
    "BONIFICACAO": "bonificacao",
    "SUBSCRICAO": "subscricao",
}
_ESCALA = Decimal(1).scaleb(-(TIPO_VALOR_PROVENTO.scale or 0))
_JANELA_DESLISTADO = timedelta(days=30)  # sem negócio nos 30 dias até o último pregão: deslistado

_SCHEMA_ATIVOS = {
    "ticker": pl.String,
    "isin": pl.String,
    "primeira": pl.Date,
    "ultima": pl.Date,
    "nomres": pl.String,
    "emissor": pl.String,
}

ChavePagamento = tuple[str, str, date, date, Decimal]  # (isin, tipo, aprovação, data-com, valor)


# --- emissores ---------------------------------------------------------------------------------


def emissores(empresas: Iterable[Mapping[str, Any]], ativos: pl.DataFrame) -> list[Emissor]:
    """Empresas (tipo "1") da lista da B3 + emissores das ações do COTAHIST (`ativos_do_cotahist`).

    O nome de pregão vem da lista da B3; para quem não está nela, do último NOMRES do COTAHIST.
    """
    nomes: dict[str, str] = {}
    cotahist = ativos.drop_nulls("emissor").sort("ultima").group_by("emissor").agg(pl.col("nomres").last())
    for emissor, nomres in cotahist.iter_rows():
        if nomres and nomres.strip():
            nomes[emissor] = nomres.strip()
    for empresa in empresas:
        if empresa.get("type") != TIPO_EMPRESA:
            continue
        try:
            listada = Emissor(str(empresa.get("issuingCompany") or ""), str(empresa.get("tradingName") or "").strip())
        except ValueError:
            continue
        nomes[listada.codigo] = listada.nome_pregao
    validos = []
    for codigo, nome in nomes.items():
        try:
            validos.append(Emissor(codigo, nome))
        except ValueError:
            continue
    return sorted(validos)


def ativos_do_cotahist(raiz_parquet: Path) -> pl.DataFrame:
    """(ticker, isin, primeira, ultima, nomres, emissor) de cada ação negociada no lote padrão (`precos`).

    É o que liga os proventos aos ativos (ticker da espécie -> ISIN) e dá os emissores do COTAHIST, com
    o último NOMRES (nome de pregão) de cada ticker e o emissor do ticker (nulo se o sufixo não é de
    ação: `expr_emissor_do_ticker`).
    """
    partes = [
        pl.scan_parquet(caminho_particao(raiz_parquet, "precos", ano))
        .filter((pl.col("tpmerc") == TPMERC_LOTE) & (pl.col("classe") == "acao"))
        .select("data", "ticker", "isin", "nomres")
        for ano in anos_gravados(raiz_parquet, "precos")
    ]
    if not partes:
        return pl.DataFrame(schema=_SCHEMA_ATIVOS)
    return (
        pl.concat(partes)
        .sort("data")
        .group_by("ticker", "isin")
        .agg(pl.col("data").min().alias("primeira"), pl.col("data").max().alias("ultima"), pl.col("nomres").last())
        .with_columns(emissor=expr_emissor_do_ticker(pl.col("ticker")))
        .sort("ticker", "primeira", "isin")
        .collect()
    )


# --- resolução ISIN/ticker ---------------------------------------------------------------------


class _Resolvedor:
    """Liga ticker -> ISIN e ISIN -> ticker em uma data, pelos períodos de negociação do lote padrão."""

    def __init__(self, ativos: pl.DataFrame):
        self._por_ticker: dict[str, list[tuple[date, date, str]]] = defaultdict(list)
        self._por_isin: dict[str, list[tuple[date, date, str]]] = defaultdict(list)
        for ticker, isin, primeira, ultima in ativos.select("ticker", "isin", "primeira", "ultima").iter_rows():
            self._por_ticker[ticker].append((primeira, ultima, isin))
            self._por_isin[isin].append((primeira, ultima, ticker))
        for periodos in (*self._por_ticker.values(), *self._por_isin.values()):
            periodos.sort()

    @staticmethod
    def _em(periodos: list[tuple[date, date, str]], d: date) -> str | None:
        """O valor do período mais recente iniciado até `d`; sem nenhum, o do primeiro período depois."""
        if not periodos:
            return None
        indice = bisect.bisect_right([p[0] for p in periodos], d)
        return periodos[indice - 1][2] if indice else periodos[0][2]

    def isin_do_ticker(self, ticker: str, d: date) -> str | None:
        return self._em(self._por_ticker.get(ticker, []), d)

    def ticker_do_isin(self, isin: str, d: date) -> str | None:
        return self._em(self._por_isin.get(isin, []), d)


# --- eventos lidos dos JSON --------------------------------------------------------------------


@dataclass(frozen=True)
class _EventoBase:
    emissor: str
    tipo: str
    data_aprovacao: date
    data_com: date
    valor: Decimal | None
    fator: Decimal | None
    carga_id: str


@dataclass(frozen=True)
class _Dinheiro(_EventoBase):
    """Provento em dinheiro: a B3 informa a espécie (ON/PN...), não o ativo."""

    especie: str

    @property
    def ativo_informado(self) -> str:
        return self.especie

    def isin(self, ativos: _Resolvedor) -> str | None:
        """O ISIN do ticker da espécie na data-com."""
        ticker = ticker_da_especie(self.emissor, self.especie)
        return None if ticker is None else ativos.isin_do_ticker(ticker, self.data_com)


@dataclass(frozen=True)
class _EventoSocietario(_EventoBase):
    """Desdobramento, grupamento, bonificação ou subscrição: a B3 informa o ISIN."""

    isin_informado: str

    @property
    def ativo_informado(self) -> str:
        return self.isin_informado

    def isin(self, ativos: _Resolvedor) -> str | None:
        return self.isin_informado


_Evento = _Dinheiro | _EventoSocietario

TipoOcorrencia = Literal["rotulo_ignorado", "invalido", "sem_ativo", "anterior_a_base", "corrigido"]


@dataclass(frozen=True)
class _Ocorrencia:
    """Uma linha da B3 que não virou linha da tabela, e por quê (vira o `DiagnosticoProventos`)."""

    tipo: TipoOcorrencia
    texto: str = ""


def _quantizar(valor: Decimal | None) -> Decimal | None:
    return None if valor is None else valor.quantize(_ESCALA, rounding=ROUND_HALF_EVEN)


def _evento_dinheiro(emissor: str, linha: Mapping[str, Any], carga_id: str) -> _Dinheiro | _Ocorrencia:
    rotulo = str(linha.get("corporateAction") or "").strip()
    tipo = ROTULOS.get(rotulo)
    if tipo is None or tipo in TIPOS_DE_RAZAO or tipo in TIPOS_SEM_AJUSTE:
        return _Ocorrencia("rotulo_ignorado", rotulo)
    try:
        aprovacao, data_com = data_br(linha.get("dateApproval")), data_br(linha.get("lastDatePriorEx"))
        valor, cotacao = numero_br(linha.get("valueCash")), numero_br(linha.get("quotedPerShares"))
    except ErroFormatoB3 as erro:
        return _Ocorrencia("invalido", f"{emissor} {rotulo}: {erro}")
    especie = str(linha.get("typeStock") or "").strip()
    if aprovacao is None or data_com is None or valor is None or valor < 0 or not cotacao or cotacao <= 0:
        return _Ocorrencia(
            "invalido", f"{emissor} {especie} {rotulo} {linha.get('lastDatePriorEx')}: sem data ou valor"
        )
    return _Dinheiro(emissor, tipo, aprovacao, data_com, valor / cotacao, None, carga_id, especie)


def _evento_societario(emissor: str, linha: Mapping[str, Any], carga_id: str) -> _EventoSocietario | _Ocorrencia:
    rotulo = str(linha.get("label") or "").strip()
    tipo = ROTULOS.get(rotulo)
    if tipo is None or (tipo not in TIPOS_DE_RAZAO and tipo not in TIPOS_SEM_AJUSTE):
        return _Ocorrencia("rotulo_ignorado", rotulo)
    campo = "percentage" if tipo == "subscricao" else "factor"
    try:
        aprovacao, data_com = data_br(linha.get("approvedOn")), data_br(linha.get("lastDatePrior"))
        fator_b3 = numero_br(linha.get(campo))
        preco = numero_br(linha.get("priceUnit")) if tipo == "subscricao" else None
        razao = razao_do_fator_b3(tipo, fator_b3) if fator_b3 is not None else None
    except (ErroFormatoB3, ValueError) as erro:
        return _Ocorrencia("invalido", f"{emissor} {rotulo}: {erro}")
    isin = str(linha.get("isinCode") or "").strip()
    if aprovacao is None or data_com is None or razao is None or not isin:
        return _Ocorrencia("invalido", f"{emissor} {rotulo} {linha.get('lastDatePrior')}: sem data, fator ou ISIN")
    return _EventoSocietario(emissor, tipo, aprovacao, data_com, preco, razao, carga_id, isin)


def _separar(lidos: Iterable[_Evento | _Ocorrencia]) -> tuple[list[_Evento], list[_Ocorrencia]]:
    eventos: list[_Evento] = []
    ocorrencias: list[_Ocorrencia] = []
    for lido in lidos:
        if isinstance(lido, _Ocorrencia):
            ocorrencias.append(lido)
        else:
            eventos.append(lido)
    return eventos, ocorrencias


def _pagamentos(cash_dividends: Iterable[Mapping[str, Any]]) -> Iterator[tuple[ChavePagamento, date]]:
    """((isin, tipo, aprovação, data-com, valor), data de pagamento) dos proventos recentes do suplemento."""
    for linha in cash_dividends:
        tipo = ROTULOS.get(str(linha.get("label") or "").strip())
        try:
            aprovacao, data_com = data_br(linha.get("approvedOn")), data_br(linha.get("lastDatePrior"))
            pagamento, valor = data_br(linha.get("paymentDate")), numero_br(linha.get("rate"))
        except ErroFormatoB3:
            continue
        isin = str(linha.get("isinCode") or "").strip()
        if tipo and isin and aprovacao and data_com and pagamento and valor is not None:
            yield (isin, tipo, aprovacao, data_com, valor.quantize(_ESCALA, rounding=ROUND_HALF_EVEN)), pagamento


@dataclass(frozen=True)
class _LeituraEmissor:
    """O que vale de um emissor: eventos, pagamentos conhecidos e o que ficou de fora."""

    eventos: list[_Evento]
    ocorrencias: list[_Ocorrencia]
    pagamentos: list[tuple[ChavePagamento, date]]
    sem_proventos: bool  # nada nas duas APIs (RF-10)


# --- diagnóstico -------------------------------------------------------------------------------


@dataclass(frozen=True)
class DiagnosticoProventos:
    """O que a normalização não conseguiu pôr na tabela (log e relatório de qualidade da Tarefa 8.0)."""

    emissores: list[str] = field(default_factory=list)  # emissores com alguma cópia válida
    sem_proventos: dict[str, date | None] = field(default_factory=dict)  # emissor -> última negociação (RF-10)
    deslistados_sem_proventos: list[str] = field(default_factory=list)
    sem_ativo: list[str] = field(default_factory=list)  # eventos sem ativo no COTAHIST
    rotulos_ignorados: Counter[str] = field(default_factory=Counter)
    anteriores_a_base: int = 0
    invalidos: list[str] = field(default_factory=list)  # linhas sem data ou valor coerente
    erros: dict[str, str] = field(default_factory=dict)  # emissor (ou "empresas") -> por que ficou sem cópia
    liberados_apos_data_com: int = 0
    corrigidos: list[str] = field(default_factory=list)  # ignorados por `config/regras/correcoes_proventos.yaml`

    def problemas(self) -> list[Problema]:
        onde = f"{FONTE}/{TABELA.nome}"
        problemas = [
            Problema(Severidade.ALERTA, "proventos_sem_copia_valida", f"{onde}/{e}", motivo)
            for e, motivo in sorted(self.erros.items())
        ]
        if self.deslistados_sem_proventos:
            problemas.append(
                Problema(
                    Severidade.INFORMATIVO,
                    "proventos_deslistados",
                    onde,
                    f"{len(self.deslistados_sem_proventos)} emissor(es) deslistado(s) sem provento na B3 (RF-10)",
                    ", ".join(self.deslistados_sem_proventos[:20]),
                )
            )
        if self.liberados_apos_data_com:
            problemas.append(
                Problema(
                    Severidade.ALERTA,
                    "provento_liberado_apos_data_com",
                    onde,
                    f"{self.liberados_apos_data_com} provento(s) ficaram públicos depois da data-com",
                )
            )
        for check, itens, texto in (
            ("provento_sem_ativo", self.sem_ativo, "evento(s) sem ativo correspondente no COTAHIST"),
            ("provento_invalido", self.invalidos, "linha(s) com data ou valor fora do esperado"),
            ("provento_corrigido", self.corrigidos, "evento(s) da B3 ignorado(s) pela lista de correções"),
        ):
            if itens:
                problemas.append(
                    Problema(Severidade.INFORMATIVO, check, onde, f"{len(itens)} {texto}", "; ".join(itens[:10]))
                )
        if self.rotulos_ignorados:
            descricao = ", ".join(f"{r} ({n})" for r, n in self.rotulos_ignorados.most_common())
            problemas.append(
                Problema(Severidade.INFORMATIVO, "provento_rotulo_ignorado", onde, "rótulos sem ajuste", descricao)
            )
        return problemas


# --- fonte -------------------------------------------------------------------------------------


Copia = tuple[date, dict[int, ResultadoDownload]]  # (dia, página -> bruto) de uma consulta


class B3ProventosFonte:
    """Proventos da B3 integrados ao armazém: pendentes -> baixar -> disponíveis -> normalizar.

    `ativos` vem de `ativos_do_cotahist` (a base precisa ter o COTAHIST carregado), `calendario` dá a
    data-ex e o `liberado_em`, `pagina` é o pageSize das consultas paginadas (`Config.b3.pagina_proventos`) e
    `correcoes` diz os eventos errados da B3 a ignorar (`carregar_correcoes()`, de
    `config/regras/correcoes_proventos.yaml`, passado por quem monta a fonte, como as ETFs do COTAHIST).
    """

    nome = FONTE

    def __init__(
        self,
        armazem: Armazem,
        *,
        ativos: pl.DataFrame,
        calendario: Calendario,
        pagina: int,
        correcoes: CorrecoesProventos,
    ):
        faltam = set(_SCHEMA_ATIVOS) - set(ativos.columns)
        if faltam:
            raise ValueError(f"`ativos` sem as colunas {sorted(faltam)} (use `ativos_do_cotahist`)")
        self._armazem = armazem
        self._ativos = ativos
        self._calendario = calendario
        self._pagina = pagina
        self._correcoes = correcoes

    # --- download ---------------------------------------------------------------------------

    def emissores(self) -> list[Emissor]:
        """Emissores a consultar, com a lista de empresas mais recente já baixada (se houver)."""
        empresas, _ = _ler_empresas(_mais_recentes(self._copias_que_valem("empresas")))
        return emissores(empresas, self._ativos)

    def pendentes(self, ate: date) -> list[ItemDownload]:
        """A lista de empresas e, de cada emissor, as consultas sem cópia completa de hoje.

        `ate` não muda nada: as consultas trazem todo o histórico do emissor, então só a cópia do dia conta.
        """
        itens = []
        empresas = item_empresas(1, self._pagina)
        if not self._completo_hoje(empresas):
            itens.append(empresas)
        for emissor in self.emissores():
            eventos = item_eventos(emissor)
            if not self._armazem.tem_ok(FONTE, eventos.url, eventos.nome, datado=True):
                itens.append(eventos)
            dinheiro = item_dinheiro(emissor, 1, self._pagina)
            if not self._completo_hoje(dinheiro):
                itens.append(dinheiro)
        return itens

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        """Baixa `item`; numa página 1 paginada, também as demais páginas da mesma consulta.

        Devolve o resultado da página 1 se todas deram certo, senão a primeira falha. Uma página 1 fora
        do formato não dispara as outras (a normalização acusa a cópia incompleta).
        """
        primeira = baixar_item(self._armazem, item)
        if not primeira.ok or not eh_pagina_1(item):
            return primeira
        try:
            total = ler_pagina(primeira.caminho.read_bytes(), item.url).total_paginas
        except ErroFormatoB3 as erro:
            log.error("%s: %s", FONTE, erro)
            return primeira
        for numero in range(2, total + 1):
            resultado = baixar_item(self._armazem, outra_pagina(item, numero))
            if not resultado.ok:
                return resultado
        return primeira

    def baixar_empresas(self) -> ResultadoDownload:
        """A lista de empresas de hoje (antes de `pendentes`, para que ela já defina os emissores)."""
        return self.baixar(item_empresas(1, self._pagina))

    def disponiveis(self) -> dict[BrutoProvento, ResultadoDownload]:
        """De cada consulta, as páginas da cópia que vale (a mais recente completa e válida, conferida com o
        disco); sem nenhuma válida, a mais recente no disco, para a normalização dizer por que não vale."""
        return self._copias_que_valem()

    def _copias_que_valem(self, endpoint: Endpoint | None = None) -> dict[BrutoProvento, ResultadoDownload]:
        por_consulta: dict[Consulta, dict[date, list[tuple[BrutoProvento, LinhaManifesto]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        prefixo = f"{FONTE}/{endpoint}/" if endpoint is not None else None
        for linha in self._armazem.ultimos_ok(FONTE, prefixo=prefixo):
            bruto = BrutoProvento.do_caminho(linha.caminho)
            if bruto is None:
                log.warning("%s: bruto com nome inesperado ignorado: %s", FONTE, linha.caminho)
                continue
            por_consulta[bruto.consulta][bruto.dia].append((bruto, linha))
        brutos: dict[BrutoProvento, ResultadoDownload] = {}
        for consulta, por_dia in por_consulta.items():
            brutos |= self._copia_que_vale(consulta, por_dia)
        return brutos

    def _copia_que_vale(
        self, consulta: Consulta, por_dia: Mapping[date, list[tuple[BrutoProvento, LinhaManifesto]]]
    ) -> dict[BrutoProvento, ResultadoDownload]:
        """Do dia mais novo para o mais antigo, a primeira cópia com todas as páginas no disco e válida; os
        dias mais antigos que ela nem são conferidos."""
        reserva: dict[BrutoProvento, ResultadoDownload] = {}
        for dia in sorted(por_dia, reverse=True):
            copia = {}
            for bruto, linha in por_dia[dia]:
                resultado = self._armazem.conferir(linha)
                if resultado is None:
                    break  # o armazém já avisou que o bruto sumiu ou mudou no disco
                copia[bruto] = resultado
            else:
                try:
                    validar_copia(consulta.endpoint, {b.pagina: r for b, r in copia.items()}, _onde(consulta, dia))
                except ErroFormatoB3 as erro:
                    log.warning("%s: %s", FONTE, erro)
                    reserva = reserva or copia
                    continue
                return copia
        return reserva

    def _completo_hoje(self, pagina1: ItemDownload) -> bool:
        """Se a consulta paginada de `pagina1` tem hoje todas as páginas ok no armazém."""
        resultado = self._armazem.ok_conferido(FONTE, pagina1.url, pagina1.nome, datado=True)
        if resultado is None:
            return False
        try:
            total = ler_pagina(resultado.caminho.read_bytes(), pagina1.url).total_paginas
        except ErroFormatoB3:
            return False
        return all(
            self._armazem.tem_ok(FONTE, outra.url, outra.nome, datado=True)
            for outra in (outra_pagina(pagina1, n) for n in range(2, total + 1))
        )

    # --- normalização -----------------------------------------------------------------------

    def normalizar(self, brutos: Mapping[BrutoProvento, ResultadoDownload]) -> dict[str, pl.DataFrame]:
        return self.normalizar_com_diagnostico(brutos)[0]

    def normalizar_com_diagnostico(
        self, brutos: Mapping[BrutoProvento, ResultadoDownload]
    ) -> tuple[dict[str, pl.DataFrame], DiagnosticoProventos]:
        """Tabela `proventos` com a cópia mais recente de cada consulta em `brutos`, e o diagnóstico."""
        copias = _mais_recentes(brutos)
        empresas, erro_empresas = _ler_empresas(copias)
        erros = {} if erro_empresas is None else {"empresas": erro_empresas}
        por_emissor: dict[str, dict[Consulta, Copia]] = defaultdict(dict)
        for consulta, copia in copias.items():
            if consulta.endpoint != "empresas":
                por_emissor[consulta.emissor][consulta] = copia
        for esperado in emissores(empresas, self._ativos):
            if esperado.codigo not in por_emissor:
                erros[esperado.codigo] = f"{esperado.codigo}: nenhuma cópia ok no armazém"
        eventos: list[_Evento] = []
        ocorrencias: list[_Ocorrencia] = []
        pagamentos: dict[ChavePagamento, list[date]] = defaultdict(list)
        lidos: list[str] = []
        sem_proventos: list[str] = []
        for emissor in sorted(por_emissor):
            leitura = _ler_emissor(emissor, por_emissor[emissor])
            if isinstance(leitura, str):
                erros[emissor] = leitura
                continue
            lidos.append(emissor)
            eventos += leitura.eventos
            ocorrencias += leitura.ocorrencias
            for chave, dia in leitura.pagamentos:
                pagamentos[chave].append(dia)
            if leitura.sem_proventos:
                sem_proventos.append(emissor)
        df, ocorrencias_linhas = self._linhas(eventos, pagamentos)
        ocorrencias += ocorrencias_linhas
        ultima_negociacao = self._ultima_negociacao()
        sem_proventos_em = {e: ultima_negociacao.get(e) for e in sem_proventos}
        por_tipo: dict[TipoOcorrencia, list[str]] = defaultdict(list)
        for ocorrencia in ocorrencias:
            por_tipo[ocorrencia.tipo].append(ocorrencia.texto)
        diag = DiagnosticoProventos(
            emissores=lidos,
            sem_proventos=sem_proventos_em,
            deslistados_sem_proventos=self._deslistados(sem_proventos_em),
            sem_ativo=por_tipo["sem_ativo"],
            rotulos_ignorados=Counter(por_tipo["rotulo_ignorado"]),
            anteriores_a_base=len(por_tipo["anterior_a_base"]),
            invalidos=por_tipo["invalido"],
            erros=erros,
            liberados_apos_data_com=int(df["liberado_apos_data_com"].sum()),
            corrigidos=por_tipo["corrigido"],
        )
        return {TABELA.nome: df}, diag

    def _ultima_negociacao(self) -> dict[str, date]:
        por_emissor = self._ativos.drop_nulls("emissor").group_by("emissor").agg(pl.col("ultima").max())
        return dict(por_emissor.select("emissor", "ultima").iter_rows())

    def _deslistados(self, sem_proventos: Mapping[str, date | None]) -> list[str]:
        ultimo = self._calendario.ultimo_pregao_conhecido
        if ultimo is None:
            return []
        return sorted(e for e, d in sem_proventos.items() if d is not None and d < ultimo - _JANELA_DESLISTADO)

    def _linhas(
        self, eventos: list[_Evento], pagamentos: Mapping[ChavePagamento, list[date]]
    ) -> tuple[pl.DataFrame, list[_Ocorrencia]]:
        cal = self._calendario
        primeiro = cal.primeiro_pregao_conhecido
        ativos = _Resolvedor(self._ativos)
        linhas = []
        ocorrencias = []
        for evento in eventos:
            if primeiro is None or evento.data_com < primeiro:
                ocorrencias.append(_Ocorrencia("anterior_a_base"))
                continue
            isin = evento.isin(ativos)
            ticker = ativos.ticker_do_isin(isin, evento.data_com) if isin else None
            if isin is None or ticker is None:
                descricao = f"{evento.emissor} {evento.ativo_informado} {evento.tipo} {evento.data_com.isoformat()}"
                ocorrencias.append(_Ocorrencia("sem_ativo", descricao))
                continue
            motivo = self._correcoes.motivo(isin, evento.tipo, evento.data_com)
            if motivo is not None:
                descricao = f"{ticker} {evento.tipo} {evento.data_com.isoformat()}: {motivo}"
                ocorrencias.append(_Ocorrencia("corrigido", descricao))
                continue
            try:
                ex: date | None = data_ex(evento.data_com, cal)
            except CalendarioIndisponivel:
                ex = None
            liberado = liberado_provento(evento.data_aprovacao, cal)
            linhas.append(
                {
                    "emissor": evento.emissor,
                    "ticker": ticker,
                    "isin": isin,
                    "tipo": evento.tipo,
                    "data_aprovacao": evento.data_aprovacao,
                    "data_com": evento.data_com,
                    "data_ex": ex,
                    "valor": _quantizar(evento.valor),
                    "fator": _quantizar(evento.fator),
                    "liberado_apos_data_com": provento_liberado_depois_da_data_com(liberado, data_com=evento.data_com),
                    "publicado_em": evento.data_aprovacao,
                    "liberado_em": liberado,
                    "carga_id": evento.carga_id,
                }
            )
        return _finalizar(linhas, pagamentos), ocorrencias


if TYPE_CHECKING:
    _conforme: type[Fonte[BrutoProvento]] = B3ProventosFonte


def _onde(consulta: Consulta, dia: date) -> str:
    return " ".join(p for p in (consulta.emissor, consulta.endpoint, consulta.nome, dia.isoformat()) if p)


def _mais_recentes(brutos: Mapping[BrutoProvento, ResultadoDownload]) -> dict[Consulta, Copia]:
    """A cópia (dia mais recente) de cada consulta em `brutos`."""
    por_dia: dict[Consulta, dict[date, dict[int, ResultadoDownload]]] = defaultdict(lambda: defaultdict(dict))
    for bruto, resultado in brutos.items():
        por_dia[bruto.consulta][bruto.dia][bruto.pagina] = resultado
    return {consulta: max(dias.items(), key=lambda item: item[0]) for consulta, dias in por_dia.items()}


def _ler_empresas(copias: Mapping[Consulta, Copia]) -> tuple[list[dict[str, Any]], str | None]:
    """Empresas da cópia da lista (vazia se não houver) e o erro, se ela não vale."""
    consulta = Consulta("empresas", "", "")
    if consulta not in copias:
        return [], None
    dia, paginas = copias[consulta]
    try:
        return ler_copia_paginada(paginas, _onde(consulta, dia)), None
    except ErroFormatoB3 as erro:
        log.warning("%s: %s", FONTE, erro)
        return [], str(erro)


def _ler_emissor(emissor: str, copias: Mapping[Consulta, Copia]) -> _LeituraEmissor | str:
    """Eventos do emissor, com os proventos em dinheiro da cópia mais recente (no mesmo dia, a de mais
    registros, entre os nomes de pregão consultados) e os eventos; ou o motivo de não haver cópia válida."""
    dinheiro: list[tuple[date, list[dict[str, Any]], str]] = []
    suplemento: tuple[dict[str, list[dict[str, Any]]], str] | None = None
    erro_dinheiro = f"{emissor}: nenhuma cópia de proventos em dinheiro"
    erro_eventos = f"{emissor}: nenhuma cópia de eventos"
    for consulta, (dia, paginas) in copias.items():
        try:
            if consulta.endpoint == "dinheiro":
                dinheiro.append((dia, ler_copia_paginada(paginas, _onde(consulta, dia)), paginas[1].carga_id))
            else:
                suplemento = (ler_copia_eventos(paginas, _onde(consulta, dia)), paginas[1].carga_id)
        except ErroFormatoB3 as erro:
            if consulta.endpoint == "dinheiro":
                erro_dinheiro = str(erro)
            else:
                erro_eventos = str(erro)
    if not dinheiro:
        return erro_dinheiro
    if suplemento is None:
        return erro_eventos
    _, linhas, carga_dinheiro = max(dinheiro, key=lambda d: (d[0], len(d[1])))
    listas, carga_eventos = suplemento
    eventos_dinheiro, ocorrencias = _separar(_evento_dinheiro(emissor, linha, carga_dinheiro) for linha in linhas)
    societarios, ocorrencias_societarios = _separar(
        _evento_societario(emissor, linha, carga_eventos)
        for linha in listas["stockDividends"] + listas["subscriptions"]
    )
    return _LeituraEmissor(
        eventos=eventos_dinheiro + societarios,
        ocorrencias=ocorrencias + ocorrencias_societarios,
        pagamentos=list(_pagamentos(listas["cashDividends"])),
        sem_proventos=not eventos_dinheiro and not any(listas.values()),
    )


def _finalizar(linhas: list[dict[str, Any]], pagamentos: Mapping[ChavePagamento, list[date]]) -> pl.DataFrame:
    """Parcela (1, 2... entre eventos iguais), data de pagamento e colunas comuns, no schema canônico."""
    proprias = [c for c in TABELA.schema.names() if c not in ("data_pagamento", "parcela", "qualidade", "fonte")]
    esquema = pl.Schema({c: TABELA.schema[c] for c in proprias})
    df = pl.DataFrame(linhas, schema=esquema)
    grupo = ["isin", "tipo", "data_aprovacao", "data_com"]
    df = df.sort([*grupo, "valor", "fator", "carga_id"], nulls_last=False).with_columns(
        parcela=(pl.int_range(pl.len()).over(grupo) + 1).cast(pl.Int32),
        _ordem_valor=pl.int_range(pl.len()).over([*grupo, "valor"]),
        _n_valor=pl.len().over([*grupo, "valor"]),
    )
    datas = []
    for isin, tipo, aprovacao, data_com, valor, ordem, n in df.select(
        *grupo, "valor", "_ordem_valor", "_n_valor"
    ).iter_rows():
        dias = sorted(pagamentos.get((isin, tipo, aprovacao, data_com, valor), [])) if valor is not None else []
        # Só quando o suplemento tem uma data por parcela; senão a data fica desconhecida (nula).
        datas.append(dias[ordem] if len(dias) == n else None)
    return (
        df.with_columns(
            data_pagamento=pl.Series(datas, dtype=pl.Date),
            qualidade=pl.lit("original", dtype=TIPO_QUALIDADE),
            fonte=pl.lit(FONTE),
        )
        .select(TABELA.schema.names())
        .sort(TABELA.chave)
    )


@dataclass
class ResumoProventos:
    """O que uma carga de proventos fez (log e, na Tarefa 8.0, relatório de qualidade)."""

    baixados: list[ResultadoDownload] = field(default_factory=list)
    falhas: list[ResultadoDownload] = field(default_factory=list)
    linhas: int = 0
    anos_gravados: list[int] = field(default_factory=list)
    diagnostico: DiagnosticoProventos = field(default_factory=DiagnosticoProventos)


def carregar_proventos(fonte: B3ProventosFonte, raiz_parquet: Path, ate: date) -> ResumoProventos:
    """Baixa a lista de empresas e as consultas do dia que faltam, e regrava a tabela `proventos` inteira.

    Todas as partições são substituídas (inclusive anos que ficaram sem eventos), porque cada emissor
    traz todo o seu histórico a cada cópia. Os brutos que valem são escolhidos uma vez (`disponiveis`).
    """
    resumo = ResumoProventos()
    empresas = fonte.baixar_empresas()
    (resumo.baixados if empresas.ok else resumo.falhas).append(empresas)
    for item in fonte.pendentes(ate):
        resultado = fonte.baixar(item)
        (resumo.baixados if resultado.ok else resumo.falhas).append(resultado)
    tabelas, resumo.diagnostico = fonte.normalizar_com_diagnostico(fonte.disponiveis())
    df = tabelas[TABELA.nome]
    anos = set(df["data_com"].dt.year().unique().to_list()) | set(anos_gravados(raiz_parquet, TABELA.nome))
    escrever_tabelas(tabelas, raiz_parquet, anos=sorted(anos))
    resumo.linhas, resumo.anos_gravados = df.height, sorted(anos)
    for problema in resumo.diagnostico.problemas():
        log.warning("%s: [%s] %s: %s", problema.onde, problema.severidade, problema.check, problema.descricao)
    log.info("%s: %d linhas de %d emissores", FONTE, df.height, len(resumo.diagnostico.emissores))
    return resumo
