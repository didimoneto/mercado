"""Fonte `b3_indices`: parse da matriz dia × mês do GetPortfolioDay e integração com o armazém."""

import base64
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fakes.armazem_falso import armazem_falso

from mercado.fontes.b3_indices import (
    ArquivoIndice,
    B3IndicesFonte,
    carregar_indices,
    ler_matriz,
)
from mercado.fontes.b3_json import ErroFormatoB3
from mercado.fontes.cotahist_layout import ler_cotahist
from mercado.tabelas.escrita import caminho_particao
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema

FIXTURES = Path(__file__).parents[2] / "fixtures"
IBOV_2024 = (FIXTURES / "b3" / "IBOV_2024.json").read_bytes()


def _matriz(celulas: dict[tuple[int, int], str], ano_sem_dados: bool = False) -> bytes:
    """JSON no formato do GetPortfolioDay com as células (dia, mês) -> valor pt-BR."""
    if ano_sem_dados:
        return json.dumps({"min": None, "max": None, "results": None}).encode()
    linhas = [{"day": dia, **{f"rateValue{m}": celulas.get((dia, m)) for m in range(1, 13)}} for dia in range(1, 32)]
    return json.dumps({"min": {}, "max": {}, "results": linhas}).encode()


# --- parse ---------------------------------------------------------------------------------------


def test_ibov_2024_da_fixture_tem_um_valor_por_pregao() -> None:
    valores = ler_matriz(IBOV_2024, "IBOV", 2024, "fixture")
    pregoes = set(ler_cotahist(FIXTURES / "cotahist" / "COTAHIST_A2024.TXT").registros["data"].to_list())
    assert len(valores) == 251 == len(pregoes)  # PETR4 negociou em todos os pregões de 2024
    assert {d for d, _ in valores} == pregoes
    assert valores[0] == (date(2024, 1, 2), Decimal("132696.63"))
    assert dict(valores)[date(2024, 12, 30)] == Decimal("120283.40")


def test_matriz_ignora_min_max_e_celulas_nulas() -> None:
    valores = ler_matriz(_matriz({(2, 1): "1.000,50", (31, 12): "999,00"}), "X", 2024, "t")
    assert valores == [(date(2024, 1, 2), Decimal("1000.50")), (date(2024, 12, 31), Decimal("999.00"))]


def test_ano_sem_dados_vira_zero_linhas() -> None:
    assert ler_matriz(_matriz({}, ano_sem_dados=True), "AGFS", 2010, "t") == []


@pytest.mark.parametrize(
    ("conteudo", "mensagem"),
    [
        (_matriz({(30, 2): "1,00"}), "data inexistente 30/02/2024"),
        (_matriz({(3, 1): "0,00"}), "não positivo"),
        (_matriz({(3, 1): "1.0,00"}), "pt-BR"),
        (b'{"results": [{"day": 0}]}', "day"),
        (b'{"results": {}}', "lista"),
        (b'{"outro": 1}', "results"),
        (b"[1, 2]", "results"),
        (b"<html>", "JSON"),
        (b'{"results": [{"day": 1, "rateValue1": 123.4}]}', "texto"),
    ],
)
def test_matriz_fora_do_formato_e_recusada(conteudo: bytes, mensagem: str) -> None:
    with pytest.raises(ErroFormatoB3, match=mensagem):
        ler_matriz(conteudo, "IBOV", 2024, "t")


# --- arquivos ----------------------------------------------------------------------------------


def test_url_leva_os_parametros_em_base64() -> None:
    arquivo = ArquivoIndice("IBOV", 2024)
    prefixo = "https://sistemaswebb3-listados.b3.com.br/indexStatisticsProxy/IndexCall/GetPortfolioDay/"
    assert arquivo.url.startswith(prefixo)
    assert json.loads(base64.b64decode(arquivo.url.removeprefix(prefixo))) == {
        "index": "IBOV",
        "language": "pt-br",
        "year": "2024",
    }


def test_nomes_e_caminhos_das_copias() -> None:
    fechado = ArquivoIndice("IBOV", 2024)
    datado = ArquivoIndice("IFIX", 2026, date(2026, 10, 9))
    assert fechado.nome == "IBOV/2024.json" and datado.nome == "IFIX/2026.json"
    assert ArquivoIndice.do_caminho("b3_indices/IBOV/2024.json") == fechado
    assert ArquivoIndice.do_caminho("b3_indices/IFIX/2026_2026-10-09.json") == datado
    assert ArquivoIndice.do_caminho("b3_indices/IBOV/2024.csv") is None
    assert ArquivoIndice.do_caminho("outra/IBOV/2024.json") is None


# --- integração com o armazém ------------------------------------------------------------------


