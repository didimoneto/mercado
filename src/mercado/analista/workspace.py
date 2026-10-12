"""Workspace de uma Decisão (`ws/`, techspec "Integridade da Avaliação"): a única pasta que o analista enxerga (cwd do
`claude -p --restricted` com Read, Glob e Grep).

`ws/` tem exatamente três entradas:

- `snapshot/`: o Snapshot de D (gerado por quem chama em `Workspace.snapshot`, que nasce vazio);
- `vault/`: a cópia filtrada do Vault em D (`vault.materializar`), em **hardlinks** dos arquivos da cópia em cache (o
  mesmo conteúdo para todas as Decisões com o mesmo conjunto visível, sem copiar bytes). O `.origem.json` da cópia
  (registro do cache: hash, commit, D) fica de fora: não é conteúdo do Vault;
- `LEIA-ME.md`: onde começar (texto fixo, sem data nem nome de ativo: vale nos dois modos).

Os arquivos linkados ficam somente leitura (o modo é do inode, então vale também para o cache): uma escrita pelo
`ws/vault/` corromperia a cópia em cache de todas as Decisões que a usam. A guarda de escrita da chamada
(`analista.chamar`) confere o `ws/` inteiro antes e depois de cada tentativa e, se o `ws/vault/` mudou, invalida a
cópia em cache (`Workspace.copia_vault`, gravada por `criar_workspace`).
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from mercado.vault.materializar import ARQUIVO_ORIGEM

PASTA_SNAPSHOT = "snapshot"
PASTA_VAULT = "vault"
ARQUIVO_LEIA_ME = "LEIA-ME.md"
CONTEUDO = frozenset({PASTA_SNAPSHOT, PASTA_VAULT, ARQUIVO_LEIA_ME})
_SOMENTE_LEITURA = ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)

LEIA_ME = """# Workspace da Decisão

Simulação educacional: nada aqui é recomendação de investimento.

- Comece por `snapshot/resumo.md`: mercado, macro, Universo ranqueado, Eventos, vencimentos de opções e a carteira
  atual, como eram na Data de decisão.
- Detalhes sob demanda em `snapshot/`: `ativos/<TICKER>.md` (preços, indicadores, fundamentos, proventos),
  `opcoes/<OBJETO>.md` (cadeia líquida, vol implícita, gregas), `macro.md`, `carteira.md` e `eventos.md`.
- `vault/` é a base de conhecimento como vista na Data de decisão (conceitos, setores, regras, casos, lições). Use
  Grep e Glob para achar as notas úteis e cite as que consultou em `notas_vault`.

Tudo é somente leitura. Responda com a Decisão no formato pedido.
"""


class WorkspaceInvalido(RuntimeError):
    """O `ws/` não tem exatamente `snapshot/`, `vault/` e `LEIA-ME.md`."""


@dataclass(frozen=True)
class Workspace:
    raiz: Path
    copia_vault: Path
    """A cópia em cache (`materializar`) cujos arquivos `vault/` linka; a chamada a invalida se o `ws/vault/` muda."""

    @property
    def snapshot(self) -> Path:
        return self.raiz / PASTA_SNAPSHOT

    @property
    def vault(self) -> Path:
        return self.raiz / PASTA_VAULT

    @property
    def leia_me(self) -> Path:
        return self.raiz / ARQUIVO_LEIA_ME


def _linkar_vault(copia: Path, destino: Path) -> None:
    for atual, pastas, arquivos in os.walk(copia):
        base = Path(atual)
        relativo = base.relative_to(copia)
        (destino / relativo).mkdir(exist_ok=True)
        pastas.sort()
        for nome in sorted(arquivos):
            if relativo == Path() and nome == ARQUIVO_ORIGEM:
                continue
            origem = base / nome
            if origem.is_symlink():
                raise WorkspaceInvalido(f"link simbólico na cópia do Vault: {origem}")
            modo = origem.stat().st_mode
            if modo & ~_SOMENTE_LEITURA:
                origem.chmod(stat.S_IMODE(modo) & _SOMENTE_LEITURA)
            try:
                os.link(origem, destino / relativo / nome)
            except OSError as erro:
                raise WorkspaceInvalido(
                    f"não foi possível criar o hardlink de {origem} no workspace ({erro}); a cópia do Vault e o "
                    "workspace precisam estar no mesmo sistema de arquivos"
                ) from erro


def criar_workspace(raiz: Path, copia_vault: Path) -> Workspace:
    """Cria `raiz` (inexistente ou vazia) com `snapshot/` vazio, `vault/` (hardlinks de `copia_vault`, a pasta
    devolvida por `materializar`) e `LEIA-ME.md`. O Snapshot é gerado depois em `Workspace.snapshot`."""
    if raiz.exists() and (not raiz.is_dir() or any(raiz.iterdir())):
        raise FileExistsError(f"workspace {raiz} já existe e não está vazio")
    if not copia_vault.is_dir():
        raise WorkspaceInvalido(f"cópia do Vault {copia_vault} não é uma pasta")
    ws = Workspace(raiz, copia_vault.resolve())
    raiz.mkdir(parents=True, exist_ok=True)
    ws.snapshot.mkdir()
    ws.vault.mkdir()
    _linkar_vault(copia_vault, ws.vault)
    ws.leia_me.write_text(LEIA_ME, encoding="utf-8")
    return ws


def conferir_workspace(ws: Workspace) -> None:
    """Levanta `WorkspaceInvalido` se o `ws/` tem algo além de `snapshot/`, `vault/` e `LEIA-ME.md` (ou falta algum),
    ou se alguma das três entradas é link simbólico."""
    nomes = {p.name for p in ws.raiz.iterdir()} if ws.raiz.is_dir() else set()
    if nomes != CONTEUDO:
        extras, faltam = sorted(nomes - CONTEUDO), sorted(CONTEUDO - nomes)
        raise WorkspaceInvalido(f"workspace {ws.raiz} com conteúdo inesperado (a mais: {extras}; faltam: {faltam})")
    if any((ws.raiz / nome).is_symlink() for nome in CONTEUDO):
        raise WorkspaceInvalido(f"workspace {ws.raiz} com link simbólico na raiz")
