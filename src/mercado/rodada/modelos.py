"""O que fica em disco numa Rodada do analista (techspec "Modelos de Dados"): `rodada.yaml` (`ConfigRodada`, o que
define a Rodada; nada muda depois de criada) e `estado.json` (`EstadoRodada`, progresso e desfecho), os nomes da pasta
`runs/<id>/`, a leitura e a listagem das Rodadas e a trava por Rodada (`runs/.<id>.lock`).

`estado.json` diz o último pregão processado pelo motor, a fase (`motor`: entre Decisões; `decisao`: a Decisão de
`decisao_em` em andamento, ou a que ficou pendente numa Rodada pausada ou inválida) e o status. Um `estado.json` ou
`rodada.yaml` fora do formato é `RodadaDivergente` (ilegível), nunca um valor padrão.

`causa` separa os desfechos que o status junta (techspec: `rodando|pausada|concluida|invalida`): numa `pausada`,
`limite_de_uso`, `vault_divergente` ou `agendada` (a anonimizada de um par de Rodadas completas, criada junto com a
nomeada e rodada depois dela: `rodada.par.rodar_par`); numa `invalida`, `vazamento` e `violacao` (RF-26:
contaminação) de `divergencia` (a retomada não reproduz o gravado: motor mudado entre a pausa e a retomada, Conta ou
Decisões editadas por fora), que o relatório não deve ler como contaminação.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from mercado.arquivos import gravar_atomico, trava_exclusiva, trava_ocupada
from mercado.backtest.persistencia import Codigo
from mercado.backtest.splits import NomeSplit
from mercado.config import RUNS_PADRAO
from mercado.rodada.datas import TipoRodada

logger = logging.getLogger(__name__)

ARQUIVO_RODADA = "rodada.yaml"
ARQUIVO_ESTADO = "estado.json"
ARQUIVO_LOG = "rodada.log"
ARQUIVO_VAZAMENTO = "vazamento.json"
ARQUIVO_ANONIMIZACAO = "anonimizacao.json"
"""`decisoes/<D>/anonimizacao.json`: o `MapaAnonimo` de D no modo anonimizado (fora do `ws/`)."""
ARQUIVO_SNAPSHOT = "snapshot.tar.zst"
PASTA_CONTA = "conta"
PASTA_DECISOES = "decisoes"
PASTA_WS = "ws"
PASTA_BACKTEST = "backtest"
_ID = re.compile(
    r"(?P<versao>v\d{3})-(?P<split>treino|validacao|teste)-(?P<tipo>amostrada|completa)(-anon)?-(?P<n>\d+)"
)

StatusRodada = Literal["rodando", "pausada", "concluida", "invalida"]
FaseRodada = Literal["motor", "decisao"]
CausaParada = Literal["limite_de_uso", "vault_divergente", "agendada", "vazamento", "violacao", "divergencia"]


class RodadaRecusada(ValueError):
    """A Rodada não pode rodar (ou ser retomada) assim: Versão rascunho, modo não suportado, Rodada já inválida."""


class RodadaEmUso(RuntimeError):
    """Outro processo está rodando a mesma Rodada (`runs/.<id>.lock` travado)."""


class RodadaInexistente(FileNotFoundError):
    """Não há Rodada com esse id (sem `rodada.yaml`), ou o id não é de Rodada."""


class RodadaDivergente(RuntimeError):
    """A Rodada em disco está ilegível, ou a retomada não a reproduz (configuração refeita, Conta ou Decisões
    diferentes do gravado). `em_decisao`: a divergência saiu da Decisão do pregão corrente (fase `decisao`)."""

    def __init__(self, motivo: str, *, em_decisao: bool = False) -> None:
        super().__init__(motivo)
        self.em_decisao = em_decisao


class ModeloRodada(BaseModel):
    """A base dos modelos gravados pela Rodada (`rodada.yaml`, `estado.json`, `referencias.json`, agregados das
    Decisões...): campos fechados (`extra="forbid"`) e imutáveis."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class DatasGravadas(ModeloRodada):
    quantidade: int
    sha256: str
    primeira: date | None
    ultima: date | None


class ConfigRodada(ModeloRodada):
    """O `rodada.yaml`: o que define a Rodada (nada muda depois de criada)."""

    id: str
    versao: str
    versao_tag: str
    vault_commit: str
    modelo: str
    esforco: str | None
    schema_snapshot: int
    contrato_ordem: int
    split: NomeSplit
    incluir_teste: bool
    tipo: TipoRodada
    anonimizado: bool
    semente: int | None
    """A semente dos códigos do modo anonimizado (`snapshot.anonimizar.Anonimizador`; nula na nomeada)."""
    inicio: date
    fim: date
    pregoes: int
    pregoes_sha256: str
    datas_de_decisao: DatasGravadas
    carga_id: str | None
    codigo: Codigo
    """O código na criação (a retomada aceita outro: ver `orquestrador`)."""
    par: str | None = None
    """A outra Rodada do par completo (nomeada ↔ anonimizada, mesmas Datas; `rodada.par.rodar_par`)."""

    def yaml(self) -> str:
        return yaml.safe_dump(self.model_dump(mode="json"), sort_keys=False, allow_unicode=True)


class ContagemDecisoes(ModeloRodada):
    total: int
    feitas: int = 0
    """Decisões concluídas (`valida` + `sem_novas_posicoes`)."""
    valida: int = 0
    sem_novas_posicoes: int = 0
    pausas: int = 0
    """Decisões que pausaram a Rodada (a pendente e as já refeitas)."""
    violacoes: int = 0
    avisos_isolamento: int = 0
    """Decisões com acesso fora do `ws/` ou permissão negada (aviso; não muda o desfecho)."""


