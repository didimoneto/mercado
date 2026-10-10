"""Executor + Claude falso escrevendo arquivos: o que a guarda de escrita do lote (Tarefa 5.0) vai receber."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from mercado.llm.claude import ExecutorClaude

if TYPE_CHECKING:
    from conftest import ClaudeFalso


@pytest.fixture
def area(tmp_path: Path) -> dict[str, Path]:
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    for nome in ("curador", "verificador"):
        (prompts / f"{nome}.md").write_text(f"Você é o {nome}.", encoding="utf-8")
    schema = tmp_path / "verificacao.json"
    schema.write_text('{"type": "object", "required": ["notas"]}', encoding="utf-8")
    vault = tmp_path / "knowledge"
    (vault / "derivativos").mkdir(parents=True)
    (vault / "derivativos" / "opcao.md").write_text("# Opção\n", encoding="utf-8")
    staging = vault / "_lotes" / "derivativos-001"
    staging.mkdir(parents=True)
    return {"prompts": prompts, "schema": schema, "vault": vault, "staging": staging, "raiz": tmp_path}


def test_curador_escreve_no_staging_e_verificador_devolve_json(
    area: dict[str, Path], claude_falso: ClaudeFalso
) -> None:
    claude_falso.passos(
        {"quando": {"sistema": "verificador"}, "json": {"notas": [{"nome": "delta", "recomendacao": "aprovar"}]}},
        {
            "quando": {"sistema": "curador"},
            "escrever": {"delta.md": "---\ntipo: conceito\n---\n# Delta\n", "notas-do-curador.md": "1 nota"},
            "resultado": "escrevi 1 nota",
        },
    )
    executor = ExecutorClaude(area["staging"] / "log", area["staging"] / "uso.jsonl")
    curador = executor.rodar(
        prompt="lote de derivativos: delta",
        sistema=area["prompts"] / "curador.md",
        cwd=area["staging"],
        tools=["Read", "Write", "Edit", "Glob", "Grep"],
        add_dirs=[area["vault"]],
    )
    verificador = executor.rodar(
        prompt="verifique o lote",
        sistema=area["prompts"] / "verificador.md",
        cwd=area["staging"],
        tools=["Read", "Glob", "Grep"],
        schema=area["schema"],
    )

    assert curador.ok and curador.resultado == "escrevi 1 nota"
    assert (area["staging"] / "delta.md").read_text(encoding="utf-8").startswith("---\ntipo: conceito")
    assert (area["staging"] / "notas-do-curador.md").is_file()
    assert verificador.ok and verificador.json == {"notas": [{"nome": "delta", "recomendacao": "aprovar"}]}

    chamadas = claude_falso.chamadas()
    assert [c["sistema"] for c in chamadas] == ["curador", "verificador"]
    assert chamadas[0]["opcoes"]["add_dir"] == [str(area["vault"].resolve())]
    assert chamadas[0]["opcoes"]["restricted"] is True
    assert chamadas[1]["opcoes"]["json_schema"] is not None
    assert sorted(p.name for p in (area["staging"] / "log").glob("*.log")) == [
        "001-curador-t1.log",
        "002-verificador-t1.log",
    ]
    assert len((area["staging"] / "uso.jsonl").read_text(encoding="utf-8").splitlines()) == 2


def test_escrita_fora_do_cwd_acontece_e_fica_para_a_guarda(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    """O falso simula um agente que escapa do cwd: o executor não esconde isso, a guarda via git detecta."""
    claude_falso.passos(
        {"escrever": {"ok.md": "dentro", "../../derivativos/opcao.md": "adulterada"}, "permission_denials": []}
    )
    executor = ExecutorClaude(area["raiz"] / "log", area["raiz"] / "uso.jsonl")
    resposta = executor.rodar(
        prompt="p", sistema=area["prompts"] / "curador.md", cwd=area["staging"], tools=["Read", "Write"]
    )
    assert resposta.ok
    assert (area["staging"] / "ok.md").is_file()
    assert (area["vault"] / "derivativos" / "opcao.md").read_text(encoding="utf-8") == "adulterada"


def test_escrita_negada_pelo_cli_aparece_em_permissoes_negadas(
    area: dict[str, Path], claude_falso: ClaudeFalso
) -> None:
    negacao = {"tool_name": "Write", "tool_use_id": "t1", "tool_input": {"file_path": "/etc/x", "content": "y"}}
    claude_falso.passos({"resultado": "não consegui escrever fora", "permission_denials": [negacao]})
    executor = ExecutorClaude(area["raiz"] / "log", area["raiz"] / "uso.jsonl")
    resposta = executor.rodar(prompt="p", sistema=area["prompts"] / "curador.md", cwd=area["staging"], tools=["Write"])
    assert resposta.ok
    assert resposta.permissoes_negadas == [negacao]


def test_falha_no_meio_de_um_lote_nao_derruba_os_proximos(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    claude_falso.passos({"saida_bruta": "x"}, {"saida_bruta": "y"}, {"resultado": "próximo item"})
    executor = ExecutorClaude(area["raiz"] / "log", area["raiz"] / "uso.jsonl")
    sistema = area["prompts"] / "verificador.md"
    primeira = executor.rodar(prompt="nota 1", sistema=sistema, cwd=area["staging"], tools=["Read"])
    segunda = executor.rodar(prompt="nota 2", sistema=sistema, cwd=area["staging"], tools=["Read"])
    assert not primeira.ok and primeira.tentativas == 2
    assert segunda.ok and segunda.resultado == "próximo item"
