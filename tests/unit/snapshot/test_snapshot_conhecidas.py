"""Datas conhecidas em D (`snapshot.conhecidas.datas_conhecidas_em_d`) na base sintética: os locais de cada origem
(proventos só no `ativos/<TICKER>.md` do próprio ticker; Eventos com "mês de aaaa" como `so_mes`) e o scanner
apontando a mesma data fora desses locais."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fixtures import base_sintetica as s
from fixtures import mercado_brinquedo as b

from mercado.config import Config
from mercado.pit.base_em import BaseEm
from mercado.snapshot.conhecidas import datas_conhecidas_em_d
from mercado.snapshot.vazamento import DataFutura, DatasFuturas, Local, escanear_texto

D_JANEIRO = b.PREGOES[10]
"""Entre a liberação (pregão 6) e a data-com (pregão 14) do dividendo e do JCP de BBDC4 do mercado de brinquedo."""
DATA_COM_BBDC4 = b.PREGOES[14]


@pytest.fixture(scope="module")
def cfg_base(tmp_path_factory: pytest.TempPathFactory) -> Config:
    return s.gravar(tmp_path_factory.mktemp("base_sintetica"))


def _conhecidas(cfg: Config, d: date) -> tuple[DataFutura, ...]:
    with BaseEm(d, cfg=cfg) as base:
        return datas_conhecidas_em_d(base, d)


def test_provento_anunciado_so_nos_locais_do_proprio_ticker(cfg_base: Config):
    conhecidas = _conhecidas(cfg_base, D_JANEIRO)
    (data_com,) = [x for x in conhecidas if x.data == DATA_COM_BBDC4 and x.origem == "data-com de provento anunciado"]
    assert data_com.so_mes is False
    assert data_com.locais == (
        Local(arquivo="ativos/BBDC4.md", secao="## Proventos"),
        Local(arquivo="eventos.md", secao="## Proventos"),
        Local(arquivo="opcoes/BBDC4.md", secao="## Dividendos, JCP e rendimentos até os vencimentos"),
        Local(arquivo="resumo.md", secao="## Agenda"),
    )
    assert not any(local.arquivo in ("ativos/VALE3.md", "opcoes/VALE3.md") for x in conhecidas for local in x.locais)


def test_scanner_aponta_a_data_com_no_ativo_de_outro_ticker(cfg_base: Config):
    conhecidas = _conhecidas(cfg_base, D_JANEIRO)
    texto = f"## Proventos (últimos 12 meses e anunciados)\n| dividendo | {DATA_COM_BBDC4.isoformat()} |\n"
    assert escanear_texto(texto, D_JANEIRO, datas=DatasFuturas(tuple(conhecidas)), arquivo="ativos/BBDC4.md") == []
    ocorrencias = escanear_texto(texto, D_JANEIRO, datas=DatasFuturas(tuple(conhecidas)), arquivo="ativos/VALE3.md")
    assert [(o.arquivo, o.linha, o.regra, o.trecho) for o in ocorrencias] == [
        ("ativos/VALE3.md", 2, "data_futura", DATA_COM_BBDC4.isoformat())
    ]


@pytest.mark.parametrize("indice", [10, 30, 45])
def test_nenhuma_data_conhecida_e_permitida_no_manifesto(cfg_base: Config, indice: int):
    """O `manifesto.json` só tem D e o conteúdo: nenhuma origem o lista como local (sem exceção para ele)."""
    conhecidas = _conhecidas(cfg_base, b.PREGOES[indice])
    assert conhecidas  # o teste só vale com datas conhecidas
    assert not any(local.arquivo == "manifesto.json" for x in conhecidas for local in x.locais)


def test_provento_ainda_nao_liberado_nao_e_conhecido(cfg_base: Config):
    antes = b.PREGOES[5]  # aprovado neste pregão, liberado só no seguinte
    assert not any(x.data == DATA_COM_BBDC4 for x in _conhecidas(cfg_base, antes))


def test_mes_por_extenso_em_evento_vira_so_mes(tmp_path: Path):
    entrega = b.PREGOES[9]
    evento = s.evento(
        7001, "PETR4", entrega, b.PREGOES[10], "Assembleia", "AGE", "AGE em abril de 2012; pagamento em 15/02/2012",
        entrega,
    )  # fmt: skip
    conhecidas = _conhecidas(s.gravar(tmp_path / "base", s.acrescentar(s.quadros(), "eventos", [evento])), D_JANEIRO)
    locais = (Local(arquivo="eventos.md", secao="## Eventos (IPE)"), Local(arquivo="resumo.md", secao="## Agenda"))
    origem = "citada em Evento entregue até D"
    assert DataFutura(data=date(2012, 4, 1), origem=origem, so_mes=True, locais=locais) in conhecidas
    assert DataFutura(data=date(2012, 2, 15), origem=origem, so_mes=False, locais=locais) in conhecidas
    # o mês liberado só vale por extenso: "2012-04-01" no mesmo local continua vazamento
    texto = "## Eventos (IPE) desde 2012-01-02\nAGE em abril de 2012 (2012-04-01)\n"
    ocorrencias = escanear_texto(texto, D_JANEIRO, datas=DatasFuturas(tuple(conhecidas)), arquivo="eventos.md")
    assert [o.trecho for o in ocorrencias] == ["2012-04-01"]
