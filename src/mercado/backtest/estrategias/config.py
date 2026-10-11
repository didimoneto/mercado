"""Parâmetros das Estratégias de referência e tolerâncias da sanidade em `config/estrategias.yaml`.

Números como texto no YAML (float é recusado, como nas regras), percentuais (`*_pct`) viram fração na carga. Cada
estratégia diz em `config` qual configuração do motor (Regras de risco) usa, relativa à pasta do arquivo.
"""

from __future__ import annotations

from decimal import Decimal
from functools import cache
from pathlib import Path

import yaml
from pydantic import Field, ValidationError, ValidationInfo, field_validator, model_validator

from mercado.backtest.config import CfgBacktest, carregar_cfg_backtest
from mercado.backtest.ordens import Conviccao
from mercado.backtest.splits import NomeSplit
from mercado.config import RAIZ_PROJETO
from mercado.regras.vigencia import DecimalTexto, ModeloRegra, Percentual

ARQUIVO_ESTRATEGIAS = RAIZ_PROJETO / "config" / "estrategias.yaml"
MIN_SEMENTES_SANIDADE = 20
"""O PRD pede a média de pelo menos 20 sementes da aleatória (Objetivos, "Detector de viés")."""


_PASTA = "pasta"
"""Chave do contexto da validação com a pasta do arquivo (`carregar_cfg_estrategias`)."""


class _CfgEstrategia(ModeloRegra):
    config: str = Field(min_length=1)
    """Configuração do motor (Regras de risco) da estratégia: no YAML, relativa à pasta do arquivo; carregada, o
    caminho a partir dessa pasta."""

    @field_validator("config")
    @classmethod
    def _a_partir_da_pasta(cls, config: str, info: ValidationInfo) -> str:
        pasta = info.context.get(_PASTA) if isinstance(info.context, dict) else None
        return config if pasta is None else str(Path(pasta) / config)


class CfgBhBova11(_CfgEstrategia):
    ativo: str = Field(pattern=r"^[A-Z0-9]{4,12}$")


class CfgCdi(_CfgEstrategia):
    pass


class CfgMomentum(_CfgEstrategia):
    n: int = Field(ge=1)
    """Ações na carteira (o top-N do ranking)."""
    janela_pregoes: int = Field(ge=1)
    """Pregões da janela do retorno (126 a 252 = 6 a 12 meses na configuração versionada)."""
    historico_dias: int = Field(ge=0)
    """Dias corridos de histórico de preços antes do início do Split no painel da estratégia (cobre a janela)."""
    stop: Percentual = Field(alias="stop_pct", gt=0, lt=1)
    conviccao: Conviccao


class CfgVendaCoberta(_CfgEstrategia):
    objeto: str = Field(pattern=r"^[A-Z0-9]{4,12}$")
    otm_min: Percentual = Field(alias="otm_min_pct")
    """A call vendida tem strike > fechamento do objeto × (1 + otm_min)."""
    pregoes_minimos: int = Field(ge=1)
    """Pregões mínimos entre a decisão e o vencimento escolhido."""


class CfgAleatoria(_CfgEstrategia):
    abrir: Percentual = Field(alias="abrir_pct")
    """Chance de abrir uma posição em cada pregão (com vaga abaixo de `max_posicoes`)."""
    max_posicoes: int = Field(ge=1)
    stop_min: Percentual = Field(alias="stop_min_pct", gt=0, lt=1)
    stop_max: Percentual = Field(alias="stop_max_pct", gt=0, lt=1)
    alvo_min: Percentual = Field(alias="alvo_min_pct", gt=0)
    alvo_max: Percentual = Field(alias="alvo_max_pct", gt=0)
    prazo_min_pregoes: int = Field(ge=1)
    prazo_max_pregoes: int = Field(ge=1)

    @model_validator(mode="after")
    def _faixas(self) -> CfgAleatoria:
        if self.stop_min > self.stop_max or self.alvo_min > self.alvo_max:
            raise ValueError("faixas da aleatória com mínimo acima do máximo")
        if self.prazo_min_pregoes > self.prazo_max_pregoes:
            raise ValueError("prazo_min_pregoes acima de prazo_max_pregoes")
        return self


class CfgSanidade(ModeloRegra):
    """Tolerâncias do PRD ("Objetivos") e o tamanho da sanidade."""

    splits: tuple[NomeSplit, ...] = Field(min_length=1)
    sementes: int = Field(ge=1)
    """Sementes da aleatória por Split; abaixo de `MIN_SEMENTES_SANIDADE` a checagem da aleatória reprova."""
    bh_erro_anual_pp: DecimalTexto = Field(gt=0)
    cdi_erro: Percentual = Field(alias="cdi_erro_pct")
    aleatoria_desvios: DecimalTexto = Field(gt=0)
    desempenho_max_segundos: DecimalTexto = Field(gt=0)
    custos_sensibilidade: Percentual = Field(alias="custos_sensibilidade_pct", gt=0)
    sementes_sensibilidade: int = Field(ge=0)

    @field_validator("splits")
    @classmethod
    def _sem_teste(cls, splits: tuple[NomeSplit, ...]) -> tuple[NomeSplit, ...]:
        if "teste" in splits:
            raise ValueError("a sanidade roda em Treino e Validação; o Teste é travado (ADR 0002)")
        if len(set(splits)) != len(splits):
            raise ValueError("splits repetidos")
        return splits

    @model_validator(mode="after")
    def _sensibilidade_dentro_das_sementes(self) -> CfgSanidade:
        # As sementes da sensibilidade são um prefixo das vigentes (as duas começam na mesma semente inicial): cada
        # Rodada da sensibilidade tem o par com os custos vigentes (`referencia._checagens_do_split`).
        if self.sementes_sensibilidade > self.sementes:
            raise ValueError(
                f"sementes_sensibilidade ({self.sementes_sensibilidade}) maior que sementes ({self.sementes})"
            )
        return self

    @property
    def multiplicador_sensibilidade(self) -> Decimal:
        return 1 + self.custos_sensibilidade


class CfgEstrategias(ModeloRegra):
    versao: str = Field(min_length=1)
    bh_bova11: CfgBhBova11
    cdi: CfgCdi
    momentum: CfgMomentum
    venda_coberta: CfgVendaCoberta
    aleatoria: CfgAleatoria
    sanidade: CfgSanidade


def carregar_cfg_estrategias(arquivo: Path | None = None) -> CfgEstrategias:
    """Lê e valida `config/estrategias.yaml` (ou `arquivo`); `ValueError` com o caminho se for inválido. O `config` de
    cada estratégia vira o caminho a partir da pasta do arquivo."""
    arquivo = arquivo or ARQUIVO_ESTRATEGIAS
    try:
        bruto = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    except yaml.YAMLError as erro:
        raise ValueError(f"{arquivo}: YAML inválido\n{erro}") from erro
    try:
        return CfgEstrategias.model_validate(bruto, context={_PASTA: arquivo.parent})
    except ValidationError as erro:
        raise ValueError(f"{arquivo}: configuração das estratégias inválida\n{erro}") from erro


@cache
def cfg_estrategias_padrao() -> CfgEstrategias:
    return carregar_cfg_estrategias()


def cfg_do_motor(cfg: _CfgEstrategia) -> CfgBacktest:
    """A configuração do motor (Regras de risco) que a estratégia declara (`config`, já resolvido na carga)."""
    return carregar_cfg_backtest(Path(cfg.config))
