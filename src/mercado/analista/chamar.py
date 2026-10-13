"""Chamada do analista numa Data de decisão (techspec "Interfaces de Linha de Comando e Agentes", "Pontos de
Integração"): o Claude Code headless lê o workspace e responde com a Decisão, validada e convertida em Ordens.

`decidir(versao, ws, ctx, registro=..., rotulo_data=...)` roda o analista com o `ExecutorClaude` (PRD 2):

    claude -p --output-format stream-json --verbose --restricted --tools Read,Glob,Grep --model <modelo>
        --effort <esforço> --append-system-prompt-file versoes/vNNN/prompt.md --json-schema <decisao.v1.json>

com cwd = `ws/` (só `snapshot/`, `vault/` e `LEIA-ME.md`) e o prompt "Data de decisão: <D ou P0>. ..." pelo stdin.
Cada tentativa tem 20 min (`TIMEOUT_DECISAO_S`) e uma chamada só do executor (`tentativas=1`): a nova tentativa é
daqui, com a mensagem certa. A falha de cada tentativa é a `RespostaClaude.categoria` do executor (`processo`,
`formato`, `timeout`, `limite`, `binario`) ou, daqui, `validacao` e `guarda`. Desfechos (`ResultadoDecisao.status`),
sempre registrados, nunca exceção:

- `valida`: a Decisão passou no schema e nas regras de D (`analista.regras.validar`) e virou Ordens
  (`analista.conversao.para_ordens`), na 1ª ou na 2ª tentativa;
- `sem_novas_posicoes` (RF-14): a 2ª tentativa também falhou (Decisão inválida, saída sem `structured_output`, erro
  do processo diferente do da 1ª), ou o tempo estourou (sem nova tentativa: outros 20 min dobrariam a espera). As
  posições abertas ficam como estão (nenhuma Ordem);
- `pausa`: o limite de uso do plano (categoria `limite`: `rate_limit_event` bloqueado, 429 ou o texto do limite), em
  qualquer tentativa, **sem gastar a nova tentativa**; o Claude Code que não abre (`binario`, sem nova tentativa:
  não melhora sozinho); ou, como fallback para uma mensagem de limite que o sinal não reconhece, o mesmo erro de
  processo (`is_error`, código de saída ≠ 0) nas duas tentativas. A Rodada fica `pausada` e refaz esta Decisão ao
  retomar;
- `violacao`: a guarda de escrita achou alteração no `ws/` (desfeita) ou no repositório fora dele (`git status`
  novo; não desfeito, só acusado). A Decisão é descartada sem nova tentativa: integridade da Rodada.

A nova tentativa reenvia o prompt com os erros de validação (das regras de D ou da conversão em Ordens, formatados
por `decisao.lista_de_erros`, a mesma forma de `Validacao.mensagem()`) e a Decisão recusada, ou com o aviso de que a
tentativa anterior não produziu uma Decisão. Cada `Tentativa` leva a própria validação e as próprias
Ordens; o `ResultadoDecisao` deriva das tentativas (as Ordens são as da última, só quando `valida`).

**Guarda de escrita** (por tentativa): o `ws/` é fotografado antes e revertido byte a byte depois; com `repo`, o
`git status` do repositório antes e depois, **sem** os logs do executor (`dir_log` e `arquivo_uso`, escritos durante
a chamada: com o registro numa pasta versionada do repositório eles seriam toda vez uma "alteração"). Limitação do
`git status`: só entradas novas (caminho + código) contam, então um arquivo que já estava ` M` e muda de novo durante
a chamada não é acusado. Uma alteração sob `ws/vault/` é escrita no inode compartilhado com a cópia em cache de
`materializar` (hardlink): a reversão recria o arquivo do `ws/` com um inode novo, mas a cópia em cache continua
alterada, então ela é **invalidada** (renomeada para `.invalida-<hash>-<n>`, com um aviso no log, e o próximo
`materializar` a regera). As cópias invalidadas ficam em `runs/vault/` para inspeção; a limpeza é decisão da tarefa 5.
Se a cópia em cache já não existe, isso entra nas alterações (`cache:ausente:<pasta>`) em vez de ser pulado.

**Isolamento de leitura** (aviso, sem mudar o desfecho; a tarefa 5 decide se vira violação): todo `tool_use` com
`file_path`/`path` (ou padrão absoluto do Glob) fora do `ws/` vai para `Tentativa.acessos_fora` e, com as permissões
negadas pelo CLI, para `resultado.json` (`isolamento`) e `decisao.md` ("Avisos de isolamento"). O `--restricted`
já confina as ferramentas de arquivo ao cwd, então uma tentativa de ler `knowledge/` aparece aqui e nas negadas.

**Notas lidas** (RF-24): as declaradas pelo analista (`notas_vault` da última Decisão que passou no schema) e as
efetivamente lidas, dos `tool_use` de Read sob `ws/vault/` no stream-json (`RespostaClaude.ferramentas`).

**Registro** (`gravar_registro`, na pasta da Decisão, fora do `ws/`): `resultado.json` (status, motivo, Versão,
contagens, isolamento e, quando informado, o `codigo` que tomou a Decisão), `tentativas/<k>.json` (prompt, falha, erros,
saída estruturada, uso, ferramentas, permissões negadas, acessos fora do `ws/`, alterações), `uso.json` (por tentativa e
total: duração, custo, tokens, modelos efetivos), `notas_lidas.json`, `decisao.md` (a Decisão legível, ou o motivo de
não haver uma) e, se válida, `decisao.json` e `ordens.jsonl`. Os logs do executor ficam em `log/` e `chamadas.jsonl`.
`resultado.json` e `uso.json` têm formato tipado (`ResumoDecisao`, `UsoDecisao`), escrito aqui e lido por `ler_registro`
(a Rodada e o relatório da Rodada leem por ele: um registro fora do formato é `RegistroInvalido`, nunca zero).
"""

