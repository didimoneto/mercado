import io
import zipfile
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import polars as pl
import pytest

from mercado.config import HttpConfig, carregar_config
from mercado.fontes import ItemDownload
from mercado.fontes.cotahist import (
    ArquivoB3,
    CotahistFonte,
    normalizar_registros,
    selecionar_por_precedencia,
)
from mercado.fontes.cotahist_layout import ErroLayout, ler_cotahist
from mercado.raw.armazem import Armazem
from mercado.raw.http import Http
from mercado.regras.calendario import carregar_feriados
from mercado.regras.classes import carregar_etfs
from mercado.regras.lote import TIPO_PRECO
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema

FIXTURES = Path(__file__).parents[2] / "fixtures" / "cotahist"
ETFS = carregar_etfs()
Montar = Callable[..., tuple[CotahistFonte, list[str]]]


def _registros(nome: str, carga_id: str = "c0") -> pl.DataFrame:
    """Registros 01 de uma fixture com o `carga_id` do bruto, como `CotahistFonte` monta."""
    return ler_cotahist(FIXTURES / nome).registros.with_columns(carga_id=pl.lit(carga_id))


@pytest.fixture(scope="module")
def anual() -> dict[str, pl.DataFrame]:
    return normalizar_registros(_registros("COTAHIST_A2024.TXT"), ETFS)


@pytest.fixture(scope="module")
def diario_registros() -> pl.DataFrame:
    return _registros("COTAHIST_D08102026.TXT")


@pytest.fixture(scope="module")
def diario(diario_registros: pl.DataFrame) -> dict[str, pl.DataFrame]:
    return normalizar_registros(diario_registros, ETFS)


# --- arquivos e precedência -------------------------------------------------------------------


def test_nomes_e_urls_dos_arquivos_b3() -> None:
    assert ArquivoB3.anual(2024).nome == "COTAHIST_A2024.ZIP"
    assert ArquivoB3.mensal(2026, 9).nome == "COTAHIST_M092026.ZIP"
    assert ArquivoB3.diario(date(2026, 10, 8)).url == (
        "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_D08102026.ZIP"
    )
    for arquivo in (ArquivoB3.anual(2024), ArquivoB3.mensal(2026, 9), ArquivoB3.diario(date(2026, 10, 8))):
        assert ArquivoB3.do_nome(arquivo.nome) == arquivo
    assert ArquivoB3.do_nome("cotahist_a2024.txt") == ArquivoB3.anual(2024)
    assert ArquivoB3.do_nome("COTAHIST_A24.ZIP") is None
    assert ArquivoB3.do_nome("outro.zip") is None
    assert ArquivoB3.do_nome("COTAHIST_M132026.ZIP") is None  # casa o padrão, mas o mês não existe
    assert ArquivoB3.do_nome("COTAHIST_D31022026.ZIP") is None  # 31/02 não existe


@pytest.mark.parametrize(
    ("ano", "mes", "dia", "tipo"),
    [
        (2024, 5, 0, "A"),  # anual com mês
        (2024, 0, 0, "M"),  # mensal sem mês
        (2024, 13, 0, "M"),
        (2024, 5, 3, "M"),  # mensal com dia
        (2026, 2, 30, "D"),  # data inexistente
        (2026, 0, 0, "D"),
        (24, 0, 0, "A"),  # ano sem 4 dígitos
        (2024, 0, 0, "X"),
    ],
)
def test_arquivo_b3_recusa_combinacoes_sem_arquivo_na_b3(ano: int, mes: int, dia: int, tipo: str) -> None:
    with pytest.raises(ValueError, match="ArquivoB3"):
        ArquivoB3(ano, mes, dia, tipo)  # type: ignore[arg-type]


def test_precedencia_anual_mensal_diario() -> None:
    a2024 = ArquivoB3.anual(2024)
    d2024 = ArquivoB3.diario(date(2024, 12, 30))
    m092026 = ArquivoB3.mensal(2026, 9)
    d_set = ArquivoB3.diario(date(2026, 9, 30))
    d_out = ArquivoB3.diario(date(2026, 10, 8))
    assert selecionar_por_precedencia([d_out, d_set, m092026, d2024, a2024]) == [a2024, m092026, d_out]


# --- normalização -----------------------------------------------------------------------------


def test_pregoes_por_ano_da_fixture(anual: dict[str, pl.DataFrame], diario: dict[str, pl.DataFrame]) -> None:
    assert anual["pregoes"].height == 251
    assert anual["pregoes"]["data"].is_sorted()
    assert diario["pregoes"]["data"].to_list() == [date(2026, 10, 8)]


