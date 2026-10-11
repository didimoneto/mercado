"""Procedência do código da Rodada: commit + sha256 das mudanças locais (que entra no nome da Rodada)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from mercado.backtest.persistencia import procedencia_do_codigo

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="sem git")


def _git(raiz: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=raiz, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@t")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "fora.txt").write_text("fora\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "c")
    return tmp_path


def test_fora_do_git_nao_tem_procedencia(tmp_path: Path):
    assert procedencia_do_codigo(tmp_path) == (None, None)


def test_arvore_limpa_tem_commit_e_nenhum_diff(repo: Path):
    commit, diff = procedencia_do_codigo(repo)
    assert commit and len(commit) == 40 and diff is None


def test_mudancas_locais_diferentes_tem_hashes_diferentes(repo: Path):
    (repo / "src" / "a.py").write_text("x = 2\n", encoding="utf-8")
    commit, um = procedencia_do_codigo(repo)
    (repo / "src" / "a.py").write_text("x = 3\n", encoding="utf-8")
    commit2, outro = procedencia_do_codigo(repo)
    assert commit == commit2 and um and outro and um != outro
    assert procedencia_do_codigo(repo) == (commit2, outro)  # determinístico


def test_arquivo_nao_rastreado_conta_e_mudanca_fora_das_pastas_nao(repo: Path):
    (repo / "fora.txt").write_text("mudou\n", encoding="utf-8")
    assert procedencia_do_codigo(repo)[1] is None
    (repo / "src" / "novo.py").write_text("y = 1\n", encoding="utf-8")
    _, um = procedencia_do_codigo(repo)
    (repo / "src" / "novo.py").write_text("y = 2\n", encoding="utf-8")
    _, outro = procedencia_do_codigo(repo)
    assert um and outro and um != outro
