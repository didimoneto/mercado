"""Snapshot anonimizado (`snapshot.gerar.gerar_snapshot_anonimizado`), propriedade da Tarefa 6.5: para uma Data de
decisão D aleatória, com uma Conta que tem ação e estrutura de opções abertas (ids de Tese com data e ticker, pernas
com séries reais, Teses que citam ticker e data), o Snapshot anonimizado não contém nenhum ticker real (de qualquer
tabela da base, inclusive séries e canários), nenhuma denominação real e nenhuma data absoluta. Os proibidos são
levantados da base inteira, independentemente do mapa de D. Também: determinismo (mesma semente → mesmos bytes), o
mapa fica fora da pasta e o nomeado não muda."""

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
from mercado.backtest.estruturas import Estrutura, Perna
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import SerieOpcao
from mercado.config import Config
from mercado.pit.base_em import BaseEm
from mercado.snapshot.anonimizar import Anonimizador
from mercado.snapshot.conta import ContaView, conta_view
from mercado.snapshot.gerar import gerar_snapshot, gerar_snapshot_anonimizado
from mercado.snapshot.manifesto import ler_manifesto
from mercado.snapshot.vazamento import ProibidosAnonimizado, escanear

DEC = Decimal
CALL = SerieOpcao("PETRC22", date(2012, 3, 19), "PETR4", "call", "americana", DEC("22"))


def _conta(d: date) -> ContaView:
    conta = Conta.nova(DEC("100000"))
    conta.comprar(
        "PETR4", 200, DEC("20.00"), DEC("1.38"), classe="acao", id_tese=f"{b.PREGOES[0]}-1-PETR4",
        aberta_em=b.PREGOES[0], conviccao=2, gatilhos=Gatilhos(stop=DEC("5.00"), alvo=DEC("40.00")),
    )  # fmt: skip
    conta.estruturas[f"{b.PREGOES[0]}-2-PETR4"] = Estrutura(
        id_tese=f"{b.PREGOES[0]}-2-PETR4", instrumento="call", objeto="PETR4", pernas=(Perna(CALL, 1, DEC("0.50")),),
        quantidade=100, aberta_em=b.PREGOES[0], conviccao=3,
        gatilhos=Gatilhos(stop=DEC("0.10"), referencia_gatilho="premio"),
    )  # fmt: skip
    precos = {"PETR4": b.fechamento("PETR4", b.PREGOES.index(d)), CALL.chave: DEC("0.73")}
    teses = {
        f"{b.PREGOES[0]}-1-PETR4": f"PETR4 (PETR) com petróleo em alta desde {b.PREGOES[0]}; 4T11 forte",
        f"{b.PREGOES[0]}-2-PETR4": "call PETRC22 até março de 2012",
    }
    return conta_view(conta, d, precos, cfg_backtest_padrao(), pregoes=s.PREGOES, teses=teses)


def _proibidos_da_base(cfg: Config) -> ProibidosAnonimizado:
    """Todo ticker e toda denominação da base inteira (lida no último pregão), sem passar pelo mapa de D."""
    tickers: set[str] = set()
    nomes: set[str] = set()
    with BaseEm(s.FIM, cfg=cfg) as base:
        for tabela in ("precos", "opcoes", "empresas", "universo", "proventos"):
            tickers |= set(base.sql(f"SELECT DISTINCT ticker FROM {tabela}")["ticker"].drop_nulls().to_list())
        for tabela in ("empresas", "eventos"):
            nomes |= set(base.sql(f"SELECT DISTINCT denominacao FROM {tabela}")["denominacao"].drop_nulls().to_list())
    return ProibidosAnonimizado(frozenset(tickers), frozenset(nomes))


def _arquivos(pasta: Path) -> dict[str, bytes]:
    return {p.relative_to(pasta).as_posix(): p.read_bytes() for p in sorted(pasta.rglob("*")) if p.is_file()}


@pytest.fixture(scope="module")
def base_limpa(tmp_path_factory: pytest.TempPathFactory) -> Config:
    return s.gravar(tmp_path_factory.mktemp("limpa"), s.com_cadeia_ampla(s.quadros()))


@settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(d=st.sampled_from(b.PREGOES), semente=st.integers(min_value=0, max_value=2**31 - 1))
def test_snapshot_anonimizado_sem_ticker_nome_ou_data_real(d: date, semente: int) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        raiz = Path(tmp)
        cfg = s.gravar(raiz / "base", s.com_canarios(s.com_cadeia_ampla(s.quadros()), d))
        proibidos = _proibidos_da_base(cfg)
        canario = {"CNRY3"} if d < s.FIM else set()  # em D = FIM, o canário negocia depois do fim da base
        assert {"PETR4", "PETRC22", "BOVA11"} | canario <= proibidos.tickers and "PETR" in proibidos.nomes
        with BaseEm(d, cfg=cfg) as base:
            anon = Anonimizador.da_base(base, semente, s.PREGOES[0])
            manifesto, mapa = gerar_snapshot_anonimizado(d, base, _conta(d), "1", raiz / "snap", anon)
        ocorrencias = escanear(raiz / "snap", d, datas=proibidos, canarios=s.CANARIOS)
        assert ocorrencias == [], ocorrencias[:5]
        textos = "\n".join(c.decode("utf-8") for c in _arquivos(raiz / "snap").values())
        for ticker in proibidos.tickers:
            assert ticker not in textos  # nem como pedaço de palavra
        for pregao in (*s.PREGOES, d):
            assert pregao.isoformat() not in textos  # (anos soltos: regra `data_absoluta` do scanner acima)
        assert manifesto.modo == "anonimizado" and manifesto.d is None
        assert set(manifesto.ativos) == set(mapa.ativos.values())
        assert all(p.name != "anonimizacao.json" for p in (raiz / "snap").rglob("*"))


def test_deterministico_e_mapa_fora_da_pasta(base_limpa: Config, tmp_path: Path) -> None:
    d = s.D_CADEIA
    with BaseEm(d, cfg=base_limpa) as base:
        anon = Anonimizador.da_base(base, 99, s.PREGOES[0])
        m1, mapa1 = gerar_snapshot_anonimizado(d, base, _conta(d), "1", tmp_path / "a", anon)
        m2, mapa2 = gerar_snapshot_anonimizado(
            d, base, _conta(d), "1", tmp_path / "b", Anonimizador.da_base(base, 99, s.PREGOES[0])
        )
        outra, _ = gerar_snapshot_anonimizado(
            d, base, _conta(d), "1", tmp_path / "c", Anonimizador.da_base(base, 100, s.PREGOES[0])
        )
        nomeado = gerar_snapshot(d, base, _conta(d), "1", tmp_path / "nomeado")
    assert m1.hash == m2.hash and _arquivos(tmp_path / "a") == _arquivos(tmp_path / "b")
    assert mapa1 == mapa2 and outra.hash != m1.hash
    assert ler_manifesto(tmp_path / "a") == m1
    assert nomeado.modo == "nomeado" and nomeado.d == d and "PETR4" in nomeado.ativos
    resumo = (tmp_path / "a" / "resumo.md").read_text(encoding="utf-8")
    assert resumo.startswith("# Snapshot de P0\n") and "Data de decisão (D): P0, no fechamento do pregão." in resumo
    petr = mapa1.ativos["PETR4"]
    ativo = (tmp_path / "a" / "ativos" / f"{petr}.md").read_text(encoding="utf-8")
    assert f"objeto de opções ({mapa1.objetos['PETR4']})" in ativo and "na carteira" in ativo
    assert "Porte:" in ativo and "Valor de mercado" not in ativo and "Vol. rel." in ativo
    carteira = (tmp_path / "a" / "carteira.md").read_text(encoding="utf-8")
    assert "| Quantidade | oculta |" in carteira and mapa1.series["PETRC22"] in carteira


def test_controle_o_nomeado_seria_acusado(base_limpa: Config, tmp_path: Path) -> None:
    """Controle da propriedade: o Snapshot nomeado da mesma D, com a mesma Conta, tem tickers, denominações e datas
    que o scanner do anonimizado (com os proibidos da base) acusa."""
    d = s.D_CADEIA
    with BaseEm(d, cfg=base_limpa) as base:
        gerar_snapshot(d, base, _conta(d), "1", tmp_path / "nomeado")
    regras = {o.regra for o in escanear(tmp_path / "nomeado", d, datas=_proibidos_da_base(base_limpa))}
    assert regras == {"ticker_real", "nome_real", "data_absoluta"}
