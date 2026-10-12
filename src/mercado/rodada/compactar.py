"""Snapshot compactado da Decisão (`decisoes/<D>/snapshot.tar.zst`, techspec "Modelos de Dados"): o `ws/snapshot/` que o
analista leu, num tar determinístico comprimido com zstandard.

Determinismo (o mesmo Snapshot dá os mesmos bytes, como o `manifesto.json` dá o mesmo hash): entradas em ordem de
caminho, só arquivos regulares (sob `snapshot/`), mtime 0, dono 0/0 sem nome, modo 0644, formato ustar e nível fixo do
zstd. Um link simbólico ou qualquer outra coisa que não seja arquivo ou pasta no Snapshot é recusado (o gerador só
escreve arquivos). `extrair` abre o arquivo como não confiável (filtro `data` do `tarfile`: nada fora do destino,
sem links nem dispositivos) para reabrir um Snapshot gravado (revisor, depuração).
"""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

import zstandard

from mercado.arquivos import gravar_atomico_bytes

NIVEL_ZSTD = 19
RAIZ_NO_TAR = "snapshot"


def _entrada(nome: str, tamanho: int) -> tarfile.TarInfo:
    info = tarfile.TarInfo(nome)
    info.size = tamanho
    info.mtime = 0
    info.mode = 0o644
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def tar_deterministico(pasta: Path, raiz: str = RAIZ_NO_TAR) -> bytes:
    """O tar (sem compressão) dos arquivos de `pasta`, sob `raiz/` (ver o módulo)."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for caminho in sorted(pasta.rglob("*"), key=lambda p: p.relative_to(pasta).as_posix()):
            if caminho.is_symlink() or not (caminho.is_file() or caminho.is_dir()):
                raise ValueError(f"o Snapshot só pode ter arquivos e pastas: {caminho}")
            if caminho.is_dir():
                continue
            dados = caminho.read_bytes()
            nome = f"{raiz}/{caminho.relative_to(pasta).as_posix()}"
            tar.addfile(_entrada(nome, len(dados)), io.BytesIO(dados))
    return buffer.getvalue()


def compactar(pasta: Path, destino: Path) -> Path:
    """Grava `destino` (`.tar.zst`) com os arquivos de `pasta` sob `snapshot/` (`arquivos.gravar_atomico_bytes`)."""
    return gravar_atomico_bytes(destino, zstandard.ZstdCompressor(level=NIVEL_ZSTD).compress(tar_deterministico(pasta)))


def extrair(arquivo: Path, destino: Path) -> Path:
    """Extrai o `.tar.zst` em `destino` (criado; filtro `data`) e devolve `destino/snapshot`."""
    dados = zstandard.ZstdDecompressor().decompress(arquivo.read_bytes())
    destino.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(dados), mode="r:") as tar:
        tar.extractall(destino, filter="data")
    return destino / RAIZ_NO_TAR