from __future__ import annotations

import functools
import json
import logging
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from mercado.analista.conversao import para_ordens
from mercado.analista.decisao import ARQUIVO_SCHEMA_DECISAO, Decisao, DecisaoInvalida, decisao_json, lista_de_erros
from mercado.analista.regras import ContextoDecisao, Desanonimizador, RegrasDivergentes, Validacao, validar
from mercado.analista.render import decisao_md
from mercado.analista.versao import VersaoAnalista
from mercado.analista.workspace import PASTA_VAULT, Workspace, conferir_workspace
from mercado.arquivos import gravar_atomico, texto_json
from mercado.backtest.ordens import Ordem, linha_jsonl
from mercado.backtest.persistencia import Codigo
from mercado.llm.claude import Categoria, ExecutorClaude, RespostaClaude
from mercado.snapshot import formato as f
from mercado.snapshot.conta import ContaView
from mercado.vault.guarda import (
    EntradaStatus,
    dentro_de,
    fotografar_pasta,
    raiz_do_repositorio,
    relativo_ao_repo,
    reverter_pasta,
    status,
)

logger = logging.getLogger(__name__)

TOOLS_ANALISTA = ("Read", "Glob", "Grep")
TIMEOUT_DECISAO_S = 1200.0
TENTATIVAS_DECISAO = 2
"""A chamada e uma nova tentativa (RF-14)."""
PROMPT = (
    "Data de decisão: {rotulo}. Leia `snapshot/resumo.md` primeiro; consulte o Vault em `vault/` quando útil; "
    "responda com a Decisão."
)
ARQUIVO_RESULTADO = "resultado.json"
ARQUIVO_USO = "uso.json"
ARQUIVO_ORDENS_DECISAO = "ordens.jsonl"
ARQUIVO_DECISAO = "decisao.json"
ARQUIVO_DECISAO_MD = "decisao.md"
ARQUIVO_NOTAS_LIDAS = "notas_lidas.json"
PASTA_TENTATIVAS = "tentativas"
PREFIXO_CACHE_INVALIDO = ".invalida-"
_NUMEROS = re.compile(r"\d+(?:[.,]\d+)?")
_CHAVES_DE_CAMINHO = ("file_path", "path", "notebook_path")

type Status = Literal["valida", "sem_novas_posicoes", "pausa", "violacao"]
type Falha = Categoria | Literal["validacao", "guarda"]


