"""Teste de propriedade anti-lookahead (ADR 0007): nenhuma relação de `BaseEm(D)` vê o que foi liberado depois de D.

A base sintética é gerada a partir do schema de **toda** tabela do registro do projeto (mais uma tabela
versionada só de teste, com poucos documentos para garantir reapresentações), então uma tabela nova entra no
teste sem que ele seja editado. Para cada D sorteado em cada Split (ADR 0002), cada relação exposta é comparada com a
referência calculada aqui em polars: só linhas com `liberado_em <= D` e, nas versionadas, só a maior
versão liberada de cada documento.
"""

import inspect
import random
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from polars.testing import assert_frame_equal

from mercado.config import Config, carregar_config
from mercado.pit import base_em as modulo_base_em
from mercado.pit.base_em import BaseEm
from mercado.qualidade.estado import Estado, gravar_estado
from mercado.tabelas.escrita import escrever_tabelas
from mercado.tabelas.registro import REGISTRO, SUFIXO_VERSOES, Tabela, Versionamento, montar_registro
from mercado.tabelas.schemas import COLUNAS_COMUNS, SERIES_MACRO

# ADR 0002. O Paper trading vai até o fim dos dados sintéticos.
SPLITS = {
    "treino": (date(2012, 1, 1), date(2019, 12, 31)),
    "validacao": (date(2020, 1, 1), date(2022, 12, 31)),
    "teste": (date(2023, 1, 1), date(2025, 12, 31)),
    "paper_trading": (date(2026, 7, 1), date(2027, 12, 31)),
}
INICIO, FIM = date(2009, 1, 1), date(2028, 6, 30)  # datas sintéticas: antes e depois de todos os Splits
LINHAS_POR_TABELA = 600
VOCABULARIO = ("AAAA3", "BBBB4", "CCCC11", "DDDD3")  # poucos valores: chaves e documentos se repetem
# Colunas de texto com valores fechados: o leitor recusa valor fora deles (ex.: `BaseEm.macro`).
VOCABULARIO_DA_COLUNA = {("macro", "serie"): SERIES_MACRO[:4]}

VERSIONADA_TESTE = Tabela(
    "versionada_teste",
    pl.Schema(
        {
            "cnpj": pl.String(),
            "dt_refer": pl.Date(),
            "conta": pl.String(),
            "versao": pl.Int32(),
            "valor": pl.Decimal(18, 2),
            **COLUNAS_COMUNS,
        }
    ),
    chave=("cnpj", "dt_refer", "conta", "versao"),
    particao="dt_refer",
    versionamento=Versionamento("versao", documento=("cnpj", "dt_refer")),
)
REGISTRO_TESTE = montar_registro(*REGISTRO.values(), VERSIONADA_TESTE)


# --- base sintética a partir dos schemas ------------------------------------------------------


def _data(rng: random.Random, inicio: date = INICIO, fim: date = FIM) -> date:
    return inicio + timedelta(days=rng.randrange((fim - inicio).days + 1))


def _valor(tipo: pl.DataType, rng: random.Random, vocabulario: tuple[str, ...] = VOCABULARIO) -> Any:
    if tipo == pl.Date():
        return _data(rng)
    if tipo == pl.String():
        return rng.choice(vocabulario)
    if isinstance(tipo, pl.Enum):
        return rng.choice(tipo.categories.to_list())
    if isinstance(tipo, pl.Decimal):
        return Decimal(rng.randrange(10**6)).scaleb(-(tipo.scale or 0))
    if tipo.is_integer():
        return rng.randint(1, 3)
    if tipo.is_float():
        return rng.random()
    if tipo == pl.Boolean():
        return rng.random() < 0.5
    raise NotImplementedError(f"gerador sintético sem suporte ao tipo {tipo}: acrescente-o aqui")


def _valor_da_coluna(tabela: Tabela, coluna: str, rng: random.Random) -> Any:
    tipo = tabela.schema[coluna]
    if tabela.chave == (coluna,) and tipo.is_integer():
        return rng.randrange(
            10**9
        )  # chave inteira sozinha (ex.: `eventos.num_protocolo`): poucos valores repetiriam tudo
    return _valor(tipo, rng, VOCABULARIO_DA_COLUNA.get((tabela.nome, coluna), VOCABULARIO))


