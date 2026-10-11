"""Custos de negociação na B3 (emolumentos) por vigência: `custo(data, tipo, valor_financeiro, tabela=...)`.

Taxas em `config/regras/custos.yaml` (fonte e pesquisa: `docs/custos-e-tributacao.md`), em % do financeiro,
cobradas do comprador e do vendedor, tributos incluídos, na faixa de volume mais baixa. Cada taxa traz a
marca de confiança: "V" (fonte oficial) ou "?" (fonte secundária/inferência). Corretagem é zero.

Tipos (`TipoCusto`):
- `vista`: à vista, operação comum (negociação contínua);
- `leilao`: à vista no leilão de abertura/fechamento, não day trade (o motor executa na abertura);
- `vista_day_trade`: à vista, day trade;
- `opcao`: opções, operação comum, sobre o prêmio;
- `opcao_day_trade`: opções, day trade, sobre o prêmio;
- `exercicio`: exercício de opção; usa a taxa à vista comum, e quem chama passa strike × quantidade.

As taxas viram fração na carga (`Percentual`): `VigenciaCustos.taxa(tipo)` devolve 0,000325 para 0,0325%.
Dinheiro em `Decimal`: o custo de uma operação é arredondado ao centavo, meio para cima (ROUND_HALF_UP).

Análise de sensibilidade (techspec, "Riscos Conhecidos": custos +50% no relatório de sanidade): `TabelaCustos` é a
tabela de vigências com um fator sobre toda taxa (aplicado antes do arredondamento; `escalada(fator)`). Quem simula (o
motor) passa explicitamente a tabela da sua configuração (`CfgBacktest.custos()`, com `execucao.multiplicador_custos`,
registrado em cada Rodada) a cada cálculo de custo: o fator nunca muda os custos de uma Rodada sem mudar a configuração
dela, e não há estado ambiente que um caminho novo do motor possa esquecer de ativar. A tabela é obrigatória em `custo`
(quem quer as taxas vigentes passa `custos_vigentes()`): sem tabela não há custo calculado em silêncio.

Uma operação cobrada leva uma `Cobranca` (o tipo e a tabela juntos); uma operação sem custo (deslistagem, pó, a perna
zerada no exercício físico) não leva nenhuma: os dois nunca andam separados.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from mercado.config import RAIZ_PROJETO
from mercado.regras.vigencia import (
    Confianca,
    MapaCompleto,
    ModeloRegra,
    Percentual,
    TabelaVigencias,
    Vigencia,
    carregar_tabela,
)

ARQUIVO_CUSTOS = RAIZ_PROJETO / "config" / "regras" / "custos.yaml"

TipoTaxa = Literal["vista", "leilao", "vista_day_trade", "opcao", "opcao_day_trade"]
"""Tipos com taxa própria no YAML."""
TipoCusto = Literal[TipoTaxa, "exercicio"]

TIPO_DA_TAXA_DE_EXERCICIO: TipoTaxa = "vista"
"""O exercício cobra a taxa à vista comum sobre strike × quantidade."""

CENTAVO = Decimal("0.01")
_UM = Decimal(1)


class Taxa(ModeloRegra):
    """Uma taxa como fração do financeiro (no YAML, `pct` em %), com a marca de confiança da fonte."""

    fracao: Percentual = Field(alias="pct")
    confianca: Confianca


class VigenciaCustos(Vigencia):
    """Taxas de uma vigência por tipo (o exercício não tem taxa própria)."""

    fonte: str = Field(min_length=1)
    taxas: Annotated[Mapping[TipoTaxa, Taxa], MapaCompleto()] = Field(alias="taxas_pct")

    def taxa(self, tipo: TipoCusto) -> Decimal:
        """Taxa de `tipo` como fração do financeiro (0,0325% → 0,000325)."""
        return self.taxas[TIPO_DA_TAXA_DE_EXERCICIO if tipo == "exercicio" else tipo].fracao


def carregar_custos(arquivo: Path | None = None) -> TabelaVigencias[VigenciaCustos]:
    """Lê e valida `config/regras/custos.yaml` (ou `arquivo`); `ValueError` com o caminho se for inválido."""
    return carregar_tabela(arquivo or ARQUIVO_CUSTOS, VigenciaCustos, "tabela de custos")


@cache
def tabela_custos_padrao() -> TabelaVigencias[VigenciaCustos]:
    """A tabela versionada do repositório, carregada uma vez."""
    return carregar_custos()


@dataclass(frozen=True)
class TabelaCustos:
    """As vigências de custos com um `fator` sobre toda taxa (1 = as taxas vigentes; ver o módulo)."""

    vigencias: TabelaVigencias[VigenciaCustos]
    fator: Decimal = _UM

    def __post_init__(self) -> None:
        if not isinstance(self.fator, Decimal) or self.fator <= 0:
            raise ValueError(f"fator dos custos precisa ser Decimal positivo, veio {self.fator!r}")

    def taxa(self, data: date, tipo: TipoCusto) -> Decimal:
        """Taxa de `tipo` em `data` como fração do financeiro, já com o fator."""
        return self.vigencias.em(data).taxa(tipo) * self.fator

    def escalada(self, fator: Decimal) -> TabelaCustos:
        """A mesma tabela com as taxas × `fator` (sobre o fator atual)."""
        return TabelaCustos(self.vigencias, self.fator * fator)

    def cobranca(self, tipo: TipoCusto) -> Cobranca:
        """A cobrança de `tipo` por esta tabela."""
        return Cobranca(tipo, self)


@dataclass(frozen=True)
class Cobranca:
    """Os emolumentos de uma operação cobrada: o `tipo` de taxa e a `tabela` da Rodada (ver o módulo)."""

    tipo: TipoCusto
    tabela: TabelaCustos

    def custo(self, data: date, valor_financeiro: Decimal | int) -> Decimal:
        """Emolumentos de `valor_financeiro` em `data` (`custo`)."""
        return custo(data, self.tipo, valor_financeiro, tabela=self.tabela)


@cache
def custos_vigentes() -> TabelaCustos:
    """A tabela versionada do repositório, com as taxas vigentes (fator 1)."""
    return TabelaCustos(tabela_custos_padrao())


def custo(
    data: date,
    tipo: TipoCusto,
    valor_financeiro: Decimal | int,
    *,
    tabela: TabelaCustos,
) -> Decimal:
    """Emolumentos de uma operação de `valor_financeiro` reais em `data` pela `tabela`, ao centavo (meio para cima).

    Para `exercicio`, `valor_financeiro` é strike × quantidade. `tabela` é obrigatória: a da Rodada
    (`CfgBacktest.custos()`, com o fator da análise de sensibilidade) ou `custos_vigentes()`.
    """
    if isinstance(valor_financeiro, bool) or not isinstance(valor_financeiro, Decimal | int):
        raise TypeError(f"valor financeiro precisa ser Decimal ou int, veio {type(valor_financeiro).__name__}")
    valor = Decimal(valor_financeiro)
    if valor < 0:
        raise ValueError(f"valor financeiro negativo: {valor}")
    return (valor * tabela.taxa(data, tipo)).quantize(CENTAVO, rounding=ROUND_HALF_UP)
