"""Fonte `tesouro`: parse do CSV do Tesouro Direto, cópia datada e liberação no pregão seguinte."""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fakes.armazem_falso import armazem_falso
from fakes.macro_fixtures import calendario_2024, ler

from mercado.fontes.formato_macro import ErroFormatoMacro
from mercado.fontes.tesouro import NOME, URL, CopiaTesouro, TesouroFonte, ler_tesouro
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema

CSV = ler("tesouro_recorte.csv")
CABECALHO = CSV.split(b"\n", 1)[0]


def test_ler_tesouro_da_fixture_real() -> None:
    df = ler_tesouro(CSV, "fixture")
    assert df.columns == [
        "data",
        "titulo",
        "vencimento",
        "taxa_compra",
        "taxa_venda",
        "pu_compra",
        "pu_venda",
        "pu_base",
    ]
    assert df.height == 177
    selic = df.filter((df["titulo"] == "Tesouro Selic") & (df["data"] == date(2026, 10, 8))).sort("vencimento")
    assert selic.row(0, named=True) == {
        "data": date(2026, 10, 8),
        "titulo": "Tesouro Selic",
        "vencimento": date(2027, 3, 1),
        "taxa_compra": Decimal("0.0100"),
        "taxa_venda": Decimal("0.0200"),
        "pu_compra": Decimal("20057.42"),
        "pu_venda": Decimal("20046.41"),
        "pu_base": Decimal("20046.41"),
    }
    assert df["data"].min() == date(2005, 1, 4)


@pytest.mark.parametrize(
    ("conteudo", "mensagem"),
    [
        (b"a;b\n1;2\n", "cabeçalho"),
        (CABECALHO + b"\nTesouro Selic;2027-03-01;08/10/2026;0,01;0,02;1,00;1,00;1,00\n", "dd/mm/aaaa"),
        (CABECALHO + b"\nTesouro Selic;01/03/2027;08/10/2026;0,012345;0,02;1,00;1,00;1,00\n", "casas"),
        (CABECALHO + b"\nTesouro Selic;01/03/2027;08/10/2026;;0,02;1,00;1,00;1,00\n", "fora do formato"),
        (CABECALHO + b"\n;01/03/2027;08/10/2026;0,01;0,02;1,00;1,00;1,00\n", "Tipo Titulo"),
    ],
)
def test_ler_tesouro_fora_do_formato(conteudo: bytes, mensagem: str) -> None:
    with pytest.raises(ErroFormatoMacro, match=mensagem):
        ler_tesouro(conteudo, "t")


def test_carga_com_copia_datada_e_liberacao_no_pregao_seguinte(tmp_path: Path) -> None:
    with armazem_falso(tmp_path, {URL: CSV}) as m:
        m.relogio.atual = datetime(2024, 1, 5, 22, tzinfo=UTC)
        fonte = TesouroFonte(m.armazem, calendario=calendario_2024(), desde=date(2024, 1, 1))
        (item,) = fonte.pendentes(date(2024, 1, 5))
        assert item.datado and fonte.baixar(item).ok
        assert fonte.pendentes(date(2024, 1, 5)) == []
        brutos = fonte.disponiveis()
        assert {c: b.caminho.name for c, b in brutos.items()} == {NOME: "PrecoTaxaTesouroDireto_2024-01-05.csv"}
        df = fonte.normalizar(brutos)["curva"]
    validar_schema(df, "curva", REGISTRO["curva"].schema)
    assert df["data"].min() == date(2024, 1, 2)  # 2005 fica antes de desde
    liberacao = dict(df.select("data", "liberado_em").unique().iter_rows())
    assert liberacao[date(2024, 1, 2)] == date(2024, 1, 3)
    assert liberacao[date(2024, 1, 4)] == date(2024, 1, 5)
    assert (df["publicado_em"] == df["data"]).all() and set(df["qualidade"]) == {"original"}


def test_disponiveis_pula_copia_quebrada(tmp_path: Path) -> None:
    corpos = iter([CSV, b"<html>manutencao</html>"])
    with armazem_falso(tmp_path, {URL: lambda: next(corpos)}) as m:
        fonte = TesouroFonte(m.armazem, calendario=calendario_2024())
        for dia in (4, 5):
            m.relogio.atual = datetime(2024, 1, dia, 22, tzinfo=UTC)
            (item,) = fonte.pendentes(date(2024, 1, dia))
            assert fonte.baixar(item).ok
        brutos = fonte.disponiveis()
        assert {c: b.caminho.name for c, b in brutos.items()} == {NOME: "PrecoTaxaTesouroDireto_2024-01-04.csv"}
        assert not fonte.normalizar(brutos)["curva"].is_empty()
    assert fonte.normalizar({})["curva"].is_empty()


def test_caminho_da_copia() -> None:
    assert CopiaTesouro.do_caminho("tesouro/PrecoTaxaTesouroDireto_2026-10-09.csv") == CopiaTesouro(date(2026, 10, 9))
    assert CopiaTesouro.do_caminho("tesouro/PrecoTaxaTesouroDireto.csv") is None


def test_csv_interpretado_uma_vez_por_carga(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A validação de `disponiveis` e a normalização dividem a leitura do CSV (~15 MB no real)."""
    import mercado.fontes.tesouro as tesouro

    leituras: list[str] = []

    def contando(conteudo: bytes, onde: str):  # type: ignore[no-untyped-def]
        leituras.append(onde)
        return ler_tesouro(conteudo, onde)

    monkeypatch.setattr(tesouro, "ler_tesouro", contando)
    with armazem_falso(tmp_path, {URL: CSV}) as m:
        m.relogio.atual = datetime(2024, 1, 5, 22, tzinfo=UTC)
        fonte = TesouroFonte(m.armazem, calendario=calendario_2024(), desde=date(2024, 1, 1))
        (item,) = fonte.pendentes(date(2024, 1, 5))
        assert fonte.baixar(item).ok
        assert not fonte.normalizar(fonte.disponiveis())["curva"].is_empty()
    assert len(leituras) == 1
