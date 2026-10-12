"""Scanner de vazamento (`snapshot.vazamento`): cada regra com casos positivos e negativos."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from mercado.snapshot.vazamento import (
    DataFutura,
    DatasFuturas,
    Local,
    Ocorrencia,
    datas_no_texto,
    escanear,
    escanear_texto,
)

D = date(2015, 6, 15)


def _permitida(data: date, *locais: Local, so_mes: bool = False) -> DataFutura:
    return DataFutura(data=data, origem="teste", locais=locais or (Local(arquivo=""),), so_mes=so_mes)


def _regras(texto: str, **kw) -> list[tuple[str, str]]:
    return [(o.regra, o.trecho) for o in escanear_texto(texto, D, **kw)]


def test_datas_nos_tres_formatos():
    achadas = datas_no_texto("em 2015-06-16, 16/06/2015 e julho de 2015; antes: 2015-06-15 e maio de 2015")
    assert [(a.data, a.so_mes) for a in achadas] == [
        (date(2015, 6, 16), False),
        (date(2015, 6, 16), False),
        (date(2015, 7, 1), True),
        (date(2015, 6, 15), False),
        (date(2015, 5, 1), True),
    ]


def test_data_posterior_a_d_e_vazamento():
    assert _regras("resultado de 2015-06-16") == [("data_futura", "2015-06-16")]
    assert _regras("pago em 01/07/2015") == [("data_futura", "01/07/2015")]
    assert _regras("Em Julho de 2015 a Selic") == [("data_futura", "Julho de 2015")]
    assert _regras("em março de 2016") == [("data_futura", "março de 2016")]
    assert _regras("em marco de 2016") == [("data_futura", "marco de 2016")]


def test_datas_ate_d_nao_sao_vazamento():
    assert _regras("D = 2015-06-15; antes 14/06/2015; junho de 2015; maio de 2015; 1999-12-31") == []


def test_numeros_que_nao_sao_datas():
    assert _regras("2015-13-45, 32/01/2020, 12015-06-16, 2015-06-160, ticker PETR4, 1.2345, 2016") == []
    assert _regras("fevereiro de 20160") == []


def test_datas_permitidas_e_mes_permitido():
    permitidas = DatasFuturas((_permitida(date(2015, 7, 20)), _permitida(date(2015, 9, 1), so_mes=True)))
    assert _regras("vencimento 2015-07-20 e 20/07/2015", datas=permitidas) == []
    assert _regras("AGO em setembro de 2015", datas=permitidas) == []
    # outra data futura no mesmo mês continua sendo vazamento
    assert _regras("fato de 2015-07-21", datas=permitidas) == [("data_futura", "2015-07-21")]
    # o mês por extenso só passa se foi citado assim: uma data permitida no mês não libera o mês
    assert _regras("vencimento em julho de 2015", datas=permitidas) == [("data_futura", "julho de 2015")]
    assert _regras("agosto de 2015", datas=permitidas) == [("data_futura", "agosto de 2015")]
    # e o mês por extenso permitido não libera o dia 1 dele
    assert _regras("em 2015-09-01 e 01/09/2015", datas=permitidas) == [
        ("data_futura", "2015-09-01"),
        ("data_futura", "01/09/2015"),
    ]


def test_data_permitida_so_no_arquivo_e_na_secao_dela():
    provento = _permitida(
        date(2015, 7, 20), Local(arquivo="ativos/PETR4.md", secao="## Proventos"), Local(arquivo="opcoes/PETR4.md")
    )
    texto = "# PETR4\n\n## Proventos (12 meses)\n| jcp | 2015-07-20 |\n### sub\n2015-07-20\n## Histórico\n2015-07-20\n"
    kw = {"datas": DatasFuturas((provento,))}
    assert [o.linha for o in escanear_texto(texto, D, arquivo="ativos/PETR4.md", **kw)] == [8]  # só no Histórico
    assert [o.linha for o in escanear_texto(texto, D, arquivo="ativos/VALE3.md", **kw)] == [4, 6, 8]  # outro ticker
    assert escanear_texto("## Cadeia\n| 2015-07-20 |", D, arquivo="opcoes/PETR4.md", **kw) == []  # local sem seção


def test_nota_oculta_como_palavra_inteira():
    ocultas = ["caso-joesley-day", "Crise de 2008"]
    assert _regras("veja caso-joesley-day e a CRISE DE 2008.", notas_ocultas=ocultas) == [
        ("nota_oculta", "caso-joesley-day"),
        ("nota_oculta", "CRISE DE 2008"),
    ]
    assert _regras("caso-joesley-day-2 não é a nota; precrise de 2008x também não", notas_ocultas=ocultas) == []


def test_canarios_literais_sem_diferenciar_maiusculas():
    marcas = ["CNRY3", "987654", "CANARIO"]
    assert _regras("preço 987654.32 de cnry3 (Canario)", canarios=marcas) == [
        ("canario", "987654"),
        ("canario", "cnry3"),
        ("canario", "Canario"),
    ]
    assert _regras("preço 98765.43 de PETR4", canarios=marcas) == []


def test_escanear_pasta_inclui_caminho_manifesto_e_linhas(tmp_path: Path):
    (tmp_path / "ativos").mkdir()
    (tmp_path / "resumo.md").write_text("# Snapshot\n\nlinha limpa\nresultado em 2015-08-01\n", encoding="utf-8")
    (tmp_path / "ativos" / "CNRY3.md").write_text("limpo\n", encoding="utf-8")
    (tmp_path / "manifesto.json").write_text('{"d": "2015-06-15", "x": "2016-01-01"}\n', encoding="utf-8")
    (tmp_path / "binario.bin").write_bytes(b"\xff\xfe2016-01-01")
    (tmp_path / "opcoes").mkdir()
    (tmp_path / "opcoes" / "PETR4.md").write_text("vencimento 2016-01-01\n", encoding="utf-8")
    permitida = _permitida(date(2016, 1, 1), Local(arquivo="opcoes/PETR4.md"))
    ocorrencias = escanear(tmp_path, D, canarios=["CNRY3"], datas=DatasFuturas((permitida,)))
    # a data permitida no opcoes/PETR4.md continua vazamento no manifesto (sem exceção para ele); o binário conta
    # só pelo caminho
    assert ocorrencias == [
        Ocorrencia("ativos/CNRY3.md", 0, "canario", "CNRY3"),
        Ocorrencia("manifesto.json", 1, "data_futura", "2016-01-01"),
        Ocorrencia("resumo.md", 4, "data_futura", "2015-08-01"),
    ]


def test_pasta_limpa_nao_tem_ocorrencias(tmp_path: Path):
    (tmp_path / "resumo.md").write_text("D = 2015-06-15\n", encoding="utf-8")
    assert escanear(tmp_path, D, notas_ocultas=["caso-x"], canarios=["CNRY3"]) == []
