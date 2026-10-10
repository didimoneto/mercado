from datetime import date
from decimal import Decimal

import polars as pl
import pytest

from mercado.tabelas.registro import REGISTRO, Tabela, Versionamento, montar_registro
from mercado.tabelas.schemas import (
    COLUNAS_COMUNS,
    INDICES,
    MACRO,
    OPCOES,
    PRECOS,
    PREGOES,
    PROVENTOS,
    QUALIDADES,
    SchemaInvalido,
    diferencas_de_schema,
    quadro,
)

SCHEMA_V = pl.Schema(
    {"cnpj": pl.String(), "dt_refer": pl.Date(), "conta": pl.String(), "versao": pl.Int32(), **COLUNAS_COMUNS}
)


def test_colunas_comuns_da_techspec() -> None:
    assert dict(COLUNAS_COMUNS) == {
        "publicado_em": pl.Date(),
        "liberado_em": pl.Date(),
        "qualidade": pl.Enum(["original", "revisado", "aproximado"]),
        "fonte": pl.String(),
        "carga_id": pl.String(),
    }
    assert QUALIDADES == ("original", "revisado", "aproximado")


@pytest.mark.parametrize("schema", [PREGOES, PRECOS, OPCOES, INDICES])
def test_schemas_do_cotahist_terminam_com_as_colunas_comuns(schema: pl.Schema) -> None:
    assert list(schema)[-len(COLUNAS_COMUNS) :] == list(COLUNAS_COMUNS)
    assert schema["data"] == pl.Date()


def test_schema_de_proventos_termina_com_as_colunas_comuns() -> None:
    assert list(PROVENTOS)[-len(COLUNAS_COMUNS) :] == list(COLUNAS_COMUNS)
    assert PROVENTOS["data_com"] == PROVENTOS["data_ex"] == pl.Date()


def test_registro_tem_as_tabelas_com_chave_e_particao() -> None:
    assert {nome: (t.chave, t.particao, t.versionamento is not None) for nome, t in REGISTRO.items()} == {
        "pregoes": (("data",), "data", False),
        "precos": (("data", "ticker"), "data", False),
        "opcoes": (("data", "ticker"), "data", False),
        "indices": (("data", "indice"), "data", False),
        "proventos": (("isin", "tipo", "data_aprovacao", "data_com", "parcela"), "data_com", False),
        "macro": (("serie", "data_ref"), "data_ref", False),
        "focus": (("indicador", "data_coleta", "data_referencia"), "data_coleta", False),
        "curva": (("data", "titulo", "vencimento"), "data", False),
        "ettj": (("data", "curva", "vertice_du"), "data", False),
        "ettj_svensson": (("data", "curva"), "data", False),
        "empresas": (("cnpj", "ticker", "id_documento"), "dt_refer", True),
        "demonstracoes": (
            ("cnpj", "tipo", "dt_refer", "demonstracao", "consolidado", "cd_conta", "periodo", "versao"),
            "dt_refer",
            True,
        ),
        "capital": (("cnpj", "tipo", "dt_refer", "versao"), "dt_refer", True),
        "eventos": (("num_protocolo",), "data_entrega", False),
        "universo": (("mes", "ticker"), "mes", False),
        "opcoes_gregas": (("data", "ticker"), "data", False),
    }
    assert REGISTRO["empresas"].versionamento == Versionamento("id_documento", documento=("cnpj",))
    for nome in ("demonstracoes", "capital"):
        assert REGISTRO[nome].versionamento == Versionamento("versao", documento=("cnpj", "tipo", "dt_refer"))
    assert all(nome == t.nome for nome, t in REGISTRO.items())


def test_registro_e_imutavel() -> None:
    with pytest.raises(TypeError):
        REGISTRO["outra"] = REGISTRO["precos"]  # type: ignore[index]


def test_tabela_versionada() -> None:
    tabela = Tabela(
        "demo",
        SCHEMA_V,
        chave=("cnpj", "dt_refer", "conta", "versao"),
        particao="dt_refer",
        versionamento=Versionamento("versao", documento=("cnpj", "dt_refer")),
    )
    assert tabela.versionamento is not None


