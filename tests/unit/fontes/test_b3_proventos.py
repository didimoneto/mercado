"""Fonte `b3_proventos`: leitura dos JSON da B3, normalização e integração com o armazém (fixtures reais)."""

import json
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fakes.armazem_falso import Montado, armazem_falso

from mercado.fontes import ItemDownload
from mercado.fontes.b3_json import ErroFormatoB3, data_br, numero_br, parametros_b3, url_b3
from mercado.fontes.b3_proventos import B3ProventosFonte, ativos_do_cotahist, carregar_proventos, emissores
from mercado.fontes.b3_proventos_brutos import (
    SERVICO_DINHEIRO,
    SERVICO_EMPRESAS,
    SERVICO_EVENTOS,
    BrutoProvento,
    Emissor,
    Pagina,
    item_dinheiro,
    juntar_paginas,
    ler_eventos,
    ler_pagina,
    nome_para_consulta,
)
from mercado.fontes.cotahist import normalizar_registros
from mercado.fontes.cotahist_layout import ler_cotahist
from mercado.regras.calendario import Calendario, carregar_feriados
from mercado.regras.classes import carregar_etfs
from mercado.regras.correcoes import CorrecoesProventos, carregar_correcoes
from mercado.tabelas.escrita import escrever_tabelas
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema

FIXTURES = Path(__file__).parents[2] / "fixtures"
CORRECOES = carregar_correcoes()  # a lista versionada (o que a carga passa à fonte)
B3 = FIXTURES / "b3"
D = Decimal


def _b3(nome: str) -> bytes:
    return (B3 / nome).read_bytes()


def _url_dinheiro(nome: str, pagina: int = 1) -> str:
    return url_b3(SERVICO_DINHEIRO, {"language": "pt-br", "pageNumber": pagina, "pageSize": 120, "tradingName": nome})


def _url_eventos(codigo: str) -> str:
    return url_b3(SERVICO_EVENTOS, {"issuingCompany": codigo, "language": "pt-br"})


URL_EMPRESAS = url_b3(SERVICO_EMPRESAS, {"language": "pt-br", "pageNumber": 1, "pageSize": 120})
VAZIO = _b3("LLXL_dinheiro_p1.json")  # totalRecords 0

# Respostas reais (recortadas: ver tests/fixtures/b3/LEIAME.md). BBDC, SOMA e BRAV ficam sem resposta (404).
RESPOSTAS = {
    URL_EMPRESAS: _b3("empresas_p1.json"),
    _url_dinheiro("PETROBRAS", 1): _b3("PETR_dinheiro_p1.json"),
    _url_dinheiro("PETROBRAS", 2): _b3("PETR_dinheiro_p2.json"),
    _url_eventos("PETR"): _b3("PETR_eventos.json"),
    _url_dinheiro("MAGAZ LUIZA"): VAZIO,
    _url_eventos("MGLU"): _b3("MGLU_eventos.json"),
    _url_dinheiro("CIELO"): VAZIO,
    _url_eventos("CIEL"): _b3("CIEL_eventos.json"),
    _url_dinheiro("LLX LOG"): VAZIO,
    _url_eventos("LLXL"): _b3("LLXL_eventos.json"),  # corpo vazio: emissor desconhecido
}


@pytest.fixture(scope="module")
def base_cotahist(tmp_path_factory: pytest.TempPathFactory) -> tuple[pl.DataFrame, Calendario]:
    """Ativos do COTAHIST 2024 da fixture (PETR3/PETR4, SOMA3, BRAV3...) + MGLU3 e LLXL3 sintéticos."""
    raiz = tmp_path_factory.mktemp("parquet")
    registros = ler_cotahist(FIXTURES / "cotahist" / "COTAHIST_A2024.TXT").registros.with_columns(carga_id=pl.lit("c0"))
    tabelas = normalizar_registros(registros, carregar_etfs())
    escrever_tabelas(tabelas, raiz)
    extras = pl.DataFrame(
        {
            "ticker": ["MGLU3", "LLXL3"],
            "isin": ["BRMGLUACNOR2", "BRLLXLACNOR1"],
            "primeira": [date(2011, 5, 2), date(2010, 1, 4)],
            "ultima": [date(2024, 12, 30), date(2014, 4, 3)],
            "nomres": ["MAGAZ LUIZA", "LLX LOG"],
            "emissor": ["MGLU", "LLXL"],
        }
    )
    ativos = pl.concat([ativos_do_cotahist(raiz), extras]).sort("ticker", "primeira")
    calendario = Calendario(tabelas["pregoes"]["data"].to_list(), carregar_feriados())
    return ativos, calendario


