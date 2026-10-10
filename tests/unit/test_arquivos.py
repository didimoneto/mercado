"""Utilidades de arquivo: gravação atômica (temporário + `os.replace`)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from mercado.arquivos import gravar_atomico


def test_gravar_atomico_cria_a_pasta_e_substitui_o_arquivo(tmp_path: Path) -> None:
    caminho = tmp_path / "sub" / "a.txt"
    assert gravar_atomico(caminho, "um\n") == caminho
    gravar_atomico(caminho, "dois\n")
    assert caminho.read_text(encoding="utf-8") == "dois\n"
    assert sorted(p.name for p in caminho.parent.iterdir()) == ["a.txt"]


def test_gravar_atomico_preserva_crlf_com_newline_vazio(tmp_path: Path) -> None:
    caminho = tmp_path / "a.csv"
    gravar_atomico(caminho, "x,y\r\n", newline="")
    assert caminho.read_bytes() == b"x,y\r\n"


def test_falha_no_replace_mantem_o_antigo_e_remove_o_temporario(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    caminho = tmp_path / "a.txt"
    gravar_atomico(caminho, "antigo")

    def quebra(*_: object) -> None:
        raise OSError("disco cheio")

    monkeypatch.setattr(os, "replace", quebra)
    with pytest.raises(OSError, match="disco cheio"):
        gravar_atomico(caminho, "novo")
    assert caminho.read_text(encoding="utf-8") == "antigo"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.txt"]


def test_temporario_leva_o_pid_para_processos_nao_pisarem_um_no_outro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    caminho = tmp_path / "estado.json"
    vistos: list[str] = []
    replace = os.replace

    def espia(origem: Path, destino: Path) -> None:
        vistos.append(Path(origem).name)
        replace(origem, destino)

    monkeypatch.setattr(os, "replace", espia)
    gravar_atomico(caminho, "{}")
    assert vistos == [f"estado.json.{os.getpid()}.tmp"]
