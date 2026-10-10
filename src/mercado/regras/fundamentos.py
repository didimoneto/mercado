"""Regras dos indicadores fundamentalistas (techspec, "Integridade da Avaliação"; RF-13).

O cálculo é SQL sob demanda em `BaseEm(D)` (`mercado/derivados/indicadores.sql`): as relações já chegam
filtradas por D e com a versão vigente de cada documento. Aqui ficam as escolhas de mercado que o SQL recebe
como parâmetros, para que tenham um dono só:

- **Contas do plano da CVM** (códigos fixos, `ST_CONTA_FIXA = S`): receita líquida 3.01, resultado bruto 3.03,
  EBIT 3.05 ("Resultado Antes do Resultado Financeiro e dos Tributos"), depreciação e amortização 7.04.01 da
  DVA, dívida bruta 2.01.04 + 2.02.01 (empréstimos e financiamentos, circulante e não circulante) e caixa
  1.01.01 + 1.01.02.
- **Lucro do período**: o código muda com o plano (3.11 nas companhias e no Bradesco, 3.09 no Itaú), então é a
  conta de 2º nível da DRE com a descrição de lucro do período (`PADRAO_LUCRO`, sem `PADRAO_LUCRO_ANTES`, que
  pega o "Lucro ... antes das Participações" dos bancos), a de maior código se houver mais de uma; dela, a
  subconta da controladora (`PADRAO_CONTROLADORA`) quando existe. A mesma regra serve à inferência da escala
  do capital (`fontes.cvm_demonstracoes.inferir_escala_qtd`, via `regex_de_padrao`).
- **Plano de bancos e seguradoras**: o mesmo código tem outro significado (no plano dos bancos 3.05 é o
  resultado antes dos tributos e 2.03 são provisões). As contas acima só valem num documento do plano das
  companhias comerciais/industriais, reconhecido pela descrição do EBIT (`PADRAO_EBIT`); nos demais, receita,
  EBITDA, dívida e as razões que dependem deles ficam nulos. O patrimônio líquido é achado pela descrição
  (`PADRAO_PATRIMONIO`, conta de 2º nível do passivo: 2.03 nas companhias, 2.07 nos bancos), sem a parte dos
  não controladores (`PADRAO_NAO_CONTROLADORES`, subconta dele) quando o balanço é consolidado.
- **Consolidado ou individual**: de cada documento vale o consolidado quando ele existe; senão o individual.
- **TTM** = soma dos 4 últimos trimestres liberados. O trimestre sai do acumulado do exercício: 1º trimestre =
  acumulado de 3 meses; os seguintes = acumulado − acumulado do trimestre anterior do mesmo exercício (o 4º é
  DFP − 9 meses do ITR). Faltando um dos 4 trimestres, o TTM é nulo (nunca se completa com outro período).
- **Balanço** = o documento liberado mais recente (maior data de referência).
- **Valor de mercado** = Σ classes (fechamento bruto de D da classe × ações em circulação da classe, isto é,
  integralizadas − tesouraria, da última composição do capital liberada). A classe de cada ticker do FCA
  vigente vem do sufixo (`regras.classes.SUFIXO_POR_ESPECIE`: 3 ON; 4 a 8 PN), não do `Valor_Mobiliario`
  do FCA, que tem erros (a Magalu registra MGLU3 como preferencial). PN = o ticker preferencial mais negociado
  no último pregão (a composição do capital não separa PNA/PNB). Units (11) não entram (já são ON + PN).
- **ROIC** = EBIT TTM × (1 − `ALIQUOTA_IR_CSLL`) / (patrimônio líquido + dívida líquida).
- **DY 12 meses** = Σ proventos em dinheiro por ação do ISIN do ticker com data-ex em (D − 365 dias, D],
  liberados até D, ÷ fechamento de D.
"""

from __future__ import annotations

import re
from decimal import Decimal

from mercado.regras.classes import SUFIXO_POR_ESPECIE
from mercado.tabelas.schemas import QUALIDADES

