"""`mercado analista snapshot`: Snapshot isolado na base sintética, scanner, base não apta, Conta persistida (com as
Teses), Vault obrigatório (ou `--sem-vault` explícito) e erros."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import base_sintetica as s
from fixtures import mercado_brinquedo as b
from typer.testing import CliRunner

from mercado.backtest.avanco import avancar_conta, criar_conta
from mercado.backtest.config import cfg_backtest_padrao
from mercado.cli import app
from mercado.config import carregar_config

runner = CliRunner()
D = date(2012, 3, 1)
VAULT_TEMPORAL = Path(__file__).resolve().parents[2] / "fixtures" / "vault_temporal"


@pytest.fixture
def dados(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))
    return tmp_path / "dados"


def _snapshot(*args: str) -> object:
    return runner.invoke(app, ["analista", "snapshot", *args])


def test_snapshot_limpo(dados: Path, tmp_path: Path):
    s.gravar(dados)
    r = _snapshot("--em", D.isoformat(), "--destino", str(tmp_path / "snap"), "--vault", str(VAULT_TEMPORAL))
    assert r.exit_code == 0, r.output
    assert f"{tmp_path / 'snap'} (resumo ~" in r.stdout and "scanner limpo" in r.stdout
    assert (tmp_path / "snap" / "resumo.md").exists() and (tmp_path / "snap" / "manifesto.json").exists()


def test_vazamento_sai_com_1_e_lista_as_ocorrencias(dados: Path, tmp_path: Path):
    s.gravar(dados)
    vault = tmp_path / "vault"
    (vault / "casos").mkdir(parents=True)
    # uma nota oculta (sem frontmatter válido) chamada como um ticker do Universo: o scanner a acha no Snapshot
    (vault / "casos" / "PETR4.md").write_text("rascunho\n", encoding="utf-8")
    r = _snapshot("--em", D.isoformat(), "--destino", str(tmp_path / "snap"), "--vault", str(vault))
    assert r.exit_code == 1, r.output
    assert "VAZAMENTO no Snapshot de 2012-03-01" in r.output
    assert "resumo.md" in r.output and "nota_oculta: PETR4" in r.output


def test_base_nao_apta(dados: Path, tmp_path: Path):
    s.gravar(dados, apta=False)
    r = _snapshot("--em", D.isoformat(), "--destino", str(tmp_path / "a"), "--vault", str(VAULT_TEMPORAL))
    assert r.exit_code == 2 and "--permitir-nao-apta" in r.output
    r = _snapshot(
        "--em", D.isoformat(), "--destino", str(tmp_path / "b"), "--vault", str(VAULT_TEMPORAL), "--permitir-nao-apta"
    )
    assert r.exit_code == 0, r.output
    assert "aviso: base não apta" in r.output


@pytest.mark.parametrize("caso", ["sabado", "destino_cheio"])
def test_uso_invalido(dados: Path, tmp_path: Path, caso: str):
    s.gravar(dados)
    destino = tmp_path / "snap"
    em = D.isoformat()
    if caso == "sabado":
        em = "2012-03-03"
    else:
        destino.mkdir()
        (destino / "x").write_text("x", encoding="utf-8")
    r = _snapshot("--em", em, "--destino", str(destino), "--vault", str(VAULT_TEMPORAL))
    assert r.exit_code == 2, r.output


def test_conta_persistida_no_fechamento_de_d(dados: Path, tmp_path: Path):
    s.gravar(dados)
    conta = tmp_path / "conta"
    cfg_dados = carregar_config()
    p = b.PREGOES
    criar_conta(conta, cfg_backtest_padrao(), p[0])
    avancar_conta(conta, None, cfg_dados=cfg_dados, calendario=b.CALENDARIO)
    tese = "Petróleo em alta e resultado forte; invalida abaixo de 19."
    ordem = b.ordem("PETR4", p[0], stop=Decimal("19.00"), alvo=Decimal("23.00"), id_tese="t-petr-cli", tese=tese)
    avancar_conta(conta, [ordem], cfg_dados=cfg_dados, calendario=b.CALENDARIO)
    avancar_conta(conta, None, cfg_dados=cfg_dados, calendario=b.CALENDARIO)  # executa em p[1]
    r = _snapshot(
        "--em", p[1].isoformat(), "--destino", str(tmp_path / "snap"), "--conta", str(conta), "--vault",
        str(VAULT_TEMPORAL),
    )  # fmt: skip
    assert r.exit_code == 0, r.output
    carteira = (tmp_path / "snap" / "carteira.md").read_text(encoding="utf-8")
    assert "### t-petr-cli" in carteira and "| Stop | 19.00 |" in carteira and "| Alvo | 23.00 |" in carteira
    assert f"Tese: {tese}" in carteira  # o texto vem do ordens.jsonl da Conta
    resumo = (tmp_path / "snap" / "resumo.md").read_text(encoding="utf-8")
    assert "| t-petr-cli | acao | PETR4 |" in resumo and "Petróleo em alta e resultado forte" in resumo
    r = _snapshot(
        "--em", p[2].isoformat(), "--destino", str(tmp_path / "outro"), "--conta", str(conta), "--vault",
        str(VAULT_TEMPORAL),
    )  # fmt: skip
    assert r.exit_code == 2 and "fechamento de 2012-01-03" in r.output


def test_conta_com_ordem_invalida_e_erro_sem_gerar_nada(dados: Path, tmp_path: Path):
    s.gravar(dados)
    conta = tmp_path / "conta"
    cfg_dados = carregar_config()
    criar_conta(conta, cfg_backtest_padrao(), b.PREGOES[0])
    avancar_conta(conta, None, cfg_dados=cfg_dados, calendario=b.CALENDARIO)
    with (conta / "ordens.jsonl").open("a", encoding="utf-8") as arquivo:
        arquivo.write("{corrompida\n")
    r = _snapshot(
        "--em", b.PREGOES[0].isoformat(), "--destino", str(tmp_path / "snap"), "--conta", str(conta), "--vault",
        str(VAULT_TEMPORAL),
    )  # fmt: skip
    assert r.exit_code == 1, r.output
    assert "Ordens inválidas no ordens.jsonl (linha 1:" in r.output
    assert not (tmp_path / "snap").exists()


def test_vault_inexistente_e_erro_sem_gerar_nada(dados: Path, tmp_path: Path):
    s.gravar(dados)
    r = _snapshot("--em", D.isoformat(), "--destino", str(tmp_path / "snap"), "--vault", str(tmp_path / "nao-ha"))
    assert r.exit_code == 1, r.output
    assert "não é uma pasta" in r.output and "--sem-vault" in r.output
    assert not (tmp_path / "snap").exists()


def test_vault_ilegivel_e_erro(dados: Path, tmp_path: Path):
    s.gravar(dados)
    vault = tmp_path / "vault"
    for pasta in ("casos", "licoes"):
        (vault / pasta).mkdir(parents=True)
        (vault / pasta / "mesmo-nome.md").write_text("rascunho\n", encoding="utf-8")
    r = _snapshot("--em", D.isoformat(), "--destino", str(tmp_path / "snap"), "--vault", str(vault))
    assert r.exit_code == 1, r.output
    assert "mesmo-nome" in r.output and "scanner limpo" not in r.output
    assert not (tmp_path / "snap").exists()


def test_sem_vault_explicito(dados: Path, tmp_path: Path):
    s.gravar(dados)
    r = _snapshot(
        "--em", D.isoformat(), "--destino", str(tmp_path / "snap"), "--vault", str(tmp_path / "nao-ha"), "--sem-vault"
    )
    assert r.exit_code == 0, r.output
    assert "scanner sem notas ocultas" in r.stdout and "scanner limpo" not in r.stdout


def test_snapshot_anonimizado_com_o_mapa_ao_lado(dados: Path, tmp_path: Path):
    s.gravar(dados)
    destino = tmp_path / "anon"
    r = _snapshot(
        "--em", D.isoformat(), "--destino", str(destino), "--vault", str(VAULT_TEMPORAL), "--anonimizado",
        "--semente", "7",
    )  # fmt: skip
    assert r.exit_code == 0, r.output
    mapa = tmp_path / "anon.anonimizacao.json"
    assert "anonimizado (semente 7)" in r.stdout and str(mapa) in r.stdout and mapa.exists()
    assert not list(destino.rglob("*anonimizacao*"))  # o mapa nunca fica dentro do Snapshot
    resumo = (destino / "resumo.md").read_text(encoding="utf-8")
    assert "# Snapshot de P0" in resumo and "PETR4" not in resumo and D.isoformat() not in resumo
    assert "PETR4" in mapa.read_text(encoding="utf-8")


def test_semente_sem_anonimizado_e_uso_invalido(dados: Path, tmp_path: Path):
    s.gravar(dados)
    r = _snapshot("--em", D.isoformat(), "--destino", str(tmp_path / "x"), "--sem-vault", "--semente", "7")
    assert r.exit_code == 2 and "--semente só vale com --anonimizado" in r.output
    assert not (tmp_path / "x").exists()
