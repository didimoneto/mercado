"""Opções no Snapshot completo, na base sintética com a cadeia ampla (`base_sintetica.com_cadeia_ampla`): a cadeia
filtrada de `opcoes/PETR4.md` tem exatamente as séries esperadas, nenhuma série lançada depois de D aparece, o resumo
menciona a IV ATM e o próximo vencimento, os proventos até o vencimento passam no scanner e o objeto sem séries
líquidas tem o arquivo com a explicação."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import base_sintetica as s
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.config import Config
from mercado.pit.base_em import BaseEm
from mercado.snapshot import formato as f
from mercado.snapshot import gerar as g
from mercado.snapshot import secoes
from mercado.snapshot.conhecidas import datas_conhecidas_em_d
from mercado.snapshot.conta import ContaView
from mercado.snapshot.vazamento import DatasFuturas, escanear

D = s.D_CADEIA
DEPOIS = b.PREGOES[b.PREGOES.index(D) + 1]
ESPERADAS = {
    "2012-03-19": ["PETRC21", "PETRC22", "PETRO19", "PETRO20", "PETRO23"],
    "2012-04-16": ["PETRD20", "PETRD22", "PETRD24", "PETRP20", "PETRP21", "PETRP22"],
    "2012-06-18": ["PETRF22", "PETRR22"],
}


@pytest.fixture(scope="module")
def cfg_cadeia(tmp_path_factory: pytest.TempPathFactory) -> Config:
    return s.gravar(tmp_path_factory.mktemp("cadeia"), s.com_cadeia_ampla(s.quadros()))


def _gerar(cfg: Config, d: date, destino: Path) -> Path:
    with BaseEm(d, cfg=cfg) as base:
        g.gerar_snapshot(d, base, ContaView.vazia(d, cfg_backtest_padrao()), "1", destino)
        conhecidas = datas_conhecidas_em_d(base, d)
    assert escanear(destino, d, canarios=s.CANARIOS, datas=DatasFuturas(tuple(conhecidas))) == []
    return destino


def _series_por_vencimento(texto: str) -> dict[str, list[str]]:
    saida: dict[str, list[str]] = {}
    for bloco in texto.split("## Vencimento ")[1:]:
        linhas = [x for x in bloco.splitlines() if x.startswith("| ") and not x.startswith(("| Série", "| …"))]
        saida[bloco[:10]] = sorted(x.split(" | ")[0].strip("| ") for x in linhas)
    return saida


def test_cadeia_filtrada_tem_exatamente_as_series_esperadas(cfg_cadeia: Config, tmp_path: Path):
    snap = _gerar(cfg_cadeia, D, tmp_path / "snap")
    texto = (snap / "opcoes" / "PETR4.md").read_text(encoding="utf-8")
    assert _series_por_vencimento(texto) == ESPERADAS
    assert "| 2012-04-16 | 29 | 46 | não | 6 | 22.00 | 30.0% | 3.1 |" in texto  # estrutura a termo com skew
    assert "## Vencimento 2012-06-18 · 74 pregões (109 dias corridos) · trimestral" in texto
    assert "percentil 88 nos últimos 252 pregões, D incluído (41 com IV de referência)" in texto
    assert f.tokens_aprox(texto) <= g.ORCAMENTO_DETALHE


def test_serie_lancada_depois_de_d_nao_aparece(cfg_cadeia: Config, tmp_path: Path):
    em_d = (_gerar(cfg_cadeia, D, tmp_path / "d") / "opcoes" / "PETR4.md").read_text(encoding="utf-8")
    assert "PETRD21" not in em_d
    depois = (_gerar(cfg_cadeia, DEPOIS, tmp_path / "depois") / "opcoes" / "PETR4.md").read_text(encoding="utf-8")
    assert "PETRD21" in _series_por_vencimento(depois)["2012-04-16"]


def test_resumo_menciona_iv_atm_e_proximo_vencimento(cfg_cadeia: Config, tmp_path: Path):
    resumo = (_gerar(cfg_cadeia, D, tmp_path / "snap") / "resumo.md").read_text(encoding="utf-8")
    opcoes = resumo.split(secoes.OPCOES)[1].split("\n## ")[0]
    assert "| PETR4 | 2012-03-19 | 12 | 34.0% | 34.0% | 88 | n/d |" in opcoes
    assert "`opcoes/<OBJETO>.md`" in opcoes


def test_proventos_ate_o_vencimento_aparecem_e_passam_no_scanner(tmp_path: Path):
    def provento(data_com: date, data_ex: date, valor: str) -> dict:
        return {
            "emissor": "PETR", "ticker": "PETR4", "isin": b.ISIN["PETR4"], "tipo": "dividendo",
            "data_aprovacao": b.PREGOES[30], "data_com": data_com, "data_ex": data_ex, "valor": Decimal(valor),
            "parcela": 1, "liberado_apos_data_com": False, "publicado_em": b.PREGOES[30], "liberado_em": b.PREGOES[31],
            "qualidade": "original", "fonte": "sintetica", "carga_id": "sintetica",
        }  # fmt: skip

    tabelas = s.acrescentar(
        s.com_cadeia_ampla(s.quadros()),
        "proventos",
        [provento(date(2012, 3, 9), date(2012, 3, 12), "0.30"), provento(date(2012, 6, 29), date(2012, 7, 2), "0.50")],
    )
    snap = _gerar(s.gravar(tmp_path / "base", tabelas), D, tmp_path / "snap")  # o scanner passa dentro
    texto = (snap / "opcoes" / "PETR4.md").read_text(encoding="utf-8")
    secao = texto.split(secoes.DIVIDENDOS_OPCOES)[1].split("\n## ")[0]
    assert "| dividendo | 2012-03-09 | 2012-03-12 | 0.3000 |" in secao
    assert "2012-07-02" not in texto  # data-ex depois do último vencimento mostrado (junho)


def test_objeto_sem_series_liquidas_tem_o_arquivo_com_a_explicacao(tmp_path: Path):
    d = b.PREGOES[-1]  # 2012-03-27: as séries de março venceram há 6 pregões e a base canônica não tem outras
    snap = _gerar(s.gravar(tmp_path / "base"), d, tmp_path / "snap")
    texto = (snap / "opcoes" / "PETR4.md").read_text(encoding="utf-8")
    assert "Sem séries líquidas: nenhuma série sobre PETR4" in texto and "## Vencimento" not in texto
    resumo = (snap / "resumo.md").read_text(encoding="utf-8")
    assert "| PETR4 | sem séries líquidas |" in resumo


def test_serie_canario_passaria_no_filtro_se_vazasse(tmp_path: Path):
    """Controle do teste de canários: com só os canários de opções (o resto da base limpa, para o fechamento do objeto
    ser o real), `CNRYD22` entra na cadeia filtrada de quem lê depois de D e o scanner a aponta. Então a igualdade
    byte a byte do Snapshot de D com e sem canários cobre de fato o filtro da cadeia."""
    limpa = s.com_cadeia_ampla(s.quadros())
    canarios = s.com_canarios(limpa, D)
    tabelas = {**limpa, "opcoes": canarios["opcoes"], "opcoes_gregas": canarios["opcoes_gregas"]}
    cfg = s.gravar(tmp_path / "base", tabelas)
    with BaseEm(DEPOIS, cfg=cfg) as base:
        g.gerar_snapshot(DEPOIS, base, ContaView.vazia(DEPOIS, cfg_backtest_padrao()), "1", tmp_path / "snap")
    texto = (tmp_path / "snap" / "opcoes" / "PETR4.md").read_text(encoding="utf-8")
    assert s.CANARIO_SERIE in _series_por_vencimento(texto)["2012-04-16"]
    apontados = {(o.arquivo, o.trecho) for o in escanear(tmp_path / "snap", DEPOIS, canarios=s.CANARIOS)}
    assert ("opcoes/PETR4.md", s.CANARIO_SERIE) in apontados
