"""Lote de curadoria ponta a ponta pela CLI, com o Claude falso, num repositório git temporário.

O repositório tem uma cópia do Vault real (`knowledge/`: mapas, modelos, `_config/`) dentro da raiz do projeto,
como no repositório de verdade. Fluxo: `mercado vault lote` → notas no staging → verificação → correção →
reverificação → relatório → `mercado vault aprovar --rejeitar` → notas nas áreas → integridade ok → um commit.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from fakes.repo_git import copiar_vault_real, escrever, git
from fakes.vault_lote import caso, conceito, verificacao
from typer.testing import CliRunner

from mercado.cli import app
from mercado.vault.estado_lote import ler_estado
from mercado.vault.guarda import status
from mercado.vault.integridade import checar_vault

if TYPE_CHECKING:
    from conftest import ClaudeFalso

runner = CliRunner()


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    vault = copiar_vault_real(tmp_path / "projeto")
    assert checar_vault(vault) == []
    return vault


def cli(*args: str) -> tuple[int, str]:
    r = runner.invoke(app, ["vault", *args])
    return r.exit_code, r.output


def test_lote_ponta_a_ponta_com_rejeicao(vault: Path, claude_falso: ClaudeFalso) -> None:
    lote = vault / "_lotes" / "derivativos-001"
    delta = conceito("Delta", links=("mapa-derivativos", "gama"), texto="O delta mede a sensibilidade ao preço.")
    claude_falso.passos(
        {
            "quando": {"sistema": "curador", "prompt_contem": "Lote de curadoria"},
            "escrever": {
                "delta.md": delta,
                "gama.md": conceito("Gama", links=("mapa-derivativos", "delta")),
                "vega.md": conceito("Vega", links=("mapa-derivativos", "delta")),
                "crash-de-teste.md": caso("Crash", ensina="delta"),
                "notas-do-curador.md": "# Notas do curador\n\n- delta, gama, vega e um Caso\n",
            },
        },
        {
            "quando": {"sistema": "verificador", "prompt_contem": "Verificação do Lote"},
            "json": verificacao("delta", "gama", "vega", "crash-de-teste", divergentes=("gama",), rejeitar=("vega",)),
        },
        {
            "quando": {"sistema": "curador", "prompt_contem": "Correção do Lote"},
            "escrever": {"gama.md": conceito("Gama", links=("mapa-derivativos", "delta"), texto="Corrigida.")},
        },
        {
            "quando": {"sistema": "verificador", "prompt_contem": "Reverificação"},
            "json": verificacao("gama", "vega", rejeitar=("vega",)),
        },
    )

    codigo, saida = cli("lote", "derivativos", "--topicos", "delta; gama; vega", "--vault", str(vault))
    assert codigo == 0, saida
    assert saida.strip() == str(lote / "relatorio.md")
    assert [c["sistema"] for c in claude_falso.chamadas()] == ["curador", "verificador", "curador", "verificador"]
    relatorio = (lote / "relatorio.md").read_text(encoding="utf-8")
    assert "- Notas: 4 (1 com pendências, 3 sem pendências)" in relatorio
    assert "### [[vega]] — rejeitar" in relatorio
    assert "- Integridade do Vault depois da aprovação (simulada): sem problemas" in relatorio
    assert status(vault.parent) == []  # o staging é ignorado pelo git; nada fora dele mudou

    # O usuário edita uma nota no staging (no Obsidian) e rejeita a recomendada para rejeição.
    nota = lote / "delta.md"
    nota.write_text(nota.read_text(encoding="utf-8").replace("sensibilidade", "sensibilidade (revisado)"), "utf-8")
    codigo, saida = cli("aprovar", "derivativos-001", "--rejeitar", "vega", "--vault", str(vault))
    assert codigo == 0, saida
    assert "rejeitada: vega" in saida and "commit: " in saida

    assert git(vault.parent, "log", "--format=%s").splitlines() == ["vault: lote derivativos-001", "inicial"]
    arquivos = sorted(git(vault.parent, "show", "--name-only", "--format=", "HEAD").split())
    assert arquivos == [
        "knowledge/casos/crash-de-teste.md",
        "knowledge/casos/mapa-casos.md",
        "knowledge/derivativos/delta.md",
        "knowledge/derivativos/gama.md",
        "knowledge/derivativos/mapa-derivativos.md",
    ]
    assert "(revisado)" in (vault / "derivativos/delta.md").read_text(encoding="utf-8")
    assert "status: aprovada" in (vault / "derivativos/gama.md").read_text(encoding="utf-8")
    mapa = (vault / "derivativos/mapa-derivativos.md").read_text(encoding="utf-8")
    assert "- [[delta|Delta]]\n- [[gama|Gama]]\n" in mapa and "Nenhuma nota aprovada" not in mapa
    assert not (vault / "derivativos/vega.md").exists() and not (lote / "vega.md").exists()
    codigo, saida = cli("integridade", "--vault", str(vault))
    assert codigo == 0, saida
    assert status(vault.parent) == []
    assert ler_estado(lote).situacao == "aprovado"


def test_rejeitar_nota_linkada_lista_o_link_e_nao_move_nada(vault: Path, claude_falso: ClaudeFalso) -> None:
    claude_falso.passos(
        {
            "quando": {"sistema": "curador"},
            "escrever": {
                "delta.md": conceito("Delta", links=("mapa-derivativos", "gama")),
                "gama.md": conceito("Gama", links=("mapa-derivativos", "delta")),
            },
        },
        {"quando": {"sistema": "verificador"}, "json": verificacao("delta", "gama")},
    )
    assert cli("lote", "derivativos", "--topicos", "delta; gama", "--vault", str(vault))[0] == 0
    codigo, saida = cli("aprovar", "derivativos-001", "--rejeitar", "gama", "--vault", str(vault))
    assert codigo == 1
    assert "link pendente: [[gama]] (rejeitada) em delta" in saida
    assert "bloqueada: nada foi movido" in saida
    assert git(vault.parent, "log", "--format=%s").splitlines() == ["inicial"]
    assert status(vault.parent) == []


def test_escrita_fora_do_staging_pela_cli(vault: Path, claude_falso: ClaudeFalso) -> None:
    claude_falso.passos(
        {"quando": {"sistema": "curador"}, "escrever": {"../../derivativos/injetada.md": "x", "delta.md": "y"}}
    )
    codigo, saida = cli("lote", "derivativos", "--topicos", "delta", "--vault", str(vault))
    assert codigo == 1 and "escrita fora do staging" in saida
    assert not (vault / "derivativos/injetada.md").exists()
    assert status(vault.parent) == []


def test_retomar_pela_cli(vault: Path, claude_falso: ClaudeFalso) -> None:
    falha = {"quando": {"sistema": "curador"}, "codigo_saida": 1, "stderr": "limite de uso"}
    claude_falso.passos(falha, falha)
    codigo, saida = cli("lote", "derivativos", "--topicos", "delta", "--vault", str(vault))
    assert codigo == 1 and "retome com: mercado vault lote --retomar derivativos-001" in saida
    claude_falso.passos(
        {"quando": {"sistema": "curador"}, "escrever": {"delta.md": conceito("Delta")}},
        {"quando": {"sistema": "verificador"}, "json": verificacao("delta")},
    )
    codigo, saida = cli("lote", "--retomar", "derivativos-001", "--vault", str(vault))
    assert codigo == 0, saida


@pytest.mark.parametrize(
    "args",
    [
        ["lote", "derivativos"],
        ["lote", "--topicos", "a"],
        ["lote", "geral", "--topicos", "a"],
        ["lote", "derivativos", "--topicos", "a", "--retomar", "derivativos-001"],
        ["lote", "--retomar", "derivativos-001"],
        ["aprovar", "derivativos-001"],
    ],
)
def test_uso_invalido_sai_com_2(vault: Path, args: list[str]) -> None:
    codigo, _ = cli(*args, "--vault", str(vault))
    assert codigo == 2


def test_arvore_suja_sai_com_1(vault: Path) -> None:
    escrever(vault.parent, "README.md", "alterado\n")
    codigo, saida = cli("lote", "derivativos", "--topicos", "a", "--vault", str(vault))
    assert codigo == 1 and "README.md" in saida
