"""Ponta a ponta da qualidade (8.5/8.6): mini-base de fixtures -> `mercado dados qualidade` -> relatório e
`data/estado.json` -> `BaseEm` respeitando o estado. Códigos de saída: 0 apta, 2 não apta, 1 erro."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest
from fakes import base_qualidade as bq
from typer.testing import CliRunner

from mercado import cli
from mercado.config import Config, carregar_config
from mercado.fontes import yahoo_conferencia
from mercado.pit.base_em import BaseEm, BaseNaoApta
from mercado.qualidade import execucao
from mercado.qualidade.estado import ler_estado

runner = CliRunner()
FALTANDO = date(2025, 7, 15)


@pytest.fixture
def base(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Config:
    """A mini-base limpa em `MERCADO_DATA`, com um bruto no disco e o Yahoo falso que concorda com ela."""
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path))
    cfg = bq.gravar(tmp_path, bq.tabelas_limpas())
    (cfg.raw_dir / "cotahist").mkdir(parents=True)
    (cfg.raw_dir / "cotahist" / "COTAHIST_A2025.ZIP").write_bytes(b"conteudo")
    monkeypatch.setattr(yahoo_conferencia, "obter_yahoo", bq.yahoo_igual(cfg))
    return cfg


def _relatorio(cfg: Config) -> str:
    estado = ler_estado(cfg)
    assert estado is not None
    return (cfg.qualidade_dir / f"{estado.carga_id}.md").read_text(encoding="utf-8")


def test_base_limpa_fica_apta_e_base_em_abre(base: Config) -> None:
    r = runner.invoke(cli.app, ["dados", "qualidade"])
    assert r.exit_code == 0, r.output
    estado = ler_estado(base)
    assert estado is not None and estado.apta and estado.ultimo_pregao == bq.ULTIMO_PREGAO
    assert "base apta (último pregão 2025-12-30)" in r.output
    relatorio = _relatorio(base)
    assert "- Base apta: **sim**" in relatorio and "## Problemas críticos (0)\n\nNenhum." in relatorio
    assert "Conferência com o Yahoo: aprovada: 150 de 150 pontos (100,0%)" in relatorio
    assert "| pregoes | teste | – | 250 | 250 |" in relatorio  # a DFP de 2024 abre a coluna de 2024
    brutos = (base.qualidade_dir / f"{estado.carga_id}-brutos.csv").read_text().splitlines()
    assert brutos[0].startswith("fonte,caminho,sha256") and len(brutos) == 1  # manifesto ainda vazio
    assert (base.logs_dir / f"{estado.carga_id}.log").is_file()
    with BaseEm(bq.ULTIMO_PREGAO, cfg=carregar_config(data_dir=base.data_dir)) as consulta:
        assert consulta.sql("SELECT count(*) AS n FROM pregoes")["n"][0] == 250


def test_pregao_faltando_deixa_nao_apta_e_base_em_recusa(base: Config) -> None:
    assert runner.invoke(cli.app, ["dados", "qualidade"]).exit_code == 0
    tabelas = bq.tabelas_limpas()
    bq.gravar(base.data_dir, {"pregoes": tabelas["pregoes"].filter(pl.col("data") != FALTANDO)})
    r = runner.invoke(cli.app, ["dados", "qualidade"])
    assert r.exit_code == 2, r.output
    assert "[critico] pregoes_faltantes" in r.output and "base NÃO apta" in r.output
    estado = json.loads(base.estado_path.read_text())
    assert estado["apta"] is False
    relatorio = _relatorio(base)
    assert "## Problemas críticos (1)" in relatorio and "`pregoes_faltantes` em `teste/pregoes`" in relatorio
    assert "| 2025 | 249 |" in relatorio
    with pytest.raises(BaseNaoApta, match="não apta desde a carga"):
        BaseEm(bq.ULTIMO_PREGAO, cfg=base)
    # corrigida a base, a próxima carga limpa volta a deixá-la apta
    bq.gravar(base.data_dir, {"pregoes": tabelas["pregoes"]})
    assert runner.invoke(cli.app, ["dados", "qualidade"]).exit_code == 0
    BaseEm(bq.ULTIMO_PREGAO, cfg=base).fechar()


def test_sem_conferencia_nao_chama_o_yahoo(base: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    def proibido(*_: object) -> pl.DataFrame:
        raise AssertionError("não devia chamar o Yahoo")

    monkeypatch.setattr(yahoo_conferencia, "obter_yahoo", proibido)
    r = runner.invoke(cli.app, ["dados", "qualidade", "--no-conferir-yahoo"])
    assert r.exit_code == 0, r.output
    assert "Conferência com o Yahoo: não executada" in _relatorio(base)


def test_base_sem_pregoes_nao_fica_apta(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path))
    r = runner.invoke(cli.app, ["dados", "qualidade", "--no-conferir-yahoo"])
    assert r.exit_code == 2, r.output
    estado = ler_estado(carregar_config(data_dir=tmp_path))
    assert estado is not None and not estado.apta and estado.ultimo_pregao is None


def test_erro_sai_com_1_sem_gravar_estado(base: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    def quebra(*_: object, **__: object) -> None:
        raise OSError("disco cheio")

    monkeypatch.setattr(cli, "gravar_qualidade", quebra)
    r = runner.invoke(cli.app, ["dados", "qualidade"])
    assert r.exit_code == 1 and "erro: disco cheio" in r.output
    assert not base.estado_path.exists()


def test_falha_ao_gravar_o_relatorio_mantem_o_estado_anterior(base: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    """Falha dentro de `gravar_qualidade` (não um mock dela): o estado da carga anterior fica, sem temporários."""
    assert runner.invoke(cli.app, ["dados", "qualidade"]).exit_code == 0
    anterior = base.estado_path.read_text(encoding="utf-8")
    relatorios = set(base.qualidade_dir.iterdir())

    def quebra(*_: object, **__: object) -> str:
        raise ValueError("relatório quebrado")

    monkeypatch.setattr(execucao, "relatorio_markdown", quebra)
    r = runner.invoke(cli.app, ["dados", "qualidade"])
    assert r.exit_code == 1 and "erro: relatório quebrado" in r.output
    assert base.estado_path.read_text(encoding="utf-8") == anterior
    novos = set(base.qualidade_dir.iterdir()) - relatorios
    assert [c.name for c in novos if c.suffix == ".md" or c.name.endswith(".tmp")] == []
    assert not list(base.data_dir.glob("*.tmp"))
