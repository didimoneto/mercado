"""Versões do analista (`mercado.analista.versao`): criar, listar, congelar (Vault íntegro e commitado → commit + tag)
e recusar (Vault com problema crítico, Vault sujo, já congelada), e as conferências de Versão congelada."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from fakes.repo_git import escrever, git, iniciar_repo
from fixtures.prompt_analista import prompt_secionado

from mercado.analista.versao import (
    ARQUIVO_PROMPT,
    ARQUIVO_RISCO,
    ARQUIVO_VERSAO,
    VaultComProblemas,
    VaultDivergente,
    VaultNaoCommitado,
    VersaoAlterada,
    VersaoInvalida,
    VersaoJaCongelada,
    carregar_versao,
    conferir_congelada,
    conferir_vault_da_versao,
    congelar_versao,
    listar_versoes,
    nova_versao,
    proximo_id,
)
from mercado.backtest.config import ARQUIVO_CFG_BACKTEST, carregar_cfg_backtest
from mercado.backtest.ordens import CONTRATO_ORDEM
from mercado.snapshot.gerar import SCHEMA_SNAPSHOT

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.fixture
def prompt(tmp_path: Path) -> Path:
    arquivo = tmp_path / "rascunho.md"
    arquivo.write_text(prompt_secionado("Você é o analista. Responda com a Decisão."), encoding="utf-8")
    return arquivo


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Repositório com o Vault limpo das fixtures em `knowledge/` e a pasta `versoes/` (ainda vazia)."""
    raiz = tmp_path / "repo"
    shutil.copytree(FIXTURES / "vault" / "limpo", raiz / "knowledge")
    iniciar_repo(raiz)
    return raiz


def test_nova_sem_de_copia_prompt_e_config_do_backtest(tmp_path: Path, prompt: Path) -> None:
    raiz = tmp_path / "versoes"
    v = nova_versao(raiz, prompt=prompt)
    assert v.id == "v001" and v.pasta == raiz / "v001"
    assert sorted(p.name for p in v.pasta.iterdir()) == [ARQUIVO_PROMPT, ARQUIVO_RISCO, ARQUIVO_VERSAO]
    assert v.arquivo_prompt.read_text(encoding="utf-8") == prompt.read_text(encoding="utf-8")
    assert v.arquivo_risco.read_bytes() == ARQUIVO_CFG_BACKTEST.read_bytes()
    assert v.cfg() == carregar_cfg_backtest()
    dados = yaml.safe_load((v.pasta / ARQUIVO_VERSAO).read_text(encoding="utf-8"))
    assert dados == {
        "id": "v001",
        "prompt": "prompt.md",
        "modelo": "sonnet",
        "esforco": "medium",
        "schema_snapshot": SCHEMA_SNAPSHOT,
        "vault_commit": None,
        "risco": "risco.yaml",
        "contrato_ordem": CONTRATO_ORDEM,
    }
    assert list(dados) == ["id", "prompt", "modelo", "esforco", "schema_snapshot", "vault_commit", "risco",
                           "contrato_ordem"]  # fmt: skip
    assert not v.congelada
    assert not [p for p in raiz.iterdir() if p.name.startswith(".")]  # o temporário foi renomeado


def test_nova_de_outra_herda_e_sobrepoe(tmp_path: Path, prompt: Path) -> None:
    raiz = tmp_path / "versoes"
    v1 = nova_versao(raiz, prompt=prompt, modelo="opus", esforco="high")
    (v1.arquivo_risco).write_text(
        ARQUIVO_CFG_BACKTEST.read_text(encoding="utf-8").replace('versao: "padrao-3"', 'versao: "revisor-1"'),
        encoding="utf-8",
    )
    v2 = nova_versao(raiz, de="v001", esforco="low")
    assert v2.id == "v002"
    assert (v2.dados.modelo, v2.dados.esforco) == ("opus", "low")
    assert v2.arquivo_prompt.read_bytes() == v1.arquivo_prompt.read_bytes()
    assert v2.cfg().versao == "revisor-1"  # o risco vem da Versão de origem
    outro = tmp_path / "outro.md"
    outro.write_text("prompt novo\n", encoding="utf-8")
    v3 = nova_versao(raiz, de="v002", prompt=outro, modelo="sonnet")
    assert v3.arquivo_prompt.read_text(encoding="utf-8") == "prompt novo\n"
    assert v3.dados.modelo == "sonnet" and v3.dados.esforco == "low"