@pytest.mark.parametrize(
    ("kwargs", "mensagem"),
    [
        ({"nome": "Demo"}, "minúsculas"),
        ({"nome": "demo-x"}, "identificador"),
        ({"schema": pl.Schema({"cnpj": pl.String(), "dt_refer": pl.Date()})}, "colunas comuns"),
        ({"chave": ("cnpj", "nao_existe")}, "fora do schema"),
        ({"chave": ()}, "fora do schema"),
        ({"particao": "cnpj"}, "Date"),
        ({"versionamento": Versionamento("conta", documento=("cnpj",))}, "inteira"),
        ({"versionamento": Versionamento("versao", documento=("cnpj", "versao"))}, "documento"),
        ({"versionamento": Versionamento("versao", documento=())}, "documento"),
        ({"versionamento": Versionamento("versao", documento=("publicado_em",))}, "documento"),
        (
            {"chave": ("cnpj", "dt_refer", "conta"), "versionamento": Versionamento("versao", documento=("cnpj",))},
            "parte da chave",
        ),
    ],
)
def test_tabela_invalida_e_recusada(kwargs: dict, mensagem: str) -> None:
    base = {
        "nome": "demo",
        "schema": SCHEMA_V,
        "chave": ("cnpj", "dt_refer", "conta", "versao"),
        "particao": "dt_refer",
        "versionamento": None,
    }
    with pytest.raises(ValueError, match=mensagem):
        Tabela(**(base | kwargs))


def test_nome_repetido_no_registro_e_recusado() -> None:
    tabela = REGISTRO["precos"]
    with pytest.raises(ValueError, match="duas vezes"):
        montar_registro(tabela, tabela)


def test_diferencas_de_schema() -> None:
    esperado = pl.Schema({"a": pl.Date(), "b": pl.Int64()})
    assert diferencas_de_schema(esperado, esperado) == []
    assert diferencas_de_schema(pl.Schema({"b": pl.Int64(), "a": pl.Date()}), esperado) == [
        "ordem das colunas ['b', 'a'] em vez de ['a', 'b']"
    ]
    assert diferencas_de_schema(pl.Schema({"a": pl.Datetime(), "c": pl.Int64()}), esperado) == [
        "faltam ['b']",
        "sobram ['c']",
        "a: Datetime(time_unit='us', time_zone=None) em vez de Date",
    ]


def test_relacoes_expostas_e_colisao_com_versoes() -> None:
    versionada = Tabela(
        "demo",
        SCHEMA_V,
        chave=("cnpj", "dt_refer", "conta", "versao"),
        particao="dt_refer",
        versionamento=Versionamento("versao", documento=("cnpj", "dt_refer")),
    )
    assert versionada.relacoes == ("demo", "demo_versoes")
    assert REGISTRO["precos"].relacoes == ("precos",)
    colide = Tabela("demo_versoes", SCHEMA_V, chave=("cnpj", "dt_refer", "conta", "versao"), particao="dt_refer")
    for ordem in ((versionada, colide), (colide, versionada)):
        with pytest.raises(ValueError, match="demo_versoes"):
            montar_registro(*ordem)


def test_quadro_poe_as_linhas_no_schema_com_fonte_e_carga() -> None:
    linhas = [("cdi", date(2024, 1, 2), Decimal("0.043739"), date(2024, 1, 2), date(2024, 1, 3), "original")]
    df = quadro(MACRO, linhas, fonte="bcb", carga_id="c1")
    assert df.schema == MACRO
    assert df.select("fonte", "carga_id").row(0) == ("bcb", "c1")
    assert quadro(MACRO, [], fonte="bcb", carga_id="c1").schema == MACRO
    sem_origem = df.drop("fonte", "carga_id")
    assert quadro(MACRO, sem_origem, fonte="ibge", carga_id="c2")["fonte"].to_list() == ["ibge"]
    with pytest.raises(SchemaInvalido, match="valor"):
        quadro(MACRO, sem_origem.with_columns(pl.col("valor").cast(pl.Float64)), fonte="ibge", carga_id="c2")