def test_preco_de_ativo_com_fatcot_1000_por_unidade(anual: dict[str, pl.DataFrame]) -> None:
    fnam = anual["precos"].filter(pl.col("ticker") == "FNAM11").sort("data").row(0, named=True)
    assert fnam["fatcot"] == 1000
    assert fnam["medio"] == Decimal("0.00033")
    assert fnam["quantidade"] == 715000  # QUATOT já vem em unidades
    assert fnam["vol_financeiro"] == Decimal("242.21")  # VOLTOT já vem em reais (centavos)


def test_precos_tem_tipos_decimais_e_chave_unica(anual: dict[str, pl.DataFrame]) -> None:
    precos = anual["precos"]
    assert precos.schema["fechamento"] == TIPO_PRECO
    assert precos.schema["vol_financeiro"] == pl.Decimal(18, 2)
    assert precos.schema["data"] == pl.Date
    assert not precos.select("data", "ticker").is_duplicated().any()
    petr4 = precos.filter((pl.col("ticker") == "PETR4") & (pl.col("data") == date(2024, 1, 2))).row(0, named=True)
    assert (petr4["abertura"], petr4["maxima"], petr4["minima"], petr4["medio"], petr4["fechamento"]) == (
        Decimal("37.44"),
        Decimal("37.89"),
        Decimal("37.40"),
        Decimal("37.66"),
        Decimal("37.78"),
    )
    assert (petr4["oferta_compra"], petr4["oferta_venda"]) == (Decimal("37.75"), Decimal("37.78"))
    assert (petr4["negocios"], petr4["quantidade"], petr4["vol_financeiro"]) == (
        39280,
        24043800,
        Decimal("905513838.00"),
    )
    assert petr4["isin"] == "BRPETRACNPR6"
    assert petr4["classe"] == "acao"


def test_precos_so_do_mercado_a_vista_e_fracionario(anual: dict[str, pl.DataFrame]) -> None:
    assert set(anual["precos"]["tpmerc"].unique()) == {"010", "020"}
    assert anual["precos"].filter(pl.col("ticker").str.starts_with("PETR4T")).height == 0  # termo fora


def test_classes_da_fixture_diaria(diario: dict[str, pl.DataFrame]) -> None:
    classes = dict(diario["precos"].select("ticker", "classe").iter_rows())
    assert classes == {
        "AAPL34": "bdr",
        "BBDC9": "outro",
        "BOVA11": "etf",
        "BRAV3": "acao",
        "FNAM11": "fundo",
        "HGLG11": "fii",
        "IBOV11": "outro",
        "IVVB11": "etf",
        "JURO11": "fundo",
        "KDIF11": "fundo",
        "KNCA11": "fundo",
        "PETR3": "acao",
        "PETR4": "acao",
        "PETR4F": "acao",
        "VALE3": "acao",
        "XPML11": "fii",
    }


def test_fracionario_herda_o_codbdi_do_lote_pelo_isin() -> None:
    registros = _registros("COTAHIST_D08102026.TXT")
    hglg = registros.filter(pl.col("codneg") == "HGLG11").with_columns(
        codneg=pl.lit("HGLG11F"), tpmerc=pl.lit("020"), codbdi=pl.lit("96")
    )
    precos = normalizar_registros(pl.concat([registros, hglg]), ETFS)["precos"]
    assert dict(precos.filter(pl.col("ticker").str.starts_with("HGLG")).select("ticker", "classe").iter_rows()) == {
        "HGLG11": "fii",
        "HGLG11F": "fii",
    }


def test_fracionario_so_usa_o_codbdi_do_lote_ja_negociado_ate_o_pregao(diario_registros: pl.DataFrame) -> None:
    hglg = diario_registros.filter(pl.col("codneg") == "HGLG11")
    fracionario_antes = hglg.with_columns(
        codneg=pl.lit("HGLG11F"), tpmerc=pl.lit("020"), codbdi=pl.lit("96"), data=pl.lit(date(2026, 10, 7))
    )
    precos = normalizar_registros(pl.concat([fracionario_antes, diario_registros]), ETFS)["precos"]
    # Em 07/10 o lote ainda não tinha negociado no lote em curso: sem CODBDI 12, a cota fica "fundo".
    assert precos.filter(pl.col("ticker") == "HGLG11F")["classe"].to_list() == ["fundo"]


