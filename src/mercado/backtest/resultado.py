"""O que uma Rodada produz (`motor.Motor.resultado`): tipos de dados puros, lidos pelas métricas, pelos trades e pela
persistência sem depender do laço do motor.

- `Evento` (a trilha de auditoria, `eventos.parquet`), `PatrimonioDia` (`patrimonio.parquet`), `PosicaoDia`
  (`posicoes.parquet`, montada por `posicoes_do_fechamento`) e `ResultadoRodada` (tudo junto, com uma cópia da
  Conta).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from mercado.backtest import ir
from mercado.backtest.config import CfgBacktest
from mercado.backtest.conta import Conta
from mercado.backtest.eventos import AjusteCorporativo, Credito
from mercado.backtest.execucao import Execucao, NaoExecutada
from mercado.backtest.exercicio import FatoOpcao, TipoFatoOpcao
from mercado.backtest.painel import CLASSE_OPCAO
from mercado.backtest.risco import Recusada

TipoEvento = Literal[
    TipoFatoOpcao,  # "vencimento", "exercicio_antecipado", "liquidacao_opcoes" (os fatos de `backtest.exercicio`)
    "ordem_recebida",
    "ordem_recusada",
    "ordem_aceita",
    "ordem_ajustada",
    "ajuste_gatilhos",
    "execucao",
    "nao_executada",
    "cdi_ausente",
    "gatilho",
    "saida_agendada",
    "saida_adiada",
    "prazo_vencido",
    "provento_direito",
    "provento_sem_direito",
    "provento_credito",
    "evento_corporativo",
    "evento_sem_efeito",
    "subscricao_ignorada",
    "deslistagem",
    "ir_apuracao",
    "ir_pagamento",
    "ir_em_atraso",
    "estrutura_ajustada",
    "marcacao_modelo",
]
"""Os tipos de fato da trilha de auditoria (as métricas filtram por eles)."""


@dataclass(frozen=True)
class Evento:
    """Um fato da simulação (trilha de auditoria): Ordem recebida, recusada, aceita, ajustada, executada..."""

    data: date
    tipo: TipoEvento
    ativo: str | None
    id_tese: str | None
    detalhe: str


@dataclass(frozen=True)
class PatrimonioDia:
    data: date
    caixa: Decimal
    valor_posicoes: Decimal
    patrimonio: Decimal
    cdi: Decimal | None
    """Taxa (% ao dia) creditada no pregão sobre o caixa do fechamento anterior (None sem rendimento)."""
    rendimento_cdi: Decimal
    ibov: Decimal | None
    bova11: Decimal | None = None
    """Último fechamento do ativo de referência (`painel.ATIVO_REFERENCIA`) até t (None se o painel não o tem)."""


@dataclass(frozen=True)
class PosicaoDia:
    """Uma posição no fechamento de um pregão (`posicoes.parquet`; o caminho de preço do MFE/MAE dos trades).

    Ação: `ativo` é o ticker, `quantidade` > 0, `custo_medio` o da Conta e `minima`/`maxima` as do pregão (o
    fechamento nas duas se o ativo não negociou em t). Perna de opção: `ativo` é a chave da série
    (`TICKER@vencimento`), `objeto` o ativo-objeto, `quantidade` com o sinal da perna (vendida < 0), `custo_medio` o
    prêmio médio e `minima` = `maxima` = `preco` (a marcação do fechamento, sem caminho intradiário)."""

    data: date
    ativo: str
    id_tese: str
    classe: str
    objeto: str | None
    quantidade: int
    custo_medio: Decimal
    preco: Decimal
    minima: Decimal
    maxima: Decimal

    @property
    def valor(self) -> Decimal:
        return self.quantidade * self.preco


@dataclass(frozen=True)
class ResultadoRodada:
    inicio: date
    fim: date
    contrato_ordem: int
    cfg: CfgBacktest
    capital_inicial: Decimal
    patrimonio: tuple[PatrimonioDia, ...]
    execucoes: tuple[Execucao, ...]
    nao_executadas: tuple[NaoExecutada, ...]
    recusadas: tuple[Recusada, ...]
    eventos: tuple[Evento, ...]
    creditos: tuple[Credito, ...]
    """Proventos creditados no caixa (bruto, IR retido no JCP, líquido)."""
    ajustes_corporativos: tuple[AjusteCorporativo, ...]
    """Desdobramentos, grupamentos e bonificações aplicados (com a fração em dinheiro)."""
    apuracoes_ir: tuple[ir.ApuracaoMensal, ...]
    """Uma por mês apurado (o registro de `ir.parquet`, `ir.quadro_ir`)."""
    pagamentos_ir: tuple[ir.PagamentoIR, ...]
    """Débitos de IR no caixa (IRRF na apuração, DARF no mês seguinte, atrasados)."""
    conta: Conta
    """Cópia da Conta no último pregão processado (não acompanha o motor depois de `resultado()`)."""
    acessos_painel: int
    fatos_opcoes: tuple[FatoOpcao, ...] = ()
    """Vencimentos (exercício, pó, liquidação pelo intrínseco), exercícios antecipados e liquidações de estruturas."""
    marcacoes_por_modelo: int = 0
    """Marcações de pernas sem negócio no pregão (modelo, intrínseco no vencimento ou último negócio)."""
    posicoes: tuple[PosicaoDia, ...] = ()
    """As posições (ações e pernas de opção) no fechamento de cada pregão, por data, ações antes das pernas."""
    ordens_recebidas: int = 0
    """Ordens entregues ao motor (as recusadas por data fora da Rodada inclusive)."""

    @property
    def patrimonio_final(self) -> Decimal:
        return self.patrimonio[-1].patrimonio

    @property
    def retorno(self) -> Decimal:
        return self.patrimonio_final / self.capital_inicial - 1


def posicoes_do_fechamento(
    t: date,
    conta: Conta,
    precos: Mapping[str, Decimal],
    extremos: Mapping[str, tuple[Decimal, Decimal]],
) -> list[PosicaoDia]:
    """As posições da `conta` no fechamento de `t` (ações pelo ticker, depois as pernas por Tese) aos `precos` do
    fechamento; `extremos` = (mínima, máxima) de t das ações que negociaram em t (as outras ficam no fechamento)."""
    linhas: list[PosicaoDia] = []
    for ativo in sorted(conta.posicoes):
        p = conta.posicoes[ativo]
        preco = precos[ativo]
        minima, maxima = extremos.get(ativo, (preco, preco))
        linhas.append(
            PosicaoDia(t, ativo, p.id_tese, p.classe, None, p.quantidade, p.custo_medio, preco, minima, maxima)
        )
    for id_tese in sorted(conta.estruturas):
        e = conta.estruturas[id_tese]
        for perna in e.pernas:
            preco = precos[perna.chave]
            linhas.append(
                PosicaoDia(
                    t,
                    perna.chave,
                    id_tese,
                    CLASSE_OPCAO,
                    e.objeto,
                    perna.sinal * e.quantidade,
                    perna.premio_medio,
                    preco,
                    preco,
                    preco,
                )
            )
    return linhas
