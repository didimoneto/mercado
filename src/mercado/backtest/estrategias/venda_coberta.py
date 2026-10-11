"""Venda coberta mensal (RF-28): o objeto (BOVA11) na carteira e uma call fora do dinheiro do vencimento mensal
seguinte vendida sobre ele, renovada a cada vencimento.

Decisão no fechamento de cada pregão, pela Conta (configuração de benchmark: teto por ativo 100%, sem stop):

1. com uma venda coberta aberta sobre o objeto, nada (ela vai ao vencimento: pó ou exercício; o exercício antecipado
   por dividendo também a encerra);
2. sem o objeto na carteira (início, ou depois de um exercício que vendeu tudo): `abrir acao` do objeto (o caixa
   dimensiona);
3. com ações livres para ao menos um lote de opções: `abrir venda_coberta` sobre elas (o motor vende a call sobre as
   ações livres, em lotes de opções) com a call escolhida assim: entre as séries do objeto negociadas em `t`, as calls
   do primeiro vencimento mensal (`regras.opcoes.eh_vencimento_mensal` pelo calendário da B3 da visão: o vencimento
   padrão do mês, com o ajuste de feriado e as exceções; séries semanais ficam de fora) a pelo menos
   `pregoes_minimos` pregões,
   com strike acima de fechamento × (1 + `otm_min`); a de menor strike (empate: o ticker). Sem série assim, tenta no
   pregão seguinte;
4. com sobra abaixo de um lote de opções e sem estrutura (resto de um exercício): `fechar` a sobra, para recomprar o
   objeto inteiro no pregão seguinte.

Um `id_tese` por decisão (`venda_coberta-<data>`): uma estrutura por Tese (`backtest.estruturas`). O objeto precisa ser
objeto de opções do Universo de `t` (BOVA11 só a partir de 2020-04): antes disso a estratégia não propõe a venda e
fica no buy & hold do objeto.
"""

from __future__ import annotations

from mercado.backtest.conta import Conta
from mercado.backtest.estrategias.base import Estrategia, nova_ordem
from mercado.backtest.estrategias.config import CfgVendaCoberta
from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import SerieOpcao, VisaoPregao
from mercado.regras.opcoes import eh_vencimento_mensal


class VendaCoberta(Estrategia):
    nome = "venda_coberta"

    def __init__(self, cfg: CfgVendaCoberta, *, lote_opcoes: int):
        """`lote_opcoes`: o lote de opções da configuração do motor (`opcoes.lote`) que a estratégia declara."""
        self.cfg = cfg
        self.objeto = cfg.objeto
        self.opcoes_de = (cfg.objeto,)
        self.lote_opcoes = lote_opcoes

    def decidir(self, visao: VisaoPregao, conta: Conta) -> list[Ordem]:
        t, objeto = visao.t, self.objeto
        if any(e.objeto == objeto and e.instrumento == "venda_coberta" for e in conta.estruturas.values()):
            return []
        posicao = conta.posicoes.get(objeto)
        if posicao is None:
            return [
                nova_ordem(
                    t,
                    id_tese=f"{self.nome}-{objeto}-{t.isoformat()}",
                    tese=f"Venda coberta mensal: compra de {objeto} para lançar calls",
                    acao="abrir",
                    instrumento="acao",
                    ativo=objeto,
                )
            ]
        if conta.acoes_livres(objeto) < self.lote_opcoes:
            return [
                nova_ordem(
                    t,
                    id_tese=posicao.id_tese,
                    tese=f"Venda coberta mensal: sobra de {objeto} abaixo de um lote de opções, para recomprar",
                    acao="fechar",
                    instrumento="acao",
                    ativo=objeto,
                )
            ]
        call = self.escolher_call(visao)
        if call is None:
            return []
        return [
            nova_ordem(
                t,
                id_tese=f"{self.nome}-{t.isoformat()}",
                tese=(
                    f"Venda coberta mensal: call {call.ticker} (strike {call.strike:.2f}, vencimento "
                    f"{call.vencimento.isoformat()}) sobre {objeto}"
                ),
                acao="abrir",
                instrumento="venda_coberta",
                ativo=objeto,
                series=(call.ticker,),
            )
        ]

    def escolher_call(self, visao: VisaoPregao) -> SerieOpcao | None:
        """A call do vencimento mensal seguinte fora do dinheiro (ver o módulo); None se não há (inclusive quando o
        objeto não é objeto de opções do Universo de `t`, que o motor recusaria)."""
        if self.objeto not in visao.objetos_opcoes():
            return None
        objeto = visao.barra(self.objeto)
        if objeto is None:
            return None
        piso = objeto.fechamento * (1 + self.cfg.otm_min)
        calls = [
            s
            for s in visao.series_negociadas(self.objeto)
            if s.tipo == "call"
            and eh_vencimento_mensal(s.vencimento, visao.calendario)
            and visao.dias_uteis_ate(s.vencimento) >= self.cfg.pregoes_minimos
        ]
        if not calls:
            return None
        vencimento = min(s.vencimento for s in calls)
        fora = [s for s in calls if s.vencimento == vencimento and s.strike > piso]
        return min(fora, key=lambda s: (s.strike, s.ticker)) if fora else None
