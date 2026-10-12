"""Workspace da Decisão (`mercado.analista.workspace`): conteúdo exato, hardlinks da cópia em cache do Vault (somente
leitura), sem o `.origem.json`, e as recusas."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pytest

from mercado.analista.workspace import (
    ARQUIVO_LEIA_ME,
    CONTEUDO,
    LEIA_ME,
    WorkspaceInvalido,
    conferir_workspace,
    criar_workspace,
)
from mercado.vault.materializar import ARQUIVO_ORIGEM, materializar

VAULT_TEMPORAL = Path(__file__).resolve().parents[2] / "fixtures" / "vault_temporal"
D = date(2015, 6, 10)


@pytest.fixture
def copia(tmp_path: Path) -> Path:
    return materializar(VAULT_TEMPORAL, D, destino=tmp_path / "cache", calendario=None)


def _arquivos(raiz: Path) -> set[str]:
    return {p.relative_to(raiz).as_posix() for p in raiz.rglob("*") if p.is_file()}


def test_conteudo_exato_e_hardlinks(tmp_path: Path, copia: Path) -> None:
    ws = criar_workspace(tmp_path / "ws", copia)
    assert {p.name for p in ws.raiz.iterdir()} == CONTEUDO == {"snapshot", "vault", "LEIA-ME.md"}
    assert list(ws.snapshot.iterdir()) == []
    assert ws.leia_me.read_text(encoding="utf-8") == LEIA_ME
    assert _arquivos(ws.vault) == _arquivos(copia) - {ARQUIVO_ORIGEM}
    assert _arquivos(ws.vault)  # a cópia em D tem notas
    for relativo in _arquivos(ws.vault):
        linkado, original = ws.vault / relativo, copia / relativo
        assert linkado.stat().st_ino == original.stat().st_ino  # hardlink, não cópia
        assert linkado.stat().st_nlink >= 2
        assert not os.access(linkado, os.W_OK)  # somente leitura (vale para o cache: mesmo inode)
    conferir_workspace(ws)


def test_dois_workspaces_compartilham_a_copia(tmp_path: Path, copia: Path) -> None:
    a = criar_workspace(tmp_path / "a", copia)
    b = criar_workspace(tmp_path / "b", copia)
    relativo = sorted(_arquivos(a.vault))[0]
    assert (a.vault / relativo).stat().st_ino == (b.vault / relativo).stat().st_ino == (copia / relativo).stat().st_ino


def test_leia_me_sem_data_nem_ticker() -> None:
    import re

    assert not re.search(r"\d{4}|\b[A-Z]{4}\d{1,2}\b", LEIA_ME.replace("<TICKER>", "").replace("<OBJETO>", ""))


def test_destino_nao_vazio_e_recusado(tmp_path: Path, copia: Path) -> None:
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "x").write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError):
        criar_workspace(tmp_path / "ws", copia)


def test_destino_vazio_e_aceito(tmp_path: Path, copia: Path) -> None:
    (tmp_path / "ws").mkdir()
    conferir_workspace(criar_workspace(tmp_path / "ws", copia))


def test_copia_inexistente_e_recusada(tmp_path: Path) -> None:
    with pytest.raises(WorkspaceInvalido):
        criar_workspace(tmp_path / "ws", tmp_path / "nao-existe")


def test_link_simbolico_na_copia_e_recusado(tmp_path: Path, copia: Path) -> None:
    (copia / "atalho.md").symlink_to("/etc/passwd")
    with pytest.raises(WorkspaceInvalido, match="link simbólico"):
        criar_workspace(tmp_path / "ws", copia)


@pytest.mark.parametrize("caso", ["extra", "falta", "link"])
def test_conferir_recusa_conteudo_inesperado(tmp_path: Path, copia: Path, caso: str) -> None:
    ws = criar_workspace(tmp_path / "ws", copia)
    if caso == "extra":
        (ws.raiz / "notas.txt").write_text("x", encoding="utf-8")
    elif caso == "falta":
        (ws.raiz / ARQUIVO_LEIA_ME).unlink()
    else:
        ws.snapshot.rmdir()
        ws.snapshot.symlink_to(tmp_path)
    with pytest.raises(WorkspaceInvalido):
        conferir_workspace(ws)
