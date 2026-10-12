"""Modo anonimizado do Snapshot (PRD F2, RF-06 a RF-08; techspec `snapshot/anonimizar.py`): o mesmo Snapshot, sem
nada que identifique as companhias ou a época, para medir quanto do desempenho vem de o modelo "lembrar" a história.

Duas camadas:

- `Anonimizador` (um por Rodada, `semente` gravada no `rodada.yaml`): os códigos estáveis em toda a Rodada. Cada
  ticker da lista da Rodada (o Universo de todos os meses do Split, `Anonimizador.da_base`) recebe um número pela
  ordem de um hash com a semente (função pura de semente e lista: a retomada, que não refaz os Snapshots já
  decididos, dá os mesmos códigos): ação/ETF `A07`, o mesmo ativo como objeto de opções `O07` (mesmo número, para o
  analista ligar a venda coberta às ações); séries de opções `O07-1a2b3c4d` e Teses (`id_posicao`, que levam data e
  ticker) `T-1a2b3c4d`, por hash com a semente (8 dígitos hexadecimais minúsculos: nunca têm a forma de ticker);
- `MapaAnonimo` (um por Data de decisão, `Anonimizador.mapa`): a tradução de D, que transforma os `Dados` e a
  `ContaView` antes da renderização (os renderizadores são os do nomeado, com `RotulosAnonimos`) e desfaz a Decisão
  (`analista.conversao.Desanonimizacao`). Fica fora do workspace (`decisoes/<D>/anonimizacao.json`).

O que muda no Snapshot anonimizado:

- tickers → códigos; nomes das companhias (denominação, CNPJ) removidos; o assunto dos Eventos (texto livre da CVM,
  que cita nomes, datas e trimestres) é omitido, e a categoria e o tipo passam pela limpeza de texto (`texto`);
- datas → pregões relativos a D (`P-n` = n pregões antes de D, `P0` = D; depois de D, `P+n` em dias úteis, sem
  feriados: o Snapshot não projeta o calendário; vencimentos de séries com gregas, em pregões exatos); meses de
  referência `M-n` e anos do Focus `ano D`, `ano D+1`;
- preços base 100: cada ativo (e o IBOV) em todo arquivo na escala em que o **fechamento bruto mais recente até D é
  100** (o preço de referência dos gatilhos do motor). Por isso o stop e o alvo que o analista devolve nessa escala
  voltam ao preço real multiplicando por referência / 100. Opções na escala do objeto: strike = moneyness em %,
  prêmios e proventos por ação em % do objeto; Δ não muda, Γ ÷ fator, Θ e ν × fator;
- volume financeiro → volume relativo à média dos últimos `PREGOES_VOLUME` pregões; a quantidade das posições
  some (com o valor em reais, revelaria o preço absoluto); valores absolutos de fundamentos (valor de mercado,
  receita, EBITDA, lucro, patrimônio, dívida, preço) → só as razões e a faixa de porte (`PORTES`, pelo valor de
  mercado); setor mantido;
- macro mantido (juros, inflação, câmbio, Focus, curva): o vazamento de época por esses níveis é aceito e
  registrado (RF-06).

`texto(s)` limpa texto livre (Teses escritas pelo próprio analista, mensagens de erro da nova tentativa): Teses e
séries reais viram os códigos; tickers reais e qualquer palavra com forma de ticker viram o código ou `[ativo]`;
denominações viram `[empresa]`; datas, meses, trimestres e anos viram `[data]`. As formas vêm de
`snapshot.vazamento` (o scanner do anonimizado é a definição do que não pode aparecer).
"""

from __future__ import annotations

import hashlib
import re
import secrets
from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import cached_property
from typing import Any

import polars as pl

from mercado.pit.base_em import BaseEm
from mercado.snapshot import formato as f
from mercado.snapshot import opcoes as op
from mercado.snapshot.celulas import como_float
from mercado.snapshot.conta import ContaView, PosicaoView
from mercado.snapshot.leitura import Agenda, Dados, Mercado, Selecao
from mercado.snapshot.rotulos import ModoSnapshot, Rotulos
from mercado.snapshot.vazamento import (
    DATAS_ABSOLUTAS,
    TICKER_FORMATO,
    DatasAnonimizado,
    ProibidosAnonimizado,
    datas_absolutas_no_texto,
)

