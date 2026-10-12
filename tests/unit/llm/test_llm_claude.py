"""Executor headless do Claude Code (`mercado.llm.claude`): linha de comando, parse, timeout, retry e logs.

Todas as chamadas vão para o Claude falso (`tests/fakes/claude_fake.py`, via `tests/conftest.py`).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import signal
import threading
import time
from dataclasses import fields
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

import mercado.llm.claude as modulo_claude
from mercado.config import VARIAVEL_CLAUDE_BIN
from mercado.llm.claude import (
    CAMPOS_DE_USO,
    TIMEOUT_PADRAO_S,
    Execucao,
    ExecutorClaude,
    RespostaClaude,
    SaidaInterpretada,
    binario_claude,
    interpretar_execucao,
    interpretar_saida,
    montar_comando,
    reservar_numero,
)

if TYPE_CHECKING:
    from conftest import ClaudeFalso

BIN = ["claude"]


@pytest.fixture
def sistema(tmp_path: Path) -> Path:
    arquivo = tmp_path / "prompts" / "curador.md"
    arquivo.parent.mkdir()
    arquivo.write_text("Você é o curador.", encoding="utf-8")
    return arquivo


@pytest.fixture
def schema(tmp_path: Path) -> Path:
    arquivo = tmp_path / "verificacao.json"
    arquivo.write_text('{\n  "type": "object",\n  "required": ["ok"]\n}\n', encoding="utf-8")
    return arquivo


@pytest.fixture
def executor(tmp_path: Path) -> ExecutorClaude:
    return ExecutorClaude(tmp_path / "log", tmp_path / "uso.jsonl")


@pytest.fixture
def cwd(tmp_path: Path) -> Path:
    pasta = tmp_path / "trabalho"
    pasta.mkdir()
    return pasta


def _opcao(argv: list[str], nome: str) -> str:
    return argv[argv.index(nome) + 1]


def _usos(tmp_path: Path) -> list[dict[str, Any]]:
    return [json.loads(linha) for linha in (tmp_path / "uso.jsonl").read_text(encoding="utf-8").splitlines()]


# --- linha de comando ---------------------------------------------------------------------------------------


def test_comando_basico_restrito_com_tools_e_sistema(sistema: Path) -> None:
    argv = montar_comando(BIN, sistema=sistema, tools=["Read", "Glob", "Grep"])
    assert argv[:2] == ["claude", "-p"]
    assert _opcao(argv, "--output-format") == "json"
    assert "--restricted" in argv
    assert _opcao(argv, "--tools") == "Read,Glob,Grep"
    assert _opcao(argv, "--allowedTools") == "Read,Glob,Grep"
    assert _opcao(argv, "--permission-mode") == "dontAsk"
    assert _opcao(argv, "--permission-prompts") == "none"
    assert "--strict-mcp-config" in argv
    assert "--no-session-persistence" in argv
    assert _opcao(argv, "--append-system-prompt-file") == str(sistema.resolve())
    assert "--json-schema" not in argv
    assert "--add-dir" not in argv
    assert "--model" not in argv


def test_sem_restricted_mantem_tools_explicitos(sistema: Path) -> None:
    """Fallback da techspec ("Riscos Conhecidos"): `--allowedTools` explícito sem `--restricted`."""
    argv = montar_comando(BIN, sistema=sistema, tools=["Read"], restricted=False)
    assert "--restricted" not in argv
    assert _opcao(argv, "--tools") == "Read"
    assert _opcao(argv, "--allowedTools") == "Read"


def test_sem_tools_desliga_todos(sistema: Path) -> None:
    argv = montar_comando(BIN, sistema=sistema, tools=[])
    assert _opcao(argv, "--tools") == ""
    assert "--allowedTools" not in argv


@pytest.mark.parametrize("ruim", ["Read,Write", "Read Write", "", "Bash(git *)"])
def test_nome_de_tool_invalido_e_recusado(sistema: Path, ruim: str) -> None:
    with pytest.raises(ValueError, match="tool"):
        montar_comando(BIN, sistema=sistema, tools=[ruim])


def test_schema_vai_em_linha_compacto(sistema: Path, schema: Path) -> None:
    argv = montar_comando(BIN, sistema=sistema, tools=["Read"], schema=schema)
    texto = _opcao(argv, "--json-schema")
    assert json.loads(texto) == {"type": "object", "required": ["ok"]}
    assert "\n" not in texto


def test_schema_invalido_e_recusado(sistema: Path, tmp_path: Path) -> None:
    ruim = tmp_path / "ruim.json"
    ruim.write_text("{nao", encoding="utf-8")
    with pytest.raises(ValueError, match="ruim.json"):
        montar_comando(BIN, sistema=sistema, tools=["Read"], schema=ruim)


def test_schema_precisa_ser_objeto(sistema: Path, tmp_path: Path) -> None:
    ruim = tmp_path / "lista.json"
    ruim.write_text("[1]", encoding="utf-8")
    with pytest.raises(ValueError, match="objeto"):
        montar_comando(BIN, sistema=sistema, tools=["Read"], schema=ruim)


def test_add_dirs_absolutos_um_por_opcao(sistema: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    monkeypatch.chdir(tmp_path)
    argv = montar_comando(BIN, sistema=sistema, tools=["Read"], add_dirs=[Path("a"), tmp_path / "b"])
    indices = [i for i, x in enumerate(argv) if x == "--add-dir"]
    assert [argv[i + 1] for i in indices] == [str(tmp_path / "a"), str(tmp_path / "b")]


def test_add_dir_inexistente_e_recusado(sistema: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="nao-existe"):
        montar_comando(BIN, sistema=sistema, tools=["Read"], add_dirs=[tmp_path / "nao-existe"])


def test_sistema_inexistente_e_recusado(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="sumiu.md"):
        montar_comando(BIN, sistema=tmp_path / "sumiu.md", tools=["Read"])


def test_modelo_opcional(sistema: Path) -> None:
    argv = montar_comando(BIN, sistema=sistema, tools=["Read"], modelo="sonnet")
    assert _opcao(argv, "--model") == "sonnet"


def test_binario_vem_da_variavel_com_argumentos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(VARIAVEL_CLAUDE_BIN, "/usr/bin/python3 '/x y/claude_fake.py'")
    assert binario_claude() == ["/usr/bin/python3", "/x y/claude_fake.py"]


def test_binario_padrao_e_claude_do_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(VARIAVEL_CLAUDE_BIN)
    assert binario_claude() == ["claude"]
    monkeypatch.setenv(VARIAVEL_CLAUDE_BIN, "   ")
    assert binario_claude() == ["claude"]


def test_testes_offline_usam_o_falso(claude_fake_argv: list[str]) -> None:
    assert binario_claude() == claude_fake_argv


# --- parse da saída -----------------------------------------------------------------------------------------


def _saida(**extra: Any) -> str:
    base: dict[str, Any] = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "feito",
        "num_turns": 2,
        "duration_ms": 900,
        "total_cost_usd": 0.12,
        "usage": {"input_tokens": 10, "output_tokens": 5},
        "session_id": "s",
    }
    base.update(extra)
    return json.dumps(base)


def test_interpreta_sucesso_com_uso() -> None:
    saida = interpretar_saida(_saida(), com_schema=False)
    assert saida.erro is None
    assert saida.resultado == "feito"
    assert saida.json is None
    assert saida.uso == {
        "usage": {"input_tokens": 10, "output_tokens": 5},
        "total_cost_usd": 0.12,
        "num_turns": 2,
        "duration_ms": 900,
    }
    assert saida.permissoes_negadas == []


def test_interpreta_structured_output_com_schema() -> None:
    saida = interpretar_saida(_saida(structured_output={"ok": True}), com_schema=True)
    assert saida.erro is None
    assert saida.json == {"ok": True}


def test_com_schema_sem_structured_output_e_json_invalido() -> None:
    saida = interpretar_saida(_saida(), com_schema=True)
    assert saida.erro is not None and "structured_output" in saida.erro
    assert saida.resultado is None and saida.json is None


def test_com_schema_structured_output_nao_objeto_e_json_invalido() -> None:
    saida = interpretar_saida(_saida(structured_output="texto"), com_schema=True)
    assert saida.erro is not None and saida.json is None


@pytest.mark.parametrize("stdout", ["", "não é json", "[1, 2]", '{"type": "result"', '"texto"'])
def test_stdout_que_nao_e_objeto_json_e_invalido(stdout: str) -> None:
    saida = interpretar_saida(stdout, com_schema=False)
    assert saida.erro is not None and "JSON" in saida.erro
    assert saida.uso == {} and saida.permissoes_negadas == []


def test_ultima_linha_json_e_aceita_depois_de_avisos() -> None:
    """O CLI pode imprimir avisos antes do objeto final; vale a última linha que é um objeto `type: result`."""
    saida = interpretar_saida("aviso qualquer\n" + _saida(), com_schema=False)
    assert saida.erro is None and saida.resultado == "feito"


def test_is_error_e_erro_de_processo() -> None:
    saida = interpretar_saida(_saida(is_error=True, subtype="error_max_turns", result="estourou"), com_schema=False)
    assert saida.erro is not None and "error_max_turns" in saida.erro
    assert saida.uso["num_turns"] == 2


def test_permissoes_negadas_ficam_na_resposta() -> None:
    negacao = {"tool_name": "Write", "tool_use_id": "t1", "tool_input": {"file_path": "/fora/x"}}
    saida = interpretar_saida(_saida(permission_denials=[negacao]), com_schema=False)
    assert saida.erro is None
    assert saida.permissoes_negadas == [negacao]


# --- uma tentativa inteira (sem subprocesso) ------------------------------------------------------------------


def _execucao(codigo: int | None = 0, stdout: str = "", stderr: str = "", erro: str | None = None) -> Execucao:
    return Execucao(codigo=codigo, stdout=stdout, stderr=stderr, duracao=0.1, erro=erro)


def test_execucao_ok_e_a_saida_interpretada() -> None:
    saida = interpretar_execucao(_execucao(stdout=_saida()), com_schema=False)
    assert saida.erro is None and saida.resultado == "feito"


def test_erro_antes_do_parse_ignora_o_stdout() -> None:
    saida = interpretar_execucao(_execucao(None, stdout=_saida(), erro="timeout após 0.3 s"), com_schema=False)
    assert saida.erro == "timeout após 0.3 s"
    assert saida.resultado is None and saida.uso == {}


def test_codigo_nao_zero_com_is_error_junta_erro_interpretado_e_stderr() -> None:
    stdout = _saida(is_error=True, subtype="error_during_execution", result="limite", num_turns=4)
    saida = interpretar_execucao(_execucao(1, stdout=stdout, stderr="ruído\n"), com_schema=False)
    assert saida.erro == "processo saiu com código 1: erro do Claude (error_during_execution): limite | ruído"
    assert saida.uso["num_turns"] == 4


def test_codigo_nao_zero_com_saida_valida_ainda_e_erro() -> None:
    saida = interpretar_execucao(_execucao(2, stdout=_saida(), stderr="aviso"), com_schema=False)
    assert saida.erro == "processo saiu com código 2: aviso"
    assert saida.resultado is None and saida.uso["usage"] == {"input_tokens": 10, "output_tokens": 5}


def test_codigo_nao_zero_sem_stderr_usa_a_cauda_do_stdout() -> None:
    saida = interpretar_execucao(_execucao(3, stdout=_saida()), com_schema=False)
    assert saida.erro is not None and saida.erro.startswith("processo saiu com código 3: ")
    assert "feito" in saida.erro


def test_resposta_de_saida_copia_todos_os_campos_da_saida(tmp_path: Path) -> None:
    saida = SaidaInterpretada(
        resultado="r", json={"a": 1}, uso={"num_turns": 2}, erro="e", permissoes_negadas=[{"tool_name": "Write"}]
    )
    resposta = RespostaClaude.de_saida(saida, duracao=1.5, log_path=tmp_path / "x.log", tentativas=2)
    for campo in fields(SaidaInterpretada):
        assert getattr(resposta, campo.name) == getattr(saida, campo.name), campo.name
    assert (resposta.duracao, resposta.log_path, resposta.tentativas) == (1.5, tmp_path / "x.log", 2)


# --- execução com o falso -----------------------------------------------------------------------------------


def test_rodar_ok_devolve_resposta_e_envia_prompt_pelo_stdin(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, schema: Path, cwd: Path, tmp_path: Path
) -> None:
    claude_falso.passos({"resultado": "pronto", "json": {"ok": True}, "uso": {"input_tokens": 3}})
    prompt = "Escreva --add-dir x e 'aspas'\nsegunda linha"
    resposta = executor.rodar(prompt=prompt, sistema=sistema, cwd=cwd, tools=["Read", "Write"], schema=schema)
    assert isinstance(resposta, RespostaClaude)
    assert resposta.ok and resposta.erro is None
    assert resposta.resultado == "pronto"
    assert resposta.json == {"ok": True}
    assert resposta.uso["usage"] == {"input_tokens": 3}
    assert resposta.tentativas == 1
    assert resposta.duracao > 0
    assert resposta.log_path.is_file() and resposta.log_path.parent == tmp_path / "log"
    [chamada] = claude_falso.chamadas()
    assert chamada["prompt"] == prompt
    assert chamada["cwd"] == str(cwd.resolve())
    assert chamada["sistema"] == "curador"
    assert prompt not in chamada["argv"]
    assert chamada["argv"] == montar_comando([], sistema=sistema, tools=["Read", "Write"], schema=schema)


def test_timeout_padrao_e_30_min() -> None:
    assert TIMEOUT_PADRAO_S == 1800


def test_json_invalido_repete_uma_vez_e_falha_registrada(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path, tmp_path: Path
) -> None:
    claude_falso.passos({"saida_bruta": "lixo 1"}, {"saida_bruta": "lixo 2"}, {"resultado": "não deve chegar"})
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"])
    assert not resposta.ok
    assert resposta.erro is not None and "JSON" in resposta.erro
    assert resposta.tentativas == 2
    assert resposta.resultado is None and resposta.json is None
    assert len(claude_falso.chamadas()) == 2
    usos = _usos(tmp_path)
    assert [u["tentativa"] for u in usos] == [1, 2]
    assert all(u["ok"] is False and "JSON" in u["erro"] for u in usos)


def test_json_invalido_depois_valido_recupera_no_retry(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path, tmp_path: Path
) -> None:
    claude_falso.passos({"saida_bruta": "lixo"}, {"resultado": "segunda"})
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"])
    assert resposta.ok and resposta.resultado == "segunda"
    assert resposta.tentativas == 2
    assert [u["ok"] for u in _usos(tmp_path)] == [False, True]


def test_schema_sem_structured_output_repete(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, schema: Path, cwd: Path
) -> None:
    claude_falso.passos({"resultado": "sem json"}, {"json": {"ok": True}})
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=[], schema=schema)
    assert resposta.ok and resposta.json == {"ok": True} and resposta.tentativas == 2


def test_codigo_de_saida_nao_zero_repete(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path
) -> None:
    claude_falso.passos({"codigo_saida": 1, "stderr": "boom"}, {"codigo_saida": 1, "stderr": "boom de novo"})
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"])
    assert not resposta.ok
    assert resposta.erro is not None and "código 1" in resposta.erro and "boom de novo" in resposta.erro
    assert resposta.tentativas == 2


def test_is_error_repete(executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path) -> None:
    claude_falso.passos({"is_error": True, "resultado": "API Error"}, {"resultado": "ok agora"})
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"])
    assert resposta.ok and resposta.resultado == "ok agora" and resposta.tentativas == 2


def test_codigo_nao_zero_com_is_error_mantem_o_erro_interpretado(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path, tmp_path: Path
) -> None:
    """Com código ≠ 0 e um JSON `is_error`, o erro diz o `subtype`/`result` (e o stderr), não o stdout bruto."""
    passo = {"is_error": True, "resultado": "limite da API", "codigo_saida": 1, "stderr": "ruído"}
    claude_falso.passos(passo, passo)
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"])
    assert not resposta.ok and resposta.tentativas == 2
    assert resposta.erro == (
        "processo saiu com código 1: erro do Claude (error_during_execution): limite da API | ruído"
    )
    assert resposta.uso["num_turns"] == 1
    assert [u["ok"] for u in _usos(tmp_path)] == [False, False]


def test_timeout_nao_repete_e_mata_o_grupo(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path, tmp_path: Path
) -> None:
    marcador = tmp_path / "neto-vivo"
    claude_falso.passos(
        {"dormir_s": 30, "filho_marcador": {"caminho": str(marcador), "apos_s": 0.6}}, {"resultado": "não deve chegar"}
    )
    inicio = time.monotonic()
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"], timeout_s=0.3)
    assert time.monotonic() - inicio < 10
    assert not resposta.ok
    assert resposta.erro is not None and "timeout" in resposta.erro
    assert resposta.tentativas == 1
    assert len(claude_falso.chamadas()) == 1
    [uso] = _usos(tmp_path)
    assert uso["ok"] is False and "timeout" in uso["erro"]
    time.sleep(1.0)
    assert not marcador.exists(), "o neto do processo deveria ter morrido com o grupo"


def test_timeout_nao_espera_neto_em_outra_sessao_que_segura_os_pipes(
    executor: ExecutorClaude,
    claude_falso: ClaudeFalso,
    sistema: Path,
    cwd: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Um neto com `setsid` escapa do `killpg` e herda os pipes: a espera depois do kill tem limite."""
    monkeypatch.setattr(modulo_claude, "_GRACA_KILL_S", 0.3)
    pid_em = tmp_path / "neto.pid"
    claude_falso.passos({"dormir_s": 30, "stderr": "", "neto_outra_sessao": {"pid_em": str(pid_em), "dormir_s": 30}})
    try:
        inicio = time.monotonic()
        resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"], timeout_s=0.5)
        assert time.monotonic() - inicio < 8
        assert not resposta.ok and resposta.erro is not None and "timeout" in resposta.erro
        assert resposta.tentativas == 1
        assert resposta.log_path.is_file()
    finally:
        if pid_em.exists():
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(pid_em.read_text(encoding="utf-8")), signal.SIGKILL)


