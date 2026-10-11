"""Propriedade anti-lookahead do motor (ADR 0010, techspec "Integridade da Avaliação"): com Ordens aleatórias,
nenhuma leitura do painel passa do pregão corrente (contador instrumentado) e trocar por lixo todos os dados de depois
de t (preços e quantidades × 1000, CDI × 1000, Universo vazio, IBOV × 1000, proventos liberados depois × 1000) não
muda nenhum resultado até t (inclusive gatilhos, proventos, eventos corporativos e deslistagem)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import mercado_brinquedo as b
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mercado.backtest.config import CfgBacktest, cfg_backtest_padrao
from mercado.backtest.motor import Motor
from mercado.backtest.ordens import Ordem
from mercado.backtest.painel import PainelPIT
from mercado.backtest.resultado import ResultadoRodada
from mercado.backtest.rodada import PedidoRodada, executar_rodada

P = b.PREGOES
_PADRAO = cfg_backtest_padrao()
CFG: CfgBacktest = _PADRAO.model_copy(
    update={"risco": _PADRAO.risco.model_copy(update={"teto_ativo": Decimal("0.5"), "exigir_stop": False})}
)
ATIVOS = ("BOVA11", "PETR4", "VALE3", "BBDC4", "OGXP3", "ITUB4")  # ITUB4: fora do Universo


def _rodar_instrumentado(painel: PainelPIT, ordens: list[Ordem]) -> ResultadoRodada:
    """Roda pregão a pregão conferindo, depois de cada fase, que o painel nunca entregou nada depois do cursor."""
    motor = Motor.novo(painel, CFG)
    por_data: dict[date, list[Ordem]] = {}
    for ordem in ordens:
        por_data.setdefault(ordem.data_decisao, []).append(ordem)
    for t in painel.pregoes:
        motor.processar_ate_fechamento(t)
        assert painel.maior_data_lida is None or painel.maior_data_lida <= t
        motor.receber_ordens(t, por_data.get(t, []))
        assert painel.maior_data_lida is None or painel.maior_data_lida <= t
    return motor.resultado()


def _ate(resultado: ResultadoRodada, t: date) -> tuple[object, ...]:
    """Tudo o que a Rodada produziu até o fechamento de t (inclusive as Ordens recebidas em t)."""
    return (
        [p for p in resultado.patrimonio if p.data <= t],
        [x for x in resultado.execucoes if x.data <= t],
        [x for x in resultado.nao_executadas if x.data <= t],
        [r for r in resultado.recusadas if r.ordem.data_decisao <= t],
        [ev for ev in resultado.eventos if ev.data <= t],
        [c for c in resultado.creditos if c.data <= t],
        [a for a in resultado.ajustes_corporativos if a.data <= t],
    )


def _ordem(ativo: str, dia: int, acao: str, queda: Decimal | None, conviccao: int) -> Ordem:
    stop = None
    if queda is not None and acao != "fechar":
        stop = (b.fechamento(ativo if ativo != "ITUB4" else "PETR4", dia) * (1 - queda)).quantize(Decimal("0.01"))
    return b.ordem(ativo, P[dia], acao=acao, stop=stop, conviccao=conviccao)


_ORDENS = st.lists(
    st.builds(
        _ordem,
        st.sampled_from(ATIVOS),
        st.integers(min_value=0, max_value=len(P) - 1),
        st.sampled_from(["abrir", "abrir", "fechar", "ajustar"]),
        st.one_of(st.none(), st.decimals(min_value=Decimal("0.01"), max_value=Decimal("0.20"), places=3)),
        st.integers(min_value=1, max_value=5),
    ),
    max_size=25,
)


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(ordens=_ORDENS, corte=st.integers(min_value=0, max_value=len(P) - 2))
def test_futuro_adulterado_nao_muda_o_passado(ordens: list[Ordem], corte: int):
    t = P[corte]
    original = _rodar_instrumentado(b.painel(), ordens)
    adulterado = _rodar_instrumentado(b.painel(b.adulterar(b.quadros(), depois_de=t)), ordens)
    assert _ate(original, t) == _ate(adulterado, t)


@pytest.mark.parametrize("corte", [0, 4, 10, 14, 20, 39, 40, 44, 58])
def test_adulteracao_com_ordens_fixas_pela_base_em_disco(tmp_path: Path, corte: int):
    """O mesmo pelo caminho de produção: base gravada em disco e Rodada do Split (`executar_rodada`: `BaseEm(fim)` →
    `painel_da_base` → motor). A conferência por fase de `maior_data_lida` fica no teste de propriedade acima."""
    t = P[corte]
    ordens = [
        _ordem("BOVA11", 0, "abrir", None, 5),
        _ordem("PETR4", 3, "abrir", Decimal("0.05"), 3),
        _ordem("VALE3", 9, "abrir", Decimal("0.10"), 4),
        _ordem("VALE3", 25, "fechar", None, 1),
        _ordem("PETR4", 41, "fechar", None, 1),
        _ordem("PETR4", 45, "abrir", Decimal("0.02"), 2),
        *b.ordens_eventos(),
    ]
    pedido = PedidoRodada("treino")
    original = executar_rodada(ordens, pedido, CFG, cfg_dados=b.gravar_base(tmp_path / "o"), calendario=b.CALENDARIO)
    base_adulterada = b.gravar_base(tmp_path / "a", b.adulterar(b.quadros(), depois_de=t))
    adulterado = executar_rodada(ordens, pedido, CFG, cfg_dados=base_adulterada, calendario=b.CALENDARIO)
    assert (original.inicio, original.fim) == (b.INICIO, b.FIM)
    assert original.execucoes, "a Rodada precisa operar para o teste ter valor"
    assert _ate(original, t) == _ate(adulterado, t)
    # E o adulterado diverge depois de t (o lixo é visível quando chega a hora): o teste não é trivial.
    assert [p.patrimonio for p in original.patrimonio] != [p.patrimonio for p in adulterado.patrimonio]
