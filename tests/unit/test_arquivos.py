"""Utilidades de arquivo: gravação atômica (temporário + `os.replace`, texto e bytes), texto JSON canônico e trava
exclusiva (`flock`) com a sonda que não a cria."""

from __future__ import annotations

import json
import os
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from mercado.arquivos import gravar_atomico, gravar_atomico_bytes, texto_json, trava_exclusiva, trava_ocupada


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


def test_trava_exclusiva_recusa_segunda_abertura_e_solta_no_fim(tmp_path: Path) -> None:
    class Ocupada(RuntimeError):
        pass

    arquivo = tmp_path / "sub" / ".x.lock"
    with trava_exclusiva(arquivo, Ocupada):
        assert arquivo.exists()
        with pytest.raises(Ocupada), trava_exclusiva(arquivo, Ocupada):
            pass
        with trava_exclusiva(tmp_path / ".outra.lock", Ocupada):  # outro arquivo: independente
            pass
    with trava_exclusiva(arquivo, Ocupada):  # solta ao sair do bloco
        pass


def test_gravar_atomico_bytes_usa_o_temporario_com_pid_e_limpa_na_falha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    caminho = tmp_path / "sub" / "a.bin"
    assert gravar_atomico_bytes(caminho, b"\x00\x01") == caminho and caminho.read_bytes() == b"\x00\x01"
    vistos: list[str] = []
    original = os.replace

    def falhar(origem: str | os.PathLike[str], destino: str | os.PathLike[str]) -> None:
        vistos.append(Path(origem).name)
        raise OSError("disco cheio")

    monkeypatch.setattr(os, "replace", falhar)
    with pytest.raises(OSError, match="disco cheio"):
        gravar_atomico_bytes(caminho, b"novo")
    monkeypatch.setattr(os, "replace", original)
    assert vistos == [f"a.bin.{os.getpid()}.tmp"]
    assert caminho.read_bytes() == b"\x00\x01" and sorted(p.name for p in caminho.parent.iterdir()) == ["a.bin"]


def test_texto_json_canonico() -> None:
    texto = texto_json({"b": Decimal("1.50"), "a": date(2012, 1, 5), "ç": [1.5, None]})
    assert texto == '{\n  "b": "1.50",\n  "a": "2012-01-05",\n  "ç": [\n    1.5,\n    null\n  ]\n}\n'
    assert json.loads(texto)["a"] == "2012-01-05"
    with pytest.raises(ValueError, match="JSON"):
        texto_json({"x": float("nan")})
    with pytest.raises(TypeError, match="set"):
        texto_json({"x": {1}})


def test_trava_ocupada_sonda_sem_criar_nem_segurar(tmp_path: Path) -> None:
    trava = tmp_path / "x.lock"
    assert not trava_ocupada(trava) and not trava.exists()
    with trava_exclusiva(trava, RuntimeError):
        assert trava_ocupada(trava)
    assert not trava_ocupada(trava)
    with trava_exclusiva(trava, RuntimeError):  # a sonda soltou
        pass
