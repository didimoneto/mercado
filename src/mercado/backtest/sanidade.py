"""Sanidade do motor (PRD "Objetivos" e "Integridade"; techspec "Testes de Sanidade"): as checagens das tolerâncias
sobre as Rodadas das Estratégias de referência, o registro do resultado e a marca `suspeita` das Rodadas.

Checagens, por Split (Treino e Validação), com os limites de `config/estrategias.yaml` (`sanidade`):

- `bh_bova11`: |anualizado do buy & hold − anualizado do retorno ajustado do ETF na base| ≤ 0,5 p.p., os dois no
  mesmo período (do fechamento do primeiro ao do último pregão da Rodada; anualização por 252 pregões);
- `cdi`: |retorno do 100% CDI − CDI acumulado da base| ≤ 0,01% (absoluto, no período): Π(1 + CDI_d/100) sobre os
  pregões da Rodada menos o último (o caixa do fechamento de d rende o CDI de d no pregão seguinte);
- `aleatoria`: com a média de N ≥ 20 sementes, `média(r) ∈ média(b − k) ± 2 σ`, em que, por semente, r = retorno
  total, b = benchmark **com a mesma exposição** (cada pregão rende `e × retorno do BOVA11 + (1 − e) × CDI`, e =
  exposição bruta no fechamento anterior; o que uma carteira sem habilidade renderia) e k = (custos + IR pago + IR a
  pagar no fim) / capital; σ = desvio amostral dos retornos das sementes;
- `aleatoria_sem_lucro`: o excesso por semente (r − (b − k)) não é sistematicamente positivo: t = média / (desvio /
  √N) ≤ 2 (informa o viés que um bug de lookahead ou de custo criaria; a faixa de 2 σ acima é larga);
- `venda_coberta`: em cada vencimento de uma venda coberta, o desfecho do motor (exercício ou pó) é o que o fechamento
  do objeto **na base** no vencimento manda (≥ R$ 0,01 dentro do dinheiro = exercício), e o exercício entregou as
  ações cobertas; sem vencimento no Split (BOVA11 sem opções no Universo antes de 2020-04), "não aplicável";
- `desempenho`: cada Rodada (painéis + simulação + gravação) em ≤ 300 s;
- `sensibilidade_custos`: com custos +50% o buy & hold não rende mais que com os custos vigentes (o efeito na
  aleatória e na venda coberta é informado no detalhe).

O resultado (`ResultadoSanidade`) é gravado em `runs/backtest/sanidade/<chave>.json`, com a chave = `carga_id` da
base + commit + hash das mudanças locais do código (`config.json` das Rodadas: `base.carga_id`, `codigo.commit`,
`codigo.diff_sha256`). Ele traz os tempos medidos e não é reprodutível byte a byte (não é artefato de Rodada).
Toda Rodada com a mesma chave (gravada antes ou depois da sanidade) fica com `metricas.json["suspeita"]` = as
checagens reprovadas (`suspeita_da_rodada`, `marcar_rodadas`); uma Rodada numa base não apta (só com
`permitir_nao_apta`) é sempre suspeita. Sem git (sem commit) não há chave: nada é marcado pela sanidade.
"""

from __future__ import annotations

import json
import logging
import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Literal

import polars as pl
from pydantic import BaseModel, ConfigDict

from mercado.arquivos import gravar_atomico, texto_json
from mercado.backtest.conta import ZERO
from mercado.backtest.exercicio import FatoOpcao
from mercado.backtest.metricas import Metricas, anualizar
from mercado.backtest.persistencia import diretorios_de_rodadas
from mercado.backtest.relatorio.dashboard import gerar_dashboard, precisa_refazer
from mercado.backtest.resultado import ResultadoRodada
from mercado.backtest.splits import NomeSplit
from mercado.pit.base_em import BaseEm
from mercado.regras.classes import TPMERC_LOTE
from mercado.regras.custos import CENTAVO
from mercado.regras.opcoes import LIMIAR_EXERCICIO

log = logging.getLogger(__name__)

DIR_SANIDADE = "sanidade"
"""Subdiretório de `runs/backtest/` com os resultados da sanidade (não é Rodada)."""
LIMITE_T_LUCRO = 2.0
"""t da média do excesso da aleatória acima do qual o lucro é sistemático."""
_CEM = Decimal(100)

