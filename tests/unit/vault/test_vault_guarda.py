"""Guarda de escrita via git e fotografia do Vault (`mercado.vault.guarda`)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fakes.repo_git import escrever, git, iniciar_repo

from mercado.vault.guarda import (
    ArvoreSuja,
    GuardaViolada,
    commitar,
    conferir_e_reverter,
    exigir_arvore_limpa,
    fotografar,
    raiz_do_repositorio,
    status,
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    raiz = tmp_path / "projeto"
    escrever(raiz, "src/codigo.py", "x = 1\n")
    escrever(raiz, "knowledge/00-mapa.md", "# Mapa\n")
    escrever(raiz, "knowledge/derivativos/mapa-derivativos.md", "# Derivativos\n")
    escrever(raiz, "knowledge/.obsidian/app.json", "{}\n")
    iniciar_repo(raiz)
    escrever(raiz, "knowledge/.obsidian/plugins/dataview/main.js", "// plugin instalado pelo usuário\n")
    escrever(raiz, "knowledge/_lotes/derivativos-001/delta.md", "# Delta\n")
    escrever(raiz, "knowledge/_lotes/macro-001/juros.md", "# Juros (outro Lote em revisão)\n")
    return raiz


def vault(repo: Path) -> Path:
    return repo / "knowledge"


def staging(repo: Path) -> Path:
    return repo / "knowledge" / "_lotes" / "derivativos-001"


def test_raiz_do_repositorio_a_partir_do_vault(repo: Path) -> None:
    assert raiz_do_repositorio(vault(repo)) == repo.resolve()


def test_arvore_limpa_ignora_staging(repo: Path) -> None:
    assert exigir_arvore_limpa(vault(repo)) == repo.resolve()


def test_arvore_suja_fora_do_staging(repo: Path) -> None:
    escrever(repo, "src/codigo.py", "x = 2\n")
    escrever(repo, "knowledge/derivativos/novo.md", "# Novo\n")
    with pytest.raises(ArvoreSuja) as erro:
        exigir_arvore_limpa(vault(repo))
    assert erro.value.caminhos == ["src/codigo.py", "knowledge/derivativos/novo.md"]


def test_status_com_renomeacao(repo: Path) -> None:
    git(repo, "mv", "src/codigo.py", "src/outro.py")
    assert {e.caminho for e in status(repo)} == {"src/codigo.py", "src/outro.py"}


def test_escrita_so_no_staging_passa(repo: Path) -> None:
    foto = fotografar(vault(repo), staging(repo))
    escrever(staging(repo), "gama.md", "# Gama\n")
    escrever(staging(repo), "sub/vega.md", "# Vega\n")
    (staging(repo) / "delta.md").unlink()
    conferir_e_reverter(foto)
    assert (staging(repo) / "gama.md").exists()


def test_arquivo_novo_no_vault_e_apagado_com_a_pasta(repo: Path) -> None:
    foto = fotografar(vault(repo), staging(repo))
    escrever(vault(repo), "tributacao/sub/novo.md", "# Injetado\n")
    with pytest.raises(GuardaViolada) as erro:
        conferir_e_reverter(foto)
    assert "knowledge/tributacao/sub/novo.md" in erro.value.alteracoes
    assert not (vault(repo) / "tributacao").exists()


def test_arquivo_versionado_alterado_volta_ao_conteudo_anterior(repo: Path) -> None:
    foto = fotografar(vault(repo), staging(repo))
    escrever(vault(repo), "derivativos/mapa-derivativos.md", "# Derivativos\n- [[injetado]]\n")
    (vault(repo) / "00-mapa.md").unlink()
    with pytest.raises(GuardaViolada) as erro:
        conferir_e_reverter(foto)
    assert erro.value.alteracoes == ["knowledge/00-mapa.md", "knowledge/derivativos/mapa-derivativos.md"]
    assert (vault(repo) / "derivativos/mapa-derivativos.md").read_text(encoding="utf-8") == "# Derivativos\n"
    assert (vault(repo) / "00-mapa.md").read_text(encoding="utf-8") == "# Mapa\n"
    assert status(repo) == []


def test_arquivos_ignorados_pelo_git_tambem_sao_conferidos(repo: Path) -> None:
    # Plugin do Obsidian (ignorado pelo git) e outro Lote em revisão (staging ignorado) também são protegidos.
    foto = fotografar(vault(repo), staging(repo))
    escrever(vault(repo), ".obsidian/plugins/dataview/main.js", "// código injetado\n")
    escrever(vault(repo), ".obsidian/plugins/malicioso/main.js", "// novo plugin\n")
    escrever(vault(repo), "_lotes/macro-001/juros.md", "# Juros adulterado\n")
    with pytest.raises(GuardaViolada) as erro:
        conferir_e_reverter(foto)
    assert set(erro.value.alteracoes) >= {
        "knowledge/.obsidian/plugins/dataview/main.js",
        "knowledge/.obsidian/plugins/malicioso/main.js",
        "knowledge/_lotes/macro-001/juros.md",
    }
    plugin = vault(repo) / ".obsidian/plugins/dataview/main.js"
    assert plugin.read_text(encoding="utf-8") == "// plugin instalado pelo usuário\n"
    assert not (vault(repo) / ".obsidian/plugins/malicioso").exists()
    assert (vault(repo) / "_lotes/macro-001/juros.md").read_text(encoding="utf-8").startswith("# Juros (outro")


def test_workspace_do_obsidian_nao_dispara(repo: Path) -> None:
    foto = fotografar(vault(repo), staging(repo))
    escrever(vault(repo), ".obsidian/workspace.json", '{"aberto": "delta"}')
    conferir_e_reverter(foto)


def test_link_simbolico_criado_no_vault_e_apagado(repo: Path) -> None:
    foto = fotografar(vault(repo), staging(repo))
    os.symlink("/etc/passwd", vault(repo) / "derivativos" / "atalho.md")
    with pytest.raises(GuardaViolada):
        conferir_e_reverter(foto)
    assert not (vault(repo) / "derivativos" / "atalho.md").is_symlink()


def test_fora_do_vault_versionado_volta_ao_head_e_novo_e_apagado(repo: Path) -> None:
    foto = fotografar(vault(repo), staging(repo))
    escrever(repo, "src/codigo.py", "import os\n")
    escrever(repo, "src/novo.py", "print('x')\n")
    with pytest.raises(GuardaViolada) as erro:
        conferir_e_reverter(foto)
    assert set(erro.value.alteracoes) == {"src/codigo.py", "src/novo.py"}
    assert (repo / "src/codigo.py").read_text(encoding="utf-8") == "x = 1\n"
    assert not (repo / "src/novo.py").exists()


def test_fora_do_vault_acrescentado_ao_indice_e_retirado(repo: Path) -> None:
    foto = fotografar(vault(repo), staging(repo))
    escrever(repo, "src/novo.py", "print('x')\n")
    git(repo, "add", "src/novo.py")
    with pytest.raises(GuardaViolada):
        conferir_e_reverter(foto)
    assert not (repo / "src/novo.py").exists()
    assert status(repo) == []


def test_commitar_so_os_caminhos_pedidos(repo: Path) -> None:
    escrever(vault(repo), "derivativos/delta.md", "# Delta\n")
    escrever(repo, "src/outro.py", "y = 1\n")
    git(repo, "add", "src/outro.py")
    commit = commitar(repo, [vault(repo) / "derivativos/delta.md"], "vault: lote derivativos-001")
    assert git(repo, "log", "-1", "--format=%H %s").strip() == f"{commit} vault: lote derivativos-001"
    assert git(repo, "show", "--name-only", "--format=", "HEAD").split() == ["knowledge/derivativos/delta.md"]
    assert [e.caminho for e in status(repo)] == ["src/outro.py"]