@dataclass(frozen=True)
class Tentativa:
    """Uma tentativa do analista: a `RespostaClaude` como veio e o que se fez com ela. `falha` nula = Decisão válida
    e convertida (`ordens`)."""

    numero: int
    prompt: str
    resposta: RespostaClaude
    falha: Falha | None
    erro: str | None
    """O erro do executor (processo, formato, timeout, limite, binário) ou da guarda."""
    erros_validacao: tuple[str, ...]
    """Os erros das regras de D ou da conversão, crus (`local: mensagem`; `lista_de_erros` formata)."""
    alteracoes: tuple[str, ...]
    """O que a guarda achou: caminhos do `ws/` (desfeitos), do repositório fora dele (`repo:` na frente) e da cópia
    em cache (`cache:`)."""
    acessos_fora: tuple[str, ...] = ()
    """`tool_use` com caminho fora do `ws/` (`Tool: caminho`), na ordem (ver o módulo). Campo, não propriedade: depende
    do `ws/` da chamada, que a resposta não carrega."""
    validacao: Validacao | None = field(default=None, compare=False)
    """A validação desta tentativa (nula se a saída nem chegou a ser validada); fora do `para_json`."""
    ordens: tuple[Ordem, ...] = ()
    """As Ordens da Decisão desta tentativa (só com `falha` nula)."""

    @property
    def bruto(self) -> dict[str, Any] | None:
        """A saída estruturada (`structured_output`) como veio, se veio."""
        return self.resposta.json

    @property
    def uso(self) -> dict[str, Any]:
        return self.resposta.uso

    @property
    def duracao_s(self) -> float:
        return self.resposta.duracao

    @property
    def log(self) -> str:
        return str(self.resposta.log_path)

    @property
    def permissoes_negadas(self) -> tuple[str, ...]:
        return self.resposta.resumo_das_negadas()

    @property
    def ferramentas(self) -> tuple[dict[str, Any], ...]:
        return tuple(self.resposta.ferramentas)

    @property
    def info_limite(self) -> dict[str, Any] | None:
        """O `rate_limit_info` do stream-json (status do limite do plano, reset, utilização)."""
        return self.resposta.info_limite

    def para_json(self) -> dict[str, Any]:
        return {
            "numero": self.numero,
            "falha": self.falha,
            "erro": self.erro,
            "erros_validacao": list(self.erros_validacao),
            "bruto": self.bruto,
            "uso": self.uso,
            "duracao_s": round(self.duracao_s, 3),
            "log": self.log,
            "permissoes_negadas": list(self.permissoes_negadas),
            "acessos_fora": list(self.acessos_fora),
            "ferramentas": list(self.ferramentas),
            "alteracoes": list(self.alteracoes),
            "info_limite": self.info_limite,
            "prompt": self.prompt,
        }


@dataclass(frozen=True)
class ResultadoDecisao:
    """O desfecho e as tentativas; validação, Ordens e notas declaradas derivam das tentativas."""

    status: Status
    motivo: str
    tentativas: tuple[Tentativa, ...]
    notas_lidas: tuple[str, ...] = ()
    """Caminhos (relativos a `vault/`) dos arquivos que o analista leu com Read, na ordem da primeira leitura."""

    @property
    def validacao(self) -> Validacao | None:
        """A última validação feita (a da Decisão válida, se `status == "valida"`)."""
        return next((t.validacao for t in reversed(self.tentativas) if t.validacao is not None), None)

    @property
    def ordens(self) -> tuple[Ordem, ...]:
        return self.tentativas[-1].ordens if self.status == "valida" else ()

    @property
    def decisao(self) -> Decisao | None:
        return self.validacao.decisao if self.status == "valida" and self.validacao is not None else None

    @property
    def notas_declaradas(self) -> tuple[str, ...]:
        """As `notas_vault` da última Decisão que passou no schema (uma tentativa posterior fora do schema não as
        apaga)."""
        lida = next(
            (
                t.validacao.decisao
                for t in reversed(self.tentativas)
                if t.validacao is not None and t.validacao.decisao is not None
            ),
            None,
        )
        return tuple(lida.notas_vault) if lida is not None else ()

    def isolamento(self) -> IsolamentoDecisao:
        """Os avisos de isolamento de todas as tentativas (`tentativa N: Tool: caminho`)."""
        return IsolamentoDecisao(
            acessos_fora=[f"tentativa {t.numero}: {a}" for t in self.tentativas for a in t.acessos_fora],
            permissoes_negadas=[f"tentativa {t.numero}: {n}" for t in self.tentativas for n in t.permissoes_negadas],
        )

    def uso(self) -> UsoTotal:
        """Totais da Decisão (todas as tentativas): duração, custo, tokens e os modelos que responderam."""
        custo = 0.0
        tokens: dict[str, int] = {}
        modelos: set[str] = set()
        for t in self.tentativas:
            custo += float(t.uso.get("total_cost_usd") or 0)
            for chave, valor in (t.uso.get("usage") or {}).items():
                if isinstance(valor, int) and chave.endswith("_tokens"):
                    tokens[chave] = tokens.get(chave, 0) + valor
            modelos |= set(t.uso.get("modelUsage") or {})
        return UsoTotal(
            tentativas=len(self.tentativas),
            duracao_s=round(sum(t.duracao_s for t in self.tentativas), 3),
            custo_usd=round(custo, 6),
            tokens=dict(sorted(tokens.items())),
            modelos=sorted(modelos),
        )