def linhas_sinteticas(tabela: Tabela, rng: random.Random, n: int = LINHAS_POR_TABELA) -> pl.DataFrame:
    """`n` linhas aleatórias no schema canônico de `tabela` (sem chave repetida), liberadas em todo o período."""
    proprias = [c for c in tabela.schema if c not in COLUNAS_COMUNS]
    linhas = []
    for _ in range(n):
        linha = {c: _valor_da_coluna(tabela, c, rng) for c in proprias}
        publicado = _data(rng)
        linha |= {
            "publicado_em": publicado,
            "liberado_em": publicado + timedelta(days=rng.choice([0, 0, 1, 3, 30, 400])),
            "qualidade": rng.choice(COLUNAS_COMUNS["qualidade"].categories.to_list()),
            "fonte": "sintetica",
            "carga_id": "c1",
        }
        linhas.append(linha)
    df = pl.DataFrame(linhas, schema=tabela.schema)
    return df.unique(list(tabela.chave), keep="first", maintain_order=True)


@pytest.fixture(scope="module")
def base_sintetica(tmp_path_factory: pytest.TempPathFactory) -> tuple[Config, dict[str, pl.DataFrame]]:
    cfg = carregar_config(data_dir=tmp_path_factory.mktemp("base_sintetica"))
    rng = random.Random(20261009)
    tabelas = {t.nome: linhas_sinteticas(t, rng) for t in REGISTRO_TESTE.values()}
    escrever_tabelas(tabelas, cfg.parquet_dir, registro=REGISTRO_TESTE)
    gravar_estado(
        cfg, Estado(apta=True, carga_id="c1", ultima_carga=datetime(2026, 10, 9, tzinfo=UTC), ultimo_pregao=None)
    )
    return cfg, tabelas


# --- referência e violações -------------------------------------------------------------------


def referencia(tabela: Tabela, linhas: pl.DataFrame, d: date) -> dict[str, pl.DataFrame]:
    """O que cada relação de `tabela` deve mostrar em D."""
    liberadas = linhas.filter(pl.col("liberado_em") <= d)
    if tabela.versionamento is None:
        return {tabela.nome: liberadas}
    versao = pl.col(tabela.versionamento.coluna)
    vigentes = liberadas.filter(versao == versao.max().over(tabela.versionamento.documento))
    return {tabela.nome: vigentes, tabela.nome + SUFIXO_VERSOES: liberadas}


def _ordenado(df: pl.DataFrame, tabela: Tabela) -> pl.DataFrame:
    return df.cast(dict(tabela.schema)).sort(list(tabela.chave))


# Chamada de cada método público de leitura, com argumentos que existem na base sintética. Um método
# novo precisa entrar aqui (ver `test_todo_metodo_publico_de_leitura_esta_coberto`).
CHAMADAS: list[tuple[str, Callable[[BaseEm], pl.DataFrame]]] = [
    ("precos", lambda b: b.precos()),
    ("precos", lambda b: b.precos(tickers=list(VOCABULARIO[:2]), desde=date(2015, 1, 1))),
    ("precos", lambda b: b.precos(ajustado=True)),
    ("opcoes", lambda b: b.opcoes(VOCABULARIO[0], com_gregas=False)),
    ("opcoes", lambda b: b.opcoes(VOCABULARIO[0])),
    ("proventos", lambda b: b.proventos()),
    ("demonstracoes", lambda b: b.demonstracoes(VOCABULARIO[0])),
    ("indicadores", lambda b: b.indicadores()),
    ("eventos", lambda b: b.eventos(INICIO)),
    ("macro", lambda b: b.macro(list(VOCABULARIO_DA_COLUNA[("macro", "serie")]))),
    ("universo", lambda b: b.universo()),
]
NAO_LEITURA = {"sql", "fechar", "relacoes", "d", "estado", "motivo_nao_apta"}


def violacoes(base: BaseEm, tabelas: dict[str, pl.DataFrame], d: date) -> list[str]:
    """Toda diferença entre o que `base` expõe em D e a referência (vazia = sem lookahead)."""
    problemas = []
    catalogo = set(base.sql("SELECT table_name FROM information_schema.tables")["table_name"])
    esperadas = {r for t in REGISTRO_TESTE.values() for r in t.relacoes}
    if catalogo != esperadas:
        problemas.append(f"relações expostas {sorted(catalogo)} em vez de {sorted(esperadas)}")
    for tabela in REGISTRO_TESTE.values():
        for relacao, esperado in referencia(tabela, tabelas[tabela.nome], d).items():
            maximo = base.sql(f'SELECT max(liberado_em) AS m FROM "{relacao}"')["m"].item()
            if maximo is not None and maximo > d:
                problemas.append(f"{relacao}: max(liberado_em) {maximo} > {d}")
            obtido = base.sql(f'SELECT * FROM "{relacao}"')
            try:
                assert_frame_equal(_ordenado(obtido, tabela), _ordenado(esperado, tabela))
            except AssertionError as erro:
                problemas.append(f"{relacao}: difere da referência em {d}: {erro}")
    for nome, chamada in CHAMADAS:
        try:
            resultado = chamada(base)
        except NotImplementedError:
            continue
        maximo = resultado["liberado_em"].max()
        if maximo is not None and maximo > d:  # type: ignore[operator]
            problemas.append(f"{nome}(): max(liberado_em) {maximo} > {d}")
    return problemas


