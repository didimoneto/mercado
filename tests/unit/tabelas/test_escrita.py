import hashlib
import os
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from mercado.tabelas.escrita import (
    ParticaoInvalida,
    anos_gravados,
    caminho_particao,
    escrever_tabelas,
)
from mercado.tabelas.registro import Tabela, montar_registro
from mercado.tabelas.schemas import COLUNAS_COMUNS, TIPO_QUALIDADE, SchemaInvalido

SCHEMA = pl.Schema({"data": pl.Date(), "ticker": pl.String(), "valor": pl.Int64(), **COLUNAS_COMUNS})
REGISTRO = montar_registro(
    *(Tabela(nome, SCHEMA, chave=("data", "ticker"), particao="data") for nome in ("t", "a", "b", "precos")),
    Tabela("so_data", SCHEMA, chave=("data",), particao="data"),
)


def _df() -> pl.DataFrame:
    base = pl.DataFrame(
        {
            "data": [date(2025, 1, 3), date(2024, 12, 30), date(2024, 1, 2), date(2025, 1, 2)],
            "ticker": ["B", "A", "A", "A"],
            "valor": [4, 3, 1, 2],
        }
    )
    return _com_comuns(base)


def _com_comuns(df: pl.DataFrame) -> pl.DataFrame:
    return df.with_columns(
        publicado_em=pl.col("data"),
        liberado_em=pl.col("data"),
        qualidade=pl.lit("original", dtype=TIPO_QUALIDADE),
        fonte=pl.lit("teste"),
        carga_id=pl.lit("c1"),
    )


def _escrever(tabelas: dict[str, pl.DataFrame], raiz: Path, anos: list[int] | None = None) -> list[Path]:
    return escrever_tabelas(tabelas, raiz, anos=anos, registro=REGISTRO)


