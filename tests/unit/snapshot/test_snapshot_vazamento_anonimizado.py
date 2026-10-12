"""Scanner do modo anonimizado (`snapshot.vazamento`, regras `data_absoluta`, `ticker_real` e `nome_real`): cada regra
com casos positivos e negativos, inclusive que os códigos do anonimizado nunca disparam."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from mercado.snapshot.vazamento import (
    SEM_DATAS,
    TICKER_FORMATO,
    ProibidosAnonimizado,
    datas_absolutas_no_texto,
    escanear,
    escanear_texto,
)

D = date(2012, 3, 1)
PROIBIDOS = ProibidosAnonimizado(
    tickers=frozenset({"PETR4", "VALE3", "PETRC22"}),
    nomes=frozenset({"PETROLEO BRASILEIRO S.A. PETROBRAS", "VALE S.A."}),
)


def _regras(texto: str, proibidos: ProibidosAnonimizado = PROIBIDOS, arquivo: str = "") -> list[tuple[str, str]]:
    return [(o.regra, o.trecho) for o in escanear_texto(texto, D, datas=proibidos, arquivo=arquivo)]


@pytest.mark.parametrize(
    "texto",
    [
        "fechou em 2012-02-28",  # anterior a D: no anonimizado também é vazamento
        "pagamento em 15/07/2031",
        "desde março de 2011",
        "IPCA até 2012-01",
        "referência 01/2012",
        "Resultado do 4T11",
        "balanço do 1T2012",
        "o ano de 2012 foi bom",
        "em 1999 (crise)",
    ],
)
def test_toda_data_absoluta_e_vazamento(texto: str) -> None:
    regras = _regras(texto)
    assert regras and all(r == "data_absoluta" for r, _ in regras), regras


@pytest.mark.parametrize(
    "texto",
    [
        "P-12, P0 e P+3; M-2; ano D+1",
        "P-2012 pregões antes",  # rótulo relativo, mesmo com número grande
        "preço 2012.50 e volume 2011,3 e 2012% e 2012/13",  # números colados a ponto, vírgula, % e barra
        "2012-13-45 não é data e 13/2012 não é mês",
        "| Neg. 5p | Séries |\n|---|---|\n| 2012 | 100 |",  # contagem pelo cabeçalho: não dá para distinguir de um ano
        "| Campo | Valor |\n|---|---|\n| Dias em aberto (pregões) | 2004 |",  # linha de contagem de "Campo | Valor"
        "faixa 3000 e 1899 e 2100",
        "A07, O07-1a2b3c4d e T-deadbeef",
    ],
)
def test_o_que_nao_e_data_absoluta(texto: str) -> None:
    assert [r for r, _ in _regras(texto) if r == "data_absoluta"] == []


def test_ano_dentro_de_celula_com_texto_e_vazamento() -> None:
    assert _regras("| Coleta 2012 | 5.4 |") == [("data_absoluta", "2012")]
    assert datas_absolutas_no_texto("| 2012 |") == [(2, 6)]  # sem o contexto do scanner (a limpeza), troca todos


@pytest.mark.parametrize(
    "texto",
    [
        "| 2012 | 100 |",  # tabela sem cabeçalho conhecido: a 1ª linha é o cabeçalho, a célula não é contagem
        "| Ano | Valor |\n|---|---|\n| 2012 | 5.4 |",  # coluna que não é de contagem
        "| Campo | Valor |\n|---|---|\n| Aberta em | 2012 |",  # linha de "Campo | Valor" que não é contagem
        "| Séries |\n|---|\n| 2012 |\n\n| Ano |\n|---|\n| 2012 |",  # o cabeçalho vale só até o fim da tabela
    ],
)
def test_ano_cru_em_celula_que_nao_e_contagem_e_vazamento(texto: str) -> None:
    """O ponto cego da isenção é só o das colunas de contagem conhecidas (`COLUNAS_INTEIRAS`/`ROTULOS_INTEIROS`)."""
    assert ("data_absoluta", "2012") in _regras(texto)


def test_numero_de_campo_json_so_e_isento_no_manifesto() -> None:
    assert _regras('  "tokens_aprox": 2004', arquivo="manifesto.json") == []
    assert _regras('  "tokens_aprox": 2004', arquivo="dados.json") == [("data_absoluta", "2004")]
    assert _regras('  "ano": "2004"', arquivo="manifesto.json") == [("data_absoluta", "2004")]


def test_tickers_reais_e_formato_de_ticker() -> None:
    assert _regras("PETR4 e petr4 subiram") == [("ticker_real", "PETR4"), ("ticker_real", "petr4")]
    assert _regras("a série PETRC22 e a ITUB4") == [("ticker_real", "PETRC22"), ("ticker_real", "ITUB4")]
    assert _regras("BOVA11, PETRD22W e CNRYD22") == [
        ("ticker_real", "BOVA11"),
        ("ticker_real", "PETRD22W"),
        ("ticker_real", "CNRYD22"),
    ]


@pytest.mark.parametrize(
    "texto",
    ["A07 e A107", "O07-1a2b3c4d", "T-0badc0de", "IPCA+ 2035", "MM200, RSI 14, ATR 14", "IBOV", "Skew 25Δ"],
)
def test_codigos_e_siglas_nao_sao_tickers(texto: str) -> None:
    assert [r for r, _ in _regras(texto) if r == "ticker_real"] == []
    assert not TICKER_FORMATO.search(texto)


def test_nomes_reais_frase_inteira_sem_diferenciar_maiusculas() -> None:
    assert _regras("a Vale S.A. anunciou") == [("nome_real", "Vale S.A.")]
    assert _regras("Petroleo Brasileiro S.A. Petrobras") == [("nome_real", "Petroleo Brasileiro S.A. Petrobras")]
    assert _regras("vale a pena; petróleo") == []  # palavra comum, não a denominação


def test_sem_datas_na_copia_do_vault() -> None:
    sem_datas = ProibidosAnonimizado(PROIBIDOS.tickers, PROIBIDOS.nomes, datas=SEM_DATAS)
    assert _regras("vigência desde 2016-01-01, fonte consultada em 2026-10-01", sem_datas) == []
    assert _regras("exemplo: PETR4", sem_datas) == [("ticker_real", "PETR4")]


def test_nomeado_continua_igual() -> None:
    """Com a regra de datas padrão (`DatasFuturas`), as do nomeado: data anterior a D e tickers reais não são
    vazamento."""
    assert escanear_texto("PETR4 fechou em 2012-02-28 (Resultado do 4T11)", D) == []
    assert [o.regra for o in escanear_texto("vence em 2012-03-19", D)] == ["data_futura"]


def test_pasta_inteira_inclusive_caminhos(tmp_path: Path) -> None:
    (tmp_path / "ativos").mkdir()
    (tmp_path / "ativos" / "PETR4.md").write_text("# PETR4\n", encoding="utf-8")
    (tmp_path / "resumo.md").write_text("ok: A01 em P0\n", encoding="utf-8")
    ocorrencias = escanear(tmp_path, D, datas=PROIBIDOS)
    assert [(o.arquivo, o.linha, o.regra) for o in ocorrencias] == [
        ("ativos/PETR4.md", 0, "ticker_real"),
        ("ativos/PETR4.md", 1, "ticker_real"),
    ]
