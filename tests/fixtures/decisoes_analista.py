"""Mercado e Conta de D sintéticos para os testes da Decisão (`mercado.analista`): Universo, preços, séries vivas e
prêmios de referência num `ContextoDecisao` de tabelas, e construtores de Decisões válidas para variar campo a campo.

Em D = 2012-03-07: PETR4 a 21.00, VALE3 a 40.00, BOVA11 a 60.00 (Universo); objeto de opções só PETR4, com as calls
PETRC21 (0.80) e PETRC22 (0.40) e as puts PETRO20 (0.90) e PETRO23 (2.50), vencimento 2012-03-19; PETRA21 vence em D
(sem pregão para executar); VALEC40 é opção de VALE3 (objeto fora do Universo de opções). A Conta tem:

- `t-petr`: 1000 PETR4 a 20.00, stop 19.00, alvo 23.00, convicção 4;
- `t-call`: 1000 PETRC21 compradas, stop 19.50 pelo objeto, sem alvo, convicção 3;
- `t-tc`: trava de alta com puts (crédito: +PETRO20 −PETRO23), stop 3.00 e alvo 0.50 pelo prêmio (custo de
  recompra em D = 2.50 − 0.90 = 1.60), convicção 2;
- com `venda_coberta=True`, também `t-vc`: venda coberta de 400 PETRC22 (trava 400 das 1000 PETR4), stop 0.90 e
  alvo 0.10 pelo prêmio (0.40 em D, ganha com a queda), convicção 3.

`conta_motor` é a `Conta` do motor por trás da `ContaView` (com os preços de fechamento de D) e `VisaoFixa`, a visão
do pregão D sobre as mesmas tabelas, para levar as Ordens convertidas ao `risco.avaliar_ordem` do motor.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from mercado.analista.decisao import Decisao
from mercado.analista.regras import ContextoDecisao
from mercado.backtest.config import CfgBacktest, cfg_backtest_padrao
from mercado.backtest.conta import Conta
from mercado.backtest.estruturas import Estrutura, Perna
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import Barra, SerieOpcao
from mercado.snapshot.conta import ContaView, conta_view

D = date(2012, 3, 7)
PREGOES = (date(2012, 3, 1), date(2012, 3, 2), date(2012, 3, 5), date(2012, 3, 6), D)
VENCIMENTO = date(2012, 3, 19)


def _serie(ticker: str, tipo: str, strike: str, objeto: str = "PETR4", vencimento: date = VENCIMENTO) -> SerieOpcao:
    return SerieOpcao(ticker, vencimento, objeto, tipo, "americana", Decimal(strike))


SERIES = {
    s.ticker: s
    for s in (
        _serie("PETRC21", "call", "21"),
        _serie("PETRC22", "call", "22"),
        _serie("PETRO20", "put", "20"),
        _serie("PETRO23", "put", "23"),
        _serie("PETRA21", "call", "21", vencimento=D),
        _serie("VALEC40", "call", "40", objeto="VALE3"),
    )
}
PREMIOS = {"PETRC21": Decimal("0.80"), "PETRC22": Decimal("0.40"), "PETRO20": Decimal("0.90"),
           "PETRO23": Decimal("2.50"), "PETRA21": Decimal("0.05"), "VALEC40": Decimal("1.00")}  # fmt: skip
PRECOS = {"PETR4": Decimal("21.00"), "VALE3": Decimal("40.00"), "BOVA11": Decimal("60.00")}
UNIVERSO = ("PETR4", "VALE3", "BOVA11")
OBJETOS = ("PETR4",)


def conta_vazia(cfg: CfgBacktest | None = None) -> ContaView:
    return ContaView.vazia(D, cfg or cfg_backtest_padrao())


def conta_motor(*, venda_coberta: bool = False) -> tuple[Conta, dict[str, Decimal]]:
    """A Conta do motor com as posições de D (ver o módulo) e os preços de fechamento de D (ativo e chave de série)."""
    conta = Conta.nova(Decimal("100000"))
    conta.comprar(
        "PETR4", 1000, Decimal("20.00"), Decimal("10.00"), classe="acao", id_tese="t-petr", aberta_em=PREGOES[1],
        conviccao=4, gatilhos=Gatilhos(stop=Decimal("19.00"), alvo=Decimal("23.00"), prazo_pregoes=20),
    )  # fmt: skip
    conta.estruturas["t-call"] = Estrutura(
        id_tese="t-call", instrumento="call", objeto="PETR4", pernas=(Perna(SERIES["PETRC21"], 1, Decimal("0.50")),),
        quantidade=1000, aberta_em=PREGOES[3], conviccao=3, gatilhos=Gatilhos(stop=Decimal("19.50")),
    )  # fmt: skip
    conta.estruturas["t-tc"] = Estrutura(
        id_tese="t-tc", instrumento="trava_alta", objeto="PETR4",
        pernas=(Perna(SERIES["PETRO20"], 1, Decimal("1.00")), Perna(SERIES["PETRO23"], -1, Decimal("2.80"))),
        quantidade=500, aberta_em=PREGOES[2], conviccao=2,
        gatilhos=Gatilhos(stop=Decimal("3.00"), alvo=Decimal("0.50"), referencia_gatilho="premio"),
    )  # fmt: skip
    series = ["PETRC21", "PETRO20", "PETRO23"]
    if venda_coberta:
        conta.estruturas["t-vc"] = Estrutura(
            id_tese="t-vc", instrumento="venda_coberta", objeto="PETR4",
            pernas=(Perna(SERIES["PETRC22"], -1, Decimal("0.50")),), quantidade=400, aberta_em=PREGOES[3], conviccao=3,
            gatilhos=Gatilhos(stop=Decimal("0.90"), alvo=Decimal("0.10"), referencia_gatilho="premio"),
        )  # fmt: skip
        series.append("PETRC22")
    precos = {"PETR4": PRECOS["PETR4"]} | {SERIES[t].chave: PREMIOS[t] for t in series}
    return conta, precos


def conta_com_posicoes(cfg: CfgBacktest | None = None, *, venda_coberta: bool = False) -> ContaView:
    conta, precos = conta_motor(venda_coberta=venda_coberta)
    return conta_view(conta, D, precos, cfg or cfg_backtest_padrao(), pregoes=PREGOES, teses={"t-petr": "alta"})


def contexto(conta: ContaView | None = None, cfg: CfgBacktest | None = None) -> ContextoDecisao:
    cfg = cfg or cfg_backtest_padrao()
    return ContextoDecisao.de_tabelas(
        conta or conta_vazia(cfg),
        universo=UNIVERSO,
        objetos_opcoes=OBJETOS,
        precos=PRECOS,
        series=tuple(SERIES.values()),
        premios=PREMIOS,
        cfg=cfg,
    )


@dataclass(frozen=True)
class VisaoFixa:
    """A visão do pregão D que o risco do motor consulta (`VisaoPregao`), sobre as tabelas deste módulo: Universo,
    objetos de opções, último fechamento, séries vivas e, como barra de cada série com negócio em D, o prêmio de
    `PREMIOS` (a marcação do motor sai igual a ele)."""

    t: date = D

    def universo(self) -> frozenset[str]:
        return frozenset(UNIVERSO)

    def objetos_opcoes(self) -> frozenset[str]:
        return frozenset(OBJETOS)

    def setor(self, ticker: str) -> str | None:
        return None

    def serie_opcao(self, ticker: str) -> SerieOpcao | None:
        serie = SERIES.get(ticker)
        return serie if serie is not None and serie.vencimento >= self.t else None

    def _barra(self, preco: Decimal) -> Barra:
        return Barra(self.t, preco, preco, preco, preco, 1, 100, preco * 100, "", self.t)

    def ultima_barra(self, ticker: str, ate: date | None = None) -> Barra | None:
        preco = PRECOS.get(ticker)
        return None if preco is None else self._barra(preco)

    def barra(self, ticker: str, d: date | None = None) -> Barra | None:
        serie = next((s for s in SERIES.values() if s.chave == ticker), None)
        return None if serie is None else self._barra(PREMIOS[serie.ticker])


def nova(**campos: Any) -> dict[str, Any]:
    """Uma operação nova válida em D (compra de VALE3) com `campos` trocados."""
    padrao: dict[str, Any] = {
        "instrumento": "acao",
        "ativo": "VALE3",
        "series": [],
        "stop": 38.0,
        "alvo": 45.5,
        "referencia_gatilho": "objeto",
        "conviccao": 3,
        "prazo_pregoes": 20,
        "tese": "minério em alta",
        "invalidacao": "fechar abaixo de 38",
    }
    return {**padrao, **campos}


def revisao(id_posicao: str, acao: str = "manter", **campos: Any) -> dict[str, Any]:
    return {"id_posicao": id_posicao, "acao": acao, "justificativa": f"revisão de {id_posicao}", **campos}


def revisoes_manter(conta: ContaView) -> list[dict[str, Any]]:
    return [revisao(p.id_posicao) for p in conta.posicoes]


def bruta(*, revisoes: list[dict[str, Any]] | None = None, novas: list[dict[str, Any]] | None = None,
          **campos: Any) -> dict[str, Any]:  # fmt: skip
    """Uma Decisão (dicionário) válida sobre a Conta vazia, com os campos trocados."""
    return {
        "versao": 1,
        "cenario": "Juros em queda; petróleo firme.",
        "revisao": revisoes or [],
        "novas": [nova()] if novas is None else novas,
        "notas_vault": ["opcoes/travas"],
        **campos,
    }


def decisao(**campos: Any) -> Decisao:
    return Decisao.model_validate(bruta(**campos))
