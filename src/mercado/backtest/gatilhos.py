"""Gatilhos de stop, alvo e prazo de uma posição (PRD RF-06 e RF-07; techspec, passos 4 e 7).

Funções puras sobre a negociação de um pregão (`Barra`) e os `Gatilhos` da posição; quem executa a saída é o motor
(`execucao.executar_gatilho` e as saídas agendadas):

- **Referência**: o gatilho olha a série escolhida na Ordem: o próprio ativo (objeto) ou a série da opção
  (prêmio); quem chama passa a `Barra` dessa série. O sentido vem de `ordens.ganha_com_alta(instrumento,
  referencia)`: quem ganha com a alta tem o stop abaixo e o alvo acima; quem ganha com a queda, o contrário. Ações
  só usam o objeto; a escolha da série das opções entra com a simulação de opções.
- **Gap**: numa posição que já existia antes do pregão, abertura no stop ou além dele executa o stop na abertura (o
  preço é a abertura, no leilão); o mesmo vale para o alvo (gap favorável: a ordem de alvo executa no leilão, à
  abertura, que é melhor que o alvo).
- **Intradiário**: mínima e máxima do pregão contra stop e alvo. Se os dois forem tocados no mesmo pregão, assume-se
  o stop (não se sabe a ordem dentro do dia; a hipótese conservadora). O preço é o do gatilho.
- **Posição aberta no pregão** (`entrou_no_pregao`): a abertura foi o preço de entrada, então não há gap contra ela;
  se a entrada já abriu além do stop (ou do alvo), o gatilho dispara logo depois do leilão, ao preço da abertura,
  fora do leilão. A saída no mesmo pregão da entrada é day trade (quem marca é a execução).
- **Prazo**: a posição vive `prazo_pregoes` pregões contando o da entrada; no fechamento do último deles o prazo
  vence e a saída fica agendada para a abertura seguinte (prazo 1: entra em t, sai na abertura de t+1).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import Barra

MotivoGatilho = Literal["stop", "alvo"]


@dataclass(frozen=True)
class Disparo:
    """Um gatilho atingido no pregão: o motivo, o preço na série de referência e se foi no leilão de abertura."""

    motivo: MotivoGatilho
    preco: Decimal
    na_abertura: bool


def _alem(preco: Decimal, nivel: Decimal, *, abaixo: bool) -> bool:
    """`preco` chegou ao `nivel` vindo do lado oposto (abaixo: preço <= nível; acima: preço >= nível)."""
    return preco <= nivel if abaixo else preco >= nivel


def verificar(gatilhos: Gatilhos, barra: Barra, *, alta: bool, entrou_no_pregao: bool) -> Disparo | None:
    """O gatilho que a negociação `barra` (da série de referência) atinge, ou None (ver o módulo).

    `alta`: a posição ganha com a alta da série (stop abaixo, alvo acima). `entrou_no_pregao`: a posição foi aberta
    no leilão deste pregão (sem gap contra ela)."""
    stop, alvo = gatilhos.stop, gatilhos.alvo
    if stop is None and alvo is None:
        return None
    abertura = barra.abertura
    # Do lado do stop, o preço desfavorável é a mínima (quem ganha com a alta) ou a máxima (com a queda).
    pior, melhor = (barra.minima, barra.maxima) if alta else (barra.maxima, barra.minima)
    if stop is not None and _alem(abertura, stop, abaixo=alta):
        return Disparo("stop", abertura, na_abertura=not entrou_no_pregao)
    if alvo is not None and _alem(abertura, alvo, abaixo=not alta):
        return Disparo("alvo", abertura, na_abertura=not entrou_no_pregao)
    if stop is not None and _alem(pior, stop, abaixo=alta):
        return Disparo("stop", stop, na_abertura=False)
    if alvo is not None and _alem(melhor, alvo, abaixo=not alta):
        return Disparo("alvo", alvo, na_abertura=False)
    return None


def prazo_vencido(gatilhos: Gatilhos, pregoes_na_posicao: int) -> bool:
    """O prazo da posição venceu no fechamento do pregão em que ela completa `pregoes_na_posicao` pregões (contando
    o da entrada)? Sem prazo, nunca."""
    if pregoes_na_posicao < 1:
        raise ValueError(f"uma posição aberta conta pelo menos 1 pregão, veio {pregoes_na_posicao}")
    return gatilhos.prazo_pregoes is not None and pregoes_na_posicao >= gatilhos.prazo_pregoes
