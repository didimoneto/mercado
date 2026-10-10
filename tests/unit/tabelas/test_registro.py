import polars as pl
import pytest

from mercado.tabelas.registro import REGISTRO, Tabela, Versionamento, montar_registro
from mercado.tabelas.schemas import (
    COLUNAS_COMUNS,
    INDICES,
    OPCOES,
    PRECOS,
    PREGOES,
    PROVENTOS,
    QUALIDADES,
    diferencas_de_schema,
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
    }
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
