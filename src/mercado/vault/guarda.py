"""Guarda de escrita dos agentes do Vault e operações git do Lote de curadoria (techspec, "Pontos de Integração").

O curador roda com `--restricted`, cwd no staging do Lote e `--add-dir knowledge` (para ler o Vault aprovado). As
pastas de `--add-dir` também são graváveis (Tarefa 4.0), então o "somente leitura" do Vault é garantido aqui:

1. `exigir_arvore_limpa`: antes de um Lote (e do `aprovar`), `git status --porcelain` do repositório inteiro não
   pode ter nada fora de `knowledge/_lotes/` — toda alteração que aparecer depois é do agente.
2. `fotografar` antes de cada chamada de agente e `conferir_e_reverter` depois: qualquer arquivo do Vault criado,
   alterado ou apagado fora do staging do Lote é desfeito (conteúdo restaurado byte a byte, arquivos e pastas novos
   apagados) e a chamada é acusada. Fora do Vault, o que aparece no `git status` é desfeito pelo git (arquivo
   versionado volta ao `HEAD`, arquivo novo é apagado).

A fotografia do Vault cobre também o que o git não vê: arquivos ignorados (ex.: `.obsidian/plugins/`, onde uma
injeção poderia plantar código que o Obsidian executa) e os outros Lotes em revisão em `_lotes/` (ignorados pelo
git). Só `.obsidian/workspace*` (estado de janelas que o Obsidian regrava sozinho enquanto está aberto) fica de
fora. Fora do Vault, arquivos ignorados pelo git (`data/`, `runs/`) não são conferidos: sob `--restricted`, o
agente não alcança pastas fora do cwd e das pastas de `--add-dir`.

O núcleo sem git (`fotografar_pasta`/`reverter_pasta`) também guarda a cópia do Vault que o respondedor da
avaliação lê (`mercado.vault.avaliacao`).
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from mercado.vault.nota import PASTA_STAGING

_OBSIDIAN = ".obsidian"


class ErroGit(RuntimeError):
    """Um comando git falhou (repositório ausente, commit recusado...)."""


class ArvoreSuja(RuntimeError):
    """Há alterações no repositório fora de `knowledge/_lotes/`: um Lote não pode começar (nem ser aprovado)."""

    def __init__(self, caminhos: Sequence[str]) -> None:
        self.caminhos = list(caminhos)
        lista = ", ".join(self.caminhos[:10]) + (" ..." if len(self.caminhos) > 10 else "")
        super().__init__(
            f"árvore git com alterações fora de _lotes/ ({len(self.caminhos)}): {lista}; faça commit ou descarte antes"
        )


class GuardaViolada(RuntimeError):
    """Um agente escreveu fora do staging do Lote; `alteracoes` (caminhos relativos ao repositório) foram desfeitas."""

    def __init__(self, alteracoes: Sequence[str]) -> None:
        self.alteracoes = list(alteracoes)
        super().__init__("escrita fora do staging do Lote (desfeita): " + ", ".join(self.alteracoes))


def git(repo: Path, *args: str) -> str:
    """Roda `git -C repo args...` e devolve o stdout; código ≠ 0 vira `ErroGit` com o stderr."""
    try:
        feito = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    except OSError as erro:
        raise ErroGit(f"git indisponível: {erro}") from erro
    if feito.returncode != 0:
        raise ErroGit(f"git {' '.join(args[:2])} falhou ({feito.returncode}): {feito.stderr.strip()}")
    return feito.stdout


def raiz_do_repositorio(caminho: Path) -> Path:
    """Raiz do repositório git que contém `caminho` (o Vault fica dentro do repositório do projeto)."""
    return Path(git(caminho, "rev-parse", "--show-toplevel").strip()).resolve()


@dataclass(frozen=True)
class EntradaStatus:
    """Uma linha do `git status --porcelain=v1`: `codigo` (XY) e caminho relativo à raiz do repositório."""

    codigo: str
    caminho: str

    @property
    def versionado(self) -> bool:
        return self.codigo != "??"


def status(repo: Path) -> list[EntradaStatus]:
    """`git status --porcelain=v1 -z --untracked-files=all` (renomeações viram duas entradas: destino e origem)."""
    bruto = git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    partes = bruto.split("\0")
    entradas: list[EntradaStatus] = []
    i = 0
    while i < len(partes):
        item = partes[i]
        i += 1
        if not item:
            continue
        codigo, caminho = item[:2], item[3:]
        entradas.append(EntradaStatus(codigo, caminho))
        if codigo[0] in "RC" and i < len(partes):  # `R  novo\0velho\0`
            entradas.append(EntradaStatus(codigo, partes[i]))
            i += 1
    return entradas


def relativo_ao_repo(repo: Path, caminho: Path) -> str:
    """`caminho` (resolvido) relativo à raiz `repo`, em POSIX: a forma dos caminhos do `git status`."""
    return caminho.resolve().relative_to(repo).as_posix()


def dentro_de(caminho: str, prefixo: str) -> bool:
    """`caminho` (POSIX, relativo ao repositório) é `prefixo` ou está sob ele."""
    return caminho == prefixo or caminho.startswith(prefixo.rstrip("/") + "/")


def exigir_arvore_limpa(vault: Path) -> Path:
    """Levanta `ArvoreSuja` se o repositório do Vault tem alterações fora de `<vault>/_lotes/`; devolve a raiz."""
    repo = raiz_do_repositorio(vault)
    staging = relativo_ao_repo(repo, vault / PASTA_STAGING)
    sujos = [e.caminho for e in status(repo) if not dentro_de(e.caminho, staging)]
    if sujos:
        raise ArvoreSuja(sujos)
    return repo


@dataclass(frozen=True)
class FotoPasta:
    """Conteúdo de uma pasta num instante: arquivos (bytes; links simbólicos como `b"->alvo"`) e subpastas, por
    caminho relativo à raiz, sem o que `excluir` descarta (o mesmo filtro vale ao reverter)."""

    raiz: Path
    arquivos: dict[str, bytes]
    pastas: frozenset[str]
    excluir: Callable[[str], bool]


def _nada(_relativo: str) -> bool:
    return False


def fotografar_pasta(raiz: Path, excluir: Callable[[str], bool] = _nada) -> FotoPasta:
    """Fotografa `raiz` (sem seguir links). `excluir(relativo)` descarta um arquivo ou uma pasta inteira."""
    raiz = raiz.resolve()
    arquivos: dict[str, bytes] = {}
    pastas: set[str] = set()
    for atual, subpastas, nomes in os.walk(raiz):
        base = Path(atual)
        for sub in list(subpastas):
            caminho = base / sub
            relativo = caminho.relative_to(raiz).as_posix()
            if excluir(relativo):
                subpastas.remove(sub)
            elif caminho.is_symlink():  # os.walk não segue links de pasta: registrar como arquivo
                subpastas.remove(sub)
                nomes.append(sub)
            else:
                pastas.add(relativo)
        for nome in nomes:
            caminho = base / nome
            relativo = caminho.relative_to(raiz).as_posix()
            if excluir(relativo):
                continue
            if caminho.is_symlink():
                arquivos[relativo] = b"->" + os.fsencode(os.readlink(caminho))
            elif caminho.is_file():
                arquivos[relativo] = caminho.read_bytes()
    return FotoPasta(raiz, arquivos, frozenset(pastas), excluir)


def _apagar_pasta(pasta: Path) -> None:
    for atual, subpastas, nomes in os.walk(pasta, topdown=False):
        for nome in nomes:
            (Path(atual) / nome).unlink()
        for sub in subpastas:
            alvo = Path(atual) / sub
            alvo.unlink() if alvo.is_symlink() else alvo.rmdir()
    pasta.rmdir()


def _remover(caminho: Path) -> None:
    """Apaga o arquivo, link ou pasta em `caminho` (nada se não existe)."""
    if caminho.is_symlink() or caminho.is_file():
        caminho.unlink()
    elif caminho.is_dir():
        _apagar_pasta(caminho)


def _restaurar(caminho: Path, conteudo: bytes) -> None:
    _remover(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if conteudo.startswith(b"->"):
        os.symlink(os.fsdecode(conteudo[2:]), caminho)
    else:
        caminho.write_bytes(conteudo)


def reverter_pasta(foto: FotoPasta) -> list[str]:
    """Desfaz tudo o que mudou na pasta desde `foto` e devolve os caminhos alterados (pastas com `/` no fim).

    Ordem: apaga os arquivos novos, depois as pastas novas (as mais fundas primeiro), restaura byte a byte os
    arquivos alterados ou apagados (links voltam como links) e recria as pastas apagadas. Assim um arquivo trocado
    por uma pasta (ou o contrário) volta ao que era."""
    depois = fotografar_pasta(foto.raiz, foto.excluir)
    arquivos = sorted(
        r for r in foto.arquivos.keys() | depois.arquivos.keys() if foto.arquivos.get(r) != depois.arquivos.get(r)
    )
    novas = sorted(depois.pastas - foto.pastas, key=lambda r: r.count("/"), reverse=True)
    apagadas = sorted(foto.pastas - depois.pastas)
    for relativo in arquivos:
        if relativo not in foto.arquivos:
            _remover(foto.raiz / relativo)
    for relativo in novas:
        _remover(foto.raiz / relativo)
    for relativo in arquivos:
        if relativo in foto.arquivos:
            _restaurar(foto.raiz / relativo, foto.arquivos[relativo])
    for relativo in apagadas:
        (foto.raiz / relativo).mkdir(parents=True, exist_ok=True)
    return arquivos + [f"{r}/" for r in sorted(novas + apagadas)]


@dataclass(frozen=True)
class Fotografia:
    """Estado do Vault (fora do staging do Lote) e do `git status` antes de uma chamada de agente."""

    repo: Path
    vault: FotoPasta
    status: frozenset[EntradaStatus]


def _ignorado(relativo: str) -> bool:
    partes = relativo.split("/")
    return len(partes) == 2 and partes[0] == _OBSIDIAN and partes[1].startswith("workspace")


def fotografar(vault: Path, staging: Path) -> Fotografia:
    """Fotografa o Vault (fora de `staging`) e o `git status` do repositório antes de rodar um agente."""
    vault = vault.resolve()
    repo = raiz_do_repositorio(vault)
    no_staging = staging.resolve().relative_to(vault).as_posix()

    def excluir(relativo: str) -> bool:
        return dentro_de(relativo, no_staging) or _ignorado(relativo)

    return Fotografia(repo, fotografar_pasta(vault, excluir), frozenset(status(repo)))


def _no_head(repo: Path, caminho: str) -> bool:
    try:
        git(repo, "cat-file", "-e", f"HEAD:{caminho}")
    except ErroGit:
        return False
    return True


def _reverter_fora_do_vault(foto: Fotografia) -> list[str]:
    vault = relativo_ao_repo(foto.repo, foto.vault.raiz)
    novas = [e for e in status(foto.repo) if e not in foto.status and not dentro_de(e.caminho, vault)]
    for entrada in novas:
        caminho = foto.repo / entrada.caminho
        if entrada.versionado and _no_head(foto.repo, entrada.caminho):
            git(foto.repo, "restore", "--source=HEAD", "--staged", "--worktree", "--", entrada.caminho)
        elif entrada.versionado:  # acrescentado ao índice (ou destino de renomeação): não existe no HEAD
            git(foto.repo, "rm", "-q", "-f", "--cached", "--", entrada.caminho)
            if caminho.is_symlink() or caminho.is_file():
                caminho.unlink()
        elif caminho.is_symlink() or caminho.is_file():
            caminho.unlink()
        elif caminho.is_dir():
            _apagar_pasta(caminho)
    return [e.caminho for e in novas]


def conferir_e_reverter(foto: Fotografia) -> None:
    """Desfaz toda escrita fora do staging desde `foto` e levanta `GuardaViolada` com a lista do que foi desfeito."""
    prefixo = relativo_ao_repo(foto.repo, foto.vault.raiz)
    alteradas = [f"{prefixo}/{r}" for r in reverter_pasta(foto.vault)]
    alteradas += _reverter_fora_do_vault(foto)
    if alteradas:
        raise GuardaViolada(alteradas)


def commitar(repo: Path, caminhos: Sequence[Path], mensagem: str) -> str:
    """`git add` + `git commit` só de `caminhos` (o resto do índice fica de fora); devolve o hash do commit."""
    relativos = [relativo_ao_repo(repo, c) if c.is_absolute() else c.as_posix() for c in caminhos]
    git(repo, "add", "-A", "--", *relativos)
    try:
        git(repo, "commit", "-q", "-m", mensagem, "--", *relativos)
    except ErroGit:
        git(repo, "restore", "--staged", "--", *relativos)
        raise
    return git(repo, "rev-parse", "HEAD").strip()
