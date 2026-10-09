"""COTAHIST real da B3 (rodar com `uv run pytest -m rede`)."""

from datetime import date
from pathlib import Path

import polars as pl
import pytest

from mercado.config import carregar_config
from mercado.fontes import ItemDownload
from mercado.fontes.cotahist import ArquivoB3, CotahistFonte
from mercado.raw.armazem import Armazem
from mercado.raw.http import Http
from mercado.regras.calendario import carregar_feriados
from mercado.regras.classes import carregar_etfs

pytestmark = pytest.mark.rede


def test_diario_real_vira_precos_e_opcoes_completos(tmp_path: Path) -> None:
    cfg = carregar_config(data_dir=tmp_path)
    arquivo = ArquivoB3.diario(date(2026, 10, 8))
    with Http(cfg.http) as http, Armazem(cfg, http, carga_id="rede") as armazem:
        fonte = CotahistFonte(armazem, feriados=carregar_feriados(), etfs=carregar_etfs(), desde=date(2026, 10, 8))
        resultado = fonte.baixar(ItemDownload("cotahist", arquivo.url))
        assert resultado.ok, resultado.erro
        tabelas = fonte.normalizar({arquivo: resultado})
    precos, opcoes = tabelas["precos"], tabelas["opcoes"]
    assert tabelas["pregoes"]["data"].to_list() == [date(2026, 10, 8)]
    assert precos.height > 1500
    assert {"acao", "etf", "fii", "bdr", "fundo"} <= set(precos["classe"].unique())
    assert opcoes.height > 15000
    for coluna in ("tipo", "strike", "vencimento", "estilo"):
        assert opcoes[coluna].null_count() == 0, coluna
    # Sem objeto só ficam séries cujo ISIN não negocia à vista (ex.: em 08/10/2026, opções de units
    # extintas com ISIN provisório "…CDAXX…", como CPLE/AUAU/VAMO): ficam nulas para o relatório.
    sem_objeto = opcoes.filter(pl.col("objeto_ticker").is_null())
    assert sem_objeto.height < 0.005 * opcoes.height
    assert not set(sem_objeto["objeto_isin"]) & set(precos["isin"])
    petr4 = precos.filter(pl.col("ticker") == "PETR4")
    assert petr4.height == 1 and petr4["classe"].item() == "acao"