# --- formato do registro (escrito por `gravar_registro`, lido por `ler_registro`) -----------------------------------


class RegistroInvalido(ValueError):
    """Um arquivo do registro de uma Decisão existe mas está fora do formato (truncado, corrompido, editado)."""


class _Registro(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class UsoTotal(_Registro):
    """O uso somado de todas as tentativas de uma Decisão (`uso.json` → `total`)."""

    tentativas: int
    duracao_s: float
    custo_usd: float
    tokens: dict[str, int]
    modelos: list[str]


class UsoTentativa(_Registro):
    numero: int
    duracao_s: float
    uso: dict[str, Any]
    """O uso como o executor informou (`usage`, `total_cost_usd`, `modelUsage`...)."""
    limite: dict[str, Any] | None
    """O `rate_limit_info` do stream-json."""


class UsoDecisao(_Registro):
    """O `uso.json` da Decisão."""

    por_tentativa: list[UsoTentativa]
    total: UsoTotal
    modelo_pedido: str
    esforco: str | None


class IsolamentoDecisao(_Registro):
    """Os avisos de isolamento de leitura (ver o módulo)."""

    acessos_fora: list[str]
    permissoes_negadas: list[str]

    @property
    def com_aviso(self) -> bool:
        return bool(self.acessos_fora or self.permissoes_negadas)


class ResumoDecisao(_Registro):
    """O `resultado.json` da Decisão (gravado por último: a marca de registro completo)."""

    status: Status
    motivo: str
    d: date
    versao: str
    versao_congelada: bool
    tentativas: int
    ordens: int
    falhas: list[Falha | None]
    isolamento: IsolamentoDecisao
    codigo: Codigo | None = None
    """O código da execução que tomou a Decisão (`Codigo.atual()`; None: não informado, como nos registros anteriores
    ao campo): numa Rodada retomada com outro código, mostra quais Decisões vieram de qual."""


@dataclass(frozen=True)
class RegistroDecisao:
    """Um registro completo lido do disco."""

    resumo: ResumoDecisao
    uso: UsoDecisao

    @property
    def concluida(self) -> bool:
        """`valida` ou `sem_novas_posicoes`: a Decisão foi tomada (a Rodada segue com ela)."""
        return self.resumo.status in ("valida", "sem_novas_posicoes")


def _ler_modelo[M: _Registro](arquivo: Path, modelo: type[M]) -> M | None:
    try:
        texto = arquivo.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        return modelo.model_validate_json(texto)
    except ValidationError as erro:
        raise RegistroInvalido(f"{arquivo} fora do formato: {erro}") from erro


def ler_uso(pasta: Path) -> UsoDecisao | None:
    """O `uso.json` de `pasta` (None se não há; `RegistroInvalido` se está fora do formato). Um registro incompleto
    (processo morto entre `uso.json` e `resultado.json`) pode ter só este."""
    return _ler_modelo(pasta / ARQUIVO_USO, UsoDecisao)


def ler_registro(pasta: Path) -> RegistroDecisao | None:
    """O registro de `pasta`: None se está incompleto (sem `resultado.json`); `RegistroInvalido` se algum arquivo está
    fora do formato ou se há `resultado.json` sem `uso.json` (gravado antes dele)."""
    resumo = _ler_modelo(pasta / ARQUIVO_RESULTADO, ResumoDecisao)
    if resumo is None:
        return None
    uso = ler_uso(pasta)
    if uso is None:
        raise RegistroInvalido(f"{pasta} tem {ARQUIVO_RESULTADO} sem {ARQUIVO_USO}")
    return RegistroDecisao(resumo, uso)


class FalhaTentativa(BaseModel):
    """O que o relatório da Rodada lê de um `tentativas/<k>.json` (escrito por `Tentativa.para_json`): o número, a
    falha e os erros. Os outros campos do arquivo (saída bruta, uso, ferramentas, prompt) são ignorados aqui."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    numero: int
    falha: Falha | None
    erro: str | None
    erros_validacao: list[str]


def ler_tentativas(pasta: Path) -> list[FalhaTentativa]:
    """As tentativas gravadas em `pasta/tentativas/` (vazia se não há), em ordem de número. `RegistroInvalido` se
    alguma está fora do formato."""
    dir_tentativas = pasta / PASTA_TENTATIVAS
    if not dir_tentativas.is_dir():
        return []
    lidas = []
    for arquivo in dir_tentativas.glob("*.json"):
        try:
            lidas.append(FalhaTentativa.model_validate_json(arquivo.read_text(encoding="utf-8")))
        except ValidationError as erro:
            raise RegistroInvalido(f"{arquivo} fora do formato: {erro}") from erro
    return sorted(lidas, key=lambda t: t.numero)


def prompt_inicial(rotulo: str) -> str:
    return PROMPT.format(rotulo=rotulo)


def prompt_nova_tentativa(rotulo: str, anterior: Tentativa, anon: Desanonimizador | None = None) -> str:
    """O prompt da 2ª tentativa: os erros de validação e a Decisão recusada, ou o aviso de que não houve Decisão. No
    modo anonimizado (`anon`), os erros (que citam tickers, datas e preços reais) e a Decisão recusada passam pela
    limpeza do `Desanonimizador`."""
    base = prompt_inicial(rotulo)
    if anterior.falha == "validacao":
        recusada = json.dumps(anterior.bruto, ensure_ascii=False, indent=2)
        erros = lista_de_erros(anterior.erros_validacao)
        if anon is not None:
            recusada, erros = anon.anonimizar_texto(recusada), anon.anonimizar_erros(erros)
        return (
            f"{base}\n\nA sua Decisão anterior foi recusada pela validação:\n{erros}\n\n"
            f"Decisão recusada:\n```json\n{recusada}\n```\n\n"
            "Corrija esses pontos e responda com a Decisão completa (todas as revisões e operações novas)."
        )
    return f"{base}\n\nA tentativa anterior terminou sem uma Decisão no formato pedido. Responda com a Decisão."


def _assinatura(erro: str | None) -> str:
    """O erro sem números (durações, ids, horários mudam entre tentativas iguais)."""
    return _NUMEROS.sub("#", erro or "")


def _no_ws(alvo: str, ws: Workspace) -> Path:
    return (Path(alvo) if Path(alvo).is_absolute() else ws.raiz / alvo).resolve()


def _lidas(ferramentas: Sequence[dict[str, Any]], ws: Workspace) -> list[str]:
    vault = ws.vault.resolve()
    lidas: list[str] = []
    for chamada in ferramentas:
        alvo = (chamada.get("input") or {}).get("file_path")
        if chamada.get("name") != "Read" or not isinstance(alvo, str):
            continue
        caminho = _no_ws(alvo, ws)
        if caminho.is_relative_to(vault) and (relativo := caminho.relative_to(vault).as_posix()) not in lidas:
            lidas.append(relativo)
    return lidas


def _acessos_fora(ferramentas: Iterable[dict[str, Any]], ws: Workspace) -> list[str]:
    """Os `tool_use` com `file_path`/`path`/`notebook_path` (ou o `pattern` absoluto do Glob) fora do `ws/`."""
    raiz = ws.raiz.resolve()
    fora: list[str] = []
    for chamada in ferramentas:
        entrada = chamada.get("input") or {}
        alvos = [entrada.get(chave) for chave in _CHAVES_DE_CAMINHO]
        padrao = entrada.get("pattern")
        if chamada.get("name") == "Glob" and isinstance(padrao, str) and Path(padrao).is_absolute():
            alvos.append(padrao)
        for alvo in alvos:
            if isinstance(alvo, str) and alvo and not _no_ws(alvo, ws).is_relative_to(raiz):
                fora.append(f"{chamada.get('name', '?')}: {alvo}")
    return fora


# --- guarda de escrita -----------------------------------------------------------------------------------------


def _status_sem_logs(repo: Path, executor: ExecutorClaude) -> frozenset[EntradaStatus]:
    """O `git status` de `repo` sem os logs do executor (escritos durante a chamada; ver o módulo)."""
    raiz = raiz_do_repositorio(repo)
    logs = [
        relativo_ao_repo(raiz, p) for p in (executor.dir_log, executor.arquivo_uso) if p.resolve().is_relative_to(raiz)
    ]
    return frozenset(e for e in status(raiz) if not any(dentro_de(e.caminho, log) for log in logs))


def _invalidar_cache(copia: Path) -> str:
    """Renomeia a cópia em cache do Vault (alterada pelo inode compartilhado) para que `materializar` a regere; devolve
    a alteração a registrar (`cache:<invalidada>`, ou `cache:ausente:<cópia>` se ela já não existe)."""
    if not copia.is_dir():
        logger.warning("ws/vault/ alterado, mas a cópia em cache %s já não existe: nada a invalidar", copia)
        return f"cache:ausente:{copia}"
    n = 1
    while (destino := copia.with_name(f"{PREFIXO_CACHE_INVALIDO}{copia.name}-{n}")).exists():
        n += 1
    copia.rename(destino)
    logger.warning("ws/vault/ alterado pelo analista: cópia em cache do Vault invalidada em %s", destino)
    return f"cache:{destino}"


def _rodar(
    versao: VersaoAnalista,
    ws: Workspace,
    executor: ExecutorClaude,
    timeout_s: float,
    repo: Path | None,
    prompt: str,
) -> tuple[RespostaClaude, list[str]]:
    """Uma chamada do executor com a guarda de escrita (ver o módulo): a resposta e as alterações achadas."""
    foto = fotografar_pasta(ws.raiz)
    antes = _status_sem_logs(repo, executor) if repo is not None else frozenset[EntradaStatus]()

    def guardar() -> list[str]:
        alteracoes = reverter_pasta(foto)
        if any(dentro_de(a, PASTA_VAULT) for a in alteracoes):
            alteracoes.append(_invalidar_cache(ws.copia_vault))
        if repo is not None:
            alteracoes += sorted(f"repo:{e.caminho}" for e in _status_sem_logs(repo, executor) - antes)
        return alteracoes

    try:
        resposta = executor.rodar(
            prompt=prompt,
            sistema=versao.arquivo_prompt,
            cwd=ws.raiz,
            tools=TOOLS_ANALISTA,
            schema=ARQUIVO_SCHEMA_DECISAO,
            timeout_s=timeout_s,
            modelo=versao.dados.modelo,
            esforco=versao.dados.esforco,
            formato="stream-json",
            tentativas=1,
        )
    except BaseException:
        # Erro de infraestrutura do executor: reverte mesmo assim, mas uma falha da reversão não esconde o original.
        try:
            guardar()
        except Exception:
            logger.exception("falha ao reverter o workspace %s depois de um erro do executor", ws.raiz)
        raise
    return resposta, guardar()


# --- tentativas e desfecho -------------------------------------------------------------------------------------


def _avaliar(
    resposta: RespostaClaude, ctx: ContextoDecisao, anon: Desanonimizador | None
) -> tuple[Validacao, tuple[Ordem, ...], tuple[str, ...]]:
    """Valida a saída estruturada e converte em Ordens: a validação, as Ordens e os erros crus (vazio = válida)."""
    validacao = validar(resposta.json or {}, ctx, anon)
    if not validacao.valida:
        return validacao, (), tuple(str(e) for e in validacao.erros)
    try:
        return validacao, tuple(para_ordens(validacao)), ()
    except DecisaoInvalida as invalida:
        return validacao, (), tuple(str(e) for e in invalida.erros)


def _tentar(
    numero: int,
    prompt: str,
    *,
    rodar: Callable[[str], tuple[RespostaClaude, list[str]]],
    ws: Workspace,
    ctx: ContextoDecisao,
    anon: Desanonimizador | None,
) -> Tentativa:
    resposta, alteracoes = rodar(prompt)
    falha: Falha | None = resposta.categoria
    erro = resposta.erro
    validacao: Validacao | None = None
    ordens: tuple[Ordem, ...] = ()
    erros_validacao: tuple[str, ...] = ()
    if alteracoes:
        falha, erro = "guarda", "escrita fora do permitido (ws/ desfeito): " + ", ".join(alteracoes[:10])
    elif falha is None:
        validacao, ordens, erros_validacao = _avaliar(resposta, ctx, anon)
        falha = "validacao" if erros_validacao else None
    return Tentativa(
        numero=numero,
        prompt=prompt,
        resposta=resposta,
        falha=falha,
        erro=erro,
        erros_validacao=erros_validacao,
        alteracoes=tuple(alteracoes),
        acessos_fora=tuple(_acessos_fora(resposta.ferramentas, ws)),
        validacao=validacao,
        ordens=ordens,
    )


def _desfecho(tentativas: Sequence[Tentativa]) -> tuple[Status, str] | None:
    """O desfecho depois da última tentativa, ou `None` se cabe uma nova tentativa."""
    ultima = tentativas[-1]
    n = f"tentativa {ultima.numero}"
    match ultima.falha:
        case None:
            return "valida", f"Decisão válida na {n}"
        case "guarda":
            return "violacao", f"guarda de escrita na {n}: {ultima.erro}"
        case "limite":
            return "pausa", f"limite de uso do plano na {n}: {ultima.erro}"
        case "binario":
            return "pausa", f"o Claude Code não abriu na {n}: {ultima.erro}"
        case "timeout":
            return "sem_novas_posicoes", f"{ultima.erro} na {n} (sem nova tentativa)"
    if ultima.numero < TENTATIVAS_DECISAO:
        return None
    primeira = tentativas[0]
    if ultima.falha == primeira.falha == "processo" and _assinatura(ultima.erro) == _assinatura(primeira.erro):
        return "pausa", f"o mesmo erro do processo nas duas tentativas (possível limite de uso): {ultima.erro}"
    detalhe = "; ".join(ultima.erros_validacao[:3]) if ultima.falha == "validacao" else ultima.erro
    return "sem_novas_posicoes", f"{ultima.falha} na {n}: {detalhe}"


def chamar_analista(
    versao: VersaoAnalista,
    ws: Workspace,
    ctx: ContextoDecisao,
    *,
    rotulo_data: str,
    executor: ExecutorClaude,
    anon: Desanonimizador | None = None,
    timeout_s: float = TIMEOUT_DECISAO_S,
    repo: Path | None = None,
) -> ResultadoDecisao:
    """Roda o analista sobre `ws` e valida contra `ctx` (ver o módulo). `repo`: o repositório cujo `git status` a
    guarda confere (nada novo fora do `ws/` e dos logs do executor); os logs do `executor` precisam estar fora do
    `ws/`. Levanta `RegrasDivergentes` se `ctx` não foi montado com as Regras de risco da Versão."""
    conferir_workspace(ws)
    if ctx.cfg != versao.cfg():
        raise RegrasDivergentes(
            f"o contexto de D foi montado com outras Regras que as da Versão {versao.id} (risco.yaml)"
        )
    raiz = ws.raiz.resolve()
    for pasta in (executor.dir_log, executor.arquivo_uso):
        if pasta.resolve().is_relative_to(raiz):
            raise ValueError(f"os logs do executor ({pasta}) não podem ficar dentro do workspace {ws.raiz}")
    rodar = functools.partial(_rodar, versao, ws, executor, timeout_s, repo)
    tentativas: list[Tentativa] = []
    desfecho: tuple[Status, str] | None = None
    while desfecho is None:
        numero = len(tentativas) + 1
        prompt = (
            prompt_inicial(rotulo_data) if numero == 1 else prompt_nova_tentativa(rotulo_data, tentativas[-1], anon)
        )
        tentativas.append(_tentar(numero, prompt, rodar=rodar, ws=ws, ctx=ctx, anon=anon))
        desfecho = _desfecho(tentativas)
    lidas: list[str] = []
    for t in tentativas:
        lidas += [n for n in _lidas(t.ferramentas, ws) if n not in lidas]
    return ResultadoDecisao(
        status=desfecho[0], motivo=desfecho[1], tentativas=tuple(tentativas), notas_lidas=tuple(lidas)
    )


# --- registro --------------------------------------------------------------------------------------------------


def _avisos_de_isolamento(resultado: ResultadoDecisao) -> list[str]:
    """A seção "Avisos de isolamento" do `decisao.md` (vazia sem avisos)."""
    isolamento = resultado.isolamento()
    if not isolamento.com_aviso:
        return []
    linhas = ["## Avisos de isolamento", ""]
    linhas += [f"- acesso fora do ws/: {a}" for a in isolamento.acessos_fora]
    linhas += [f"- permissão negada: {n}" for n in isolamento.permissoes_negadas]
    return [*linhas, ""]


def _md_sem_decisao(resultado: ResultadoDecisao, d: date) -> str:
    titulo = {"sem_novas_posicoes": "sem novas posições", "pausa": "pausada", "violacao": "descartada"}
    linhas = f.cabecalho(f"Decisão em {f.data(d)}: {titulo.get(resultado.status, resultado.status)}", d)
    linhas += [f"Motivo: {resultado.motivo}", ""]
    if resultado.status == "sem_novas_posicoes":
        linhas += ["As posições abertas ficam como estão; nenhuma operação nova.", ""]
    for t in resultado.tentativas:
        linhas += [f"## Tentativa {t.numero}: {t.falha or 'ok'}", ""]
        if t.erro:
            linhas += [f"Erro: {t.erro}", ""]
        linhas += [lista_de_erros(t.erros_validacao), ""] if t.erros_validacao else []
    return f.documento(linhas + _avisos_de_isolamento(resultado))


def gravar_registro(
    pasta: Path,
    resultado: ResultadoDecisao,
    *,
    d: date,
    conta: ContaView,
    versao: VersaoAnalista,
    codigo: Codigo | None = None,
) -> None:
    """Grava o registro da Decisão em `pasta` (ver o módulo); `resultado.json` por último (marca de completo)."""
    for t in resultado.tentativas:
        gravar_atomico(pasta / PASTA_TENTATIVAS / f"{t.numero}.json", texto_json(t.para_json()))
    uso = UsoDecisao(
        por_tentativa=[
            UsoTentativa(numero=t.numero, duracao_s=round(t.duracao_s, 3), uso=t.uso, limite=t.info_limite)
            for t in resultado.tentativas
        ],
        total=resultado.uso(),
        modelo_pedido=versao.dados.modelo,
        esforco=versao.dados.esforco,
    )
    gravar_atomico(pasta / ARQUIVO_USO, texto_json(uso.model_dump(mode="json")))
    notas = {
        "declaradas": list(resultado.notas_declaradas),
        "lidas": list(resultado.notas_lidas),
        "fonte_lidas": "tool_use Read sob vault/ (stream-json)",
    }
    gravar_atomico(pasta / ARQUIVO_NOTAS_LIDAS, texto_json(notas))
    decisao = resultado.decisao
    if decisao is not None:
        gravar_atomico(pasta / ARQUIVO_DECISAO, decisao_json(decisao))
        md = decisao_md(decisao, d, conta)
        avisos = _avisos_de_isolamento(resultado)
        gravar_atomico(pasta / ARQUIVO_DECISAO_MD, f.documento([md.rstrip("\n"), "", *avisos]) if avisos else md)
        gravar_atomico(pasta / ARQUIVO_ORDENS_DECISAO, "".join(linha_jsonl(o) + "\n" for o in resultado.ordens))
    else:
        gravar_atomico(pasta / ARQUIVO_DECISAO_MD, _md_sem_decisao(resultado, d))
    resumo = ResumoDecisao(
        status=resultado.status,
        motivo=resultado.motivo,
        d=d,
        versao=versao.id,
        versao_congelada=versao.congelada,
        tentativas=len(resultado.tentativas),
        ordens=len(resultado.ordens),
        falhas=[t.falha for t in resultado.tentativas],
        isolamento=resultado.isolamento(),
        codigo=codigo,
    )
    gravar_atomico(pasta / ARQUIVO_RESULTADO, texto_json(resumo.model_dump(mode="json")))


def decidir(
    versao: VersaoAnalista,
    ws: Workspace,
    ctx: ContextoDecisao,
    *,
    registro: Path,
    rotulo_data: str,
    anon: Desanonimizador | None = None,
    executor: ExecutorClaude | None = None,
    timeout_s: float = TIMEOUT_DECISAO_S,
    repo: Path | None = None,
    codigo: Codigo | None = None,
) -> ResultadoDecisao:
    """Uma Decisão completa: `chamar_analista` e `gravar_registro` em `registro` (fora do `ws/`; não pode ter um
    registro completo, `FileExistsError`). O executor padrão grava os logs em `registro/log/`. Os desfechos do
    analista voltam na `RespostaClaude` e sempre geram registro; um erro de infraestrutura do próprio executor sobe
    como exceção sem registro (o `ws/` é revertido antes)."""
    if (registro / ARQUIVO_RESULTADO).exists():
        raise FileExistsError(f"{registro} já tem o registro de uma Decisão")
    registro.mkdir(parents=True, exist_ok=True)
    executor = executor or ExecutorClaude(registro / "log", registro / "chamadas.jsonl")
    resultado = chamar_analista(
        versao, ws, ctx, rotulo_data=rotulo_data, executor=executor, anon=anon, timeout_s=timeout_s, repo=repo
    )
    gravar_registro(registro, resultado, d=ctx.d, conta=ctx.conta, versao=versao, codigo=codigo)
    return resultado