def _hash(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def _ler(raiz: Path, tabela: str, ano: int) -> pl.DataFrame | None:
    caminho = caminho_particao(raiz, tabela, ano)
    return pl.read_parquet(caminho) if caminho.is_file() else None


def _hashes(raiz: Path) -> dict[str, str]:
    return {p.relative_to(raiz).as_posix(): _hash(p) for p in raiz.rglob("*") if p.is_file()}


def test_escreve_uma_particao_por_ano_ordenada_pela_chave(tmp_path: Path) -> None:
    caminhos = _escrever({"precos": _df()}, tmp_path)
    assert [c.relative_to(tmp_path).as_posix() for c in caminhos] == [
        "precos/ano=2024/dados.parquet",
        "precos/ano=2025/dados.parquet",
    ]
    assert anos_gravados(tmp_path, "precos") == [2024, 2025]
    p2025 = _ler(tmp_path, "precos", 2025)
    assert p2025 is not None
    assert p2025["ticker"].to_list() == ["A", "B"]
    assert _ler(tmp_path, "precos", 2023) is None


def test_mesma_entrada_gera_arquivo_identico(tmp_path: Path) -> None:
    df2024 = _df().filter(pl.col("data").dt.year() == 2024)
    (c1,) = _escrever({"so_data": df2024}, tmp_path / "a")
    (c2,) = _escrever({"so_data": df2024.reverse()}, tmp_path / "b")
    assert _hash(c1) == _hash(c2)


def test_reescreve_a_particao_inteira_e_anos_pedidos_ficam_vazios(tmp_path: Path) -> None:
    _escrever({"t": _df()}, tmp_path)
    novo = _com_comuns(pl.DataFrame({"data": [date(2025, 6, 2)], "ticker": ["C"], "valor": [9]}))
    _escrever({"t": novo}, tmp_path, anos=[2024, 2025])
    p2025 = _ler(tmp_path, "t", 2025)
    p2024 = _ler(tmp_path, "t", 2024)
    assert p2025 is not None and p2025["ticker"].to_list() == ["C"]
    assert p2024 is not None and p2024.height == 0 and p2024.schema == novo.schema


def test_recusa_chave_duplicada_e_linha_fora_dos_anos_pedidos(tmp_path: Path) -> None:
    duplicado = pl.concat([_df(), _df().head(1)])
    with pytest.raises(ParticaoInvalida, match="duplicada"):
        _escrever({"t": duplicado}, tmp_path)
    with pytest.raises(ValueError, match="2024"):
        _escrever({"t": _df()}, tmp_path, anos=[2025])
    assert anos_gravados(tmp_path, "t") == []


def test_varias_tabelas_validam_todas_antes_de_gravar_qualquer_uma(tmp_path: Path) -> None:
    _escrever({"a": _df(), "b": _df()}, tmp_path, anos=[2024, 2025])
    antes = _hashes(tmp_path)
    novo = _df().with_columns(valor=pl.col("valor") * 10)
    with pytest.raises(ParticaoInvalida, match="b: .*duplicada"):
        _escrever({"a": novo, "b": pl.concat([novo, novo.head(1)])}, tmp_path, anos=[2024, 2025])
    assert _hashes(tmp_path) == antes  # "a" também ficou como estava e nenhum .tmp sobrou


def test_erro_ao_gravar_um_temporario_nao_troca_nenhuma_particao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _escrever({"a": _df(), "b": _df()}, tmp_path)
    antes = _hashes(tmp_path)
    original = pl.DataFrame.write_parquet
    gravados: list[Path] = []

    def falha_na_terceira(self: pl.DataFrame, arquivo: Path) -> None:
        if len(gravados) == 2:
            raise OSError("disco cheio")
        gravados.append(arquivo)
        original(self, arquivo)

    monkeypatch.setattr(pl.DataFrame, "write_parquet", falha_na_terceira)
    novo = _df().with_columns(valor=pl.col("valor") * 10)
    with pytest.raises(OSError, match="disco cheio"):
        _escrever({"a": novo, "b": novo}, tmp_path)
    assert len(gravados) == 2
    assert _hashes(tmp_path) == antes


def test_erro_ao_trocar_uma_particao_nao_deixa_temporario(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _escrever({"a": _df(), "b": _df()}, tmp_path)
    antes = _hashes(tmp_path)
    original = os.replace
    trocados: list[str] = []

    def falha_na_segunda(origem: Path, destino: Path) -> None:
        if len(trocados) == 1:
            raise OSError("sem permissão")
        trocados.append(Path(destino).relative_to(tmp_path).as_posix())
        original(origem, destino)

    monkeypatch.setattr(os, "replace", falha_na_segunda)
    novo = _df().with_columns(valor=pl.col("valor") * 10)
    with pytest.raises(OSError, match="sem permissão"):
        _escrever({"a": novo, "b": novo}, tmp_path)
    assert not list(tmp_path.rglob("*.tmp"))
    depois = _hashes(tmp_path)
    assert trocados == ["a/ano=2024/dados.parquet"]
    # Só a partição trocada mudou; as demais continuam como estavam (a carga seguinte corrige o ano).
    assert {p for p in antes if depois[p] != antes[p]} == set(trocados)


def test_tabela_fora_do_registro_e_recusada(tmp_path: Path) -> None:
    with pytest.raises(KeyError, match="desconhecida"):
        _escrever({"desconhecida": _df()}, tmp_path)
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("estragar", "mensagem"),
    [
        (lambda df: df.drop("liberado_em"), "faltam"),
        (lambda df: df.with_columns(extra=pl.lit(1)), "sobram"),
        (lambda df: df.with_columns(pl.col("valor").cast(pl.Int32)), "valor"),
        (lambda df: df.with_columns(qualidade=pl.lit("original")), "qualidade"),
        (lambda df: df.select(["ticker", *[c for c in df.columns if c != "ticker"]]), "ordem"),
        (lambda df: df.with_columns(liberado_em=pl.lit(None, dtype=pl.Date)), "nulos"),
        (lambda df: df.with_columns(carga_id=pl.lit(None, dtype=pl.String)), "nulos"),
        (lambda df: df.with_columns(liberado_em=pl.col("publicado_em").dt.offset_by("-1d")), "antes de publicado_em"),
    ],
)
def test_linhas_fora_do_schema_canonico_nao_gravam_nada(tmp_path: Path, estragar, mensagem: str) -> None:
    _escrever({"a": _df()}, tmp_path)
    antes = _hashes(tmp_path)
    with pytest.raises(SchemaInvalido, match=mensagem):
        _escrever({"a": _df(), "b": estragar(_df())}, tmp_path)
    assert _hashes(tmp_path) == antes


def test_particao_vazia_tem_o_schema_canonico(tmp_path: Path) -> None:
    _escrever({"a": _df().head(0)}, tmp_path, anos=[2030])
    vazia = _ler(tmp_path, "a", 2030)
    assert vazia is not None and vazia.height == 0 and vazia.schema == SCHEMA
