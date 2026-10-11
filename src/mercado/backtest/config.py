"""Parâmetros do motor em `config/backtest.yaml`: capital inicial, Regras de risco, lote, execução, eventos e opções.

As Regras de risco são parâmetros versionados em configuração, editáveis pelo revisor (ADR 0004, RF-12) e
registrados em cada Rodada. Os números ficam como texto no YAML (float é recusado, como nas regras de mercado) e
viram `Decimal` exato; percentuais (`*_pct`) viram fração na carga (`regras.vigencia.Percentual`). Outra
configuração (ex.: a das Estratégias de referência de benchmark) é outro arquivo (`carregar_cfg_backtest(arquivo)`),
completo ou só com as sobreposições sobre uma configuração de base: a chave `base` (caminho relativo ao arquivo)
carrega a base e as demais chaves a sobrepõem, mescladas por seção (ex.: só `risco.teto_ativo_pct`). Assim o revisor
edita slippage, lote ou risco num único arquivo. A sobreposição declara a própria `versao` e a versão carregada é a
dela mais a da base (`benchmark-1+padrao-1`): editar a base (e trocar a versão dela) muda o rótulo de quem herda.
"""

from __future__ import annotations

from decimal import Decimal
from functools import cache
from pathlib import Path

import yaml
from pydantic import Field, ValidationError, field_validator

from mercado.backtest.ordens import CONVICCOES, Instrumento
from mercado.config import RAIZ_PROJETO
from mercado.regras.custos import TabelaCustos, custos_vigentes
from mercado.regras.vigencia import DecimalTexto, ModeloRegra, Percentual

ARQUIVO_CFG_BACKTEST = RAIZ_PROJETO / "config" / "backtest.yaml"


class CfgRisco(ModeloRegra):
    """Regras de risco (techspec, "Dimensionamento")."""

    risco_por_operacao: Percentual = Field(alias="risco_por_operacao_pct")
    """Perda até o stop, como fração do patrimônio, numa Ordem de convicção máxima."""
    fator_conviccao: tuple[DecimalTexto, DecimalTexto, DecimalTexto, DecimalTexto, DecimalTexto]
    """Multiplica o risco por operação conforme a convicção da Ordem: o 1º fator é o da convicção 1, o 5º o da 5."""
    premio_opcao_max: Percentual = Field(alias="premio_opcao_max_pct")
    teto_ativo: Percentual = Field(alias="teto_ativo_pct")
    teto_setor: Percentual = Field(alias="teto_setor_pct")
    teto_premio_opcoes: Percentual = Field(alias="teto_premio_opcoes_pct")
    exposicao_bruta_max: Percentual = Field(alias="exposicao_bruta_max_pct")
    exigir_stop: bool
    """Ordem de abertura sem stop é recusada. Desligado só em configurações de benchmark (buy & hold)."""
    instrumentos_permitidos: tuple[Instrumento, ...]
    """Tupla (não conjunto) para o dump da configuração na Rodada sair sempre na mesma ordem."""

    @field_validator("instrumentos_permitidos")
    @classmethod
    def _sem_repeticao(cls, instrumentos: tuple[Instrumento, ...]) -> tuple[Instrumento, ...]:
        if len(set(instrumentos)) != len(instrumentos):
            raise ValueError("instrumentos_permitidos com repetição")
        return instrumentos

    @field_validator("fator_conviccao")
    @classmethod
    def _fatores_validos(cls, fatores: tuple[Decimal, ...]) -> tuple[Decimal, ...]:
        if any(not (0 < f <= 1) for f in fatores):
            raise ValueError("fator de convicção precisa estar em (0, 1]")
        if list(fatores) != sorted(fatores):
            raise ValueError("fator de convicção não pode cair quando a convicção sobe")
        return fatores

    def fator(self, conviccao: int) -> Decimal:
        """Fator da convicção (1 a 5) de uma Ordem."""
        if conviccao not in CONVICCOES:
            raise ValueError(f"convicção fora de 1 a 5: {conviccao}")
        return self.fator_conviccao[conviccao - 1]