@pytest.mark.parametrize("caso", ["sem_prompt", "prompt_vazio", "de_inexistente", "risco_com_base", "esforco"])
def test_nova_invalida_nao_cria_pasta(tmp_path: Path, prompt: Path, caso: str) -> None:
    raiz = tmp_path / "versoes"
    kwargs: dict[str, object] = {"prompt": prompt}
    if caso == "sem_prompt":
        kwargs = {}
    elif caso == "prompt_vazio":
        prompt.write_text("  \n", encoding="utf-8")
    elif caso == "de_inexistente":
        kwargs = {"de": "v009"}
    elif caso == "risco_com_base":
        kwargs["risco"] = ARQUIVO_CFG_BACKTEST.parent / "backtest_benchmark.yaml"
    else:
        kwargs["esforco"] = "extremo"
    with pytest.raises(VersaoInvalida):
        nova_versao(raiz, **kwargs)  # type: ignore[arg-type]
    assert not raiz.exists() or not list(raiz.iterdir())


def test_listar_e_proximo_id(tmp_path: Path, prompt: Path) -> None:
    raiz = tmp_path / "versoes"
    assert listar_versoes(raiz) == [] and proximo_id(raiz) == "v001"
    nova_versao(raiz, prompt=prompt)
    nova_versao(raiz, de="v001")
    (raiz / "v003").mkdir()  # pasta sem versao.yaml: aparece com o erro, não interrompe
    (raiz / "rascunhos").mkdir()  # não é vNNN: ignorada
    itens = listar_versoes(raiz)
    assert [i.id for i in itens] == ["v001", "v002", "v003"]
    assert itens[0].versao is not None and itens[2].versao is None and "não existe" in (itens[2].erro or "")
    assert proximo_id(raiz) == "v004"


@pytest.mark.parametrize("caso", ["id_errado", "campo_extra", "sem_prompt", "commit_curto", "arquivo_fora"])
def test_carregar_recusa_versao_invalida(tmp_path: Path, prompt: Path, caso: str) -> None:
    raiz = tmp_path / "versoes"
    v = nova_versao(raiz, prompt=prompt)
    dados = yaml.safe_load((v.pasta / ARQUIVO_VERSAO).read_text(encoding="utf-8"))
    if caso == "id_errado":
        dados["id"] = "v002"
    elif caso == "campo_extra":
        dados["temperatura"] = 1
    elif caso == "sem_prompt":
        v.arquivo_prompt.unlink()
    elif caso == "commit_curto":
        dados["vault_commit"] = "abc123"
    else:
        dados["prompt"] = "../fora.md"
    (v.pasta / ARQUIVO_VERSAO).write_text(yaml.safe_dump(dados), encoding="utf-8")
    with pytest.raises(VersaoInvalida):
        carregar_versao("v001", raiz)


def test_congelar_com_vault_integro_faz_commit_e_tag(repo: Path, prompt: Path) -> None:
    raiz = repo / "versoes"
    nova_versao(raiz, prompt=prompt)
    head = git(repo, "rev-parse", "HEAD").strip()
    v = congelar_versao("v001", raiz, vault=repo / "knowledge")
    assert v.congelada and v.dados.vault_commit == head
    assert git(repo, "rev-parse", "analista-v001").strip() == git(repo, "rev-parse", "HEAD").strip() != head
    assert git(repo, "status", "--porcelain").strip() == ""  # a pasta inteira entrou no commit
    assert sorted(git(repo, "show", "--name-only", "--format=", "HEAD").split()) == [
        "versoes/v001/prompt.md", "versoes/v001/risco.yaml", "versoes/v001/versao.yaml"
    ]  # fmt: skip
    conferir_congelada(v)
    conferir_vault_da_versao(v, repo / "knowledge")
    with pytest.raises(VersaoJaCongelada):
        congelar_versao("v001", raiz, vault=repo / "knowledge")


@pytest.mark.parametrize(
    ("texto", "trecho"),
    [("Você é o analista, sem seções.\n", "nenhuma seção"), ("# P\n\n<!-- secao: papel -->\ntexto\n", "não é seguido")],
)
def test_congelar_recusa_prompt_fora_do_contrato_das_secoes(repo: Path, prompt: Path, texto: str, trecho: str) -> None:
    raiz = repo / "versoes"
    nova_versao(raiz, prompt=prompt)
    (raiz / "v001" / ARQUIVO_PROMPT).write_text(texto, encoding="utf-8")  # o rascunho editado à mão
    with pytest.raises(VersaoInvalida, match=f"contrato das seções: .*{trecho}"):
        congelar_versao("v001", raiz, vault=repo / "knowledge")
    assert not carregar_versao("v001", raiz).congelada
    assert "analista-v001" not in git(repo, "tag")