BASE = Decimal(100)
PREFIXO_ATIVO = "A"
PREFIXO_OBJETO = "O"
PREFIXO_TESE = "T-"
DIGITOS_HASH = 4
"""Bytes do hash dos códigos de séries e Teses (8 dígitos hexadecimais)."""
PREGOES_VOLUME = 21
INDICE_IBOV = "IBOV"
"""A chave do IBOV em `MapaAnonimo.referencias` (nunca tem a forma de ticker: não colide com um ativo)."""
PORTES: tuple[tuple[Decimal, str], ...] = (
    (Decimal(300_000_000), "micro"),
    (Decimal(2_000_000_000), "pequena"),
    (Decimal(10_000_000_000), "média"),
)
"""Faixa de porte pelo valor de mercado (R$): abaixo de cada limite, a faixa dele; a partir do último, `PORTE_MAIOR`.
Valores nominais (sem correção pela inflação)."""
PORTE_MAIOR = "grande"
COLUNAS_ABSOLUTAS = (
    "preco", "valor_mercado", "receita_ttm", "ebitda_ttm", "lucro_ttm", "patrimonio_liquido", "divida_liquida",
)  # fmt: skip
"""Colunas de `BaseEm.indicadores` em reais (identificariam a companhia): nulas no anonimizado."""
COLUNAS_PRECO = ("abertura", "maxima", "minima", "fechamento")
COLUNAS_PRECO_TECNICOS = ("fechamento", "mm21", "mm50", "mm200", "atr14")
DENOMINACAO_ANONIMA = "companhia anonimizada"
ASSUNTO_OMITIDO = "omitido no modo anonimizado"
ATIVO_LIMPO = "[ativo]"
EMPRESA_LIMPA = "[empresa]"
DATA_LIMPA = "[data]"


SEMENTE_MAXIMA = 2**31
"""As sementes sorteadas (`sortear_semente`) ficam em [0, `SEMENTE_MAXIMA`)."""


def sortear_semente() -> int:
    """Uma semente nova para os códigos de uma Rodada (ou de um Snapshot isolado) anonimizada."""
    return secrets.randbelow(SEMENTE_MAXIMA)


class AtivoSemCodigo(KeyError):
    """Um ativo do Snapshot não está na lista de tickers da Rodada (o Anonimizador não tem código para ele)."""


def _hash(semente: int, texto: str, digitos: int) -> bytes:
    chave = semente.to_bytes(16, "big", signed=True)
    return hashlib.blake2b(texto.encode("utf-8"), key=chave, digest_size=digitos).digest()


def porte(valor_mercado: object) -> str | None:
    """A faixa de porte de um valor de mercado em reais (nula sem valor)."""
    if valor_mercado is None:
        return None
    valor = Decimal(str(valor_mercado))
    for limite, nome in PORTES:
        if valor < limite:
            return nome
    return PORTE_MAIOR


def dias_uteis_depois(d: date, alvo: date) -> int:
    """Dias de semana em (d, alvo] (sem feriados: o Snapshot não projeta o calendário depois de D)."""
    dias = (alvo - d).days
    semanas, resto = divmod(dias, 7)
    uteis = semanas * 5
    for k in range(1, resto + 1):
        if (d + timedelta(days=semanas * 7 + k)).weekday() < 5:
            uteis += 1
    return uteis


def data_relativa(valor: date, d: date, pregoes: Sequence[date]) -> str:
    """`P0` em D; `P-n` antes de D (n = pregões depois de `valor` até D, inclusive: o pregão `valor` está n pregões
    antes de D); `P+n` depois de D (n dias úteis, pelo menos 1)."""
    if valor == d:
        return "P0"
    if valor < d:
        return f"P-{len(pregoes) - bisect_right(pregoes, valor)}"
    return f"P+{max(1, dias_uteis_depois(d, valor))}"


def tickers_de_universo(base: BaseEm, desde: date) -> tuple[str, ...]:
    """Os tickers de todo Universo (ações/ETFs e objetos de opções) de `base` com mês a partir do mês anterior ao de
    `desde` (para a Rodada: `BaseEm(fim do Split)` e o início do Split), em ordem: a lista da Rodada anonimizada."""
    mes = date(desde.year, desde.month, 1) - timedelta(days=1)
    linhas = base.sql("SELECT DISTINCT ticker FROM universo WHERE mes >= ? ORDER BY ticker", [mes.replace(day=1)])
    return tuple(linhas["ticker"].to_list())