@pytest.fixture
def montar(tmp_path: Path, base_cotahist: tuple[pl.DataFrame, Calendario]) -> Iterator[Montado]:
    with armazem_falso(tmp_path, RESPOSTAS) as m:
        yield m


def _fonte(m: Montado, base: tuple[pl.DataFrame, Calendario]) -> B3ProventosFonte:
    ativos, calendario = base
    return B3ProventosFonte(m.armazem, ativos=ativos, calendario=calendario, pagina=120, correcoes=CORRECOES)


def _baixar_tudo(fonte: B3ProventosFonte) -> None:
    fonte.baixar_empresas()
    for item in fonte.pendentes(date(2026, 10, 9)):
        fonte.baixar(item)


# --- valores pt-BR e URLs ----------------------------------------------------------------------


def test_numeros_e_datas_pt_br() -> None:
    assert numero_br("0,47156696000") == D("0.47156696000")
    assert numero_br("205.431.960.490,52") == D("205431960490.52")
    assert numero_br("100") == D("100") and numero_br("") is None and numero_br(None) is None
    with pytest.raises(ErroFormatoB3):
        numero_br("1,2,3")
    assert data_br("25/04/2024") == date(2024, 4, 25)
    assert data_br("31/12/9999") is None and data_br("") is None
    with pytest.raises(ErroFormatoB3):
        data_br("2024-04-25")


def test_url_e_parametros_vao_e_voltam() -> None:
    url = _url_dinheiro("PETROBRAS", 2)
    assert parametros_b3(url) == (
        SERVICO_DINHEIRO,
        {"language": "pt-br", "pageNumber": 2, "pageSize": 120, "tradingName": "PETROBRAS"},
    )
    with pytest.raises(ValueError, match="B3"):
        parametros_b3("https://outro.com/x/eyJ9")


def test_caminhos_dos_brutos() -> None:
    dia = date(2026, 10, 9)
    casos = {
        "b3_proventos/empresas/p001_2026-10-09.json": BrutoProvento("empresas", "", "", 1, dia),
        "b3_proventos/dinheiro/PETR/PETROBRAS/p002_2026-10-09.json": BrutoProvento(
            "dinheiro", "PETR", "PETROBRAS", 2, dia
        ),
        "b3_proventos/eventos/PETR_2026-10-09.json": BrutoProvento("eventos", "PETR", "", 1, dia),
    }
    for caminho, bruto in casos.items():
        assert BrutoProvento.do_caminho(caminho) == bruto
    assert BrutoProvento.do_caminho("b3_proventos/eventos/PETR.json") is None  # sem data: não é cópia datada
    assert BrutoProvento.do_caminho("b3_proventos/eventos/PETR_2026-13-40.json") is None


# --- leitura dos JSON --------------------------------------------------------------------------


def test_pagina_valida_e_paginas_juntas() -> None:
    p1, p2 = ler_pagina(_b3("PETR_dinheiro_p1.json"), "p1"), ler_pagina(_b3("PETR_dinheiro_p2.json"), "p2")
    assert (p1.total_registros, p1.total_paginas) == (88, 2)
    assert len(juntar_paginas({1: p1, 2: p2}, "PETR")) == 88
    with pytest.raises(ErroFormatoB3, match="páginas"):
        juntar_paginas({1: p1}, "PETR")
    with pytest.raises(ErroFormatoB3, match="registros em vez de"):
        juntar_paginas({1: p1, 2: Pagina(88, 2, [])}, "PETR")
    vazio = ler_pagina(VAZIO, "LLXL")
    assert juntar_paginas({1: vazio}, "LLXL") == []