def test_ativo_deslistado_presente_nas_datas_em_que_negociava(anual: dict[str, pl.DataFrame]) -> None:
    soma = anual["precos"].filter(pl.col("ticker") == "SOMA3")
    assert soma.height == 147
    assert soma["data"].min() == date(2024, 1, 2)
    assert soma["data"].max() == date(2024, 7, 31)  # incorporada pela Azzas 2154


def test_toda_opcao_tem_tipo_strike_vencimento_estilo_e_objeto(
    anual: dict[str, pl.DataFrame], diario: dict[str, pl.DataFrame]
) -> None:
    for tabelas in (anual, diario):
        opcoes = tabelas["opcoes"]
        assert opcoes.height > 0
        for coluna in ("tipo", "strike", "vencimento", "estilo", "objeto_isin", "objeto_ticker"):
            assert opcoes[coluna].null_count() == 0, coluna
        assert set(opcoes["codbdi"].unique()) <= {"78", "82"}  # opções de índice (74/75) ficam fora
        assert not opcoes.select("data", "ticker").is_duplicated().any()


def test_opcao_campo_a_campo(anual: dict[str, pl.DataFrame]) -> None:
    opcao = anual["opcoes"].filter((pl.col("ticker") == "PETRC385") & (pl.col("data") == date(2024, 2, 28)))
    linha = opcao.row(0, named=True)
    assert linha["tipo"] == "call"
    assert linha["estilo"] == "americana"
    assert linha["strike"] == Decimal("37.26")
    assert linha["vencimento"] == date(2024, 3, 15)
    assert linha["objeto_isin"] == "BRPETRACNOR9"
    assert linha["objeto_ticker"] == "PETR3"
    assert linha["fechamento"] == Decimal("4.73")
    assert (linha["oferta_compra"], linha["oferta_venda"]) == (None, None)  # 0 no arquivo = sem oferta


def test_estilos_e_tipos_das_opcoes_da_fixture(anual: dict[str, pl.DataFrame], diario: dict[str, pl.DataFrame]) -> None:
    combinados = pl.concat([anual["opcoes"], diario["opcoes"]]).select("tipo", "estilo").unique()
    assert set(combinados.iter_rows()) == {("call", "americana"), ("call", "europeia"), ("put", "europeia")}
    soma = anual["opcoes"].filter(pl.col("ticker") == "SOMAA730")
    assert set(soma["objeto_ticker"]) == {"SOMA3"}  # objeto deslistado continua resolvido


def test_objeto_resolvido_pelo_mapa_de_anos_anteriores_e_nunca_pelo_futuro(diario_registros: pl.DataFrame) -> None:
    sem_objeto = diario_registros.filter(pl.col("codneg") != "BRAV3")
    brav = pl.col("objeto_isin") == "BRBRAVACNOR3"

    tabelas = normalizar_registros(sem_objeto, ETFS)
    assert tabelas["opcoes"].filter(brav)["objeto_ticker"].null_count() == tabelas["opcoes"].filter(brav).height

    def mapa(d: date) -> pl.DataFrame:
        return pl.DataFrame({"isin": ["BRBRAVACNOR3"], "data": [d], "ticker": ["BRAV3"]})

    anterior = normalizar_registros(sem_objeto, ETFS, mapa_isin_anterior=mapa(date(2026, 10, 7)))["opcoes"]
    assert set(anterior.filter(brav)["objeto_ticker"]) == {"BRAV3"}
    futuro = normalizar_registros(sem_objeto, ETFS, mapa_isin_anterior=mapa(date(2026, 10, 9)))["opcoes"]
    assert futuro.filter(brav)["objeto_ticker"].null_count() == futuro.filter(brav).height


def test_registro_repetido_so_na_especi_fica_uma_vez_com_a_marca_do_evento(diario_registros: pl.DataFrame) -> None:
    # Diário real de 05/06/2026: RBVA11 com ESPECI "CI" (DISMES 191) e "CI  ER" (DISMES 192), mesmos valores.
    hglg = diario_registros.filter(pl.col("codneg") == "HGLG11")
    sem_marca = hglg.with_columns(especi=pl.lit("CI"), dismes=pl.col("dismes") - 1)
    repetido = pl.concat([sem_marca, diario_registros])
    precos = normalizar_registros(repetido, ETFS)["precos"]
    assert precos.filter(pl.col("ticker") == "HGLG11")["especi"].to_list() == ["CI  ER"]
    assert precos.height == normalizar_registros(diario_registros, ETFS)["precos"].height