@dataclass(frozen=True)
class Anonimizador:
    """Os códigos estáveis de uma Rodada (ver o módulo): função pura de `semente` e `tickers`."""

    semente: int
    tickers: tuple[str, ...]
    _numeros: Mapping[str, int] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        unicos = tuple(sorted(set(self.tickers)))
        object.__setattr__(self, "tickers", unicos)
        ordem = sorted(unicos, key=lambda t: (_hash(self.semente, f"ativo:{t}", 8), t))
        object.__setattr__(self, "_numeros", {t: n for n, t in enumerate(ordem, start=1)})

    @classmethod
    def da_base(cls, base: BaseEm, semente: int, desde: date) -> Anonimizador:
        """Os códigos de `tickers_de_universo(base, desde)` pela `semente`."""
        return cls(semente, tickers_de_universo(base, desde))

    @property
    def largura(self) -> int:
        return max(2, len(str(len(self.tickers))))

    def numero(self, ticker: str) -> int:
        try:
            return self._numeros[ticker]
        except KeyError as erro:
            raise AtivoSemCodigo(f"{ticker} não está na lista de tickers da Rodada anonimizada") from erro

    def codigo_ativo(self, ticker: str) -> str:
        return f"{PREFIXO_ATIVO}{self.numero(ticker):0{self.largura}d}"

    def codigo_objeto(self, ticker: str) -> str:
        return f"{PREFIXO_OBJETO}{self.numero(ticker):0{self.largura}d}"

    def codigo_serie(self, objeto: str, serie: str) -> str:
        return f"{self.codigo_objeto(objeto)}-{_hash(self.semente, f'serie:{serie}', DIGITOS_HASH).hex()}"

    def codigo_tese(self, id_tese: str) -> str:
        return f"{PREFIXO_TESE}{_hash(self.semente, f'tese:{id_tese}', DIGITOS_HASH).hex()}"

    def mapa(self, base: BaseEm, dados: Dados, conta: ContaView) -> MapaAnonimo:
        """A tradução de D (ver `MapaAnonimo`): códigos dos ativos, objetos, séries e Teses que o Snapshot de D
        mostra, as referências da escala base 100 (fechamento bruto mais recente até D), portes, nomes e tickers
        reais conhecidos em D (para a limpeza de texto e o scanner)."""
        d = dados.d
        ativos = {t: self.codigo_ativo(t) for t in dados.selecao.ativos}
        objetos = {t: self.codigo_objeto(t) for t in dados.selecao.objetos}
        objetos |= {p.ativo: self.codigo_objeto(p.ativo) for p in conta.posicoes if p.instrumento != "acao"}
        series: dict[str, str] = {}
        for objeto, analise in dados.opcoes.items():
            for v in analise.vencimentos:
                series |= {s: self.codigo_serie(objeto, s) for s in v.series["ticker"].to_list()}
        for p in conta.posicoes:
            series |= {perna.lstrip("+-"): self.codigo_serie(p.ativo, perna.lstrip("+-")) for perna in p.pernas}
        teses = {p.id_posicao: self.codigo_tese(p.id_posicao) for p in conta.posicoes}
        posicoes = {p.id_posicao: p.ativo for p in conta.posicoes}
        referencias = _fechamentos_brutos(base, sorted(set(ativos) | set(objetos)))
        ibov = dados.mercado.tecnicos_ibov
        if ibov is not None and ibov.get("fechamento") is not None:
            referencias[INDICE_IBOV] = Decimal(str(ibov["fechamento"]))
        empresas = base.sql("SELECT DISTINCT ticker, denominacao FROM empresas")
        nomes = set(empresas["denominacao"].drop_nulls().to_list())
        if "denominacao" in dados.agenda.eventos.columns:
            nomes |= set(dados.agenda.eventos["denominacao"].drop_nulls().to_list())
        indicadores = dados.mercado.indicadores
        portes = {
            str(r["ticker"]): nome
            for r in indicadores.iter_rows(named=True)
            if (nome := porte(r["valor_mercado"])) is not None
        }
        return MapaAnonimo(
            d=d,
            pregoes=dados.pregoes,
            ativos=ativos,
            objetos=objetos,
            series=series,
            teses=teses,
            posicoes=posicoes,
            referencias=referencias,
            portes=portes,
            nomes=tuple(sorted(n for n in nomes if n.strip())),
            tickers_reais=tuple(sorted(set(self.tickers) | set(empresas["ticker"].drop_nulls().to_list()))),
        )