@pytest.mark.parametrize(
    ("conteudo", "mensagem"),
    [
        # o que a B3 devolve com pageSize acima de 120: nunca pode virar "zero proventos"
        (b'{"page":{"pageNumber":1,"pageSize":200,"totalRecords":null,"totalPages":null},"results":[]}', "inválidos"),
        (b'{"page":{"totalRecords":3,"totalPages":0},"results":[]}', "3 registros em 0"),
        (b'{"results":[]}', "page"),
        (b'{"page":{"totalRecords":1,"totalPages":1},"results":[1]}', "objeto"),
        (b"", "page"),
    ],
)
def test_pagina_fora_do_formato(conteudo: bytes, mensagem: str) -> None:
    with pytest.raises(ErroFormatoB3, match=mensagem):
        ler_pagina(conteudo, "t")


def test_eventos_do_suplemento() -> None:
    petr = ler_eventos(_b3("PETR_eventos.json"), "PETR")
    assert [e["label"] for e in petr["stockDividends"]][:2] == ["DESDOBRAMENTO", "DESDOBRAMENTO"]
    assert len(petr["subscriptions"]) == 1 and len(petr["cashDividends"]) == 24
    assert (
        ler_eventos(b"", "LLXL")
        == ler_eventos(b"[]", "X")
        == {
            "stockDividends": [],
            "subscriptions": [],
            "cashDividends": [],
        }
    )
    with pytest.raises(ErroFormatoB3, match="lista com um objeto"):
        ler_eventos(b"[{}, {}]", "X")
    with pytest.raises(ErroFormatoB3, match="stockDividends"):
        ler_eventos(b'[{"stockDividends": {}}]', "X")


def test_emissores_da_lista_da_b3_e_do_cotahist(base_cotahist: tuple[pl.DataFrame, Calendario]) -> None:
    ativos, _ = base_cotahist
    empresas = json.loads(_b3("empresas_p1.json"))["results"]
    obtidos = {e.codigo: e.nome_pregao for e in emissores(empresas, ativos)}
    assert obtidos["PETR"] == "PETROBRAS"  # nome da lista da B3
    assert obtidos["BBDC"] == "BRADESCO"  # só na lista
    assert obtidos["SOMA"] == "GRUPO SOMA"  # deslistado: só no COTAHIST (NOMRES)
    assert obtidos["LLXL"] == "LLX LOG"
    assert "CBTC" not in obtidos  # ETP/BDR (type 4) fica de fora
    assert "AAPL" not in obtidos and "BOVA" not in obtidos and "HGLG" not in obtidos  # BDR, ETF, FII
    with pytest.raises(ValueError):
        Emissor("PETR4", "PETROBRAS")


# --- integração com o armazém e normalização ---------------------------------------------------


def test_baixar_pagina_um_traz_as_demais_e_pendentes_respeitam_a_copia_do_dia(
    montar: Montado, base_cotahist: tuple[pl.DataFrame, Calendario]
) -> None:
    fonte = _fonte(montar, base_cotahist)
    pendentes = fonte.pendentes(date(2026, 10, 9))
    assert pendentes[0].nome == "empresas/p001.json"  # sem lista: emissores só do COTAHIST
    assert {i.nome for i in pendentes} >= {"dinheiro/PETR/PETROBRAS/p001.json", "eventos/SOMA.json"}
    _baixar_tudo(fonte)
    assert _url_dinheiro("PETROBRAS", 2) in montar.servidor.pedidos
    restantes = {i.nome for i in fonte.pendentes(date(2026, 10, 9))}
    assert restantes == {  # sem resposta no servidor falso (404)
        f"{p}" for p in (
            "dinheiro/BBDC/BRADESCO/p001.json", "eventos/BBDC.json",
            "dinheiro/SOMA/GRUPO_SOMA/p001.json", "eventos/SOMA.json",
            "dinheiro/BRAV/BRAVA/p001.json", "eventos/BRAV.json",
        )
    }  # fmt: skip
    pagina2 = montar.cfg.raw_dir / "b3_proventos" / "dinheiro" / "PETR" / "PETROBRAS" / "p002_2026-10-09.json"
    pagina2.unlink()  # cópia do dia incompleta: a consulta volta a ser pendente
    assert "dinheiro/PETR/PETROBRAS/p001.json" in {i.nome for i in fonte.pendentes(date(2026, 10, 9))}
    montar.relogio.atual += timedelta(days=1)  # dia seguinte: tudo pede cópia nova
    assert len(fonte.pendentes(date(2026, 10, 10))) == 1 + 2 * len(fonte.emissores())


