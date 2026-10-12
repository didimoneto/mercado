"""Teste de canários do Snapshot (propriedade, techspec "Integridade da Avaliação"): para uma Data de decisão D
aleatória, a base sintética recebe canários em tudo o que só é liberado depois de D (`base_sintetica.com_canarios`)
e o Snapshot de D (1) não contém nenhum canário nem data posterior a D fora das conhecidas em D (nos locais delas) e
(2) é byte a byte igual ao Snapshot da base limpa: nada liberado depois de D influencia o Snapshot. A base é a
sintética com a cadeia de opções ampla (`com_cadeia_ampla`), para que as séries de opções lançadas depois de D
(`CNRYD22`, líquida e perto do dinheiro) e as gregas liberadas depois de D sejam testadas contra o filtro da cadeia."""

from __future__ import annotations

import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import base_sintetica as s
from fixtures import mercado_brinquedo as b
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta
from mercado.backtest.ordens import Gatilhos
from mercado.config import Config
from mercado.pit.base_em import BaseEm
from mercado.snapshot.conhecidas import datas_conhecidas_em_d
from mercado.snapshot.conta import ContaView, conta_view
from mercado.snapshot.gerar import gerar_snapshot
from mercado.snapshot.vazamento import DatasFuturas, escanear


@pytest.fixture(scope="module")
def base_limpa(tmp_path_factory: pytest.TempPathFactory) -> Config:
    return s.gravar(tmp_path_factory.mktemp("limpa"), s.com_cadeia_ampla(s.quadros()))


def _conta(d: date, com_posicao: bool) -> ContaView:
    if not com_posicao:
        return ContaView.vazia(d, cfg_backtest_padrao())
    conta = Conta.nova(Decimal("100000"))
    conta.comprar(
        "PETR4", 200, Decimal("20.00"), Decimal("1.38"), classe="acao", id_tese="t-teste-livre",
        aberta_em=s.PREGOES[0], conviccao=2, gatilhos=Gatilhos(stop=Decimal("5.00")),
    )  # fmt: skip
    precos = {"PETR4": b.fechamento("PETR4", b.PREGOES.index(d))}
    return conta_view(conta, d, precos, cfg_backtest_padrao(), pregoes=s.PREGOES, teses={"t-teste-livre": "teste"})


def _arquivos(pasta: Path) -> dict[str, bytes]:
    return {p.relative_to(pasta).as_posix(): p.read_bytes() for p in sorted(pasta.rglob("*")) if p.is_file()}


@settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(d=st.sampled_from(b.PREGOES), com_posicao=st.booleans())
def test_nenhum_canario_no_snapshot(base_limpa: Config, d: date, com_posicao: bool) -> None:
    conta = _conta(d, com_posicao)
    with tempfile.TemporaryDirectory() as tmp:
        raiz = Path(tmp)
        cfg = s.gravar(raiz / "base", s.com_canarios(s.com_cadeia_ampla(s.quadros()), d))
        with BaseEm(d, cfg=cfg) as base:
            manifesto = gerar_snapshot(d, base, conta, "1", raiz / "canarios")
            conhecidas = datas_conhecidas_em_d(base, d)
        assert escanear(raiz / "canarios", d, canarios=s.CANARIOS, datas=DatasFuturas(tuple(conhecidas))) == []
        with BaseEm(d, cfg=base_limpa) as base:
            limpo = gerar_snapshot(d, base, conta, "1", raiz / "limpa")
        assert limpo.hash == manifesto.hash
        assert _arquivos(raiz / "canarios") == _arquivos(raiz / "limpa")


def test_canarios_existem_na_base_e_seriam_vistos_depois_de_d(tmp_path: Path) -> None:
    """Controle do teste de propriedade: os canários estão de fato na base e aparecem para quem lê depois de D."""
    d = date(2012, 2, 1)
    cfg = s.gravar(tmp_path / "base", s.com_canarios(s.quadros(), d))
    depois = s.PREGOES[s.PREGOES.index(d) + 1]
    with BaseEm(depois, cfg=cfg) as base:
        assert "CNRY3" in base.precos(["CNRY3"])["ticker"].to_list()
        assert base.eventos(desde=d).filter(base.eventos(desde=d)["assunto"].str.contains("CANARIO")).height == 1
        assert Decimal("987654.32") in base.proventos(["PETR4"])["valor"].to_list()
        assert base.sql("SELECT max(id_documento) AS m FROM empresas WHERE ticker = 'PETR4'")["m"][0] == 999
        opcoes = base.opcoes("PETR4")
        assert s.CANARIO_SERIE in opcoes.filter(opcoes["data"] == depois)["ticker"].to_list()
        assert 987654.32 in opcoes.filter(opcoes["ticker"] == s.CANARIO_SERIE)["iv"].to_list()
