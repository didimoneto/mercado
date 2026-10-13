"""Parâmetros do Ciclo de melhoria em `config/ciclo.yaml` (PRD revisor; techspec "Integridade da Avaliação").

O arquivo é do usuário: o revisor nunca o recebe no workspace nem o altera. Números como texto no YAML (float é
recusado, como nas regras de mercado e em `config/backtest.yaml`) e viram `Decimal` exato; percentuais (`*_pct`) viram
fração na carga (`regras.vigencia.Percentual`).

- `selecao`: o ΔSharpe mínimo sobre a vigente (0,10) e o drawdown máximo (20%) da candidata e da Promoção;
- `tentativas`: o alerta quando mais de N Versões foram avaliadas na mesma Validação (30);
- `bootstrap`: reamostragens, confiança e semente do IC do ΔSharpe (informativo);
- `teste`: o Teste periódico a cada N Promoções (5) e o alerta (Sharpe no Teste < 0,5 × Sharpe na Validação, ou
  drawdown > 20%);
- `raiox`: as janelas e faixas dos regimes (tendência e volatilidade do IBOV, ciclo da Selic) e as faixas do prazo
  planejado do diagnóstico do Treino (`revisor.raiox`, `revisor.regimes`);
- `amostra`: quantos trades piores, melhores e aleatórios (com a semente) vão para a amostra do revisor
  (`revisor.amostra`).

Os dois limites de drawdown têm de ser o da Métrica-alvo (`backtest.metricas.LIMITE_DRAWDOWN`, ADR 0003): o
`metricas.json` marca a violação com ele, e a seleção não pode usar outra régua.
"""

from __future__ import annotations

from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import Field, ValidationError, model_validator

from mercado.backtest.metricas import LIMITE_DRAWDOWN
from mercado.config import RAIZ_PROJETO
from mercado.regras.vigencia import DecimalTexto, ModeloRegra, Percentual

ARQUIVO_CFG_CICLO = RAIZ_PROJETO / "config" / "ciclo.yaml"


class CfgCicloInvalida(ValueError):
    """`config/ciclo.yaml` ausente, ilegível ou fora do contrato."""


class CfgSelecao(ModeloRegra):
    """Critério de candidata (Validação amostrada) e de Promoção (Rodada completa nomeada)."""

    delta_sharpe_min: Annotated[DecimalTexto, Field(ge=0)]
    """A Métrica-alvo da Versão nova precisa ser ≥ a da vigente + isto."""
    drawdown_max: Percentual = Field(alias="drawdown_max_pct")


class CfgTentativas(ModeloRegra):
    alerta_acima_de: int = Field(ge=1)
    """Alerta quando o número de Versões avaliadas na mesma Validação passa disto."""


class CfgBootstrap(ModeloRegra):
    reamostragens: int = Field(ge=100)
    confianca: Annotated[Percentual, Field(gt=0, lt=1)] = Field(alias="confianca_pct")
    semente: int = Field(ge=0)


class CfgTeste(ModeloRegra):
    a_cada_promocoes: int = Field(ge=1)
    fator_sharpe: Annotated[DecimalTexto, Field(gt=0, le=1)]
    """Alerta quando o Sharpe no Teste fica abaixo de `fator_sharpe` × o Sharpe na Validação."""
    drawdown_max: Percentual = Field(alias="drawdown_max_pct")


class CfgRaiox(ModeloRegra):
    """Regimes e faixas do raio-X do Treino. Faixas fixas (nunca tiradas da própria Rodada, que rotularia D com o
    futuro)."""

    janela_tendencia_pregoes: int = Field(ge=2)
    janela_volatilidade_pregoes: int = Field(ge=2)
    volatilidade_baixa: Percentual = Field(alias="volatilidade_baixa_pct")
    volatilidade_alta: Percentual = Field(alias="volatilidade_alta_pct")
    janela_selic_dias: int = Field(ge=1)
    faixas_prazo_pregoes: tuple[int, ...] = Field(min_length=1)
    """Limites superiores (inclusive) das faixas do prazo planejado, crescentes; acima do último, a faixa aberta."""

    @model_validator(mode="after")
    def _volatilidade_ordenada(self) -> CfgRaiox:
        if self.volatilidade_baixa >= self.volatilidade_alta:
            raise ValueError("volatilidade_baixa_pct precisa ser menor que volatilidade_alta_pct")
        return self

    @model_validator(mode="after")
    def _faixas_crescentes(self) -> CfgRaiox:
        faixas = self.faixas_prazo_pregoes
        if faixas[0] < 1 or any(b <= a for a, b in zip(faixas, faixas[1:], strict=False)):
            raise ValueError(f"faixas_prazo_pregoes precisa ser crescente e positiva: {list(faixas)}")
        return self


class CfgAmostra(ModeloRegra):
    piores: int = Field(ge=0)
    melhores: int = Field(ge=0)
    aleatorios: int = Field(ge=0)
    semente: int = Field(ge=0)


class CfgCiclo(ModeloRegra):
    versao: str = Field(min_length=1)
    selecao: CfgSelecao
    tentativas: CfgTentativas
    bootstrap: CfgBootstrap
    teste: CfgTeste
    raiox: CfgRaiox
    amostra: CfgAmostra

    @model_validator(mode="after")
    def _drawdown_da_metrica_alvo(self) -> CfgCiclo:
        limite = Decimal(str(LIMITE_DRAWDOWN))
        for secao, valor in (("selecao", self.selecao.drawdown_max), ("teste", self.teste.drawdown_max)):
            if valor != limite:
                raise ValueError(
                    f"{secao}.drawdown_max_pct = {valor * 100:f}% difere do limite da Métrica-alvo "
                    f"({LIMITE_DRAWDOWN:.0%}, ADR 0003): mudar a régua exige um novo ADR"
                )
        return self


def carregar_cfg_ciclo(arquivo: Path = ARQUIVO_CFG_CICLO) -> CfgCiclo:
    """Lê e valida `arquivo` (`CfgCicloInvalida` com o motivo)."""
    try:
        dados = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    except FileNotFoundError as erro:
        raise CfgCicloInvalida(f"{arquivo} não existe") from erro
    except (OSError, yaml.YAMLError) as erro:
        raise CfgCicloInvalida(f"{arquivo} ilegível: {erro}") from erro
    try:
        return CfgCiclo.model_validate(dados)
    except ValidationError as erro:
        raise CfgCicloInvalida(f"{arquivo} fora do contrato: {erro}") from erro


@cache
def cfg_ciclo_padrao() -> CfgCiclo:
    """`config/ciclo.yaml` do projeto (lido uma vez por processo)."""
    return carregar_cfg_ciclo()
