"""Serviços JSON reais da B3: índices e proventos (rodar com `uv run pytest -m rede`; ~8 requisições).

O calendário vem dos pregões da base real (`data/parquet/pregoes`, carga do COTAHIST); sem ela, pula.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from mercado.config import carregar_config
from mercado.fontes import ItemDownload
from mercado.fontes.b3_indices import ArquivoIndice, B3IndicesFonte
from mercado.fontes.b3_proventos import B3ProventosFonte
from mercado.fontes.b3_proventos_brutos import BrutoProvento, Emissor, item_dinheiro, item_eventos
from mercado.raw.armazem import Armazem
from mercado.raw.http import Http
from mercado.regras.calendario import Calendario, calendario_da_base
from mercado.regras.correcoes import carregar_correcoes

pytestmark = pytest.mark.rede


@pytest.fixture(scope="module")
def calendario() -> Calendario:
    cal = calendario_da_base(carregar_config().parquet_dir)
    if cal is None:
        pytest.skip("base real sem pregões (rode a carga do COTAHIST)")
    return cal


def test_ibov_2024_real_tem_um_valor_por_pregao(tmp_path: Path, calendario: Calendario) -> None:
    cfg = carregar_config(data_dir=tmp_path)
    arquivo = ArquivoIndice("IBOV", 2024)
    with Http(cfg.http) as http, Armazem(cfg, http, carga_id="rede") as armazem:
        fonte = B3IndicesFonte(armazem, indices=("IBOV",), desde=date(2024, 1, 1))
        resultado = fonte.baixar(ItemDownload("b3_indices", arquivo.url, arquivo.nome))
        assert resultado.ok, resultado.erro
        df = fonte.normalizar({arquivo: resultado})["indices"]
    assert df["data"].to_list() == calendario.pregoes_entre(date(2024, 1, 2), date(2024, 12, 31))
    assert df.filter(pl.col("data") == date(2024, 12, 30))["valor"].item() == Decimal("120283.40")


def test_proventos_reais_da_petr_e_lacuna_de_deslistado(tmp_path: Path, calendario: Calendario) -> None:
    cfg = carregar_config(data_dir=tmp_path)
    ativos = pl.DataFrame(
        {
            "ticker": ["PETR3", "PETR4", "LLXL3"],
            "isin": ["BRPETRACNOR9", "BRPETRACNPR6", "BRLLXLACNOR1"],
            "primeira": [date(2010, 1, 4), date(2010, 1, 4), date(2010, 1, 4)],
            "ultima": [date(2026, 10, 8), date(2026, 10, 8), date(2014, 4, 3)],
            "nomres": ["PETROBRAS", "PETROBRAS", "LLX LOG"],
            "emissor": ["PETR", "PETR", "LLXL"],
        }
    )
    petr, llxl = Emissor("PETR", "PETROBRAS"), Emissor("LLXL", "LLX LOG")
    with Http(cfg.http) as http, Armazem(cfg, http, carga_id="rede") as armazem:
        fonte = B3ProventosFonte(
            armazem, ativos=ativos, calendario=calendario, pagina=120, correcoes=carregar_correcoes()
        )
        for item in (item_dinheiro(petr, 1, 120), item_eventos(petr), item_dinheiro(llxl, 1, 120), item_eventos(llxl)):
            resultado = fonte.baixar(item)
            assert resultado.ok, resultado.erro
        brutos = fonte.disponiveis()
        tabelas, diag = fonte.normalizar_com_diagnostico(brutos)
    paginas = [b for b in brutos if b.endpoint == "dinheiro" and b.emissor == "PETR"]
    assert len(paginas) >= 3  # PETR tem mais de 240 proventos em dinheiro: paginação real
    assert all(isinstance(b, BrutoProvento) for b in brutos)
    df = tabelas["proventos"]
    assert df.height > 200 and df["data_com"].min() >= date(2010, 1, 4)
    abril = df.filter(
        (pl.col("ticker") == "PETR4") & (pl.col("data_com") == date(2024, 4, 25)) & (pl.col("tipo") == "dividendo")
    )
    assert abril["valor"].to_list() == [Decimal("0.55015787")] * 2
    assert diag.sem_proventos == {"LLXL": date(2014, 4, 3)}
    assert diag.erros == {}
