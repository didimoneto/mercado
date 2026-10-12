"""Executor headless do Claude Code (`claude -p`), compartilhado pelo Vault (curador, verificador, respondedor,
juiz) e pelos PRDs 4 e 5 (ADR 0001: o plano do usuário é o único motor LLM).

Uma chamada monta `claude -p --output-format json [--restricted] --tools A,B --allowedTools A,B
--permission-mode dontAsk --permission-prompts none --strict-mcp-config --no-session-persistence
--append-system-prompt-file <sistema> [--json-schema '<schema em linha>'] [--model M] [--add-dir D]...`, roda com
`cwd` e manda o prompt pelo **stdin** (`--tools` e `--add-dir` são variádicos no CLI e engoliriam um prompt
posicional; o stdin também tira o prompt do `ps` e do limite de argv).

- `--allowedTools` = a mesma lista de `--tools` e `--permission-mode dontAsk`: os tools pedidos rodam sem
  pergunta, todo o resto é negado. `--permission-prompts none` garante que nada fica esperando uma pessoa.
  `--strict-mcp-config` deixa os servidores MCP do usuário de fora (tools mínimos).
- `--json-schema` recebe o **conteúdo** do arquivo (o CLI espera o schema em linha, não um caminho); a saída
  estruturada vem em `structured_output`.
- Binário: `MERCADO_CLAUDE_BIN` (dividido com `shlex`, então pode ser `"<python> tests/fakes/claude_fake.py"`),
  padrão `claude` do PATH. Os testes offline apontam sempre para o falso (`tests/conftest.py`).
- Timeout (padrão 30 min): mata o grupo de processos inteiro (o CLI cria filhos) e **não** repete — repetir
  dobraria uma espera de meia hora; quem chama decide se tenta de novo.
- **Categoria da falha** (`SaidaInterpretada.categoria`, copiada para `RespostaClaude.categoria`; nula = sucesso),
  um campo só, decidido em `interpretar_execucao`:
  - `binario`: o processo não abriu; `timeout`: estourou o `timeout_s` (o processo foi morto);
  - `processo`: o processo terminou com código ≠ 0 ou com `is_error` (o código ≠ 0 vale mesmo quando o stdout
    também é inválido);
  - `formato`: código 0 sem o objeto `type: result`, sem `result` texto ou sem `structured_output` objeto (com schema);
  - `limite`: **qualquer** falha (das três acima, depois de o processo terminar) com o último `rate_limit_event` do
    stream-json fora de `allowed`/`allowed_warning` (o evento real traz `rate_limit_info`: `status`, `resetsAt`,
    `rateLimitType`, `utilization`; visto no CLI 2.1.296 com `allowed_warning`), com `api_error_status` 429 ou com o
    texto do limite (`sinal_de_limite`: "usage limit", "You've hit your limit", "resets at ..." no erro ou no stderr).
    A regra fica num lugar só (`_categoria_de_limite`), então um `rejected` com saída 0 sem `result` também é limite.
    O `rate_limit_info` vai para `SaidaInterpretada.info_limite` mesmo sem erro (quanto do plano já foi usado); sem
    erro, um `rejected` não é falha. Um limite real não foi provocado nos testes `-m llm`: o status de bloqueio
    (`rejected`) é inferido. **Escolha conservadora**: o texto inclui `rate limit`, então um 429/sobrecarga
    passageiro da API também vira `limite` (e pausa a Rodada inteira em vez de gastar a nova tentativa); rever na
    primeira pausa real (`tasks/PENDENCIAS.md`).
- `--effort` (`esforco`) e `--output-format stream-json` (`formato`, com o `--verbose` que o CLI exige no `-p`): no
  stream, cada linha é um evento JSON e o último `type: result` é o mesmo objeto do `json`; os blocos `tool_use` das
  mensagens `assistant` vão para `SaidaInterpretada.ferramentas` (as chamadas de ferramentas que o agente fez).
- `tentativas` (padrão `TENTATIVAS`): quem faz a própria nova tentativa (o analista, que reenvia com os erros de
  validação) pede 1.
- Retry: 1 nova tentativa nas categorias `processo` e `formato`. `timeout`, `binario` (não melhora numa segunda
  tentativa) e `limite` (tentar de novo antes do reset só gasta a chamada) não repetem.
- A tentativa repetida roda no **mesmo** `cwd`, que a tentativa descartada pode já ter alterado (ex.: o curador
  gravou notas antes de um `is_error` ou de um JSON inválido); nada é desfeito entre as tentativas e a
  `RespostaClaude` não diz o que a tentativa descartada escreveu. Quem chama (Tarefa 5.0) trata o staging inteiro
  (das duas tentativas) na guarda de escrita e no relatório, nunca só a saída da última tentativa.
- A falha final volta como dado (`RespostaClaude.erro`), nunca como exceção: um item que falha não derruba o lote.
  Argumentos errados de quem chama (arquivo inexistente, schema inválido, tool com nome estranho) levantam
  `ValueError` antes de chamar o CLI.
- Cada tentativa grava `<dir_log>/<NNN>-<sistema>-t<k>.log` (comando, cwd, prompt, stdout, stderr) e uma linha em
  `arquivo_uso` (`.jsonl`): chamada, tentativa, sistema, início, duração, ok/erro, uso e log. O número `NNN` é
  reservado por `reservar_numero` sob `flock` em `<dir_log>/.numeracao.lock` (criando o log da 1ª tentativa), então
  executores simultâneos no mesmo `dir_log` nunca repetem número nem sobrescrevem logs.
- Tentativa que falha e falha final também saem no `logging` (`WARNING`, logger `mercado.llm.claude`), só com
  chamada, sistema, tentativa e erro (sem prompt nem ambiente), para quem acompanha um lote no terminal.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import logging
import os
import re
import shlex
import signal
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, get_args

from mercado.config import VARIAVEL_CLAUDE_BIN

TIMEOUT_PADRAO_S = 1800.0
TENTATIVAS = 2
"""Uma chamada + 1 retry (techspec, "Pontos de Integração")."""
BINARIO_PADRAO = "claude"
CAMPOS_DE_USO = (
    "usage",
    "total_cost_usd",
    "num_turns",
    "duration_ms",
    "duration_api_ms",
    "modelUsage",
    "api_error_status",
)
"""Campos do JSON de saída copiados para `RespostaClaude.uso` e para a linha do `.jsonl`."""
_GRACA_KILL_S = 5.0
"""Espera depois do SIGTERM no grupo e, depois do SIGKILL, pelo fim dos pipes (ver `_executar`)."""
_ARQUIVO_TRAVA = ".numeracao.lock"
_TOOL_VALIDO = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_LOG_NUMERADO = re.compile(r"(\d+)-")
type Formato = Literal["json", "stream-json"]
Esforco = Literal["low", "medium", "high", "xhigh", "max"]
"""Níveis do `--effort` do CLI (2.1.296). Alias simples (não `type`): o typer valida a opção pelo `Literal`."""
ESFORCOS: tuple[Esforco, ...] = get_args(Esforco)
FORMATOS: tuple[Formato, ...] = ("json", "stream-json")
type Categoria = Literal["processo", "formato", "timeout", "limite", "binario"]
"""A categoria de uma falha (ver o módulo)."""
SEM_NOVA_TENTATIVA: frozenset[Categoria] = frozenset({"timeout", "binario", "limite"})
STATUS_API_LIMITE = 429
STATUS_LIMITE_LIBERADO = frozenset({"allowed", "allowed_warning"})
"""`rate_limit_info.status` que não bloqueia (qualquer outro, como `rejected`, é o limite atingido)."""
_ERRO_JSON = "JSON inválido"
_TEXTO_DE_LIMITE = re.compile(
    r"usage limit|hit your (?:\w+ )?limit|(?:5-hour|weekly|session) limit|limit (?:will )?resets?|resets at|"
    r"out of (?:extra )?usage|requires usage credits|rate[ _-]limit",
    re.IGNORECASE,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class RespostaClaude:
    """Resultado de `ExecutorClaude.rodar`. Com `erro`, `resultado` e `json` são `None`."""

    resultado: str | None
    json: dict[str, Any] | None
    uso: dict[str, Any]
    """Uso (custo, tokens, `duration_ms`) só da **última** tentativa; o total de uma chamada repetida é a soma das
    linhas da chamada no `.jsonl` (uma por tentativa)."""
    duracao: float
    """Segundos de relógio somando todas as tentativas."""
    log_path: Path
    """Log da última tentativa."""
    tentativas: int
    erro: str | None = None
    permissoes_negadas: list[dict[str, Any]] = field(default_factory=list)
    """`permission_denials` do CLI: tools que o agente tentou usar e foram negados (ex.: escrita fora do cwd)."""
    ferramentas: list[dict[str, Any]] = field(default_factory=list)
    """Blocos `tool_use` (`name`, `input`) das mensagens do agente, na ordem; só com `formato="stream-json"`."""
    categoria: Categoria | None = None
    """A categoria da falha (`processo`, `formato`, `timeout`, `limite`, `binario`); nula = sucesso (ver o módulo)."""
    info_limite: dict[str, Any] | None = None
    """O `rate_limit_info` do último `rate_limit_event` do stream-json (status, reset, uso do plano), se veio."""

    @property
    def ok(self) -> bool:
        return self.erro is None

    def resumo_das_negadas(self) -> tuple[str, ...]:
        """Cada permissão negada numa linha `Tool: alvo` (arquivo, caminho ou URL; só `Tool` sem alvo), para
        relatórios."""
        saida = []
        for negada in self.permissoes_negadas:
            bruto = negada.get("tool_input")
            entrada: dict[str, Any] = bruto if isinstance(bruto, dict) else {}
            alvo = entrada.get("file_path") or entrada.get("path") or entrada.get("url") or ""
            saida.append(f"{negada.get('tool_name', '?')}: {alvo}" if alvo else str(negada.get("tool_name", "?")))
        return tuple(saida)

    @classmethod
    def de_saida(cls, saida: SaidaInterpretada, *, duracao: float, log_path: Path, tentativas: int) -> RespostaClaude:
        """Único ponto de conversão: copia todos os campos de `SaidaInterpretada` (campo novo no parse vem junto)."""
        copiados = {campo.name: getattr(saida, campo.name) for campo in fields(SaidaInterpretada)}
        return cls(**copiados, duracao=duracao, log_path=log_path, tentativas=tentativas)


@dataclass(frozen=True, kw_only=True)
class SaidaInterpretada:
    """Uma tentativa interpretada (`interpretar_saida` / `interpretar_execucao`).

    Todo campo daqui existe com o mesmo nome em `RespostaClaude` (`RespostaClaude.de_saida` copia todos).
    """

    resultado: str | None = None
    json: dict[str, Any] | None = None
    uso: dict[str, Any] = field(default_factory=dict)
    erro: str | None = None
    permissoes_negadas: list[dict[str, Any]] = field(default_factory=list)
    ferramentas: list[dict[str, Any]] = field(default_factory=list)
    categoria: Categoria | None = None
    info_limite: dict[str, Any] | None = None

    def falha(self, erro: str, categoria: Categoria) -> SaidaInterpretada:
        """Esta saída como falha: sem `resultado` nem `json`, o resto (uso, negadas, ferramentas, limite) mantido."""
        return replace(self, resultado=None, json=None, erro=erro, categoria=categoria)


def binario_claude() -> list[str]:
    """Comando do Claude Code: `MERCADO_CLAUDE_BIN` dividido com `shlex`, ou `claude` do PATH."""
    return shlex.split(os.environ.get(VARIAVEL_CLAUDE_BIN, "")) or [BINARIO_PADRAO]


def _arquivo(caminho: Path, papel: str) -> Path:
    absoluto = caminho.resolve()
    if not absoluto.is_file():
        raise ValueError(f"{papel} não encontrado: {caminho}")
    return absoluto


def _schema_em_linha(schema: Path) -> str:
    arquivo = _arquivo(schema, "schema")
    try:
        conteudo = json.loads(arquivo.read_text(encoding="utf-8"))
    except json.JSONDecodeError as erro:
        raise ValueError(f"schema {schema} não é JSON válido: {erro}") from erro
    if not isinstance(conteudo, dict):
        raise ValueError(f"schema {schema} precisa ser um objeto JSON")
    return json.dumps(conteudo, ensure_ascii=False, separators=(",", ":"))


def montar_comando(
    binario: Sequence[str],
    *,
    sistema: Path,
    tools: Sequence[str],
    add_dirs: Sequence[Path] = (),
    schema: Path | None = None,
    restricted: bool = True,
    modelo: str | None = None,
    esforco: Esforco | None = None,
    formato: Formato = "json",
) -> list[str]:
    """Linha de comando de uma chamada (sem o prompt, que vai pelo stdin). Caminhos saem absolutos."""
    for tool in tools:
        if not _TOOL_VALIDO.fullmatch(tool):
            raise ValueError(f"nome de tool inválido: {tool!r} (um nome por item, sem vírgula, espaço ou padrão)")
    if esforco is not None and esforco not in ESFORCOS:
        raise ValueError(f"esforço inválido: {esforco!r} (um de {', '.join(ESFORCOS)})")
    if formato not in FORMATOS:
        raise ValueError(f"formato de saída inválido: {formato!r} (um de {', '.join(FORMATOS)})")
    lista = ",".join(tools)
    argv = [*binario, "-p", "--output-format", formato]
    if formato == "stream-json":
        argv.append("--verbose")  # o CLI recusa stream-json no -p sem --verbose
    if restricted:
        argv.append("--restricted")
    argv += ["--tools", lista]
    if tools:
        argv += ["--allowedTools", lista]
    argv += [
        "--permission-mode",
        "dontAsk",
        "--permission-prompts",
        "none",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--append-system-prompt-file",
        str(_arquivo(sistema, "prompt de sistema")),
    ]
    if schema is not None:
        argv += ["--json-schema", _schema_em_linha(schema)]
    if modelo is not None:
        argv += ["--model", modelo]
    if esforco is not None:
        argv += ["--effort", esforco]
    for pasta in add_dirs:
        absoluta = pasta.resolve()
        if not absoluta.is_dir():
            raise ValueError(f"--add-dir inexistente: {pasta}")
        argv += ["--add-dir", str(absoluta)]
    return argv


def _objeto_resultado(stdout: str) -> dict[str, Any] | None:
    candidatos = [stdout.strip(), *reversed([linha.strip() for linha in stdout.splitlines() if linha.strip()])]
    for texto in candidatos:
        try:
            valor = json.loads(texto)
        except json.JSONDecodeError:
            continue
        if isinstance(valor, dict) and valor.get("type") == "result":
            return valor
    return None


def sinal_de_limite(texto: str, status_api: object = None) -> bool:
    """O erro é o limite de uso do plano: `api_error_status` 429 ou o texto do CLI sobre o limite (ver o módulo)."""
    return status_api == STATUS_API_LIMITE or _TEXTO_DE_LIMITE.search(texto) is not None


def _eventos(stdout: str) -> list[dict[str, Any]]:
    eventos: list[dict[str, Any]] = []
    for linha in stdout.splitlines():
        try:
            evento = json.loads(linha)
        except json.JSONDecodeError:
            continue
        if isinstance(evento, dict):
            eventos.append(evento)
    return eventos


def _info_limite(eventos: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """O `rate_limit_info` do último `rate_limit_event`."""
    infos = [e["rate_limit_info"] for e in eventos if e.get("type") == "rate_limit_event"]
    ultimo = infos[-1] if infos else None
    return ultimo if isinstance(ultimo, dict) else None


def _limite_bloqueado(info: dict[str, Any] | None) -> bool:
    return info is not None and isinstance(info.get("status"), str) and info["status"] not in STATUS_LIMITE_LIBERADO


def _ferramentas(eventos: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Os blocos `tool_use` (`{"name", "input"}`) das linhas `type: assistant` do stream-json, na ordem."""
    blocos: list[dict[str, Any]] = []
    for evento in eventos:
        if evento.get("type") != "assistant":
            continue
        mensagem = evento.get("message")
        conteudo = mensagem.get("content") if isinstance(mensagem, dict) else None
        for bloco in conteudo if isinstance(conteudo, list) else ():
            if isinstance(bloco, dict) and bloco.get("type") == "tool_use":
                entrada = bloco.get("input")
                blocos.append({"name": bloco.get("name"), "input": entrada if isinstance(entrada, dict) else {}})
    return blocos


