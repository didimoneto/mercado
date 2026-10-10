"""Cada check de qualidade: a mini-base limpa (`fakes.base_qualidade`) não dispara nada; uma fixture defeituosa
dispara o check esperado, com a severidade esperada (8.2)."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from fakes import base_qualidade as bq
from fakes import linhas_canonicas as lc

from mercado.config import Config, QualidadeConfig
from mercado.fontes.yahoo_conferencia import ConferenciaIndisponivel, ObterAjustados
from mercado.problemas import Problema, Severidade
from mercado.qualidade import checks
from mercado.qualidade.execucao import ResultadoQualidade, executar_qualidade
from mercado.raw.armazem import LinhaManifesto
from mercado.regras.calendario import Feriados, carregar_feriados
from mercado.tabelas.escrita import caminho_particao
from mercado.tabelas.registro import REGISTRO, Registro, montar_registro

AGORA = datetime(2026, 1, 5, 22, 0, tzinfo=UTC)
CRITICO, ALERTA, INFORMATIVO = Severidade.CRITICO, Severidade.ALERTA, Severidade.INFORMATIVO

Mudanca = Callable[[dict[str, pl.DataFrame]], None]


def rodar(
    tmp_path: Path,
    mudanca: Mudanca | None = None,
    *,
    manifesto: Callable[[Config], Sequence[LinhaManifesto]] | None = None,
    yahoo: Callable[[Config], ObterAjustados | None] | None = None,
    registro: Registro = bq.REGISTRO_LIMPO,
    feriados: Feriados | None = None,
    qualidade: Mapping[str, Any] | None = None,
) -> ResultadoQualidade:
    """A mini-base limpa, estragada por `mudanca`, gravada em `tmp_path` e checada."""
    tabelas = bq.tabelas_limpas()
    if mudanca is not None:
        mudanca(tabelas)
    cfg = bq.gravar(tmp_path / "dados", tabelas)
    if qualidade:
        cfg = cfg.model_copy(update={"qualidade": cfg.qualidade.model_copy(update=dict(qualidade))})
    return executar_qualidade(
        cfg,
        "c-teste",
        agora=AGORA,
        manifesto=(manifesto or bq.manifesto_limpo)(cfg),
        obter_yahoo=(yahoo or bq.yahoo_igual)(cfg),
        feriados=feriados if feriados is not None else carregar_feriados(),
        registro=registro,
    )


def do_check(resultado: ResultadoQualidade, check: str) -> list[Problema]:
    return [p for p in resultado.problemas if p.check == check]


def unico(resultado: ResultadoQualidade, check: str, severidade: Severidade) -> Problema:
    problemas = do_check(resultado, check)
    assert len(problemas) == 1, resultado.problemas
    assert problemas[0].severidade is severidade
    return problemas[0]


def trocar(tabelas: dict[str, pl.DataFrame], nome: str, funcao: Callable[[pl.DataFrame], pl.DataFrame]) -> None:
    tabelas[nome] = funcao(tabelas[nome])


# --- base limpa e registro ------------------------------------------------------------------------------


def test_base_limpa_nao_tem_nenhum_problema(tmp_path: Path) -> None:
    resultado = rodar(tmp_path)
    assert resultado.problemas == ()
    assert resultado.apta
    assert resultado.ultimo_pregao == bq.ULTIMO_PREGAO
    assert resultado.conferencia is not None and resultado.conferencia.aprovada


def test_registro_de_checks_tem_nomes_unicos_e_tabelas_do_registro() -> None:
    nomes = [c.nome for c in checks.CHECKS]
    assert len(nomes) == len(set(nomes))
    assert all(set(c.tabelas) <= set(REGISTRO) for c in checks.CHECKS)
    assert isinstance(checks.CHECKS, tuple)
    with pytest.raises(ValueError, match="duas vezes"):
        checks._nomes_unicos([*checks.CHECKS, checks.CheckPorFuncao("tabela_vazia", (), lambda ctx: [])])


def test_exemplos_consome_so_os_primeiros_itens(tmp_path: Path) -> None:
    consumidos: list[int] = []

    def itens() -> Iterator[str]:
        for i in range(1_000):
            consumidos.append(i)
            yield str(i)

    ctx = checks.Contexto(
        base=None,  # type: ignore[arg-type]
        registro=REGISTRO,
        parametros=QualidadeConfig(),
        feriados=carregar_feriados(),
        raw_dir=tmp_path,
        ultimo_pregao=None,
        cobertura=pl.DataFrame(schema=checks.SCHEMA_COBERTURA),
        pregoes_por_ano=pl.DataFrame(schema=checks.SCHEMA_PREGOES_POR_ANO),
        qualidade_por_tabela=pl.DataFrame(schema=checks.SCHEMA_QUALIDADE_POR_TABELA),
        manifesto=(),
        conferencia=None,
    )
    n = ctx.parametros.exemplos
    assert ctx.exemplos(itens()) == "; ".join(str(i) for i in range(n))
    assert len(consumidos) == n
    assert ctx.exemplos(iter(())) is None


def test_check_sem_as_tabelas_dele_nao_roda(tmp_path: Path) -> None:
    def remover_proventos(t: dict[str, pl.DataFrame]) -> None:
        t["proventos"] = t["proventos"].clear()

    resultado = rodar(tmp_path, remover_proventos)
    assert unico(resultado, "tabela_vazia", ALERTA).onde == "-/proventos"
    # sem proventos, nenhum check de proventos repete a falta deles
    assert not do_check(resultado, "emissores_sem_proventos")
    assert "check emissores_sem_proventos" not in resultado.tempos


def test_problemas_da_carga_entram_no_resultado(tmp_path: Path) -> None:
    da_carga = Problema(CRITICO, "formato_b3", "b3_indices/indices", "JSON fora do formato")
    tabelas = bq.tabelas_limpas()
    cfg = bq.gravar(tmp_path, tabelas)
    resultado = executar_qualidade(
        cfg, "c", agora=AGORA, problemas_da_carga=[da_carga], manifesto=[], registro=bq.REGISTRO_LIMPO
    )
    assert da_carga in resultado.problemas
    assert not resultado.apta


# --- cobertura e calendário -----------------------------------------------------------------------------


def test_pregao_faltando_e_critico(tmp_path: Path) -> None:
    faltando = date(2025, 7, 15)
    resultado = rodar(tmp_path, lambda t: trocar(t, "pregoes", lambda df: df.filter(pl.col("data") != faltando)))
    problema = unico(resultado, "pregoes_faltantes", CRITICO)
    assert problema.contagem == 1 and problema.trecho == "2025-07-15"
    assert not resultado.apta


def test_dias_de_semana_seguidos_sem_pregao_fora_dos_anos_de_feriados(tmp_path: Path) -> None:
    sem_feriados = Feriados({})
    tres = {date(2025, 7, 15), date(2025, 7, 16), date(2025, 7, 17)}
    resultado = rodar(
        tmp_path / "tres",
        lambda t: trocar(t, "pregoes", lambda df: df.filter(~pl.col("data").is_in(tres))),
        feriados=sem_feriados,
    )
    problema = unico(resultado, "pregoes_faltantes", CRITICO)
    assert problema.trecho == "2025-07-15 a 2025-07-17 (3 dias de semana)"
    # dois dias seguidos (como no Carnaval) não bastam sem a lista de feriados
    dois = {date(2025, 7, 15), date(2025, 7, 16)}
    resultado = rodar(
        tmp_path / "dois",
        lambda t: trocar(t, "pregoes", lambda df: df.filter(~pl.col("data").is_in(dois))),
        feriados=sem_feriados,
    )
    assert not do_check(resultado, "pregoes_faltantes")


def test_feriado_com_pregao_e_alerta(tmp_path: Path) -> None:
    natal = date(2025, 12, 25)
    resultado = rodar(
        tmp_path, lambda t: trocar(t, "pregoes", lambda df: pl.concat([df, lc.pregoes([natal])]).sort("data"))
    )
    assert unico(resultado, "feriado_com_pregao", ALERTA).trecho == "2025-12-25"


def test_ano_completo_fora_da_faixa_de_pregoes_e_critico(tmp_path: Path) -> None:
    resultado = rodar(tmp_path, qualidade={"pregoes_por_ano_minimo": 251, "pregoes_por_ano_maximo": 252})
    assert unico(resultado, "pregoes_por_ano", CRITICO).trecho == "2025: 250"
    assert resultado.pregoes_por_ano.row(0) == (2025, 250, date(2025, 1, 2), date(2025, 12, 30), True)


def test_ano_incompleto_nao_entra_na_faixa(tmp_path: Path) -> None:
    resultado = rodar(
        tmp_path,
        lambda t: trocar(t, "pregoes", lambda df: df.filter(pl.col("data") <= date(2025, 10, 8))),
        qualidade={"pregoes_por_ano_minimo": 251, "pregoes_por_ano_maximo": 252},
    )
    assert not do_check(resultado, "pregoes_por_ano")
    assert resultado.pregoes_por_ano["completo"].to_list() == [False]


def test_pregao_sem_precos_e_critico_e_sem_opcoes_e_alerta(tmp_path: Path) -> None:
    dia = date(2025, 3, 10)

    def mudar(t: dict[str, pl.DataFrame]) -> None:
        trocar(t, "precos", lambda df: df.filter(pl.col("data") != dia))
        trocar(t, "opcoes", lambda df: df.filter(pl.col("data") != dia))
        trocar(t, "opcoes_gregas", lambda df: df.filter(pl.col("data") != dia))

    resultado = rodar(tmp_path, mudar)
    assert unico(resultado, "pregao_sem_precos", CRITICO).trecho == "2025-03-10"
    assert unico(resultado, "pregao_sem_opcoes", ALERTA).contagem == 1


def test_tabela_vazia(tmp_path: Path) -> None:
    com_indices = montar_registro(*bq.REGISTRO_LIMPO.values(), REGISTRO["indices"])
    resultado = rodar(tmp_path / "indices", registro=com_indices)
    assert unico(resultado, "tabela_vazia", ALERTA).onde == "-/indices"
    resultado = rodar(tmp_path / "precos", lambda t: trocar(t, "precos", lambda df: df.clear()))
    assert unico(resultado, "tabela_vazia", CRITICO).onde == "-/precos"


def test_ano_sem_linhas_no_meio_da_cobertura(tmp_path: Path) -> None:
    antigo = lc.dividendo(
        "PETR4", date(2023, 5, 2), date(2023, 6, 2), date(2023, 6, 5), "0.40", liberado=date(2023, 5, 3)
    )
    resultado = rodar(tmp_path, lambda t: trocar(t, "proventos", lambda df: pl.concat([df, lc.proventos([antigo])])))
    problema = unico(resultado, "cobertura_com_buraco", ALERTA)
    assert (problema.onde, problema.trecho, problema.contagem) == ("teste/proventos", "2024", 1)


def test_schema_quebrado_e_critico_so_para_a_tabela(tmp_path: Path) -> None:
    tabelas = bq.tabelas_limpas()
    tabelas["pregoes"] = tabelas["pregoes"].filter(pl.col("data") != date(2025, 7, 15))
    cfg = bq.gravar(tmp_path, tabelas)
    particao = caminho_particao(cfg.parquet_dir, "opcoes", 2025)
    pl.read_parquet(particao).drop("estilo").write_parquet(particao)
    resultado = executar_qualidade(cfg, "c", agora=AGORA, manifesto=bq.manifesto_limpo(cfg), registro=bq.REGISTRO_LIMPO)
    problema = unico(resultado, "schema_da_tabela", CRITICO)
    assert problema.onde == "-/opcoes" and "estilo" in (problema.trecho or "")
    # as outras tabelas continuam checadas
    assert unico(resultado, "pregoes_faltantes", CRITICO)
    assert "opcoes" not in set(resultado.cobertura["tabela"].to_list())


# --- preços e opções ----------------------------------------------------------------------------------


def test_preco_zerado_ou_fora_da_faixa_e_alerta(tmp_path: Path) -> None:
    dia = date(2025, 4, 1)

    def zerar(df: pl.DataFrame) -> pl.DataFrame:
        alvo = (pl.col("data") == dia) & (pl.col("ticker") == "VALE3")
        zero = pl.lit(Decimal(0)).cast(df.schema["fechamento"])
        return df.with_columns(pl.when(alvo).then(zero).otherwise(pl.col("fechamento")).alias("fechamento"))

    resultado = rodar(tmp_path, lambda t: trocar(t, "precos", zerar))
    problema = unico(resultado, "precos_inconsistentes", ALERTA)
    assert (problema.contagem, problema.trecho) == (1, "2025-04-01 VALE3: 0")


def test_opcao_sem_preco_do_objeto_e_alerta(tmp_path: Path) -> None:
    sem_objeto = lc.opcao(date(2025, 5, 6), "XPTOA10", "XPTO3", vencimento=date(2026, 1, 16))
    resultado = rodar(tmp_path, lambda t: trocar(t, "opcoes", lambda df: pl.concat([df, lc.opcoes([sem_objeto])])))
    assert unico(resultado, "ativos_sem_preco", ALERTA).trecho == "2025-05-06 XPTOA10 (objeto XPTO3)"


def test_opcao_sem_ticker_do_objeto_e_alerta(tmp_path: Path) -> None:
    orfa = {**lc.opcao(date(2025, 5, 6), "AUAUJ9", "AUAU3"), "objeto_ticker": None}
    resultado = rodar(tmp_path, lambda t: trocar(t, "opcoes", lambda df: pl.concat([df, lc.opcoes([orfa])])))
    assert unico(resultado, "opcoes_sem_objeto", ALERTA).contagem == 1
    assert not do_check(resultado, "ativos_sem_preco")


def _cotas(pregoes: int, vol: str) -> list[dict[str, Any]]:
    return [
        {**lc.preco(d, "ESGU11", "100", vol=vol, classe="fundo", isin="BRESGUCTF007"), "codbdi": "14", "especi": "CI"}
        for d in bq.PREGOES_2025[:pregoes]
    ]


def test_cota_fundo_com_volume_alto_e_alerta(tmp_path: Path) -> None:
    resultado = rodar(
        tmp_path / "alto", lambda t: trocar(t, "precos", lambda df: pl.concat([df, lc.precos(_cotas(25, "2000000"))]))
    )
    problema = unico(resultado, "fundo_com_volume_alto", ALERTA)
    assert problema.trecho == "ESGU11 (BRESGUCTF007) 2025: até R$ 2.000.000/dia"
    # poucos pregões ou volume baixo não bastam
    poucos = rodar(
        tmp_path / "poucos", lambda t: trocar(t, "precos", lambda df: pl.concat([df, lc.precos(_cotas(10, "2000000"))]))
    )
    baixo = rodar(
        tmp_path / "baixo", lambda t: trocar(t, "precos", lambda df: pl.concat([df, lc.precos(_cotas(25, "5000"))]))
    )
    assert not do_check(poucos, "fundo_com_volume_alto") and not do_check(baixo, "fundo_com_volume_alto")


def test_ticker_do_fca_sem_preco_e_informativo(tmp_path: Path) -> None:
    nova = bq.linha(
        "empresas", publicado=date(2025, 5, 30), cnpj=bq.CNPJ, ticker="PETR3", id_documento=1, dt_refer=date(2025, 1, 1)
    )
    resultado = rodar(
        tmp_path, lambda t: trocar(t, "empresas", lambda df: pl.concat([df, bq.quadro("empresas", [nova])]))
    )
    assert unico(resultado, "empresas_sem_preco", INFORMATIVO).trecho == f"PETR3 ({bq.CNPJ})"


# --- proventos ----------------------------------------------------------------------------------------


def test_provento_liberado_depois_da_data_com_e_alerta(tmp_path: Path) -> None:
    def marcar(df: pl.DataFrame) -> pl.DataFrame:
        return df.with_columns(liberado_apos_data_com=pl.col("ticker") == "VALE3")

    resultado = rodar(tmp_path, lambda t: trocar(t, "proventos", marcar))
    assert unico(resultado, "provento_liberado_apos_data_com", ALERTA).contagem == 1


def test_provento_sem_preco_de_referencia_e_alerta(tmp_path: Path) -> None:
    sem_preco = lc.dividendo(
        "ABCD3", date(2025, 5, 2), date(2025, 6, 2), date(2025, 6, 3), "1", liberado=date(2025, 5, 5)
    )
    resultado = rodar(tmp_path, lambda t: trocar(t, "proventos", lambda df: pl.concat([df, lc.proventos([sem_preco])])))
    assert (
        unico(resultado, "provento_sem_preco_referencia", ALERTA).trecho
        == "ABCD3 (BRABCDACNOR0) dividendo data-com 2025-06-02"
    )


def test_emissor_sem_proventos_e_informativo(tmp_path: Path) -> None:
    resultado = rodar(tmp_path, lambda t: trocar(t, "proventos", lambda df: df.filter(pl.col("ticker") != "ITUB4")))
    problema = unico(resultado, "emissores_sem_proventos", INFORMATIVO)
    assert problema.contagem == 1 and problema.trecho == "ITUB (ITUB4, último negócio 2025-12-30)"


def test_emissor_deslistado_sem_proventos(tmp_path: Path) -> None:
    def mudar(t: dict[str, pl.DataFrame]) -> None:
        trocar(t, "proventos", lambda df: df.filter(pl.col("ticker") != "ITUB4"))
        trocar(t, "precos", lambda df: df.filter((pl.col("ticker") != "ITUB4") | (pl.col("data") < date(2025, 9, 1))))

    problema = unico(rodar(tmp_path, mudar), "emissores_sem_proventos", INFORMATIVO)
    assert "1 deslistados" in problema.descricao and problema.trecho is not None and "deslistado)" in problema.trecho


def test_ticker_fora_do_lote_padrao_nao_vira_emissor_sem_proventos(tmp_path: Path) -> None:
    """O emissor sai de `regras.classes.PADRAO_EMISSOR_DO_TICKER` (a regra com que `b3_proventos` escolhe quem
    consultar): XPTO3B não tem emissor, então não é listado como emissor sem proventos."""

    def mudar(t: dict[str, pl.DataFrame]) -> None:
        trocar(t, "proventos", lambda df: df.filter(pl.col("ticker") != "ITUB4"))
        trocar(t, "precos", lambda df: df.with_columns(ticker=pl.col("ticker").replace({"ITUB4": "XPTO3B"})))

    resultado = rodar(tmp_path, mudar)
    assert not do_check(resultado, "emissores_sem_proventos")


# --- CVM e marcações ----------------------------------------------------------------------------------


def test_versao_anterior_ausente_e_alerta_e_recuperada_e_informativo(tmp_path: Path) -> None:
    def sem_original(t: dict[str, pl.DataFrame]) -> None:
        t["demonstracoes"] = bq.quadro("demonstracoes", [bq.demonstracao(versao=2), bq.demonstracao(versao=3)])

    resultado = rodar(tmp_path / "ausente", sem_original)
    problema = unico(resultado, "versoes_cvm_ausentes", ALERTA)
    assert problema.contagem == 1 and problema.trecho == f"{bq.CNPJ} DFP 2024-12-31: 2 de 3 versões"
    assert unico(resultado, "versoes_cvm", INFORMATIVO).contagem == 1

    def completa(t: dict[str, pl.DataFrame]) -> None:
        t["demonstracoes"] = bq.quadro("demonstracoes", [bq.demonstracao(versao=1), bq.demonstracao(versao=2)])

    resultado = rodar(tmp_path / "completa", completa)
    assert not do_check(resultado, "versoes_cvm_ausentes")
    assert unico(resultado, "versoes_cvm", INFORMATIVO).descricao.startswith("1 documentos reapresentados; 1 versões")


def test_dados_revisados_e_aproximados_sao_informativos(tmp_path: Path) -> None:
    def marcar(df: pl.DataFrame) -> pl.DataFrame:
        qualidade = pl.when(pl.col("ticker") == "VALE3").then(pl.lit("revisado")).otherwise(pl.lit("aproximado"))
        return df.with_columns(qualidade.cast(df.schema["qualidade"]).alias("qualidade"))

    resultado = rodar(tmp_path, lambda t: trocar(t, "proventos", marcar))
    problema = unico(resultado, "dados_revisados_aproximados", INFORMATIVO)
    assert (problema.onde, problema.contagem) == ("teste/proventos", 3)
    assert problema.descricao == "1 linhas `revisado` e 2 `aproximado` de 3"
    linha = resultado.qualidade_por_tabela.filter(pl.col("tabela") == "proventos").row(0)
    assert linha == ("proventos", 3, 0, 1, 2)


# --- derivados ----------------------------------------------------------------------------------------


def test_gregas_abaixo_da_meta_e_sem_insumo(tmp_path: Path) -> None:
    def mudar(df: pl.DataFrame) -> pl.DataFrame:
        indice = pl.int_range(pl.len())
        situacao = (
            pl.when(indice < 20)
            .then(pl.lit("sem_solucao"))
            .when(indice < 25)
            .then(pl.lit("sem_taxa"))
            .otherwise(pl.col("situacao").cast(pl.String()))
        )
        return df.with_columns(situacao.cast(df.schema["situacao"]).alias("situacao"))

    resultado = rodar(tmp_path, lambda t: trocar(t, "opcoes_gregas", mudar))
    problema = unico(resultado, "gregas_iv_abaixo_da_meta", ALERTA)
    assert problema.contagem == 20 and problema.descricao.startswith("91,8% das séries")  # 225 / (225 + 20)
    assert unico(resultado, "gregas_sem_taxa", INFORMATIVO).contagem == 5


def test_mes_sem_universo_e_alerta(tmp_path: Path) -> None:
    resultado = rodar(
        tmp_path, lambda t: trocar(t, "universo", lambda df: df.filter(pl.col("mes") != date(2025, 6, 1)))
    )
    assert unico(resultado, "universo_meses_faltando", ALERTA).trecho == "2025-06"


# --- manifesto ----------------------------------------------------------------------------------------


def test_falha_de_download_pendente_e_alerta_e_resolvida_nao(tmp_path: Path) -> None:
    def com_falhas(cfg: Config) -> list[LinhaManifesto]:
        return [
            *bq.manifesto_limpo(cfg),
            bq.linha_manifesto("cotahist/COTAHIST_D10102026.ZIP", "falha", erro="HTTP 404"),
            # falhou e depois baixou: resolvida
            bq.linha_manifesto("bcb/cdi.json", "falha", fonte="bcb", quando=datetime(2026, 1, 5, 20, 0), erro="x"),
            bq.linha_manifesto("bcb/cdi.json", "ok", fonte="bcb", quando=datetime(2026, 1, 5, 20, 5), bytes_=3),
        ]

    def brutos(cfg: Config) -> list[LinhaManifesto]:
        (cfg.raw_dir / "bcb").mkdir(parents=True)
        (cfg.raw_dir / "bcb" / "cdi.json").write_bytes(b"abc")
        return com_falhas(cfg)

    resultado = rodar(tmp_path, manifesto=brutos)
    problema = unico(resultado, "downloads_com_falha", ALERTA)
    assert (problema.onde, problema.contagem) == ("cotahist/downloads", 1)
    assert problema.trecho == "cotahist/COTAHIST_D10102026.ZIP: HTTP 404"
    assert not do_check(resultado, "brutos_ausentes")
    assert resultado.downloads.rows() == [("bcb", 1, 3, 0, 0), ("cotahist", 1, 8, 1, 0)]


def test_bruto_ausente_do_disco_e_alerta(tmp_path: Path) -> None:
    def sumido(cfg: Config) -> list[LinhaManifesto]:
        return [bq.linha_manifesto("cotahist/COTAHIST_A2024.ZIP", "ok", bytes_=10)]

    problema = unico(rodar(tmp_path, manifesto=sumido), "brutos_ausentes", ALERTA)
    assert problema.trecho == "cotahist/COTAHIST_A2024.ZIP"


def test_manifesto_indisponivel_e_alerta(tmp_path: Path) -> None:
    cfg = bq.gravar(tmp_path, bq.tabelas_limpas())
    cfg.duckdb_path.write_bytes(b"isto nao e um banco duckdb")
    resultado = executar_qualidade(cfg, "c", agora=AGORA, registro=bq.REGISTRO_LIMPO)
    assert unico(resultado, "manifesto_indisponivel", ALERTA).onde == "armazem/downloads"
    assert resultado.apta


# --- conferência com o Yahoo --------------------------------------------------------------------------


def _yahoo_crescente(cfg: Config) -> ObterAjustados:
    """O Yahoo cresce 1% ao dia sobre a base: todo elo diverge."""
    igual = bq.yahoo_igual(cfg)

    def obter(tickers: Sequence[str], inicio: date, fim: date) -> pl.DataFrame:
        fator = pl.lit(1.01).pow(pl.col("data").dt.ordinal_day())
        return igual(tickers, inicio, fim).with_columns(pl.col("ajustado") * fator)

    return obter


def test_divergencia_frente_ao_yahoo_e_critica(tmp_path: Path) -> None:
    resultado = rodar(tmp_path, yahoo=_yahoo_crescente)
    problema = unico(resultado, "divergencia_yahoo", CRITICO)
    assert not resultado.apta
    conferencia = resultado.conferencia
    assert conferencia is not None and conferencia.fracao_dentro is not None and conferencia.fracao_dentro < 0.98
    assert problema.contagem == conferencia.pontos.height - conferencia.dentro


def test_yahoo_indisponivel_e_alerta(tmp_path: Path) -> None:
    def falha(cfg: Config) -> ObterAjustados:
        def obter(tickers: Sequence[str], inicio: date, fim: date) -> pl.DataFrame:
            raise ConferenciaIndisponivel("Yahoo falhou: YFRateLimitError: Too Many Requests")

        return obter

    resultado = rodar(tmp_path, yahoo=falha)
    assert "Too Many Requests" in unico(resultado, "conferencia_yahoo_indisponivel", ALERTA).descricao
    assert resultado.apta


def test_conferencia_nao_executada_e_informativo(tmp_path: Path) -> None:
    resultado = rodar(tmp_path, yahoo=lambda cfg: None)
    assert unico(resultado, "divergencia_yahoo", INFORMATIVO).descricao == "conferência com o Yahoo não executada"


def test_conferencia_sem_tabela_que_ela_le_diz_a_causa(tmp_path: Path) -> None:
    """Proventos com schema quebrado: a conferência não roda e o alerta diz por quê (não "não executada", que é o
    caso do --no-conferir-yahoo); o crítico é o do schema."""
    cfg = bq.gravar(tmp_path, bq.tabelas_limpas())
    particao = next((cfg.parquet_dir / "proventos").rglob("*.parquet"))
    pl.read_parquet(particao).drop("data_com").write_parquet(particao)
    resultado = executar_qualidade(
        cfg,
        "c",
        agora=AGORA,
        manifesto=bq.manifesto_limpo(cfg),
        obter_yahoo=bq.yahoo_igual(cfg),
        registro=bq.REGISTRO_LIMPO,
    )
    assert unico(resultado, "schema_da_tabela", CRITICO).onde == "-/proventos"
    problema = unico(resultado, "conferencia_yahoo_indisponivel", ALERTA)
    assert problema.descricao == "tabelas fora da base (schema inválido): proventos"
    assert not do_check(resultado, "divergencia_yahoo") and "conferencia_yahoo" not in resultado.tempos


def test_conferencia_roda_com_proventos_vazio_e_reprova(tmp_path: Path) -> None:
    """Proventos sem linhas (schema válido) não pula a conferência: o ajuste sem proventos é exatamente o que ela
    deve reprovar (caso da base real antes da carga de proventos)."""
    resultado = rodar(tmp_path, lambda t: trocar(t, "proventos", lambda df: df.clear()), yahoo=_yahoo_crescente)
    assert unico(resultado, "divergencia_yahoo", CRITICO)
    assert not resultado.apta


def test_ticker_sem_historico_no_yahoo_e_informativo(tmp_path: Path) -> None:
    def sem_itub(cfg: Config) -> ObterAjustados:
        igual = bq.yahoo_igual(cfg)
        return lambda tickers, inicio, fim: igual(tickers, inicio, fim).filter(pl.col("ticker") != "ITUB4")

    resultado = rodar(tmp_path, yahoo=sem_itub)
    assert unico(resultado, "conferencia_yahoo_sem_dados", INFORMATIVO).trecho == "ITUB4"
    assert not do_check(resultado, "divergencia_yahoo")


def test_tempos_de_cada_check_e_de_precos(tmp_path: Path) -> None:
    resultado = rodar(tmp_path)
    assert {"levantamentos", "conferencia_yahoo", "BaseEm(D).precos()", "total"} <= set(resultado.tempos)
    assert {f"check {c.nome}" for c in checks.CHECKS} <= set(resultado.tempos)
    assert resultado.tamanhos["total"] == sum(v for k, v in resultado.tamanhos.items() if k != "total")
    assert resultado.tamanhos["parquet/precos"] > 0


def test_dias_de_semana() -> None:
    assert checks._dias_de_semana(date(2025, 7, 11), date(2025, 7, 15)) == [
        date(2025, 7, 11),
        date(2025, 7, 14),
        date(2025, 7, 15),
    ]
    assert checks._dias_de_semana(date(2025, 7, 12), date(2025, 7, 13)) == []
