"""Claude Code falso para os testes offline (`MERCADO_CLAUDE_BIN="<python> tests/fakes/claude_fake.py"`).

Aceita só as opções que `mercado.llm.claude.montar_comando` usa (opção desconhecida → saída 2, como o CLI real),
lê o prompt do stdin e executa o próximo passo de um roteiro JSON indicado por `CLAUDE_FAKE_ROTEIRO`:

    {"passos": [
        {"quando": {"sistema": "curador", "prompt_contem": "lote"},   # opcional: casa pelo nome do prompt de sistema
         "apagar": ["nota-b.md"], "link": {"atalho.md": "/etc/passwd"},  # antes de `escrever`; caminhos como nele
         "escrever": {"nota-a.md": "texto", "../fora.txt": "x"},        # relativo ao cwd (pode sair dele) ou absoluto
         "sobrescrever_no_lugar": {"vault/x.md": "y"},  # chmod u+w e reescreve o MESMO inode (hardlink alterado)
         "dormir_s": 0, "filho_marcador": {"caminho": "/tmp/m", "apos_s": 1},
         "matar_pai": false,                                            # SIGKILL no processo que chamou (crash)
         "neto_outra_sessao": {"pid_em": "/tmp/pid", "dormir_s": 30},
         "stderr": "", "codigo_saida": 0,
         "saida_bruta": "não é JSON",                                   # substitui o stdout inteiro
         "resultado": "texto final", "json": {...}, "is_error": false,
         "uso": {...}, "permission_denials": [...], "api_error_status": 429,
         "ferramentas": [{"name": "Read", "input": {"file_path": "vault/x.md"}}],  # só no stream-json
         "rate_limit_info": {"status": "rejected", "resetsAt": 1791957600}}       # só no stream-json
    ]}

Cada chamada consome o primeiro passo ainda não usado cujo `quando` casa (estado em `<roteiro>.estado`) e
acrescenta `{argv, cwd, prompt, sistema, opcoes}` em `<roteiro>.chamadas.jsonl`. Sem passo disponível → saída 3.
O stdout imita o `--output-format json` do CLI real (um objeto `type: result`; `structured_output` só com
`--json-schema`); com `--output-format stream-json` (que exige `--verbose`, como no CLI real) sai um evento por linha:
`system/init`, uma mensagem `assistant` com um bloco `tool_use` por item de `ferramentas` (caminhos relativos viram
absolutos no cwd, como o CLI real informa) e o mesmo objeto `type: result` no fim.
`filho_marcador` cria um neto que grava o marcador depois de `apos_s` (testa o kill do grupo).
`matar_pai` manda SIGKILL ao processo que chamou o falso (o orquestrador morto no meio de uma Decisão, para os testes
de retomada) e sai sem resposta.
`neto_outra_sessao` cria um neto em sessão própria (escapa do `killpg`) que herda stdout/stderr e dorme `dormir_s`,
gravando o próprio pid em `pid_em` para o teste matá-lo (testa o limite de espera pelos pipes depois do kill).
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, NoReturn

VARIAVEL_ROTEIRO = "CLAUDE_FAKE_ROTEIRO"
"""Única fonte do nome da variável do roteiro (`tests/conftest.py` importa daqui)."""


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="claude", allow_abbrev=False, add_help=False)
    p.add_argument("-p", "--print", action="store_true", dest="print_")
    p.add_argument("--output-format", choices=["text", "json", "stream-json"], default="text")
    p.add_argument("--restricted", action="store_true")
    p.add_argument("--tools", required=True)
    p.add_argument("--allowedTools", default=None)
    p.add_argument(
        "--permission-mode", choices=["acceptEdits", "auto", "bypassPermissions", "manual", "dontAsk", "plan"]
    )
    p.add_argument("--permission-prompts", choices=["host", "none"])
    p.add_argument("--strict-mcp-config", action="store_true")
    p.add_argument("--no-session-persistence", action="store_true")
    p.add_argument("--append-system-prompt-file", required=True)
    p.add_argument("--json-schema", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], default=None)
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--add-dir", action="append", default=[])
    return p


def _falhar(codigo: int, mensagem: str) -> NoReturn:
    print(mensagem, file=sys.stderr)
    sys.exit(codigo)


def _casa(passo: dict[str, Any], sistema: str, prompt: str) -> bool:
    quando = passo.get("quando") or {}
    if "sistema" in quando and quando["sistema"] != sistema:
        return False
    return not ("prompt_contem" in quando and quando["prompt_contem"] not in prompt)


def _proximo_passo(roteiro: Path, sistema: str, prompt: str) -> dict[str, Any]:
    passos = json.loads(roteiro.read_text(encoding="utf-8"))["passos"]
    estado = roteiro.with_name(roteiro.name + ".estado")
    usados: list[int] = json.loads(estado.read_text(encoding="utf-8")) if estado.exists() else []
    for i, passo in enumerate(passos):
        if i not in usados and _casa(passo, sistema, prompt):
            estado.write_text(json.dumps([*usados, i]), encoding="utf-8")
            return dict(passo)
    _falhar(3, f"claude_fake: roteiro esgotado (sistema={sistema!r})")


def _no_cwd(relativo: str) -> Path:
    return Path(relativo) if Path(relativo).is_absolute() else Path.cwd() / relativo


def _apagar(caminhos: list[str]) -> None:
    for relativo in caminhos:
        _no_cwd(relativo).unlink()


def _linkar(links: dict[str, str]) -> None:
    for relativo, alvo in links.items():
        caminho = _no_cwd(relativo)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(alvo, caminho)


def _escrever(arquivos: dict[str, str]) -> None:
    for relativo, conteudo in arquivos.items():
        caminho = _no_cwd(relativo)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(conteudo, encoding="utf-8")


def _sobrescrever_no_lugar(arquivos: dict[str, str]) -> None:
    for relativo, conteudo in arquivos.items():
        caminho = _no_cwd(relativo)
        caminho.chmod(caminho.stat().st_mode | stat.S_IWUSR)
        with caminho.open("r+", encoding="utf-8") as arquivo:  # sem unlink: o inode (e os hardlinks) é o mesmo
            arquivo.truncate()
            arquivo.write(conteudo)


def _neto_marcador(caminho: str, apos_s: float) -> None:
    codigo = f"import time, pathlib; time.sleep({apos_s!r}); pathlib.Path({caminho!r}).write_text('vivo')"
    subprocess.Popen([sys.executable, "-c", codigo])  # herda o grupo de processos do falso


def _neto_outra_sessao(pid_em: str, dormir_s: float) -> None:
    neto = subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({dormir_s!r})"], start_new_session=True)
    Path(pid_em).write_text(str(neto.pid), encoding="utf-8")


def _saida(passo: dict[str, Any], opcoes: argparse.Namespace) -> str:
    erro = bool(passo.get("is_error", False))
    saida: dict[str, Any] = {
        "type": "result",
        "subtype": "error_during_execution" if erro else "success",
        "is_error": erro,
        "duration_ms": 12,
        "duration_api_ms": 10,
        "num_turns": 1,
        "result": passo.get("resultado", "ok"),
        "session_id": "00000000-0000-0000-0000-000000000000",
        "total_cost_usd": 0.0,
        "usage": passo.get("uso", {"input_tokens": 1, "output_tokens": 1}),
        "permission_denials": passo.get("permission_denials", []),
        "api_error_status": passo.get("api_error_status"),
    }
    if opcoes.json_schema is not None and "json" in passo:
        saida["structured_output"] = passo["json"]
    if opcoes.output_format == "json":
        return json.dumps(saida, ensure_ascii=False)
    eventos: list[dict[str, Any]] = [{"type": "system", "subtype": "init", "cwd": os.getcwd(), "tools": []}]
    for i, ferramenta in enumerate(passo.get("ferramentas", [])):
        entrada = dict(ferramenta.get("input", {}))
        for chave in ("file_path", "path"):
            if chave in entrada:
                entrada[chave] = str(_no_cwd(entrada[chave]))
        bloco = {"type": "tool_use", "id": f"toolu_{i:02d}", "name": ferramenta["name"], "input": entrada}
        eventos.append({"type": "assistant", "message": {"role": "assistant", "content": [bloco]}})
    if "rate_limit_info" in passo:
        eventos.append({"type": "rate_limit_event", "rate_limit_info": passo["rate_limit_info"]})
    eventos.append(saida)
    return "\n".join(json.dumps(e, ensure_ascii=False) for e in eventos)


def main() -> None:
    opcoes, desconhecidas = _parser().parse_known_args()
    if desconhecidas:
        _falhar(2, f"error: unknown option '{desconhecidas[0]}'")
    if not opcoes.print_ or opcoes.output_format not in ("json", "stream-json"):
        _falhar(2, "claude_fake: só sabe responder a -p --output-format json|stream-json")
    if opcoes.output_format == "stream-json" and not opcoes.verbose:
        _falhar(1, "Error: When using --print, --output-format=stream-json requires --verbose")
    sistema_arquivo = Path(opcoes.append_system_prompt_file)
    if not sistema_arquivo.is_file():
        _falhar(1, f"Error: Append system prompt file not found: {sistema_arquivo}")
    if opcoes.json_schema is not None:
        json.loads(opcoes.json_schema)  # o CLI real recebe o schema em linha, não um caminho
    prompt = sys.stdin.read()
    variavel = os.environ.get(VARIAVEL_ROTEIRO)
    if not variavel:
        _falhar(3, f"claude_fake: {VARIAVEL_ROTEIRO} não definido")
    roteiro = Path(variavel)
    sistema = sistema_arquivo.stem
    with roteiro.with_name(roteiro.name + ".chamadas.jsonl").open("a", encoding="utf-8") as registro:
        chamada = {
            "argv": sys.argv[1:],
            "cwd": os.getcwd(),
            "prompt": prompt,
            "sistema": sistema,
            "opcoes": dict(vars(opcoes)),
        }
        registro.write(json.dumps(chamada, ensure_ascii=False) + "\n")
    passo = _proximo_passo(roteiro, sistema, prompt)
    _apagar(passo.get("apagar", []))
    _linkar(passo.get("link", {}))
    _escrever(passo.get("escrever", {}))
    _sobrescrever_no_lugar(passo.get("sobrescrever_no_lugar", {}))
    if "filho_marcador" in passo:
        _neto_marcador(passo["filho_marcador"]["caminho"], float(passo["filho_marcador"]["apos_s"]))
    if "neto_outra_sessao" in passo:
        neto = passo["neto_outra_sessao"]
        _neto_outra_sessao(neto["pid_em"], float(neto["dormir_s"]))
    if passo.get("matar_pai"):
        os.kill(os.getppid(), signal.SIGKILL)
        sys.exit(9)
    time.sleep(float(passo.get("dormir_s", 0)))
    if passo.get("stderr"):
        print(passo["stderr"], file=sys.stderr)
    print(passo["saida_bruta"] if "saida_bruta" in passo else _saida(passo, opcoes))
    sys.exit(int(passo.get("codigo_saida", 0)))


if __name__ == "__main__":
    main()