class CfgLote(ModeloRegra):
    """Lote: padrão em múltiplos de `padrao`; com `fracionario`, o resto vai ao fracionário (lote mínimo 1)."""

    padrao: int = Field(ge=1)
    fracionario: bool

    @property
    def minimo(self) -> int:
        return 1 if self.fracionario else self.padrao


class FaixaSlippage(ModeloRegra):
    """Faixa de liquidez: volume financeiro médio a partir de `volume_minimo` reais → `bps` de slippage."""

    volume_minimo: DecimalTexto = Field(ge=0)
    bps: DecimalTexto = Field(ge=0)


class CfgExecucao(ModeloRegra):
    janela_liquidez_pregoes: int = Field(ge=1)
    """Pregões (antes do pregão da execução) da média do volume financeiro que escolhe a faixa de slippage."""
    participacao_max: Percentual = Field(alias="participacao_max_pct")
    """Fração máxima da quantidade negociada no pregão que a Ordem pode tomar; o excedente não executa."""
    slippage_acoes: tuple[FaixaSlippage, ...] = Field(min_length=1)
    """Faixas em ordem decrescente de `volume_minimo`; a última começa em 0 (cobre qualquer volume)."""
    multiplicador_custos: DecimalTexto = Field(default=Decimal(1), gt=0)
    """Fator sobre as taxas de `config/regras/custos.yaml` (1 = as taxas vigentes). Só a análise de sensibilidade da
    sanidade usa outro valor (custos +50% = 1.5); como faz parte da configuração, entra no `config.json` e no nome
    da Rodada. O motor calcula todo custo com `CfgBacktest.custos()` (`regras.custos.TabelaCustos`)."""

    @field_validator("slippage_acoes")
    @classmethod
    def _faixas_ordenadas(cls, faixas: tuple[FaixaSlippage, ...]) -> tuple[FaixaSlippage, ...]:
        minimos = [f.volume_minimo for f in faixas]
        if minimos != sorted(minimos, reverse=True) or len(set(minimos)) != len(minimos):
            raise ValueError("faixas de slippage precisam vir em ordem estritamente decrescente de volume_minimo")
        if minimos[-1] != 0:
            raise ValueError("a última faixa de slippage precisa começar em volume_minimo 0")
        return faixas


class FaixaSlippageOpcao(ModeloRegra):
    """Faixa de liquidez de uma série de opção: volume financeiro médio da série a partir de `volume_minimo` reais →
    slippage de `k` (fração do prêmio; nunca menos de 1 tick)."""

    volume_minimo: DecimalTexto = Field(ge=0)
    k: Percentual = Field(alias="k_pct")


class CfgOpcoes(ModeloRegra):
    """Opções no motor: lote, slippage por faixa de liquidez da série e a malha do QuantLib na marcação por modelo."""

    lote: int = Field(ge=1)
    """Opções negociam em múltiplos de `lote` (sem fracionário)."""
    slippage: tuple[FaixaSlippageOpcao, ...] = Field(min_length=1)
    """`max(1 tick, k × prêmio)` contra a Ordem, com `k` da faixa do volume financeiro médio da série nos
    `execucao.janela_liquidez_pregoes` pregões antes da execução. Faixas em ordem decrescente; a última começa em 0."""
    passos_tempo: int = Field(ge=10)
    """Malha da diferença finita do QuantLib (americana com provento até o vencimento) na marcação por modelo."""
    passos_preco: int = Field(ge=20)

    @field_validator("slippage")
    @classmethod
    def _faixas_ordenadas(cls, faixas: tuple[FaixaSlippageOpcao, ...]) -> tuple[FaixaSlippageOpcao, ...]:
        minimos = [f.volume_minimo for f in faixas]
        if minimos != sorted(minimos, reverse=True) or len(set(minimos)) != len(minimos):
            raise ValueError("faixas de slippage de opções precisam vir em ordem estritamente decrescente de volume")
        if minimos[-1] != 0:
            raise ValueError("a última faixa de slippage de opções precisa começar em volume_minimo 0")
        return faixas