# --- propriedades -----------------------------------------------------------------------------


@pytest.mark.parametrize("split", list(SPLITS))
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(dados=st.data())
def test_nenhuma_relacao_ve_dado_liberado_depois_de_d(
    base_sintetica: tuple[Config, dict[str, pl.DataFrame]], split: str, dados: st.DataObject
) -> None:
    cfg, tabelas = base_sintetica
    d = dados.draw(st.dates(*SPLITS[split]), label="D")
    with BaseEm(d, cfg=cfg, registro=REGISTRO_TESTE) as base:
        assert violacoes(base, tabelas, d) == []


def test_base_sintetica_cobre_toda_tabela_registrada_dos_dois_lados_de_d(
    base_sintetica: tuple[Config, dict[str, pl.DataFrame]],
) -> None:
    _, tabelas = base_sintetica
    assert set(tabelas) == set(REGISTRO) | {VERSIONADA_TESTE.nome}
    for nome, df in tabelas.items():
        for inicio, fim in SPLITS.values():
            assert df.filter(pl.col("liberado_em") < inicio).height > 0, nome
            assert df.filter(pl.col("liberado_em") > fim).height > 0, nome
    versoes = tabelas[VERSIONADA_TESTE.nome].group_by("cnpj", "dt_refer").agg(pl.col("versao").n_unique())
    assert versoes.filter(pl.col("versao") > 1).height > 0  # há documentos reapresentados


def test_todo_metodo_publico_de_leitura_esta_coberto() -> None:
    publicos = {n for n, _ in inspect.getmembers(BaseEm) if not n.startswith("_")}
    assert publicos - NAO_LEITURA == {nome for nome, _ in CHAMADAS}


def test_a_propriedade_detecta_uma_base_sem_filtro(
    base_sintetica: tuple[Config, dict[str, pl.DataFrame]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Teste do teste: se o filtro por liberado_em sumisse, `violacoes` acusaria."""
    cfg, tabelas = base_sintetica
    monkeypatch.setattr(modulo_base_em, "_liberadas_ate", lambda dataset, _d: dataset)
    d = date(2016, 6, 15)
    with BaseEm(d, cfg=cfg, registro=REGISTRO_TESTE) as base:
        problemas = violacoes(base, tabelas, d)
    assert any("precos(): max(liberado_em)" in p for p in problemas)
    assert {p.split(":")[0] for p in problemas if "max(liberado_em)" in p} >= {
        r for t in REGISTRO_TESTE.values() for r in t.relacoes
    }


def test_a_propriedade_detecta_versao_errada(
    base_sintetica: tuple[Config, dict[str, pl.DataFrame]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Teste do teste: escolher a menor versão em vez da maior também é acusado."""
    cfg, tabelas = base_sintetica
    original = modulo_base_em.duckdb.DuckDBPyConnection.execute
    views_adulteradas: list[str] = []

    def menor_versao(self: Any, consulta: str, *args: Any) -> Any:
        # Só a criação da view versionada é adulterada; as checagens de `violacoes()` ficam intactas.
        if consulta.startswith("CREATE VIEW") and "max(" in consulta:
            views_adulteradas.append(consulta)
            consulta = consulta.replace("max(", "min(")
        return original(self, consulta, *args)

    monkeypatch.setattr(modulo_base_em.duckdb.DuckDBPyConnection, "execute", menor_versao)
    d = date(2024, 6, 15)
    with BaseEm(d, cfg=cfg, registro=REGISTRO_TESTE) as base:
        problemas = violacoes(base, tabelas, d)
    versionadas = [t for t in REGISTRO_TESTE.values() if t.versionamento is not None]
    assert len(views_adulteradas) == len(versionadas), "a view versionada deixou de ser criada pelo caminho esperado"
    assert {t.nome for t in versionadas} <= {p.split(":")[0] for p in problemas if "difere" in p}


def test_base_real_do_projeto_usa_o_mesmo_registro(tmp_path: Path) -> None:
    """Sem `registro=`, `BaseEm` expõe exatamente as tabelas de `REGISTRO` (as que o teste varre)."""
    cfg = carregar_config(data_dir=tmp_path)
    with BaseEm(date(2020, 1, 2), cfg=cfg, permitir_nao_apta=True) as base:
        assert set(base.relacoes) == {r for t in REGISTRO.values() for r in t.relacoes}