def test_registro_repetido_com_outro_isin_e_os_mesmos_valores_fica_uma_vez(diario_registros: pl.DataFrame) -> None:
    # Anual real de 2022: BIOM12F com ISIN de bônus ("BNS ORD MA") e de recibo ("ON  REC MA"), mesmos valores.
    bbdc9 = diario_registros.filter(pl.col("codneg") == "BBDC9")
    outro_isin = bbdc9.with_columns(especi=pl.lit("BNS ORD N1"), codisi=pl.lit("BRBBDCN01OR0"))
    precos = normalizar_registros(pl.concat([outro_isin, diario_registros]), ETFS)["precos"]
    assert precos.filter(pl.col("ticker") == "BBDC9").select("especi", "isin").rows() == [
        ("ON  REC N1", "BRBBDCR14OR9")
    ]


def test_registro_repetido_com_valores_diferentes_e_recusado(diario_registros: pl.DataFrame) -> None:
    hglg = diario_registros.filter(pl.col("codneg") == "HGLG11").with_columns(preult=pl.col("preult") + 1)
    with pytest.raises(ErroLayout, match="HGLG11"):
        normalizar_registros(pl.concat([diario_registros, hglg]), ETFS)


def test_fatcot_fora_dos_lotes_aceitos_e_recusado(diario_registros: pl.DataFrame) -> None:
    ruim = diario_registros.with_columns(
        fatcot=pl.when(pl.col("codneg") == "PETR4").then(3).otherwise(pl.col("fatcot"))
    )
    with pytest.raises(ErroLayout, match="FATCOT 3"):
        normalizar_registros(ruim, ETFS)


@pytest.mark.parametrize("fixture", ["anual", "diario"])
def test_tabelas_no_schema_canonico_liberadas_no_proprio_pregao(fixture: str, request: pytest.FixtureRequest) -> None:
    tabelas: dict[str, pl.DataFrame] = request.getfixturevalue(fixture)
    assert set(tabelas) == {"pregoes", "precos", "opcoes"}
    for nome, df in tabelas.items():
        validar_schema(df, nome, REGISTRO[nome].schema)
        assert df.height > 0
        assert (df["publicado_em"] == df["data"]).all()
        assert (df["liberado_em"] == df["data"]).all()
        assert df["qualidade"].unique().to_list() == ["original"]
        assert df["fonte"].unique().to_list() == ["cotahist"]
        assert df["carga_id"].unique().to_list() == ["c0"]


def test_carga_id_de_cada_linha_e_o_do_bruto_de_origem(diario_registros: pl.DataFrame) -> None:
    outro_dia = diario_registros.with_columns(data=pl.lit(date(2026, 10, 7)), carga_id=pl.lit("c9"))
    tabelas = normalizar_registros(pl.concat([outro_dia, diario_registros]), ETFS)
    for nome, df in tabelas.items():
        por_data = dict(df.select("data", "carga_id").unique().iter_rows())
        assert por_data == {date(2026, 10, 7): "c9", date(2026, 10, 8): "c0"}, nome


def test_registros_sem_carga_id_sao_recusados(diario_registros: pl.DataFrame) -> None:
    with pytest.raises(ValueError, match="carga_id"):
        normalizar_registros(diario_registros.drop("carga_id"), ETFS)


# --- integração com o armazém (transporte falso) ----------------------------------------------


def _zip(txt: Path) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(txt, txt.name)
    return buffer.getvalue()