def test_pendentes_anos_fechados_uma_vez_e_ano_corrente_a_cada_dia(tmp_path: Path) -> None:
    respostas = {ArquivoIndice(i, a).url: _matriz({(2, 1): "1,00"}) for i in ("IBOV", "IFIX") for a in (2025, 2026)}
    with armazem_falso(tmp_path, respostas) as m:
        fonte = B3IndicesFonte(m.armazem, indices=("IBOV", "IFIX"), desde=date(2025, 1, 1))
        ate = date(2026, 10, 9)
        pendentes = fonte.pendentes(ate)
        assert [(i.nome, i.datado) for i in pendentes] == [
            ("IBOV/2025.json", False),
            ("IBOV/2026.json", True),
            ("IFIX/2025.json", False),
            ("IFIX/2026.json", True),
        ]
        assert all(fonte.baixar(item).ok for item in pendentes)
        assert fonte.pendentes(ate) == []
        m.relogio.atual += timedelta(days=1)  # no dia seguinte, só o ano corrente pede cópia nova
        assert [i.nome for i in fonte.pendentes(ate + timedelta(days=1))] == ["IBOV/2026.json", "IFIX/2026.json"]
        assert set(fonte.disponiveis()) == {
            ArquivoIndice("IBOV", 2025),
            ArquivoIndice("IFIX", 2025),
            ArquivoIndice("IBOV", 2026, date(2026, 10, 9)),
            ArquivoIndice("IFIX", 2026, date(2026, 10, 9)),
        }


