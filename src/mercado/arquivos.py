"""Utilidades de arquivo compartilhadas pelos módulos do projeto."""

from __future__ import annotations

import hashlib
from pathlib import Path


def sha256_arquivo(caminho: Path) -> str:
    """sha256 (hex) do conteúdo de `caminho`."""
    with caminho.open("rb") as arquivo:
        return hashlib.file_digest(arquivo, "sha256").hexdigest()
