"""CVM de ponta a ponta: ZIPs e documentos reais recortados -> Parquet -> `BaseEm(D)`.

Energisa DFP 2025: v1 entregue em 12/03/2026 (lida do XML do ENET), v2 e v3 em 13/03/2026 (a v3 é a do CSV; a
v2 não está no servidor falso: fica sem linhas e a v3 fica `revisado`). Bradesco DFP 2025: v1 em 05/02/2026 (sem
documento: sem linhas), v2 em 25/03/2026 (`revisado`, liberada em 26/03). O teste 6.9 da tarefa: antes e depois de
uma reapresentação, `BaseEm` devolve cada versão; e nenhuma linha traz números antes de a versão deles ser liberada.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fakes.armazem_falso import Montado, armazem_falso
from fakes.cvm_fixtures import AXIA, BRADESCO, ENERGISA, calendario, respostas

from mercado.config import Config
from mercado.fontes.cvm import ResumoDemonstracoes, carregar_anual, carregar_demonstracoes
from mercado.fontes.cvm_cadastro import CvmCadastroFonte
from mercado.fontes.cvm_demonstracoes import CvmDemonstracoesFonte
from mercado.fontes.cvm_ipe import CvmIpeFonte
from mercado.fontes.cvm_versoes import CvmVersoesFonte
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import Calendario
from mercado.tabelas.escrita import anos_gravados, caminho_particao

ATE = date(2026, 10, 10)


def _carregar_demonstracoes(m: Montado, cal: Calendario, *, baixar_versoes: bool = True) -> ResumoDemonstracoes:
    csv = CvmDemonstracoesFonte(m.armazem, cal, desde=2025)
    versoes = CvmVersoesFonte(m.armazem, cal)
    return carregar_demonstracoes(csv, versoes, m.cfg.parquet_dir, ATE, baixar_versoes=baixar_versoes)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> tuple[Config, ResumoDemonstracoes]:
    pasta = tmp_path_factory.mktemp("cvm_pit")
    anuais = (("DFP", 2025), ("ITR", 2025), ("FCA", 2025), ("FCA", 2026), ("IPE", 2025))
    cal = calendario()
    with armazem_falso(pasta, respostas(anuais=anuais, documentos=(155325,))) as m:
        resumo = _carregar_demonstracoes(m, cal)
        assert carregar_anual(CvmCadastroFonte(m.armazem, cal, desde=2025), m.cfg.parquet_dir, ATE).anos_gravados == [
            2025,
            2026,
        ]
        assert carregar_anual(CvmIpeFonte(m.armazem, cal, desde=2025), m.cfg.parquet_dir, ATE).anos_gravados == [2025]
        return m.cfg, resumo


def _fluxo_financiamento(cfg: Config, d: date, cnpj: str = ENERGISA) -> list[tuple[int, Decimal, str]]:
    with BaseEm(d, cfg=cfg, permitir_nao_apta=True) as b:
        contas = b.demonstracoes(cnpj).filter(
            (pl.col("dt_refer") == date(2025, 12, 31)) & pl.col("consolidado") & (pl.col("cd_conta") == "6.03.02")
        )
    return contas.select("versao", "vl_conta", "qualidade").rows()


def test_resumo_da_carga(base: tuple[Config, ResumoDemonstracoes]) -> None:
    _, resumo = base
    assert resumo.anos_gravados == [2025]
    assert list(resumo.erros) == [2026]  # DFP/ITR 2026 sem fixture: o ano não é regravado, a carga segue
    assert resumo.baixadas_versoes == 1 and len(resumo.falhas_versoes) == 2  # Energisa v1 ok; v2 e Bradesco v1: 404
    assert resumo.versoes.lidas == 1 and resumo.versoes_revisadas == 2


def test_base_em_devolve_a_versao_vigente_antes_e_depois_da_reapresentacao(
    base: tuple[Config, ResumoDemonstracoes],
) -> None:
    cfg, _ = base
    assert _fluxo_financiamento(cfg, date(2026, 3, 12)) == []  # entregue em 12/03: liberada só no pregão seguinte
    assert _fluxo_financiamento(cfg, date(2026, 3, 13)) == [(1, Decimal("-5632201"), "original")]  # a original (XML)
    # a v3 (CSV), `revisado` porque a v2 (entregue antes dela) não foi recuperada
    assert _fluxo_financiamento(cfg, date(2026, 3, 16)) == [(3, Decimal("-8382460"), "revisado")]


def test_versao_sem_documento_fica_de_fora_e_a_seguinte_vira_revisado(
    base: tuple[Config, ResumoDemonstracoes],
) -> None:
    cfg, _ = base
    with BaseEm(date(2026, 3, 16), cfg=cfg, permitir_nao_apta=True) as b:
        versoes = b.sql(
            "SELECT versao, id_doc, qualidade, fonte, min(publicado_em) AS publicado, min(liberado_em) AS liberado "
            "FROM demonstracoes_versoes WHERE cnpj = ? AND dt_refer = DATE '2025-12-31' GROUP BY ALL ORDER BY versao",
            [ENERGISA],
        ).rows()
    assert versoes == [
        (1, 155325, "original", "cvm_versoes", date(2026, 3, 12), date(2026, 3, 13)),
        (3, 155361, "revisado", "cvm_demonstracoes", date(2026, 3, 13), date(2026, 3, 16)),
    ]
    # Bradesco: a v1 (05/02) não foi recuperada; antes da v2 o documento não existe em D (nada antecipado)
    for d in (date(2026, 2, 6), date(2026, 3, 20), date(2026, 3, 25)):
        assert _fluxo_financiamento(cfg, d, BRADESCO) == [], d
        with BaseEm(d, cfg=cfg, permitir_nao_apta=True) as b:
            assert b.demonstracoes(BRADESCO).filter(pl.col("dt_refer") == date(2025, 12, 31)).is_empty(), d
    with BaseEm(date(2026, 3, 26), cfg=cfg, permitir_nao_apta=True) as b:
        bradesco = b.demonstracoes("60.746.948/0001-12").filter(pl.col("dt_refer") == date(2025, 12, 31))
        assert set(bradesco["versao"]) == {2}
        assert set(bradesco["qualidade"]) == {"revisado"}


def _gravadas(cfg: Config, tabela: str) -> pl.DataFrame:
    return pl.concat(
        pl.read_parquet(caminho_particao(cfg.parquet_dir, tabela, ano))
        for ano in anos_gravados(cfg.parquet_dir, tabela)
    )


@pytest.mark.parametrize("tabela", ["demonstracoes", "capital"])
def test_nenhuma_linha_traz_numeros_antes_da_liberacao_da_versao_deles(
    base: tuple[Config, ResumoDemonstracoes], tabela: str
) -> None:
    """Regressão do lookahead (ADR 0006): cada linha é da versão cujos números carrega, com o ID_DOC e a data de
    entrega dessa versão no índice; as do CSV são da última versão do documento; e a liberação é o pregão seguinte
    à entrega. Uma linha com números de uma versão posterior na data de uma anterior quebra uma dessas igualdades."""
    cfg, _ = base
    cal = calendario()
    with armazem_falso(cfg.data_dir, respostas(anuais=(("DFP", 2025), ("ITR", 2025)))) as m:
        csv = CvmDemonstracoesFonte(m.armazem, cal, desde=2025)
        indice = csv.indice(csv.disponiveis())
    linhas = _gravadas(cfg, tabela)
    assert not linhas.is_empty()
    documento = ["cnpj", "tipo", "dt_refer"]
    conferidas = linhas.join(
        indice.with_columns(pl.col("versao").max().over(documento).alias("_ultima")),
        on=[*documento, "versao"],
        how="left",
    )
    assert conferidas.filter(pl.col("id_doc_right").is_null()).is_empty()  # toda versão gravada está no índice
    assert conferidas.filter(pl.col("id_doc") != pl.col("id_doc_right")).is_empty()
    assert conferidas.filter(pl.col("publicado_em") != pl.col("dt_receb")).is_empty()
    assert conferidas.filter(
        (pl.col("fonte") == "cvm_demonstracoes") & (pl.col("versao") != pl.col("_ultima"))
    ).is_empty()
    assert all(
        lib == cal.proximo_pregao(pub) for pub, lib in conferidas.select("publicado_em", "liberado_em").unique().rows()
    )


def test_capital_versionado_junto_com_as_demonstracoes(base: tuple[Config, ResumoDemonstracoes]) -> None:
    cfg, _ = base
    with BaseEm(date(2026, 3, 13), cfg=cfg, permitir_nao_apta=True) as b:
        consulta = "SELECT versao, escala_qtd, qtd_on FROM capital WHERE cnpj = ? AND dt_refer = DATE '2025-12-31'"
        assert b.sql(consulta, [ENERGISA]).rows() == [(1, "UNIDADE", 975954372)]


def test_troca_de_ticker_via_base_em(base: tuple[Config, ResumoDemonstracoes]) -> None:
    cfg, _ = base
    consulta = "SELECT ticker FROM empresas WHERE cnpj = ? ORDER BY ticker"
    with BaseEm(date(2026, 7, 31), cfg=cfg, permitir_nao_apta=True) as b:
        assert [t for (t,) in b.sql(consulta, [AXIA]).rows()] == ["ELET3", "ELET5", "ELET6"]
    with BaseEm(date(2026, 8, 3), cfg=cfg, permitir_nao_apta=True) as b:
        assert [t for (t,) in b.sql(consulta, [AXIA]).rows()] == ["AXIA3", "AXIA7"]
        assert b.sql("SELECT count(DISTINCT id_documento) FROM empresas_versoes WHERE cnpj = ?", [AXIA]).item() == 2


def test_eventos_liberados_no_pregao_seguinte_a_entrega(base: tuple[Config, ResumoDemonstracoes]) -> None:
    cfg, _ = base
    cal = calendario()
    with BaseEm(date(2025, 12, 31), cfg=cfg, permitir_nao_apta=True) as b:
        todos = b.eventos(date(2025, 1, 1))
    assert todos.height == 44
    entrega = todos["data_entrega"].min()
    assert entrega is not None
    with BaseEm(entrega, cfg=cfg, permitir_nao_apta=True) as b:
        assert b.eventos(date(2025, 1, 1)).filter(pl.col("data_entrega") == entrega).is_empty()
    with BaseEm(cal.proximo_pregao(entrega), cfg=cfg, permitir_nao_apta=True) as b:
        assert not b.eventos(entrega).filter(pl.col("data_entrega") == entrega).is_empty()
        assert b.eventos(cal.proximo_pregao(entrega)).filter(pl.col("data_entrega") == entrega).is_empty()


def test_carga_repetida_gera_parquets_identicos(base: tuple[Config, ResumoDemonstracoes]) -> None:
    """Outra carga (outro `carga_id`) sobre os mesmos brutos regrava as mesmas partições, byte a byte."""
    cfg, _ = base
    antes = {p: p.read_bytes() for p in sorted(cfg.parquet_dir.rglob("*.parquet"))}
    cal = calendario()
    with armazem_falso(
        cfg.data_dir, respostas(anuais=(("DFP", 2025), ("ITR", 2025)), documentos=(155325,)), carga_id="c2"
    ) as m:
        _carregar_demonstracoes(m, cal, baixar_versoes=False)
    depois = {p: p.read_bytes() for p in sorted(cfg.parquet_dir.rglob("*.parquet"))}
    assert depois == antes


def test_ano_que_falha_na_escrita_nao_entra_nos_contadores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """O diagnóstico de um ano só soma no resumo depois que a partição é gravada: se a escrita falha, o ano fica em
    `erros` e as versões lidas, as revisadas e os contadores do CSV não contam."""

    def falha(*_args: object, **_kwargs: object) -> None:
        raise OSError("disco cheio")

    monkeypatch.setattr("mercado.fontes.cvm.escrever_tabelas", falha)
    with armazem_falso(tmp_path, respostas(anuais=(("DFP", 2025), ("ITR", 2025)), documentos=(155325,))) as m:
        resumo = _carregar_demonstracoes(m, calendario())
    assert resumo.anos_gravados == [] and resumo.erros[2025] == "disco cheio"
    assert resumo.versoes.lidas == 0 and resumo.versoes.erros == {} and resumo.versoes_revisadas == 0
    assert (resumo.csv.sem_indice, resumo.csv.contas_repetidas, resumo.linhas) == (0, 0, 0)
