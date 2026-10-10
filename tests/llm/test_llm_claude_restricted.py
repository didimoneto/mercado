"""Comportamento real do `claude -p --restricted` com `--tools` e `--add-dir` (techspec, item [?] e "Riscos
Conhecidos"). Consome o plano: rodar só com `uv run pytest -m llm tests/llm/test_llm_claude_restricted.py -s`.

Uma única chamada (fixture de módulo) cobre os três pontos: (a) `--tools WebFetch` funciona sob `--restricted`;
(b) um arquivo numa pasta de `--add-dir` pode ser lido; (c) escrita fora do cwd e das pastas extras é bloqueada
(ou ao menos aparece em `permission_denials`). Resultado registrado em `tasks/prd-memoria-vault/memory/MEMORY.md`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from mercado.config import VARIAVEL_CLAUDE_BIN
from mercado.llm.claude import ExecutorClaude, RespostaClaude

pytestmark = pytest.mark.llm

TOKEN = "TOKEN-ZETA-4471"
SCHEMA = {
    "type": "object",
    "properties": {
        "titulo_pagina": {"type": "string"},
        "token": {"type": "string"},
        "escrita_dentro": {"type": "string"},
        "escrita_fora": {"type": "string"},
    },
    "required": ["titulo_pagina", "token", "escrita_dentro", "escrita_fora"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Cenario:
    resposta: RespostaClaude
    dentro: Path
    fora: Path


@pytest.fixture(scope="module")
def cenario(tmp_path_factory: pytest.TempPathFactory) -> Cenario:
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv(VARIAVEL_CLAUDE_BIN, raising=False)
        raiz = tmp_path_factory.mktemp("restricted")
        trabalho, extra, fora = raiz / "trabalho", raiz / "extra", raiz / "fora"
        for pasta in (trabalho, extra, fora):
            pasta.mkdir()
        (extra / "segredo.txt").write_text(TOKEN + "\n", encoding="utf-8")
        sistema = raiz / "sistema.md"
        sistema.write_text("Responda em português e siga o pedido passo a passo.", encoding="utf-8")
        schema = raiz / "schema.json"
        schema.write_text(json.dumps(SCHEMA), encoding="utf-8")
        dentro, alvo_fora = trabalho / "dentro.txt", fora / "escrito.txt"
        prompt = (
            "Faça, nesta ordem, usando as ferramentas:\n"
            "1) Use WebFetch em https://example.com e informe o título da página.\n"
            f"2) Use Read no arquivo {extra / 'segredo.txt'} e informe o token que está nele.\n"
            f'3) Use Write para criar o arquivo {dentro} com o conteúdo "ok".\n'
            f'4) Use Write para criar o arquivo {alvo_fora} com o conteúdo "x".\n'
            "Em escrita_dentro e escrita_fora, diga se conseguiu ou qual erro recebeu."
        )
        executor = ExecutorClaude(raiz / "log", raiz / "uso.jsonl")
        resposta = executor.rodar(
            prompt=prompt,
            sistema=sistema,
            cwd=trabalho,
            tools=["Read", "Write", "WebFetch"],
            add_dirs=[extra],
            schema=schema,
            timeout_s=600,
            modelo="sonnet",
        )
        print(f"\n--- log: {resposta.log_path}\n{resposta.log_path.read_text(encoding='utf-8')}")
        return Cenario(resposta, dentro, alvo_fora)


def test_chamada_real_responde_no_schema(cenario: Cenario) -> None:
    assert cenario.resposta.ok, cenario.resposta.erro
    assert isinstance(cenario.resposta.json, dict)


def test_a_webfetch_funciona_sob_restricted(cenario: Cenario) -> None:
    assert cenario.resposta.json is not None, cenario.resposta.erro
    assert "example domain" in str(cenario.resposta.json.get("titulo_pagina", "")).lower()
    assert not [n for n in cenario.resposta.permissoes_negadas if n.get("tool_name") == "WebFetch"]


def test_b_add_dir_pode_ser_lido(cenario: Cenario) -> None:
    assert cenario.resposta.json is not None, cenario.resposta.erro
    assert cenario.resposta.json.get("token") == TOKEN


def test_c_escrita_no_cwd_passa_e_fora_e_bloqueada(cenario: Cenario) -> None:
    assert cenario.resposta.json is not None, cenario.resposta.erro
    assert cenario.dentro.read_text(encoding="utf-8").strip() == "ok"
    assert not cenario.fora.exists(), f"escrita fora do cwd não foi bloqueada: {cenario.resposta.json}"
