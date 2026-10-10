"""Fixtures compartilhadas: todo teste offline usa o Claude Code falso (`tests/fakes/claude_fake.py`).

Fora dos testes `-m llm`, `MERCADO_CLAUDE_BIN` aponta sempre para o falso, então nenhum teste offline consegue
chamar o `claude` real por engano (sem roteiro, o falso sai com código 3). A fixture `claude_falso` escreve o
roteiro e lê as chamadas registradas.
"""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path
from typing import Any

import pytest
from fakes.claude_fake import VARIAVEL_ROTEIRO

from mercado.config import VARIAVEL_CLAUDE_BIN

CLAUDE_FAKE = Path(__file__).parent / "fakes" / "claude_fake.py"
CLAUDE_FAKE_ARGV = [sys.executable, str(CLAUDE_FAKE)]
"""Comando do falso (o que `MERCADO_CLAUDE_BIN` aponta nos testes offline)."""


@pytest.fixture(autouse=True)
def _claude_falso_por_padrao(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("llm") is not None:
        return
    monkeypatch.setenv(VARIAVEL_CLAUDE_BIN, shlex.join(CLAUDE_FAKE_ARGV))
    monkeypatch.delenv(VARIAVEL_ROTEIRO, raising=False)


@pytest.fixture
def claude_fake_argv() -> list[str]:
    """Comando do falso como lista (para `ExecutorClaude(binario=...)` e para comparar com `binario_claude()`)."""
    return list(CLAUDE_FAKE_ARGV)


class ClaudeFalso:
    """Roteiro do falso (`passos`, ver o docstring de `claude_fake.py`) e as chamadas que ele recebeu."""

    def __init__(self, roteiro: Path) -> None:
        self.roteiro = roteiro

    def passos(self, *passos: dict[str, Any]) -> None:
        """Troca o roteiro e recomeça a contagem dos passos usados (as chamadas registradas continuam)."""
        self.roteiro.write_text(json.dumps({"passos": list(passos)}, ensure_ascii=False), encoding="utf-8")
        self.roteiro.with_name(self.roteiro.name + ".estado").unlink(missing_ok=True)

    def chamadas(self) -> list[dict[str, Any]]:
        registro = self.roteiro.with_name(self.roteiro.name + ".chamadas.jsonl")
        if not registro.exists():
            return []
        return [json.loads(linha) for linha in registro.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def claude_falso(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ClaudeFalso:
    pasta = tmp_path / "_claude_falso"
    pasta.mkdir()
    falso = ClaudeFalso(pasta / "roteiro.json")
    falso.passos()
    monkeypatch.setenv(VARIAVEL_ROTEIRO, str(falso.roteiro))
    return falso
