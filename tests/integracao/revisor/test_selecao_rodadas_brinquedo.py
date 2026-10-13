"""Seleção estatística sobre Rodadas gravadas do mercado de brinquedo (`revisor.selecao`, `revisor.contador` e
`backtest.persistencia`): três "Versões" (conjuntos de Ordens) rodam no mesmo Split e as métricas e o patrimônio são
lidos de volta do disco (`ler_rodada`), como o Ciclo fará com as Rodadas do analista.

O brinquedo só tem pregões do Treino (2012); a seleção só compara Rodadas da Validação. Para exercitar os critérios
sobre números gravados de verdade, o rótulo do Split das `Metricas` lidas é trocado para `validacao` (os números não
mudam). O alerta do Teste usa o mesmo artifício para o lado do Teste.
"""

from __future__ import annotations

import statistics
from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.metricas import PREGOES_POR_ANO, Metricas
from mercado.backtest.ordens import Ordem
from mercado.backtest.relatorio.artefatos import DadosRodada, ler_rodada
from mercado.backtest.rodada import PedidoRodada, rodar_e_gravar
from mercado.config import Config
from mercado.revisor import selecao as s
from mercado.revisor.config import cfg_ciclo_padrao
from mercado.revisor.contador import registrar_na_validacao

P = b.PREGOES
_CFG_BOOTSTRAP = cfg_ciclo_padrao().bootstrap.model_copy(update={"reamostragens": 2000, "semente": 0})


def _versoes() -> dict[str, list[Ordem]]:
    return {
        # compra PETR4 e BOVA11 (sobem) no 1º pregão e fica: a melhor
        "boa": [b.ordem("PETR4", P[0], stop=Decimal("15.00")), b.ordem("BOVA11", P[0], stop=Decimal("50.00"))],
        # a Rodada do IR mensal do PRD backtest: ganha pouco, com um drawdown pequeno
        "media": b.ordens_ir(),
        # compra VALE3 (cai) e fica: a pior
        "ruim": [b.ordem("VALE3", P[0], stop=Decimal("30.00"))],
    }


@pytest.fixture(scope="module")
def rodadas(tmp_path_factory: pytest.TempPathFactory) -> dict[str, DadosRodada]:
    base: Config = b.gravar_base(tmp_path_factory.mktemp("dados"))
    runs = tmp_path_factory.mktemp("runs")
    lidas = {}
    for nome, ordens in _versoes().items():
        gravada = rodar_e_gravar(
            ordens, PedidoRodada("treino"), cfg_backtest_padrao(), runs=runs / nome, cfg_dados=base,
            calendario=b.CALENDARIO,
        )  # fmt: skip
        lidas[nome] = ler_rodada(gravada.diretorio)
    return lidas


def _como(m: Metricas, split: str) -> Metricas:
    return m.model_copy(update={"split": split})


def _val(rodadas: dict[str, DadosRodada], nome: str) -> Metricas:
    return _como(rodadas[nome].metricas, "validacao")


def test_excesso_gravado_reproduz_a_metrica_alvo_do_metricas_json(rodadas: dict[str, DadosRodada]):
    for dados in rodadas.values():
        excesso = s.excesso_diario(dados.patrimonio)
        assert len(excesso) == dados.metricas.pregoes - 1
        sr = statistics.fmean(excesso) / statistics.stdev(excesso) * PREGOES_POR_ANO**0.5
        assert sr == pytest.approx(dados.metricas.metrica_alvo.valor, rel=1e-9)


def test_criterio_de_candidata_sobre_rodadas_gravadas(rodadas: dict[str, DadosRodada]):
    boa, media, ruim = (_val(rodadas, n) for n in ("boa", "media", "ruim"))
    assert boa.metrica_alvo.valor > media.metrica_alvo.valor > ruim.metrica_alvo.valor  # type: ignore[operator]
    assert s.criterio_candidata(boa, media).aprovado
    assert s.criterio_candidata(media, ruim).aprovado
    reprovada = s.criterio_candidata(ruim, boa)
    assert not reprovada.aprovado and "ΔSharpe" in reprovada.motivos[0]
    mesma = s.criterio_candidata(media, media)
    assert not mesma.aprovado and mesma.delta_sharpe == 0.0


def test_criterio_de_promocao_sobre_rodadas_gravadas(rodadas: dict[str, DadosRodada]):
    boa, media, ruim = (_val(rodadas, n) for n in ("boa", "media", "ruim"))
    v = s.criterio_promocao(boa, ruim, media)  # a "anonimizada" pior não bloqueia
    assert v.aprovado and v.criterio == "promocao"
    assert v.contaminacao == pytest.approx(boa.metrica_alvo.valor - ruim.metrica_alvo.valor)  # type: ignore[operator]


def test_bootstrap_pareado_sobre_o_patrimonio_gravado(rodadas: dict[str, DadosRodada]):
    boa, ruim = s.excessos_pareados(rodadas["boa"].patrimonio, rodadas["ruim"].patrimonio)
    ic = s.bootstrap_pareado(boa, ruim, _CFG_BOOTSTRAP)
    esperado = rodadas["boa"].metricas.metrica_alvo.valor - rodadas["ruim"].metricas.metrica_alvo.valor  # type: ignore[operator]
    assert ic.delta_sharpe == pytest.approx(esperado, rel=1e-9)
    assert 0 < ic.inferior <= ic.delta_sharpe <= ic.superior
    assert s.bootstrap_pareado(boa, ruim, _CFG_BOOTSTRAP) == ic


def test_contador_e_sharpe_deflacionado_sobre_rodadas_gravadas(rodadas: dict[str, DadosRodada], tmp_path: Path):
    arquivo = tmp_path / "validacao" / "contador.json"
    contagem = None
    for i, nome in enumerate(("ruim", "media", "boa")):
        sr = s.sharpe_comparavel(_val(rodadas, nome))
        contagem = registrar_na_validacao(caminho=arquivo, carga_id="brinquedo", versao=f"v{i + 2:03d}", sharpe=sr)
    assert contagem is not None and contagem.tentativas == 3 and not contagem.alerta
    excesso = s.excesso_diario(rodadas["media"].patrimonio)
    sozinha = s.sharpe_deflacionado_da_rodada(excesso, contagem.model_copy(update={"sharpes": contagem.sharpes[1:2]}))
    deflacionada = s.sharpe_deflacionado_da_rodada(excesso, contagem)
    assert 0.0 <= deflacionada < sozinha <= 1.0


def test_alerta_do_teste_sobre_rodadas_gravadas(rodadas: dict[str, DadosRodada]):
    validacao = _val(rodadas, "boa")
    assert s.alerta_teste(_como(rodadas["ruim"].metricas, "teste"), validacao).alerta
    assert not s.alerta_teste(_como(rodadas["boa"].metricas, "teste"), validacao).alerta
