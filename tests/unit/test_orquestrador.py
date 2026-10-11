"""Orquestrador de `carregar`/`atualizar` (9.1/9.3): etapas em ordem, fonte que falha não bloqueia as outras,
Ctrl+C interrompe, pregão esperado e tradução dos resumos das fontes em problemas."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fakes.armazem_falso import armazem_falso

from mercado import orquestrador as orq
from mercado.problemas import Problema, Severidade
from mercado.regras.calendario import Calendario, Feriados

FERIADOS = Feriados({2026: frozenset({date(2026, 10, 12)})})
HOJE = date(2026, 10, 9)


def _ctx(montado, modo: orq.Modo = "atualizar") -> orq.Contexto:
    return orq.Contexto(montado.cfg, montado.armazem, orq.Pedido(modo, date(2010, 1, 1), HOJE), FERIADOS)


def _etapa(nome: str, chamadas: list[str], *, erro: BaseException | None = None, problemas=()) -> orq.Etapa:
    def executar(ctx: orq.Contexto) -> orq.Relato:
        chamadas.append(nome)
        if erro is not None:
            raise erro
        return orq.Relato(f"{nome} ok", tuple(problemas))

    return orq.Etapa(nome, (f"t_{nome}",), executar)


def test_fonte_que_falha_vira_critico_e_as_seguintes_rodam(tmp_path: Path) -> None:
    chamadas: list[str] = []
    alerta = Problema(Severidade.ALERTA, "x", "b/t_b", "aviso")
    etapas = [
        _etapa("a", chamadas, erro=RuntimeError("fonte fora do ar")),
        _etapa("b", chamadas, problemas=[alerta]),
        _etapa("c", chamadas, erro=ValueError("formato novo")),
    ]
    mensagens: list[str] = []
    with armazem_falso(tmp_path) as m:
        resultado = orq.rodar_etapas(etapas, _ctx(m), progresso=mensagens.append)
    assert chamadas == ["a", "b", "c"]
    assert [e.erro for e in resultado.etapas] == ["RuntimeError: fonte fora do ar", None, "ValueError: formato novo"]
    criticos = [p for p in resultado.problemas if p.severidade is Severidade.CRITICO]
    assert [(p.check, p.onde) for p in criticos] == [("etapa_falhou", "a/t_a"), ("etapa_falhou", "c/t_c")]
    assert alerta in resultado.problemas
    assert mensagens[0] == "[1/3] a: começando"
    assert mensagens[1].startswith("[1/3] a: FALHOU") and "fonte fora do ar" in mensagens[1]
    assert mensagens[3].startswith("[2/3] b: b ok (")


def test_ctrl_c_interrompe_a_carga_sem_virar_problema(tmp_path: Path) -> None:
    chamadas: list[str] = []
    etapas = [_etapa("a", chamadas), _etapa("b", chamadas, erro=KeyboardInterrupt()), _etapa("c", chamadas)]
    with armazem_falso(tmp_path) as m, pytest.raises(KeyboardInterrupt):
        orq.rodar_etapas(etapas, _ctx(m))
    assert chamadas == ["a", "b"]


def test_selecionar_mantem_a_ordem_da_carga_e_recusa_fonte_desconhecida() -> None:
    assert [e.nome for e in orq.selecionar(orq.ETAPAS, frozenset({"gregas", "cotahist"}))] == ["cotahist", "gregas"]
    assert orq.selecionar(orq.ETAPAS, None) == list(orq.ETAPAS)
    with pytest.raises(ValueError, match="fontes desconhecidas: \\['yahoo'\\]"):
        orq.selecionar(orq.ETAPAS, frozenset({"yahoo", "cotahist"}))


def test_ordem_das_etapas_respeita_as_dependencias() -> None:
    nomes = list(orq.NOMES)
    assert nomes[0] == "cotahist"  # a régua de tempo de todas
    assert nomes.index("gregas") > max(nomes.index(n) for n in ("universo", "b3_proventos", "macro"))
    assert nomes.index("cvm_demonstracoes") > max(nomes.index(n) for n in ("universo", "cvm_cadastro"))
    tabelas = [t for e in orq.ETAPAS for t in e.tabelas]
    assert len(tabelas) == len(set(tabelas))  # cada tabela tem uma etapa só


@pytest.mark.parametrize(
    ("hoje", "esperado"),
    [
        (date(2026, 10, 8), date(2026, 10, 8)),  # pregão já na base
        (date(2026, 10, 9), date(2026, 10, 9)),  # sexta: pregão projetado de hoje
        (date(2026, 10, 11), date(2026, 10, 9)),  # domingo: o de sexta
        (date(2026, 10, 12), date(2026, 10, 9)),  # feriado: o útil anterior
        (date(2026, 10, 13), date(2026, 10, 13)),
    ],
)
def test_pregao_esperado_e_o_ultimo_pregao_ate_hoje_pelo_calendario(hoje: date, esperado: date) -> None:
    cal = Calendario([date(2026, 10, 7), date(2026, 10, 8)], FERIADOS)
    assert orq.pregao_esperado(cal, hoje) == esperado


def test_anos_nao_regravados_viram_um_critico_por_tabela() -> None:
    problemas = orq._anos_nao_regravados("cotahist", ("precos", "opcoes"), {2024: "layout", 2010: "zip"})
    assert [(p.severidade, p.check, p.onde, p.contagem) for p in problemas] == [
        (Severidade.CRITICO, "ano_nao_regravado", "cotahist/precos", 2),
        (Severidade.CRITICO, "ano_nao_regravado", "cotahist/opcoes", 2),
    ]
    assert problemas[0].trecho == "2010: zip; 2024: layout"
    assert orq._anos_nao_regravados("cotahist", ("precos",), {}) == ()


def test_contexto_sem_pregoes_falha_so_a_etapa_que_precisa_do_calendario(tmp_path: Path) -> None:
    chamadas: list[str] = []

    def precisa(ctx: orq.Contexto) -> orq.Relato:
        chamadas.append("precisa")
        ctx.calendario  # noqa: B018 — levanta sem pregões
        return orq.Relato("nunca")

    with armazem_falso(tmp_path) as m:
        ctx = _ctx(m)
        assert ctx.ultimo_pregao() is None
        resultado = orq.rodar_etapas([orq.Etapa("x", ("t",), precisa), _etapa("y", chamadas)], ctx)
    assert chamadas == ["precisa", "y"]
    assert resultado.etapas[0].erro is not None and "não tem pregões" in resultado.etapas[0].erro


def test_desde_incremental_so_no_atualizar(tmp_path: Path) -> None:
    with armazem_falso(tmp_path) as m:
        (m.cfg.parquet_dir / "universo" / "ano=2025").mkdir(parents=True)
        (m.cfg.parquet_dir / "universo" / "ano=2025" / "dados.parquet").write_bytes(b"")
        assert orq._desde_incremental(_ctx(m, "atualizar"), "universo") == date(2025, 1, 1)
        assert orq._desde_incremental(_ctx(m, "atualizar"), "opcoes_gregas") == date(2010, 1, 1)  # nada gravado
        assert orq._desde_incremental(_ctx(m, "carregar"), "universo") == date(2010, 1, 1)


def test_cnpjs_do_universo_sem_tabelas_e_vazio(tmp_path: Path) -> None:
    with armazem_falso(tmp_path) as m:
        assert orq.cnpjs_do_universo(m.cfg, date(2026, 10, 8)) == []
        assert orq.cnpjs_do_universo(m.cfg, None) == []


def test_cnpjs_do_universo_liga_os_tickers_do_universo_pelos_fcas_liberados(tmp_path: Path) -> None:
    from fakes import base_qualidade as bq

    d = date(2025, 6, 2)
    tabelas = {
        "pregoes": bq.quadro("pregoes", [bq.linha("pregoes", publicado=d, data=d)]),
        "universo": bq.quadro(
            "universo",
            [bq.linha("universo", publicado=d, mes=date(2025, 6, 1), ticker=t) for t in ("PETR4", "VALE3")],
        ),
        "empresas": bq.quadro(
            "empresas",
            [
                bq.linha("empresas", publicado=date(2025, 1, 2), cnpj="33000167000101", ticker="PETR4", id_documento=1),
                bq.linha("empresas", publicado=date(2025, 1, 2), cnpj="33000167000101", ticker="PETR3", id_documento=1),
                bq.linha("empresas", publicado=date(2025, 7, 1), cnpj="33592510000154", ticker="VALE3", id_documento=2),
            ],
        ),
    }
    cfg = bq.gravar(tmp_path, tabelas)
    assert orq.cnpjs_do_universo(cfg, d) == ["33000167000101"]  # o FCA da VALE3 só é liberado em julho
    assert orq.cnpjs_do_universo(cfg, date(2025, 7, 1)) == ["33000167000101", "33592510000154"]


# --- resultado de etapa, contexto, início do atualizar e pregão não publicado (review da 9.0) ----------


def test_resultado_da_etapa_tem_relato_ou_falha() -> None:
    ok = orq.ResultadoEtapa("a", 1.0, orq.Relato("feito"))
    falhou = orq.ResultadoEtapa("b", 1.0, orq.Falha("RuntimeError: fora do ar"))
    assert (ok.relato, ok.erro) == (orq.Relato("feito"), None)
    assert (falhou.relato, falhou.erro) == (None, "RuntimeError: fora do ar")


def test_problema_de_etapa_que_falha_corta_o_erro_no_trecho_maximo(tmp_path: Path) -> None:
    chamadas: list[str] = []
    with armazem_falso(tmp_path) as m:
        r = orq.rodar_etapas([_etapa("a", chamadas, erro=RuntimeError("x" * 2000))], _ctx(m))
    assert len(r.problemas[0].trecho) == orq.TRECHO_MAXIMO


def _carga(*etapas: tuple[str, orq.Relato | orq.Falha]) -> orq.ResultadoCarga:
    return orq.ResultadoCarga([orq.ResultadoEtapa(nome, 0.0, desfecho) for nome, desfecho in etapas])


CAL_ATE_8 = Calendario([date(2026, 10, 7), date(2026, 10, 8)], FERIADOS)


@pytest.mark.parametrize(
    ("modo", "carga", "esperado"),
    [
        ("atualizar", _carga(("cotahist", orq.Relato("ok")), ("macro", orq.Relato("ok"))), date(2026, 10, 9)),
        ("carregar", _carga(("cotahist", orq.Relato("ok"))), None),  # só o atualizar avisa
        ("atualizar", _carga(("cotahist", orq.Falha("OSError: rede"))), None),  # quebrou: não dá para saber
        ("atualizar", _carga(("macro", orq.Relato("ok"))), None),  # cotahist não foi pedido
    ],
)
def test_pregao_ausente_so_quando_o_cotahist_rodou_sem_erro_no_atualizar(
    modo: orq.Modo, carga: orq.ResultadoCarga, esperado: date | None
) -> None:
    pedido = orq.Pedido(modo, date(2010, 1, 1), HOJE)
    ausente = orq.pregao_ausente(pedido, carga, CAL_ATE_8)
    assert (ausente and ausente.pregao) == esperado
    assert ausente is None or not ausente.publicado_desconhecido  # `Relato` simples: a B3 respondeu


def test_pregao_ja_publicado_nao_avisa() -> None:
    cal = Calendario([date(2026, 10, 8), date(2026, 10, 9)], FERIADOS)
    pedido = orq.Pedido("atualizar", date(2010, 1, 1), date(2026, 10, 11))  # domingo: o esperado é o de sexta
    assert orq.pregao_ausente(pedido, _carga(("cotahist", orq.Relato("ok"))), cal) is None


def test_download_sem_resposta_da_b3_nao_e_pregao_nao_publicado() -> None:
    """Rede/5xx no COTAHIST: o pregão continua ausente, mas como "não baixado", não como "ainda não publicado"."""
    pedido = orq.Pedido("atualizar", date(2010, 1, 1), HOJE)
    sem_resposta = orq.RelatoCotahist("1 falha", falhas_sem_resposta=1)
    ausente = orq.pregao_ausente(pedido, _carga(("cotahist", sem_resposta)), CAL_ATE_8)
    assert ausente == orq.PregaoAusente(date(2026, 10, 9), 1) and ausente.publicado_desconhecido
    so_404 = orq.RelatoCotahist("1 falha (404)", falhas_sem_resposta=0)
    ausente = orq.pregao_ausente(pedido, _carga(("cotahist", so_404)), CAL_ATE_8)
    assert ausente == orq.PregaoAusente(date(2026, 10, 9), 0) and not ausente.publicado_desconhecido


def test_pregao_ausente_sem_calendario_ou_fora_dos_feriados_nao_levanta(caplog: pytest.LogCaptureFixture) -> None:
    carga = _carga(("cotahist", orq.Relato("ok")))
    assert orq.pregao_ausente(orq.Pedido("atualizar", date(2010, 1, 1), HOJE), carga, None) is None
    fora = orq.Pedido("atualizar", date(2010, 1, 1), date(2028, 1, 5))  # FERIADOS só tem 2026
    with caplog.at_level("WARNING", logger=orq.__name__):
        assert orq.pregao_ausente(fora, carga, CAL_ATE_8) is None
    assert "pregão esperado de 2028-01-05 indisponível" in caplog.text


def test_status_http_que_conta_como_resposta_da_b3() -> None:
    from mercado.raw.http import resposta_definitiva

    assert [resposta_definitiva(s) for s in (404, 403, 200)] == [True, True, True]  # 200 sem corpo também
    assert [resposta_definitiva(s) for s in (None, 500, 503, 408, 429)] == [False] * 5


def test_desde_do_atualizar_e_o_ano_do_primeiro_pregao_gravado(tmp_path: Path) -> None:
    """`Pedido.desde` None: o `Contexto` resolve pelo calendário da base que ele mesmo lê (uma fonte só)."""
    with armazem_falso(tmp_path / "vazia") as m:
        assert orq.Contexto(m.cfg, m.armazem, orq.Pedido("atualizar", None, HOJE), FERIADOS).desde == orq.INICIO
        assert _ctx(m).desde == date(2010, 1, 1)  # o do pedido vale quando vem
    assert orq.desde_do_calendario(None) == orq.INICIO
    cal = Calendario([date(2015, 3, 2), date(2015, 3, 3)], FERIADOS)
    assert orq.desde_do_calendario(cal) == date(2015, 1, 1)  # ano inteiro: o macro filtra por data exata


def test_executar_carga_fecha_com_a_qualidade_e_acusa_o_pregao_ausente(tmp_path: Path) -> None:
    """9.3 sem a CLI: sexta 02/01/2026 é pregão pelo calendário, mas a base só vai até 30/12/2025."""
    from fakes import base_qualidade as bq

    cfg = bq.gravar(tmp_path, bq.tabelas_limpas())
    chamadas: list[str] = []
    mensagens: list[str] = []
    pedido = orq.Pedido("atualizar", orq.INICIO, date(2026, 1, 2))
    fim = orq.executar_carga(
        cfg,
        "c1",
        pedido,
        [_etapa("cotahist", chamadas), _etapa("macro", chamadas)],
        agora=datetime(2026, 1, 3, 1, 0, tzinfo=UTC),
        obter_yahoo=bq.yahoo_igual(cfg),
        progresso=mensagens.append,
    )
    assert chamadas == ["cotahist", "macro"]
    assert fim.estado.apta and fim.estado.carga_id == "c1" and fim.relatorio.is_file()
    assert [e.nome for e in fim.carga.etapas] == ["cotahist", "macro"]
    assert fim.pregao_ausente == orq.PregaoAusente(date(2026, 1, 2))
    assert mensagens[-1] == "qualidade: checks, relatório e estado"
    carregar = orq.executar_carga(
        cfg, "c2", orq.Pedido("carregar", orq.INICIO, date(2026, 1, 2)), [], agora=datetime(2026, 1, 3, 1, tzinfo=UTC),
        obter_yahoo=bq.yahoo_igual(cfg),
    )  # fmt: skip
    assert carregar.pregao_ausente is None
    fora = orq.executar_carga(  # hoje num ano sem feriados cadastrados: avisa no log, não levanta depois do estado
        cfg, "c3", orq.Pedido("atualizar", orq.INICIO, date(2099, 1, 5)), [_etapa("cotahist", [])],
        agora=datetime(2026, 1, 3, 1, tzinfo=UTC), obter_yahoo=bq.yahoo_igual(cfg),
    )  # fmt: skip
    assert fora.pregao_ausente is None and fora.estado.carga_id == "c3"
