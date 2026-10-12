"""`BaseEm(D)` sobre tabelas sintéticas: filtro por liberado_em, versão vigente, base apta e isolamento."""

import logging
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import polars as pl
import pytest

from mercado.config import Config, carregar_config
from mercado.pit.base_em import BaseEm, BaseNaoApta
from mercado.qualidade.estado import Estado, gravar_estado
from mercado.tabelas.escrita import caminho_particao, escrever_tabelas
from mercado.tabelas.registro import REGISTRO as REGISTRO_PROJETO
from mercado.tabelas.registro import Registro, Tabela, Versionamento, montar_registro
from mercado.tabelas.schemas import COLUNAS_COMUNS, OPCOES_COM_GREGAS, TIPO_QUALIDADE, SchemaInvalido

SERIE = pl.Schema({"data": pl.Date(), "serie": pl.String(), "valor": pl.Decimal(20, 10), **COLUNAS_COMUNS})
DOCS = pl.Schema(
    {"cnpj": pl.String(), "dt_refer": pl.Date(), "conta": pl.String(), "versao": pl.Int32(), "valor": pl.Int64(),
     **COLUNAS_COMUNS}
)  # fmt: skip
REGISTRO: Registro = montar_registro(
    Tabela("serie", SERIE, chave=("data", "serie"), particao="data"),
    Tabela(
        "docs",
        DOCS,
        chave=("cnpj", "dt_refer", "conta", "versao"),
        particao="dt_refer",
        versionamento=Versionamento("versao", documento=("cnpj", "dt_refer")),
    ),
    Tabela("vazia", SERIE, chave=("data", "serie"), particao="data"),
)


def _comuns(df: pl.DataFrame, publicado: str, liberado: str) -> pl.DataFrame:
    return df.with_columns(
        publicado_em=pl.col(publicado),
        liberado_em=pl.col(liberado),
        qualidade=pl.col("qualidade").cast(TIPO_QUALIDADE) if "qualidade" in df.columns else pl.lit("original"),
        fonte=pl.lit("teste"),
        carga_id=pl.lit("c1"),
    ).with_columns(pl.col("qualidade").cast(TIPO_QUALIDADE))


def _serie() -> pl.DataFrame:
    df = pl.DataFrame(
        {
            "data": [date(2019, 12, 30), date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 3)],
            "serie": ["cdi", "cdi", "cdi", "ipca"],
            "valor": ["0.01", "0.02", "0.03", "0.5"],
            "liberado": [date(2019, 12, 30), date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 15)],
        },
        schema_overrides={"valor": pl.Decimal(20, 10)},
    )
    return _comuns(df, "data", "liberado").select(SERIE.names())


def _docs() -> pl.DataFrame:
    # ITR 3T2019 da empresa A: v1 entregue em nov/2019; v2 (reapresentação) em mar/2020, sem a conta "c3"
    # e com "c4" nova. Empresa B: só v1.
    linhas = [
        ("A", date(2019, 9, 30), "c1", 1, 10, date(2019, 11, 14), date(2019, 11, 18)),
        ("A", date(2019, 9, 30), "c2", 1, 20, date(2019, 11, 14), date(2019, 11, 18)),
        ("A", date(2019, 9, 30), "c3", 1, 30, date(2019, 11, 14), date(2019, 11, 18)),
        ("A", date(2019, 9, 30), "c1", 2, 11, date(2020, 3, 20), date(2020, 3, 23)),
        ("A", date(2019, 9, 30), "c2", 2, 21, date(2020, 3, 20), date(2020, 3, 23)),
        ("A", date(2019, 9, 30), "c4", 2, 41, date(2020, 3, 20), date(2020, 3, 23)),
        ("B", date(2019, 9, 30), "c1", 1, 99, date(2019, 11, 1), date(2019, 11, 4)),
    ]
    df = pl.DataFrame(
        linhas,
        schema={
            "cnpj": pl.String,
            "dt_refer": pl.Date,
            "conta": pl.String,
            "versao": pl.Int32,
            "valor": pl.Int64,
            "pub": pl.Date,
            "lib": pl.Date,
        },
        orient="row",
    )
    return _comuns(df, "pub", "lib").select(DOCS.names())


