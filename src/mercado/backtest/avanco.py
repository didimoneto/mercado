"""Conta simulada persistida do Paper trading (RF-38): um diretório que avança um pregão por vez com o mesmo motor
das Rodadas (`Motor.retomar` + `estado.plano` + `Motor.executar`), um processo por pregão (ADR 0011: o motor e o
analista se alternam por disco).

`<conta>/`:

- `estado.json`: o `EstadoConta` (o `backtest.estado.EstadoMotor` — Conta, fila, saídas agendadas, estado do IR,
  configuração do backtest congelada na criação — mais o primeiro pregão e o patrimônio do último fechamento);
- `ordens.jsonl`: as Ordens recebidas, na ordem de recebimento (contrato v1);
- `execucoes.parquet`, `posicoes.parquet`, `eventos.parquet`, `ir.parquet`, `patrimonio.parquet`: o histórico, nos
  schemas dos artefatos da Rodada (`backtest.persistencia`, `ir.SCHEMA_IR`): avançar pregão a pregão um período grava
  os mesmos bytes que uma Rodada contínua nele (o fechamento da Rodada à parte, ver `backtest.motor`);
- `motor.log`: o log do motor (DEBUG por pregão), sem data/hora.

`criar_conta` cria a Conta com a configuração e o primeiro pregão (ou `avancar_conta(..., criar=cfg)` cria e já
processa o primeiro pregão numa gravação só: um avanço recusado não deixa Conta criada). `avancar_conta` decide o que
fazer pelas fases do motor (`estado.plano`, a mesma máquina de `Motor.avancar`): sem Ordens (`None`), o pregão
seguinte só até o fechamento (a Conta fica esperando as Ordens dele, decididas com ela); com Ordens, as do fechamento
à espera, ou o pregão inteiro. O pregão das Ordens é o pedido, ou a Data de decisão delas; a lista vazia não tem data
e é a do último fechamento (recebida, se ele espera as Ordens; conferida, se já está completo): repetir um avanço com
`[]` nunca processa um pregão novo — para o pregão seguinte inteiro sem Ordens, peça o `pregao`. O pregão novo é o
seguinte do calendário da B3 (o primeiro: o `inicio` da Conta). Para processá-lo, abre a base em `BaseEm(t)` (base não
apta → `BaseNaoApta`; sem o pregão → `PregaoAusente`) e monta o painel de `t` com o histórico que a Conta usa (desde a
abertura mais antiga das posições e estruturas e o último negócio de cada posição, para a contagem de prazo e
deslistagem e a marcação). Repetir um pregão já completo com as mesmas Ordens não muda nada (nem os bytes do
diretório); com outras, `OrdensDivergentes`.

A gravação é atômica por diretório (`persistencia.gravacao_atomica`): a Conta é copiada para um temporário ao lado,
atualizada nele e trocada pela anterior; uma troca interrompida entre os dois `rename` é desfeita no próximo avanço ou
criação, dentro da trava (`persistencia.recuperar_troca`: a cópia anterior volta para o lugar); `ler_conta` só lê
(nesse instante, da cópia afastada). Custo: cada pregão copia o diretório e regrava os Parquets do histórico que
mudam (ler + concatenar + gravar), O(tamanho da Conta) por pregão — da ordem de MB numa Conta de anos (alguns milhares
de pregões, dezenas de execuções por mês), aceitável para um avanço por dia; um histórico particionado por pregão
deixaria de gravar os mesmos bytes que a Rodada. Um avanço por vez: `criar_conta` e `avancar_conta` travam
`.<conta>.lock` ao lado (`fcntl.flock`); outro processo no meio leva `ContaEmUso` (sem esperar: um timer que repete
não empilha avanços), em vez de duas gravações a partir do mesmo estado. O Paper trading fica fora do alcance do
revisor (ADR 0014): nada aqui grava `revisor/`.
"""

from __future__ import annotations

import fcntl
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl

from mercado.backtest import ir
from mercado.backtest.config import CfgBacktest
from mercado.backtest.conta import Conta
from mercado.backtest.estado import (
    CONFIG_ESTADO,
    EstadoMotor,
    Feito,
    Plano,
    PregaoForaDeOrdem,
    de_json,
    para_json,
    plano,
)
from mercado.backtest.execucao import Execucao, NaoExecutada
from mercado.backtest.motor import Motor
from mercado.backtest.ordens import LeituraOrdens, Ordem, ler_ordens_de_texto, linha_jsonl
from mercado.backtest.painel import ATIVO_REFERENCIA, PainelPIT, SemPregoes, painel_da_base
from mercado.backtest.persistencia import (
    SCHEMA_EVENTOS,
    SCHEMA_EXECUCOES,
    SCHEMA_PATRIMONIO,
    SCHEMA_POSICOES,
    capturar_log_do_motor,
    diretorio_afastado,
    gravacao_atomica,
    quadro_eventos,
    quadro_execucoes,
    quadro_patrimonio,
    quadro_posicoes,
    recuperar_troca,
)
from mercado.backtest.risco import Recusada
from mercado.config import Config, carregar_config
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario, calendario_da_base