def test_binario_inexistente_falha_sem_excecao(tmp_path: Path, sistema: Path, cwd: Path) -> None:
    executor = ExecutorClaude(tmp_path / "log", tmp_path / "uso.jsonl", binario=[str(tmp_path / "nao-ha-claude")])
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"])
    assert not resposta.ok
    assert resposta.erro is not None and "nao-ha-claude" in resposta.erro
    assert resposta.tentativas == 1
    assert resposta.log_path.is_file()


def test_cwd_inexistente_e_recusado(executor: ExecutorClaude, sistema: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="cwd"):
        executor.rodar(prompt="p", sistema=sistema, cwd=tmp_path / "nao-ha", tools=["Read"])


@pytest.mark.parametrize("timeout_s", [0, -1])
def test_timeout_nao_positivo_e_recusado(executor: ExecutorClaude, sistema: Path, cwd: Path, timeout_s: float) -> None:
    with pytest.raises(ValueError, match="timeout"):
        executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"], timeout_s=timeout_s)


# --- logs e uso ---------------------------------------------------------------------------------------------


def test_log_por_tentativa_com_comando_stdout_e_stderr(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path, tmp_path: Path
) -> None:
    claude_falso.passos({"saida_bruta": "lixo-stdout", "stderr": "aviso-stderr"}, {"resultado": "fim"})
    resposta = executor.rodar(prompt="o-prompt", sistema=sistema, cwd=cwd, tools=["Read"])
    logs = sorted((tmp_path / "log").glob("*.log"))
    assert [p.name for p in logs] == ["001-curador-t1.log", "001-curador-t2.log"]
    assert resposta.log_path == logs[1]
    primeiro = logs[0].read_text(encoding="utf-8")
    assert "lixo-stdout" in primeiro and "aviso-stderr" in primeiro and "o-prompt" in primeiro
    assert "--append-system-prompt-file" in primeiro
    assert str(cwd.resolve()) in primeiro


