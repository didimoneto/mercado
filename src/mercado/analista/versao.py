"""Versões do analista (`versoes/vNNN/`, techspec "Modelos de Dados"): o que uma Versão congela para que Rodadas de
Versões diferentes sejam comparáveis (RF-10).

`versoes/vNNN/`:

- `versao.yaml`: `id`, `prompt` (arquivo do prompt de sistema, na pasta), `modelo` (alias do `--model`), `esforco`
  (`--effort`), `schema_snapshot`, `vault_commit` (nulo até congelar), `risco` (arquivo das Regras de risco, na
  pasta) e `contrato_ordem`;
- `prompt.md`: o prompt de sistema do analista (`--append-system-prompt-file`);
- `risco.yaml`: cópia congelada de `config/backtest.yaml` (as Regras de risco e o resto da configuração do motor).

**Ciclo**: `nova_versao` cria a pasta (rascunho, `vault_commit` nulo) com o próximo número, copiando o prompt e o
risco da Versão de origem (`de`) ou dos arquivos indicados — sem `de`, o risco é `config/backtest.yaml`. Um rascunho é
autossuficiente (dá para rodar `decidir` com ele) e pode ser editado à mão. `congelar_versao` confere o rascunho
(prompt não vazio e no contrato das seções marcadas de `analista.prompt.ler_secoes`, que o revisor edita por seção;
risco válido e autossuficiente, schema do Snapshot e contrato de Ordens atuais), a integridade do
Vault (problema crítico recusa) e que o Vault não tem alteração sem commit; então grava o `vault_commit` (o `HEAD` do
repositório), faz o commit só da pasta da Versão e a tag `analista-vNNN` — se o commit ou a tag falham, o commit é
desfeito (`reset --soft`) e o `versao.yaml` volta ao rascunho, então dá para congelar de novo. Uma Versão congelada
não muda mais: `conferir_congelada` recusa a pasta diferente da tag e `conferir_vault_da_versao` recusa um Vault
(árvore de trabalho) diferente do `vault_commit`.

**O Vault da Versão é a árvore versionada de `knowledge/`** no `vault_commit`: o que o git não versiona não faz parte
dele. O staging `knowledge/_lotes/*` está no `.gitignore` do projeto, então nunca aparece no `git status` (nem conta
como alteração sem commit) e não está na árvore comparada por `conferir_vault_da_versao` — as duas conferências são
simétricas por causa do ignore, não por um filtro daqui.

Rascunhos e Versões congeladas convivem em `versoes/`; só as congeladas entram em Rodadas (tarefa 5.0).
"""

from __future__ import annotations

import re
import shutil
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from mercado.analista.prompt import PromptInvalido, ler_secoes
from mercado.arquivos import gravar_atomico
from mercado.backtest.config import ARQUIVO_CFG_BACKTEST, CfgBacktest, carregar_cfg_backtest
from mercado.backtest.ordens import CONTRATO_ORDEM
from mercado.config import VAULT_PADRAO, VERSOES_PADRAO
from mercado.llm.claude import Esforco
from mercado.problemas import Problema, Severidade
from mercado.snapshot.gerar import SCHEMA_SNAPSHOT
from mercado.vault.guarda import ErroGit, commitar, dentro_de, git, raiz_do_repositorio, relativo_ao_repo, status
from mercado.vault.integridade import checar_vault

ARQUIVO_VERSAO = "versao.yaml"
ARQUIVO_PROMPT = "prompt.md"
ARQUIVO_RISCO = "risco.yaml"
PREFIXO_TAG = "analista-"
MODELO_PADRAO = "sonnet"
ESFORCO_PADRAO: Esforco = "medium"
_ID = re.compile(r"v\d{3}")
_SHA = re.compile(r"[0-9a-f]{40}")


class VersaoInvalida(ValueError):
    """Versão inexistente, `versao.yaml` ilegível ou arquivos da pasta ausentes ou inválidos."""


