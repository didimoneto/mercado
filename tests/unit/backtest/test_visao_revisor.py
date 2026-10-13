"""Visão do revisor por Split (ADR 0002): trades só do Treino, só agregados da Validação, nada do Teste."""

from __future__ import annotations

from pathlib import Path

import pytest

from mercado.backtest.relatorio.revisor import DIR_REVISOR, VISIBILIDADE, gravar_visao_revisor

ARTEFATOS = ("metricas.json", "trades.parquet", "execucoes.parquet", "eventos.parquet", "posicoes.parquet")


@pytest.fixture
def rodada(tmp_path: Path) -> Path:
    for nome in ARTEFATOS:
        (tmp_path / nome).write_text(f"conteúdo de {nome}", encoding="utf-8")
    return tmp_path


def _arquivos(diretorio: Path) -> set[str]:
    return {a.name for a in diretorio.iterdir()}


def test_treino_ve_trades_detalhados_e_metricas(rodada: Path):
    destino = gravar_visao_revisor(rodada, "treino")
    assert destino == rodada / DIR_REVISOR
    assert _arquivos(destino) == {"metricas.json", "trades.parquet"}
    assert (destino / "trades.parquet").read_text(encoding="utf-8") == "conteúdo de trades.parquet"


def test_validacao_ve_so_as_metricas_agregadas(rodada: Path):
    destino = gravar_visao_revisor(rodada, "validacao")
    assert destino is not None
    assert _arquivos(destino) == {"metricas.json"}  # nenhum trade, execução, evento ou posição


def test_teste_nao_tem_visao(rodada: Path):
    assert gravar_visao_revisor(rodada, "teste") is None
    assert not (rodada / DIR_REVISOR).exists()


def test_regravar_apaga_a_visao_anterior(rodada: Path):
    gravar_visao_revisor(rodada, "treino")
    gravar_visao_revisor(rodada, "validacao")
    assert _arquivos(rodada / DIR_REVISOR) == {"metricas.json"}
    gravar_visao_revisor(rodada, "teste")
    assert not (rodada / DIR_REVISOR).exists()


def test_split_desconhecido_e_recusado(rodada: Path):
    with pytest.raises(ValueError, match="Split desconhecido"):
        gravar_visao_revisor(rodada, "paper")  # type: ignore[arg-type]


def test_lista_de_permissoes_cobre_os_splits_de_rodada():
    from mercado.backtest.splits import NOMES_SPLIT

    assert set(VISIBILIDADE) == set(NOMES_SPLIT)
    assert "trades.parquet" not in VISIBILIDADE["validacao"].motor and VISIBILIDADE["teste"].motor == ()