def _fechamentos_brutos(base: BaseEm, tickers: Sequence[str]) -> dict[str, Decimal]:
    """O fechamento bruto mais recente até D de cada ticker (o preço de referência dos gatilhos do motor)."""
    if not tickers:
        return {}
    linhas = base.sql(
        "SELECT ticker, arg_max(fechamento, data) AS fechamento FROM precos "
        "WHERE list_contains(?::VARCHAR[], ticker) AND fechamento > 0 GROUP BY ticker ORDER BY ticker",
        [list(tickers)],
    )
    return {str(r["ticker"]): Decimal(str(r["fechamento"])) for r in linhas.iter_rows(named=True)}


# --- a tradução de D --------------------------------------------------------------------------------------------


class RotulosAnonimos(Rotulos):
    """Os rótulos do modo anonimizado (ver `snapshot.rotulos`)."""

    modo: ModoSnapshot = "anonimizado"
    cabecalho_volume = "Vol. rel."
    unidade_preco = "1 ponto da escala base 100"

    def __init__(self, mapa: MapaAnonimo) -> None:
        self._mapa = mapa

    def d_manifesto(self, d: date) -> date | None:
        del d
        return None

    def volume(self, valor: object) -> str:
        return f.num(como_float(valor))

    def fundamento_visivel(self, coluna: str) -> bool:
        return coluna not in COLUNAS_ABSOLUTAS

    def data(self, valor: object) -> str:
        if not isinstance(valor, date):
            return super().data(valor)  # nula → n/d; outra coisa → TypeError
        return data_relativa(valor, self._mapa.d, self._mapa.pregoes)

    def vencimento(self, valor: date, pregoes: int | None) -> str:
        return self.data(valor) if pregoes is None else f"P+{pregoes}"

    def mes(self, valor: date) -> str:
        d = self._mapa.d
        k = (valor.year - d.year) * 12 + valor.month - d.month
        return "M0" if k == 0 else f"M{k:+d}"

    def referencia_mensal(self, valor: date) -> str:
        return self.mes(valor)

    def ano(self, ano: str) -> str:
        k = int(ano) - self._mapa.d.year
        return "ano D" if k == 0 else f"ano D{k:+d}"

    def quantidade(self, quantidade: int) -> str:
        del quantidade
        return "oculta"

    def porte(self, ticker: str) -> str | None:
        return self._mapa.porte_do_codigo(ticker)

    def papel_objeto(self, ticker: str) -> str:
        return f"objeto de opções ({self.objeto_do_ativo(ticker)})"

    def objeto_do_ativo(self, ticker: str) -> str:
        return PREFIXO_OBJETO + ticker.removeprefix(PREFIXO_ATIVO)

    def ativo_do_codigo(self, codigo: str) -> str:
        return PREFIXO_ATIVO + codigo.removeprefix(PREFIXO_OBJETO)