class VersaoJaCongelada(ValueError):
    """A Versão já tem `vault_commit` (ou a tag dela já existe): não se congela duas vezes."""


class VersaoAlterada(RuntimeError):
    """A pasta de uma Versão congelada não confere com a tag `analista-vNNN` (alguém editou depois de congelar)."""


class VaultComProblemas(RuntimeError):
    """A integridade do Vault tem problema crítico: a Versão não pode ser congelada (RF-23)."""

    def __init__(self, problemas: Sequence[Problema]) -> None:
        self.problemas = list(problemas)
        lista = "; ".join(f"{p.onde}: {p.check}" for p in self.problemas[:5])
        super().__init__(f"integridade do Vault com {len(self.problemas)} problema(s) crítico(s): {lista}")


class VaultNaoCommitado(RuntimeError):
    """O Vault tem alterações sem commit: o `vault_commit` não descreveria o Vault da Versão."""

    def __init__(self, caminhos: Sequence[str]) -> None:
        self.caminhos = list(caminhos)
        lista = ", ".join(self.caminhos[:10]) + (" ..." if len(self.caminhos) > 10 else "")
        super().__init__(f"Vault com alterações sem commit ({len(self.caminhos)}): {lista}")


class VaultDivergente(RuntimeError):
    """O Vault da árvore de trabalho não é o `vault_commit` da Versão congelada."""


