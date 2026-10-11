"""Pipeline das gregas por pregão: seleção de liquidez, modelo por estilo, proventos da janela, IV nula e situações."""

import logging
import math
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fakes import linhas_canonicas as lc

from mercado.config import GregasConfig
from mercado.derivados.opcoes_gregas import (
    _SCHEMA_DO_CALCULO,
    _SCHEMA_DOS_INSUMOS,
    InsumosDoPregao,
    Spot,
    Taxa,
    _LinhaDoCalculo,
    _LinhaDosInsumos,
    calcular_gregas,
    carregar_gregas,
    gregas_do_pregao,
)
from mercado.derivados.precificacao import Americana, Provento, Serie, preco_europeia
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario, Feriados
from mercado.regras.opcoes import taxa_do_cdi
from mercado.tabelas.schemas import OPCOES_GREGAS, UNIVERSO

D = Decimal
PREGOES_2024 = [
    date(2024, 1, 1) + timedelta(days=i) for i in range(366) if (date(2024, 1, 1) + timedelta(days=i)).weekday() < 5
]
CAL = Calendario(PREGOES_2024, Feriados({2025: frozenset()}))
DIA = date(2024, 3, 1)  # sexta
VENC = date(2024, 4, 19)
CDI = D("0.040168")
PARAMS = GregasConfig(negocios_minimos=10)
SPOT = D("30.00")
ISIN = "BRAAAAACNOR0"


def _opcao(ticker: str, fechamento: float, **kw: object) -> dict:
    linha = {
        "ticker": ticker,
        "objeto_ticker": "AAAA3",
        "tipo": "call",
        "estilo": "europeia",
        "strike": D("30.00"),
        "vencimento": VENC,
        "fechamento": D(str(round(fechamento, 10))),
        "negocios": 50,
        "qualidade": "original",
        "carga_id": "c1",
    }
    linha.update(kw)
    return linha


def _insumos(
    opcoes: list[dict],
    *,
    proventos: list[tuple[date, str]] = (),
    taxa: bool = True,
    spot: bool = True,
    qualidade_proventos: str = "original",
):
    schema = {"ticker": pl.String, "objeto_ticker": pl.String, "tipo": pl.String, "estilo": pl.String,
              "strike": pl.Decimal(20, 10), "vencimento": pl.Date, "fechamento": pl.Decimal(20, 10),
              "negocios": pl.Int64, "qualidade": pl.String, "carga_id": pl.String}  # fmt: skip
    prov = pl.DataFrame(
        [(ISIN, ex, D(v), qualidade_proventos) for ex, v in proventos],
        schema={"isin": pl.String, "data_ex": pl.Date, "valor": pl.Decimal(24, 12), "qualidade": pl.String},
        orient="row",
    )
    return InsumosDoPregao(
        d=DIA,
        opcoes=pl.DataFrame(opcoes, schema=schema),
        spots={"AAAA3": Spot(SPOT, ISIN, "original")} if spot else {},
        taxa=Taxa(CDI, DIA - timedelta(days=1), "original") if taxa else None,
        proventos=prov,
    )


def _du(venc: date = VENC) -> int:
    return CAL.dias_uteis(DIA, venc)


def _por_ticker(df: pl.DataFrame) -> dict[str, dict]:
    assert df.schema == OPCOES_GREGAS
    return {r["ticker"]: r for r in df.iter_rows(named=True)}


def test_linhas_tipadas_tem_as_colunas_dos_schemas() -> None:
    assert set(_LinhaDosInsumos.__annotations__) == set(_SCHEMA_DOS_INSUMOS.names())
    assert set(_LinhaDoCalculo.__annotations__) == set(_SCHEMA_DO_CALCULO.names())
    assert set(_SCHEMA_DOS_INSUMOS.names()) | set(_SCHEMA_DO_CALCULO.names()) == set(OPCOES_GREGAS.names())


