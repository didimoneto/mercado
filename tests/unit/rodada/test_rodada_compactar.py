"""Snapshot compactado (`mercado.rodada.compactar`): determinístico (mesmo conteúdo → mesmos bytes, sem depender de
mtime/dono), ida e volta e recusa de link simbólico."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from mercado.rodada.compactar import compactar, extrair


def _snapshot(pasta: Path) -> Path:
    (pasta / "ativos").mkdir(parents=True)
    (pasta / "resumo.md").write_text("# Resumo\n", encoding="utf-8")
    (pasta / "ativos" / "PETR4.md").write_text("# PETR4\n", encoding="utf-8")
    (pasta / "manifesto.json").write_text("{}\n", encoding="utf-8")
    return pasta


def test_mesmo_conteudo_mesmos_bytes_e_ida_e_volta(tmp_path: Path) -> None:
    a = _snapshot(tmp_path / "a")
    b = _snapshot(tmp_path / "b")
    os.utime(b / "resumo.md", (1, 1))
    os.chmod(b / "manifesto.json", 0o600)
    arq_a = compactar(a, tmp_path / "a.tar.zst")
    arq_b = compactar(b, tmp_path / "b.tar.zst")
    assert arq_a.read_bytes() == arq_b.read_bytes()
    volta = extrair(arq_a, tmp_path / "volta")
    assert sorted(p.relative_to(volta).as_posix() for p in volta.rglob("*") if p.is_file()) == [
        "ativos/PETR4.md", "manifesto.json", "resumo.md"
    ]  # fmt: skip
    assert (volta / "ativos" / "PETR4.md").read_text(encoding="utf-8") == "# PETR4\n"


def test_conteudo_diferente_bytes_diferentes(tmp_path: Path) -> None:
    a = _snapshot(tmp_path / "a")
    antes = compactar(a, tmp_path / "x.tar.zst").read_bytes()
    (a / "resumo.md").write_text("# Resumo 2\n", encoding="utf-8")
    assert compactar(a, tmp_path / "x.tar.zst").read_bytes() != antes


def test_link_simbolico_e_recusado(tmp_path: Path) -> None:
    a = _snapshot(tmp_path / "a")
    (a / "atalho.md").symlink_to(tmp_path / "fora.md")
    with pytest.raises(ValueError, match="arquivos e pastas"):
        compactar(a, tmp_path / "a.tar.zst")
    assert not (tmp_path / "a.tar.zst").exists()