def _centavos(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class MapaAnonimo:
    """A tradução de uma Data de decisão (ver o módulo). Chaves sempre reais: `ativos`/`objetos`/`series`/`teses`
    dão o código de cada um; `referencias` o fechamento bruto que vira 100."""

    d: date
    pregoes: tuple[date, ...]
    ativos: Mapping[str, str]
    objetos: Mapping[str, str]
    series: Mapping[str, str]
    teses: Mapping[str, str]
    posicoes: Mapping[str, str]
    """Id real da Tese de cada posição aberta → o ativo (ou objeto) real dela."""
    referencias: Mapping[str, Decimal]
    """O fechamento bruto mais recente até D de cada ativo/objeto e do IBOV (`INDICE_IBOV`): o que vira 100."""
    portes: Mapping[str, str]
    nomes: tuple[str, ...]
    tickers_reais: tuple[str, ...]

    def __post_init__(self) -> None:
        for nome, codigos in (("ativos", self.ativos), ("objetos", self.objetos), ("series", self.series),
                              ("teses", self.teses)):  # fmt: skip
            if len(set(codigos.values())) != len(codigos):
                raise ValueError(f"códigos repetidos em {nome}: o mapeamento não seria reversível")

    # --- consultas -----------------------------------------------------------------------------------------------

    def rotulos(self) -> RotulosAnonimos:
        return RotulosAnonimos(self)

    def fator(self, ticker: str) -> Decimal | None:
        """real × fator = base 100 (nulo sem preço até D)."""
        ref = self.referencias.get(ticker)
        return None if ref is None or ref == 0 else BASE / ref

    def porte_do_codigo(self, codigo: str) -> str | None:
        real = self.ativo_real(codigo)
        return None if real is None else self.portes.get(real)

    def ativo_real(self, codigo: str) -> str | None:
        """O ticker real de um código de ativo (`A07`) ou de objeto (`O07`); nulo se não é código de D."""
        return self._ativos_por_codigo.get(codigo)

    def serie_real(self, codigo: str) -> str | None:
        return self._series_por_codigo.get(codigo)

    def tese_real(self, codigo: str) -> str | None:
        return self._teses_por_codigo.get(codigo)

    @cached_property
    def _ativos_por_codigo(self) -> Mapping[str, str]:
        return _reverso(self.ativos) | _reverso(self.objetos)

    @cached_property
    def _series_por_codigo(self) -> Mapping[str, str]:
        return _reverso(self.series)

    @cached_property
    def _teses_por_codigo(self) -> Mapping[str, str]:
        return _reverso(self.teses)

    def para_real(self, ticker: str, valor: float | None) -> float | None:
        """Um preço na escala base 100 de `ticker` de volta em reais, ao centavo (o mesmo valor se não há preço)."""
        fator = self.fator(ticker)
        if valor is None or fator is None:
            return valor
        return float(_centavos(Decimal(str(valor)) / fator))

    def proibidos(self, *, datas: DatasAnonimizado = DATAS_ABSOLUTAS) -> ProibidosAnonimizado:
        """O que o scanner do anonimizado procura: tickers reais (os da Rodada, os da tabela `empresas` e as séries
        de D), denominações e, pela regra `datas`, qualquer data absoluta (`DATAS_ABSOLUTAS`) ou nenhuma
        (`SEM_DATAS`)."""
        return ProibidosAnonimizado(
            tickers=frozenset(self.tickers_reais) | frozenset(self.series),
            nomes=frozenset(self.nomes),
            datas=datas,
        )

    # --- texto livre ---------------------------------------------------------------------------------------------

    def texto(self, valor: str | None) -> str | None:
        """Texto livre sem nada que identifique companhia ou época (ver o módulo)."""
        if valor is None:
            return None
        saida = valor
        for troca in self._trocas:
            saida = troca.aplicar(saida)
        saida = TICKER_FORMATO.sub(ATIVO_LIMPO, saida)
        for inicio, fim in sorted(datas_absolutas_no_texto(saida), reverse=True):
            saida = saida[:inicio] + DATA_LIMPA + saida[fim:]
        return saida

    @cached_property
    def _trocas(self) -> tuple[_Troca, ...]:
        """As trocas da limpeza de texto, na ordem: Teses (o id leva data e ticker), séries, tickers, denominações."""
        conhecidos = {t: self.ativos.get(t) or self.objetos.get(t) or ATIVO_LIMPO for t in self.tickers_reais}
        return (
            _Troca.de(self.teses, ignorar_caixa=False),
            _Troca.de(self.series, ignorar_caixa=True),
            _Troca.de(conhecidos, ignorar_caixa=True),
            _Troca.de(dict.fromkeys(self.nomes, EMPRESA_LIMPA), ignorar_caixa=True),
        )

    # --- Dados e Conta -------------------------------------------------------------------------------------------

    def dados(self, dados: Dados) -> Dados:
        """Os `Dados` de D anonimizados (ver o módulo)."""
        if dados.d != self.d:
            raise ValueError(f"os Dados são de {dados.d}, o mapa de {self.d}")
        return replace(
            dados,
            selecao=self._selecao(dados.selecao),
            mercado=self._mercado(dados.mercado, dados.selecao),
            agenda=self._agenda(dados.agenda),
            opcoes={self.objetos[o]: self._opcoes(o, a) for o, a in dados.opcoes.items()},
        )

    def conta(self, conta: ContaView) -> ContaView:
        """A `ContaView` de D anonimizada: ids, ativos e pernas em códigos, preços, stops e alvos na escala base 100
        do ativo/objeto, Teses limpas (valores em reais e o quadro de risco ficam)."""
        if conta.d != self.d:
            raise ValueError(f"a ContaView é de {conta.d}, o mapa de {self.d}")
        posicoes = tuple(sorted((self._posicao(p) for p in conta.posicoes), key=lambda p: p.id_posicao))
        return replace(conta, posicoes=posicoes)

    def _posicao(self, p: PosicaoView) -> PosicaoView:
        fator = self.fator(p.ativo)
        if fator is None:
            raise AtivoSemCodigo(f"{p.ativo} (posição {p.id_posicao}) sem preço até {self.d}: sem escala base 100")
        ativo = self.ativos[p.ativo] if p.instrumento == "acao" else self.objetos[p.ativo]
        return replace(
            p,
            id_posicao=self.teses[p.id_posicao],
            ativo=ativo,
            pernas=tuple(perna[0] + self.series[perna[1:]] for perna in p.pernas),
            preco=p.preco * fator,
            stop=None if p.stop is None else p.stop * fator,
            alvo=None if p.alvo is None else p.alvo * fator,
            tese=self.texto(p.tese),
        )

    def _selecao(self, s: Selecao) -> Selecao:
        return Selecao(
            acoes=tuple(self.ativos[t] for t in s.acoes),
            objetos=tuple(self.objetos[t] for t in s.objetos),
            ativos=tuple(sorted(self.ativos[t] for t in s.ativos)),
        )

    def _fatores(self) -> pl.DataFrame:
        tickers = sorted(self.referencias)
        return pl.DataFrame(
            {"ticker": tickers, "_fator": [float(self.fator(t) or 0) for t in tickers]},
            schema={"ticker": pl.String(), "_fator": pl.Float64()},
        )

    def _escalar(self, df: pl.DataFrame, colunas: Iterable[str]) -> pl.DataFrame:
        """`colunas` × o fator do ticker da linha (nulas se o ticker não tem preço até D)."""
        presentes = [c for c in colunas if c in df.columns]
        return (
            df.join(self._fatores(), on="ticker", how="left")
            .with_columns([(pl.col(c).cast(pl.Float64) * pl.col("_fator")).alias(c) for c in presentes])
            .drop("_fator")
        )

    def _codigos(self, df: pl.DataFrame, coluna: str, codigos: Mapping[str, str]) -> pl.DataFrame:
        return df.with_columns(pl.col(coluna).replace_strict(dict(codigos), return_dtype=pl.String()))

    def _mercado(self, m: Mercado, s: Selecao) -> Mercado:
        precos = self._escalar(m.precos, COLUNAS_PRECO)
        media = (
            precos.sort("ticker", "data")
            .group_by("ticker", maintain_order=True)
            .tail(PREGOES_VOLUME)
            .group_by("ticker")
            .agg(pl.col("vol_financeiro").cast(pl.Float64).mean().alias("_media"))
        )
        precos = (
            precos.join(media, on="ticker", how="left")
            .with_columns(
                pl.when(pl.col("_media") > 0)
                .then(pl.col("vol_financeiro").cast(pl.Float64) / pl.col("_media"))
                .otherwise(None)
                .alias("vol_financeiro")
            )
            .select("data", "ticker", *COLUNAS_PRECO, "vol_financeiro")
        )
        tecnicos = self._escalar(m.tecnicos, COLUNAS_PRECO_TECNICOS)
        indicadores = m.indicadores.with_columns(
            pl.lit(None, dtype=pl.String()).alias("cnpj"),
            *[
                pl.lit(None).cast(m.indicadores.schema[c]).alias(c)
                for c in COLUNAS_ABSOLUTAS
                if c in m.indicadores.columns
            ],
        )
        empresas = m.empresas.filter(pl.col("ticker").is_in(list(s.ativos))).with_columns(
            pl.lit(None, dtype=pl.String()).alias("cnpj"), pl.lit(DENOMINACAO_ANONIMA).alias("denominacao")
        )
        return Mercado(
            precos=self._codigos(precos, "ticker", self.ativos),
            tecnicos=self._codigos(tecnicos, "ticker", self.ativos),
            tecnicos_ibov=self._ibov(m.tecnicos_ibov),
            indicadores=self._codigos(
                indicadores.filter(pl.col("ticker").is_in(list(s.ativos))), "ticker", self.ativos
            ),
            empresas=self._codigos(empresas, "ticker", self.ativos),
        )

    def _ibov(self, t: dict[str, object] | None) -> dict[str, object] | None:
        escala = self.fator(INDICE_IBOV)
        if t is None or escala is None:
            return t
        fator = float(escala)
        return {k: (None if v is None else float(str(v)) * fator) if k in COLUNAS_PRECO_TECNICOS else v
                for k, v in t.items()}  # fmt: skip

    def _agenda(self, a: Agenda) -> Agenda:
        eventos = a.eventos.select(
            "data_entrega",
            "num_protocolo",
            pl.col("ticker").replace_strict(dict(self.ativos), return_dtype=pl.String()),
            pl.col("categoria").map_elements(self.texto, return_dtype=pl.String()),
            pl.col("tipo").map_elements(self.texto, return_dtype=pl.String()),
            pl.lit(ASSUNTO_OMITIDO).alias("assunto"),
        ).sort(["data_entrega", "ticker", "num_protocolo"], descending=[True, False, False])
        proventos = self._escalar(a.proventos, ("valor",)).select(
            pl.col("ticker").replace_strict(dict(self.ativos), return_dtype=pl.String()),
            "tipo", "data_com", "data_ex", "data_pagamento", "valor", "fator", "parcela",
        )  # fmt: skip
        vencimentos = self._codigos(a.vencimentos, "objeto", self.objetos).sort("objeto", "vencimento")
        return Agenda(eventos=eventos, proventos=proventos, vencimentos=vencimentos)

    def _opcoes(self, objeto: str, a: op.OpcoesObjeto) -> op.OpcoesObjeto:
        fator = self.fator(objeto)
        f = float(fator) if fator is not None else None
        vencimentos = tuple(self._vencimento(v, f) for v in a.vencimentos)
        return replace(
            a,
            objeto=self.objetos[objeto],
            spot=None if a.spot is None or fator is None else a.spot * fator,
            vencimentos=vencimentos,
            proventos=a.proventos.with_columns(_vezes("valor", f)),
        )

    def _vencimento(self, v: op.Vencimento, f: float | None) -> op.Vencimento:
        series = v.series.with_columns(
            pl.col("ticker").replace_strict(dict(self.series), return_dtype=pl.String()),
            _vezes("strike", f),
            _vezes("fechamento", f),
            _vezes("theta", f),
            _vezes("vega", f),
            pl.col("gama") if f is None else pl.col("gama") / f,
        )
        return replace(
            v,
            series=series,
            strike_atm=None if v.strike_atm is None or f is None else v.strike_atm * f,
        )

    # --- registro ------------------------------------------------------------------------------------------------

    def para_json(self) -> dict[str, Any]:
        """O mapa para `decisoes/<D>/anonimizacao.json` (fora do workspace): códigos, referências e portes."""
        return {
            "d": self.d.isoformat(),
            "ativos": dict(sorted(self.ativos.items())),
            "objetos": dict(sorted(self.objetos.items())),
            "series": dict(sorted(self.series.items())),
            "teses": dict(sorted(self.teses.items())),
            "referencias": {t: str(v) for t, v in sorted(self.referencias.items())},
            "portes": dict(sorted(self.portes.items())),
        }


def _vezes(coluna: str, fator: float | None) -> pl.Expr:
    expr = pl.col(coluna).cast(pl.Float64)
    return (expr if fator is None else expr * fator).alias(coluna)


def _reverso(codigos: Mapping[str, str]) -> dict[str, str]:
    return {c: r for r, c in codigos.items()}


@dataclass(frozen=True)
class _Troca:
    """Troca cada chave (palavra inteira; as mais longas primeiro) pelo valor dela."""

    padrao: re.Pattern[str] | None
    por_chave: Mapping[str, str]
    ignorar_caixa: bool

    @classmethod
    def de(cls, trocas: Mapping[str, str], *, ignorar_caixa: bool) -> _Troca:
        chaves = sorted((k for k in trocas if k), key=lambda k: (-len(k), k))
        padrao = None
        if chaves:
            alternativas = "|".join(map(re.escape, chaves))
            padrao = re.compile(rf"(?<![\w-])(?:{alternativas})(?![\w-])", re.IGNORECASE if ignorar_caixa else 0)
        por_chave = {(k.casefold() if ignorar_caixa else k): v for k, v in trocas.items()}
        return cls(padrao, por_chave, ignorar_caixa)

    def aplicar(self, texto: str) -> str:
        if self.padrao is None:
            return texto
        return self.padrao.sub(
            lambda m: self.por_chave[m.group(0).casefold() if self.ignorar_caixa else m.group(0)], texto
        )