def test_disponiveis_confere_so_a_copia_que_vale_de_cada_ano(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Com três dias de cópias do ano corrente e um ano fechado que também tem cópias datadas, só a cópia que
    vale de cada (índice, ano) é conferida com o disco: a do ano fechado e a datada mais nova do corrente."""
    indices = ("IBOV", "IFIX")
    respostas = {ArquivoIndice(i, a).url: _matriz({(2, 1): "1,00"}) for i in indices for a in (2025, 2026)}
    with armazem_falso(tmp_path, respostas) as m:
        fonte = B3IndicesFonte(m.armazem, indices=indices, desde=date(2025, 1, 1))

        def baixar_dias(primeiro: datetime, dias: int) -> None:
            m.relogio.atual = primeiro
            for _ in range(dias):
                assert all(fonte.baixar(item).ok for item in fonte.pendentes(m.relogio.atual.date()))
                m.relogio.atual += timedelta(days=1)

        baixar_dias(datetime(2025, 12, 29, 15, tzinfo=UTC), 3)  # 2025 corrente: cópias datadas
        baixar_dias(datetime(2026, 1, 2, 15, tzinfo=UTC), 3)  # 2025 fechado + 2026 corrente
        conferidos: list[str] = []
        conferir = m.armazem.conferir

        def contar(linha):  # type: ignore[no-untyped-def]
            conferidos.append(linha.caminho)
            return conferir(linha)

        monkeypatch.setattr(m.armazem, "conferir", contar)
        brutos = fonte.disponiveis()
    assert set(brutos) == {
        a for i in indices for a in (ArquivoIndice(i, 2025), ArquivoIndice(i, 2026, date(2026, 1, 4)))
    }
    assert sorted(conferidos) == sorted(
        f"b3_indices/{i}/{nome}" for i in indices for nome in ("2025.json", "2026_2026-01-04.json")
    )


def test_disponiveis_cai_para_a_copia_anterior_se_a_que_vale_sumiu_do_disco(tmp_path: Path) -> None:
    arquivo = ArquivoIndice("IBOV", 2026)
    with armazem_falso(tmp_path, {arquivo.url: _matriz({(2, 1): "1,00"})}) as m:
        fonte = B3IndicesFonte(m.armazem, indices=("IBOV",), desde=date(2026, 1, 1))
        for _ in range(2):
            assert all(fonte.baixar(item).ok for item in fonte.pendentes(m.relogio.atual.date()))
            m.relogio.atual += timedelta(days=1)
        (m.cfg.raw_dir / "b3_indices" / "IBOV" / "2026_2026-10-10.json").unlink()
        assert set(fonte.disponiveis()) == {ArquivoIndice("IBOV", 2026, date(2026, 10, 9))}


def test_disponiveis_pula_copia_fora_do_formato(tmp_path: Path) -> None:
    """A cópia de hoje do ano corrente veio quebrada: vale a de ontem (como em proventos), sem bloquear o ano."""
    arquivo = ArquivoIndice("IBOV", 2026)
    boa = _matriz({(8, 10): "141.000,00"})
    with armazem_falso(tmp_path, {arquivo.url: iter([boa, b"<html>erro</html>"]).__next__}) as m:
        fonte = B3IndicesFonte(m.armazem, indices=("IBOV",), desde=date(2026, 1, 1))
        for _ in range(2):
            assert all(fonte.baixar(item).ok for item in fonte.pendentes(m.relogio.atual.date()))
            m.relogio.atual += timedelta(days=1)
        brutos = fonte.disponiveis()
        assert set(brutos) == {ArquivoIndice("IBOV", 2026, date(2026, 10, 9))}
        assert fonte.normalizar(brutos)["indices"]["data"].to_list() == [date(2026, 10, 8)]


def test_disponiveis_sem_copia_valida_devolve_a_que_vale_no_disco(tmp_path: Path) -> None:
    """Nenhuma cópia válida: vale a primeira no disco, para a carga registrar o erro e não regravar o ano."""
    arquivo = ArquivoIndice("IBOV", 2026)
    with armazem_falso(tmp_path, {arquivo.url: iter([b"<html>1</html>", b"<html>2</html>"]).__next__}) as m:
        fonte = B3IndicesFonte(m.armazem, indices=("IBOV",), desde=date(2026, 1, 1))
        for _ in range(2):
            assert all(fonte.baixar(item).ok for item in fonte.pendentes(m.relogio.atual.date()))
            m.relogio.atual += timedelta(days=1)
        assert set(fonte.disponiveis()) == {ArquivoIndice("IBOV", 2026, date(2026, 10, 10))}


def test_normalizar_recusa_mais_de_uma_copia_por_ano(tmp_path: Path) -> None:
    arquivo = ArquivoIndice("IBOV", 2026)
    with armazem_falso(tmp_path, {arquivo.url: _matriz({(2, 1): "1,00"})}) as m:
        fonte = B3IndicesFonte(m.armazem, indices=("IBOV",), desde=date(2026, 1, 1))
        [item] = fonte.pendentes(date(2026, 10, 9))
        bruto = fonte.baixar(item)
    brutos = {ArquivoIndice("IBOV", 2026, date(2026, 10, 9)): bruto, ArquivoIndice("IBOV", 2026): bruto}
    with pytest.raises(ValueError, match=r"\('IBOV', 2026\)"):
        fonte.normalizar(brutos)


def test_copia_do_ano_corrente_so_traz_pregoes_anteriores_ao_dia_da_copia(tmp_path: Path) -> None:
    arquivo = ArquivoIndice("IBOV", 2026)
    celulas = {(7, 10): "140.000,00", (8, 10): "141.000,00", (9, 10): "141.500,00"}  # 09/10: parcial
    with armazem_falso(tmp_path, {arquivo.url: _matriz(celulas)}) as m:
        fonte = B3IndicesFonte(m.armazem, indices=("IBOV",), desde=date(2026, 1, 1))
        [item] = fonte.pendentes(date(2026, 10, 9))
        assert fonte.baixar(item).ok
        df = fonte.normalizar(fonte.disponiveis())["indices"]
    assert df["data"].to_list() == [date(2026, 10, 7), date(2026, 10, 8)]


def test_normalizar_no_schema_canonico_liberado_no_proprio_pregao(tmp_path: Path) -> None:
    arquivo = ArquivoIndice("IBOV", 2024)
    with armazem_falso(tmp_path, {arquivo.url: IBOV_2024}, carga_id="carga-x") as m:
        fonte = B3IndicesFonte(m.armazem, indices=("IBOV",), desde=date(2024, 1, 1))
        resumo = carregar_indices(fonte, m.cfg.parquet_dir, date(2025, 1, 2))
        gravado = pl.read_parquet(caminho_particao(m.cfg.parquet_dir, "indices", 2024))
    assert resumo.anos_gravados == [2024] and resumo.erros == {} and resumo.linhas == 251
    assert [r.url for r in resumo.falhas] == [ArquivoIndice("IBOV", 2025).url]  # sem resposta no servidor
    validar_schema(gravado, "indices", REGISTRO["indices"].schema)
    assert gravado.height == 251
    assert (gravado["liberado_em"] == gravado["data"]).all() and (gravado["publicado_em"] == gravado["data"]).all()
    assert set(gravado["indice"]) == {"IBOV"} and set(gravado["carga_id"]) == {"carga-x"}
    assert set(gravado["qualidade"].cast(pl.String)) == {"original"}


def test_ano_com_bruto_invalido_nao_e_regravado_e_os_outros_seguem(tmp_path: Path) -> None:
    bom, ruim = ArquivoIndice("IBOV", 2024), ArquivoIndice("IBOV", 2025)
    with armazem_falso(tmp_path, {bom.url: IBOV_2024, ruim.url: b"<html>erro</html>"}) as m:
        fonte = B3IndicesFonte(m.armazem, indices=("IBOV",), desde=date(2024, 1, 1))
        resumo = carregar_indices(fonte, m.cfg.parquet_dir, date(2026, 1, 5))
        assert resumo.anos_gravados == [2024]
        assert set(resumo.erros) == {2025} and "JSON" in resumo.erros[2025]
        assert not caminho_particao(m.cfg.parquet_dir, "indices", 2025).exists()
