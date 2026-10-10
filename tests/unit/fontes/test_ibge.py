"""Fonte `ibge`: calendário de divulgações, SIDRA, defasagem fixa antes de 2017 e marcas revisado/aproximado."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fakes.armazem_falso import armazem_falso
from fakes.macro_fixtures import calendario_2024, ler

from mercado.fontes.formato_macro import ErroFormatoMacro
from mercado.fontes.ibge import (
    PRODUTO_CALENDARIO,
    SERIES_SIDRA,
    URL_CALENDARIO,
    ArquivoIbge,
    CalendarioIbgeAusente,
    DivulgacoesIbge,
    IbgeFonte,
    Periodo,
    SerieSidra,
    ler_sidra,
)
from mercado.regras.calendario import Calendario, Feriados
from mercado.regras.liberacao import ProdutoIbge, divulgacao_aproximada_ibge
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema

POR_TABELA = {s.tabela: s for s in SERIES_SIDRA}
RESPOSTAS = {URL_CALENDARIO: ler("ibge_calendario.json")} | {s.url: ler(f"sidra_{s.tabela}.json") for s in SERIES_SIDRA}


def _dias_uteis(inicio: date, fim: date) -> list[date]:
    return [inicio + timedelta(n) for n in range((fim - inicio).days + 1) if (inicio + timedelta(n)).weekday() < 5]


def _quando(m, dia: date) -> None:  # type: ignore[no-untyped-def]
    m.relogio.atual = datetime(dia.year, dia.month, dia.day, 22, tzinfo=UTC)


# --- calendário ----------------------------------------------------------------------------------


def test_calendario_filtra_produtos_e_divulgacao_de_indicadores() -> None:
    divulgacoes = DivulgacoesIbge.do_calendario(ler("ibge_calendario.json"), "fixture")
    assert divulgacoes.datas.get((ProdutoIbge.IPCA, date(2016, 12, 31))) == date(2017, 1, 11)
    assert divulgacoes.datas.get((ProdutoIbge.PIB, date(2016, 12, 31))) == date(2017, 3, 7)  # trimestre: mês do fim
    assert divulgacoes.datas.get((ProdutoIbge.PNAD_MENSAL, date(2017, 12, 31))) == date(2018, 1, 31)  # fim preenchido
    assert divulgacoes.datas.get((ProdutoIbge.PNAD_TRIMESTRAL, date(2024, 12, 31))) == date(2025, 2, 14)
    assert divulgacoes.datas.get((ProdutoIbge.IPCA, date(2015, 12, 31))) is None  # antes de 2017 não há calendário
    # 24/11/2017 "PNADC: Módulo Habitação" (tipo 5, sem mês) não é divulgação de indicador
    assert all(d != date(2017, 11, 24) for d in divulgacoes.datas.values())


def test_calendario_usa_so_a_data_e_ignora_a_hora() -> None:
    """28/04/2017 17:36:59 (PNAD de março) e 01/06/2017 03:00 (PIB do 1º tri) valem pela data."""
    divulgacoes = DivulgacoesIbge.do_calendario(ler("ibge_calendario.json"), "fixture")
    assert divulgacoes.datas.get((ProdutoIbge.PNAD_MENSAL, date(2017, 3, 31))) == date(2017, 4, 28)
    assert divulgacoes.datas.get((ProdutoIbge.PIB, date(2017, 3, 31))) == date(2017, 6, 1)


def test_remarcacao_fica_com_a_data_mais_tardia_e_item_sem_mes_e_ignorado() -> None:
    def item(data: str, mes: int) -> dict:
        return {"produto_id": 9256, "tipo_id": 1, "data_divulgacao": data, "titulo": "IPCA",
                "ano_referencia_inicio": 2024, "mes_referencia_inicio": mes,
                "ano_referencia_fim": 0, "mes_referencia_fim": 0}  # fmt: skip

    conteudo = json.dumps({"items": [item("08/02/2024 12:00:00", 1), item("09/02/2024 12:00:00", 1), item("x", 0)]})
    divulgacoes = DivulgacoesIbge.do_calendario(conteudo.encode(), "t")
    assert divulgacoes.datas.get((ProdutoIbge.IPCA, date(2024, 1, 31))) == date(2024, 2, 9)
    assert len(divulgacoes.datas) == 1


@pytest.mark.parametrize("produto_id", [[9256], {"id": 9256}, "9256", True, None])
def test_item_com_produto_id_que_nao_e_inteiro_e_ignorado(produto_id: object) -> None:
    """Lista ou objeto (não hasheáveis) não derrubam a leitura com TypeError; texto e bool não casam com o id."""
    conteudo = json.dumps({"items": [{"produto_id": produto_id, "tipo_id": 1, "data_divulgacao": "08/02/2024"}]})
    assert DivulgacoesIbge.do_calendario(conteudo.encode(), "t").datas == {}


@pytest.mark.parametrize(
    "conteudo", [b"[]", b'{"items": [1]}', b'{"items": [{"produto_id": 9256, "tipo_id": 1}]}', b""]
)
def test_calendario_fora_do_formato(conteudo: bytes) -> None:
    with pytest.raises(ErroFormatoMacro):
        DivulgacoesIbge.do_calendario(conteudo, "t")


def test_produtos_do_calendario() -> None:
    assert PRODUTO_CALENDARIO == {
        9256: ProdutoIbge.IPCA,
        9300: ProdutoIbge.PIB,
        9171: ProdutoIbge.PNAD_MENSAL,
        9173: ProdutoIbge.PNAD_TRIMESTRAL,
    }


def test_defasagem_fixa_e_conservadora_em_todo_o_calendario_da_fixture() -> None:
    """A data aproximada (RF-18a) nunca é antes da oficial: usá-la antes de 2017 não antecipa o dado."""
    cal = Calendario(_dias_uteis(date(2016, 1, 4), date(2027, 12, 31)), Feriados({}))
    divulgacoes = DivulgacoesIbge.do_calendario(ler("ibge_calendario.json"), "fixture")
    assert len(divulgacoes.datas) > 100
    for (produto, fim), oficial in divulgacoes.datas.items():
        assert divulgacao_aproximada_ibge(produto, fim, cal) >= oficial, (produto, fim, oficial)


# --- SIDRA ---------------------------------------------------------------------------------------


def test_ler_sidra_trimestre_e_trimestre_movel() -> None:
    pib = ler_sidra(ler("sidra_5932.json"), POR_TABELA[5932], "fixture")
    assert pib[0].data_ref == date(1996, 4, 1) and pib[0].fim_periodo == date(1996, 6, 30)  # 1996T1 é `...`
    ultimo = pib[-1]
    assert (ultimo.data_ref, ultimo.fim_periodo, ultimo.valor) == (date(2026, 4, 1), date(2026, 6, 30), Decimal("0.5"))
    movel = ler_sidra(ler("sidra_6381.json"), POR_TABELA[6381], "fixture")
    # 202608 = jun-jul-ago/2026: começa em junho, termina em agosto
    assert (movel[-1].data_ref, movel[-1].fim_periodo, movel[-1].valor) == (
        date(2026, 6, 1),
        date(2026, 8, 31),
        Decimal("5.3"),
    )
    assert movel[0].data_ref == date(2012, 1, 1)  # 201203 = jan-fev-mar/2012


def test_ler_sidra_pula_valores_ausentes() -> None:
    """A tabela 5932 tem `...` no primeiro trimestre (sem trimestre anterior para comparar)."""
    bruto = json.loads(ler("sidra_5932.json"))
    ausentes = sum(1 for linha in bruto[1:] if linha["V"] == "...")
    assert ausentes >= 1
    assert len(ler_sidra(ler("sidra_5932.json"), POR_TABELA[5932], "fixture")) == len(bruto) - 1 - ausentes


@pytest.mark.parametrize(
    ("linhas", "mensagem"),
    [
        ([{"V": "x"}], "cabeçalho"),
        ([{"V": "Valor"}, {"V": "1.0"}], "V/D3C"),
        ([{"V": "Valor"}, {"V": "1.0", "D3C": "202605"}], "trimestre inválido"),
        ([{"V": "Valor"}, {"V": "1,0", "D3C": "202601"}], "formato"),
        ([{"V": "Valor"}, {"V": "1.0", "D3C": "202601"}, {"V": "2.0", "D3C": "202601"}], "repetido"),
    ],
)
def test_ler_sidra_fora_do_formato(linhas: list, mensagem: str) -> None:
    with pytest.raises(ErroFormatoMacro, match=mensagem):
        ler_sidra(json.dumps(linhas).encode(), POR_TABELA[5932], "t")


def test_trimestre_movel_que_comeca_no_ano_anterior() -> None:
    serie = SerieSidra("desemprego_movel", 1, "t/1", ProdutoIbge.PNAD_MENSAL, Periodo.TRIMESTRE_MOVEL)
    (valor,) = ler_sidra(json.dumps([{"V": "Valor"}, {"V": "7.0", "D3C": "201701"}]).encode(), serie, "t")
    assert (valor.data_ref, valor.fim_periodo) == (date(2016, 11, 1), date(2017, 1, 31))


# --- fonte ---------------------------------------------------------------------------------------


def test_pendentes_cada_consulta_com_copia_datada_por_carga(tmp_path: Path) -> None:
    with armazem_falso(tmp_path, RESPOSTAS) as m:
        fonte = IbgeFonte(m.armazem, calendario=calendario_2024())
        itens = fonte.pendentes(date(2026, 10, 9))
        assert [i.nome for i in itens] == ["calendario.json", "sidra/5932.json", "sidra/1621.json",
                                            "sidra/4099.json", "sidra/6381.json"]  # fmt: skip
        assert all(i.datado for i in itens)
        assert all(fonte.baixar(i).ok for i in itens)
        assert fonte.pendentes(date(2026, 10, 9)) == []
        _quando(m, date(2026, 10, 10))
        assert len(fonte.pendentes(date(2026, 10, 10))) == 5  # outro dia, nova cópia
        caminhos = {linha.caminho for linha in m.armazem.manifesto("ibge")}
    assert "ibge/sidra/5932_2026-10-09.json" in caminhos and "ibge/calendario_2026-10-09.json" in caminhos


def test_disponiveis_mais_recente_valida_de_cada_consulta(tmp_path: Path) -> None:
    respostas = dict(RESPOSTAS)
    corpos = iter([ler("sidra_4099.json"), b"<html>fora do ar</html>"])
    respostas[POR_TABELA[4099].url] = lambda: next(corpos)
    with armazem_falso(tmp_path, respostas) as m:
        fonte = IbgeFonte(m.armazem, calendario=calendario_2024())
        for dia in (date(2026, 10, 8), date(2026, 10, 9)):
            _quando(m, dia)
            for item in fonte.pendentes(dia):
                fonte.baixar(item)
        brutos = fonte.disponiveis()
    assert {pedido: bruto.caminho.name for pedido, bruto in brutos.items()} == {
        "calendario": "calendario_2026-10-09.json",
        **{f"sidra/{t}": f"{t}_2026-10-09.json" for t in (5932, 1621, 6381)},
        "sidra/4099": "4099_2026-10-08.json",  # a de 09/10 veio quebrada
    }


def test_caminho_da_copia() -> None:
    assert ArquivoIbge.do_caminho("ibge/sidra/5932_2026-10-09.json") == ArquivoIbge("sidra/5932", date(2026, 10, 9))
    assert ArquivoIbge.do_caminho("ibge/calendario_2026-10-09.json") == ArquivoIbge("calendario", date(2026, 10, 9))
    assert ArquivoIbge.do_caminho("ibge/sidra/5932.json") is None


def _normalizar(tmp_path: Path, cal: Calendario, desde: date, respostas: dict | None = None):  # type: ignore[no-untyped-def]
    with armazem_falso(tmp_path, respostas or RESPOSTAS) as m:
        fonte = IbgeFonte(m.armazem, calendario=cal, desde=desde)
        for item in fonte.pendentes(date(2026, 10, 9)):
            fonte.baixar(item)
        return fonte.normalizar(fonte.disponiveis())["macro"]


def test_normalizar_com_calendario_marca_revisado_e_libera_no_pregao_da_divulgacao(tmp_path: Path) -> None:
    df = _normalizar(tmp_path, calendario_2024(), date(2024, 1, 1))
    validar_schema(df, "macro", REGISTRO["macro"].schema)
    assert set(df["serie"]) == {"pib_var_trimestral", "pib_indice_dessaz", "desemprego_trimestral", "desemprego_movel"}
    assert df["data_ref"].min() == date(2024, 1, 1)
    pib = df.filter((df["serie"] == "pib_var_trimestral") & (df["data_ref"] == date(2024, 1, 1))).row(0, named=True)
    assert pib["publicado_em"] == pib["liberado_em"] == date(2024, 6, 4)
    assert pib["qualidade"] == "revisado"  # valor atual do SIDRA, não o divulgado em 04/06/2024
    movel = df.filter((df["serie"] == "desemprego_movel") & (df["data_ref"] == date(2023, 11, 1)))
    assert movel.is_empty()  # trimestre móvel nov-dez-jan começa antes de desde
    assert set(df["fonte"]) == {"ibge"}


def test_normalizar_antes_de_2017_usa_a_defasagem_fixa_e_marca_aproximado(tmp_path: Path) -> None:
    cal = Calendario(_dias_uteis(date(2015, 1, 2), date(2027, 12, 31)), Feriados({}))
    df = _normalizar(tmp_path, cal, date(2015, 1, 1))
    pib_2015 = df.filter((df["serie"] == "pib_var_trimestral") & (df["data_ref"] == date(2015, 10, 1))).row(
        0, named=True
    )
    # 4º tri de 2015: 31/12/2015 + 70 dias = 10/03/2016 (sem hora) -> pregão seguinte
    assert pib_2015["publicado_em"] == date(2016, 3, 10)
    assert pib_2015["liberado_em"] == date(2016, 3, 11)
    assert pib_2015["qualidade"] == "aproximado"
    antes_2017 = df.filter(df["publicado_em"] < date(2017, 1, 1))
    assert not antes_2017.is_empty() and set(antes_2017["qualidade"]) == {"aproximado"}
    # 4º tri de 2016 já está no calendário (divulgado em 07/03/2017)
    pib_2016 = df.filter((df["serie"] == "pib_var_trimestral") & (df["data_ref"] == date(2016, 10, 1))).row(
        0, named=True
    )
    assert (pib_2016["liberado_em"], pib_2016["qualidade"]) == (date(2017, 3, 7), "revisado")


def test_sem_copia_do_calendario_nao_rebaixa_tudo_para_aproximado_em_silencio(tmp_path: Path) -> None:
    respostas = {k: v for k, v in RESPOSTAS.items() if k != URL_CALENDARIO}
    with pytest.raises(CalendarioIbgeAusente, match="calendário"):
        _normalizar(tmp_path, calendario_2024(), date(2024, 1, 1), respostas)


def test_divulgacoes_vem_da_copia_do_calendario_que_vale(tmp_path: Path) -> None:
    with armazem_falso(tmp_path, RESPOSTAS) as m:
        fonte = IbgeFonte(m.armazem, calendario=calendario_2024())
        with pytest.raises(CalendarioIbgeAusente):
            fonte.divulgacoes()
        for item in fonte.pendentes(date(2026, 10, 9)):
            fonte.baixar(item)
        divulgacoes = fonte.divulgacoes()
    assert divulgacoes.datas.get((ProdutoIbge.IPCA, date(2024, 1, 31))) == date(2024, 2, 8)


def test_calendario_interpretado_uma_vez_para_sidra_e_ipca(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Validação, normalização do SIDRA e `divulgacoes()` (IPCA do SGS) dividem a mesma leitura do calendário."""
    leituras: list[str] = []
    original = DivulgacoesIbge.do_calendario

    def contando(conteudo: bytes, onde: str) -> DivulgacoesIbge:
        leituras.append(onde)
        return original(conteudo, onde)

    monkeypatch.setattr(DivulgacoesIbge, "do_calendario", staticmethod(contando))
    with armazem_falso(tmp_path, RESPOSTAS) as m:
        _quando(m, date(2026, 10, 9))
        fonte = IbgeFonte(m.armazem, calendario=calendario_2024(), desde=date(2024, 1, 1))
        for item in fonte.pendentes(date(2026, 10, 9)):
            assert fonte.baixar(item).ok
        fonte.normalizar(fonte.disponiveis())
        fonte.divulgacoes()
    assert len(leituras) == 1


def test_normalizar_sem_brutos_nao_exige_calendario(tmp_path: Path) -> None:
    with armazem_falso(tmp_path) as m:
        fonte = IbgeFonte(m.armazem, calendario=calendario_2024())
        assert fonte.normalizar({})["macro"].is_empty()


def test_serie_sidra_com_nome_fora_de_series_macro_e_recusada() -> None:
    with pytest.raises(ValueError, match="SERIES_MACRO"):
        SerieSidra("pib_errado", 5932, "t/5932", ProdutoIbge.PIB, Periodo.TRIMESTRE)