@pytest.fixture
def normalizado(
    montar: Montado, base_cotahist: tuple[pl.DataFrame, Calendario]
) -> tuple[pl.DataFrame, object, Montado]:
    fonte = _fonte(montar, base_cotahist)
    _baixar_tudo(fonte)
    tabelas, diag = fonte.normalizar_com_diagnostico(fonte.disponiveis())
    return tabelas["proventos"], diag, montar


def test_normalizacao_no_schema_canonico(normalizado) -> None:
    df, _, _ = normalizado
    validar_schema(df, "proventos", REGISTRO["proventos"].schema)
    assert df.select(REGISTRO["proventos"].chave).is_duplicated().sum() == 0
    assert set(df["fonte"]) == {"b3_proventos"} and set(df["carga_id"]) == {"c1"}
    assert (df["publicado_em"] == df["data_aprovacao"]).all()
    assert df["data_com"].min() >= date(2024, 1, 2)  # eventos antes da base ficam de fora


def test_dividendo_em_parcelas_iguais_vira_duas_linhas(normalizado) -> None:
    df, _, _ = normalizado
    abril = df.filter(
        (pl.col("ticker") == "PETR4") & (pl.col("data_com") == date(2024, 4, 25)) & (pl.col("tipo") == "dividendo")
    )
    assert abril.select("parcela", "valor").rows() == [(1, D("0.55015787")), (2, D("0.55015787"))]
    linha = abril.row(0, named=True)
    assert linha["isin"] == "BRPETRACNPR6" and linha["emissor"] == "PETR"
    assert linha["data_aprovacao"] == date(2024, 4, 25)
    assert linha["data_ex"] == date(2024, 4, 26)
    assert linha["liberado_em"] == date(2024, 4, 26)  # aprovado no próprio dia da data-com
    assert linha["liberado_apos_data_com"] is True
    assert linha["fator"] is None and linha["data_pagamento"] is None
    junho = df.filter((pl.col("ticker") == "PETR3") & (pl.col("data_com") == date(2024, 6, 11)))
    assert set(junho["tipo"]) == {"dividendo", "jcp"}
    assert not junho["liberado_apos_data_com"].any()  # aprovado em 13/05, data-com 11/06


def test_tipos_por_rotulo_e_especie(normalizado) -> None:
    df, _, _ = normalizado
    petr = df.filter(pl.col("emissor") == "PETR")
    assert set(petr["tipo"]) == {"dividendo", "jcp", "rendimento"}
    assert set(petr["ticker"]) == {"PETR3", "PETR4"}
    assert dict(petr.select("ticker", "isin").unique().iter_rows()) == {
        "PETR3": "BRPETRACNOR9",
        "PETR4": "BRPETRACNPR6",
    }


def test_data_de_pagamento_vem_do_suplemento_uma_por_parcela(normalizado) -> None:
    df, _, _ = normalizado
    jcp = df.filter(
        (pl.col("ticker") == "PETR4") & (pl.col("data_com") == date(2026, 6, 1)) & (pl.col("tipo") == "jcp")
    ).sort("parcela")
    assert jcp.select("parcela", "data_pagamento").rows() == [(1, date(2026, 8, 20)), (2, date(2026, 9, 21))]
    rendimento = df.filter(
        (pl.col("ticker") == "PETR3") & (pl.col("data_com") == date(2026, 4, 22)) & (pl.col("tipo") == "rendimento")
    ).sort("parcela")
    assert rendimento.select("valor", "data_pagamento").rows() == [
        (D("0.01649003"), date(2026, 5, 20)),
        (D("0.02038398"), date(2026, 6, 22)),
    ]
    # data-com de 2026 depois do último pregão da fixture (30/12/2024): data-ex pela projeção do calendário
    assert jcp["data_ex"].to_list() == [date(2026, 6, 2)] * 2


