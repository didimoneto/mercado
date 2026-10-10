"""CVM real: ZIP DFP 2025 e um documento do ENET (rodar com `uv run pytest -m rede`).

3 requisições (~12 MB do ZIP + ~10 MB do documento, cujo PDF é descartado antes de gravar). O calendário vem
dos pregões da base real (`data/parquet/pregoes`); sem ela, pula.
"""

from datetime import date
from pathlib import Path

import polars as pl
import pytest

from mercado.config import carregar_config
from mercado.fontes.cvm_comum import ArquivoAnual, uma_linha_por_conta
from mercado.fontes.cvm_demonstracoes import CvmDemonstracoesFonte
from mercado.fontes.cvm_versoes import (
    ContextoDocumento,
    CvmVersoesFonte,
    VersaoDocumento,
    comparar_com_csv,
    ler_documento,
)
from mercado.raw.armazem import Armazem
from mercado.raw.http import Http
from mercado.regras.calendario import Calendario, calendario_da_base

pytestmark = pytest.mark.rede

BRADESCO = "60746948000112"


@pytest.fixture(scope="module")
def calendario() -> Calendario:
    cal = calendario_da_base(carregar_config().parquet_dir)
    if cal is None:
        pytest.skip("base real sem pregões (rode a carga do COTAHIST)")
    return cal


def test_dfp_2025_real_e_a_versao_original_do_bradesco_pelo_enet(tmp_path: Path, calendario: Calendario) -> None:
    """O ponto a validar do PRD: DFP 2025 do Bradesco, v1 de 05/02/2026 e v2 (reapresentação) de 25/03/2026."""
    cfg = carregar_config(data_dir=tmp_path)
    with Http(cfg.http) as http, Armazem(cfg, http, carga_id="rede") as armazem:
        csv = CvmDemonstracoesFonte(armazem, calendario, desde=2025)
        arquivo = ArquivoAnual("DFP", 2025)
        bruto = armazem.obter("cvm_demonstracoes", arquivo.url, arquivo.nome)
        assert bruto.ok, bruto.erro
        ano = csv.ler_ano(arquivo, bruto)
        indice = ano.indice.filter(pl.col("cnpj") == BRADESCO)
        assert indice.select("versao", "id_doc", "dt_receb").rows()[:2] == [
            (1, 154611, date(2026, 2, 5)),
            (2, 155703, date(2026, 3, 25)),
        ]
        versoes = CvmVersoesFonte(armazem, calendario)
        original = versoes.baixar(versoes.item(VersaoDocumento("DFP", 2025, 154611)))
        assert original.ok, original.erro
        assert not [n for n in armazem.listar_zip(original) if n.lower().endswith(".pdf")]
        assert original.bytes is not None and original.bytes < 8 * 1024 * 1024  # o PDF (~8 MB) ficou de fora
        contexto = ContextoDocumento(BRADESCO, "DFP", date(2025, 12, 31), 1, 154611, date(2026, 2, 5))
        documento = ler_documento(armazem, original, contexto)
    assert documento.formato == "novo" and documento.capital is not None
    contas, _ = uma_linha_por_conta(documento.contas)
    csv_v2 = ano.demonstracoes.filter((pl.col("cnpj") == BRADESCO) & (pl.col("versao") == 2))
    # Em 10/10/2026 a v1 batia conta a conta com a v2 do CSV: a reapresentação do Bradesco não mudou BP, DRE,
    # DFC nem DVA. Se este teste falhar por diferença de valor, houve nova versão: conferir o índice.
    assert contas.height == csv_v2.height > 300
    assert comparar_com_csv(contas, csv_v2) == []
