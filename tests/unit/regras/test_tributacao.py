from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from mercado.regras.tributacao import ClasseIR, RegrasIR, carregar_tributacao, regras_ir
from mercado.regras.vigencia import TabelaVigencias

YAML_BASE = """\
vigencias:
  - inicio: 2010-01-01
    fim: 2025-12-31
    fonte: "teste"
    confianca: "V"
    aliquota_pct: {comum: "15", day_trade: "20"}
    isencao:
      limite_vendas_mes: "20000.00"
      classes: [acao]
      vale_em_day_trade: false
      vale_na_venda_por_exercicio: false
    irrf:
      aliquota_pct: {comum: "0.005", day_trade: "1"}
      dispensa_ate: "1.00"
      incide_no_exercicio: false
    jcp_pct: "15"
    compensacao: {comum: [comum], day_trade: [day_trade]}
  - inicio: 2026-01-01
    fim: null
    fonte: "teste LC 224/2025"
    confianca: "V"
    aliquota_pct: {comum: "15", day_trade: "20"}
    isencao:
      limite_vendas_mes: "20000.00"
      classes: [acao]
      vale_em_day_trade: false
      vale_na_venda_por_exercicio: false
    irrf:
      aliquota_pct: {comum: "0.005", day_trade: "1"}
      dispensa_ate: "1.00"
      incide_no_exercicio: false
    jcp_pct: "17.5"
    compensacao: {comum: [comum], day_trade: [day_trade]}
"""


def escrever(tmp_path: Path, texto: str) -> Path:
    arquivo = tmp_path / "tributacao.yaml"
    arquivo.write_text(texto, encoding="utf-8")
    return arquivo


@pytest.fixture
def tabela(tmp_path: Path) -> TabelaVigencias[RegrasIR]:
    return carregar_tributacao(escrever(tmp_path, YAML_BASE))


def test_jcp_15_ate_2025_e_17_5_desde_2026(tabela: TabelaVigencias[RegrasIR]) -> None:
    assert regras_ir(date(2025, 12, 31), tabela=tabela).jcp == Decimal("0.15")
    assert regras_ir(date(2026, 1, 1), tabela=tabela).jcp == Decimal("0.175")
    assert regras_ir(date(2026, 1, 2), tabela=tabela).jcp == Decimal("0.175")


def test_aliquotas_por_categoria_como_fracao(tabela: TabelaVigencias[RegrasIR]) -> None:
    regras = regras_ir(date(2015, 5, 1), tabela=tabela)
    assert regras.aliquota["comum"] == Decimal("0.15")
    assert regras.aliquota["day_trade"] == Decimal("0.20")


def test_irrf_e_dispensa(tabela: TabelaVigencias[RegrasIR]) -> None:
    irrf = regras_ir(date(2015, 5, 1), tabela=tabela).irrf
    assert irrf.aliquota["comum"] == Decimal("0.00005")
    assert irrf.aliquota["day_trade"] == Decimal("0.01")
    assert irrf.dispensa_ate == Decimal("1.00")
    assert irrf.incide_no_exercicio is False


def test_limite_de_isencao(tabela: TabelaVigencias[RegrasIR]) -> None:
    assert regras_ir(date(2015, 5, 1), tabela=tabela).isencao.limite_vendas_mes == Decimal("20000.00")


@pytest.mark.parametrize(
    ("classe", "day_trade", "por_exercicio", "esperado"),
    [
        ("acao", False, False, True),
        ("etf", False, False, False),
        ("opcao", False, False, False),
        ("bdr", False, False, False),
        ("fii", False, False, False),
        ("acao", True, False, False),
        ("acao", False, True, False),
    ],
)
def test_isencao_por_tipo_de_ativo(
    tabela: TabelaVigencias[RegrasIR], classe: ClasseIR, day_trade: bool, por_exercicio: bool, esperado: bool
) -> None:
    regras = regras_ir(date(2020, 3, 2), tabela=tabela)
    assert regras.isencao_aplica(classe, day_trade=day_trade, venda_por_exercicio=por_exercicio) is esperado


def test_isencao_classe_desconhecida(tabela: TabelaVigencias[RegrasIR]) -> None:
    regras = regras_ir(date(2020, 3, 2), tabela=tabela)
    with pytest.raises(ValueError, match="cripto"):
        regras.isencao_aplica("cripto", day_trade=False, venda_por_exercicio=False)  # type: ignore[arg-type]


def test_compensacao_so_dentro_da_categoria(tabela: TabelaVigencias[RegrasIR]) -> None:
    regras = regras_ir(date(2020, 1, 1), tabela=tabela)
    assert regras.pode_compensar("comum", "comum")
    assert regras.pode_compensar("day_trade", "day_trade")
    assert not regras.pode_compensar("comum", "day_trade")
    assert not regras.pode_compensar("day_trade", "comum")


def test_vigencia_expoe_fonte_e_confianca(tabela: TabelaVigencias[RegrasIR]) -> None:
    regras = regras_ir(date(2026, 3, 1), tabela=tabela)
    assert regras.fonte == "teste LC 224/2025"
    assert regras.confianca == "V"


