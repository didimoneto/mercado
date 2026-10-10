"""Lote de curadoria (techspec, "Interfaces de Linha de Comando e Agentes"): orquestra curador → verificador →
correção (no máximo 1 ciclo) → relatório.

Este módulo só orquestra; o staging, o estado e a análise das pendências ficam em `mercado.vault.estado_lote`, a
saída do verificador em `mercado.vault.verificacao`, o relatório em `mercado.vault.relatorio_lote` e a incorporação
ao Vault em `mercado.vault.aprovar`.

Etapas (`ETAPAS`), cada uma registrada em `estado.json` como `ok`, `pulada` ou `falhou`:

1. `curador`: escreve as notas no staging (cwd = staging; Read, Write, Edit, Glob, Grep, WebSearch, WebFetch;
   `--add-dir knowledge` para ler o Vault aprovado).
2. `verificacao`: o verificador (Read, Glob, Grep, WebFetch, WebSearch; `--json-schema verificacao.json`) confere
   cada afirmação de cada nota contra a fonte citada. A saída validada fica em `Estado.verificacoes` (a fonte de
   verdade); `verificacao-1.json` é só uma cópia para o usuário.
3. `correcao`: se há pendências (do verificador ou da integridade), o curador corrige uma vez (`ConfigLote.corrigir`).
4. `reverificacao`: o verificador confere de novo as notas com pendência, alteradas ou novas desde a 1ª verificação.
5. `relatorio`: notas sem pendência passam a `status: verificada`; sai `relatorio.md`.

Depois de cada chamada de agente, a guarda de escrita (`mercado.vault.guarda`) desfaz qualquer escrita fora do
staging e aborta o Lote (`situacao: abortado`, definitivo). Dentro do staging o curador pode escrever, inclusive
nos arquivos de controle (`estado.json`, `verificacao-*.json`): por isso nada é relido do disco durante o Lote e
`gravar_estado` os regrava a partir da memória ao fim de **toda** chamada de agente (inclusive a interrompida por
exceção, como Ctrl+C) e depois de cada etapa. Só um processo morto sem chance de rodar o `finally` (SIGKILL) deixa
no disco o `estado.json` que o curador escreveu (ver PENDENCIAS). Uma chamada que falha (depois do retry do
executor) para o Lote na etapa (`situacao: em_andamento`) com um relatório parcial que diz o que falhou; `retomar`
refaz a partir da primeira etapa que não terminou bem (as seguintes são refeitas também). O executor repete a
chamada no mesmo cwd, então a guarda e o relatório olham o staging inteiro, não só a última tentativa.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from mercado.config import PROMPTS_VAULT
from mercado.llm.claude import TIMEOUT_PADRAO_S, ExecutorClaude, RespostaClaude
from mercado.problemas import linha_de_problema
from mercado.vault import guarda
from mercado.vault.estado_lote import (
    ARQUIVO_USO,
    PASTA_LOG,
    Analise,
    Estado,
    EstadoEtapa,
    Etapa,
    LoteNaoPronto,
    Rodada,
    analisar,
    criar_lote,
    gravar_estado,
    ler_estado,
    notas_do_lote,
    pasta_do_lote,
    sha,
)
from mercado.vault.incorporar import definir_campo
from mercado.vault.nota import ARQUIVO_NOTAS_DO_CURADOR, ARQUIVO_RELATORIO
from mercado.vault.relatorio_lote import escrever_relatorio
from mercado.vault.verificacao import ARQUIVO_SCHEMA, Verificacao


@dataclass(frozen=True)
class Agente:
    """Um dos dois agentes do Lote: prompt de sistema (`<sistema>.md` em `ConfigLote.prompts`), tools, se lê o
    Vault aprovado (`--add-dir`) e se responde no schema da verificação (`--json-schema`)."""

    sistema: str
    tools: tuple[str, ...]
    le_vault: bool
    com_schema: bool


CURADOR = Agente("curador", ("Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch"), True, False)
VERIFICADOR = Agente("verificador", ("Read", "Glob", "Grep", "WebFetch", "WebSearch"), False, True)


@dataclass(frozen=True)
class ConfigLote:
    """Prompts, schema e parâmetros das chamadas (os padrões são os versionados do projeto)."""

    prompts: Path = PROMPTS_VAULT
    schema: Path = ARQUIVO_SCHEMA
    modelo: str | None = None
    timeout_s: float = TIMEOUT_PADRAO_S
    corrigir: bool = True
    """Roda o (único) ciclo de correção quando há pendências; `False` o desliga (testes `-m llm` baratos)."""


@dataclass(frozen=True)
class ResultadoLote:
    lote: str
    staging: Path
    relatorio: Path
    estado: Estado

    @property
    def concluido(self) -> bool:
        return self.estado.situacao == "concluido"


# --- prompts ---------------------------------------------------------------------------------------------------


def _prompt_curador(raiz: Path, estado: Estado, staging: Path) -> str:
    topicos = "\n".join(f"- {t}" for t in estado.topicos)
    return (
        f"Lote de curadoria: {estado.lote}\nÁrea: {estado.area}\nData de hoje (consultado_em): {estado.hoje}\n"
        f"Vault aprovado (somente leitura): {raiz.resolve()}\n"
        f"Staging do Lote (escreva só aqui): {staging.resolve()}\n\n"
        f"Escreva uma nota por tópico (ou mais, se um tópico pedir um Caso ou uma regra com versões):\n{topicos}\n\n"
        f"Se já houver notas deste Lote no staging (Lote retomado), continue a partir delas.\n"
        f"Ao terminar, escreva {ARQUIVO_NOTAS_DO_CURADOR}."
    )


def _prompt_correcao(estado: Estado, analise: Analise) -> str:
    blocos = [
        f"### {sit.caminho.name}\n\n" + "\n".join(f"- {p.linha()}" for p in sit.pendencias)
        for sit in analise.notas
        if sit.pendente
    ]
    gerais = "\n".join(f"- {linha_de_problema(p)}" for p in analise.problemas_gerais)
    return (
        f"Correção do Lote {estado.lote} (área {estado.area}; data de hoje {estado.hoje}).\n"
        "Corrija só as notas abaixo, conforme as pendências do verificador e da integridade "
        "(o JSON completo está em verificacao-1.json):\n\n"
        + "\n\n".join(blocos)
        + (f"\n\nProblemas gerais da integridade:\n{gerais}" if gerais else "")
        + f"\n\nAtualize {ARQUIVO_NOTAS_DO_CURADOR} com o que mudou."
    )


def _prompt_verificador(estado: Estado, nomes: Sequence[str], rodada: Rodada) -> str:
    lista = "\n".join(f"- {nome}.md" for nome in nomes)
    titulo = "Verificação" if rodada == 1 else "Reverificação (depois da correção do curador)"
    return (
        f"{titulo} do Lote {estado.lote} (área {estado.area}). Confira, no diretório atual, cada uma destas notas "
        f"e devolva uma entrada para cada uma:\n{lista}"
    )


# --- etapas ----------------------------------------------------------------------------------------------------


def _negadas(resposta: RespostaClaude) -> tuple[str, ...]:
    saida = []
    for negada in resposta.permissoes_negadas:
        bruto = negada.get("tool_input")
        entrada: dict[str, Any] = bruto if isinstance(bruto, dict) else {}
        alvo = entrada.get("file_path") or entrada.get("path") or entrada.get("url") or ""
        saida.append(f"{negada.get('tool_name', '?')}: {alvo}" if alvo else str(negada.get("tool_name", "?")))
    return tuple(saida)


class _Execucao:
    """Roda as etapas de um Lote, gravando `estado.json` (e as cópias da verificação) depois de cada uma."""

    def __init__(self, raiz: Path, staging: Path, estado: Estado, cfg: ConfigLote, executor: ExecutorClaude) -> None:
        self.raiz, self.staging, self.estado, self.cfg, self.executor = raiz, staging, estado, cfg, executor

    def _marcar(self, etapa: Etapa, situacao: Literal["ok", "pulada", "falhou"], **extra: Any) -> None:
        self.estado.etapas[etapa] = EstadoEtapa(situacao=situacao, **extra)
        gravar_estado(self.staging, self.estado)

    def _conferir_guarda(self, foto: guarda.Fotografia) -> None:
        """Desfaz escrita fora do staging; se houve, aborta o Lote (definitivo) e repassa `GuardaViolada`."""
        try:
            guarda.conferir_e_reverter(foto)
        except guarda.GuardaViolada as violacao:
            self.estado.situacao = "abortado"
            self.estado.erro = str(violacao)
            gravar_estado(self.staging, self.estado)
            raise

    def _agente(self, agente: Agente, prompt: str) -> RespostaClaude:
        foto = guarda.fotografar(self.raiz, self.staging)
        try:
            resposta = self.executor.rodar(
                prompt=prompt,
                sistema=self.cfg.prompts / f"{agente.sistema}.md",
                cwd=self.staging,
                tools=agente.tools,
                add_dirs=[self.raiz] if agente.le_vault else [],
                schema=self.cfg.schema if agente.com_schema else None,
                timeout_s=self.cfg.timeout_s,
                modelo=self.cfg.modelo,
            )
        finally:
            # Primeiro desfaz o que o agente escreveu nos arquivos de controle do staging (a guarda não olha o
            # staging): mesmo se a chamada foi interrompida (Ctrl+C), `estado.json` volta a ser o da memória. A
            # guarda roda mesmo se essa gravação falhar.
            try:
                gravar_estado(self.staging, self.estado)
            finally:
                self._conferir_guarda(foto)
        return resposta

    def curador(self) -> bool:
        resposta = self._agente(CURADOR, _prompt_curador(self.raiz, self.estado, self.staging))
        negadas = _negadas(resposta)
        if not resposta.ok:
            self._marcar("curador", "falhou", erro=resposta.erro, permissoes_negadas=negadas)
            return False
        if not notas_do_lote(self.raiz, self.staging):
            self._marcar("curador", "falhou", erro="o curador não escreveu nenhuma nota", permissoes_negadas=negadas)
            return False
        self._marcar("curador", "ok", permissoes_negadas=negadas)
        return True

    def _verificar(self, etapa: Etapa, rodada: Rodada, nomes: Sequence[str]) -> bool:
        resposta = self._agente(VERIFICADOR, _prompt_verificador(self.estado, nomes, rodada))
        negadas = _negadas(resposta)
        if not resposta.ok or resposta.json is None:
            self._marcar(etapa, "falhou", erro=resposta.erro or "verificador sem JSON", permissoes_negadas=negadas)
            return False
        try:
            verificacao = Verificacao.model_validate(resposta.json)
        except ValidationError as erro:
            self._marcar(etapa, "falhou", erro=f"resposta fora do schema: {erro}", permissoes_negadas=negadas)
            return False
        self.estado.verificacoes[rodada] = verificacao
        caminhos = {n.nome: n.caminho for n in notas_do_lote(self.raiz, self.staging)}
        for nome in verificacao.por_nome():
            if nome in caminhos and nome in nomes:
                self.estado.verificadas[nome] = sha(caminhos[nome])
        self._marcar(etapa, "ok", permissoes_negadas=negadas)
        return True

    def verificacao(self) -> bool:
        self.estado.verificadas.clear()
        self.estado.verificacoes.clear()
        gravar_estado(self.staging, self.estado)  # tira as cópias velhas antes de o verificador rodar
        nomes = [n.nome for n in notas_do_lote(self.raiz, self.staging)]
        return self._verificar("verificacao", 1, nomes)

    def correcao(self) -> bool:
        analise = analisar(self.raiz, self.staging, self.estado)
        if not self.cfg.corrigir or analise.sem_pendencias:
            self._marcar("correcao", "pulada")
            return True
        resposta = self._agente(CURADOR, _prompt_correcao(self.estado, analise))
        negadas = _negadas(resposta)
        if not resposta.ok:
            self._marcar("correcao", "falhou", erro=resposta.erro, permissoes_negadas=negadas)
            return False
        self._marcar("correcao", "ok", permissoes_negadas=negadas)
        return True

    def reverificacao(self) -> bool:
        self.estado.verificacoes.pop(2, None)
        gravar_estado(self.staging, self.estado)
        if self.estado.etapas["correcao"].situacao == "pulada":
            self._marcar("reverificacao", "pulada")
            return True
        primeira = self.estado.verificacoes.get(1)
        pendentes = {v.nome for v in primeira.notas if v.pendente} if primeira else set()
        nomes = [
            n.nome
            for n in notas_do_lote(self.raiz, self.staging)
            if n.nome in pendentes or self.estado.verificadas.get(n.nome) != sha(n.caminho)
        ]
        if not nomes:
            self._marcar("reverificacao", "pulada")
            return True
        for nome in nomes:
            self.estado.verificadas.pop(nome, None)
        return self._verificar("reverificacao", 2, nomes)

    def relatorio(self) -> bool:
        analise = analisar(self.raiz, self.staging, self.estado)
        for sit in analise.notas:
            texto = sit.caminho.read_text(encoding="utf-8")
            novo = definir_campo(texto, "status", "rascunho" if sit.pendente else "verificada")
            if novo != texto:
                antes = sha(sit.caminho)
                sit.caminho.write_text(novo, encoding="utf-8")
                # Só a mudança do `status` não invalida a verificação; um hash que já não batia (nota alterada
                # depois da verificação) continua sem bater, para a pendência não sumir num `analisar` seguinte.
                if self.estado.verificadas.get(sit.nome) == antes:
                    self.estado.verificadas[sit.nome] = sha(sit.caminho)
        # Grava os hashes novos já: se o relatório falhar, `--retomar` não acusa as notas como alteradas.
        gravar_estado(self.staging, self.estado)
        # O relatório sai (já dizendo "concluído") antes de o Lote ser gravado como concluído: se a escrita
        # falhar, o estado continua `em_andamento` sem a etapa `relatorio`, e `--retomar` a refaz.
        escrever_relatorio(self.staging, self.estado.model_copy(update={"situacao": "concluido"}), analise)
        self.estado.situacao = "concluido"
        self._marcar("relatorio", "ok")
        return True


ETAPAS: tuple[tuple[Etapa, Callable[[_Execucao], bool]], ...] = (
    ("curador", _Execucao.curador),
    ("verificacao", _Execucao.verificacao),
    ("correcao", _Execucao.correcao),
    ("reverificacao", _Execucao.reverificacao),
    ("relatorio", _Execucao.relatorio),
)
"""As etapas em ordem (a retomada depende dela) e o método de `_Execucao` que roda cada uma."""


def _executar(raiz: Path, staging: Path, cfg: ConfigLote, executor: ExecutorClaude | None) -> ResultadoLote:
    estado = ler_estado(staging)
    if estado.situacao != "em_andamento":
        raise LoteNaoPronto(f"Lote {estado.lote} está {estado.situacao}: nada a retomar")
    guarda.exigir_arvore_limpa(raiz)
    (staging / PASTA_LOG).mkdir(exist_ok=True)
    executor = executor or ExecutorClaude(staging / PASTA_LOG, staging / ARQUIVO_USO)
    primeira = next(
        (i for i, (e, _) in enumerate(ETAPAS) if e not in estado.etapas or estado.etapas[e].situacao == "falhou"),
        len(ETAPAS),
    )
    for etapa, _ in ETAPAS[primeira:]:
        estado.etapas.pop(etapa, None)
    estado.erro = None
    gravar_estado(staging, estado)
    execucao = _Execucao(raiz, staging, estado, cfg, executor)
    for etapa, rodar_etapa in ETAPAS[primeira:]:
        try:
            terminou = rodar_etapa(execucao)
        except guarda.GuardaViolada:
            escrever_relatorio(staging, estado, analisar(raiz, staging, estado))
            raise
        if not terminou:
            estado.erro = f"etapa {etapa} falhou: {estado.etapas[etapa].erro}"
            gravar_estado(staging, estado)
            escrever_relatorio(staging, estado, analisar(raiz, staging, estado))
            break
    return ResultadoLote(estado.lote, staging, staging / ARQUIVO_RELATORIO, estado)


def rodar_lote(
    raiz: Path,
    area: str,
    topicos: Sequence[str],
    *,
    hoje: date,
    cfg: ConfigLote | None = None,
    executor: ExecutorClaude | None = None,
) -> ResultadoLote:
    """Cria e roda um Lote. `GuardaViolada` (Lote abortado) e `ArvoreSuja` sobem; falha de agente vira estado."""
    staging = criar_lote(raiz, area, topicos, hoje=hoje)
    return _executar(raiz, staging, cfg or ConfigLote(), executor)


def retomar_lote(
    raiz: Path, lote: str, *, cfg: ConfigLote | None = None, executor: ExecutorClaude | None = None
) -> ResultadoLote:
    """Retoma um Lote parado a partir da primeira etapa que não terminou bem."""
    return _executar(raiz, pasta_do_lote(raiz, lote), cfg or ConfigLote(), executor)
