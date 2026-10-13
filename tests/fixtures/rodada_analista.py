"""Área de teste das Rodadas do analista (`mercado.rodada`): base sintética apta, repositório git com o Vault limpo
das fixtures em `knowledge/` e a Versão v001 congelada (commit + tag), mais o roteiro do Claude falso por Data de
decisão.

Na base sintética, o Treino tem os 60 pregões do brinquedo (2012): a Rodada amostrada decide em `DATAS`
(`P[3::10]`). O roteiro "normal" abre PETR4 (no Universo dos três meses) na 1ª Data com stop/alvo largos e prazo
longo, mantém a posição nas seguintes e, na 3ª, responde duas vezes fora do Universo (sem novas posições).
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fakes.repo_git import git, iniciar_repo
from fixtures import base_sintetica as s
from fixtures import mercado_brinquedo as b
from fixtures.prompt_analista import prompt_secionado

from mercado.analista.versao import congelar_versao, nova_versao
from mercado.rodada import orquestrador as o
from mercado.rodada.ambiente import Ambiente

FIXTURES = Path(__file__).resolve().parent
P = b.PREGOES
DATAS = (P[3], P[13], P[23], P[33], P[43], P[53])
"""As Datas de decisão da Rodada amostrada do Treino na base sintética."""
TESE = f"{DATAS[0].isoformat()}-1-PETR4"
PEDIDO = o.PedidoRodada(versao="v001", split="treino", tipo="amostrada")
LIMITE = {"is_error": True, "resultado": "Claude AI usage limit reached|1760000000"}
"""Resposta do Claude falso que bate no limite de uso do plano (pausa)."""


def preparar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, notas_extras: Mapping[str, str] | None = None
) -> dict[str, Path]:
    """A área: `dados/` (base sintética apta), `repo/` (Vault limpo, mais as `notas_extras` (caminho em
    `knowledge/` → texto), + `versoes/v001` congelada com elas)."""
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))
    s.gravar(tmp_path / "dados")
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURES / "vault" / "limpo", repo / "knowledge")
    for caminho, texto in (notas_extras or {}).items():
        (repo / "knowledge" / caminho).write_text(texto, encoding="utf-8")
    iniciar_repo(repo)
    prompt = tmp_path / "prompt.md"
    prompt.write_text(prompt_secionado(), encoding="utf-8")
    nova_versao(repo / "versoes", prompt=prompt, modelo="sonnet", esforco="low")
    congelar_versao("v001", repo / "versoes", vault=repo / "knowledge")
    return {"raiz": tmp_path, "repo": repo, "dados": tmp_path / "dados"}


def ambiente(area: dict[str, Path], runs: str = "runs") -> Ambiente:
    raiz = area["raiz"]
    return Ambiente(
        runs=raiz / runs,
        versoes=area["repo"] / "versoes",
        vault=area["repo"] / "knowledge",
        copias=raiz / "copias",
        runs_backtest=raiz / "runs_backtest",
        repo=area["repo"],
    )


def decisao(revisao: list[dict[str, Any]] | None = None, novas: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"versao": 1, "cenario": "Cenário de teste.", "revisao": revisao or [], "novas": novas or [],
            "notas_vault": []}  # fmt: skip


def nova(ativo: str = "PETR4") -> dict[str, Any]:
    return {
        "instrumento": "acao", "ativo": ativo, "series": [], "stop": 5.0, "alvo": 100.0,
        "referencia_gatilho": "objeto", "conviccao": 3, "prazo_pregoes": 500, "tese": "tese de teste",
        "invalidacao": "fechar abaixo do stop",
    }  # fmt: skip


MANTER = {"id_posicao": TESE, "acao": "manter", "justificativa": "tese de pé"}


def passo(d: date, **campos: Any) -> dict[str, Any]:
    """Um passo do Claude falso que só casa com o prompt da Data `d` (1ª ou nova tentativa)."""
    return {"quando": {"prompt_contem": f"Data de decisão: {d.isoformat()}."}, **campos}


def roteiro_normal(d: date) -> list[dict[str, Any]]:
    if d == DATAS[0]:
        return [passo(d, json=decisao(novas=[nova()]))]
    if d == DATAS[2]:
        fora = decisao(revisao=[MANTER], novas=[nova("XPTO3")])
        return [passo(d, json=fora), passo(d, json=fora)]
    return [passo(d, json=decisao(revisao=[MANTER]))]


def roteiro(*extras_antes: dict[str, Any]) -> list[dict[str, Any]]:
    """O roteiro normal de todas as Datas; os passos extras (casados pela data) vêm antes dos da mesma data."""
    return [*extras_antes, *(p for d in DATAS for p in roteiro_normal(d))]


def datas_das_chamadas(chamadas: list[dict[str, Any]]) -> list[str]:
    """A Data de decisão de cada chamada registrada pelo Claude falso, na ordem."""
    return [c["prompt"].split(".")[0].removeprefix("Data de decisão: ") for c in chamadas]


def commitar(repo: Path, mensagem: str) -> None:
    """Commit de tudo o que mudou no repositório da área (ex.: o Vault no meio de uma Rodada)."""
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", mensagem)
