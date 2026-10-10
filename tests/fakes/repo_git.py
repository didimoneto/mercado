"""Repositório git temporário para os testes do Lote de curadoria (guarda de escrita, `aprovar`, ponta a ponta).

O repositório imita o do projeto: a raiz tem `knowledge/` dentro (o Vault não é a raiz do repositório), o
staging `knowledge/_lotes/*` é ignorado pelo git, como no `.gitignore` do projeto. Identidade e assinatura ficam
na configuração local do repositório, para o teste não depender da configuração global de quem roda.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from mercado.config import VAULT_PADRAO

GITIGNORE = (
    "knowledge/_lotes/*\n!knowledge/_lotes/.gitkeep\nknowledge/.obsidian/workspace*\nknowledge/.obsidian/plugins/\n"
)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def iniciar_repo(repo: Path) -> Path:
    """`git init` + configuração local + commit inicial de tudo o que já está em `repo`. Devolve `repo/knowledge`."""
    (repo / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    staging = repo / "knowledge" / "_lotes"
    staging.mkdir(parents=True, exist_ok=True)
    (staging / ".gitkeep").touch()
    git(repo, "init", "-q")
    for chave, valor in (
        ("user.name", "Teste"),
        ("user.email", "teste@example.com"),
        ("commit.gpgsign", "false"),
        ("core.hooksPath", "/dev/null"),
    ):
        git(repo, "config", chave, valor)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "inicial")
    return repo / "knowledge"


def escrever(raiz: Path, relativo: str, texto: str) -> Path:
    caminho = raiz / relativo
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto, encoding="utf-8")
    return caminho


def _ignorar_no_vault(pasta: str, nomes: list[str]) -> set[str]:
    """Filtro do `copytree` do Vault real: o que o `.gitignore` do projeto ignora (staging, estado do Obsidian)."""
    if Path(pasta).name == "_lotes":
        return {n for n in nomes if n != ".gitkeep"}
    if Path(pasta).name == ".obsidian":
        return {n for n in nomes if n.startswith("workspace") or n == "plugins"}
    return set()


def copiar_vault_real(repo: Path) -> Path:
    """Cópia do Vault real (`knowledge/` do projeto) em `repo/knowledge`, com um `README.md` na raiz, e
    `iniciar_repo`. Devolve `repo/knowledge` — o Vault dentro da raiz do repositório, como no projeto."""
    escrever(repo, "README.md", "cópia de teste do projeto\n")
    shutil.copytree(VAULT_PADRAO, repo / "knowledge", ignore=_ignorar_no_vault)
    return iniciar_repo(repo)