def _apta(cfg: Config, apta: bool = True) -> None:
    gravar_estado(
        cfg, Estado(apta=apta, carga_id="c1", ultima_carga=datetime(2026, 10, 9, tzinfo=UTC), ultimo_pregao=None)
    )


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    cfg = carregar_config(data_dir=tmp_path)
    escrever_tabelas({"serie": _serie(), "docs": _docs()}, cfg.parquet_dir, registro=REGISTRO)
    _apta(cfg)
    return cfg


@pytest.fixture
def base(cfg: Config) -> Iterator[BaseEm]:
    with BaseEm(date(2020, 1, 3), cfg=cfg, registro=REGISTRO) as b:
        yield b


def _em(cfg: Config, d: date, **kwargs: object) -> BaseEm:
    return BaseEm(d, cfg=cfg, registro=REGISTRO, **kwargs)  # type: ignore[arg-type]


# --- filtro por liberado_em -------------------------------------------------------------------


def test_views_so_trazem_o_liberado_ate_d(base: BaseEm) -> None:
    serie = base.sql("SELECT data, serie, liberado_em FROM serie ORDER BY data, serie")
    assert serie.rows() == [
        (date(2019, 12, 30), "cdi", date(2019, 12, 30)),
        (date(2020, 1, 2), "cdi", date(2020, 1, 2)),
        (date(2020, 1, 3), "cdi", date(2020, 1, 3)),
    ]  # o IPCA de 03/01 só é liberado em 15/01


def test_d_e_inclusivo_e_dia_seguinte_ve_mais(cfg: Config) -> None:
    with _em(cfg, date(2020, 1, 2)) as b:
        assert b.sql("SELECT max(liberado_em) AS m FROM serie")["m"].item() == date(2020, 1, 2)
    with _em(cfg, date(2020, 1, 15)) as b:
        assert b.sql("SELECT count(*) AS n FROM serie")["n"].item() == 4


def test_d_antes_de_tudo_devolve_tabelas_vazias_com_schema(cfg: Config) -> None:
    with _em(cfg, date(2000, 1, 3)) as b:
        vazio = b.sql("SELECT * FROM serie")
        assert vazio.height == 0
        assert vazio.columns == SERIE.names()


def test_tabela_sem_particoes_existe_vazia_com_o_schema(base: BaseEm) -> None:
    vazia = base.sql("SELECT * FROM vazia")
    assert vazia.height == 0
    assert dict(vazia.schema) == {**dict(SERIE), "qualidade": pl.String()}  # o Enum volta como texto no SQL


def test_d_precisa_ser_date(cfg: Config) -> None:
    with pytest.raises(TypeError, match="date"):
        _em(cfg, datetime(2020, 1, 3))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="date"):
        _em(cfg, "2020-01-03")  # type: ignore[arg-type]


# --- versões ----------------------------------------------------------------------------------


def _contas(b: BaseEm) -> dict[tuple[str, str], tuple[int, int]]:
    linhas = b.sql("SELECT cnpj, conta, versao, valor FROM docs").rows()
    return {(cnpj, conta): (versao, valor) for cnpj, conta, versao, valor in linhas}


def test_tabela_versionada_devolve_v1_antes_da_reapresentacao(cfg: Config) -> None:
    with _em(cfg, date(2020, 3, 20)) as b:  # v2 entregue em 20/03, liberada só em 23/03
        assert _contas(b) == {("A", "c1"): (1, 10), ("A", "c2"): (1, 20), ("A", "c3"): (1, 30), ("B", "c1"): (1, 99)}


def test_tabela_versionada_devolve_a_v2_inteira_depois(cfg: Config) -> None:
    with _em(cfg, date(2020, 3, 23)) as b:
        # A conta c3 só existia na v1: não aparece misturada com a v2.
        assert _contas(b) == {("A", "c1"): (2, 11), ("A", "c2"): (2, 21), ("A", "c4"): (2, 41), ("B", "c1"): (1, 99)}
        versoes = b.sql("SELECT DISTINCT cnpj, versao FROM docs_versoes ORDER BY ALL").rows()
        assert versoes == [("A", 1), ("A", 2), ("B", 1)]