def test_europeia_liquida_recupera_a_vol_e_iliquida_fica_sem_iv() -> None:
    serie = Serie("call", 30.0, 30.0, _du(), taxa_do_cdi(CDI))
    preco = preco_europeia(serie, 0.32)
    df = calcular_gregas(_insumos([_opcao("AAAAE30", preco), _opcao("AAAAE31", preco, negocios=9)]), CAL, PARAMS)
    linhas = _por_ticker(df)
    calc, iliq = linhas["AAAAE30"], linhas["AAAAE31"]
    assert calc["situacao"] == "calculada" and calc["modelo"] == "black_scholes"
    assert abs(calc["iv"] - 0.32) < 1e-4
    assert calc["du_venc"] == _du() == 35 and calc["taxa"] == pytest.approx(taxa_do_cdi(CDI))
    assert calc["moneyness"] == pytest.approx(1.0) and calc["spot"] == SPOT
    assert iliq["situacao"] == "iliquida"
    assert all(iliq[c] is None for c in ("iv", "delta", "gama", "theta", "vega", "modelo"))
    assert set(df["liberado_em"]) == set(df["publicado_em"]) == {DIA}


def test_americana_com_provento_ate_o_vencimento_usa_o_quantlib() -> None:
    ex = date(2024, 3, 20)
    serie = Serie("call", 30.0, 30.0, _du(), taxa_do_cdi(CDI), proventos=(Provento(CAL.dias_uteis(DIA, ex), 0.9),))
    preco = Americana(serie, passos_tempo=PARAMS.passos_tempo, passos_preco=PARAMS.passos_preco).preco(0.28)
    insumos = _insumos([_opcao("AAAAC30", preco, estilo="americana")], proventos=[(ex, "0.9")])
    linha = _por_ticker(calcular_gregas(insumos, CAL, PARAMS))["AAAAC30"]
    assert linha["modelo"] == "quantlib_fd_dividendos"
    assert abs(linha["iv"] - 0.28) < 1e-4
    assert linha["vp_dividendos"] == pytest.approx(0.9 * math.exp(-taxa_do_cdi(CDI) * CAL.dias_uteis(DIA, ex) / 252))


def test_provento_fora_de_d_ate_o_vencimento_nao_entra_e_americana_vale_como_europeia() -> None:
    serie = Serie("call", 30.0, 30.0, _du(), taxa_do_cdi(CDI))
    preco = preco_europeia(serie, 0.30)
    # data-ex no próprio D (o fechamento já é ex) e depois do vencimento: nenhum entra
    insumos = _insumos(
        [_opcao("AAAAC30", preco, estilo="americana")], proventos=[(DIA, "1.0"), (date(2024, 4, 22), "1.0")]
    )
    linha = _por_ticker(calcular_gregas(insumos, CAL, PARAMS))["AAAAC30"]
    assert linha["modelo"] == "black_scholes" and linha["vp_dividendos"] == 0.0
    assert abs(linha["iv"] - 0.30) < 1e-4


def test_europeia_com_provento_desconta_o_vp_do_spot() -> None:
    ex = date(2024, 3, 25)
    serie = Serie("put", 30.0, 30.0, _du(), taxa_do_cdi(CDI), proventos=(Provento(CAL.dias_uteis(DIA, ex), 1.2),))
    preco = preco_europeia(serie, 0.4)
    insumos = _insumos([_opcao("AAAAQ30", preco, tipo="put")], proventos=[(ex, "0.7"), (ex, "0.5")])  # somados
    linha = _por_ticker(calcular_gregas(insumos, CAL, PARAMS))["AAAAQ30"]
    assert abs(linha["iv"] - 0.4) < 1e-4 and linha["delta"] < 0


@pytest.mark.parametrize(
    ("ajuste", "situacao"),
    [
        ({"opcao": {"strike": D("20.00")}}, "sem_solucao"),  # 1,50 abaixo do intrínseco (10)
        ({"opcao": {"vencimento": DIA}}, "no_vencimento"),
        ({"opcao": {"vencimento": date(2026, 1, 16)}}, "sem_calendario"),  # 2026 sem feriados cadastrados
        ({"spot": False}, "sem_objeto"),
        ({"taxa": False}, "sem_taxa"),
    ],
)
def test_series_sem_vol_implicita_dizem_por_que(ajuste: dict, situacao: str) -> None:
    opcao = _opcao("AAAAE30", 1.5, **ajuste.get("opcao", {}))
    insumos = _insumos([opcao], taxa=ajuste.get("taxa", True), spot=ajuste.get("spot", True))
    linha = _por_ticker(calcular_gregas(insumos, CAL, PARAMS))["AAAAE30"]
    assert linha["situacao"] == situacao
    assert linha["iv"] is None and linha["delta"] is None
    # `modelo` = o modelo tentado: só `sem_solucao` chegou a ser precificada
    assert linha["modelo"] == ("black_scholes" if situacao == "sem_solucao" else None)