class Versao(BaseModel):
    """O `versao.yaml` (os campos na ordem em que são gravados)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    prompt: str = ARQUIVO_PROMPT
    modelo: str = Field(min_length=1)
    esforco: Esforco
    schema_snapshot: str = Field(min_length=1)
    vault_commit: str | None = None
    risco: str = ARQUIVO_RISCO
    contrato_ordem: int

    @field_validator("id")
    @classmethod
    def _id(cls, valor: str) -> str:
        if not _ID.fullmatch(valor):
            raise ValueError(f"id de Versão inválido: {valor!r} (vNNN)")
        return valor

    @field_validator("prompt", "risco")
    @classmethod
    def _na_pasta(cls, valor: str) -> str:
        if not valor or "/" in valor or "\\" in valor or valor.startswith("."):
            raise ValueError(f"arquivo precisa ser um nome dentro da pasta da Versão: {valor!r}")
        return valor

    @field_validator("vault_commit")
    @classmethod
    def _sha(cls, valor: str | None) -> str | None:
        if valor is not None and not _SHA.fullmatch(valor):
            raise ValueError(f"vault_commit precisa ser o sha completo de um commit: {valor!r}")
        return valor

    def yaml(self) -> str:
        return yaml.safe_dump(self.model_dump(), sort_keys=False, allow_unicode=True)


@dataclass(frozen=True)
class VersaoAnalista:
    """Uma Versão lida da pasta dela."""

    pasta: Path
    dados: Versao

    @property
    def id(self) -> str:
        return self.dados.id

    @property
    def congelada(self) -> bool:
        return self.dados.vault_commit is not None

    @property
    def tag(self) -> str:
        return PREFIXO_TAG + self.id

    @property
    def arquivo_prompt(self) -> Path:
        return self.pasta / self.dados.prompt

    @property
    def arquivo_risco(self) -> Path:
        return self.pasta / self.dados.risco

    def cfg(self) -> CfgBacktest:
        """As Regras de risco (e o resto da configuração do motor) da Versão."""
        return carregar_cfg_backtest(self.arquivo_risco)


def _ler_risco(arquivo: Path) -> CfgBacktest:
    """O risco precisa ser um `config/backtest.yaml` completo (sem `base`: a cópia não pode depender de outro arquivo,
    que mudaria depois de congelar)."""
    try:
        bruto = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as erro:
        raise VersaoInvalida(f"risco {arquivo} ilegível: {erro}") from erro
    if isinstance(bruto, dict) and "base" in bruto:
        raise VersaoInvalida(f"risco {arquivo} usa `base`: a Versão precisa de uma configuração completa")
    try:
        return carregar_cfg_backtest(arquivo)
    except ValueError as erro:
        raise VersaoInvalida(str(erro)) from erro


def carregar_versao(versao_id: str, raiz: Path = VERSOES_PADRAO) -> VersaoAnalista:
    """Lê `raiz/<versao_id>/versao.yaml` e confere a pasta (id igual ao nome, prompt e risco presentes)."""
    if not _ID.fullmatch(versao_id):
        raise VersaoInvalida(f"id de Versão inválido: {versao_id!r} (vNNN)")
    pasta = raiz / versao_id
    arquivo = pasta / ARQUIVO_VERSAO
    try:
        dados = Versao.model_validate(yaml.safe_load(arquivo.read_text(encoding="utf-8")))
    except FileNotFoundError as erro:
        raise VersaoInvalida(f"Versão {versao_id} não existe em {raiz}") from erro
    except (OSError, yaml.YAMLError, ValidationError) as erro:
        raise VersaoInvalida(f"{arquivo} inválido: {erro}") from erro
    if dados.id != versao_id:
        raise VersaoInvalida(f"{arquivo}: id {dados.id} numa pasta {versao_id}")
    versao = VersaoAnalista(pasta, dados)
    if not versao.arquivo_prompt.is_file():
        raise VersaoInvalida(f"Versão {versao_id} sem o prompt {versao.arquivo_prompt}")
    if not versao.arquivo_risco.is_file():
        raise VersaoInvalida(f"Versão {versao_id} sem o risco {versao.arquivo_risco}")
    return versao


@dataclass(frozen=True)
class ItemListagem:
    id: str
    versao: VersaoAnalista | None
    erro: str | None


def listar_versoes(raiz: Path = VERSOES_PADRAO) -> list[ItemListagem]:
    """Todas as pastas `vNNN` de `raiz`, em ordem; uma Versão ilegível aparece com o erro (não interrompe)."""
    if not raiz.is_dir():
        return []
    itens: list[ItemListagem] = []
    for pasta in sorted(p for p in raiz.iterdir() if p.is_dir() and _ID.fullmatch(p.name)):
        try:
            itens.append(ItemListagem(pasta.name, carregar_versao(pasta.name, raiz), None))
        except VersaoInvalida as erro:
            itens.append(ItemListagem(pasta.name, None, str(erro)))
    return itens


def proximo_id(raiz: Path = VERSOES_PADRAO) -> str:
    numeros = [int(p.name[1:]) for p in raiz.iterdir() if _ID.fullmatch(p.name)] if raiz.is_dir() else []
    return f"v{max(numeros, default=0) + 1:03d}"


def nova_versao(
    raiz: Path = VERSOES_PADRAO,
    *,
    de: str | None = None,
    prompt: Path | None = None,
    modelo: str | None = None,
    esforco: Esforco | None = None,
    risco: Path | None = None,
) -> VersaoAnalista:
    """Cria `raiz/vNNN/` (o próximo número) como rascunho: o prompt e o risco vêm dos arquivos dados ou da Versão
    `de` (o risco, sem os dois, de `config/backtest.yaml`); modelo e esforço, dos dados, da `de` ou dos padrões. A
    pasta é gravada num temporário e renomeada (nunca fica pela metade)."""
    origem = carregar_versao(de, raiz) if de is not None else None
    arquivo_prompt = prompt or (origem.arquivo_prompt if origem else None)
    if arquivo_prompt is None:
        raise VersaoInvalida("Versão nova sem `--de` precisa do prompt (`--prompt`)")
    try:
        texto_prompt = arquivo_prompt.read_text(encoding="utf-8")
    except OSError as erro:
        raise VersaoInvalida(f"prompt {arquivo_prompt} ilegível: {erro}") from erro
    if not texto_prompt.strip():
        raise VersaoInvalida(f"prompt {arquivo_prompt} vazio")
    arquivo_risco = risco or (origem.arquivo_risco if origem else ARQUIVO_CFG_BACKTEST)
    _ler_risco(arquivo_risco)
    raiz.mkdir(parents=True, exist_ok=True)
    versao_id = proximo_id(raiz)
    try:
        dados = Versao(
            id=versao_id,
            modelo=modelo or (origem.dados.modelo if origem else MODELO_PADRAO),
            esforco=esforco or (origem.dados.esforco if origem else ESFORCO_PADRAO),
            schema_snapshot=SCHEMA_SNAPSHOT,
            contrato_ordem=CONTRATO_ORDEM,
        )
    except ValidationError as erro:
        raise VersaoInvalida(f"Versão nova inválida: {erro}") from erro
    temporaria = Path(tempfile.mkdtemp(prefix=f".{versao_id}-", dir=raiz))
    try:
        (temporaria / ARQUIVO_PROMPT).write_text(texto_prompt, encoding="utf-8")
        shutil.copyfile(arquivo_risco, temporaria / ARQUIVO_RISCO)
        (temporaria / ARQUIVO_VERSAO).write_text(dados.yaml(), encoding="utf-8")
        temporaria.rename(raiz / versao_id)  # falha se outro processo criou o mesmo número no meio
    except BaseException:
        shutil.rmtree(temporaria, ignore_errors=True)
        raise
    return carregar_versao(versao_id, raiz)


# --- congelar ------------------------------------------------------------------------------------------------------


def alteracoes_no_vault(vault: Path) -> list[str]:
    """Caminhos do Vault com alteração sem commit (versionados ou novos e não ignorados). O staging `_lotes/` não
    aparece porque o `.gitignore` o ignora (ver o módulo)."""
    repo = raiz_do_repositorio(vault)
    prefixo = relativo_ao_repo(repo, vault)
    return sorted({e.caminho for e in status(repo) if dentro_de(e.caminho, prefixo)})


def _tag_existe(repo: Path, tag: str) -> bool:
    try:
        git(repo, "rev-parse", "-q", "--verify", f"refs/tags/{tag}")
    except ErroGit:
        return False
    return True


def congelar_versao(versao_id: str, raiz: Path = VERSOES_PADRAO, *, vault: Path = VAULT_PADRAO) -> VersaoAnalista:
    """Congela o rascunho `versao_id` (ver o módulo): devolve a Versão com o `vault_commit`. Levanta
    `VersaoInvalida`, `VersaoJaCongelada`, `VaultComProblemas`, `VaultNaoCommitado` e `ErroGit` (pasta fora do
    repositório do Vault, commit ou tag recusados). Se o commit ou a tag falham, o commit é desfeito e o
    `versao.yaml` volta ao rascunho (`_desfazer_commit`)."""
    versao = carregar_versao(versao_id, raiz)
    if versao.congelada:
        raise VersaoJaCongelada(f"Versão {versao_id} já está congelada (vault_commit {versao.dados.vault_commit})")
    texto_prompt = versao.arquivo_prompt.read_text(encoding="utf-8")
    try:
        ler_secoes(texto_prompt)
    except PromptInvalido as erro:
        raise VersaoInvalida(f"Versão {versao_id} com o prompt fora do contrato das seções: {erro}") from erro
    _ler_risco(versao.arquivo_risco)
    if versao.dados.schema_snapshot != SCHEMA_SNAPSHOT:
        raise VersaoInvalida(f"Versão {versao_id} com schema do Snapshot {versao.dados.schema_snapshot} ≠ atual")
    if versao.dados.contrato_ordem != CONTRATO_ORDEM:
        raise VersaoInvalida(f"Versão {versao_id} com contrato de Ordens {versao.dados.contrato_ordem} ≠ atual")
    repo = raiz_do_repositorio(vault)
    if raiz_do_repositorio(versao.pasta) != repo:
        raise ErroGit(f"a pasta {versao.pasta} não está no repositório do Vault ({repo})")
    if _tag_existe(repo, versao.tag):
        raise VersaoJaCongelada(f"a tag {versao.tag} já existe")
    criticos = [p for p in checar_vault(vault) if p.severidade is Severidade.CRITICO]
    if criticos:
        raise VaultComProblemas(criticos)
    if sujos := alteracoes_no_vault(vault):
        raise VaultNaoCommitado(sujos)
    commit = git(repo, "rev-parse", "HEAD").strip()
    original = (versao.pasta / ARQUIVO_VERSAO).read_text(encoding="utf-8")
    congelada = versao.dados.model_copy(update={"vault_commit": commit})
    gravar_atomico(versao.pasta / ARQUIVO_VERSAO, congelada.yaml())
    sha: str | None = None
    try:
        sha = commitar(repo, [versao.pasta], f"analista: congela a Versão {versao_id}")
        git(repo, "tag", versao.tag, sha)
    except BaseException:
        if sha is not None:
            _desfazer_commit(repo, sha, versao.pasta)
        gravar_atomico(versao.pasta / ARQUIVO_VERSAO, original)
        raise
    return carregar_versao(versao_id, raiz)


def _desfazer_commit(repo: Path, sha: str, pasta: Path) -> None:
    """Desfaz o commit de congelamento `sha` (a tag falhou): `reset --soft` para o pai e tira a pasta da Versão do
    índice; o resto do índice e a árvore de trabalho ficam como estavam. Se o `HEAD` já não é `sha` (outro commit
    entrou no meio), nada é desfeito e o erro diz o que fazer."""
    if git(repo, "rev-parse", "HEAD").strip() != sha:
        raise ErroGit(f"o HEAD mudou depois do commit {sha[:12]} do congelamento: desfaça-o à mão")
    git(repo, "reset", "-q", "--soft", f"{sha}~1")
    git(repo, "reset", "-q", "--", relativo_ao_repo(repo, pasta))


def conferir_congelada(versao: VersaoAnalista) -> None:
    """Levanta `VersaoAlterada` se a pasta da Versão congelada tem alteração sem commit ou difere da tag dela."""
    repo = raiz_do_repositorio(versao.pasta)
    relativo = relativo_ao_repo(repo, versao.pasta)
    if not _tag_existe(repo, versao.tag):
        raise VersaoAlterada(f"Versão {versao.id} congelada sem a tag {versao.tag}")
    sujos = git(repo, "status", "--porcelain", "--untracked-files=all", "--", relativo).strip()
    try:
        git(repo, "diff", "--quiet", versao.tag, "HEAD", "--", relativo)
    except ErroGit as erro:
        raise VersaoAlterada(f"Versão {versao.id}: a pasta mudou desde a tag {versao.tag}") from erro
    if sujos:
        raise VersaoAlterada(f"Versão {versao.id}: a pasta tem alterações sem commit ({sujos.splitlines()[0]} ...)")


def conferir_vault_da_versao(versao: VersaoAnalista, vault: Path = VAULT_PADRAO) -> None:
    """Levanta `VaultDivergente` se o Vault da árvore de trabalho não é o do `vault_commit` (a árvore de `knowledge/`
    no commit difere da do `HEAD`, ou há alterações sem commit no Vault versionado). Rascunho: nada a conferir."""
    if versao.dados.vault_commit is None:
        return
    repo = raiz_do_repositorio(vault)
    relativo = relativo_ao_repo(repo, vault)
    try:
        congelado = git(repo, "rev-parse", f"{versao.dados.vault_commit}:{relativo}").strip()
        atual = git(repo, "rev-parse", f"HEAD:{relativo}").strip()
    except ErroGit as erro:
        raise VaultDivergente(f"Versão {versao.id}: não foi possível ler o Vault do commit: {erro}") from erro
    if congelado != atual:
        raise VaultDivergente(
            f"Versão {versao.id}: o Vault mudou desde o vault_commit {versao.dados.vault_commit[:12]}"
        )
    if sujos := alteracoes_no_vault(vault):
        raise VaultDivergente(f"Versão {versao.id}: Vault com alterações sem commit ({', '.join(sujos[:5])})")