def test_versoes_tambem_respeitam_d(cfg: Config) -> None:
    with _em(cfg, date(2019, 11, 15)) as b:
        assert b.sql("SELECT DISTINCT cnpj FROM docs_versoes").rows() == [("B",)]
        assert set(_contas(b)) == {("B", "c1")}


# --- base apta --------------------------------------------------------------------------------


def test_base_nao_apta_e_recusada(cfg: Config) -> None:
    _apta(cfg, apta=False)
    with pytest.raises(BaseNaoApta, match="não apta"):
        _em(cfg, date(2020, 1, 3))
    with _em(cfg, date(2020, 1, 3), permitir_nao_apta=True) as b:
        assert b.estado is not None and not b.estado.apta
        assert b.sql("SELECT count(*) AS n FROM serie")["n"].item() == 3


def test_base_sem_estado_e_recusada(cfg: Config) -> None:
    cfg.estado_path.unlink()
    with pytest.raises(BaseNaoApta, match="estado.json"):
        _em(cfg, date(2020, 1, 3))
    with _em(cfg, date(2020, 1, 3), permitir_nao_apta=True) as b:
        assert b.estado is None


def test_estado_invalido_e_recusado(cfg: Config, caplog: pytest.LogCaptureFixture) -> None:
    cfg.estado_path.write_text("{}")
    with pytest.raises(BaseNaoApta, match="inválido"):
        _em(cfg, date(2020, 1, 3))
    with caplog.at_level(logging.WARNING, logger="mercado.pit.base_em"):
        b = _em(cfg, date(2020, 1, 3), permitir_nao_apta=True)
    with b:
        assert b.estado is None
        assert b.motivo_nao_apta is not None and "inválido" in b.motivo_nao_apta
    assert any("inválido" in r.getMessage() for r in caplog.records)  # o motivo não se perde


@pytest.mark.parametrize(
    ("preparar", "trecho"),
    [
        (lambda c: _apta(c, apta=False), "desde a carga c1"),
        (lambda c: c.estado_path.unlink(), "não existe"),
        (lambda c: c.estado_path.write_text("{}"), "inválido"),
    ],
)
def test_permitir_nao_apta_expoe_e_loga_o_motivo(
    cfg: Config, caplog: pytest.LogCaptureFixture, preparar, trecho: str
) -> None:
    preparar(cfg)
    with caplog.at_level(logging.WARNING, logger="mercado.pit.base_em"):
        b = _em(cfg, date(2020, 1, 3), permitir_nao_apta=True)
    with b:
        assert b.motivo_nao_apta is not None and trecho in b.motivo_nao_apta
    assert [r.getMessage() for r in caplog.records if trecho in r.getMessage()]


def test_base_apta_e_aceita(base: BaseEm) -> None:
    assert base.estado is not None and base.estado.apta
    assert base.motivo_nao_apta is None


@pytest.mark.parametrize("atributo", ["d", "estado", "motivo_nao_apta"])
def test_d_e_estado_sao_somente_leitura(base: BaseEm, atributo: str) -> None:
    """As relações foram filtradas por D ao abrir: reatribuir D faria o objeto mentir sobre `sql()`."""
    with pytest.raises(AttributeError):
        setattr(base, atributo, None)
    assert base.d == date(2020, 1, 3)


# --- isolamento do SQL ------------------------------------------------------------------------


def test_so_as_relacoes_do_registro_sao_visiveis(base: BaseEm) -> None:
    assert base.relacoes == ("serie", "docs", "docs_versoes", "vazia")
    catalogo = base.sql("SELECT table_name FROM information_schema.tables ORDER BY table_name")
    assert catalogo["table_name"].to_list() == sorted(base.relacoes)


@pytest.mark.parametrize(
    "consulta",
    [
        "SELECT * FROM read_parquet('{raiz}/serie/ano=2020/dados.parquet')",
        "SELECT * FROM '{raiz}/serie/ano=2020/dados.parquet'",
        "SELECT * FROM read_csv('/etc/hostname')",
        "ATTACH '{raiz}/../mercado.duckdb' AS m",
        "COPY serie TO '{raiz}/vazou.csv'",
        "INSTALL httpfs",
        "SET enable_external_access = true",
        "SET lock_configuration = false",
        "SET python_enable_replacements = true",
    ],
)
def test_sql_nao_alcanca_arquivos_nem_muda_a_configuracao(base: BaseEm, cfg: Config, consulta: str) -> None:
    with pytest.raises(duckdb.Error):
        base.sql(consulta.format(raiz=cfg.parquet_dir))
    assert not (cfg.parquet_dir / "vazou.csv").exists()