ARQUIVO_ESTADO = "estado.json"
ARQUIVO_ORDENS = "ordens.jsonl"
ARQUIVO_LOG = "motor.log"
HISTORICO: dict[str, dict[str, pl.DataType]] = {
    "execucoes.parquet": SCHEMA_EXECUCOES,
    "posicoes.parquet": SCHEMA_POSICOES,
    "eventos.parquet": SCHEMA_EVENTOS,
    "ir.parquet": ir.SCHEMA_IR,
    "patrimonio.parquet": SCHEMA_PATRIMONIO,
}
"""Os Parquets do histórico da Conta e o schema de cada um (os mesmos dos artefatos da Rodada)."""
ARQUIVOS_CONTA = (ARQUIVO_ESTADO, ARQUIVO_ORDENS, *HISTORICO, ARQUIVO_LOG)
"""Os arquivos de toda Conta do Paper trading."""


class ContaInexistente(FileNotFoundError):
    """O diretório não tem uma Conta do Paper trading (`estado.json`)."""


class ContaJaExiste(FileExistsError):
    """Criar uma Conta num diretório que já tem uma Conta ou que não está vazio (a gravação trocaria o diretório
    inteiro, apagando o que houvesse nele)."""


class PregaoAusente(LookupError):
    """A base ainda não tem o pregão a processar (não publicado ou não carregado)."""


class ContaEmUso(RuntimeError):
    """Outro processo está criando ou avançando a mesma Conta (`.<conta>.lock` travado)."""


@dataclass(frozen=True)
class EstadoConta:
    """O `estado.json` da Conta: o estado do motor, o primeiro pregão e o patrimônio do último fechamento (o retorno
    do pregão seguinte em `patrimonio.parquet` é sobre ele, sem o arredondamento do Parquet)."""

    __pydantic_config__ = CONFIG_ESTADO

    inicio: date
    patrimonio_anterior: Decimal | None
    motor: EstadoMotor


@dataclass(frozen=True)
class ResultadoAvanco:
    pregao: date
    feito: Feito
    conta: Conta
    """A Conta depois do avanço (no fechamento de `pregao`, ou depois das Ordens dele)."""
    patrimonio: Decimal | None
    """Patrimônio no fechamento do último pregão processado (None antes do primeiro)."""
    execucoes: tuple[Execucao, ...] = ()
    recusadas: tuple[Recusada, ...] = ()
    nao_executadas: tuple[NaoExecutada, ...] = ()
    ordens_recebidas: int = 0


def criar_conta(diretorio: Path, cfg: CfgBacktest, inicio: date) -> EstadoConta:
    """Cria a Conta em `diretorio` (vazio ou inexistente; `ContaJaExiste` se já tem uma Conta ou
    qualquer outro arquivo), com o capital inicial e as
    Regras de `cfg`, para começar no pregão `inicio` (o primeiro `avancar_conta`)."""
    with _trava(diretorio):
        estado = _conta_nova(diretorio, cfg, inicio)
        with gravacao_atomica(diretorio) as temporario:
            _arquivos_da_conta_nova(temporario)
            (temporario / ARQUIVO_ESTADO).write_text(para_json(EstadoConta, estado), encoding="utf-8")
    return estado


def ler_conta(diretorio: Path) -> EstadoConta:
    """O `estado.json` da Conta (`ContaInexistente` sem ele; `estado.EstadoInvalido` se não é um estado). Só lê, sem
    a trava: no instante entre os dois `rename` de uma troca (um avanço em curso, ou interrompido), lê a cópia
    anterior afastada (`.antigo-<conta>`) sem trazê-la de volta (isso é do próximo avanço, dentro da trava)."""
    (estado,) = _ler_da_conta(diretorio, ARQUIVO_ESTADO)
    return de_json(EstadoConta, estado)


def ler_conta_e_ordens(diretorio: Path) -> tuple[EstadoConta, LeituraOrdens]:
    """O estado e as Ordens da Conta (`ordens.jsonl`, na ordem de recebimento) lidos **da mesma cópia** (a no lugar
    ou, no meio de uma troca, a afastada), como `ler_conta` lê o estado (`ContaInexistente` sem a Conta). É a única
    leitura das Ordens: duas leituras separadas podem pegar lados diferentes de uma troca em curso (o estado novo com
    as Ordens antigas, e a posição recém-aberta sem a Ordem dela)."""
    estado, ordens = _ler_da_conta(diretorio, ARQUIVO_ESTADO, ARQUIVO_ORDENS)
    return de_json(EstadoConta, estado), ler_ordens_de_texto(ordens)