CONTA_RECEITA = "3.01"
CONTA_RESULTADO_BRUTO = "3.03"
CONTA_EBIT = "3.05"
CONTA_DEPRECIACAO = "7.04.01"  # DVA: "Depreciação, Amortização e Exaustão" (valor negativo)
CONTAS_DIVIDA = ("2.01.04", "2.02.01")
CONTAS_CAIXA = ("1.01.01", "1.01.02")

# Padrões ILIKE (DuckDB) sobre `ds_conta`.
PADRAO_EBIT = "Resultado Antes do Resultado Financeiro%"
PADRAO_PATRIMONIO = "Patrim_nio L_quido%"  # `_` aceita a letra com ou sem acento
PADRAO_NAO_CONTROLADORES = "%N_o Controladores%"
PADRAO_LUCRO = "Lucro%Per_odo%"
PADRAO_LUCRO_ANTES = "%antes%"
PADRAO_CONTROLADORA = "%Controladora%"
CONTA_LUCRO_NIVEL = r"3\.\d\d"  # contas de 2º nível da DRE (regexp_full_match)

# IR (25%) + CSLL (9%) nominais das companhias não financeiras.
ALIQUOTA_IR_CSLL = Decimal("0.34")

JANELA_DY_DIAS = 365

# Valor em reais = vl_conta × multiplicador da escala.
MULTIPLICADOR_ESCALA = {"UNIDADE": 1, "MIL": 1000}  # uma entrada por `tabelas.schemas.ESCALAS_CVM`

# FCA `Valor_Mobiliario` dos valores mobiliários que entram em `empresas` (ações e units).
VALORES_MOBILIARIOS_ACOES = ("Ações Ordinárias", "Ações Preferenciais", "Units")

# Sufixos de ticker de cada classe do valor de mercado (a unit, 11, fica de fora).
SUFIXOS_ON = (SUFIXO_POR_ESPECIE["ON"],)
SUFIXOS_PN = tuple(sufixo for especie, sufixo in SUFIXO_POR_ESPECIE.items() if especie.startswith("PN"))


def parametros_indicadores() -> dict[str, object]:
    """Os parâmetros nomeados que `indicadores.sql` espera (além de `$d`, `$tickers` e dos de proventos)."""
    return {
        "conta_receita": CONTA_RECEITA,
        "conta_resultado_bruto": CONTA_RESULTADO_BRUTO,
        "conta_ebit": CONTA_EBIT,
        "conta_depreciacao": CONTA_DEPRECIACAO,
        "contas_divida": list(CONTAS_DIVIDA),
        "contas_caixa": list(CONTAS_CAIXA),
        "padrao_ebit": PADRAO_EBIT,
        "padrao_patrimonio": PADRAO_PATRIMONIO,
        "padrao_nao_controladores": PADRAO_NAO_CONTROLADORES,
        "padrao_lucro": PADRAO_LUCRO,
        "padrao_lucro_antes": PADRAO_LUCRO_ANTES,
        "padrao_controladora": PADRAO_CONTROLADORA,
        "conta_lucro_nivel": CONTA_LUCRO_NIVEL,
        "aliquota_ir_csll": float(ALIQUOTA_IR_CSLL),
        "janela_dy_dias": JANELA_DY_DIAS,
        "escalas": list(MULTIPLICADOR_ESCALA),
        "multiplicadores": list(MULTIPLICADOR_ESCALA.values()),
        "qualidades": list(QUALIDADES),
        "sufixos_on": list(SUFIXOS_ON),
        "sufixos_pn": list(SUFIXOS_PN),
        "vms_acoes": list(VALORES_MOBILIARIOS_ACOES),
    }


def regex_de_padrao(padrao: str) -> str:
    """O padrão ILIKE como expressão regular (polars `str.contains`), sem diferenciar maiúsculas:
    `%` = qualquer sequência, `_` = um caractere; o resto é literal."""
    partes = []
    for caractere in padrao:
        partes.append(".*" if caractere == "%" else "." if caractere == "_" else re.escape(caractere))
    return "(?is)^" + "".join(partes) + "$"