class CfgEventos(ModeloRegra):
    """Eventos da Conta simulada que não vêm de uma Ordem (deslistagem)."""

    deslistagem_pregoes_sem_negocio: int = Field(ge=1)
    """Pregões seguidos sem negócio depois dos quais uma posição é dada como deslistada e liquidada pelo último
    preço negociado (a base não traz a data de deslistagem; ver `backtest.eventos`)."""


class CfgBacktest(ModeloRegra):
    versao: str = Field(min_length=1)
    """Identifica a configuração na Rodada (o revisor troca a versão ao editar)."""
    capital_inicial: DecimalTexto = Field(gt=0)
    risco: CfgRisco
    lote: CfgLote
    execucao: CfgExecucao
    eventos: CfgEventos
    opcoes: CfgOpcoes

    def custos(self) -> TabelaCustos:
        """A tabela de custos da Rodada: as taxas vigentes × `execucao.multiplicador_custos`."""
        return custos_vigentes().escalada(self.execucao.multiplicador_custos)


def carregar_cfg_backtest(arquivo: Path | None = None) -> CfgBacktest:
    """Lê e valida `config/backtest.yaml` (ou `arquivo`, com a sua `base`, se houver); `ValueError` com o caminho se
    for inválido."""
    arquivo = arquivo or ARQUIVO_CFG_BACKTEST
    bruto = _ler_com_base(arquivo, ())
    try:
        return CfgBacktest.model_validate(bruto)
    except ValidationError as erro:
        raise ValueError(f"{arquivo}: configuração do backtest inválida\n{erro}") from erro


def _ler_com_base(arquivo: Path, vistos: tuple[Path, ...]) -> object:
    """O YAML de `arquivo` já mesclado sobre o da sua `base` (recursivo; ciclo é erro)."""
    caminho = arquivo.resolve()
    if caminho in vistos:
        raise ValueError(f"{arquivo}: ciclo de configurações base ({' -> '.join(str(v) for v in vistos)})")
    try:
        bruto = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    except yaml.YAMLError as erro:
        raise ValueError(f"{arquivo}: YAML inválido\n{erro}") from erro
    if not isinstance(bruto, dict) or "base" not in bruto:
        return bruto
    base = bruto.pop("base")
    if not isinstance(base, str):
        raise ValueError(f"{arquivo}: `base` precisa ser o caminho (texto) de outra configuração")
    arquivo_base = arquivo.parent / base
    if not arquivo_base.is_file():
        raise ValueError(f"{arquivo}: configuração base {arquivo_base} não existe")
    versao = bruto.get("versao")
    if not isinstance(versao, str) or not versao:
        raise ValueError(f"{arquivo}: configuração com `base` precisa declarar a própria `versao` (texto)")
    herdada = _ler_com_base(arquivo_base, (*vistos, caminho))
    if not isinstance(herdada, dict) or not isinstance(herdada.get("versao"), str) or not herdada["versao"]:
        raise ValueError(f"{arquivo_base}: configuração base sem versao")
    mesclada = _mesclar(herdada, bruto)
    if not isinstance(mesclada, dict):  # dicionário sobre dicionário: não acontece com as duas validadas acima
        raise RuntimeError(f"{arquivo}: a mescla com {arquivo_base} não deu um dicionário")
    mesclada["versao"] = f"{versao}+{herdada['versao']}"
    return mesclada


def _mesclar(base: object, sobre: object) -> object:
    """`sobre` por cima de `base`: dicionários mesclados chave a chave; qualquer outro valor substitui."""
    if isinstance(base, dict) and isinstance(sobre, dict):
        return {**base, **{chave: _mesclar(base.get(chave), valor) for chave, valor in sobre.items()}}
    return sobre


@cache
def cfg_backtest_padrao() -> CfgBacktest:
    """A configuração versionada do repositório, carregada uma vez."""
    return carregar_cfg_backtest()
