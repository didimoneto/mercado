"""Utilidades de arquivo compartilhadas pelos módulos do projeto."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path


def sha256_arquivo(caminho: Path) -> str:
    """sha256 (hex) do conteúdo de `caminho`."""
    with caminho.open("rb") as arquivo:
        return hashlib.file_digest(arquivo, "sha256").hexdigest()


def gravar_atomico(caminho: Path, texto: str, *, newline: str | None = None) -> Path:
    """Grava `texto` em `caminho` de forma atômica (temporário ao lado + `os.replace`): quem lê vê o arquivo antigo
    ou o novo inteiro, nunca um truncado. O temporário leva o pid (`<nome>.<pid>.tmp`), então dois processos gravando
    o mesmo arquivo não pisam no temporário um do outro (vence o último `os.replace`). Cria a pasta se preciso; uma
    falha remove o temporário."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(f"{caminho.name}.{os.getpid()}.tmp")
    try:
        with temporario.open("w", encoding="utf-8", newline=newline) as arquivo:
            arquivo.write(texto)
        os.replace(temporario, caminho)
    except BaseException:
        temporario.unlink(missing_ok=True)
        raise
    return caminho