def test_sem_solucao_no_quantlib_registra_o_modelo_tentado() -> None:
    """Uma put americana com provento abaixo do intrínseco falha no QuantLib, não no Black-Scholes."""
    ex = date(2024, 3, 20)
    opcao = _opcao("AAAAP40", 1.0, tipo="put", estilo="americana", strike=D("40.00"))  # intrínseco 10
    linha = _por_ticker(calcular_gregas(_insumos([opcao], proventos=[(ex, "0.9")]), CAL, PARAMS))["AAAAP40"]
    assert linha["situacao"] == "sem_solucao" and linha["iv"] is None
    assert linha["modelo"] == "quantlib_fd_dividendos" and linha["vp_dividendos"] > 0


def test_qualidade_e_a_pior_dos_insumos_usados() -> None:
    insumos = _insumos([_opcao("AAAAE30", 1.5)])
    insumos = InsumosDoPregao(insumos.d, insumos.opcoes, insumos.spots, Taxa(CDI, DIA, "revisado"), insumos.proventos)
    assert _por_ticker(calcular_gregas(insumos, CAL, PARAMS))["AAAAE30"]["qualidade"] == "revisado"


def test_qualidade_so_conta_os_proventos_das_series_precificadas() -> None:
    ex = date(2024, 3, 20)
    preco = preco_europeia(Serie("call", 30.0, 30.0, _du(), taxa_do_cdi(CDI)), 0.3)
    opcoes = [_opcao("AAAAE30", preco), _opcao("AAAAE31", preco, negocios=9)]
    insumos = _insumos(opcoes, proventos=[(ex, "0.5")], qualidade_proventos="aproximado")
    linhas = _por_ticker(calcular_gregas(insumos, CAL, PARAMS))
    assert linhas["AAAAE30"]["situacao"] == "calculada" and linhas["AAAAE30"]["qualidade"] == "aproximado"
    assert linhas["AAAAE31"]["situacao"] == "iliquida" and linhas["AAAAE31"]["qualidade"] == "original"


@pytest.mark.parametrize(("pregoes_antes", "situacao"), [(5, "calculada"), (6, "sem_taxa")])
def test_cdi_mais_velho_que_o_limite_deixa_a_serie_sem_taxa(pregoes_antes: int, situacao: str) -> None:
    """Um buraco em `macro` não pode fazer o pregão usar um CDI de meses antes."""
    data_ref = CAL.pregoes_entre(date(2024, 2, 1), DIA)[-1 - pregoes_antes]
    preco = preco_europeia(Serie("call", 30.0, 30.0, _du(), taxa_do_cdi(CDI)), 0.3)
    insumos = replace(_insumos([_opcao("AAAAE30", preco)]), taxa=Taxa(CDI, data_ref, "revisado"))
    linha = _por_ticker(calcular_gregas(insumos, CAL, GregasConfig(negocios_minimos=10, cdi_defasagem_maxima=5)))
    assert linha["AAAAE30"]["situacao"] == situacao
    if situacao == "sem_taxa":  # o CDI velho não entra em nada, nem na qualidade
        assert linha["AAAAE30"]["taxa"] is None and linha["AAAAE30"]["qualidade"] == "original"
    else:
        assert linha["AAAAE30"]["qualidade"] == "revisado"


def test_cdi_de_antes_do_primeiro_pregao_conta_a_idade_a_partir_dele() -> None:
    d = date(2024, 1, 2)  # 2º pregão do calendário (começa em 01/01)
    preco = preco_europeia(Serie("call", 30.0, 30.0, CAL.dias_uteis(d, VENC), taxa_do_cdi(CDI)), 0.3)
    insumos = replace(_insumos([_opcao("AAAAE30", preco)]), d=d, taxa=Taxa(CDI, date(2023, 12, 29), "original"))
    linha = _por_ticker(calcular_gregas(insumos, CAL, PARAMS))["AAAAE30"]
    assert linha["situacao"] == "calculada" and abs(linha["iv"] - 0.3) < 1e-4