def test_sql_nao_enxerga_variaveis_python(base: BaseEm) -> None:
    segredo = pl.DataFrame({"x": [1]})  # noqa: F841 - o DuckDB procuraria esta variável pelo nome
    with pytest.raises(duckdb.CatalogException):
        base.sql("SELECT * FROM segredo")


def test_sql_aceita_parametros(base: BaseEm) -> None:
    df = base.sql("SELECT count(*) AS n FROM serie WHERE serie = ?", ["cdi"])
    assert df["n"].item() == 3


def test_arquivo_fora_do_schema_canonico_e_recusado(cfg: Config) -> None:
    caminho = caminho_particao(cfg.parquet_dir, "serie", 2020)
    pl.read_parquet(caminho).drop("liberado_em").write_parquet(caminho)
    with pytest.raises(SchemaInvalido, match="liberado_em"):
        _em(cfg, date(2020, 1, 3))


def test_fechar_libera_a_conexao(cfg: Config) -> None:
    b = _em(cfg, date(2020, 1, 3))
    b.fechar()
    with pytest.raises(duckdb.Error):
        b.sql("SELECT 1")


# --- opções com gregas ---------------------------------------------------------------------------


def test_opcoes_com_gregas_junta_o_mesmo_pregao_e_deixa_nulas_as_series_nao_calculadas(tmp_path: Path) -> None:
    from fakes import linhas_canonicas as lc

    d1, d2 = date(2024, 3, 4), date(2024, 3, 5)
    opcoes = lc.opcoes(
        [lc.opcao(d1, "AAAAC30", "AAAA3"), lc.opcao(d2, "AAAAC30", "AAAA3"), lc.opcao(d1, "AAAAC32", "AAAA3")]
    )
    gregas_schema = REGISTRO_PROJETO["opcoes_gregas"].schema
    gregas = pl.DataFrame(
        [
            {"data": d1, "ticker": "AAAAC30", "objeto_ticker": "AAAA3", "iv": 0.31, "situacao": "calculada",
             "modelo": "black_scholes", "publicado_em": d1, "liberado_em": d1, "qualidade": "original",
             "fonte": "derivados", "carga_id": "c1"},
            {"data": d1, "ticker": "AAAAC32", "objeto_ticker": "AAAA3", "situacao": "iliquida",
             "publicado_em": d1, "liberado_em": d1, "qualidade": "revisado", "fonte": "derivados", "carga_id": "c1"},
        ],
        schema=gregas_schema,
    )  # fmt: skip
    cfg = lc.base(tmp_path, {"opcoes": opcoes, "opcoes_gregas": gregas})
    with BaseEm(d2, cfg=cfg) as b:
        df = b.opcoes("AAAA3")
        sem = b.opcoes("AAAA3", com_gregas=False)
    comuns = len(COLUNAS_COMUNS)
    assert df.columns[: len(sem.columns) - comuns] == sem.columns[:-comuns]
    assert df.columns[-comuns:] == sem.columns[-comuns:]  # colunas comuns da opção no fim
    assert df.schema == OPCOES_COM_GREGAS
    linhas = {(r["data"], r["ticker"]): r for r in df.iter_rows(named=True)}
    assert linhas[(d1, "AAAAC30")]["iv"] == 0.31
    assert linhas[(d1, "AAAAC32")]["situacao"] == "iliquida" and linhas[(d1, "AAAAC32")]["iv"] is None
    # em d2 a série negociou, mas não tem gregas: nada vem de d1
    assert linhas[(d2, "AAAAC30")]["iv"] is None and linhas[(d2, "AAAAC30")]["situacao"] is None
    assert df.height == sem.height == 3
    # a qualidade das gregas (pior insumo do cálculo) vem à parte; `qualidade` continua a da opção
    assert linhas[(d1, "AAAAC32")]["qualidade_gregas"] == "revisado"
    assert linhas[(d1, "AAAAC32")]["qualidade"] == "original"
    assert linhas[(d1, "AAAAC30")]["qualidade_gregas"] == "original"
    assert linhas[(d2, "AAAAC30")]["qualidade_gregas"] is None