def test_grupamento_e_bonificacao_viram_razao(normalizado) -> None:
    df, diag, _ = normalizado
    mglu = df.filter(pl.col("emissor") == "MGLU").sort("data_com")
    assert mglu.select("ticker", "tipo", "data_com", "data_ex", "fator", "valor").rows() == [
        # subscrição de jan/2024: 9,5790177529% a R$ 1,95 (guardada, sem ajuste de preço)
        ("MGLU3", "subscricao", date(2024, 1, 31), date(2024, 2, 1), D("0.095790177529"), D("1.95")),
        ("MGLU3", "grupamento", date(2024, 5, 24), date(2024, 5, 27), D("0.1"), None),
        ("MGLU3", "bonificacao", date(2025, 12, 29), date(2025, 12, 30), D("1.05"), None),
    ]
    assert mglu.filter(pl.col("tipo") == "grupamento")["liberado_em"].item() == date(2024, 4, 25)
    assert diag.rotulos_ignorados["RESG TOTAL RV"] == 1  # CIEL: resgate não vira bonificação


def test_lacuna_de_deslistado_e_erros_de_emissores_sem_copia(normalizado) -> None:
    _, diag, _ = normalizado
    assert diag.sem_proventos == {"LLXL": date(2014, 4, 3)}
    assert diag.deslistados_sem_proventos == ["LLXL"]
    assert set(diag.erros) == {"BBDC", "SOMA", "BRAV"}
    assert diag.anteriores_a_base > 0
    checks = {p.check for p in diag.problemas()}
    assert {"proventos_deslistados", "provento_liberado_apos_data_com", "proventos_sem_copia_valida"} <= checks
    assert diag.liberados_apos_data_com > 0


def test_copia_mais_nova_invalida_cai_para_a_anterior(
    montar: Montado, base_cotahist: tuple[pl.DataFrame, Calendario]
) -> None:
    fonte = _fonte(montar, base_cotahist)
    _baixar_tudo(fonte)
    antes = fonte.normalizar(fonte.disponiveis())["proventos"]
    montar.relogio.atual += timedelta(days=1)
    montar.servidor.respostas[_url_dinheiro("PETROBRAS", 2)] = b"<html>erro</html>"
    _baixar_tudo(fonte)
    tabelas, diag = fonte.normalizar_com_diagnostico(fonte.disponiveis())
    assert tabelas["proventos"].equals(antes)  # PETR veio da cópia completa de ontem
    assert "PETR" not in diag.erros