@pytest.mark.parametrize("coluna", ["situacao", "modelo", "qualidade"])
def test_valor_fora_do_vocabulario_e_erro_e_nao_nulo(coluna: str) -> None:
    from mercado.derivados.opcoes_gregas import _quadro

    schema = pl.Schema({coluna: OPCOES_GREGAS[coluna]})
    assert _quadro([{coluna: None}], schema).schema == schema
    with pytest.raises(pl.exceptions.InvalidOperationError):
        _quadro([{coluna: "fora_do_vocabulario"}], schema)


def test_pregao_sem_series_devolve_tabela_vazia_no_schema() -> None:
    assert calcular_gregas(_insumos([]), CAL, PARAMS).schema == OPCOES_GREGAS


# --- pela BaseEm: só o que estava liberado em D ---------------------------------------------------

D1, D2 = date(2024, 3, 1), date(2024, 3, 4)


def _universo(mes: date, referencia: date) -> dict:
    return {
        "mes": mes, "ticker": "AAAA3", "isin": ISIN, "classe": "acao", "acoes_etfs": True, "objeto_opcoes": True,
        "posicao": 1, "vol_medio": D("1000.00"), "presenca": 1.0, "posicao_opcoes": 1, "vol_medio_opcoes": D("10.00"),
        "presenca_opcoes": 1.0, "publicado_em": referencia, "liberado_em": referencia, "qualidade": "original",
        "fonte": "derivados", "carga_id": "c1",
    }  # fmt: skip


@pytest.fixture
def base(tmp_path: Path):
    """AAAA3 e uma call europeia em 01/03 e 04/03; outra call só em 01/03. CDI de 29/02 (visível em 01/03) e de
    01/03 (liberado em 04/03, com outro valor). Dividendo aprovado em 04/03 com data-ex 15/03 (invisível em 01/03)."""
    du1 = CAL.dias_uteis(D1, VENC)
    preco = preco_europeia(Serie("call", 30.0, 30.0, du1, taxa_do_cdi(CDI)), 0.3)
    opcoes = lc.opcoes(
        [
            lc.opcao(D1, "AAAAE30", "AAAA3", fechamento=round(preco, 10), vencimento=VENC),
            lc.opcao(D2, "AAAAE30", "AAAA3", fechamento=round(preco, 10), vencimento=VENC),
            lc.opcao(D1, "AAAAE32", "AAAA3", fechamento="0.80", strike="32", vencimento=VENC),
            lc.opcao(D1, "BBBBE10", "BBBB4", fechamento="0.50", strike="10", vencimento=VENC),  # objeto fora
        ]
    )
    dividendo = lc.dividendo("AAAA3", D2, date(2024, 3, 14), date(2024, 3, 15), "2.0", liberado=date(2024, 3, 5))
    tabelas = {
        "pregoes": lc.pregoes([D1, D2]),
        "precos": lc.precos([lc.preco(D1, "AAAA3", "30", isin=ISIN), lc.preco(D2, "AAAA3", "30", isin=ISIN)]),
        "opcoes": opcoes,
        "macro": lc.macro([lc.cdi(date(2024, 2, 29), D1, str(CDI)), lc.cdi(D1, D2, "0.050000")]),
        "proventos": lc.proventos([dividendo]),
        "universo": pl.DataFrame([_universo(date(2024, 3, 1), D1)], schema=UNIVERSO),
    }
    return lc.base(tmp_path, tabelas)


def test_gregas_pela_base_usam_so_o_liberado_em_d(base) -> None:
    linhas = _por_ticker(gregas_do_pregao(base, CAL, D1))
    assert set(linhas) == {"AAAAE30", "AAAAE32"}  # BBBB4 não é objeto do Universo
    calc = linhas["AAAAE30"]
    assert calc["taxa"] == pytest.approx(taxa_do_cdi(CDI))  # o CDI de 01/03 só sai em 04/03
    assert calc["vp_dividendos"] == 0.0  # o dividendo só é liberado em 05/03
    assert abs(calc["iv"] - 0.3) < 1e-4


def test_pregao_sem_o_universo_do_mes_avisa(base, caplog: pytest.LogCaptureFixture) -> None:
    """Uma carga do Universo que falhou não pode deixar as gregas usarem o Universo de outro mês em silêncio."""
    with caplog.at_level(logging.WARNING, logger="mercado.derivados.opcoes_gregas"):
        assert gregas_do_pregao(base, CAL, date(2024, 2, 29)).is_empty()  # antes do 1º Universo
        assert not gregas_do_pregao(base, CAL, D1).is_empty()
    avisos = [r.getMessage() for r in caplog.records if r.name == "mercado.derivados.opcoes_gregas"]
    assert len(avisos) == 1 and "2024-02-29" in avisos[0]