def test_antes_da_cobertura(tabela: TabelaVigencias[RegrasIR]) -> None:
    with pytest.raises(LookupError):
        regras_ir(date(2009, 1, 1), tabela=tabela)


def test_sobreposicao_e_rejeitada(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="sobrep"):
        carregar_tributacao(escrever(tmp_path, YAML_BASE.replace("inicio: 2026-01-01", "inicio: 2025-06-01")))


def test_lacuna_e_rejeitada(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="lacuna"):
        carregar_tributacao(escrever(tmp_path, YAML_BASE.replace("inicio: 2026-01-01", "inicio: 2026-01-05")))


def test_compensacao_com_categoria_estranha_e_rejeitada(tmp_path: Path) -> None:
    texto = YAML_BASE.replace("compensacao: {comum: [comum], day_trade: [day_trade]}", "compensacao: {comum: [fii]}", 1)
    with pytest.raises(ValueError, match="compensacao"):
        carregar_tributacao(escrever(tmp_path, texto))


def test_compensacao_sem_todas_as_categorias_e_rejeitada(tmp_path: Path) -> None:
    texto = YAML_BASE.replace(
        "compensacao: {comum: [comum], day_trade: [day_trade]}", "compensacao: {comum: [comum]}", 1
    )
    with pytest.raises(ValueError, match="day_trade"):
        carregar_tributacao(escrever(tmp_path, texto))


def test_categoria_que_nao_compensa_consigo_mesma_e_rejeitada(tmp_path: Path) -> None:
    texto = YAML_BASE.replace(
        "compensacao: {comum: [comum], day_trade: [day_trade]}", "compensacao: {comum: [comum], day_trade: []}", 1
    )
    with pytest.raises(ValueError, match="consigo"):
        carregar_tributacao(escrever(tmp_path, texto))


def test_aliquota_sem_categoria_ou_com_categoria_estranha_e_rejeitada(tmp_path: Path) -> None:
    faltando = YAML_BASE.replace('aliquota_pct: {comum: "15", day_trade: "20"}', 'aliquota_pct: {comum: "15"}', 1)
    with pytest.raises(ValueError, match="day_trade"):
        carregar_tributacao(escrever(tmp_path, faltando))
    estranha = YAML_BASE.replace('day_trade: "20"}', 'day_trade: "20", fii: "20"}', 1)
    with pytest.raises(ValueError, match="aliquota_pct"):
        carregar_tributacao(escrever(tmp_path, estranha))


def test_percentual_acima_de_100_e_rejeitado(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="jcp_pct"):
        carregar_tributacao(escrever(tmp_path, YAML_BASE.replace('jcp_pct: "17.5"', 'jcp_pct: "175"', 1)))


def test_classe_de_isencao_invalida_e_rejeitada(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="classes"):
        carregar_tributacao(escrever(tmp_path, YAML_BASE.replace("classes: [acao]", "classes: [acoes]", 1)))


def test_numero_como_float_do_yaml_e_rejeitado(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="texto"):
        carregar_tributacao(escrever(tmp_path, YAML_BASE.replace('jcp_pct: "17.5"', "jcp_pct: 17.5", 1)))


def test_campo_faltando_e_rejeitado(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="jcp_pct"):
        carregar_tributacao(escrever(tmp_path, YAML_BASE.replace('    jcp_pct: "15"\n', "", 1)))


def test_mapas_das_regras_sao_so_leitura() -> None:
    # A tabela padrão fica em @cache: um dict mutável vazaria a alteração para o processo inteiro.
    regras = regras_ir(date(2020, 1, 1))
    with pytest.raises(TypeError):
        regras.aliquota["comum"] = Decimal(1)  # type: ignore[index]
    with pytest.raises(TypeError):
        regras.irrf.aliquota["comum"] = Decimal(1)  # type: ignore[index]
    with pytest.raises(TypeError):
        regras.compensacao["comum"] = frozenset()  # type: ignore[index]
    assert regras_ir(date(2020, 1, 1)).aliquota["comum"] == Decimal("0.15")


def test_dump_volta_em_percentual_sob_as_chaves_do_yaml(tabela: TabelaVigencias[RegrasIR]) -> None:
    dump = regras_ir(date(2020, 1, 1), tabela=tabela).model_dump()
    assert dump["jcp_pct"] == "15"
    assert dump["aliquota_pct"] == {"comum": "15", "day_trade": "20"}
    assert dump["irrf"]["aliquota_pct"] == {"comum": "0.005", "day_trade": "1"}


@pytest.mark.parametrize("modo", ["python", "json"])
def test_dump_e_carga_devolvem_as_mesmas_regras(tabela: TabelaVigencias[RegrasIR], modo: str) -> None:
    for regras in (*tabela.vigencias, *(regras_ir(date(ano, 1, 1)) for ano in (2010, 2026))):
        assert RegrasIR.model_validate(regras.model_dump(mode=modo)) == regras
