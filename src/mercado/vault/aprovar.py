"""`mercado vault aprovar <lote> [--rejeitar n1,n2]`: incorpora um Lote concluído ao Vault num único commit.

Aplica as edições que o usuário fez no staging (usa os arquivos como estão), remove as rejeitadas, lista os links
para elas, roda a integridade do Vault como ficaria depois do movimento (`incorporar.simular`; falha = nada muda),
grava as aprovadas com `status: aprovada`, atualiza os mapas e faz o commit `vault: lote <lote>`.

Ordem depois do commit: `estado.json` passa a `aprovado` (com o commit e as listas) **antes** de as notas saírem do
staging. Se o processo morrer no meio, um novo `aprovar` reconhece o estado intermediário e termina o serviço:

- commit `vault: lote <lote>` no `HEAD` com o Lote ainda `concluido` → registra a aprovação (aprovadas = notas do
  staging que já estão no Vault) e limpa o staging;
- Lote `aprovado` com notas ainda no staging → só as apaga.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from mercado.problemas import Problema
from mercado.vault import guarda
from mercado.vault.estado_lote import (
    Aprovacao,
    Estado,
    LoteInvalido,
    LoteNaoPronto,
    gravar_estado,
    ler_estado,
    notas_do_lote,
    pasta_do_lote,
)
from mercado.vault.incorporar import DestinoInvalido, Movimento, aplicar, planejar, simular
from mercado.vault.nota import Nota, listar_notas


@dataclass(frozen=True)
class ResultadoAprovacao:
    lote: str
    aprovado: bool
    commit: str | None = None
    aprovadas: tuple[str, ...] = ()
    rejeitadas: tuple[str, ...] = ()
    destinos: tuple[Path, ...] = ()
    links_pendentes: tuple[tuple[str, str], ...] = ()
    """(nota que linka, nota rejeitada) — o link precisa sair da nota antes de aprovar."""
    problemas: tuple[Problema, ...] = ()
    erros_de_destino: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    """Nota → por que o destino dela no Vault é inválido (somente leitura)."""


def mensagem_do_commit(lote: str) -> str:
    return f"vault: lote {lote}"


def _links_pendentes(aprovadas: Sequence[Nota], rejeitadas: set[str]) -> tuple[tuple[str, str], ...]:
    return tuple(sorted({(n.nome, lk.nome) for n in aprovadas for lk in n.links if lk.nome in rejeitadas}))


def aprovar(raiz: Path, lote: str, *, rejeitar: Sequence[str] = ()) -> ResultadoAprovacao:
    """Incorpora o Lote ao Vault num commit; nada muda se houver link para rejeitada ou erro de integridade."""
    staging = pasta_do_lote(raiz, lote)
    estado = ler_estado(staging)
    if estado.situacao == "aprovado":
        return _terminar_limpeza(raiz, staging, estado)
    if estado.situacao != "concluido":
        raise LoteNaoPronto(f"Lote {lote} está {estado.situacao}; só um Lote concluído pode ser aprovado")
    repo = guarda.exigir_arvore_limpa(raiz)
    notas = notas_do_lote(raiz, staging)
    commit_interrompido = _commit_do_lote_no_head(repo, lote)
    if commit_interrompido is not None:
        return _retomar_depois_do_commit(raiz, staging, estado, notas, commit_interrompido)
    nomes = {n.nome for n in notas}
    rejeitadas = {r.strip().removesuffix(".md") for r in rejeitar if r.strip()}
    desconhecidas = sorted(rejeitadas - nomes)
    if desconhecidas:
        raise LoteInvalido(f"notas a rejeitar que não estão no Lote {lote}: {', '.join(desconhecidas)}")
    aprovadas = [n for n in notas if n.nome not in rejeitadas]
    pendentes = _links_pendentes(aprovadas, rejeitadas)
    try:
        movimentos = planejar(raiz, aprovadas, lote)
    except DestinoInvalido as erro:
        return ResultadoAprovacao(
            lote, False, links_pendentes=pendentes, erros_de_destino=MappingProxyType(dict(erro.erros))
        )
    problemas = tuple(simular(raiz, movimentos)) if movimentos else ()
    if problemas or pendentes:
        return ResultadoAprovacao(lote, False, links_pendentes=pendentes, problemas=problemas)
    commit = _gravar_e_commitar(raiz, repo, movimentos, lote) if movimentos else None
    aprovacao = Aprovacao(
        commit=commit, aprovadas=tuple(sorted(n.nome for n in aprovadas)), rejeitadas=tuple(sorted(rejeitadas))
    )
    return _registrar_e_limpar(staging, estado, notas, aprovacao, tuple(m.destino for m in movimentos))


def _registrar_e_limpar(
    staging: Path, estado: Estado, notas: Sequence[Nota], aprovacao: Aprovacao, destinos: tuple[Path, ...]
) -> ResultadoAprovacao:
    """Grava o Lote como `aprovado` e só então tira as notas do staging (ver o módulo)."""
    estado.situacao = "aprovado"
    estado.aprovacao = aprovacao
    gravar_estado(staging, estado)
    for nota in notas:
        nota.caminho.unlink(missing_ok=True)
    return ResultadoAprovacao(
        estado.lote,
        True,
        commit=aprovacao.commit,
        aprovadas=aprovacao.aprovadas,
        rejeitadas=aprovacao.rejeitadas,
        destinos=destinos,
    )


def _destinos_no_vault(raiz: Path, nomes: Sequence[str]) -> tuple[Path, ...]:
    procuradas = set(nomes)
    return tuple(n.caminho.relative_to(raiz) for n in listar_notas(raiz) if n.nome in procuradas)


def _terminar_limpeza(raiz: Path, staging: Path, estado: Estado) -> ResultadoAprovacao:
    """Lote já `aprovado`: se notas ficaram no staging (processo morto depois de gravar o estado), apaga-as."""
    notas = notas_do_lote(raiz, staging)
    if not notas or estado.aprovacao is None:
        raise LoteNaoPronto(f"Lote {estado.lote} já foi aprovado")
    aprovacao = estado.aprovacao
    return _registrar_e_limpar(staging, estado, notas, aprovacao, _destinos_no_vault(raiz, aprovacao.aprovadas))


def _commit_do_lote_no_head(repo: Path, lote: str) -> str | None:
    try:
        assunto, commit = guarda.git(repo, "log", "-1", "--format=%s%n%H").splitlines()[:2]
    except (guarda.ErroGit, ValueError):  # repositório sem commits
        return None
    return commit if assunto == mensagem_do_commit(lote) else None


def _retomar_depois_do_commit(
    raiz: Path, staging: Path, estado: Estado, notas: Sequence[Nota], commit: str
) -> ResultadoAprovacao:
    """O commit do Lote já está no `HEAD` mas o estado não foi gravado: as notas que já estão no Vault foram as
    aprovadas, as outras foram rejeitadas (o `--rejeitar` desta chamada não vale: a decisão já está no commit)."""
    no_vault = {n.nome for n in listar_notas(raiz)}
    aprovadas = tuple(sorted(n.nome for n in notas if n.nome in no_vault))
    rejeitadas = tuple(sorted(n.nome for n in notas if n.nome not in no_vault))
    aprovacao = Aprovacao(commit=commit, aprovadas=aprovadas, rejeitadas=rejeitadas)
    return _registrar_e_limpar(staging, estado, notas, aprovacao, _destinos_no_vault(raiz, aprovadas))


def _gravar_e_commitar(raiz: Path, repo: Path, movimentos: Sequence[Movimento], lote: str) -> str:
    """Aplica o plano e commita; em qualquer erro **antes** de o commit existir, desfaz o que gravou (notas novas
    apagadas, mapas restaurados). Se o commit já está no `HEAD` (ex.: Ctrl+C no `rev-parse` final de
    `guarda.commitar`), não desfaz nada: a árvore fica limpa e o próximo `aprovar` retoma pelo commit."""
    mapas = {m.mapa: (raiz / m.mapa).read_bytes() for m in movimentos}
    try:
        gravados = aplicar(raiz, movimentos)
        return guarda.commitar(repo, [raiz / g for g in gravados], mensagem_do_commit(lote))
    except BaseException:
        if _commit_do_lote_no_head(repo, lote) is not None:
            raise
        for mov in movimentos:
            (raiz / mov.destino).unlink(missing_ok=True)
        for mapa, conteudo in mapas.items():
            (raiz / mapa).write_bytes(conteudo)
        raise