@pytest.mark.parametrize("com_gregas", [True, False])
def test_opcoes_filtra_por_data(tmp_path: Path, com_gregas: bool) -> None:
    from fakes import linhas_canonicas as lc

    d1, d2, d3 = date(2024, 3, 4), date(2024, 3, 5), date(2024, 3, 6)
    curta, longa = date(2024, 3, 5), date(2024, 4, 19)
    opcoes = lc.opcoes(
        [
            lc.opcao(d1, "AAAAC30", "AAAA3", vencimento=longa),
            lc.opcao(d2, "AAAAC30", "AAAA3", vencimento=longa),
            lc.opcao(d2, "AAAAC31", "AAAA3", vencimento=curta),
            lc.opcao(d3, "AAAAC30", "AAAA3", vencimento=longa),
            lc.opcao(d2, "BBBBC30", "BBBB3", vencimento=longa),
        ]
    )
    cfg = lc.base(tmp_path, {"opcoes": opcoes})
    with BaseEm(d3, cfg=cfg) as b:
        df = b.opcoes("AAAA3", com_gregas=com_gregas, desde=d2)
        tudo = b.opcoes("AAAA3", com_gregas=com_gregas)
    assert [(r["data"], r["ticker"]) for r in df.iter_rows(named=True)] == [
        (d2, "AAAAC30"),
        (d2, "AAAAC31"),
        (d3, "AAAAC30"),
    ]
    assert tudo.height == 4
    assert df.schema == (OPCOES_COM_GREGAS if com_gregas else tudo.schema)


# --- macro ---------------------------------------------------------------------------------------


def test_macro_devolve_so_as_series_pedidas_e_ja_divulgadas(tmp_path: Path) -> None:
    cfg = carregar_config(data_dir=tmp_path)
    linhas = pl.DataFrame(
        {
            "serie": ["cdi", "cdi", "ipca", "ipca", "selic"],
            "data_ref": [date(2024, 2, 7), date(2024, 2, 8), date(2023, 12, 1), date(2024, 1, 1), date(2024, 2, 7)],
            "valor": ["0.043739", "0.043739", "0.56", "0.42", "0.043739"],
            "publicado_em": [date(2024, 2, 7), date(2024, 2, 8), date(2024, 1, 10), date(2024, 2, 8), date(2024, 2, 7)],
            "liberado_em": [date(2024, 2, 8), date(2024, 2, 9), date(2024, 1, 10), date(2024, 2, 8), date(2024, 2, 8)],
        },
        schema_overrides={"valor": REGISTRO_PROJETO["macro"].schema["valor"]},
    ).with_columns(qualidade=pl.lit("original", dtype=TIPO_QUALIDADE), fonte=pl.lit("bcb"), carga_id=pl.lit("c1"))
    escrever_tabelas({"macro": linhas}, cfg.parquet_dir)
    with BaseEm(date(2024, 2, 7), cfg=cfg, permitir_nao_apta=True) as b:
        vespera = b.macro(["ipca", "cdi"])
    with BaseEm(date(2024, 2, 8), cfg=cfg, permitir_nao_apta=True) as b:
        no_dia = b.macro(["ipca"])
    assert vespera.select("serie", "data_ref").rows() == [("ipca", date(2023, 12, 1))]
    assert no_dia.select("serie", "data_ref").rows() == [("ipca", date(2023, 12, 1)), ("ipca", date(2024, 1, 1))]
    assert no_dia.schema == REGISTRO_PROJETO["macro"].schema


def test_macro_recusa_serie_desconhecida(tmp_path: Path) -> None:
    """Nome errado não pode parecer "ainda não divulgado"."""
    cfg = carregar_config(data_dir=tmp_path)
    with BaseEm(date(2024, 2, 7), cfg=cfg, permitir_nao_apta=True) as b:
        assert b.macro([]).is_empty()
        with pytest.raises(ValueError, match="cdi_diario"):
            b.macro(["cdi", "cdi_diario"])
