"""`mercado analista versao nova|listar|congelar` num repositório git temporário (nunca no do projeto)."""

from __future__ import annotations

import shutil
from pathlib import Path

from fakes.repo_git import git, iniciar_repo
from fixtures.prompt_analista import prompt_secionado
from typer.testing import CliRunner

from mercado.cli import app

runner = CliRunner()
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURES / "vault" / "limpo", repo / "knowledge")
    iniciar_repo(repo)
    return repo


def test_nova_listar_congelar(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    versoes = str(repo / "versoes")
    prompt = tmp_path / "p.md"
    prompt.write_text(prompt_secionado("Analista."), encoding="utf-8")
    r = runner.invoke(app, ["analista", "versao", "nova", "--prompt", str(prompt), "--esforco", "high",
                            "--versoes", versoes])  # fmt: skip
    assert r.exit_code == 0, r.output
    assert r.stdout.startswith("v001 ") and "esforço high" in r.stdout
    r = runner.invoke(app, ["analista", "versao", "nova", "--de", "v001", "--modelo", "opus", "--versoes", versoes])
    assert r.exit_code == 0 and r.stdout.startswith("v002 ")
    r = runner.invoke(app, ["analista", "versao", "listar", "--versoes", versoes])
    assert r.exit_code == 0
    assert r.stdout.splitlines() == [
        "v001  rascunho  modelo=sonnet esforço=high",
        "v002  rascunho  modelo=opus esforço=high",
    ]
    r = runner.invoke(app, ["analista", "versao", "congelar", "v001", "--versoes", versoes, "--vault",
                            str(repo / "knowledge")])  # fmt: skip
    assert r.exit_code == 0, r.output
    assert "tag analista-v001" in r.stdout
    assert git(repo, "tag").split() == ["analista-v001"]
    r = runner.invoke(app, ["analista", "versao", "listar", "--versoes", versoes])
    assert r.stdout.splitlines()[0].startswith("v001  congelada (")
    r = runner.invoke(app, ["analista", "versao", "congelar", "v001", "--versoes", versoes, "--vault",
                            str(repo / "knowledge")])  # fmt: skip
    assert r.exit_code == 2 and "já está congelada" in r.output


def test_congelar_com_vault_sujo_sai_com_1(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    versoes = str(repo / "versoes")
    prompt = tmp_path / "p.md"
    prompt.write_text(prompt_secionado("Analista."), encoding="utf-8")
    assert (
        runner.invoke(app, ["analista", "versao", "nova", "--prompt", str(prompt), "--versoes", versoes]).exit_code == 0
    )
    nota = next((repo / "knowledge").rglob("*.md"))
    nota.write_text(nota.read_text(encoding="utf-8") + "\nlinha sem commit\n", encoding="utf-8")
    r = runner.invoke(app, ["analista", "versao", "congelar", "v001", "--versoes", versoes, "--vault",
                            str(repo / "knowledge")])  # fmt: skip
    assert r.exit_code == 1 and "sem commit" in r.output


def test_nova_sem_prompt_e_uso_invalido(tmp_path: Path) -> None:
    r = runner.invoke(app, ["analista", "versao", "nova", "--versoes", str(tmp_path / "v")])
    assert r.exit_code == 2 and "--prompt" in r.output
    r = runner.invoke(app, ["analista", "versao", "nova", "--prompt", "x.md", "--esforco", "nada",
                            "--versoes", str(tmp_path / "v")])  # fmt: skip
    assert r.exit_code == 2


def test_listar_com_versao_ilegivel_sai_com_1(tmp_path: Path) -> None:
    (tmp_path / "v" / "v001").mkdir(parents=True)
    r = runner.invoke(app, ["analista", "versao", "listar", "--versoes", str(tmp_path / "v")])
    assert r.exit_code == 1 and "v001  ILEGÍVEL" in r.stdout
