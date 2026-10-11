from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import get_args

import pytest

from mercado.regras.custos import TabelaCustos, TipoCusto, VigenciaCustos, carregar_custos, custo
from mercado.regras.vigencia import TabelaVigencias

YAML_BASE = """\
vigencias:
  - inicio: 2010-01-01
    fim: 2013-03-31
    fonte: "teste"
    taxas_pct:
      vista: {pct: "0.0345", confianca: "?"}
      leilao: {pct: "0.0345", confianca: "?"}
      vista_day_trade: {pct: "0.025", confianca: "?"}
      opcao: {pct: "0.134", confianca: "?"}
      opcao_day_trade: {pct: "0.045", confianca: "?"}
  - inicio: 2013-04-01
    fim: null
    fonte: "teste"
    taxas_pct:
      vista: {pct: "0.0325", confianca: "V"}
      leilao: {pct: "0.0345", confianca: "V"}
      vista_day_trade: {pct: "0.025", confianca: "V"}
      opcao: {pct: "0.134", confianca: "V"}
      opcao_day_trade: {pct: "0.045", confianca: "V"}
"""


def escrever(tmp_path: Path, texto: str) -> Path:
    arquivo = tmp_path / "custos.yaml"
    arquivo.write_text(texto, encoding="utf-8")
    return arquivo


@pytest.fixture
def tabela_teste(tmp_path: Path) -> TabelaVigencias[VigenciaCustos]:
    return carregar_custos(escrever(tmp_path, YAML_BASE))


def test_fronteira_de_vigencia_usa_tabelas_diferentes(tabela_teste: TabelaVigencias[VigenciaCustos]) -> None:
    assert custo(date(2013, 3, 31), "vista", Decimal("10000"), tabela=TabelaCustos(tabela_teste)) == Decimal("3.45")
    assert custo(date(2013, 4, 1), "vista", Decimal("10000"), tabela=TabelaCustos(tabela_teste)) == Decimal("3.25")


CUSTO_POR_TIPO: list[tuple[TipoCusto, Decimal]] = [
    ("vista", Decimal("3.25")),
    ("leilao", Decimal("3.45")),
    ("vista_day_trade", Decimal("2.50")),
    ("opcao", Decimal("13.40")),
    ("opcao_day_trade", Decimal("4.50")),
    ("exercicio", Decimal("3.25")),  # exercício usa a taxa à vista comum (sobre strike × quantidade)
]


@pytest.mark.parametrize(("tipo", "esperado"), CUSTO_POR_TIPO)
def test_cada_tipo(tabela_teste: TabelaVigencias[VigenciaCustos], tipo: TipoCusto, esperado: Decimal) -> None:
    assert custo(date(2020, 6, 1), tipo, Decimal("10000"), tabela=TabelaCustos(tabela_teste)) == esperado


def test_cada_tipo_cobre_todos_os_tipos_de_custo() -> None:
    assert sorted(tipo for tipo, _ in CUSTO_POR_TIPO) == sorted(get_args(TipoCusto))


def test_arredonda_ao_centavo_meio_para_cima(tabela_teste: TabelaVigencias[VigenciaCustos]) -> None:
    # 1.000 × 0,0325% = 0,325 → 0,33; 100 × 0,0325% = 0,0325 → 0,03
    assert custo(date(2020, 6, 1), "vista", Decimal("1000"), tabela=TabelaCustos(tabela_teste)) == Decimal("0.33")
    assert custo(date(2020, 6, 1), "vista", Decimal("100"), tabela=TabelaCustos(tabela_teste)) == Decimal("0.03")
    assert custo(date(2020, 6, 1), "vista", 0, tabela=TabelaCustos(tabela_teste)) == Decimal("0.00")


def test_aceita_inteiro_e_recusa_float_e_negativo(tabela_teste: TabelaVigencias[VigenciaCustos]) -> None:
    assert custo(date(2020, 6, 1), "vista", 10000, tabela=TabelaCustos(tabela_teste)) == Decimal("3.25")
    with pytest.raises(TypeError):
        custo(date(2020, 6, 1), "vista", 10000.0, tabela=TabelaCustos(tabela_teste))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="negativo"):
        custo(date(2020, 6, 1), "vista", Decimal("-1"), tabela=TabelaCustos(tabela_teste))


def test_tipo_desconhecido(tabela_teste: TabelaVigencias[VigenciaCustos]) -> None:
    with pytest.raises(KeyError, match="corretagem"):
        custo(date(2020, 6, 1), "corretagem", Decimal("1"), tabela=TabelaCustos(tabela_teste))  # type: ignore[arg-type]


