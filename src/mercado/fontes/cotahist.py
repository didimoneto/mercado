"""Fonte `cotahist`: arquivos oficiais de cotações da B3 -> tabelas `pregoes`, `precos` e `opcoes`.

Arquivos (docs/fontes-de-dados.md): anual `COTAHIST_AAAAA.ZIP` para os anos fechados, diário
`COTAHIST_DDDMMAAAA.ZIP` para cada pregão do ano corrente e mensal `COTAHIST_MMMAAAA.ZIP` como
alternativa quando o diário de um mês já fechado falha. Os dias do ano corrente vêm da projeção do
calendário (dias úteis menos `config/feriados.yaml`), então feriado não vira download com falha.

Precedência ao normalizar um ano: anual > mensal > diário. Se o anual existe, os mensais e diários
daquele ano são ignorados; um mensal cobre o mês inteiro e substitui os diários do mês. Assim o mesmo
pregão nunca entra duas vezes, e a partição `ano=AAAA` é refeita inteira a cada carga.

Tabelas (preços por unidade em `Decimal(20, 10)`, FATCOT aplicado por `mercado.regras.lote`):

- `pregoes`: datas presentes no COTAHIST (régua de tempo do sistema; `mercado.regras.calendario`).
- `precos`: mercado à vista (TPMERC 010) e fracionário (020), todos os ativos inclusive deslistados,
  com `classe` de `mercado.regras.classes`. Chave (data, ticker).
- `opcoes`: opções sobre ações e ETFs (`mercado.regras.opcoes`: TPMERC 070 call / 080 put com CODBDI
  78/82; opções de índice ficam fora). strike = PREEXE (já ajustado
  pela bolsa), vencimento = DATVEN, estilo pelo NOMRES, objeto pelo ISIN (CODISI) resolvido para o
  ticker à vista vigente no pregão (último pregão <= D em que o ISIN negociou no lote padrão; nulo se
  nunca negociou antes, para o relatório de qualidade). Chave (data, ticker).

Regras de mercado (classe, fracionário, opções, lote) ficam em `mercado.regras`; aqui só a mecânica:
leitura, precedência, deduplicação e os vínculos ponto-no-tempo por ISIN (`join_asof` backward).

As três tabelas saem no schema canônico (`mercado.tabelas.schemas`), com as colunas comuns:
`publicado_em` = `liberado_em` = o pregão (`mercado.regras.liberacao.expr_liberado_no_pregao`),
`qualidade` = `original`, `fonte` = `cotahist` e `carga_id` = a carga que baixou o bruto de origem
(`ResultadoDownload.carga_id`; mesmo bruto -> mesmo Parquet em qualquer carga).
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import polars as pl

from mercado.fontes import ItemDownload, baixar_item
from mercado.fontes.cotahist_layout import ErroLayout, ler_cotahist
from mercado.raw.armazem import Armazem, ResultadoDownload
from mercado.raw.extracao import ZipRecusado
from mercado.regras.calendario import Calendario, Feriados
from mercado.regras.classes import TPMERC_LOTE, TPMERC_VISTA, expr_classe, expr_codbdi_referencia
from mercado.regras.liberacao import expr_liberado_no_pregao
from mercado.regras.lote import FATCOT_VALIDOS, expr_preco_por_unidade
from mercado.regras.opcoes import expr_eh_opcao_de_acao, expr_estilo, expr_tipo
from mercado.tabelas.escrita import ParticaoInvalida, anos_gravados, caminho_particao, escrever_tabelas
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import TIPO_QUALIDADE, TIPO_VOLUME, SchemaInvalido

if TYPE_CHECKING:
    from mercado.fontes import Fonte

log = logging.getLogger(__name__)

FONTE = "cotahist"
URL_BASE = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/"
INICIO_PADRAO = date(2010, 1, 1)


_NOME_ARQUIVO = re.compile(r"^COTAHIST_(?:A(\d{4})|M(\d{2})(\d{4})|D(\d{2})(\d{2})(\d{4}))\.(?:ZIP|TXT)$", re.I)
_PRECOS = {"abertura": "preabe", "maxima": "premax", "minima": "premin", "medio": "premed", "fechamento": "preult"}
_OFERTAS = {"oferta_compra": "preofc", "oferta_venda": "preofv"}

TipoArquivo = Literal["A", "M", "D"]


@dataclass(frozen=True, order=True)
class ArquivoB3:
    """Um arquivo do COTAHIST: anual (A), mensal (M) ou diário (D)."""

    ano: int
    mes: int  # 0 no anual
    dia: int  # 0 no anual e no mensal
    tipo: TipoArquivo

    def __post_init__(self) -> None:
        """Recusa combinações sem arquivo correspondente na B3 (use `anual`, `mensal` ou `diario`)."""
        if not 1000 <= self.ano <= 9999:
            raise ValueError(f"ArquivoB3: ano {self.ano} não tem 4 dígitos")
        if self.tipo == "A":
            valido = self.mes == 0 and self.dia == 0
        elif self.tipo == "M":
            valido = 1 <= self.mes <= 12 and self.dia == 0
        elif self.tipo == "D":
            try:
                date(self.ano, self.mes, self.dia)
            except ValueError:
                valido = False
            else:
                valido = True
        else:
            valido = False
        if not valido:
            raise ValueError(f"ArquivoB3 inválido: tipo {self.tipo!r}, ano {self.ano}, mês {self.mes}, dia {self.dia}")

    @classmethod
    def anual(cls, ano: int) -> ArquivoB3:
        return cls(ano, 0, 0, "A")

    @classmethod
    def mensal(cls, ano: int, mes: int) -> ArquivoB3:
        return cls(ano, mes, 0, "M")

    @classmethod
    def diario(cls, d: date) -> ArquivoB3:
        return cls(d.year, d.month, d.day, "D")

    @classmethod
    def do_nome(cls, nome: str) -> ArquivoB3 | None:
        """`COTAHIST_A2024.ZIP` -> anual 2024 (também `.TXT`, sem diferenciar maiúsculas).

        None se o nome não casa ou se a data não existe (`COTAHIST_M132026.ZIP`, `COTAHIST_D31022026.ZIP`).
        """
        casamento = _NOME_ARQUIVO.fullmatch(nome)
        if casamento is None:
            return None
        a_ano, m_mes, m_ano, d_dia, d_mes, d_ano = casamento.groups()
        try:
            if a_ano:
                return cls.anual(int(a_ano))
            if m_mes:
                return cls.mensal(int(m_ano), int(m_mes))
            return cls.diario(date(int(d_ano), int(d_mes), int(d_dia)))
        except ValueError:
            return None

    @property
    def nome(self) -> str:
        if self.tipo == "A":
            return f"COTAHIST_A{self.ano}.ZIP"
        if self.tipo == "M":
            return f"COTAHIST_M{self.mes:02d}{self.ano}.ZIP"
        return f"COTAHIST_D{self.dia:02d}{self.mes:02d}{self.ano}.ZIP"

    @property
    def url(self) -> str:
        return URL_BASE + self.nome

    def cobre(self, data: pl.Expr) -> pl.Expr:
        """Expressão booleana: a data está no período deste arquivo."""
        if self.tipo == "A":
            return data.dt.year() == self.ano
        if self.tipo == "M":
            return (data.dt.year() == self.ano) & (data.dt.month() == self.mes)
        return data == date(self.ano, self.mes, self.dia)


def selecionar_por_precedencia(arquivos: list[ArquivoB3]) -> list[ArquivoB3]:
    """Fica com o anual do ano; sem anual, com o mensal de cada mês e os diários dos meses sem mensal."""
    anuais = {a.ano for a in arquivos if a.tipo == "A"}
    mensais = {(a.ano, a.mes) for a in arquivos if a.tipo == "M"}
    escolhidos = []
    for arquivo in sorted(set(arquivos)):
        if arquivo.tipo != "A" and arquivo.ano in anuais:
            continue
        if arquivo.tipo == "D" and (arquivo.ano, arquivo.mes) in mensais:
            continue
        escolhidos.append(arquivo)
    return escolhidos


def normalizar_registros(
    registros: pl.DataFrame, etfs: frozenset[str], *, mapa_isin_anterior: pl.DataFrame | None = None
) -> dict[str, pl.DataFrame]:
    """Registros 01 crus (`ler_cotahist`) + coluna `carga_id` do bruto -> `pregoes`, `precos` e `opcoes`.

    `mapa_isin_anterior` (colunas `isin`, `data`, `ticker`) traz o último ticker à vista de cada ISIN
    em anos já carregados, para resolver o objeto de opções cujo ativo não negociou no lote em curso.
    """
    if "carga_id" not in registros.columns:
        raise ValueError("cotahist: os registros precisam da coluna carga_id (a carga que baixou o bruto)")
    # Depois da precedência cada pregão vem de um único bruto, então (data, carga_id) é único por data.
    pregoes = registros.select("data", "carga_id").unique().sort("data").select("data", *_comuns())
    # Outros mercados (termo 030, por exemplo) repetem o código no pregão com prazos diferentes; só os
    # mercados usados aqui precisam de um registro por (pregão, ticker).
    vista = _sem_registros_repetidos(registros.filter(pl.col("tpmerc").is_in(list(TPMERC_VISTA))))
    opcoes = _sem_registros_repetidos(registros.filter(expr_eh_opcao_de_acao(pl.col("tpmerc"), pl.col("codbdi"))))
    _validar_fatcot(pl.concat([vista, opcoes]))
    precos = _precos(vista, etfs)
    return {
        "pregoes": pregoes,
        "precos": precos,
        "opcoes": _opcoes(opcoes, _mapa_isin(precos, mapa_isin_anterior)),
    }


def _comuns() -> list[pl.Expr]:
    """Colunas comuns do schema canônico: publicado e liberado no próprio pregão (techspec)."""
    return [
        pl.col("data").alias("publicado_em"),
        expr_liberado_no_pregao(pl.col("data")).alias("liberado_em"),
        pl.lit("original", dtype=TIPO_QUALIDADE).alias("qualidade"),
        pl.lit(FONTE).alias("fonte"),
        pl.col("carga_id"),
    ]


def _sem_registros_repetidos(registros: pl.DataFrame) -> pl.DataFrame:
    """Deixa um registro por (pregão, ticker, mercado) quando a B3 repete o mesmo negócio.

    Casos reais: no diário de 05/06/2026, RBVA11 aparece como "CI" (DISMES 191) e "CI  ER" (DISMES 192),
    e o mensal de junho traz só "CI  ER"; no anual de 2022, BIOM12F (fracionário) aparece com dois
    ISINs (bônus "BNS ORD MA" e recibo "ON  REC MA") em 5 pregões de novembro. Em todos, os valores de
    mercado (preços, ofertas, negócios, quantidade, volume, strike, vencimento, lote) são idênticos e só
    a identificação muda (ESPECI, DISMES, ISIN, NOMRES, CODBDI). Fica a linha de ESPECI mais longa (a
    que traz a marca do evento), desempatando pela maior ESPECI e pelo maior ISIN. Se algum valor de
    mercado divergir, o arquivo é ambíguo e levanta `ErroLayout`.
    """
    chave = ["data", "codneg", "tpmerc"]
    repetidos = registros.filter(pl.struct(chave).is_duplicated())
    if repetidos.is_empty():
        return registros
    identificacao = {"especi", "dismes", "codisi", "nomres", "codbdi"}
    valores = [c for c in registros.columns if c not in identificacao]
    divergentes = repetidos.group_by(chave).agg(pl.struct(valores).n_unique().alias("versoes"))
    divergentes = divergentes.filter(pl.col("versoes") > 1)
    if divergentes.height:
        exemplo = divergentes.row(0, named=True)
        raise ErroLayout(
            f"{divergentes.height} ativo(s) repetidos no mesmo pregão com valores diferentes "
            f"(ex.: {exemplo['codneg']} em {exemplo['data']}, mercado {exemplo['tpmerc']})"
        )
    log.warning(
        "cotahist: %d registro(s) repetidos com os mesmos valores descartados (ex.: %s)",
        repetidos.height - repetidos.select(chave).n_unique(),
        repetidos.row(0, named=True)["codneg"],
    )
    ordem = [*chave, pl.col("especi").str.len_chars(), "especi", "codisi"]
    return registros.sort(ordem, nulls_last=False).unique(chave, keep="last", maintain_order=True)


def _validar_fatcot(registros: pl.DataFrame) -> None:
    invalidos = registros.filter(~pl.col("fatcot").is_in(list(FATCOT_VALIDOS)))
    if invalidos.height:
        exemplo = invalidos.row(0, named=True)
        raise ErroLayout(
            f"FATCOT {exemplo['fatcot']} fora dos lotes aceitos em {invalidos.height} registro(s) "
            f"(ex.: {exemplo['codneg']} em {exemplo['data']})"
        )


def _valores(fatcot: pl.Expr) -> list[pl.Expr]:
    """Preços por unidade, ofertas (0 = sem oferta), negócios, quantidade e volume financeiro."""
    colunas = [expr_preco_por_unidade(pl.col(campo), fatcot).alias(nome) for nome, campo in _PRECOS.items()]
    colunas += [
        expr_preco_por_unidade(pl.when(pl.col(campo) > 0).then(pl.col(campo)), fatcot).alias(nome)
        for nome, campo in _OFERTAS.items()
    ]
    colunas += [
        pl.col("totneg").alias("negocios"),
        pl.col("quatot").alias("quantidade"),
        (pl.col("voltot").cast(pl.Decimal(38, 2)) / 100).cast(TIPO_VOLUME).alias("vol_financeiro"),
        pl.col("fatcot").cast(pl.Int32),
    ]
    return colunas


def _vinculo_asof(
    esquerda: pl.DataFrame, direita: pl.DataFrame, *, isin: str, data_direita: str = "data_vinculo"
) -> pl.DataFrame:
    """Junta a cada linha o valor de `direita` do mesmo ISIN no último pregão <= `data` (nunca depois)."""
    # Os dois lados são ordenados por data aqui (o polars não confere a ordem quando há `by`).
    return (
        esquerda.sort("data")
        .join_asof(
            direita.sort(data_direita),
            left_on="data",
            right_on=data_direita,
            by=isin,
            strategy="backward",
            check_sortedness=False,
        )
        .drop(data_direita)
    )


def _precos(vista: pl.DataFrame, etfs: frozenset[str]) -> pl.DataFrame:
    # CODBDI do lote padrão do mesmo ISIN no último pregão <= D, para `expr_codbdi_referencia`.
    codbdi_do_lote = vista.filter(pl.col("tpmerc") == TPMERC_LOTE).select(
        "codisi", pl.col("data").alias("data_vinculo"), pl.col("codbdi").alias("codbdi_lote")
    )
    vista = _vinculo_asof(vista, codbdi_do_lote, isin="codisi")
    codbdi_referencia = expr_codbdi_referencia(pl.col("tpmerc"), pl.col("codbdi"), pl.col("codbdi_lote"))
    return vista.select(
        "data",
        pl.col("codneg").alias("ticker"),
        expr_classe(codbdi_referencia, pl.col("especi"), pl.col("codisi"), etfs).alias("classe"),
        "codbdi",
        "tpmerc",
        "especi",
        "nomres",
        pl.col("codisi").alias("isin"),
        *_valores(pl.col("fatcot")),
        *_comuns(),
    ).sort(REGISTRO["precos"].chave)


def _lote_padrao(precos: pl.DataFrame) -> pl.DataFrame:
    """(isin, data, ticker) das linhas de `precos` no lote padrão: a forma do mapa ISIN -> objeto."""
    return precos.filter(pl.col("tpmerc") == TPMERC_LOTE).select("isin", "data", "ticker")


def _mapa_isin(precos: pl.DataFrame, anterior: pl.DataFrame | None) -> pl.DataFrame:
    """Lote padrão de `precos` + `anterior` (já em (isin, data, ticker)), para o vínculo das opções."""
    mapa = _lote_padrao(precos)
    if anterior is not None:
        mapa = pl.concat([anterior.select(mapa.columns), mapa])
    return mapa.unique(["isin", "data"], keep="last")


def _opcoes(opcoes: pl.DataFrame, mapa: pl.DataFrame) -> pl.DataFrame:
    vinculo = mapa.select(
        pl.col("isin").alias("codisi"), pl.col("data").alias("data_vinculo"), pl.col("ticker").alias("objeto_ticker")
    )
    return (
        _vinculo_asof(opcoes, vinculo, isin="codisi")
        .select(
            "data",
            pl.col("codneg").alias("ticker"),
            expr_tipo(pl.col("tpmerc")).alias("tipo"),
            expr_estilo(pl.col("nomres"), pl.col("codneg")).alias("estilo"),
            expr_preco_por_unidade(pl.col("preexe"), pl.col("fatcot")).alias("strike"),
            pl.col("datven").alias("vencimento"),
            pl.col("codisi").alias("objeto_isin"),
            "objeto_ticker",
            "codbdi",
            "tpmerc",
            "especi",
            "nomres",
            *_valores(pl.col("fatcot")),
            *_comuns(),
        )
        .sort(REGISTRO["opcoes"].chave)
    )


@dataclass
class ResumoCotahist:
    """O que uma carga do COTAHIST fez (para o log e, na Tarefa 8.0, para o relatório de qualidade)."""

    baixados: list[ResultadoDownload] = field(default_factory=list)
    falhas: list[ResultadoDownload] = field(default_factory=list)
    anos_gravados: list[int] = field(default_factory=list)
    linhas: dict[str, int] = field(default_factory=dict)
    erros: dict[int, str] = field(default_factory=dict)  # ano -> motivo (o ano não foi regravado)


class CotahistFonte:
    """Fonte COTAHIST integrada ao armazém: pendentes -> baixar -> disponíveis -> normalizar."""

    nome = FONTE

    def __init__(self, armazem: Armazem, *, feriados: Feriados, etfs: frozenset[str], desde: date = INICIO_PADRAO):
        self._armazem = armazem
        self._feriados = feriados
        self._etfs = etfs
        self._desde = desde

    def esperados(self, ate: date) -> list[ArquivoB3]:
        """Anuais dos anos fechados e diários dos pregões projetados do ano corrente, até `ate`."""
        if ate < self._desde:
            return []
        anuais = [ArquivoB3.anual(ano) for ano in range(self._desde.year, ate.year)]
        inicio_corrente = max(self._desde, date(ate.year, 1, 1))
        dias = Calendario([], self._feriados).pregoes_entre(inicio_corrente, ate)
        return anuais + [ArquivoB3.diario(d) for d in dias]

    def pendentes(self, ate: date) -> list[ItemDownload]:
        """Arquivos esperados que ainda não estão ok no armazém (um diário coberto pelo mensal não falta)."""
        itens = []
        for arquivo in self.esperados(ate):
            if self._tem(arquivo):
                continue
            alternativas: tuple[ItemDownload, ...] = ()
            if arquivo.tipo == "D":
                mensal = ArquivoB3.mensal(arquivo.ano, arquivo.mes)
                if self._tem(mensal):
                    continue
                if (arquivo.ano, arquivo.mes) < (ate.year, ate.month):
                    alternativas = (self._item(mensal),)
            itens.append(self._item(arquivo, alternativas))
        return itens

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        """Baixa `item`; se falhar, tenta as alternativas e devolve a primeira ok (ou a falha original)."""
        return baixar_item(self._armazem, item)

    def disponiveis(self) -> dict[ArquivoB3, ResultadoDownload]:
        """Todo bruto do COTAHIST ok no armazém (conferido com o disco), a partir do ano de `desde`."""
        brutos: dict[ArquivoB3, ResultadoDownload] = {}
        for url in sorted({linha.url for linha in self._armazem.manifesto(FONTE) if linha.ok}):
            arquivo = ArquivoB3.do_nome(url.rsplit("/", 1)[-1])
            if arquivo is None:
                log.warning("cotahist: bruto com nome inesperado ignorado: %s", url)
                continue
            if arquivo.ano < self._desde.year:
                continue
            bruto = self._armazem.ok_conferido(FONTE, url)
            if bruto is not None:
                brutos[arquivo] = bruto
        return brutos

    def normalizar(
        self, brutos: Mapping[ArquivoB3, ResultadoDownload], *, mapa_isin_anterior: pl.DataFrame | None = None
    ) -> dict[str, pl.DataFrame]:
        """Normaliza os brutos aplicando a precedência anual > mensal > diário.

        `mapa_isin_anterior`: ver `normalizar_registros`.
        """
        registros = [self._registros(arquivo, brutos[arquivo]) for arquivo in selecionar_por_precedencia(list(brutos))]
        if not registros:
            raise ValueError("cotahist: nenhum bruto para normalizar")
        return normalizar_registros(pl.concat(registros), self._etfs, mapa_isin_anterior=mapa_isin_anterior)

    def _registros(self, arquivo: ArquivoB3, bruto: ResultadoDownload) -> pl.DataFrame:
        extraidos = self._armazem.extrair(bruto)
        try:
            txts = [p for p in extraidos if p.suffix.upper() == ".TXT"]
            if len(extraidos) != 1 or len(txts) != 1:
                raise ErroLayout(f"{arquivo.nome}: esperado um único TXT no ZIP, veio {[p.name for p in extraidos]}")
            registros = ler_cotahist(txts[0]).registros.with_columns(carga_id=pl.lit(bruto.carga_id))
        finally:
            self._armazem.descartar_extracao(bruto)
        fora = registros.filter(~arquivo.cobre(pl.col("data")))
        if fora.height:
            raise ErroLayout(f"{arquivo.nome}: {fora.height} registro(s) com data fora do período do arquivo")
        return registros

    def _tem(self, arquivo: ArquivoB3) -> bool:
        return self._armazem.tem_ok(FONTE, arquivo.url)

    @staticmethod
    def _item(arquivo: ArquivoB3, alternativas: tuple[ItemDownload, ...] = ()) -> ItemDownload:
        return ItemDownload(FONTE, arquivo.url, alternativas=alternativas)


if TYPE_CHECKING:
    _conforme: type[Fonte[ArquivoB3]] = CotahistFonte


def carregar_cotahist(fonte: CotahistFonte, raiz_parquet: Path, ate: date) -> ResumoCotahist:
    """Baixa o que falta até `ate` e regrava, ano a ano, as partições de `pregoes`, `precos` e `opcoes`.

    As três tabelas de um ano são validadas juntas e só então gravadas (`escrever_tabelas`). Um ano
    cujo bruto não passa no layout, cujo ZIP é recusado ou cujas linhas não viram partições válidas
    (chave duplicada ou schema fora do canônico, por exemplo) não é regravado em nenhuma das três
    tabelas: o erro vai para `ResumoCotahist.erros`, as partições já gravadas continuam intactas e a
    carga segue para o ano seguinte. Uma tabela fora do registro (`KeyError`) é erro de código e
    interrompe a carga.
    """
    resumo = ResumoCotahist()
    for item in fonte.pendentes(ate):
        resultado = fonte.baixar(item)
        (resumo.baixados if resultado.ok else resumo.falhas).append(resultado)

    por_ano: dict[int, dict[ArquivoB3, ResultadoDownload]] = defaultdict(dict)
    for arquivo, bruto in fonte.disponiveis().items():
        por_ano[arquivo.ano][arquivo] = bruto

    # Mapa ISIN -> último ticker do lote padrão nos anos < o ano em curso, acumulado em ordem a partir
    # das partições de `precos` no disco (cada uma lida uma vez, logo depois de o ano ser refeito ou
    # não). Anos só no disco, anos refeitos e anos que caíram em `erros` entram pelo mesmo caminho; o
    # último ano com bruto não é lido, porque nenhum ano processado depois dele precisa do mapa.
    if not por_ano:
        return resumo
    ultimo = max(por_ano)
    mapa: pl.DataFrame | None = None
    for ano in sorted(set(por_ano) | set(anos_gravados(raiz_parquet, "precos"))):
        if ano > ultimo:
            break
        if ano in por_ano:
            try:
                tabelas = fonte.normalizar(por_ano[ano], mapa_isin_anterior=mapa)
                escrever_tabelas(tabelas, raiz_parquet, anos=[ano])
            except (ErroLayout, ZipRecusado, ParticaoInvalida, SchemaInvalido) as erro:
                log.error("cotahist %d não regravado: %s", ano, erro)
                resumo.erros[ano] = str(erro)
            else:
                for tabela, df in tabelas.items():
                    resumo.linhas[tabela] = resumo.linhas.get(tabela, 0) + df.height
                resumo.anos_gravados.append(ano)
                log.info("cotahist %d: %s", ano, {t: df.height for t, df in tabelas.items()})
        if ano < ultimo:
            mapa = _acumular_mapa_isin(mapa, _ler_lote_padrao(raiz_parquet, ano))
    return resumo


def _ler_lote_padrao(raiz_parquet: Path, ano: int) -> pl.DataFrame | None:
    """`_lote_padrao` da partição gravada de `precos` em `ano`; None se o ano não tem partição."""
    caminho = caminho_particao(raiz_parquet, "precos", ano)
    if not caminho.is_file():
        return None
    return _lote_padrao(pl.read_parquet(caminho, columns=["tpmerc", "isin", "data", "ticker"]))


def _acumular_mapa_isin(mapa: pl.DataFrame | None, lote: pl.DataFrame | None) -> pl.DataFrame | None:
    """Último ticker de cada ISIN em `mapa` + `lote`, ambos em (isin, data, ticker)."""
    if lote is None:
        return mapa
    juntos = lote if mapa is None else pl.concat([mapa, lote])
    return juntos.sort("data").group_by("isin").agg(pl.col("data").last(), pl.col("ticker").last()).sort("isin")
