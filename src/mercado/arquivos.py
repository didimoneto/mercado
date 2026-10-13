"""Utilidades de arquivo compartilhadas pelos módulos do projeto."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path


def sha256_arquivo(caminho: Path) -> str:
    """sha256 (hex) do conteúdo de `caminho`."""
    with caminho.open("rb") as arquivo:
        return hashlib.file_digest(arquivo, "sha256").hexdigest()


def decimal_sem_zeros(valor: Decimal) -> Decimal:
    """O mesmo número sem os zeros à direita da escala e sem notação científica (`39.6400000000` → `39.64`,
    `1E+2` → `100`)."""
    return Decimal(format(valor.normalize(), "f"))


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


@contextmanager
def gravacao_atomica(destino: Path, *, copiar_atual: bool = False) -> Iterator[Path]:
    """Gravação atômica do diretório `destino`: dá um temporário ao lado dele (`.<nome>.gravando-*`; com
    `copiar_atual`, começando pela cópia do `destino` atual) que, sem erro, toma o lugar de `destino`
    (`trocar_diretorio`); com erro (qualquer um, inclusive interrupção), é apagado e `destino` fica como estava."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = Path(tempfile.mkdtemp(dir=destino.parent, prefix=f".{destino.name}.gravando-"))
    try:
        if copiar_atual and destino.exists():
            shutil.copytree(destino, temporario, dirs_exist_ok=True)
        yield temporario
    except BaseException:
        shutil.rmtree(temporario, ignore_errors=True)
        raise
    trocar_diretorio(temporario, destino)


def trocar_diretorio(temporario: Path, destino: Path) -> None:
    """Põe `temporario` no lugar de `destino` sem nunca deixar uma gravação pela metade em `destino`: a anterior é
    afastada, o temporário entra e só então a anterior é apagada. São dois `rename` seguidos: só no instante entre
    eles `destino` não existe. Se o temporário não entra, a anterior volta e o temporário é apagado."""
    antigo = diretorio_afastado(destino)
    if antigo.exists():
        # Sobra de uma troca interrompida entre os dois `rename` (o `destino` já está no lugar, ou será restaurado
        # abaixo). Numa Rodada, apagá-la não perde nada: o nome da Rodada é o hash das entradas (Split, Ordens,
        # configuração, regras, `carga_id`, commit e o hash das mudanças locais do código), então o `temporario` que
        # vai entrar agora tem o mesmo conteúdo que ela. Na Conta do Paper trading (`backtest.avanco`), o `temporario`
        # parte da cópia do `destino` atual.
        shutil.rmtree(antigo)
    try:
        if destino.exists():
            destino.rename(antigo)
        temporario.rename(destino)
    except BaseException:
        if antigo.exists() and not destino.exists():
            antigo.rename(destino)
        shutil.rmtree(temporario, ignore_errors=True)
        raise
    shutil.rmtree(antigo, ignore_errors=True)


def diretorio_afastado(destino: Path) -> Path:
    """Onde `trocar_diretorio` afasta o `destino` anterior durante a troca (`.antigo-<nome>`, ao lado)."""
    return destino.with_name(f".antigo-{destino.name}")


def recuperar_troca(destino: Path) -> None:
    """Desfaz uma troca interrompida entre os dois `rename` de `trocar_diretorio`: sem `destino` e com o anterior
    afastado (`diretorio_afastado`), o anterior volta. Renomeia: só com a gravação de `destino` excluída (quem chama
    garante que nenhuma troca está em curso, como a trava da Conta do Paper trading)."""
    antigo = diretorio_afastado(destino)
    if not destino.exists() and antigo.is_dir():
        antigo.rename(destino)
