"""`mercado backtest rodar`: Rodada no brinquedo, Teste travado, base não apta e Ordens recusadas."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fixtures import mercado_brinquedo as b
from typer.testing import CliRunner

from mercado.backtest.ordens import escrever_ordens, linha_jsonl
from mercado.cli import AVISO_SIMULACAO, app
from mercado.config import RAIZ_PROJETO

runner = CliRunner()
BENCHMARK = RAIZ_PROJETO / "config" / "backtest_benchmark.yaml"


@pytest.fixture
def ordens_bh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))
    return escrever_ordens(tmp_path / "ordens.jsonl", [b.ordem("BOVA11", b.INICIO)])


def test_rodar_buy_and_hold_no_treino(tmp_path: Path, ordens_bh: Path):
    b.gravar_base(tmp_path / "dados")
    resultado = runner.invoke(
        app,
        [
            "backtest",
            "rodar",
            "--ordens",
            str(ordens_bh),
            "--split",
            "treino",
            "--config",
            str(BENCHMARK),
            "--runs",
            str(tmp_path / "runs"),
        ],
    )
    assert resultado.exit_code == 0, resultado.output
    assert "Rodada treino de 2012-01-02 a 2012-03-27 (config benchmark-1+padrao-3)" in resultado.stdout
    assert "patrimônio: 100000.00 -> 109668.49 (9.67%)" in resultado.stdout
    assert "1 execuções, 0 recusadas, 0 não executadas" in resultado.stdout
    assert AVISO_SIMULACAO in resultado.stdout
    (rodada,) = (tmp_path / "runs").iterdir()
    assert rodada.name.startswith("treino-")
    assert f"artefatos: {rodada}" in resultado.stdout
    assert "Sharpe sobre o CDI:" in resultado.stdout and "0 trades fechados" in resultado.stdout
    assert (rodada / "metricas.json").exists() and (rodada / "revisor" / "trades.parquet").exists()


def test_rodar_mostra_ordens_recusadas_com_motivo(tmp_path: Path, ordens_bh: Path):
    b.gravar_base(tmp_path / "dados")
    with ordens_bh.open("a", encoding="utf-8") as arquivo:
        arquivo.write('{"versao": 1, "instrumento": "venda_descoberta"}\n')
        arquivo.write(linha_jsonl(b.ordem("VALE3", b.PREGOES[45], stop=30)) + "\n")
    resultado = runner.invoke(
        app, ["backtest", "rodar", "--ordens", str(ordens_bh), "--split", "treino", "--runs", str(tmp_path / "runs")]
    )
    assert resultado.exit_code == 0, resultado.output
    assert "Ordem recusada (linha 2):" in resultado.stderr
    assert "Ordem de abertura sem stop" in resultado.stderr  # config padrão: BOVA11 sem stop
    assert "VALE3 fora do Universo" in resultado.stderr
    assert "0 execuções, 3 recusadas" in resultado.stdout
    (rodada,) = (tmp_path / "runs").iterdir()
    ordens = json.loads((rodada / "metricas.json").read_text(encoding="utf-8"))["ordens"]
    assert (ordens["recebidas"], ordens["recusadas"], ordens["invalidas_na_leitura"]) == (3, 3, 1)
    # O motor.log fecha a mesma conta do metricas.json (o resumo do motor só vê as Ordens entregues a ele).
    log = (rodada / "motor.log").read_text(encoding="utf-8")
    assert "Ordens da Rodada: 3 recebidas (2 entregues ao motor + 1 recusadas na leitura), 3 recusadas" in log


def test_teste_travado_sem_incluir_teste(tmp_path: Path, ordens_bh: Path):
    b.gravar_base(tmp_path / "dados")
    resultado = runner.invoke(app, ["backtest", "rodar", "--ordens", str(ordens_bh), "--split", "teste"])
    assert resultado.exit_code == 2
    assert "Rodada recusada" in resultado.stderr and "--incluir-teste" in resultado.stderr
    com_flag = runner.invoke(
        app, ["backtest", "rodar", "--ordens", str(ordens_bh), "--split", "teste", "--incluir-teste"]
    )
    assert com_flag.exit_code == 1  # pedido aceito; o brinquedo só não tem pregões de 2023–2025
    assert "não tem pregões no Split teste" in com_flag.stderr


def test_base_nao_apta_recusa_a_rodada(tmp_path: Path, ordens_bh: Path):
    b.gravar_base(tmp_path / "dados", apta=False)
    resultado = runner.invoke(app, ["backtest", "rodar", "--ordens", str(ordens_bh), "--split", "treino"])
    assert resultado.exit_code == 2
    assert "Rodada recusada: base não apta" in resultado.stderr


def test_split_desconhecido_e_config_invalida(tmp_path: Path, ordens_bh: Path):
    b.gravar_base(tmp_path / "dados")
    split = runner.invoke(app, ["backtest", "rodar", "--ordens", str(ordens_bh), "--split", "paper"])
    assert split.exit_code == 2 and "Split desconhecido" in split.stderr
    ruim = tmp_path / "ruim.yaml"
    ruim.write_text("versao: x\n", encoding="utf-8")
    config = runner.invoke(
        app, ["backtest", "rodar", "--ordens", str(ordens_bh), "--split", "treino", "--config", str(ruim)]
    )
    assert config.exit_code == 2 and "configuração do backtest inválida" in config.stderr


def test_ordens_ilegiveis(tmp_path: Path, ordens_bh: Path):
    resultado = runner.invoke(app, ["backtest", "rodar", "--ordens", str(tmp_path / "nao.jsonl"), "--split", "treino"])
    assert resultado.exit_code == 1 and "Ordens ilegíveis" in resultado.stderr
