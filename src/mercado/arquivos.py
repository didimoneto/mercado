"""Utilidades de arquivo compartilhadas pelos módulos do projeto."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path


def sha256_arquivo(caminho: Path) -> str:
    """sha256 (hex) do conteúdo de `caminho`."""
    with caminho.open("rb") as arquivo:
        return hashlib.file_digest(arquivo, "sha256").hexdigest()


def _valor_json(valor: object) -> object:
    if isinstance(valor, Decimal):
        return f"{valor:f}"
    if isinstance(valor, date):
        return valor.isoformat()
    raise TypeError(f"valor sem formato JSON: {type(valor).__name__}")


def texto_json(dados: object) -> str:
    """O texto JSON canônico dos arquivos do projeto: chaves na ordem dada, UTF-8 sem escapes, indentado com 2, sem
    NaN, `Decimal` em notação fixa (`f"{v:f}"`), datas em ISO e quebra de linha no fim. Determinístico (os hashes dos
    artefatos dependem dele); outro tipo fora do JSON é `TypeError`."""
    return json.dumps(dados, ensure_ascii=False, indent=2, allow_nan=False, default=_valor_json) + "\n"


def _gravar_atomico(caminho: Path, gravar: Callable[[Path], None]) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(f"{caminho.name}.{os.getpid()}.tmp")
    try:
        gravar(temporario)
        os.replace(temporario, caminho)
    except BaseException:
        temporario.unlink(missing_ok=True)
        raise
    return caminho


def gravar_atomico(caminho: Path, texto: str, *, newline: str | None = None) -> Path:
    """Grava `texto` em `caminho` de forma atômica (temporário ao lado + `os.replace`): quem lê vê o arquivo antigo
    ou o novo inteiro, nunca um truncado. O temporário leva o pid (`<nome>.<pid>.tmp`), então dois processos gravando
    o mesmo arquivo não pisam no temporário um do outro (vence o último `os.replace`). Cria a pasta se preciso; uma
    falha remove o temporário."""

    def gravar(temporario: Path) -> None:
        with temporario.open("w", encoding="utf-8", newline=newline) as arquivo:
            arquivo.write(texto)

    return _gravar_atomico(caminho, gravar)


def gravar_atomico_bytes(caminho: Path, dados: bytes) -> Path:
    """`gravar_atomico` para bytes (mesmo temporário com o pid, mesma limpeza)."""

    def gravar(temporario: Path) -> None:
        temporario.write_bytes(dados)

    return _gravar_atomico(caminho, gravar)


@contextmanager
def trava_exclusiva(arquivo: Path, ocupada: Callable[[], BaseException]) -> Iterator[None]:
    """`flock` exclusivo em `arquivo` (criado se preciso, com a pasta) durante o bloco, sem esperar: se outro processo
    (ou outra abertura do mesmo arquivo) já a tem, levanta `ocupada()`. O sistema solta a trava se o processo morre."""
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with arquivo.open("a") as aberto:
        try:
            fcntl.flock(aberto.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as erro:
            raise ocupada() from erro
        try:
            yield
        finally:
            fcntl.flock(aberto.fileno(), fcntl.LOCK_UN)


def trava_ocupada(arquivo: Path) -> bool:
    """Se alguém tem agora a `trava_exclusiva` de `arquivo`, sem criá-lo (arquivo ausente = ninguém) e sem pegar a
    trava exclusiva: uma sonda compartilhada (`LOCK_SH`) solta na hora. Durante a sonda (microssegundos), uma
    `trava_exclusiva` do mesmo arquivo pode sair ocupada."""
    try:
        descritor = os.open(arquivo, os.O_RDONLY)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(descritor, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    else:
        fcntl.flock(descritor, fcntl.LOCK_UN)
        return False
    finally:
        os.close(descritor)
