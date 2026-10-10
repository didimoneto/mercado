"""Recortes reais da CVM (`tests/fixtures/cvm/`, ver o LEIAME) servidos pelo armazém falso, e o calendário deles."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from mercado.fontes.cvm_comum import ArquivoAnual
from mercado.fontes.cvm_versoes import VersaoDocumento
from mercado.regras.calendario import Calendario, carregar_feriados

PASTA = Path(__file__).resolve().parents[1] / "fixtures" / "cvm"

ENERGISA = "00864214000106"
BRADESCO = "60746948000112"
AXIA = "00001180000126"

# (conjunto, ano) dos ZIPs anuais recortados.
ANUAIS = {
    ("DFP", 2010): "dfp_cia_aberta_2010.zip",
    ("DFP", 2025): "dfp_cia_aberta_2025.zip",
    ("ITR", 2011): "itr_cia_aberta_2011.zip",
    ("ITR", 2025): "itr_cia_aberta_2025.zip",
    ("FCA", 2025): "fca_cia_aberta_2025.zip",
    ("FCA", 2026): "fca_cia_aberta_2026.zip",
    ("IPE", 2025): "ipe_cia_aberta_2025.zip",
}

# Documentos do ENET recortados: ID_DOC -> (tipo, ano da referência, descrição).
DOCUMENTOS = {
    155325: ("DFP", 2025, "Energisa DFP 2025 v1 (formato novo; reapresentada em v2 e v3)"),
    155361: ("DFP", 2025, "Energisa DFP 2025 v3 (formato novo; a última, a do CSV)"),
    152753: ("ITR", 2025, "Energisa ITR 3T2025 v1 (formato novo; a última)"),
    12474: ("ITR", 2011, "Energisa ITR 3T2011 v1 (formato antigo; reapresentada em v2)"),
    14440: ("ITR", 2011, "Energisa ITR 3T2011 v2 (formato antigo; a última)"),
    5374: ("DFP", 2010, "Energisa DFP 2010 v1 (formato antigo; a única)"),
}


def calendario() -> Calendario:
    """Pregões reais de 2010-01-04 a 2026-10-08 (da carga do COTAHIST) + `config/feriados.yaml`."""
    linhas = (PASTA / "pregoes.txt").read_text().split()
    return Calendario([date.fromisoformat(linha) for linha in linhas], carregar_feriados())


def bytes_anual(conjunto: str, ano: int) -> bytes:
    return (PASTA / ANUAIS[(conjunto, ano)]).read_bytes()


def bytes_documento(id_doc: int) -> bytes:
    return (PASTA / f"enet_{id_doc}.zip").read_bytes()


def url_anual(conjunto: str, ano: int) -> str:
    return ArquivoAnual(conjunto, ano).url


def url_documento(id_doc: int) -> str:
    tipo, ano, _ = DOCUMENTOS[id_doc]
    return VersaoDocumento(tipo, ano, id_doc).url


def respostas(
    *, anuais: tuple[tuple[str, int], ...] = tuple(ANUAIS), documentos: tuple[int, ...] = ()
) -> dict[str, bytes]:
    """URL -> corpo para o servidor falso: os ZIPs anuais pedidos e os documentos do ENET pedidos."""
    corpo = {url_anual(c, a): bytes_anual(c, a) for c, a in anuais}
    corpo |= {url_documento(i): bytes_documento(i) for i in documentos}
    return corpo