class Relogio:
    def __init__(self) -> None:
        self.atual = datetime(2026, 10, 9, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.atual += timedelta(seconds=1)
        return self.atual


@pytest.fixture
def montar(tmp_path: Path) -> Iterator[Montar]:
    abertos: list[tuple[Armazem, Http]] = []

    def _montar(respostas: dict[str, bytes], *, desde: date = date(2026, 1, 1)) -> tuple[CotahistFonte, list[str]]:
        pedidos: list[str] = []

        def servidor(req: httpx.Request) -> httpx.Response:
            pedidos.append(str(req.url))
            corpo = respostas.get(str(req.url))
            return httpx.Response(200, content=corpo) if corpo is not None else httpx.Response(404)

        cfg = carregar_config(data_dir=tmp_path)
        http = Http(
            HttpConfig(tentativas=1, backoff_base_s=0, backoff_max_s=0, intervalo_padrao_s=0),
            transporte=httpx.MockTransport(servidor),
            dormir=lambda s: None,
        )
        armazem = Armazem(cfg, http, carga_id="c1", agora=Relogio())
        abertos.append((armazem, http))
        return CotahistFonte(armazem, feriados=carregar_feriados(), etfs=ETFS, desde=desde), pedidos

    yield _montar
    for armazem, http in abertos:
        armazem.fechar()
        http.fechar()


def test_esperados_anuais_dos_anos_fechados_e_diarios_dos_pregoes_do_ano(montar: Montar) -> None:
    fonte, _ = montar({}, desde=date(2024, 6, 1))
    esperados = fonte.esperados(date(2026, 10, 8))
    assert esperados[:2] == [ArquivoB3.anual(2024), ArquivoB3.anual(2025)]
    diarios = esperados[2:]
    assert all(a.tipo == "D" for a in diarios)
    assert len(diarios) == 193  # 187 pregões de jan–set/2026 no COTAHIST real + 6 de outubro até o dia 8
    assert ArquivoB3.diario(date(2026, 2, 16)) not in diarios  # Carnaval
    assert ArquivoB3.diario(date(2026, 7, 9)) in diarios  # 09/07 tem pregão desde 2022
    assert fonte.esperados(date(2023, 1, 1)) == []


def test_pendentes_respeitam_o_armazem_e_o_mensal_cobre_o_mes(montar: Montar) -> None:
    mensal = ArquivoB3.mensal(2026, 9)
    fonte, _ = montar({mensal.url: _zip(FIXTURES / "COTAHIST_D08102026.TXT")})
    assert fonte.baixar(ItemDownload("cotahist", mensal.url)).ok
    pendentes = {item.url: item for item in fonte.pendentes(date(2026, 10, 8))}
    assert ArquivoB3.diario(date(2026, 9, 30)).url not in pendentes  # coberto pelo mensal de setembro
    agosto = pendentes[ArquivoB3.diario(date(2026, 8, 31)).url]
    assert [alt.url for alt in agosto.alternativas] == [ArquivoB3.mensal(2026, 8).url]
    outubro = pendentes[ArquivoB3.diario(date(2026, 10, 8)).url]
    assert outubro.alternativas == ()  # mês corrente ainda não tem mensal


def test_baixar_usa_o_mensal_quando_o_diario_falha(montar: Montar) -> None:
    diario = ArquivoB3.diario(date(2026, 9, 30))
    mensal = ArquivoB3.mensal(2026, 9)
    fonte, pedidos = montar({mensal.url: b"PK"})
    item = next(i for i in fonte.pendentes(date(2026, 10, 1)) if i.url == diario.url)
    resultado = fonte.baixar(item)
    assert resultado.ok and resultado.url == mensal.url
    assert pedidos == [diario.url, mensal.url]


def test_disponiveis_so_traz_brutos_ok(montar: Montar) -> None:
    diario = ArquivoB3.diario(date(2026, 10, 8))
    fonte, _ = montar({diario.url: _zip(FIXTURES / "COTAHIST_D08102026.TXT")})
    for item in fonte.pendentes(date(2026, 10, 8))[-3:]:
        fonte.baixar(item)
    disponiveis = fonte.disponiveis()
    assert list(disponiveis) == [diario]
    assert disponiveis[diario].url == diario.url and disponiveis[diario].ok


def test_disponiveis_ignora_e_registra_bruto_ok_com_data_inexistente(
    montar: Montar, caplog: pytest.LogCaptureFixture
) -> None:
    diario = ArquivoB3.diario(date(2026, 10, 8))
    invalidos = [
        ArquivoB3.diario(date(2026, 10, 8)).url.replace(n, x)
        for n, x in (("D08102026", "M132026"), ("D08102026", "D31022026"))
    ]
    fonte, _ = montar({url: b"PK" for url in [diario.url, *invalidos]})
    for url in [diario.url, *invalidos]:
        assert fonte.baixar(ItemDownload("cotahist", url)).ok
    with caplog.at_level("WARNING", logger="mercado.fontes.cotahist"):
        disponiveis = fonte.disponiveis()
    assert list(disponiveis) == [diario]
    for url in invalidos:
        assert f"nome inesperado ignorado: {url}" in caplog.text


def test_normalizar_recusa_registro_fora_do_periodo_do_arquivo(montar: Montar) -> None:
    errado = ArquivoB3.diario(date(2026, 10, 7))  # conteúdo é do pregão 08/10
    fonte, _ = montar({errado.url: _zip(FIXTURES / "COTAHIST_D08102026.TXT")})
    resultado = fonte.baixar(ItemDownload("cotahist", errado.url))
    with pytest.raises(ErroLayout, match="fora do período"):
        fonte.normalizar({errado: resultado})