def _ler_da_conta(diretorio: Path, *nomes: str) -> tuple[str, ...]:
    """Os `nomes` lidos todos da mesma cópia da Conta: a no lugar; sem o diretório, a afastada; e de novo a no lugar
    (a troca pode terminar entre as leituras, e a afastada some logo depois). Um arquivo que falta numa cópia passa
    à seguinte com todos os nomes de novo."""
    for caminho in (diretorio, diretorio_afastado(diretorio), diretorio):
        if caminho != diretorio and diretorio.exists():
            continue
        try:
            return tuple((caminho / nome).read_text(encoding="utf-8") for nome in nomes)
        except (FileNotFoundError, NotADirectoryError):
            continue
    raise ContaInexistente(f"{diretorio} não tem uma Conta do Paper trading ({', '.join(nomes)})")


def avancar_conta(
    diretorio: Path,
    ordens: Sequence[Ordem] | None,
    *,
    pregao: date | None = None,
    cfg_dados: Config | None = None,
    calendario: Calendario | None = None,
    criar: CfgBacktest | None = None,
) -> ResultadoAvanco:
    """Avança a Conta em `diretorio` (ver o módulo e `estado.plano`) e grava o estado e o histórico.

    `ordens=None` processa o pregão seguinte só até o fechamento; uma lista completa o pregão das Ordens (o `pregao`,
    a Data de decisão delas ou, vazia, o último fechamento). O calendário (`calendario`, padrão `calendario_da_base`
    da base de `cfg_dados`) dá o pregão seguinte. Com `criar`, cria a Conta com essa configuração e o primeiro pregão
    `pregao` e o processa, numa gravação só. Erros: `ContaInexistente`, `ContaJaExiste`, `ContaEmUso`,
    `PregaoForaDeOrdem`, `OrdensDivergentes`, `OrdensDeVariosPregoes`, `BaseNaoApta`, `PregaoAusente`."""
    cfg_dados = cfg_dados if cfg_dados is not None else carregar_config()
    if criar is None and not _tem_conta(diretorio):
        # antes de criar a trava ao lado de um diretório que não é Conta; recuperar e ler só dentro da trava
        raise ContaInexistente(f"{diretorio} não tem uma Conta do Paper trading ({ARQUIVO_ESTADO})")
    with _trava(diretorio):
        if criar is None:
            recuperar_troca(diretorio)
            estado = ler_conta(diretorio)
        elif pregao is None:
            raise PregaoForaDeOrdem("a criação da Conta precisa do primeiro pregão")
        else:
            estado = _conta_nova(diretorio, criar, pregao)
        if calendario is None:
            calendario = calendario_da_base(cfg_dados.parquet_dir)
        feito = plano(estado.motor, ordens, pregao, seguinte=lambda: _pregao_seguinte(estado, calendario))
        if feito.feito == "nada":
            return ResultadoAvanco(feito.pregao, "nada", estado.motor.conta, estado.patrimonio_anterior)
        return _processar(diretorio, estado, feito, ordens, cfg_dados, calendario, nova=criar is not None)


def _conta_nova(diretorio: Path, cfg: CfgBacktest, inicio: date) -> EstadoConta:
    recuperar_troca(diretorio)
    if (diretorio / ARQUIVO_ESTADO).exists():
        raise ContaJaExiste(f"{diretorio} já tem uma Conta do Paper trading")
    if diretorio.exists() and any(diretorio.iterdir()):
        # a gravação troca o diretório inteiro: criar aqui apagaria o que ele tem
        raise ContaJaExiste(f"{diretorio} não está vazio: a Conta é criada num diretório vazio ou inexistente")
    return EstadoConta(inicio=inicio, patrimonio_anterior=None, motor=EstadoMotor.inicial(cfg))


def _arquivos_da_conta_nova(diretorio: Path) -> None:
    (diretorio / ARQUIVO_ORDENS).write_text("", encoding="utf-8")
    (diretorio / ARQUIVO_LOG).write_text("", encoding="utf-8")
    for arquivo, schema in HISTORICO.items():
        pl.DataFrame([], schema=schema).write_parquet(diretorio / arquivo)


def _pregao_seguinte(estado: EstadoConta, calendario: Calendario | None) -> date:
    fechado = estado.motor.ultimo_fechamento
    if fechado is None:
        return estado.inicio
    if calendario is None:
        raise PregaoAusente("a base não tem pregões: não dá para saber o pregão seguinte")
    return calendario.proximo_pregao(fechado)