def test_serie_sem_negocio_no_pregao_nao_herda_iv_de_outro_dia(base) -> None:
    cfg = base.model_copy(update={"gregas": GregasConfig(processos=1)})
    resumo = carregar_gregas(cfg, CAL, D1, D2)
    assert resumo.pregoes == len(CAL.pregoes_entre(date(2024, 1, 1), D2))
    with BaseEm(D2, cfg=cfg) as b:
        gregas = b.sql("SELECT data, ticker FROM opcoes_gregas ORDER BY data, ticker").rows()
        cadeia = b.opcoes("AAAA3")
    assert gregas == [(D1, "AAAAE30"), (D1, "AAAAE32"), (D2, "AAAAE30")]  # AAAAE32 não negociou em 04/03
    assert cadeia.filter(pl.col("data") == D2)["ticker"].to_list() == ["AAAAE30"]
    em_d2 = cadeia.filter(pl.col("data") == D2).row(0, named=True)
    assert em_d2["situacao"] == "calculada"
    assert em_d2["taxa"] == pytest.approx(taxa_do_cdi(D("0.05")))  # em 04/03 o CDI de 01/03 já saiu
    with BaseEm(D1, cfg=cfg) as b:
        assert b.sql("SELECT max(data) AS m FROM opcoes_gregas")["m"].item() == D1


def test_processos_filhos_dao_o_mesmo_resultado(base) -> None:
    from mercado.derivados.opcoes_gregas import calcular_pregoes

    em_serie = calcular_pregoes(base.model_copy(update={"gregas": GregasConfig(processos=1)}), CAL, [D1, D2])
    em_paralelo = calcular_pregoes(base.model_copy(update={"gregas": GregasConfig(processos=2)}), CAL, [D1, D2])
    assert em_paralelo.equals(em_serie)
    assert em_serie.height == 3


def test_recalcular_gera_os_mesmos_parquets(base) -> None:
    import hashlib

    cfg = base.model_copy(update={"gregas": GregasConfig(processos=1)})

    def hashes() -> dict[str, str]:
        raiz = cfg.parquet_dir / "opcoes_gregas"
        return {p.name + p.parent.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in raiz.rglob("*.parquet")}

    carregar_gregas(cfg, CAL, D1, D2)
    antes = hashes()
    carregar_gregas(cfg, CAL, D1, D2)
    assert hashes() == antes and antes


def test_atualizar_gregas_calcula_so_os_pregoes_novos_e_da_o_mesmo_parquet_da_carga_completa(base) -> None:
    import hashlib

    from mercado.derivados.opcoes_gregas import atualizar_gregas, ultimo_pregao_com_gregas

    cfg = base.model_copy(update={"gregas": GregasConfig(processos=1)})
    particao = cfg.parquet_dir / "opcoes_gregas" / "ano=2024" / "dados.parquet"
    carregar_gregas(cfg, CAL, D1, D2)
    completa = hashlib.sha256(particao.read_bytes()).hexdigest()

    carregar_gregas(cfg, CAL, D1, D1)  # a base só tinha gregas até 01/03
    assert ultimo_pregao_com_gregas(cfg) == D1
    resumo = atualizar_gregas(cfg, CAL, date(2024, 1, 1), D2)
    assert resumo.pregoes == 1 and resumo.linhas == 1  # só 04/03
    assert hashlib.sha256(particao.read_bytes()).hexdigest() == completa
    mtime = particao.stat().st_mtime_ns
    assert atualizar_gregas(cfg, CAL, date(2024, 1, 1), D2).pregoes == 0  # nada novo: não regrava
    assert particao.stat().st_mtime_ns == mtime


def test_atualizar_gregas_sem_nada_gravado_calcula_desde_o_inicio(base) -> None:
    from mercado.derivados.opcoes_gregas import atualizar_gregas, ultimo_pregao_com_gregas

    cfg = base.model_copy(update={"gregas": GregasConfig(processos=1)})
    assert ultimo_pregao_com_gregas(cfg) is None
    resumo = atualizar_gregas(cfg, CAL, D1, D2)
    assert resumo.pregoes == 2 and resumo.linhas == 3
    assert ultimo_pregao_com_gregas(cfg) == D2
