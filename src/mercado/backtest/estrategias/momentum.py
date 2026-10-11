"""Momentum top-N (RF-27): no primeiro pregão de cada mês (o primeiro em que decide), a carteira passa a ser as N
ações do Universo com maior retorno na janela (6–12 meses; `janela_pregoes` em `config/estrategias.yaml`).

- Retorno de um ativo em `t` = fechamento de `t` × Π(razões dos eventos com data-ex na janela) / fechamento do pregão
  `janela_pregoes` antes de `t` − 1: desdobramentos, grupamentos e bonificações não viram retorno falso (proventos em
  dinheiro ficam de fora: é o momentum de preço). Só entram ações do Universo de `t` com negócio em `t` e preço no
  início da janela; ETFs ficam de fora. Empate: ordem do ticker. Sem negócio no pregão do início, vale o último
  fechamento até ele, desde que no máximo `FOLGA_INICIO_PREGOES` pregões antes (um ativo ilíquido sem negócio há mais
  tempo fica de fora: a janela efetiva dele seria mais longa que `janela_pregoes`).
- Rebalanceamento: `fechar` as posições fora do top-N e `abrir` as que faltam, com stop `stop_pct` abaixo do
  fechamento de `t` e a convicção da configuração (as Regras de risco do analista dimensionam). Uma posição que saiu
  por stop ou prazo volta no mês seguinte se continuar no top-N.
- Sem histórico para a janela (início do painel), o mês fica sem rebalanceamento (o painel da estratégia carrega
  `historico_dias` antes do Split para isso não acontecer no primeiro mês).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import polars as pl

from mercado.backtest.conta import Conta
from mercado.backtest.estrategias.base import Estrategia, abaixo, nova_ordem
from mercado.backtest.estrategias.config import CfgMomentum
from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import VisaoPregao
from mercado.regras.ajuste import TIPOS_DE_RAZAO

CLASSE_FORA = "etf"
FOLGA_INICIO_PREGOES = 5
"""Pregões antes do início da janela em que o último fechamento ainda vale como preço do início."""


class Momentum(Estrategia):
    nome = "momentum"

    def __init__(self, cfg: CfgMomentum):
        self.cfg = cfg
        self.historico_dias = cfg.historico_dias
        self._mes: tuple[int, int] | None = None

    def decidir(self, visao: VisaoPregao, conta: Conta) -> list[Ordem]:
        t = visao.t
        if self._mes == (t.year, t.month):
            return []
        self._mes = (t.year, t.month)
        ranking = self.ranking(visao)
        if ranking is None:
            return []
        alvo = {ticker for _, ticker in ranking[: self.cfg.n]}
        ordens = [
            nova_ordem(
                t,
                id_tese=posicao.id_tese,
                tese=f"Momentum: {ativo} saiu do top-{self.cfg.n}",
                acao="fechar",
                instrumento="acao",
                ativo=ativo,
            )
            for ativo, posicao in sorted(conta.posicoes.items())
            if ativo not in alvo
        ]
        retornos = {ticker: retorno for retorno, ticker in ranking}
        for ticker in sorted(alvo - set(conta.posicoes)):
            barra = visao.barra(ticker)
            if barra is None:  # o ranking só tem ativos com negócio em t
                raise RuntimeError(f"{ticker} no ranking sem negócio em {t}")
            ordens.append(
                nova_ordem(
                    t,
                    id_tese=f"{self.nome}-{t.isoformat()}-{ticker}",
                    tese=(
                        f"Momentum: {ticker} no top-{self.cfg.n} do Universo pelo retorno de "
                        f"{self.cfg.janela_pregoes} pregões ({retornos[ticker]:.1%})"
                    ),
                    acao="abrir",
                    instrumento="acao",
                    ativo=ticker,
                    stop=abaixo(barra.fechamento, self.cfg.stop),
                    conviccao=self.cfg.conviccao,
                )
            )
        return ordens

    def ranking(self, visao: VisaoPregao) -> list[tuple[Decimal, str]] | None:
        """(retorno, ticker) do Universo de `t` em ordem decrescente de retorno (empate pelo ticker); None sem
        histórico para a janela."""
        anteriores = visao.pregoes_anteriores(self.cfg.janela_pregoes + FOLGA_INICIO_PREGOES)
        if len(anteriores) < self.cfg.janela_pregoes:
            return None
        inicio = anteriores[-self.cfg.janela_pregoes]
        limite = anteriores[0]  # até FOLGA_INICIO_PREGOES pregões antes do início (menos, no começo do painel)
        razoes = _razoes_na_janela(visao, inicio)
        retornos: list[tuple[Decimal, str]] = []
        for ticker in sorted(visao.universo()):
            agora = visao.barra(ticker)
            if agora is None or agora.classe == CLASSE_FORA:
                continue
            antes = visao.ultima_barra(ticker, ate=inicio)
            if antes is None or antes.data < limite or antes.fechamento <= 0:
                continue
            retornos.append((agora.fechamento * razoes.get(ticker, Decimal(1)) / antes.fechamento - 1, ticker))
        return sorted(retornos, key=lambda r: (-r[0], r[1]))


def _razoes_na_janela(visao: VisaoPregao, inicio: date) -> dict[str, Decimal]:
    """Π das razões (ações depois ÷ antes) dos desdobramentos, grupamentos e bonificações com data-ex em (inicio, t],
    por ticker (a subscrição tem `fator`, mas não muda a quantidade de ações)."""
    proventos = visao.proventos()
    if proventos.is_empty():
        return {}
    eventos = proventos.filter(
        pl.col("tipo").is_in(TIPOS_DE_RAZAO)
        & pl.col("fator").is_not_null()
        & (pl.col("data_ex") > inicio)
        & (pl.col("data_ex") <= visao.t)
    ).unique(subset=["ticker", "tipo", "data_ex", "fator"], keep="first", maintain_order=True)
    razoes: dict[str, Decimal] = {}
    for ticker, fator in eventos.select("ticker", "fator").iter_rows():
        razoes[ticker] = razoes.get(ticker, Decimal(1)) * Decimal(fator)
    return razoes
