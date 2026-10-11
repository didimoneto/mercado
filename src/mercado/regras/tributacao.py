"""Tributação de renda variável (pessoa física) por vigência: só consultas por data, sem apuração.

Números em `config/regras/tributacao.yaml` (Lei 11.033/2004, IN RFB 1.585/2015, LC 224/2025; pesquisa em
`docs/custos-e-tributacao.md`). A apuração mensal (somar vendas, compensar prejuízos, DARF) fica em
`mercado.backtest.ir`; aqui só se responde "qual regra vale em D", por `regras_ir(d) -> RegrasIR`:

- `aliquota[categoria]`: IR sobre o ganho líquido, 0,15 em operações comuns e 0,20 em day trade;
- `isencao_aplica(classe, day_trade=, venda_por_exercicio=)`: se o ganho da venda pode cair na isenção das
  vendas ≤ `isencao.limite_vendas_mes` (R$ 20 mil) no mês. Só ações à vista; não valem ETF, opções, BDR,
  FII, day trade nem ações vendidas por exercício (IN 1.585, art. 59 §2º);
- `irrf.aliquota[categoria]`: 0,00005 nas operações comuns (sobre a venda/prêmios) e 0,01 sobre o resultado
  positivo do day trade; `irrf.dispensa_ate`: total do mês até R$ 1 não é retido; `irrf.incide_no_exercicio`;
- `jcp`: IR retido no JCP (0,15 até 2025-12-31; 0,175 desde 2026-01-01);
- `pode_compensar(prejuizo_de, ganho_de)`: prejuízo de uma categoria só abate ganho da mesma (comum com
  comum, day trade com day trade), sem prazo.

Toda taxa é fração: o YAML escreve em % (`*_pct`) e a carga converte (`Percentual`). `tabela` padrão: o
arquivo versionado do repositório.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, TypeAdapter

from mercado.config import RAIZ_PROJETO
from mercado.regras.classes import Classe
from mercado.regras.vigencia import (
    Confianca,
    DecimalTexto,
    MapaCompleto,
    ModeloRegra,
    Percentual,
    TabelaVigencias,
    Vigencia,
    carregar_tabela,
)

ARQUIVO_TRIBUTACAO = RAIZ_PROJETO / "config" / "regras" / "tributacao.yaml"

Categoria = Literal["comum", "day_trade"]
ClasseIR = Classe | Literal["opcao"]
"""Classe do ativo para o IR: as classes do à vista (`regras.classes`) mais opções."""

_CLASSE_IR: TypeAdapter[ClasseIR] = TypeAdapter(ClasseIR)


def classe_ir(classe: str) -> ClasseIR:
    """A classe do ativo (`str` da base ou da posição) como `ClasseIR`; `ValueError` se não existir (uma classe
    errada não pode virar "não isento" em silêncio)."""
    return _CLASSE_IR.validate_python(classe)


PorCategoria = Annotated[Mapping[Categoria, Percentual], MapaCompleto()]
"""Uma taxa (fração) para cada categoria de IR."""


def _compensa_consigo(
    compensacao: Mapping[Categoria, frozenset[Categoria]],
) -> Mapping[Categoria, frozenset[Categoria]]:
    for categoria, destinos in compensacao.items():
        if categoria not in destinos:
            raise ValueError(f"a categoria {categoria!r} precisa compensar consigo mesma")
    return compensacao


class Isencao(ModeloRegra):
    """Isenção das vendas no mês até o limite: para quais classes e situações ela vale."""

    limite_vendas_mes: DecimalTexto = Field(ge=0)
    classes: frozenset[ClasseIR]
    vale_em_day_trade: bool
    vale_na_venda_por_exercicio: bool


class Irrf(ModeloRegra):
    aliquota: PorCategoria = Field(alias="aliquota_pct")
    dispensa_ate: DecimalTexto = Field(ge=0)
    incide_no_exercicio: bool


class RegrasIR(Vigencia):
    """As regras de IR de uma vigência (taxas como fração)."""

    fonte: str = Field(min_length=1)
    confianca: Confianca
    aliquota: PorCategoria = Field(alias="aliquota_pct")
    isencao: Isencao
    irrf: Irrf
    jcp: Percentual = Field(alias="jcp_pct")
    compensacao: Annotated[Mapping[Categoria, frozenset[Categoria]], MapaCompleto(), AfterValidator(_compensa_consigo)]
    """Para cada categoria, as categorias cujo ganho o prejuízo dela pode abater."""

    def isencao_aplica(self, classe: ClasseIR, *, day_trade: bool, venda_por_exercicio: bool) -> bool:
        """Se o ganho dessa venda pode ser isento quando as vendas do mês ficam no limite (`ValueError` se a
        classe não existir: uma classe errada não pode virar "não isento" em silêncio)."""
        classe_ir(classe)
        if day_trade and not self.isencao.vale_em_day_trade:
            return False
        if venda_por_exercicio and not self.isencao.vale_na_venda_por_exercicio:
            return False
        return classe in self.isencao.classes

    def pode_compensar(self, prejuizo_de: Categoria, ganho_de: Categoria) -> bool:
        """Se o prejuízo da categoria `prejuizo_de` pode abater ganho da categoria `ganho_de`."""
        return ganho_de in self.compensacao[prejuizo_de]


def carregar_tributacao(arquivo: Path | None = None) -> TabelaVigencias[RegrasIR]:
    """Lê e valida `config/regras/tributacao.yaml` (ou `arquivo`); `ValueError` com o caminho se for inválido."""
    return carregar_tabela(arquivo or ARQUIVO_TRIBUTACAO, RegrasIR, "tabela de tributação")


@cache
def tabela_tributacao_padrao() -> TabelaVigencias[RegrasIR]:
    """A tabela versionada do repositório, carregada uma vez."""
    return carregar_tributacao()


def regras_ir(d: date, *, tabela: TabelaVigencias[RegrasIR] | None = None) -> RegrasIR:
    """Todas as regras de IR que valem em `d` (`LookupError` antes de 2010)."""
    return (tabela or tabela_tributacao_padrao()).em(d)
