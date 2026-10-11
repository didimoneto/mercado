"""Ponta a ponta: COTAHIST 2024 + proventos reais da PETR (fixtures) -> `BaseEm(D).precos(ajustado=True)`.

Proventos da PETR4 (PN) em abril/maio de 2024, todos aprovados em 25/04/2024 (liberados em 26/04):

- data-com 25/04 (data-ex 26/04): dividendo de R$ 0,55015787 em duas parcelas e rendimentos de
  R$ 0,02237057 e R$ 0,02733727;
- data-com 02/05 (data-ex 03/05): dividendo de R$ 0,84962838 em duas parcelas e rendimentos de
  R$ 0,03454767 e R$ 0,04221792.

O fator de cada data-ex é `1 − soma/fechamento da data-com`, com o fechamento bruto do COTAHIST.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fakes.armazem_falso import armazem_falso

from mercado.config import Config
from mercado.fontes.b3_json import url_b3
from mercado.fontes.b3_proventos import B3ProventosFonte, ativos_do_cotahist, carregar_proventos
from mercado.fontes.b3_proventos_brutos import SERVICO_DINHEIRO, SERVICO_EMPRESAS, SERVICO_EVENTOS
from mercado.fontes.cotahist import normalizar_registros
from mercado.fontes.cotahist_layout import ler_cotahist
from mercado.pit.base_em import BaseEm
from mercado.qualidade.estado import Estado, gravar_estado
from mercado.regras.calendario import calendario_da_base
from mercado.regras.classes import carregar_etfs
from mercado.regras.correcoes import carregar_correcoes
from mercado.tabelas.escrita import escrever_tabelas

FIXTURES = Path(__file__).parents[1] / "fixtures"
D = Decimal
VAZIO = (FIXTURES / "b3" / "LLXL_dinheiro_p1.json").read_bytes()


def _dinheiro(nome: str, pagina: int = 1) -> str:
    return url_b3(SERVICO_DINHEIRO, {"language": "pt-br", "pageNumber": pagina, "pageSize": 120, "tradingName": nome})


def _eventos(codigo: str) -> str:
    return url_b3(SERVICO_EVENTOS, {"issuingCompany": codigo, "language": "pt-br"})


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Config:
    """Base com o COTAHIST 2024 da fixture e a carga de proventos pelas respostas reais da B3."""
    raiz = tmp_path_factory.mktemp("base")
    respostas = {
        url_b3(SERVICO_EMPRESAS, {"language": "pt-br", "pageNumber": 1, "pageSize": 120}): (
            FIXTURES / "b3" / "empresas_p1.json"
        ).read_bytes(),
        _dinheiro("PETROBRAS", 1): (FIXTURES / "b3" / "PETR_dinheiro_p1.json").read_bytes(),
        _dinheiro("PETROBRAS", 2): (FIXTURES / "b3" / "PETR_dinheiro_p2.json").read_bytes(),
        _eventos("PETR"): (FIXTURES / "b3" / "PETR_eventos.json").read_bytes(),
    }
    with armazem_falso(raiz, respostas, carga_id="carga-proventos") as m:
        registros = ler_cotahist(FIXTURES / "cotahist" / "COTAHIST_A2024.TXT").registros
        tabelas = normalizar_registros(registros.with_columns(carga_id=pl.lit("carga-cotahist")), carregar_etfs())
        escrever_tabelas(tabelas, m.cfg.parquet_dir)
        calendario = calendario_da_base(m.cfg.parquet_dir)
        assert calendario is not None
        fonte = B3ProventosFonte(
            m.armazem,
            ativos=ativos_do_cotahist(m.cfg.parquet_dir),
            calendario=calendario,
            pagina=120,
            correcoes=carregar_correcoes(),
        )
        resumo = carregar_proventos(fonte, m.cfg.parquet_dir, date(2026, 10, 9))
        assert resumo.linhas > 0
        gravar_estado(
            m.cfg,
            Estado(apta=True, carga_id="c", ultima_carga=datetime(2026, 10, 9, tzinfo=UTC), ultimo_pregao=None),
        )
        return m.cfg


def _serie(cfg: Config, d: date, ticker: str = "PETR4", ajustado: bool = True) -> dict[date, Decimal]:
    with BaseEm(d, cfg=cfg) as b:
        df = b.precos(tickers=[ticker], ajustado=ajustado)
    return dict(df.select("data", "fechamento").iter_rows())


def _fator(soma: str, fechamento: Decimal) -> Decimal:
    return 1 - D(soma) / fechamento


SOMA_2504 = str(2 * D("0.55015787") + D("0.02237057") + D("0.02733727"))
SOMA_0205 = str(2 * D("0.84962838") + D("0.03454767") + D("0.04221792"))


def _confere(obtido: dict[date, Decimal], esperado: dict[date, Decimal]) -> None:
    assert obtido.keys() == esperado.keys()
    diferencas = {d: abs(obtido[d] - esperado[d]) for d in esperado}
    assert max(diferencas.values()) < D("1E-8")


def test_antes_da_liberacao_a_serie_ajustada_e_a_bruta(base: Config) -> None:
    d = date(2024, 4, 25)  # aprovação e data-com no mesmo dia: só liberado no pregão seguinte
    assert _serie(base, d) == _serie(base, d, ajustado=False)
    with BaseEm(d, cfg=base) as b:
        assert b.proventos(["PETR4"]).height == 0


def test_na_data_ex_aplica_o_dividendo_aos_precos_anteriores(base: Config) -> None:
    bruto = _serie(base, date(2024, 4, 26), ajustado=False)
    assert bruto[date(2024, 4, 25)] == D("42.22")  # fechamento da data-com (o mesmo que a B3 informa)
    fator = _fator(SOMA_2504, bruto[date(2024, 4, 25)])
    esperado = {d: (p * fator if d < date(2024, 4, 26) else p) for d, p in bruto.items()}
    _confere(_serie(base, date(2024, 4, 26)), esperado)


def test_entre_a_aprovacao_e_a_data_ex_o_segundo_dividendo_nao_e_aplicado(base: Config) -> None:
    """Em 02/05 o dividendo de data-ex 03/05 já está liberado (26/04), mas a data-ex ainda não chegou."""
    d = date(2024, 5, 2)
    with BaseEm(d, cfg=base) as b:
        assert date(2024, 5, 3) in set(b.proventos(["PETR4"])["data_ex"])
    bruto = _serie(base, d, ajustado=False)
    fator = _fator(SOMA_2504, bruto[date(2024, 4, 25)])
    esperado = {dia: (p * fator if dia < date(2024, 4, 26) else p) for dia, p in bruto.items()}
    _confere(_serie(base, d), esperado)


def test_depois_das_duas_data_ex_os_fatores_se_acumulam(base: Config) -> None:
    d = date(2024, 5, 3)
    bruto = _serie(base, d, ajustado=False)
    assert bruto[date(2024, 5, 2)] == D("42.18")
    f1, f2 = _fator(SOMA_2504, bruto[date(2024, 4, 25)]), _fator(SOMA_0205, bruto[date(2024, 5, 2)])

    def ajustado(dia: date, preco: Decimal) -> Decimal:
        return preco * (f2 if dia < date(2024, 5, 3) else 1) * (f1 if dia < date(2024, 4, 26) else 1)

    _confere(_serie(base, d), {dia: ajustado(dia, p) for dia, p in bruto.items()})


def test_on_tem_os_proprios_fechamentos_de_referencia(base: Config) -> None:
    d = date(2024, 4, 26)
    bruto = _serie(base, d, "PETR3", ajustado=False)
    fator = _fator(SOMA_2504, bruto[date(2024, 4, 25)])
    assert bruto[date(2024, 4, 25)] == D("44.25")
    _confere(_serie(base, d, "PETR3"), {dia: (p * fator if dia < d else p) for dia, p in bruto.items()})


def test_proventos_em_d_so_os_aprovados_antes_de_d(base: Config) -> None:
    with BaseEm(date(2024, 12, 30), cfg=base) as b:
        proventos = b.proventos()
    assert proventos["liberado_em"].max() <= date(2024, 12, 30)
    assert set(proventos["ticker"]) == {"PETR3", "PETR4"}
    assert proventos.filter(pl.col("data_aprovacao") >= date(2024, 12, 30)).height == 0
