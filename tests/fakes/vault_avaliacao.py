"""Vault mínimo, Banco de perguntas e passos do Claude falso para os testes da avaliação (`mercado.vault.avaliacao`).

O Vault é o de `fakes.vault_lote.montar_repo` (repositório git temporário, nota aprovada `opcao` em derivativos)
com um Caso aprovado conhecido só em `CASO_DATA` (`caso-corrida-do-niquel`): numa avaliação com `D <= CASO_DATA`
ele fica fora da cópia que o respondedor lê.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from fakes.repo_git import escrever, git
from fakes.vault_lote import caso, montar_repo

D = "2026-10-09"
CASO = "caso-corrida-do-niquel"
CASO_DATA = "2026-10-09"
"""O Caso fica conhecido em D: a visibilidade é estrita (`data_conhecimento < D`), então ele é oculto em D."""


def montar_vault(tmp_path: Path) -> Path:
    """Vault mínimo commitado com a nota `opcao` (visível) e o Caso oculto em `D`; devolve a raiz do Vault."""
    vault = montar_repo(tmp_path)
    texto = caso("Corrida do niquel", data=CASO_DATA, lote="derivativos-002").replace("rascunho", "aprovada")
    escrever(vault, f"casos/{CASO}.md", texto)
    git(vault.parent, "add", "-A")
    git(vault.parent, "commit", "-q", "-m", "caso")
    return vault


def pergunta(id_: str, area: str = "derivativos", *, aprovada: bool = True, **extra: Any) -> dict[str, Any]:
    return {
        "id": id_,
        "area": area,
        "pergunta": f"O que é {id_}?",
        "resposta_esperada": f"Gabarito secreto de {id_}.",
        "aprovada_por_usuario": aprovada,
        **extra,
    }


def gravar_banco(pasta: Path, *perguntas: dict[str, Any]) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / "perguntas.yaml"
    dados = {"perguntas": list(perguntas)}
    caminho.write_text(yaml.safe_dump(dados, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return caminho


def resposta(texto: str = "Resposta do Vault.", *notas: str, encontrado: bool = True) -> dict[str, Any]:
    return {"resposta": texto, "encontrado": encontrado, "notas_usadas": list(notas)}


def julgamento(
    *, correta: bool = True, nota_relevante: bool = True, justificativa: str = "ok", lacuna: str = ""
) -> dict[str, Any]:
    return {"correta": correta, "nota_relevante": nota_relevante, "justificativa": justificativa, "lacuna": lacuna}


def respondedor(id_: str, saida: dict[str, Any], **extra: Any) -> dict[str, Any]:
    """Passo do respondedor para a pergunta `id_` (casa pelo texto da pergunta de `pergunta(id_)`)."""
    return {"quando": {"sistema": "respondedor", "prompt_contem": f"O que é {id_}?"}, "json": saida, **extra}


def juiz(id_: str, saida: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"quando": {"sistema": "juiz", "prompt_contem": f"O que é {id_}?"}, "json": saida, **extra}
