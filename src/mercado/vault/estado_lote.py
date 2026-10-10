"""Staging e estado de um Lote de curadoria, e a análise das notas (pendências de cada uma).

Um Lote vive em `knowledge/_lotes/<area>-NNN/` (staging, ignorado pelo git):

- `pedido.md` (área, tópicos, data) e `estado.json` (etapas concluídas e a saída validada do verificador; permite
  retomar um Lote parado);
- as notas do curador (um `.md` por nota, em rascunho) e `notas-do-curador.md`;
- `verificacao-1.json` (e `verificacao-2.json` depois da correção): **cópia** para o usuário da saída do
  verificador. A fonte de verdade é `Estado.verificacoes`, em memória durante o Lote: o curador roda com o cwd no
  staging e poderia reescrever essas cópias (ou `estado.json`) durante a correção; nada as relê, e
  `gravar_estado` regrava `estado.json` e as cópias a partir da memória depois de cada etapa;
- `relatorio.md` para o usuário revisar no Obsidian;
- `log/` (um log por tentativa de cada chamada) e `uso.jsonl` (tempo, tokens e custo de cada tentativa).

`analisar` calcula, uma vez, as pendências (`Pendencia`) de cada nota: do verificador (a verificação mais recente),
nota sem verificação ou alterada depois dela, integridade do Vault como ficaria depois da aprovação (simulada) e
destino inválido. O prompt de correção e o relatório só formatam essas pendências.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from mercado.problemas import Problema
from mercado.vault import guarda
from mercado.vault.incorporar import DestinoInvalido, Movimento, planejar, simular
from mercado.vault.nota import (
    ARQUIVO_PEDIDO,
    PASTA_STAGING,
    Nota,
    listar_notas,
)
from mercado.vault.schema import AREAS, ModeloFechado
from mercado.vault.verificacao import Pendencia, Verificacao, VerificacaoNota

ARQUIVO_ESTADO = "estado.json"
ARQUIVO_USO = "uso.jsonl"
PASTA_LOG = "log"
_NOME_DO_LOTE = re.compile(r"^(?P<area>[a-z0-9]+(?:-[a-z0-9]+)*)-(?P<numero>\d{3,})$")
_COPIA_DA_VERIFICACAO = re.compile(r"^verificacao-(?P<rodada>\d+)\.json$")

Etapa = Literal["curador", "verificacao", "correcao", "reverificacao", "relatorio"]
Situacao = Literal["em_andamento", "concluido", "abortado", "aprovado"]


def _rodada_do_json(valor: object) -> object:
    # Chave de objeto JSON é sempre string: `"1"` volta como `1` (o `Literal` não converte sozinho).
    return int(valor) if isinstance(valor, str) and valor.isdecimal() else valor


Rodada = Annotated[Literal[1, 2], BeforeValidator(_rodada_do_json)]
"""1 = verificação, 2 = reverificação (depois da correção)."""


class LoteInvalido(ValueError):
    """Pedido ou uso inválido (área, tópicos, Lote inexistente, nota a rejeitar que não está no Lote...)."""


class LoteNaoPronto(RuntimeError):
    """O Lote não está na situação que a operação exige (ex.: aprovar um Lote que não terminou)."""


class EstadoEtapa(ModeloFechado):
    situacao: Literal["ok", "pulada", "falhou"]
    erro: str | None = None
    permissoes_negadas: tuple[str, ...] = ()
    """Tools negados ao agente nesta etapa (`tool: alvo`), para o relatório."""


class Aprovacao(ModeloFechado):
    commit: str | None
    aprovadas: tuple[str, ...]
    rejeitadas: tuple[str, ...]


class Estado(BaseModel):
    """`estado.json`: pedido, etapas, a saída validada do verificador e o hash de cada nota verificada."""

    model_config = ConfigDict(extra="forbid")

    lote: str
    area: str
    topicos: tuple[str, ...]
    hoje: date
    situacao: Situacao = "em_andamento"
    etapas: dict[Etapa, EstadoEtapa] = Field(default_factory=dict)
    verificacoes: dict[Rodada, Verificacao] = Field(default_factory=dict)
    """Rodada (1 = verificação, 2 = reverificação) → saída do verificador validada pelo schema."""
    verificadas: dict[str, str] = Field(default_factory=dict)
    """Nota → sha256 do arquivo quando foi verificada pela última vez."""
    erro: str | None = None
    aprovacao: Aprovacao | None = None


# --- staging ---------------------------------------------------------------------------------------------------


def pasta_do_lote(raiz: Path, lote: str) -> Path:
    if not _NOME_DO_LOTE.match(lote):
        raise LoteInvalido(f"nome de Lote inválido: {lote!r} (esperado <area>-NNN)")
    return raiz / PASTA_STAGING / lote


def ler_estado(staging: Path) -> Estado:
    caminho = staging / ARQUIVO_ESTADO
    if not caminho.is_file():
        raise LoteInvalido(f"Lote não encontrado (sem {ARQUIVO_ESTADO}): {staging}")
    try:
        return Estado.model_validate_json(caminho.read_text(encoding="utf-8"))
    except ValidationError as erro:
        raise LoteInvalido(f"{caminho}: estado ilegível: {erro}") from erro


def _gravar_atomico(caminho: Path, texto: str) -> None:
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(texto, encoding="utf-8")
    os.replace(temporario, caminho)


def gravar_estado(staging: Path, estado: Estado) -> None:
    """Grava `estado.json` e regrava as cópias `verificacao-N.json` (as que sobram de outra rodada saem)."""
    _gravar_atomico(staging / ARQUIVO_ESTADO, estado.model_dump_json(indent=2) + "\n")
    for caminho in staging.glob("verificacao-*.json"):
        m = _COPIA_DA_VERIFICACAO.match(caminho.name)
        if m and int(m.group("rodada")) not in estado.verificacoes:
            caminho.unlink()
    for rodada, verificacao in estado.verificacoes.items():
        _gravar_atomico(staging / f"verificacao-{rodada}.json", verificacao.model_dump_json(indent=2) + "\n")


def proximo_numero(raiz: Path, area: str) -> int:
    """Próximo NNN da área: maior entre as pastas de `_lotes/` e o `lote` das notas do Vault, mais 1.

    Olhar também o Vault evita reaproveitar o nome de um Lote já aprovado cuja pasta de staging foi apagada.
    """
    numeros = [0]
    pasta = raiz / PASTA_STAGING
    candidatos = [p.name for p in pasta.iterdir() if p.is_dir()] if pasta.is_dir() else []
    candidatos += [lote for n in listar_notas(raiz) if isinstance(lote := n.meta.get("lote"), str)]
    for nome in candidatos:
        m = _NOME_DO_LOTE.match(nome)
        if m and m.group("area") == area:
            numeros.append(int(m.group("numero")))
    return max(numeros) + 1


def separar_topicos(texto: str) -> tuple[str, ...]:
    return tuple(t.strip() for t in texto.split(";") if t.strip())


def _pedido_md(estado: Estado) -> str:
    topicos = "\n".join(f"- {t}" for t in estado.topicos)
    return (
        f"# Pedido do Lote {estado.lote}\n\n- Área: {estado.area}\n- Data do pedido: {estado.hoje.isoformat()}\n\n"
        f"## Tópicos\n\n{topicos}\n"
    )


def criar_lote(raiz: Path, area: str, topicos: Sequence[str], *, hoje: date) -> Path:
    """Cria `_lotes/<area>-NNN/` com `pedido.md` e `estado.json`; exige árvore git limpa fora de `_lotes/`."""
    if area not in AREAS:
        raise LoteInvalido(f"área desconhecida: {area!r} (áreas: {', '.join(AREAS)})")
    topicos = tuple(t.strip() for t in topicos if t.strip())
    if not topicos:
        raise LoteInvalido("o pedido precisa de ao menos um tópico")
    guarda.exigir_arvore_limpa(raiz)
    numero = proximo_numero(raiz, area)
    while True:
        lote = f"{area}-{numero:03d}"
        staging = pasta_do_lote(raiz, lote)
        try:
            staging.mkdir(parents=True)
        except FileExistsError:
            numero += 1
            continue
        break
    estado = Estado(lote=lote, area=area, topicos=topicos, hoje=hoje)
    (staging / PASTA_LOG).mkdir()
    (staging / ARQUIVO_PEDIDO).write_text(_pedido_md(estado), encoding="utf-8")
    gravar_estado(staging, estado)
    return staging


def notas_do_lote(raiz: Path, staging: Path) -> list[Nota]:
    """Notas do staging (sem pedido, relatório e notas do curador), com o mesmo filtro do leitor do Vault."""
    staging = staging.resolve()
    return [n for n in listar_notas(raiz, incluir_staging=True) if n.caminho.resolve().is_relative_to(staging)]


def sha(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


# --- análise ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SituacaoNota:
    """Uma nota do Lote: a verificação mais recente e todas as pendências (calculadas em `analisar`)."""

    nome: str
    caminho: Path
    verificacao: VerificacaoNota | None
    pendencias: tuple[Pendencia, ...]

    @property
    def pendente(self) -> bool:
        return bool(self.pendencias)


@dataclass(frozen=True)
class Analise:
    notas: tuple[SituacaoNota, ...]
    problemas: tuple[Problema, ...]
    """Todos os problemas da integridade simulada (das notas do Lote e gerais)."""
    problemas_gerais: tuple[Problema, ...]
    """Os que não são de uma nota do Lote (ex.: num mapa)."""

    @property
    def sem_pendencias(self) -> bool:
        return not any(s.pendente for s in self.notas) and not self.problemas_gerais


def verificacao_atual(estado: Estado) -> dict[str, VerificacaoNota]:
    """A verificação mais recente de cada nota (a reverificação sobrepõe a primeira), lida de `Estado`."""
    atual: dict[str, VerificacaoNota] = {}
    for rodada in sorted(estado.verificacoes):
        atual.update(estado.verificacoes[rodada].por_nome())
    return atual


def _nao_verificada(nota: Nota, verificacao: VerificacaoNota | None, estado: Estado) -> Pendencia | None:
    if verificacao is None or nota.nome not in estado.verificadas:
        texto = "nota sem verificação (ausente da resposta do verificador ou verificação falhou)"
    elif estado.verificadas[nota.nome] != sha(nota.caminho):
        texto = "nota alterada depois da última verificação"
    else:
        return None
    return Pendencia(tipo="nao_verificada", texto=texto)


def _plano(raiz: Path, notas: Sequence[Nota], lote: str) -> tuple[list[Movimento], dict[str, str]]:
    """Movimentos das notas com destino válido e o erro de destino das outras."""
    try:
        return planejar(raiz, notas, lote), {}
    except DestinoInvalido as erro:
        validas = [n for n in notas if n.nome not in erro.erros]
        return (planejar(raiz, validas, lote) if validas else []), erro.erros


def analisar(raiz: Path, staging: Path, estado: Estado) -> Analise:
    """Junta, por nota do Lote, a verificação mais recente, a integridade simulada e o destino em pendências."""
    notas = notas_do_lote(raiz, staging)
    verificacoes = verificacao_atual(estado)
    movimentos, erros_de_destino = _plano(raiz, notas, estado.lote)
    problemas = tuple(simular(raiz, movimentos)) if movimentos else ()
    dono = {m.destino.as_posix(): m.nome for m in movimentos}
    por_nota: defaultdict[str, list[Problema]] = defaultdict(list)
    gerais: list[Problema] = []
    for problema in problemas:
        if problema.onde in dono:
            por_nota[dono[problema.onde]].append(problema)
        else:
            gerais.append(problema)
    situacoes = []
    for nota in sorted(notas, key=lambda n: n.nome):
        verificacao = verificacoes.get(nota.nome)
        nao_verificada = _nao_verificada(nota, verificacao, estado)
        pendencias = (
            *([nao_verificada] if nao_verificada else []),
            *(verificacao.pendencias() if verificacao else ()),
            *(Pendencia.de_problema(p) for p in por_nota[nota.nome]),
            *([Pendencia(tipo="destino", texto=erros_de_destino[nota.nome])] if nota.nome in erros_de_destino else []),
        )
        situacoes.append(SituacaoNota(nota.nome, nota.caminho, verificacao, pendencias))
    return Analise(tuple(situacoes), problemas, tuple(gerais))