def _processar(
    diretorio: Path,
    estado: EstadoConta,
    feito: Plano,
    ordens: Sequence[Ordem] | None,
    cfg_dados: Config,
    calendario: Calendario | None,
    *,
    nova: bool,
) -> ResultadoAvanco:
    t = feito.pregao
    with BaseEm(t, cfg=cfg_dados) as base:
        painel = _painel_da_conta(base, estado.motor, t, calendario)
    motor = Motor.retomar(painel, estado.motor)
    with capturar_log_do_motor() as log_motor:
        motor.executar(feito, ordens)
    patrimonio = motor.patrimonio[-1].patrimonio if motor.patrimonio else estado.patrimonio_anterior
    novo = EstadoConta(estado.inicio, patrimonio, motor.estado())
    recebidas = ordens if feito.feito in ("pregao", "ordens") and ordens is not None else ()
    with gravacao_atomica(diretorio, copiar_atual=not nova) as temporario:
        if nova:
            _arquivos_da_conta_nova(temporario)
        _anexar(temporario / "execucoes.parquet", quadro_execucoes(motor.execucoes))
        _anexar(temporario / "posicoes.parquet", quadro_posicoes(motor.posicoes))
        _anexar(temporario / "eventos.parquet", quadro_eventos(motor.eventos))
        _anexar(temporario / "ir.parquet", ir.quadro_ir(motor.apuracoes_ir))
        _anexar(
            temporario / "patrimonio.parquet",
            quadro_patrimonio(motor.patrimonio, anterior=estado.patrimonio_anterior),
        )
        with (temporario / ARQUIVO_ORDENS).open("a", encoding="utf-8") as arquivo:
            arquivo.write("".join(linha_jsonl(o) + "\n" for o in recebidas))
        with (temporario / ARQUIVO_LOG).open("a", encoding="utf-8") as arquivo:
            arquivo.write(log_motor.getvalue())
        (temporario / ARQUIVO_ESTADO).write_text(para_json(EstadoConta, novo), encoding="utf-8")
    return ResultadoAvanco(
        t,
        feito.feito,
        novo.motor.conta,
        patrimonio,
        tuple(motor.execucoes),
        tuple(motor.recusadas),
        tuple(motor.nao_executadas),
        len(recebidas),
    )


def _painel_da_conta(base: BaseEm, estado: EstadoMotor, t: date, calendario: Calendario | None) -> PainelPIT:
    """O painel de `t` com o histórico que a Conta lê: desde o último fechamento (CDI, eventos), a abertura mais
    antiga das posições e estruturas (prazo) e o último negócio de cada posição (deslistagem, marcação), mais os
    `HISTORICO_DIAS` antes disso; os ativos com posição e os objetos das estruturas (com as cadeias de opções deles)
    entram mesmo fora do Universo de `t`."""
    conta = estado.conta
    datas = [
        t,
        *([] if estado.ultimo_fechamento is None else [estado.ultimo_fechamento]),
        *(p.aberta_em for p in conta.posicoes.values()),
        *(e.aberta_em for e in conta.estruturas.values()),
        *estado.ultimo_negocio.values(),
    ]
    objetos = sorted({e.objeto for e in conta.estruturas.values()})
    try:
        painel = painel_da_base(
            base,
            min(datas),
            fim=t,
            extras=sorted({ATIVO_REFERENCIA, *conta.posicoes, *objetos}),
            calendario=calendario,
            objetos_extras=objetos,
        )
    except SemPregoes as erro:
        raise PregaoAusente(f"a base ainda não tem o pregão {t}") from erro
    if painel.fim != t:
        raise PregaoAusente(f"a base ainda não tem o pregão {t} (o último é {painel.fim})")
    return painel


def _anexar(caminho: Path, novas: pl.DataFrame) -> None:
    """Acrescenta `novas` ao fim do Parquet (o mesmo arquivo que gravar todas as linhas de uma vez); sem linhas novas,
    o arquivo fica como está."""
    if novas.height:
        pl.concat([pl.read_parquet(caminho), novas]).write_parquet(caminho)


@contextmanager
def _trava(diretorio: Path) -> Iterator[None]:
    """Um avanço (ou criação) por vez na Conta: `flock` exclusivo em `.<conta>.lock` ao lado (`ContaEmUso` se outro
    processo o tem; o sistema solta a trava se o processo morre)."""
    diretorio.parent.mkdir(parents=True, exist_ok=True)
    with diretorio.with_name(f".{diretorio.name}.lock").open("a") as arquivo:
        try:
            fcntl.flock(arquivo.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as erro:
            raise ContaEmUso(f"outro processo está avançando a Conta {diretorio}") from erro
        try:
            yield
        finally:
            fcntl.flock(arquivo.fileno(), fcntl.LOCK_UN)


def _tem_conta(diretorio: Path) -> bool:
    """Se `diretorio` tem uma Conta (no lugar, ou afastada por uma troca interrompida), sem recuperar nem ler nada."""
    return (diretorio / ARQUIVO_ESTADO).is_file() or diretorio_afastado(diretorio).is_dir()