class UsoRodada(ModeloRodada):
    """Uso acumulado de todas as chamadas (inclusive as que pausaram), dos `uso.json` das Decisões."""

    tentativas: int = 0
    duracao_s: float = 0.0
    custo_usd: float = 0.0
    tokens: dict[str, int] = {}
    duracao_feitas_s: float = 0.0
    """Duração somada das Decisões concluídas (base do tempo médio e do tempo estimado)."""
    modelos: list[str] = []
    """Os modelos que efetivamente responderam (o `modelUsage` das chamadas)."""


class EstadoRodada(ModeloRodada):
    """O `estado.json`: progresso e desfecho."""

    status: StatusRodada
    motivo: str | None = None
    causa: CausaParada | None = None
    """Por que a Rodada está pausada ou inválida (ver o módulo); None nas outras."""
    ultimo_pregao: date | None = None
    """Último fechamento processado pelo motor nesta execução (uma retomada recomeça do início do Split)."""
    fase: FaseRodada = "motor"
    """`decisao`: o analista decide em `decisao_em` (ou essa Decisão ficou pendente: pausada, inválida)."""
    decisao_em: date | None = None
    pregoes_processados: int = 0
    decisoes: ContagemDecisoes
    uso: UsoRodada = UsoRodada()
    backtest: str | None = None
    """Pasta dos artefatos do motor (relativa à Rodada), quando concluída."""
    metrica_alvo: float | None = None
    """Sharpe sobre o CDI da Rodada concluída (None sem desvio do excesso)."""
    violacao_drawdown: bool | None = None

    @property
    def tempo_medio_s(self) -> float | None:
        feitas = self.decisoes.feitas
        return None if feitas == 0 else self.uso.duracao_feitas_s / feitas

    @property
    def estimado_s(self) -> float | None:
        """Tempo estimado das Decisões que faltam, pela média das feitas."""
        medio = self.tempo_medio_s
        return None if medio is None else medio * (self.decisoes.total - self.decisoes.feitas)


# --- leitura e gravação -----------------------------------------------------------------------------------------------


def diretorio_da_rodada(runs: Path, rodada_id: str) -> Path:
    """`runs/<id>` de um id válido (`RodadaInexistente` para um id fora do formato, que poderia sair de `runs/`)."""
    if not _ID.fullmatch(rodada_id):
        raise RodadaInexistente(f"id de Rodada inválido: {rodada_id!r} (formato <versão>-<split>-<tipo>-<n>)")
    return runs / rodada_id


def ler_config(diretorio: Path) -> ConfigRodada:
    try:
        texto = (diretorio / ARQUIVO_RODADA).read_text(encoding="utf-8")
    except FileNotFoundError as erro:
        raise RodadaInexistente(f"{diretorio} não é uma Rodada (sem {ARQUIVO_RODADA})") from erro
    try:
        return ConfigRodada.model_validate(yaml.safe_load(texto))
    except (ValidationError, yaml.YAMLError) as erro:
        raise RodadaDivergente(f"{diretorio / ARQUIVO_RODADA} ilegível: {erro}") from erro


def ler_estado(diretorio: Path) -> EstadoRodada:
    try:
        texto = (diretorio / ARQUIVO_ESTADO).read_text(encoding="utf-8")
    except FileNotFoundError as erro:
        raise RodadaInexistente(f"{diretorio} não tem {ARQUIVO_ESTADO}") from erro
    try:
        return EstadoRodada.model_validate_json(texto)
    except ValidationError as erro:
        raise RodadaDivergente(f"{diretorio / ARQUIVO_ESTADO} ilegível: {erro}") from erro


def gravar_estado(diretorio: Path, estado: EstadoRodada) -> None:
    gravar_atomico(diretorio / ARQUIVO_ESTADO, estado.model_dump_json(indent=2) + "\n")


def anotar_log(diretorio: Path, linha: str) -> None:
    """Acrescenta `linha` ao `rodada.log` (sem data/hora) e ao log do processo."""
    logger.info("%s", linha)
    with (diretorio / ARQUIVO_LOG).open("a", encoding="utf-8") as arquivo:
        arquivo.write(linha.rstrip("\n") + "\n")


def listar_rodadas(runs: Path = RUNS_PADRAO) -> list[Path]:
    """As pastas de Rodada do analista em `runs` (as que têm `rodada.yaml`), em ordem de nome."""
    if not runs.is_dir():
        return []
    return sorted(p for p in runs.iterdir() if p.is_dir() and _ID.fullmatch(p.name) and (p / ARQUIVO_RODADA).is_file())


# --- trava ------------------------------------------------------------------------------------------------------------


def arquivo_trava(diretorio: Path) -> Path:
    """`runs/.<id>.lock`: ao lado da pasta da Rodada, fora dela."""
    return diretorio.with_name(f".{diretorio.name}.lock")


@contextmanager
def trava_da_rodada(diretorio: Path) -> Iterator[None]:
    """Uma execução por Rodada (`RodadaEmUso`, sem esperar, se outro processo a tem)."""
    with trava_exclusiva(
        arquivo_trava(diretorio), lambda: RodadaEmUso(f"outro processo está rodando a Rodada {diretorio.name}")
    ):
        yield


def em_execucao(diretorio: Path) -> bool:
    """Se algum processo tem a trava da Rodada agora (`arquivos.trava_ocupada`: não cria o arquivo da trava)."""
    return trava_ocupada(arquivo_trava(diretorio))