def interpretar_saida(stdout: str, *, com_schema: bool) -> SaidaInterpretada:
    """Interpreta o stdout de `--output-format json` ou `stream-json`: o objeto `type: result` (inteiro ou a última
    linha) e, no stream, os `tool_use` do agente e o `rate_limit_info`. Só conhece as categorias `processo`
    (`is_error`) e `formato`; o limite de uso é decidido em `interpretar_execucao`."""
    objeto = _objeto_resultado(stdout)
    eventos = _eventos(stdout)
    base = SaidaInterpretada(ferramentas=_ferramentas(eventos), info_limite=_info_limite(eventos))
    if objeto is None:
        return base.falha(f"{_ERRO_JSON}: stdout sem objeto `type: result`", "formato")
    base = replace(
        base,
        uso={campo: objeto[campo] for campo in CAMPOS_DE_USO if campo in objeto},
        permissoes_negadas=list(objeto.get("permission_denials") or []),
    )
    if objeto.get("is_error"):
        detalhe = str(objeto.get("result", ""))[-500:]
        return base.falha(f"erro do Claude ({objeto.get('subtype')}): {detalhe}", "processo")
    resultado = objeto.get("result")
    if not isinstance(resultado, str):
        return base.falha(f"{_ERRO_JSON}: `result` ausente ou não texto", "formato")
    if not com_schema:
        return replace(base, resultado=resultado)
    estruturado = objeto.get("structured_output")
    if not isinstance(estruturado, dict):
        return base.falha(f"{_ERRO_JSON}: `structured_output` ausente ou não objeto", "formato")
    return replace(base, resultado=resultado, json=estruturado)


