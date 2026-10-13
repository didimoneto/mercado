"""Par completo do analista (PRD RF-19; techspec "Integridade da Avaliação"): a nomeada e a anonimizada da mesma
Rodada completa, com as mesmas Datas de decisão, ligadas pelo `par` do `rodada.yaml` de cada uma.

`rodar_par(pedido, amb)` monta as duas com um `preparar` só (`Preparo.anonimizado`: as mesmas Versão, base,
pregões, Datas e código, por construção), cria a anonimizada `pausada` (causa `agendada`) e roda a nomeada; se ela
conclui, roda a anonimizada pelo caminho de `orquestrador.retomar`. Uma recusa dessa retomada
(`orquestrador.RECUSAS`: a anonimizada já retomada por outro processo, o Vault mudou durante a nomeada etc.) não
apaga o desfecho da nomeada: o motivo vai para o `rodada.log` da anonimizada, que fica como está (agendada; `retomar`
dela continua depois). O indicador de contaminação (`rodada.contaminacao.registrar_ao_concluir`) é gravado só na
Rodada que conclui por último, na própria pasta e dentro da trava dela; a outra chega a ele pelo `par`. A criação, a
execução e a trava são as do orquestrador (a API de montagem de Rodada dele). Com as duas concluídas aqui, o
`relatorio.md` da nomeada é refeito (na trava dela) para trazer a contaminação; se a anonimizada concluir num
`retomar` à parte, `mercado rodada relatorio <nomeada>` faz o mesmo.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from mercado.rodada.ambiente import Ambiente
from mercado.rodada.fechamento import gravar_relatorio
from mercado.rodada.modelos import (
    EstadoRodada,
    RodadaEmUso,
    RodadaRecusada,
    anotar_log,
    ler_estado,
    trava_da_rodada,
)
from mercado.rodada.orquestrador import (
    RECUSAS,
    AoDecidir,
    DesfechoRodada,
    PedidoRodada,
    criar,
    executar,
    preparar,
    proximo_diretorio,
    retomar,
)


@dataclass(frozen=True)
class DesfechoPar:
    """As duas Rodadas de um par completo (`rodar_par`); a anonimizada fica `pausada` (`agendada`) se a nomeada não
    concluiu ou se a retomada dela foi recusada (`recusa`, o motivo, também no `rodada.log` dela)."""

    nomeada: DesfechoRodada
    anonimizada: DesfechoRodada
    recusa: str | None = None
    """Por que a anonimizada não rodou depois da nomeada concluída (uma das `orquestrador.RECUSAS`)."""


def rodar_par(pedido: PedidoRodada, amb: Ambiente | None = None, *, ao_decidir: AoDecidir | None = None) -> DesfechoPar:
    """A Rodada completa em par (ver o módulo): cria a nomeada e a anonimizada com as mesmas Datas de decisão (cada
    uma com o `par` da outra no `rodada.yaml`; a anonimizada nasce `pausada` com causa `agendada`), roda a nomeada e,
    se ela conclui, a anonimizada (pelo caminho de `retomar`). O indicador de contaminação é gravado só na Rodada que
    conclui por último (aqui, a anonimizada; o desfecho da nomeada o recebe também). Uma nomeada pausada ou inválida
    deixa a anonimizada agendada: `retomar` de cada uma continua, e a contaminação sai na que concluir por último.
    Uma recusa da retomada da anonimizada, com a nomeada já concluída, também a deixa como está (`DesfechoPar.recusa`).
    As recusas de `orquestrador.rodar` (antes de criar as duas), mais `RodadaRecusada` se o pedido não é de Rodada
    completa nomeada; `pedido.semente` vale para a anonimizada."""
    if pedido.tipo != "completa" or pedido.anonimizado:
        raise RodadaRecusada("o par é de uma Rodada completa nomeada (a anonimizada é criada junto)")
    amb = amb or Ambiente()
    nomeado = preparar(replace(pedido, semente=None), amb)
    anonimo = nomeado.anonimizado(pedido.semente)
    dir_nomeada = proximo_diretorio(amb.runs, nomeado.prefixo)
    dir_anonima = proximo_diretorio(amb.runs, anonimo.prefixo)
    config_nomeada = nomeado.config(dir_nomeada.name, par=dir_anonima.name)
    config_anonima = anonimo.config(dir_anonima.name, par=dir_nomeada.name)
    with trava_da_rodada(dir_anonima):
        agendada = EstadoRodada(
            status="pausada",
            causa="agendada",
            motivo=f"agendada: roda depois da nomeada {dir_nomeada.name} (mercado rodada retomar {dir_anonima.name})",
            decisoes=anonimo.contagem_inicial,
        )
        criar(dir_anonima, config_anonima, anonimo, agendada)
    with trava_da_rodada(dir_nomeada):
        rodando = EstadoRodada(status="rodando", decisoes=nomeado.contagem_inicial)
        criar(dir_nomeada, config_nomeada, nomeado, rodando)
        primeira = executar(dir_nomeada, config_nomeada, nomeado, amb, ao_decidir)
    if primeira.estado.status != "concluida":
        return DesfechoPar(primeira, DesfechoRodada(dir_anonima, config_anonima, ler_estado(dir_anonima)))
    try:
        segunda = retomar(dir_anonima.name, amb, ao_decidir=ao_decidir)
    except RECUSAS as erro:
        recusa = f"{type(erro).__name__}: {erro}"
        anotar_log(dir_anonima, f"não retomada depois da nomeada {dir_nomeada.name} concluída ({recusa})")
        return DesfechoPar(primeira, DesfechoRodada(dir_anonima, config_anonima, ler_estado(dir_anonima)), recusa)
    # a contaminação fica gravada só na anonimizada; o relatório da nomeada, gerado antes dela, é refeito para mostrá-la
    relatorio = primeira.relatorio
    if segunda.estado.status == "concluida":
        try:
            with trava_da_rodada(dir_nomeada):
                relatorio = gravar_relatorio(dir_nomeada, amb)
        except RodadaEmUso as erro:
            anotar_log(dir_nomeada, f"relatório não refeito depois da anonimizada {dir_anonima.name} ({erro})")
    return DesfechoPar(replace(primeira, contaminacao=segunda.contaminacao, relatorio=relatorio), segunda)
