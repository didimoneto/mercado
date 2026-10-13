"""Ligação trade → Decisão de entrada (`mercado.revisor.treino.ligar`) nos ramos que a Rodada do fixture não exercita:
id que não confere com uma operação nova gravada, o objeto entregue no exercício de uma estrutura e as revisões
contadas só depois da Data de decisão de entrada."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fixtures.trades_sinteticos import trade

from mercado.analista.decisao import Decisao, OperacaoNova, RevisaoPosicao
from mercado.revisor.treino import DecisaoTreino, Entrada, Revisao, ligar
from mercado.rodada.decisoes import ReferenciaSnapshot

D1, D2, D3 = date(2012, 1, 5), date(2012, 1, 19), date(2012, 2, 2)
"""Datas de decisão; o trade sintético entra em 2012-01-06 (`trades_sinteticos.ENTRADA`)."""
RODADA = Path("runs/sintetica")


def nova(ativo: str, instrumento: str = "acao", **campos: Any) -> OperacaoNova:
    padrao: dict[str, Any] = dict(
        instrumento=instrumento, ativo=ativo, series=() if instrumento == "acao" else (f"{ativo[:4]}A21",),
        stop=19.0, alvo=21.0, referencia_gatilho="objeto", conviccao=3, prazo_pregoes=10, tese="t",
        invalidacao=f"{ativo} abaixo de 19",
    )  # fmt: skip
    return OperacaoNova(**{**padrao, **campos})


def revisao(id_posicao: str, acao: str = "manter") -> RevisaoPosicao:
    return RevisaoPosicao(id_posicao=id_posicao, acao=acao, justificativa=f"revisão {acao}")  # type: ignore[arg-type]


def registro(d: date, novas: tuple[OperacaoNova, ...] = (), revisoes: tuple[RevisaoPosicao, ...] = ()) -> DecisaoTreino:
    referencia = ReferenciaSnapshot(
        rodada="sintetica", d=d, arquivo=f"decisoes/{d}/snapshot.tar.zst", sha256=None, schema_snapshot=1,
        modo="nomeado", carga_id=None,
    )  # fmt: skip
    decisao = Decisao(versao=1, cenario="c", revisao=revisoes, novas=novas)
    return DecisaoTreino(d, RODADA / "backtest/revisor/decisoes" / d.isoformat(), decisao, referencia, RODADA)


def sem_novas(d: date) -> DecisaoTreino:
    """Uma Data "sem novas posições" (Decisão inválida: sem `decisao.json`)."""
    base = registro(d)
    return DecisaoTreino(d, base.pasta, None, base.snapshot, RODADA)


PETR4, VALE3 = nova("PETR4"), nova("VALE3")
DECISOES = {D1: registro(D1, (PETR4, VALE3)), D2: registro(D2), D3: registro(D3)}


def test_id_que_confere_liga_a_operacao_nova():
    x = ligar(trade("2012-01-05-2-VALE3", "1", None), DECISOES)
    assert (x.d, x.entrada) == (D1, Entrada(D1, VALE3, 2))


@pytest.mark.parametrize(
    "id_tese",
    [
        "2012-01-05-1-VALE3",  # ativo diferente do da 1ª operação nova
        "2012-01-05-3-PETR4",  # n além das operações novas
        "2012-01-05-0-PETR4",  # n começa em 1
        "2012-02-30-1-PETR4",  # data inválida
        "2012-01-04-1-PETR4",  # Data sem Decisão gravada
        "T-sem-formato",
    ],
)
def test_id_que_nao_confere_cai_na_ultima_decisao_antes_da_entrada(id_tese: str):
    x = ligar(trade(id_tese, "1", None, data_entrada=date(2012, 1, 20)), DECISOES)
    assert (x.d, x.entrada) == (D2, None)


def test_decisao_sem_novas_posicoes_nao_liga_e_sem_decisao_anterior_fica_sem_data():
    decisoes = {D1: sem_novas(D1), D2: registro(D2)}
    assert (ligar(trade("2012-01-05-1-PETR4", "1", None), decisoes).entrada) is None
    antes = ligar(trade("2011-12-01-1-PETR4", "1", None, data_entrada=date(2011, 12, 2)), decisoes)
    assert (antes.d, antes.entrada, antes.revisoes) == (None, None, ())


def test_objeto_entregue_no_exercicio_liga_a_operacao_da_estrutura():
    """A ação entregue no exercício de uma call tem o id da Tese da estrutura (`backtest.exercicio`)."""
    call = nova("PETR4", "call", stop=0.5, alvo=1.5, referencia_gatilho="premio")
    decisoes = {D1: registro(D1, (VALE3, call))}
    estrutura = ligar(trade("2012-01-05-2-PETR4", "-5", None, instrumento="call"), decisoes)
    entregue = ligar(trade("2012-01-05-2-PETR4", "3", None, data_entrada=date(2012, 2, 17)), decisoes)
    assert estrutura.entrada == entregue.entrada == Entrada(D1, call, 2)
    assert estrutura.d == entregue.d == D1


def test_revisoes_so_depois_da_data_de_entrada_e_so_da_tese():
    t = "2012-01-19-1-PETR4"
    decisoes = {
        D1: registro(D1, revisoes=(revisao(t, "ajustar"),)),  # antes da entrada: não conta
        D2: registro(D2, (PETR4,), revisoes=(revisao(t, "fechar"),)),  # a própria Decisão de entrada: não conta
        D3: registro(D3, revisoes=(revisao(t), revisao("2012-01-05-1-VALE3", "fechar"))),
        date(2012, 2, 16): sem_novas(date(2012, 2, 16)),
    }
    x = ligar(trade(t, "1", None, data_entrada=date(2012, 1, 20)), decisoes)
    assert (x.d, x.entrada) == (D2, Entrada(D2, PETR4, 1))
    assert x.revisoes == (Revisao(D3, revisao(t)),)


def test_sem_entrada_as_revisoes_contam_depois_da_ultima_decisao_antes_da_entrada():
    t = "T-sem-formato"
    decisoes = {D1: registro(D1, revisoes=(revisao(t, "ajustar"),)), D2: registro(D2, revisoes=(revisao(t),))}
    x = ligar(trade(t, "1", None), decisoes)  # entra em 2012-01-06: a última Decisão antes é D1
    assert (x.d, x.entrada, x.revisoes) == (D1, None, (Revisao(D2, revisao(t)),))