def test_data_antes_da_cobertura(tabela_teste: TabelaVigencias[VigenciaCustos]) -> None:
    with pytest.raises(LookupError, match="2009-12-31"):
        custo(date(2009, 12, 31), "vista", Decimal("1"), tabela=TabelaCustos(tabela_teste))


def test_taxa_expoe_confianca_e_fonte(tabela_teste: TabelaVigencias[VigenciaCustos]) -> None:
    antiga = tabela_teste.em(date(2012, 1, 1))
    assert antiga.taxas["vista"].confianca == "?"
    assert antiga.fonte == "teste"
    atual = tabela_teste.em(date(2026, 1, 1))
    assert atual.taxas["vista"].confianca == "V"
    assert atual.taxa("exercicio") == Decimal("0.000325")


def test_sobreposicao_e_rejeitada(tmp_path: Path) -> None:
    texto = YAML_BASE.replace("inicio: 2013-04-01", "inicio: 2013-03-15")
    with pytest.raises(ValueError, match="sobrep"):
        carregar_custos(escrever(tmp_path, texto))


def test_lacuna_e_rejeitada(tmp_path: Path) -> None:
    texto = YAML_BASE.replace("inicio: 2013-04-01", "inicio: 2013-04-02")
    with pytest.raises(ValueError, match="lacuna"):
        carregar_custos(escrever(tmp_path, texto))


def test_cobertura_precisa_comecar_em_2010(tmp_path: Path) -> None:
    texto = YAML_BASE.replace("inicio: 2010-01-01", "inicio: 2012-01-01")
    with pytest.raises(ValueError, match="2010-01-01"):
        carregar_custos(escrever(tmp_path, texto))


def test_ultima_vigencia_precisa_ser_aberta(tmp_path: Path) -> None:
    texto = YAML_BASE.replace("fim: null", "fim: 2025-12-31")
    with pytest.raises(ValueError, match="aberta"):
        carregar_custos(escrever(tmp_path, texto))


def test_fim_antes_do_inicio(tmp_path: Path) -> None:
    texto = YAML_BASE.replace("fim: 2013-03-31", "fim: 2009-03-31")
    with pytest.raises(ValueError, match="antes do início"):
        carregar_custos(escrever(tmp_path, texto))


def test_fora_de_ordem_e_rejeitada(tmp_path: Path) -> None:
    primeira, segunda = YAML_BASE.split("  - inicio: 2013-04-01")
    cabecalho, bloco1 = primeira.split("  - inicio: 2010-01-01")
    texto = cabecalho + "  - inicio: 2013-04-01" + segunda + "  - inicio: 2010-01-01" + bloco1
    with pytest.raises(ValueError, match="ordem"):
        carregar_custos(escrever(tmp_path, texto))


def test_taxa_faltando_ou_extra_e_rejeitada(tmp_path: Path) -> None:
    sem_opcao = YAML_BASE.replace('      opcao: {pct: "0.134", confianca: "V"}\n', "")
    with pytest.raises(ValueError, match="opcao"):
        carregar_custos(escrever(tmp_path, sem_opcao))
    extra = YAML_BASE.replace("taxas_pct:\n", 'taxas_pct:\n      corretagem: {pct: "0", confianca: "V"}\n', 1)
    with pytest.raises(ValueError, match="corretagem"):
        carregar_custos(escrever(tmp_path, extra))


def test_taxa_como_numero_yaml_e_rejeitada(tmp_path: Path) -> None:
    # Float do YAML perderia exatidão (0.0345 não é representável); exigir texto.
    texto = YAML_BASE.replace('vista: {pct: "0.0325"', "vista: {pct: 0.0325", 1)
    with pytest.raises(ValueError, match="texto"):
        carregar_custos(escrever(tmp_path, texto))


def test_confianca_invalida_e_taxa_negativa(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="confianca"):
        carregar_custos(escrever(tmp_path, YAML_BASE.replace('confianca: "V"', 'confianca: "X"', 1)))
    with pytest.raises(ValueError, match="pct"):
        carregar_custos(escrever(tmp_path, YAML_BASE.replace('pct: "0.134"', 'pct: "-0.134"', 1)))


def test_yaml_invalido(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="YAML inválido"):
        carregar_custos(escrever(tmp_path, "vigencias: [\n"))


@pytest.mark.parametrize("modo", ["python", "json"])
def test_dump_e_carga_devolvem_as_mesmas_taxas(tabela_teste: TabelaVigencias[VigenciaCustos], modo: str) -> None:
    padrao = carregar_custos().vigencias
    for vigencia in (*tabela_teste.vigencias, *padrao):
        assert VigenciaCustos.model_validate(vigencia.model_dump(mode=modo)) == vigencia
    assert tabela_teste.vigencias[1].model_dump()["taxas_pct"]["vista"]["pct"] == "0.0325"
