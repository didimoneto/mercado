"""As Decisões gravadas de uma Rodada do analista lidas para o relatório e para o revisor (RF-24/RF-25): validade,
falhas e erros de validação das tentativas, códigos que tomaram as Decisões, os agregados e a exportação ao revisor.

Tudo é lido por `analista.chamar.ler_registro`/`ler_tentativas` (o formato tipado do registro; um arquivo fora do
formato é `RegistroInvalido`, nunca zero), só das Decisões em `decisoes/<D>/` (as pausadas e interrompidas arquivadas
contam só no uso e nas pausas, por `registro.contar`).

`exportar_ao_revisor(pasta, config, backtest)` acrescenta à visão do revisor do motor (`backtest/revisor/`) o que o
Split permite (`backtest.relatorio.revisor.gravar_decisoes_revisor`): no Treino, os agregados e, por Data,
`decisao.json`, `decisao.md`, `notas_lidas.json` e a referência ao Snapshot (`snapshot.json` = `ReferenciaSnapshot`: o
`snapshot.tar.zst` da Rodada, fora do git, e o sha256 dele); na Validação, só os agregados; no Teste, nada.

Os agregados (`decisoes.json` = `AgregadosDecisoes`: contagens de validade e falhas das tentativas por categoria) são
função só das Decisões concluídas em `decisoes/<D>/`: nenhuma Data, Decisão, nota, duração, uso, pausa ou id de
Rodada. A mesma Rodada feita de uma vez ou retomada depois de uma pausa dá o mesmo arquivo; uso, tempo e pausas ficam
no `estado.json` e no `relatorio.md`.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from mercado.analista.chamar import RegistroDecisao, RegistroInvalido, ler_registro, ler_tentativas
from mercado.arquivos import sha256_arquivo
from mercado.backtest.persistencia import Codigo
from mercado.backtest.relatorio.revisor import DecisaoParaRevisor, gravar_decisoes_revisor
from mercado.rodada.modelos import ARQUIVO_SNAPSHOT, PASTA_DECISOES, ConfigRodada, ModeloRodada, RodadaDivergente
from mercado.rodada.registro import registros

TOP_ERROS = 10
_INDICE = re.compile(r"\[\d+\]")


class Validade(ModeloRodada):
    """Contagem das Decisões da Rodada pelo desfecho (as Datas sem registro concluído ficam fora de `feitas`). Só das
    Decisões em `decisoes/<D>/`: as pausas (registros arquivados) ficam na `ContagemDecisoes` do `estado.json`."""

    total: int
    """Datas de decisão da Rodada."""
    feitas: int
    valida_1a: int
    valida_2a: int
    sem_novas_posicoes: int
    violacoes: int

    @property
    def taxa(self) -> float | None:
        """Válidas na 1ª ou na 2ª tentativa sobre as feitas (None sem Decisão feita)."""
        return None if self.feitas == 0 else (self.valida_1a + self.valida_2a) / self.feitas


class AgregadosDecisoes(ModeloRodada):
    """O `decisoes.json` do revisor (Treino e Validação): só contagens, função das Decisões concluídas (ver o
    módulo)."""

    validade: Validade
    taxa_validade: float | None
    falhas: dict[str, int]
    """Tentativas com falha, por categoria (`validacao`, `formato`, `processo`, `timeout`, ...)."""


class ReferenciaSnapshot(ModeloRodada):
    """O `snapshot.json` do revisor (Treino, por Data): onde está o Snapshot compactado da Decisão (relativo à pasta da
    Rodada; fora do git) e o sha256 dele, mais o que o reproduz (base, schema, modo; a Conta em D sai das Decisões
    anteriores). Nunca o Snapshot."""

    rodada: str
    d: date
    arquivo: str
    """`decisoes/<D>/snapshot.tar.zst`, relativo à pasta da Rodada."""
    sha256: str | None
    """None se o arquivo não existe."""
    schema_snapshot: int
    modo: Literal["anonimizado", "nomeado"]
    carga_id: str | None


@dataclass(frozen=True)
class DecisaoGravada:
    d: date
    pasta: Path
    registro: RegistroDecisao | None
    """None: registro incompleto (Decisão em andamento quando o processo morreu)."""


class ErroFrequente(ModeloRodada):
    local: str
    """O local do erro com os índices trocados por `[*]` (`novas[*].stop`)."""
    ocorrencias: int
    decisoes: int
    """Em quantas Decisões ele apareceu."""
    exemplo: str
    """A primeira mensagem (em ordem de Data)."""


def decisoes_gravadas(pasta: Path) -> list[DecisaoGravada]:
    """As Decisões em `decisoes/<D>/` (em ordem de Data), lidas por `ler_registro` (`RegistroInvalido` se alguma está
    fora do formato)."""
    return [DecisaoGravada(date.fromisoformat(p.name), p, ler_registro(p)) for p in registros(pasta)]


def validade(decisoes: Sequence[DecisaoGravada], total: int) -> Validade:
    resumos = [x.registro.resumo for x in decisoes if x.registro is not None]
    validas = [r for r in resumos if r.status == "valida"]
    sem_novas = sum(1 for r in resumos if r.status == "sem_novas_posicoes")
    return Validade(
        total=total,
        feitas=len(validas) + sem_novas,
        valida_1a=sum(1 for r in validas if r.tentativas == 1),
        valida_2a=sum(1 for r in validas if r.tentativas >= 2),
        sem_novas_posicoes=sem_novas,
        violacoes=sum(1 for r in resumos if r.status == "violacao"),
    )


def falhas_e_erros(decisoes: Sequence[DecisaoGravada]) -> tuple[dict[str, int], list[ErroFrequente]]:
    """As tentativas com falha por categoria e os erros de validação mais frequentes (das Decisões com registro
    completo; as pausadas arquivadas não entram)."""
    falhas: Counter[str] = Counter()
    ocorrencias: Counter[str] = Counter()
    em_decisoes: dict[str, set[date]] = {}
    exemplos: dict[str, str] = {}
    for x in decisoes:
        if x.registro is None:
            continue
        for t in ler_tentativas(x.pasta):
            if t.falha is not None:
                falhas[t.falha] += 1
            for erro in t.erros_validacao:
                local, _, mensagem = erro.partition(": ")
                chave = _INDICE.sub("[*]", local) if mensagem else "(sem local)"
                ocorrencias[chave] += 1
                em_decisoes.setdefault(chave, set()).add(x.d)
                exemplos.setdefault(chave, erro)
    frequentes = [
        ErroFrequente(local=k, ocorrencias=n, decisoes=len(em_decisoes[k]), exemplo=exemplos[k])
        for k, n in sorted(ocorrencias.items(), key=lambda item: (-item[1], item[0]))[:TOP_ERROS]
    ]
    return dict(sorted(falhas.items())), frequentes


def codigos_das_decisoes(decisoes: Sequence[DecisaoGravada]) -> dict[str, list[date]]:
    """Código (commit + mudanças locais) → Datas das Decisões tomadas por ele ("não informado" sem `codigo`)."""
    por_codigo: dict[str, list[date]] = {}
    for x in decisoes:
        if x.registro is not None:
            por_codigo.setdefault(_rotulo_codigo(x.registro.resumo.codigo), []).append(x.d)
    return por_codigo


def _rotulo_codigo(codigo: Codigo | None) -> str:
    if codigo is None:
        return "não informado"
    commit = "sem commit" if codigo.commit is None else codigo.commit[:12]
    return commit if codigo.diff_sha256 is None else f"{commit} + mudanças locais {codigo.diff_sha256[:12]}"


def agregados(decisoes: Sequence[DecisaoGravada], total: int) -> AgregadosDecisoes:
    """Os agregados das Decisões (ver o módulo)."""
    v = validade(decisoes, total)
    falhas, _ = falhas_e_erros(decisoes)
    return AgregadosDecisoes(validade=v, taxa_validade=v.taxa, falhas=falhas)


def referencia_do_snapshot(pasta: Path, config: ConfigRodada, d: date) -> ReferenciaSnapshot:
    """A referência ao Snapshot da Decisão de `d` da Rodada em `pasta`."""
    relativo = f"{PASTA_DECISOES}/{d.isoformat()}/{ARQUIVO_SNAPSHOT}"
    arquivo = pasta / relativo
    return ReferenciaSnapshot(
        rodada=config.id,
        d=d,
        arquivo=relativo,
        sha256=sha256_arquivo(arquivo) if arquivo.is_file() else None,
        schema_snapshot=config.schema_snapshot,
        modo="anonimizado" if config.anonimizado else "nomeado",
        carga_id=config.carga_id,
    )


def exportar_ao_revisor(pasta: Path, config: ConfigRodada, backtest: Path) -> Path | None:
    """Acrescenta as Decisões da Rodada em `pasta` à visão do revisor de `backtest` (ver o módulo); None no Teste.
    Um registro de Decisão fora do formato é `RodadaDivergente` (a Rodada concluída não reproduz o que gravou), como
    na retomada do orquestrador."""
    try:
        decisoes = decisoes_gravadas(pasta)
        resumo = agregados(decisoes, config.datas_de_decisao.quantidade)
    except RegistroInvalido as erro:
        raise RodadaDivergente(f"Decisão fora do formato na exportação ao revisor: {erro}") from erro
    para_revisor = [
        DecisaoParaRevisor(x.d, x.pasta, referencia_do_snapshot(pasta, config, x.d))
        for x in decisoes
        if x.registro is not None
    ]
    return gravar_decisoes_revisor(backtest, config.split, para_revisor, resumo)
