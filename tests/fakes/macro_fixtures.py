"""Fixtures reais das fontes macro (`tests/fixtures/macro/`) e o calendário de pregões de 2024 do COTAHIST."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from mercado.fontes.cotahist_layout import ler_cotahist
from mercado.regras.calendario import Calendario, carregar_feriados

FIXTURES = Path(__file__).parents[1] / "fixtures"
MACRO = FIXTURES / "macro"


def ler(nome: str) -> bytes:
    return (MACRO / nome).read_bytes()


@cache
def pregoes_2024() -> tuple:
    """Os 251 pregões de 2024 (todo pregão teve negócio com PETR4 no recorte do COTAHIST)."""
    datas = ler_cotahist(FIXTURES / "cotahist" / "COTAHIST_A2024.TXT").registros["data"].unique().sort()
    return tuple(datas.to_list())


def calendario_2024() -> Calendario:
    """Pregões passados de 2024 (COTAHIST) e a projeção de `config/feriados.yaml` depois deles."""
    return Calendario(pregoes_2024(), carregar_feriados())


def recorte_sgs(nome: str, ano: int) -> bytes:
    """A resposta real do SGS em `nome` só com as datas de `ano` (o que o SGS responderia para o ano)."""
    linhas = json.loads(ler(nome))
    return json.dumps([linha for linha in linhas if linha["data"].endswith(str(ano))]).encode()