def test_chamadas_seguintes_numeram_os_logs(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path, tmp_path: Path
) -> None:
    claude_falso.passos({"resultado": "1"}, {"resultado": "2"})
    executor.rodar(prompt="a", sistema=sistema, cwd=cwd, tools=["Read"])
    outro = ExecutorClaude(tmp_path / "log", tmp_path / "uso.jsonl")  # retomada: não sobrescreve
    outro.rodar(prompt="b", sistema=sistema, cwd=cwd, tools=["Read"])
    assert sorted(p.name for p in (tmp_path / "log").glob("*.log")) == ["001-curador-t1.log", "002-curador-t1.log"]
    assert [u["chamada"] for u in _usos(tmp_path)] == [1, 2]


def test_executores_simultaneos_no_mesmo_dir_log_nao_repetem_numero(tmp_path: Path) -> None:
    dir_log = tmp_path / "log"
    dir_log.mkdir()
    largada = threading.Barrier(8)
    numeros: list[int] = []
    trava = threading.Lock()

    def reservar() -> None:
        largada.wait()
        for _ in range(5):
            numero = reservar_numero(dir_log, "curador")
            with trava:
                numeros.append(numero)

    threads = [threading.Thread(target=reservar) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(numeros) == list(range(1, 41))
    assert len(list(dir_log.glob("*-curador-t1.log"))) == 40


def test_reserva_pula_numero_ja_ocupado_por_outro_sistema(tmp_path: Path) -> None:
    (tmp_path / "log").mkdir()
    (tmp_path / "log" / "007-juiz-t1.log").write_text("", encoding="utf-8")
    assert reservar_numero(tmp_path / "log", "curador") == 8
    assert (tmp_path / "log" / "008-curador-t1.log").is_file()


def test_retry_e_falha_final_saem_no_logging(
    executor: ExecutorClaude,
    claude_falso: ClaudeFalso,
    sistema: Path,
    cwd: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    claude_falso.passos({"saida_bruta": "lixo 1"}, {"saida_bruta": "lixo 2"})
    with caplog.at_level(logging.WARNING, logger="mercado.llm.claude"):
        executor.rodar(prompt="prompt-secreto", sistema=sistema, cwd=cwd, tools=["Read"])
    mensagens = [r.getMessage() for r in caplog.records if r.name == "mercado.llm.claude"]
    assert len(mensagens) == 2
    assert mensagens[0].startswith("chamada 001 (curador) tentativa 1/2 falhou; repetindo: JSON inválido")
    assert mensagens[1].startswith("chamada 001 (curador) tentativa 2/2 falhou (falha final): JSON inválido")
    assert all("prompt-secreto" not in m for m in mensagens)


def test_timeout_e_falha_final_no_logging_sem_retry(
    executor: ExecutorClaude,
    claude_falso: ClaudeFalso,
    sistema: Path,
    cwd: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    claude_falso.passos({"dormir_s": 30})
    with caplog.at_level(logging.WARNING, logger="mercado.llm.claude"):
        executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"], timeout_s=0.3)
    [mensagem] = [r.getMessage() for r in caplog.records if r.name == "mercado.llm.claude"]
    assert "tentativa 1/2 falhou (falha final): timeout" in mensagem


def test_chamada_ok_nao_loga_aviso(
    executor: ExecutorClaude,
    claude_falso: ClaudeFalso,
    sistema: Path,
    cwd: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    claude_falso.passos({"resultado": "ok"})
    with caplog.at_level(logging.WARNING, logger="mercado.llm.claude"):
        executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"])
    assert not [r for r in caplog.records if r.name == "mercado.llm.claude"]


def test_linha_de_uso_tem_tempos_uso_e_log(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path, tmp_path: Path
) -> None:
    claude_falso.passos({"uso": {"input_tokens": 7, "output_tokens": 2}})
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"])
    [uso] = _usos(tmp_path)
    assert uso["sistema"] == "curador"
    assert uso["chamada"] == 1 and uso["tentativa"] == 1 and uso["ok"] is True and uso["erro"] is None
    assert uso["duracao_s"] > 0
    assert uso["uso"]["usage"] == {"input_tokens": 7, "output_tokens": 2}
    assert uso["log"] == str(resposta.log_path)
    assert "inicio" in uso


def test_sem_roteiro_o_falso_falha_e_o_executor_registra(executor: ExecutorClaude, sistema: Path, cwd: Path) -> None:
    """Sem `claude_falso`, o falso sai com código 3: nenhum teste offline alcança o Claude real."""
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"])
    assert not resposta.ok and resposta.erro is not None and "CLAUDE_FAKE_ROTEIRO" in resposta.erro


def test_binario_explicito_tem_precedencia(
    tmp_path: Path,
    claude_falso: ClaudeFalso,
    claude_fake_argv: list[str],
    sistema: Path,
    cwd: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(VARIAVEL_CLAUDE_BIN, "/nao/existe")
    claude_falso.passos({"resultado": "via binario explicito"})
    resposta = ExecutorClaude(tmp_path / "log", tmp_path / "uso.jsonl", binario=claude_fake_argv).rodar(
        prompt="p", sistema=sistema, cwd=cwd, tools=["Read"]
    )
    assert resposta.ok and resposta.resultado == "via binario explicito"


def test_saida_real_do_cli_capturada_no_teste_llm() -> None:
    """Stdout real de `claude -p --output-format json --json-schema ...` (2.1.296, `tests/llm/`), com caminhos
    trocados: fixa o formato que o falso imita (`structured_output`, `permission_denials`, `usage`)."""
    stdout = (Path(__file__).parents[2] / "fixtures" / "claude" / "saida_real_restricted.json").read_text("utf-8")
    saida = interpretar_saida(stdout, com_schema=True)
    assert saida.erro is None and saida.json is not None
    assert saida.json["titulo_pagina"] == "Example Domain"
    assert saida.json["token"] == "TOKEN-ZETA-4471"
    assert set(saida.uso) == set(CAMPOS_DE_USO)
    assert saida.uso["num_turns"] == 6
    [negada] = saida.permissoes_negadas
    assert negada["tool_name"] == "Write"
    assert negada["tool_input"]["file_path"] == "/tmp/restricted/fora/escrito.txt"


# --- esforço, stream-json, tentativas e limite de uso (tarefa 4.0 do PRD analista) ----------------------------


def test_esforco_vai_no_effort(sistema: Path) -> None:
    argv = montar_comando(BIN, sistema=sistema, tools=["Read"], esforco="high")
    assert _opcao(argv, "--effort") == "high"
    assert "--effort" not in montar_comando(BIN, sistema=sistema, tools=["Read"])


def test_esforco_invalido_e_recusado(sistema: Path) -> None:
    with pytest.raises(ValueError, match="esforço"):
        montar_comando(BIN, sistema=sistema, tools=["Read"], esforco="extremo")  # type: ignore[arg-type]


def test_stream_json_pede_verbose(sistema: Path) -> None:
    argv = montar_comando(BIN, sistema=sistema, tools=["Read"], formato="stream-json")
    assert _opcao(argv, "--output-format") == "stream-json"
    assert "--verbose" in argv
    assert "--verbose" not in montar_comando(BIN, sistema=sistema, tools=["Read"])


def test_formato_invalido_e_recusado(sistema: Path) -> None:
    with pytest.raises(ValueError, match="formato"):
        montar_comando(BIN, sistema=sistema, tools=["Read"], formato="text")  # type: ignore[arg-type]


def _evento_tool(nome: str, entrada: dict[str, Any]) -> str:
    bloco = {"type": "tool_use", "id": "t", "name": nome, "input": entrada}
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text"}, bloco]}})


def test_stream_json_extrai_ferramentas_e_o_resultado_final() -> None:
    stdout = "\n".join(
        [
            json.dumps({"type": "system", "subtype": "init"}),
            _evento_tool("Read", {"file_path": "/ws/vault/conceitos/a.md"}),
            json.dumps({"type": "user", "message": {"content": [{"type": "tool_result"}]}}),
            _evento_tool("Grep", {"pattern": "x", "path": "/ws/vault"}),
            _saida(structured_output={"ok": True}),
        ]
    )
    saida = interpretar_saida(stdout, com_schema=True)
    assert saida.erro is None and saida.json == {"ok": True}
    assert saida.ferramentas == [
        {"name": "Read", "input": {"file_path": "/ws/vault/conceitos/a.md"}},
        {"name": "Grep", "input": {"pattern": "x", "path": "/ws/vault"}},
    ]


def test_saida_json_nao_tem_ferramentas() -> None:
    assert interpretar_saida(_saida(), com_schema=False).ferramentas == []


@pytest.mark.parametrize(
    ("texto", "status"),
    [
        ("Claude AI usage limit reached|1760000000", None),
        ("You've hit your limit · resets 5pm (America/Sao_Paulo)", None),
        ("5-hour limit reached ∙ resets 3pm", None),
        ("erro qualquer", 429),
    ],
)
def test_limite_de_uso_e_sinalizado(texto: str, status: int | None) -> None:
    stdout = _saida(is_error=True, result=texto, api_error_status=status)
    saida = interpretar_execucao(_execucao(0, stdout=stdout), com_schema=False)
    assert saida.erro is not None and saida.categoria == "limite"
    assert saida.uso["api_error_status"] == status


@pytest.mark.parametrize("texto", ["estourou o número de turnos", "Context limit reached", "erro de rede"])
def test_outros_erros_nao_sao_limite(texto: str) -> None:
    saida = interpretar_execucao(_execucao(0, stdout=_saida(is_error=True, result=texto)), com_schema=False)
    assert saida.erro is not None and saida.categoria == "processo"


def test_limite_no_stderr_com_codigo_nao_zero() -> None:
    saida = interpretar_execucao(_execucao(1, stdout="", stderr="Error: usage limit reached"), com_schema=False)
    assert saida.erro is not None and saida.categoria == "limite"


def test_limite_de_uso_nao_repete(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path
) -> None:
    claude_falso.passos({"is_error": True, "resultado": "You've hit your limit · resets 5pm"}, {"resultado": "ok"})
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"])
    assert not resposta.ok and resposta.categoria == "limite"
    assert resposta.tentativas == 1
    assert len(claude_falso.chamadas()) == 1


def test_tentativas_1_nao_repete(executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path) -> None:
    claude_falso.passos({"saida_bruta": "lixo"}, {"resultado": "ok"})
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"], tentativas=1)
    assert not resposta.ok and resposta.tentativas == 1
    assert "1/1" in resposta.log_path.read_text(encoding="utf-8")


def test_tentativas_menor_que_1_e_recusado(executor: ExecutorClaude, sistema: Path, cwd: Path) -> None:
    with pytest.raises(ValueError, match="tentativas"):
        executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"], tentativas=0)


def test_rodar_stream_json_com_esforco_no_falso(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, schema: Path, cwd: Path
) -> None:
    claude_falso.passos({"json": {"ok": True}, "ferramentas": [{"name": "Read", "input": {"file_path": "a.md"}}]})
    resposta = executor.rodar(
        prompt="p", sistema=sistema, cwd=cwd, tools=["Read"], schema=schema, esforco="low", formato="stream-json"
    )
    assert resposta.ok and resposta.json == {"ok": True}
    assert resposta.ferramentas == [{"name": "Read", "input": {"file_path": str(cwd.resolve() / "a.md")}}]
    [chamada] = claude_falso.chamadas()
    assert chamada["opcoes"]["effort"] == "low" and chamada["opcoes"]["verbose"]


def test_saida_real_stream_json_do_analista() -> None:
    """Stdout real de `claude -p --output-format stream-json --verbose --json-schema decisao.v1.json` (2.1.296, a
    Decisão real do `tests/llm/test_llm_analista_decisao.py`, sem as linhas `user`/`tool_result` e com o cwd trocado
    por `/ws`): `tool_use` de Read e do `StructuredOutput`, `rate_limit_event` e o `result` com `structured_output`."""
    stdout = (Path(__file__).parents[2] / "fixtures" / "claude" / "saida_real_stream_analista.jsonl").read_text("utf-8")
    saida = interpretar_saida(stdout, com_schema=True)
    assert saida.erro is None and saida.json is not None and saida.json["versao"] == 1
    assert [f["name"] for f in saida.ferramentas] == ["Read", "StructuredOutput"]
    assert saida.ferramentas[0]["input"] == {"file_path": "/ws/snapshot/resumo.md"}
    assert saida.info_limite is not None and saida.info_limite["status"] == "allowed_warning"
    assert saida.categoria is None
    assert saida.uso["api_error_status"] is None


_REJEITADO = json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1}})


def test_rate_limit_rejeitado_com_erro_e_limite() -> None:
    stdout = _REJEITADO + "\n" + _saida(is_error=True, result="API Error")
    saida = interpretar_execucao(_execucao(0, stdout=stdout), com_schema=False)
    assert saida.categoria == "limite" and saida.info_limite == {"status": "rejected", "resetsAt": 1}


def test_rate_limit_rejeitado_sem_erro_nao_e_falha() -> None:
    saida = interpretar_execucao(_execucao(0, stdout=_REJEITADO + "\n" + _saida()), com_schema=False)
    assert saida.erro is None and saida.categoria is None


def test_rate_limit_rejeitado_com_saida_0_sem_result_e_limite() -> None:
    """Código 0, sem o objeto `type: result` e com o `rate_limit_event` rejeitado: limite, não formato."""
    saida = interpretar_execucao(_execucao(0, stdout=_REJEITADO + "\n"), com_schema=False)
    assert saida.erro is not None and saida.erro.startswith("JSON inválido")
    assert saida.categoria == "limite"


def test_rate_limit_rejeitado_com_codigo_nao_zero_e_limite() -> None:
    saida = interpretar_execucao(_execucao(1, stdout=_REJEITADO + "\n", stderr="boom"), com_schema=False)
    assert saida.categoria == "limite" and saida.erro is not None and "código 1" in saida.erro


@pytest.mark.parametrize(
    ("execucao", "categoria"),
    [
        (_execucao(None, erro="timeout após 1 s"), "binario"),
        (Execucao(codigo=None, stdout="", stderr="", duracao=1, erro="timeout após 1 s", timeout=True), "timeout"),
        (_execucao(0, stdout="lixo"), "formato"),
        (_execucao(0, stdout=_saida(is_error=True, result="x")), "processo"),
        (_execucao(2, stdout="lixo", stderr="falhou"), "processo"),  # código ≠ 0 com JSON inválido: processo
        (_execucao(0, stdout=_saida()), None),
    ],
)
def test_categoria_de_cada_falha(execucao: Execucao, categoria: str | None) -> None:
    assert interpretar_execucao(execucao, com_schema=False).categoria == categoria


def test_formato_com_schema_sem_structured_output() -> None:
    saida = interpretar_execucao(_execucao(0, stdout=_saida()), com_schema=True)
    assert saida.categoria == "formato" and saida.resultado is None and saida.json is None


def test_rate_limit_do_falso_no_stream(
    executor: ExecutorClaude, claude_falso: ClaudeFalso, sistema: Path, cwd: Path
) -> None:
    claude_falso.passos({"is_error": True, "resultado": "API Error", "rate_limit_info": {"status": "rejected"}})
    resposta = executor.rodar(prompt="p", sistema=sistema, cwd=cwd, tools=["Read"], formato="stream-json")
    assert resposta.categoria == "limite" and resposta.tentativas == 1
    assert resposta.info_limite == {"status": "rejected"}