@dataclass(frozen=True, kw_only=True)
class Execucao:
    """Uma tentativa crua (processo já terminado ou abandonado), antes de `interpretar_execucao`."""

    codigo: int | None
    """`None` quando o processo não chegou a rodar ou estourou o timeout."""
    stdout: str
    stderr: str
    duracao: float
    erro: str | None
    """Erro antes do parse (timeout, binário que não abre); `None` se o processo terminou."""
    timeout: bool = False


def _executar(argv: list[str], prompt: str, cwd: Path, timeout_s: float) -> Execucao:
    inicio = time.monotonic()
    try:
        processo = subprocess.Popen(
            argv,
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
    except OSError as erro:
        erro_abrir = f"não foi possível executar {argv[0]}: {erro}"
        return Execucao(codigo=None, stdout="", stderr="", duracao=time.monotonic() - inicio, erro=erro_abrir)
    try:
        stdout, stderr = processo.communicate(prompt, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        _matar_grupo(processo)
        stdout, stderr = _drenar(processo)
        duracao = time.monotonic() - inicio
        return Execucao(
            codigo=None,
            stdout=stdout,
            stderr=stderr,
            duracao=duracao,
            erro=f"timeout após {timeout_s:g} s",
            timeout=True,
        )
    duracao = time.monotonic() - inicio
    return Execucao(codigo=processo.returncode, stdout=stdout, stderr=stderr, duracao=duracao, erro=None)


def _matar_grupo(processo: subprocess.Popen[str]) -> None:
    """SIGTERM no grupo do processo (o CLI e os filhos dele), espera até `_GRACA_KILL_S` e SIGKILL no que sobrou.

    O SIGKILL final vale mesmo se o líder já saiu: um neto vivo seguraria o pipe e travaria o `communicate`.
    (Reuso do PGID por outro grupo dentro da graça de `_GRACA_KILL_S` é só teórico e não é tratado.)
    """
    try:
        os.killpg(processo.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    with contextlib.suppress(subprocess.TimeoutExpired):
        processo.wait(timeout=_GRACA_KILL_S)
    with contextlib.suppress(ProcessLookupError):
        os.killpg(processo.pid, signal.SIGKILL)


def _drenar(processo: subprocess.Popen[str]) -> tuple[str, str]:
    """Lê o resto dos pipes depois do kill do grupo, esperando no máximo `_GRACA_KILL_S`.

    Um descendente que criou a própria sessão (`setsid`) escapa do `killpg` e pode segurar os pipes herdados para
    sempre; sem esse limite o `communicate` não voltaria e o timeout deixaria de valer. Nesse caso os pipes são
    fechados e segue o que já foi lido (o `TimeoutExpired` traz os bytes acumulados pelos dois `communicate`).
    """
    try:
        return processo.communicate(timeout=_GRACA_KILL_S)
    except subprocess.TimeoutExpired as estouro:
        for pipe in (processo.stdout, processo.stderr):
            if pipe is not None:
                with contextlib.suppress(OSError):
                    pipe.close()
        processo.poll()
        return _texto(estouro.stdout), _texto(estouro.stderr)


def _texto(dados: bytes | str | None) -> str:
    if dados is None:
        return ""
    return dados if isinstance(dados, str) else dados.decode("utf-8", errors="replace")


def _cauda(texto: str, n: int = 500) -> str:
    return texto.strip()[-n:]


def _e_limite(saida: SaidaInterpretada, erro_do_stdout: str | None, stderr: str) -> bool:
    """A falha é o limite de uso do plano (ver o módulo): `rate_limit_event` bloqueado, 429 ou o texto do limite no
    erro tirado do stdout (o `result` de um `is_error`) ou no stderr."""
    texto = " | ".join(p for p in (erro_do_stdout, _cauda(stderr)) if p)
    return _limite_bloqueado(saida.info_limite) or sinal_de_limite(texto, saida.uso.get("api_error_status"))


def interpretar_execucao(execucao: Execucao, *, com_schema: bool) -> SaidaInterpretada:
    """Uma tentativa inteira: erro antes do parse (`timeout`/`binario`), depois o stdout, o código de saída e, por
    fim, a política de limite de uso (o único lugar que decide a categoria `limite`)."""
    if execucao.erro is not None:
        return SaidaInterpretada().falha(execucao.erro, "timeout" if execucao.timeout else "binario")
    saida = interpretar_saida(execucao.stdout, com_schema=com_schema)
    erro_do_stdout = saida.erro
    if execucao.codigo != 0:
        # O erro já interpretado (ex.: `is_error` com `subtype`/`result`) vem antes; o stderr não se perde.
        detalhe = " | ".join(p for p in (saida.erro, _cauda(execucao.stderr)) if p) or _cauda(execucao.stdout)
        saida = saida.falha(f"processo saiu com código {execucao.codigo}: {detalhe}", "processo")
    if saida.erro is not None and _e_limite(saida, erro_do_stdout, execucao.stderr):
        saida = replace(saida, categoria="limite")
    return saida


def reservar_numero(dir_log: Path, sistema: str) -> int:
    """Reserva o número `NNN` da próxima chamada em `dir_log` (que precisa existir) e devolve-o.

    Segue os logs já existentes (retomada de um lote não sobrescreve) e é único entre **todos** os sistemas. Atômico
    entre processos e threads: sob `flock` em `dir_log/.numeracao.lock`, calcula `max + 1` e cria vazio o log da 1ª
    tentativa (`<NNN>-<sistema>-t1.log`, reescrito depois por `ExecutorClaude`). O `flock` é necessário: só o
    `open(..., "x")` não garante número único entre nomes de sistema diferentes.
    """
    with (dir_log / _ARQUIVO_TRAVA).open("a") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        try:
            numeros = [int(m.group(1)) for p in dir_log.iterdir() if (m := _LOG_NUMERADO.match(p.name))]
            numero = max(numeros, default=0) + 1
            # Sob a trava o arquivo não pode existir (`max + 1` acabou de ver todo o `dir_log`); o "x" só afirma isso.
            (dir_log / f"{numero:03d}-{sistema}-t1.log").open("x").close()
            return numero
        finally:
            fcntl.flock(trava, fcntl.LOCK_UN)


class ExecutorClaude:
    """Roda `claude -p` com log por tentativa em `dir_log` e uma linha de uso por tentativa em `arquivo_uso`."""

    def __init__(self, dir_log: Path, arquivo_uso: Path, *, binario: Sequence[str] | None = None) -> None:
        self.dir_log = dir_log
        self.arquivo_uso = arquivo_uso
        self.binario = list(binario) if binario is not None else binario_claude()

    def rodar(
        self,
        *,
        prompt: str,
        sistema: Path,
        cwd: Path,
        tools: Sequence[str],
        add_dirs: Sequence[Path] = (),
        schema: Path | None = None,
        restricted: bool = True,
        timeout_s: float = TIMEOUT_PADRAO_S,
        modelo: str | None = None,
        esforco: Esforco | None = None,
        formato: Formato = "json",
        tentativas: int = TENTATIVAS,
    ) -> RespostaClaude:
        """Uma chamada com até `tentativas` tentativas; falha volta em `RespostaClaude.erro` (ver o módulo).

        A tentativa repetida vê o `cwd` como a anterior o deixou (sem desfazer nada): a guarda de escrita e o
        relatório de quem chama cobrem o staging inteiro, não só a última tentativa.
        """
        if not cwd.is_dir():
            raise ValueError(f"cwd inexistente: {cwd}")
        if timeout_s <= 0:
            raise ValueError(f"timeout_s precisa ser positivo: {timeout_s}")
        if tentativas < 1:
            raise ValueError(f"tentativas precisa ser pelo menos 1: {tentativas}")
        argv = montar_comando(
            self.binario,
            sistema=sistema,
            tools=tools,
            add_dirs=add_dirs,
            schema=schema,
            restricted=restricted,
            modelo=modelo,
            esforco=esforco,
            formato=formato,
        )
        cwd = cwd.resolve()
        self.dir_log.mkdir(parents=True, exist_ok=True)
        self.arquivo_uso.parent.mkdir(parents=True, exist_ok=True)
        chamada = reservar_numero(self.dir_log, sistema.stem)
        duracao = 0.0
        for tentativa in range(1, tentativas + 1):
            log_path = self.dir_log / f"{chamada:03d}-{sistema.stem}-t{tentativa}.log"
            inicio = datetime.now(UTC)
            execucao = _executar(argv, prompt, cwd, timeout_s)
            duracao += execucao.duracao
            saida = interpretar_execucao(execucao, com_schema=schema is not None)
            self._gravar_log(log_path, argv, cwd, prompt, tentativa, tentativas, execucao)
            self._gravar_uso(chamada, tentativa, sistema.stem, inicio, execucao.duracao, saida, log_path)
            if saida.erro is None:
                break
            # Timeout, binário que não abre e limite de uso não repetem (ver o módulo).
            ultima = tentativa == tentativas or saida.categoria in SEM_NOVA_TENTATIVA
            logger.warning(
                "chamada %03d (%s) tentativa %d/%d falhou%s: %s",
                chamada,
                sistema.stem,
                tentativa,
                tentativas,
                " (falha final)" if ultima else "; repetindo",
                saida.erro,
            )
            if ultima:
                break
        return RespostaClaude.de_saida(saida, duracao=duracao, log_path=log_path, tentativas=tentativa)

    @staticmethod
    def _gravar_log(
        log_path: Path, argv: list[str], cwd: Path, prompt: str, tentativa: int, tentativas: int, execucao: Execucao
    ) -> None:
        situacao = execucao.erro if execucao.erro is not None else f"código de saída {execucao.codigo}"
        log_path.write_text(
            f"# comando: {shlex.join(argv)}\n# cwd: {cwd}\n# tentativa: {tentativa}/{tentativas}\n"
            f"# situação: {situacao}\n# duração: {execucao.duracao:.3f} s\n\n"
            f"## prompt\n{prompt}\n\n## stdout\n{execucao.stdout}\n\n## stderr\n{execucao.stderr}\n",
            encoding="utf-8",
        )

    def _gravar_uso(
        self,
        chamada: int,
        tentativa: int,
        sistema: str,
        inicio: datetime,
        duracao: float,
        saida: SaidaInterpretada,
        log_path: Path,
    ) -> None:
        linha = {
            "chamada": chamada,
            "tentativa": tentativa,
            "sistema": sistema,
            "inicio": inicio.isoformat(),
            "duracao_s": round(duracao, 3),
            "ok": saida.erro is None,
            "erro": saida.erro,
            "categoria": saida.categoria,
            "uso": saida.uso,
            "log": str(log_path),
        }
        with self.arquivo_uso.open("a", encoding="utf-8") as arquivo:
            arquivo.write(json.dumps(linha, ensure_ascii=False) + "\n")