def test_disponiveis_confere_so_a_copia_mais_nova_de_cada_consulta(
    montar: Montado, base_cotahist: tuple[pl.DataFrame, Calendario], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Com três dias de cópias, só as páginas do dia mais novo são conferidas com o disco; `emissores` (e
    portanto `pendentes`) só confere a lista de empresas."""
    fonte = _fonte(montar, base_cotahist)
    for _ in range(3):
        _baixar_tudo(fonte)
        montar.relogio.atual += timedelta(days=1)
    conferidos: list[str] = []
    conferir = montar.armazem.conferir

    def contar(linha):  # type: ignore[no-untyped-def]
        conferidos.append(linha.caminho)
        return conferir(linha)

    monkeypatch.setattr(montar.armazem, "conferir", contar)
    brutos = fonte.disponiveis()
    assert {b.dia for b in brutos} == {date(2026, 10, 11)}
    # empresas p1, PETR dinheiro p1+p2 e eventos, MGLU/CIEL/LLXL dinheiro p1 e eventos
    assert len(conferidos) == len(brutos) == 1 + 3 + 3 * 2
    assert all(c.endswith("_2026-10-11.json") for c in conferidos)
    conferidos.clear()
    fonte.emissores()
    assert conferidos == ["b3_proventos/empresas/p001_2026-10-11.json"]


def test_copia_invalida_sem_anterior_valida_vai_para_o_diagnostico(
    montar: Montado, base_cotahist: tuple[pl.DataFrame, Calendario]
) -> None:
    montar.servidor.respostas[_url_eventos("PETR")] = b'[{"stockDividends": {}}]'
    fonte = _fonte(montar, base_cotahist)
    _baixar_tudo(fonte)
    _, diag = fonte.normalizar_com_diagnostico(fonte.disponiveis())
    assert "stockDividends" in diag.erros["PETR"]


def test_carregar_grava_todas_as_particoes(montar: Montado, base_cotahist: tuple[pl.DataFrame, Calendario]) -> None:
    fonte = _fonte(montar, base_cotahist)
    resumo = carregar_proventos(fonte, montar.cfg.parquet_dir, date(2026, 10, 9))
    assert resumo.anos_gravados == [2024, 2025, 2026]
    gravado = pl.concat(
        pl.read_parquet(montar.cfg.parquet_dir / "proventos" / f"ano={a}" / "dados.parquet") for a in (2024, 2025, 2026)
    )
    assert gravado.height == resumo.linhas > 0
    assert resumo.diagnostico.deslistados_sem_proventos == ["LLXL"]


def test_item_de_pagina_que_nao_e_a_primeira_nao_dispara_paginacao(
    montar: Montado, base_cotahist: tuple[pl.DataFrame, Calendario]
) -> None:
    fonte = _fonte(montar, base_cotahist)
    item = ItemDownload("b3_proventos", _url_dinheiro("PETROBRAS", 2), "dinheiro/PETR/PETROBRAS/p002.json", datado=True)
    assert fonte.baixar(item).ok
    assert montar.servidor.pedidos == [_url_dinheiro("PETROBRAS", 2)]


def test_ativos_sem_coluna_emissor_sao_recusados(
    base_cotahist: tuple[pl.DataFrame, Calendario], tmp_path: Path
) -> None:
    ativos, calendario = base_cotahist
    with armazem_falso(tmp_path) as m, pytest.raises(ValueError, match="emissor"):
        B3ProventosFonte(
            m.armazem, ativos=ativos.drop("emissor"), calendario=calendario, pagina=120, correcoes=CORRECOES
        )


def test_ativos_do_cotahist_tem_o_emissor_de_cada_acao(base_cotahist: tuple[pl.DataFrame, Calendario]) -> None:
    ativos, _ = base_cotahist
    petr = ativos.filter(pl.col("ticker").is_in(["PETR3", "PETR4"]))
    assert set(petr["emissor"]) == {"PETR"}


# --- nome de pregão com barra (review da Tarefa 9.0) -------------------------------------------


def test_nome_com_barra_e_consultado_como_s_a() -> None:
    assert nome_para_consulta("AMBEV S/A") == "AMBEV SA"
    assert nome_para_consulta("KLABIN S/A") == "KLABIN SA"
    assert nome_para_consulta("PETROBRAS") == "PETROBRAS"
    item = item_dinheiro(Emissor("ABEV", "AMBEV S/A"), 1, 120)
    assert parametros_b3(item.url)[1]["tradingName"] == "AMBEV SA"
    assert item.url == _url_dinheiro("AMBEV SA")
    # o caminho muda com a URL (o armazém recusa outra URL no caminho da cópia antiga, AMBEV_S_A)
    assert item.nome == "dinheiro/ABEV/AMBEV_SA/p001.json"


def test_emissor_s_barra_a_da_lista_da_b3_tem_os_proventos_em_dinheiro(
    tmp_path: Path, base_cotahist: tuple[pl.DataFrame, Calendario]
) -> None:
    """Respostas reais: "AMBEV S/A" (o nome da lista) volta vazio; "AMBEV SA" traz os 40 registros."""
    _, calendario = base_cotahist
    ativos = pl.DataFrame(
        {
            "ticker": ["ABEV3"],
            "isin": ["BRABEVACNOR1"],
            "primeira": [date(2013, 11, 11)],
            "ultima": [date(2024, 12, 30)],
            "nomres": ["AMBEV S/A"],
            "emissor": ["ABEV"],
        },
        schema={"ticker": pl.String, "isin": pl.String, "primeira": pl.Date, "ultima": pl.Date,
                "nomres": pl.String, "emissor": pl.String},
    )  # fmt: skip
    respostas = {
        URL_EMPRESAS: _b3("ABEV_empresas_p1.json"),
        _url_dinheiro("AMBEV S/A"): _b3("ABEV_dinheiro_S_barra_A_p1.json"),
        _url_dinheiro("AMBEV SA"): _b3("ABEV_dinheiro_p1.json"),
        _url_eventos("ABEV"): _b3("ABEV_eventos.json"),
    }
    with armazem_falso(tmp_path, respostas) as m:
        fonte = B3ProventosFonte(m.armazem, ativos=ativos, calendario=calendario, pagina=120, correcoes=CORRECOES)
        _baixar_tudo(fonte)
        tabelas, diag = fonte.normalizar_com_diagnostico(fonte.disponiveis())
        assert _url_dinheiro("AMBEV S/A") not in m.servidor.pedidos
    abev = tabelas["proventos"].filter(pl.col("emissor") == "ABEV")
    assert diag.sem_proventos == {} and diag.erros == {}
    dinheiro = abev.filter(pl.col("tipo").is_in(["dividendo", "jcp"]))
    assert dinheiro.height > 0 and set(dinheiro["ticker"]) == {"ABEV3"}
    assert date(2024, 12, 19) in dinheiro["data_com"].to_list()


# --- correções versionadas de eventos (review da Tarefa 9.0) -----------------------------------


def test_evento_da_lista_de_correcoes_fica_fora_e_vai_ao_diagnostico(
    montar: Montado, base_cotahist: tuple[pl.DataFrame, Calendario]
) -> None:
    ativos, calendario = base_cotahist
    motivo = "teste: grupamento sem o desdobramento simultâneo"
    correcoes = CorrecoesProventos({("BRMGLUACNOR2", "grupamento", date(2024, 5, 24)): motivo})
    fonte = B3ProventosFonte(montar.armazem, ativos=ativos, calendario=calendario, pagina=120, correcoes=correcoes)
    _baixar_tudo(fonte)
    tabelas, diag = fonte.normalizar_com_diagnostico(fonte.disponiveis())
    mglu = tabelas["proventos"].filter(pl.col("emissor") == "MGLU")
    assert "grupamento" not in mglu["tipo"].to_list() and "bonificacao" in mglu["tipo"].to_list()
    assert diag.corrigidos == [f"MGLU3 grupamento 2024-05-24: {motivo}"]
    assert "provento_corrigido" in {p.check for p in diag.problemas()}


def test_lista_de_correcoes_versionada_ignora_o_grupamento_falso_do_itau() -> None:
    correcoes = carregar_correcoes()
    for isin in ("BRITUBACNOR4", "BRITUBACNPR1"):
        assert correcoes.motivo(isin, "grupamento", date(2011, 10, 31)) is not None
    assert correcoes.motivo("BRITUBACNOR4", "desdobramento", date(2011, 10, 31)) is None


@pytest.mark.parametrize(
    "item",
    [
        "{isin: XX, tipo: grupamento, data_com: 2011-10-31, motivo: m}",
        "{isin: BRITUBACNOR4, tipo: fusao, data_com: 2011-10-31, motivo: m}",
    ],
)
def test_lista_de_correcoes_invalida_e_recusada(tmp_path: Path, item: str) -> None:
    arquivo = tmp_path / "c.yaml"
    arquivo.write_text(f"fonte: b3_proventos\nignorar:\n  - {item}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="correções inválida"):
        carregar_correcoes(arquivo)


def test_lista_de_correcoes_de_outra_fonte_e_recusada(tmp_path: Path) -> None:
    """`fonte` diz de quem são os eventos: só `b3_proventos` aplica correções (procedência vai no comentário)."""
    arquivo = tmp_path / "c.yaml"
    item = "{isin: BRITUBACNOR4, tipo: grupamento, data_com: 2011-10-31, motivo: m}"
    arquivo.write_text(f"fonte: conferência manual\nignorar:\n  - {item}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="correções inválida"):
        carregar_correcoes(arquivo)


def test_lista_de_correcoes_com_evento_repetido_e_recusada(tmp_path: Path) -> None:
    linha = "  - {isin: BRITUBACNOR4, tipo: grupamento, data_com: 2011-10-31, motivo: m}\n"
    arquivo = tmp_path / "c.yaml"
    arquivo.write_text("fonte: b3_proventos\nignorar:\n" + linha * 2, encoding="utf-8")
    with pytest.raises(ValueError, match="repetido"):
        carregar_correcoes(arquivo)
