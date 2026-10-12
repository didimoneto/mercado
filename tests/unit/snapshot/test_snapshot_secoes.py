"""Títulos de seção do Snapshot (`snapshot.secoes`): o scanner compara `Local.secao` pelo começo do título, então
nenhuma constante pode ser começo de outra (senão o local de uma liberaria a seção da outra)."""

from __future__ import annotations

from datetime import date
from itertools import permutations

from mercado.snapshot import secoes
from mercado.snapshot.vazamento import PREFIXO_SECAO, DataFutura, DatasFuturas, Local, escanear_texto

TITULOS = {nome: valor for nome, valor in vars(secoes).items() if nome.isupper() and isinstance(valor, str)}


def test_ha_titulos_e_todos_abrem_secao():
    assert len(TITULOS) >= 5
    assert all(valor.startswith(PREFIXO_SECAO) for valor in TITULOS.values())


def test_nenhum_titulo_e_comeco_de_outro():
    assert [(a, b) for (a, x), (b, y) in permutations(TITULOS.items(), 2) if y.startswith(x)] == []


def test_local_da_agenda_nao_libera_os_eventos_ipe():
    d = date(2015, 6, 15)
    agenda = DataFutura(data=date(2015, 7, 1), origem="teste", locais=(Local("eventos.md", secoes.AGENDA),))
    texto = f"{secoes.EVENTOS_IPE} desde 2015-05-01\nAGO em 2015-07-01\n"
    assert [o.trecho for o in escanear_texto(texto, d, datas=DatasFuturas((agenda,)), arquivo="eventos.md")] == [
        "2015-07-01"
    ]
