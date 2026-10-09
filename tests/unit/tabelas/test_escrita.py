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

CHAVES_T = {"t": ["data", "ticker"]}


def _df() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "data": [date(2025, 1, 3), date(2024, 12, 30), date(2024, 1, 2), date(2025, 1, 2)],
            "ticker": ["B", "A", "A", "A"],
            "valor": [4, 3, 1, 2],
        }
    )


def _hash(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def _ler(raiz: Path, tabela: str, ano: int) -> pl.DataFrame | None:
    caminho = caminho_particao(raiz, tabela, ano)
    return pl.read_parquet(caminho) if caminho.is_file() else None


def _hashes(raiz: Path) -> dict[str, str]:
    return {p.relative_to(raiz).as_posix(): _hash(p) for p in raiz.rglob("*") if p.is_file()}


def test_escreve_uma_particao_por_ano_ordenada_pela_chave(tmp_path: Path) -> None:
    caminhos = escrever_tabelas({"precos": _df()}, tmp_path, chaves={"precos": ["data", "ticker"]}, coluna_data="data")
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
    (c1,) = escrever_tabelas({"t": df2024}, tmp_path / "a", chaves={"t": ["data"]}, coluna_data="data")
    (c2,) = escrever_tabelas({"t": df2024.reverse()}, tmp_path / "b", chaves={"t": ["data"]}, coluna_data="data")
    assert _hash(c1) == _hash(c2)


def test_reescreve_a_particao_inteira_e_anos_pedidos_ficam_vazios(tmp_path: Path) -> None:
    escrever_tabelas({"t": _df()}, tmp_path, chaves=CHAVES_T, coluna_data="data")
    novo = pl.DataFrame({"data": [date(2025, 6, 2)], "ticker": ["C"], "valor": [9]})
    escrever_tabelas({"t": novo}, tmp_path, chaves=CHAVES_T, coluna_data="data", anos=[2024, 2025])
    p2025 = _ler(tmp_path, "t", 2025)
    p2024 = _ler(tmp_path, "t", 2024)
    assert p2025 is not None and p2025["ticker"].to_list() == ["C"]
    assert p2024 is not None and p2024.height == 0 and p2024.schema == novo.schema


def test_recusa_chave_duplicada_e_linha_fora_dos_anos_pedidos(tmp_path: Path) -> None:
    duplicado = pl.concat([_df(), _df().head(1)])
    with pytest.raises(ParticaoInvalida, match="duplicada"):
        escrever_tabelas({"t": duplicado}, tmp_path, chaves=CHAVES_T, coluna_data="data")
    with pytest.raises(ValueError, match="2024"):
        escrever_tabelas({"t": _df()}, tmp_path, chaves=CHAVES_T, coluna_data="data", anos=[2025])
    assert anos_gravados(tmp_path, "t") == []


def test_varias_tabelas_validam_todas_antes_de_gravar_qualquer_uma(tmp_path: Path) -> None:
    chaves = {"a": ["data", "ticker"], "b": ["data", "ticker"]}
    escrever_tabelas({"a": _df(), "b": _df()}, tmp_path, chaves=chaves, coluna_data="data", anos=[2024, 2025])
    antes = _hashes(tmp_path)
    novo = _df().with_columns(valor=pl.col("valor") * 10)
    with pytest.raises(ParticaoInvalida, match="b: .*duplicada"):
        escrever_tabelas(
            {"a": novo, "b": pl.concat([novo, novo.head(1)])},
            tmp_path,
            chaves=chaves,
            coluna_data="data",
            anos=[2024, 2025],
        )
    assert _hashes(tmp_path) == antes  # "a" também ficou como estava e nenhum .tmp sobrou


def test_erro_ao_gravar_um_temporario_nao_troca_nenhuma_particao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chaves = {"a": ["data", "ticker"], "b": ["data", "ticker"]}
    escrever_tabelas({"a": _df(), "b": _df()}, tmp_path, chaves=chaves, coluna_data="data")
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
        escrever_tabelas({"a": novo, "b": novo}, tmp_path, chaves=chaves, coluna_data="data")
    assert len(gravados) == 2
    assert _hashes(tmp_path) == antes


def test_erro_ao_trocar_uma_particao_nao_deixa_temporario(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    chaves = {"a": ["data", "ticker"], "b": ["data", "ticker"]}
    escrever_tabelas({"a": _df(), "b": _df()}, tmp_path, chaves=chaves, coluna_data="data")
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
        escrever_tabelas({"a": novo, "b": novo}, tmp_path, chaves=chaves, coluna_data="data")
    assert not list(tmp_path.rglob("*.tmp"))
    depois = _hashes(tmp_path)
    assert trocados == ["a/ano=2024/dados.parquet"]
    # Só a partição trocada mudou; as demais continuam como estavam (a carga seguinte corrige o ano).
    assert {p for p in antes if depois[p] != antes[p]} == set(trocados)