def test_congelar_recusa_vault_com_problema_critico(repo: Path, prompt: Path) -> None:
    raiz = repo / "versoes"
    nova_versao(raiz, prompt=prompt)
    escrever(repo, "knowledge/conceitos/quebrada.md", "---\ntipo: conceito\n---\n# Quebrada\n\n[[nao-existe]]\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "nota quebrada")
    with pytest.raises(VaultComProblemas):
        congelar_versao("v001", raiz, vault=repo / "knowledge")
    assert not carregar_versao("v001", raiz).congelada
    assert "analista-v001" not in git(repo, "tag")


def test_congelar_recusa_vault_com_alteracao_sem_commit(repo: Path, prompt: Path) -> None:
    raiz = repo / "versoes"
    nova_versao(raiz, prompt=prompt)
    nota = next((repo / "knowledge").rglob("*.md"))
    nota.write_text(nota.read_text(encoding="utf-8") + "\nmais uma linha\n", encoding="utf-8")
    escrever(repo, "knowledge/_lotes/lote-x/rascunho.md", "staging não conta\n")
    with pytest.raises(VaultNaoCommitado) as erro:
        congelar_versao("v001", raiz, vault=repo / "knowledge")
    assert erro.value.caminhos == [nota.relative_to(repo).as_posix()]
    assert not carregar_versao("v001", raiz).congelada


def test_commit_recusado_devolve_o_rascunho(repo: Path, prompt: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import mercado.analista.versao as modulo

    raiz = repo / "versoes"
    nova_versao(raiz, prompt=prompt)
    antes = (raiz / "v001" / ARQUIVO_VERSAO).read_bytes()

    def recusar(*_: object, **__: object) -> str:
        raise modulo.ErroGit("commit recusado")

    monkeypatch.setattr(modulo, "commitar", recusar)
    with pytest.raises(modulo.ErroGit):
        congelar_versao("v001", raiz, vault=repo / "knowledge")
    assert (raiz / "v001" / ARQUIVO_VERSAO).read_bytes() == antes


def test_tag_recusada_desfaz_o_commit_e_permite_congelar_de_novo(
    repo: Path, prompt: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import mercado.analista.versao as modulo

    raiz = repo / "versoes"
    nova_versao(raiz, prompt=prompt)
    antes = (raiz / "v001" / ARQUIVO_VERSAO).read_bytes()
    head = git(repo, "rev-parse", "HEAD").strip()
    git_real = modulo.git

    def git_sem_tag(r: Path, *args: str) -> str:
        if args[:1] == ("tag",):
            raise modulo.ErroGit("tag recusada")
        return git_real(r, *args)

    monkeypatch.setattr(modulo, "git", git_sem_tag)
    with pytest.raises(modulo.ErroGit, match="tag recusada"):
        congelar_versao("v001", raiz, vault=repo / "knowledge")
    assert git(repo, "rev-parse", "HEAD").strip() == head  # o commit foi desfeito
    assert (raiz / "v001" / ARQUIVO_VERSAO).read_bytes() == antes  # rascunho de novo
    assert git(repo, "diff", "--cached", "--name-only").strip() == ""  # nada da Versão ficou no índice
    monkeypatch.setattr(modulo, "git", git_real)
    v = congelar_versao("v001", raiz, vault=repo / "knowledge")
    assert v.congelada and v.dados.vault_commit == head
    conferir_congelada(v)


def test_versao_congelada_editada_e_vault_mudado_sao_recusados(repo: Path, prompt: Path) -> None:
    raiz = repo / "versoes"
    nova_versao(raiz, prompt=prompt)
    v = congelar_versao("v001", raiz, vault=repo / "knowledge")
    v.arquivo_prompt.write_text("prompt mexido\n", encoding="utf-8")
    with pytest.raises(VersaoAlterada):
        conferir_congelada(v)
    git(repo, "commit", "-q", "-am", "mexe no prompt congelado")
    with pytest.raises(VersaoAlterada):
        conferir_congelada(v)
    nota = next((repo / "knowledge").rglob("*.md"))
    nota.write_text(nota.read_text(encoding="utf-8") + "\nnovo\n", encoding="utf-8")
    with pytest.raises(VaultDivergente, match="sem commit"):
        conferir_vault_da_versao(v, repo / "knowledge")
    git(repo, "commit", "-q", "-am", "muda o Vault")
    with pytest.raises(VaultDivergente, match="mudou"):
        conferir_vault_da_versao(v, repo / "knowledge")


def test_rascunho_nao_confere_vault(tmp_path: Path, prompt: Path) -> None:
    v = nova_versao(tmp_path / "versoes", prompt=prompt)
    conferir_vault_da_versao(v, tmp_path / "nao-e-repo")  # rascunho: nada a conferir (nem git)