NomeChecagem = Literal[
    "bh_bova11", "cdi", "aleatoria", "aleatoria_sem_lucro", "venda_coberta", "desempenho", "sensibilidade_custos"
]


class _Contrato(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Checagem(_Contrato):
    """Uma tolerância conferida num Split. `ok` None = não aplicável (sem dado para conferir)."""

    nome: NomeChecagem
    split: NomeSplit
    ok: bool | None
    valor: float | None
    limite: float | None
    detalhe: str


class ResultadoSanidade(_Contrato):
    """O resultado da sanidade de uma base + código (ver o módulo)."""

    chave: str
    carga_id: str | None
    commit: str | None
    diff_sha256: str | None
    base_apta: bool
    versao_estrategias: str
    checagens: tuple[Checagem, ...]
    rodadas: tuple[str, ...]
    """Os diretórios (nomes) das Rodadas que a sanidade rodou."""

    @property
    def aprovada(self) -> bool:
        return all(c.ok is not False for c in self.checagens)

    @property
    def reprovadas(self) -> tuple[Checagem, ...]:
        return tuple(c for c in self.checagens if c.ok is False)


@dataclass(frozen=True)
class ChaveSanidade:
    """Base + código de uma Rodada ou de uma sanidade."""

    carga_id: str | None
    commit: str | None
    diff_sha256: str | None

    @property
    def texto(self) -> str | None:
        """`<carga_id>-<commit[:12]>-<diff[:12] | limpo>`; None sem commit (sem git não há como casar o código)."""
        if self.commit is None:
            return None
        return f"{self.carga_id or 'sem-carga'}-{self.commit[:12]}-{(self.diff_sha256 or 'limpo')[:12]}"

    @classmethod
    def do_config(cls, config: Mapping[str, object]) -> ChaveSanidade:
        """A chave de um `config.json` de Rodada (`persistencia.montar_config`); `pydantic.ValidationError` se o
        arquivo não tiver as chaves da procedência."""
        lido = _ChaveNoConfig.model_validate(config)
        return cls(lido.base.carga_id, lido.codigo.commit, lido.codigo.diff_sha256)


class _BaseNoConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    carga_id: str | None


class _CodigoNoConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    commit: str | None
    diff_sha256: str | None


class _ChaveNoConfig(BaseModel):
    """O contrato da procedência no `config.json` de uma Rodada (`base.carga_id`, `codigo.commit`,
    `codigo.diff_sha256`; os outros campos não interessam à chave)."""

    model_config = ConfigDict(frozen=True)

    base: _BaseNoConfig
    codigo: _CodigoNoConfig


# --- checagens (funções puras) ---------------------------------------------------------------------------------------


def checar_bh(
    split: NomeSplit, retorno: float, retorno_etf: float, retornos_diarios: int, limite_pp: Decimal
) -> Checagem:
    """Erro anual do buy & hold frente ao ETF (em p.p.)."""
    a, b = anualizar(retorno, retornos_diarios), anualizar(retorno_etf, retornos_diarios)
    limite = float(limite_pp)
    if a is None or b is None:
        return Checagem(
            nome="bh_bova11", split=split, ok=False, valor=None, limite=limite, detalhe="retorno sem anualização"
        )
    erro = abs(a - b) * 100
    return Checagem(
        nome="bh_bova11",
        split=split,
        ok=erro <= limite,
        valor=erro,
        limite=limite,
        detalhe=f"buy & hold {a:.4%} a.a. x ETF ajustado {b:.4%} a.a. ({retornos_diarios} retornos diários)",
    )


def checar_cdi(split: NomeSplit, retorno: float, cdi_base: float, limite: Decimal) -> Checagem:
    """Erro do 100% CDI frente ao CDI acumulado da base (em %, absoluto)."""
    erro = abs(retorno - cdi_base) * 100
    return Checagem(
        nome="cdi",
        split=split,
        ok=erro <= float(limite * _CEM),
        valor=erro,
        limite=float(limite * _CEM),
        detalhe=f"Rodada {retorno:.6%} x CDI acumulado da base {cdi_base:.6%}",
    )


@dataclass(frozen=True)
class AmostraAleatoria:
    """Uma semente da aleatória: retorno total, benchmark com a mesma exposição e custos (custos + IR) / capital."""

    semente: int
    retorno: float
    benchmark: float
    custos: float

    @property
    def excesso(self) -> float:
        return self.retorno - (self.benchmark - self.custos)


def checar_aleatoria(
    split: NomeSplit, amostras: Sequence[AmostraAleatoria], desvios: Decimal, minimo_sementes: int
) -> tuple[Checagem, Checagem]:
    """A faixa `média(b − k) ± desvios × σ` e a ausência de lucro sistemático (ver o módulo)."""
    n = len(amostras)
    if n < 2:
        detalhe = f"{n} semente(s): são precisas ao menos 2 (o PRD pede {minimo_sementes})"
        return (
            Checagem(nome="aleatoria", split=split, ok=False, valor=None, limite=None, detalhe=detalhe),
            Checagem(nome="aleatoria_sem_lucro", split=split, ok=False, valor=None, limite=None, detalhe=detalhe),
        )
    retornos = [a.retorno for a in amostras]
    media = statistics.fmean(retornos)
    sigma = statistics.stdev(retornos)
    centro = statistics.fmean(a.benchmark - a.custos for a in amostras)
    faixa = float(desvios) * sigma
    desvio_da_media = abs(media - centro)
    poucas = n < minimo_sementes
    faixa_ok = desvio_da_media <= faixa and not poucas
    detalhe = (
        f"{n} sementes: média {media:.4%}, benchmark − custos {centro:.4%}, σ {sigma:.4%} "
        f"(faixa ± {faixa:.4%}){'; menos sementes que o mínimo de ' + str(minimo_sementes) if poucas else ''}"
    )
    excessos = [a.excesso for a in amostras]
    desvio_excesso = statistics.stdev(excessos)
    media_excesso = statistics.fmean(excessos)
    t = (
        math.inf
        if desvio_excesso == 0 and media_excesso > 0
        else (0.0 if desvio_excesso == 0 else media_excesso / (desvio_excesso / math.sqrt(n)))
    )
    return (
        Checagem(nome="aleatoria", split=split, ok=faixa_ok, valor=desvio_da_media, limite=faixa, detalhe=detalhe),
        Checagem(
            nome="aleatoria_sem_lucro",
            split=split,
            ok=t <= LIMITE_T_LUCRO,
            valor=t if math.isfinite(t) else None,
            limite=LIMITE_T_LUCRO,
            detalhe=(
                f"excesso médio sobre benchmark − custos {media_excesso:.4%} (desvio {desvio_excesso:.4%}, t = {t:.2f})"
            ),
        ),
    )


@dataclass(frozen=True)
class VencimentoConferido:
    """Um vencimento de venda coberta: o que o motor fez e o que o fechamento do objeto na base manda."""

    data: date
    serie: str
    strike: Decimal
    fechamento_base: Decimal | None
    desfecho: str
    quantidade: int
    entregue: int

    @property
    def esperado(self) -> str | None:
        if self.fechamento_base is None:
            return None
        return "exercicio" if self.fechamento_base - self.strike >= LIMIAR_EXERCICIO else "po"

    @property
    def coerente(self) -> bool:
        if self.desfecho != self.esperado:
            return False
        return self.entregue == (self.quantidade if self.esperado == "exercicio" else 0)


def checar_venda_coberta(split: NomeSplit, vencimentos: Sequence[VencimentoConferido], antecipados: int) -> Checagem:
    if not vencimentos:
        return Checagem(
            nome="venda_coberta",
            split=split,
            ok=None,
            valor=None,
            limite=None,
            detalhe=(
                f"nenhum vencimento de venda coberta no Split ({antecipados} exercício(s) antecipado(s)): o objeto "
                "não era objeto de opções do Universo ou nenhuma call foi vendida"
            ),
        )
    incoerentes = [v for v in vencimentos if not v.coerente]
    exercicios = sum(1 for v in vencimentos if v.desfecho == "exercicio")
    detalhe = (
        f"{len(vencimentos)} vencimentos: {exercicios} exercícios, {len(vencimentos) - exercicios} pós, "
        f"{antecipados} exercício(s) antecipado(s)"
    )
    if incoerentes:
        detalhe += "; incoerentes: " + ", ".join(
            f"{v.data} {v.serie} strike {v.strike} fechamento {v.fechamento_base}: motor {v.desfecho}, "
            f"esperado {v.esperado}, entregue {v.entregue}/{v.quantidade}"
            for v in incoerentes[:5]
        )
    return Checagem(
        nome="venda_coberta",
        split=split,
        ok=not incoerentes,
        valor=float(len(incoerentes)),
        limite=0.0,
        detalhe=detalhe,
    )


def checar_desempenho(split: NomeSplit, segundos: Mapping[str, float], limite: Decimal) -> Checagem:
    """A Rodada mais lenta do Split dentro do limite."""
    if not segundos:
        return Checagem(
            nome="desempenho", split=split, ok=None, valor=None, limite=float(limite), detalhe="sem Rodadas"
        )
    rodada, maior = max(segundos.items(), key=lambda par: par[1])
    return Checagem(
        nome="desempenho",
        split=split,
        ok=maior <= float(limite),
        valor=maior,
        limite=float(limite),
        detalhe=f"{len(segundos)} Rodadas; a mais lenta: {rodada} ({maior:.1f} s)",
    )


def checar_sensibilidade(
    split: NomeSplit, multiplicador: Decimal, bh: tuple[float, float], outras: Mapping[str, tuple[float, float]]
) -> Checagem:
    """bh = (retorno com os custos vigentes, com os custos × multiplicador); `outras` só entram no detalhe."""
    base, sensivel = bh
    partes = [f"buy & hold {base:.4%} -> {sensivel:.4%}"]
    partes += [f"{nome} {a:.4%} -> {b:.4%}" for nome, (a, b) in outras.items()]
    return Checagem(
        nome="sensibilidade_custos",
        split=split,
        ok=sensivel <= base,
        valor=(base - sensivel) * 100,
        limite=None,
        detalhe=f"custos × {multiplicador}: " + "; ".join(partes),
    )


# --- dados para as checagens ------------------------------------------------------------------------------------------


def retornos_diarios(resultado: ResultadoRodada) -> int:
    return len(resultado.patrimonio) - 1


def retorno_ajustado_da_base(base: BaseEm, ativo: str, inicio: date, fim: date) -> float:
    """Retorno do `ativo` do fechamento de `inicio` ao de `fim` com os preços ajustados por proventos da base (lote
    padrão), lido direto da `BaseEm` (independente do motor)."""
    precos = base.precos([ativo], desde=inicio, ajustado=True)
    if "tpmerc" in precos.columns:
        precos = precos.filter(pl.col("tpmerc") == TPMERC_LOTE)
    precos = precos.filter(pl.col("data").is_in([inicio, fim])).sort("data")
    if precos.height != 2 or precos["data"].to_list() != [inicio, fim]:
        raise ValueError(f"{ativo} sem fechamento ajustado em {inicio} e {fim} na base")
    primeiro, ultimo = precos["fechamento"].to_list()
    return float(Decimal(ultimo) / Decimal(primeiro) - 1)


def cdi_acumulado_da_base(base: BaseEm, pregoes: Sequence[date]) -> float:
    """Π(1 + CDI_d/100) − 1 para d nos `pregoes` menos o último, lido direto da `BaseEm`."""
    macro = base.macro(["cdi"])
    taxas = dict(zip(macro["data_ref"].to_list(), macro["valor"].to_list(), strict=True))
    acumulado = Decimal(1)
    faltando = [d for d in pregoes[:-1] if d not in taxas]
    if faltando:
        raise ValueError(f"CDI ausente na base em {len(faltando)} pregões (o primeiro: {faltando[0]})")
    for d in pregoes[:-1]:
        acumulado *= 1 + Decimal(taxas[d]) / _CEM
    return float(acumulado - 1)


def benchmark_com_exposicao(resultado: ResultadoRodada) -> float:
    """Π(1 + e × r_BOVA11 + (1 − e) × CDI) − 1 pregão a pregão, com e = exposição bruta (Σ |valor das posições| /
    patrimônio) no fechamento anterior: o que a mesma exposição renderia sem escolher ativos (ver o módulo)."""
    bruto: dict[date, Decimal] = {}
    for p in resultado.posicoes:
        bruto[p.data] = bruto.get(p.data, ZERO) + abs(p.valor)
    dias = resultado.patrimonio
    acumulado = 1.0
    for anterior, dia in zip(dias, dias[1:], strict=False):
        e = float(bruto.get(anterior.data, ZERO) / anterior.patrimonio) if anterior.patrimonio > 0 else 0.0
        r = (
            float(dia.bova11 / anterior.bova11 - 1)
            if dia.bova11 is not None and anterior.bova11 is not None and anterior.bova11 > 0
            else 0.0
        )
        c = 0.0 if dia.cdi is None else float(dia.cdi / _CEM)
        acumulado *= 1 + e * r + (1 - e) * c
    return acumulado - 1


def amostra_aleatoria(semente: int, resultado: ResultadoRodada, metricas: Metricas) -> AmostraAleatoria:
    custos = metricas.custos_ir
    total = custos.custos + custos.ir_pago + custos.ir_a_pagar_no_fim
    return AmostraAleatoria(
        semente=semente,
        retorno=metricas.carteira.retorno_total,
        benchmark=benchmark_com_exposicao(resultado),
        custos=float(total / metricas.carteira.capital_inicial),
    )


def vencimentos_da_venda_coberta(
    fatos: Iterable[FatoOpcao], fechamentos: Mapping[date, Decimal]
) -> tuple[list[VencimentoConferido], int]:
    """Os vencimentos das vendas cobertas (com o fechamento do objeto na base no primeiro pregão desde o vencimento,
    `fechamentos`) e a contagem de exercícios antecipados."""
    conferidos: list[VencimentoConferido] = []
    antecipados = 0
    datas = sorted(fechamentos)
    for fato in fatos:
        estrutura = fato.estrutura
        if estrutura.instrumento != "venda_coberta":
            continue
        if fato.tipo == "exercicio_antecipado":
            antecipados += 1
            continue
        if fato.tipo != "vencimento":
            continue
        perna, _, desfecho = fato.desfechos[0]
        vencimento = estrutura.vencimento
        no_pregao = next((d for d in datas if d >= vencimento), None)
        entregue = sum(x.quantidade for x in fato.execucoes if x.ativo == estrutura.objeto and x.lado == "venda")
        conferidos.append(
            VencimentoConferido(
                data=vencimento,
                serie=perna.serie.ticker,
                strike=perna.serie.strike.quantize(CENTAVO, rounding=ROUND_HALF_UP),
                fechamento_base=None if no_pregao is None else fechamentos[no_pregao],
                desfecho=desfecho,
                quantidade=estrutura.quantidade,
                entregue=entregue,
            )
        )
    return conferidos, antecipados


def fechamentos_da_base(base: BaseEm, ativo: str, desde: date) -> dict[date, Decimal]:
    """Fechamentos brutos (lote padrão) do `ativo` desde `desde`, direto da `BaseEm`."""
    precos = base.precos([ativo], desde=desde)
    if "tpmerc" in precos.columns:
        precos = precos.filter(pl.col("tpmerc") == TPMERC_LOTE)
    return {d: Decimal(f) for d, f in precos.select("data", "fechamento").iter_rows()}


# --- registro e marca `suspeita` --------------------------------------------------------------------------------------


def diretorio_sanidade(runs: Path) -> Path:
    return runs / DIR_SANIDADE


def gravar_sanidade(runs: Path, resultado: ResultadoSanidade) -> Path:
    """Grava o resultado em `<runs>/sanidade/<chave>.json` (padrão `runs/backtest/sanidade/`; substitui o da mesma
    chave, atomicamente)."""
    dados = resultado.model_dump(mode="json")
    dados["aprovada"] = resultado.aprovada
    return gravar_atomico(diretorio_sanidade(runs) / f"{resultado.chave}.json", texto_json(dados))


def ler_sanidade(runs: Path, chave: ChaveSanidade) -> ResultadoSanidade | None:
    texto = chave.texto
    if texto is None:
        return None
    arquivo = diretorio_sanidade(runs) / f"{texto}.json"
    if not arquivo.is_file():
        return None
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    dados.pop("aprovada", None)
    return ResultadoSanidade.model_validate(dados)


def motivo_da_sanidade(resultado: ResultadoSanidade) -> str | None:
    """O texto de `suspeita` de uma sanidade reprovada (None se aprovada)."""
    reprovadas = resultado.reprovadas
    if not reprovadas:
        return None
    nomes = ", ".join(f"{c.nome}/{c.split}" for c in reprovadas)
    return f"sanidade {resultado.chave} fora da tolerância: {nomes}"


def motivo_base_nao_apta(carga_id: str | None) -> str:
    return f"base não apta (carga {carga_id}): Rodada só para exploração"


def texto_suspeita(base_apta: bool, carga_id: str | None, sanidade: ResultadoSanidade | None) -> str | None:
    """O `suspeita` de uma Rodada: o motivo da base não apta e/ou o da sanidade reprovada da mesma chave (None se
    nenhum)."""
    motivos = []
    if not base_apta:
        motivos.append(motivo_base_nao_apta(carga_id))
    motivo = None if sanidade is None else motivo_da_sanidade(sanidade)
    if motivo is not None:
        motivos.append(motivo)
    return "; ".join(motivos) if motivos else None


def suspeita_da_rodada(runs: Path, chave: ChaveSanidade, *, base_apta: bool) -> str | None:
    """O `suspeita` de uma Rodada nova, com a sanidade registrada da mesma chave (`texto_suspeita`)."""
    return texto_suspeita(base_apta, chave.carga_id, ler_sanidade(runs, chave))


def marcar_rodadas(runs: Path, resultado: ResultadoSanidade) -> list[Path]:
    """Regrava `suspeita` em `metricas.json` (e na cópia do revisor) de toda Rodada em `runs` com a chave da sanidade:
    o motivo da sanidade (ou nada, se aprovada) mais o da base não apta (`texto_suspeita`), e refaz o `dashboard.html`
    da Rodada (se ela tem um) sempre que ele não mostra essa `suspeita` (`precisa_refazer`), mesmo que o
    `metricas.json` já estivesse certo: uma marcação interrompida entre os JSON e o HTML, ou um dashboard que falhou, é
    acertada na próxima. Cada arquivo é regravado atomicamente. Um dashboard que não se deixa ler ou montar (artefato
    ilegível ou fora do contrato, como um Parquet sem as colunas que o dashboard usa) é registrado no log com a Rodada
    e a marcação segue nas demais. Devolve as Rodadas alteradas: aquelas em que algum `metricas.json` ou o
    `dashboard.html` foi regravado (refazer só o dashboard conta)."""
    alteradas: list[Path] = []
    for diretorio in diretorios_de_rodadas(runs, ignorar=(DIR_SANIDADE,)):
        config = json.loads((diretorio / "config.json").read_text(encoding="utf-8"))
        chave = ChaveSanidade.do_config(config)
        if chave.texto is None or chave.texto != resultado.chave:
            continue
        suspeita = texto_suspeita(resultado.base_apta, chave.carga_id, resultado)
        mudou = False
        for arquivo in (diretorio / "metricas.json", diretorio / "revisor" / "metricas.json"):
            if not arquivo.is_file():
                continue
            metricas = Metricas.model_validate_json(arquivo.read_text(encoding="utf-8"))
            if metricas.suspeita == suspeita:
                continue
            nova = metricas.model_copy(update={"suspeita": suspeita})
            gravar_atomico(arquivo, texto_json(nova.model_dump(mode="json")))
            mudou = True
        try:
            if precisa_refazer(diretorio, suspeita):
                gerar_dashboard(diretorio)
                mudou = True
        # RodadaIlegivel e UnicodeDecodeError são ValueError.
        except (ValueError, OSError, pl.exceptions.PolarsError):
            log.exception(
                "dashboard da Rodada %s não refeito (suspeita %r); a próxima marcação tenta de novo",
                diretorio,
                suspeita,
            )
        if mudou:
            alteradas.append(diretorio)
    return alteradas
