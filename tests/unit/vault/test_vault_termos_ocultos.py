"""`materializar.termos_ocultos`: nomes e aliases das notas ocultas em D (a lista do scanner do Snapshot)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from mercado.vault.materializar import materializar, termos_ocultos

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "vault_temporal"


def test_caso_futuro_e_aliases_sao_ocultos_e_depois_visiveis():
    antes = termos_ocultos(FIXTURE, date(2015, 6, 15))
    assert {"caso-quimera-epsilon", "Fraude do Épsilon", "mineradora épsilon"} <= antes
    assert "caso-quimera-alfa" not in antes  # conhecido desde 2013-03-01
    assert "caso-quimera-alfa" in termos_ocultos(FIXTURE, date(2012, 6, 15))
    assert "caso-quimera-epsilon" not in termos_ocultos(FIXTURE, date(2021, 6, 15))


def test_rascunho_staging_ficam_ocultos_e_diario_nao_entra():
    ocultos = termos_ocultos(FIXTURE, date(2026, 10, 9))
    assert {"conceito-rascunho-turquesa", "nota-staging-coral"} <= ocultos
    assert "2026-09-30" not in ocultos  # Diário: o nome é a data do pregão


def test_e_a_mesma_lista_da_guarda_da_copia(tmp_path: Path):
    d = date(2015, 6, 15)
    copia = materializar(FIXTURE, d, destino=tmp_path, calendario=None)
    nomes_na_copia = {c.stem for c in copia.rglob("*.md")}
    assert not nomes_na_copia & termos_ocultos(FIXTURE, d)
