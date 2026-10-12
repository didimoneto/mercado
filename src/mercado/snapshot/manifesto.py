"""O `manifesto.json` do Snapshot e a gravação atômica da pasta.

`montar_manifesto` descreve o conteúdo (sha256, bytes e tokens aproximados por arquivo, o hash do conjunto) com D,
o schema e as listas de ativos. Nada da carga (id, data da carga, último pregão da base) entra, nem data posterior a
D: só D e o conteúdo (as datas conhecidas em D que o scanner aceita vêm de `snapshot.conhecidas`, nunca daqui).
`gravar` grava a pasta inteira de uma vez (temporário ao lado + `os.replace`); `ler_manifesto` lê o de um Snapshot
gravado.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from mercado.snapshot.formato import tokens_aprox

ARQUIVO_MANIFESTO = "manifesto.json"


class ArquivoManifesto(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    sha256: str
    bytes: int
    tokens_aprox: int


class Manifesto(BaseModel):
    """O `manifesto.json` do Snapshot (sem nada da carga: só D e o conteúdo)."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    schema_snapshot: str
    d: date | None
    """D (nulo no modo anonimizado: nenhuma data absoluta no Snapshot)."""
    modo: Literal["nomeado", "anonimizado"]
    universo: tuple[str, ...]
    objetos_opcoes: tuple[str, ...]
    ativos: tuple[str, ...]
    arquivos: dict[str, ArquivoManifesto]
    hash: str

    @model_validator(mode="after")
    def _d_do_modo(self) -> Self:
        """D existe só no nomeado: no anonimizado, nenhuma data absoluta."""
        if (self.d is None) != (self.modo == "anonimizado"):
            raise ValueError(f"manifesto {self.modo} com d={self.d}: D é nulo se e só se o modo é anonimizado")
        return self


def _sha256(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


def montar_manifesto(
    *,
    schema: str,
    d: date | None,
    modo: Literal["nomeado", "anonimizado"] = "nomeado",
    universo: tuple[str, ...],
    objetos_opcoes: tuple[str, ...],
    ativos: tuple[str, ...],
    arquivos: Mapping[str, str],
) -> Manifesto:
    """O manifesto de `arquivos` (caminho relativo → texto, em ordem); o hash do conjunto é o sha256 das linhas
    `caminho\\0sha256`."""
    entradas = {}
    for caminho, texto in arquivos.items():
        conteudo = texto.encode("utf-8")
        entradas[caminho] = ArquivoManifesto(
            sha256=_sha256(conteudo), bytes=len(conteudo), tokens_aprox=tokens_aprox(texto)
        )
    resumo_hash = "".join(f"{caminho}\0{e.sha256}\n" for caminho, e in entradas.items())
    return Manifesto(
        schema_snapshot=schema,
        d=d,
        modo=modo,
        universo=universo,
        objetos_opcoes=objetos_opcoes,
        ativos=ativos,
        arquivos=entradas,
        hash=_sha256(resumo_hash.encode("utf-8")),
    )


def gravar(destino: Path, arquivos: Mapping[str, str], manifesto: Manifesto) -> None:
    """Grava `arquivos` e o manifesto em `destino` (inexistente ou vazia) de uma vez: tudo vai para uma pasta
    temporária ao lado e só então troca de lugar; um erro no meio não deixa nada."""
    conteudos = {caminho: texto.encode("utf-8") for caminho, texto in arquivos.items()}
    conteudos[ARQUIVO_MANIFESTO] = (manifesto.model_dump_json(indent=2) + "\n").encode("utf-8")
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_name(f".{destino.name}.{os.getpid()}.tmp")
    shutil.rmtree(temporario, ignore_errors=True)
    try:
        for caminho, conteudo in conteudos.items():
            alvo = temporario / caminho
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_bytes(conteudo)
        if destino.exists():
            destino.rmdir()  # vazia (conferido por quem chama)
        os.replace(temporario, destino)
    except BaseException:
        shutil.rmtree(temporario, ignore_errors=True)
        raise


def ler_manifesto(pasta: Path) -> Manifesto:
    """O `manifesto.json` de um Snapshot gravado."""
    return Manifesto.model_validate_json((pasta / ARQUIVO_MANIFESTO).read_text(encoding="utf-8"))
