"""Raio-X e amostra de uma Rodada de Treino gravada (`mercado.revisor.raiox`, `revisor.amostra`, `revisor.regimes`,
`revisor.treino`): a Rodada do roteiro de `fixtures.rodada_treino` (base sintética, Claude falso), estatísticas iguais
às calculadas à mão, regimes sem dados futuros (base com canários), amostra determinística com Decisão e Snapshot de
cada trade, e as Rodadas que não são do Treino recusadas."""

from __future__ import annotations

import json
import random
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
import yaml
from fixtures import base_sintetica as s
from fixtures.rodada_analista import DATAS
from fixtures.rodada_treino import (
    ABERTOS,
    FECHADOS,
    GANHOS,
    STOP_AFROUXADO,
    STOP_AFROUXADO_PREVENTIVO,
    T1,
    T2,
    T3,
    T4,
    T5,
    T6,
    T7,
    T8,
    T9,
    RodadaTreino,
    rodada_treino_gravada,  # noqa: F401 (fixture do módulo)
)

from mercado.arquivos import sha256_arquivo
from mercado.backtest.trades import Trade
from mercado.config import Config, carregar_config
from mercado.revisor import amostra as am
from mercado.revisor import raiox as rx
from mercado.revisor.config import CfgCiclo, cfg_ciclo_padrao
from mercado.revisor.regimes import contextos
from mercado.revisor.treino import RodadaForaDoTreino, TreinoIlegivel, ler_treino
from mercado.rodada.modelos import RodadaRecusada, ler_estado
from mercado.rodada.referencias import ler_referencias

PETROLEO, MINERAL, BANCOS = "Petróleo, Gás e Biocombustíveis", "Extração Mineral", "Intermediários Financeiros"


def _cfg_dados(rodada: RodadaTreino) -> Config:
    return carregar_config(data_dir=rodada.area["dados"])


def _trades(rodada: RodadaTreino) -> dict[str, Trade]:
    return {x.trade.id_tese: x.trade for x in ler_treino(rodada.diretorio).trades}


def _soma(trades: dict[str, Trade], ids: tuple[str, ...]) -> Decimal:
    return sum((trades[i].pnl_liquido for i in ids), Decimal(0))


def _grupos(grupos: list[rx.Grupo]) -> dict[str, tuple[int, int]]:
    return {g.chave: (g.trades, g.acertos) for g in grupos}


@pytest.fixture(scope="module")
def raio(rodada_treino_gravada: RodadaTreino, tmp_path_factory: pytest.TempPathFactory) -> rx.RaioX:  # noqa: F811
    destino = tmp_path_factory.mktemp("raiox")
    return rx.gravar_raiox(rodada_treino_gravada.diretorio, destino, cfg_dados=_cfg_dados(rodada_treino_gravada))


def test_trades_da_rodada_sao_os_do_roteiro(rodada_treino_gravada: RodadaTreino) -> None:  # noqa: F811
    trades = _trades(rodada_treino_gravada)
    assert sorted(trades) == sorted(FECHADOS + ABERTOS)
    assert [i for i in FECHADOS if trades[i].pnl_liquido > 0] == list(GANHOS)
    motivos = {i: trades[i].motivo_saida for i in FECHADOS}
    assert motivos == {T1: "alvo", T2: "prazo", T3: "stop", T4: "fechamento", T5: "prazo", T6: "stop", T7: "stop",
                       T8: "alvo"}  # fmt: skip
    assert trades[T9].aberto and (trades[T6].day_trade, trades[T8].day_trade) == (True, True)
    treino = ler_treino(rodada_treino_gravada.diretorio)
    assert [x.trade.id_tese for x in treino.fechados] == [
        x.trade.id_tese for x in treino.trades if x.trade.id_tese != T9
    ]
    assert list(treino.decisoes) == sorted(treino.decisoes) == list(DATAS)


def test_estatisticas_do_brinquedo_iguais_as_calculadas_a_mao(
    rodada_treino_gravada: RodadaTreino,  # noqa: F811
    raio: rx.RaioX,
) -> None:
    trades = _trades(rodada_treino_gravada)
    assert (raio.trades, raio.fechados, raio.abertos) == (9, 8, 1)
    assert (raio.rodada, raio.split, raio.versao) == ("v001-treino-amostrada-1", "treino", "v001")
    assert (raio.total.trades, raio.total.acertos, raio.total.taxa_acerto) == (8, 4, 0.5)
    assert raio.total.pnl_liquido == _soma(trades, FECHADOS)
    assert raio.total.retorno_medio == pytest.approx(sum(trades[i].retorno or 0 for i in FECHADOS) / 8)
    assert _grupos(raio.por_instrumento) == {"acao": (8, 4)}
    assert _grupos(raio.por_motivo_saida) == {"alvo": (2, 2), "fechamento": (1, 1), "prazo": (2, 1), "stop": (3, 0)}
    # calibração: 1 = [T3]; 2 = [T2, T8]; 3 = [T5, T7]; 4 = [T1] (T9 aberta não conta); 5 = [T4, T6]
    calibracao = {g.chave: g for g in raio.calibracao.por_nivel}
    assert _grupos(raio.calibracao.por_nivel) == {"1": (1, 0), "2": (2, 1), "3": (2, 1), "4": (1, 1), "5": (2, 1)}
    assert calibracao["5"].pnl_liquido == _soma(trades, (T4, T6))
    assert calibracao["2"].retorno_medio == pytest.approx(((trades[T2].retorno or 0) + (trades[T8].retorno or 0)) / 2)
    assert (raio.calibracao.acerto_cresce, raio.calibracao.retorno_cresce) == (False, False)
    # prazo planejado: VALE3 (5) e BOVA11 (8); o resto 500
    assert _grupos(raio.por_prazo) == {"≤ 5": (1, 0), "6–20": (1, 1), "> 60": (6, 3)}
    assert _grupos(raio.por_setor) == {MINERAL: (2, 0), BANCOS: (1, 1), PETROLEO: (3, 2), "sem setor": (2, 1)}
    assert {g.chave: g.pnl_liquido for g in raio.por_setor}[PETROLEO] == _soma(trades, (T1, T6, T8))
    # regime: IBOV subindo sobre a média de 200 pregões, volatilidade baixa, Selic em queda em toda Data
    assert _grupos(raio.por_tendencia_ibov) == {"alta": (8, 4)}
    assert _grupos(raio.por_volatilidade_ibov) == {"baixa": (8, 4)}
    assert _grupos(raio.por_ciclo_selic) == {"queda": (8, 4)}
    assert [x.d for x in raio.regimes] == list(DATAS[:5])  # as Datas com entrada
    assert [x.regime.selic_meta for x in raio.regimes] == [Decimal("11")] + [Decimal("10.5")] * 4
    assert raio.regimes[0].regime.mudanca_selic.isoformat() == "2011-11-30"  # type: ignore[union-attr]
    assert raio.regimes[1].regime.mudanca_selic.isoformat() == "2012-01-18"  # type: ignore[union-attr]
    # excursões, alvo antes do stop, tempo em posição
    fechados = [trades[i] for i in FECHADOS]
    assert raio.excursoes.mfe_medio == pytest.approx(sum(t.mfe or 0 for t in fechados) / 8)
    assert raio.excursoes.mae_medio_perdas == pytest.approx(sum(trades[i].mae or 0 for i in (T2, T3, T6, T7)) / 4)
    assert (raio.alvo_antes_do_stop.alvo, raio.alvo_antes_do_stop.stop, raio.alvo_antes_do_stop.taxa) == (2, 3, 0.4)
    assert raio.tempo_em_posicao.medio == pytest.approx(sum(t.pregoes for t in fechados) / 8)
    assert raio.tempo_em_posicao.medio_ganhos == pytest.approx(sum(trades[i].pregoes for i in GANHOS) / 4)
    # overtrading: jan (D0, D1) 5 trades, fev (D2, D3) 2, mar (D4) 1 fechado; 9 trades em 5 Decisões
    assert _grupos(raio.overtrading.por_mes) == {"2012-01": (5, 3), "2012-02": (2, 0), "2012-03": (1, 1)}
    assert _grupos(raio.overtrading.por_operacoes_na_decisao) == {"1": (2, 0), "2": (3, 3), "3": (3, 1)}
    assert (raio.overtrading.decisoes_com_entrada, raio.overtrading.trades_por_decisao) == (5, 1.8)
    # stop afrouxado: OGXP3 rompe o stop original depois (a invalidação ocorreu e a posição seguiu); BOVA11, não
    d, tese, antes, novo = STOP_AFROUXADO
    assert [(x.id_tese, x.d, x.stop_rompido) for x in raio.teses_invalidadas] == [(tese, DATAS[0], True)]
    afrouxada = raio.teses_invalidadas[0]
    assert [(a.d, a.stop_antes, a.stop_novo) for a in afrouxada.afrouxamentos] == [
        (d, Decimal(str(antes)), Decimal(str(novo)))
    ]
    assert afrouxada.invalidacao == "OGXP3 fechar abaixo de 4.50" and afrouxada.motivo_saida == "stop"
    assert (trades[T3].mae or 0) <= float(Decimal("4.5") / (trades[T3].preco_entrada or 1) - 1)
    d, tese, antes, novo = STOP_AFROUXADO_PREVENTIVO
    assert [(x.id_tese, x.d, x.stop_rompido, x.aberto) for x in raio.stops_afrouxados_preventivamente] == [
        (tese, DATAS[4], False, True)
    ]
    preventivo = raio.stops_afrouxados_preventivamente[0]
    assert [(a.d, a.stop_antes, a.stop_novo) for a in preventivo.afrouxamentos] == [
        (d, Decimal(str(antes)), Decimal(str(novo)))
    ]
    assert (trades[T9].mae or 0) > float(Decimal("63.5") / (trades[T9].preco_entrada or 1) - 1)


def test_comparacao_com_as_referencias_da_rodada(
    rodada_treino_gravada: RodadaTreino,  # noqa: F811
    raio: rx.RaioX,
) -> None:
    referencias = ler_referencias(rodada_treino_gravada.diretorio)
    assert referencias is not None
    esperado = {referencias.rotulo(n): v for n, v in referencias.metrica_alvo_por_estrategia().items()}
    assert {x.nome: x.metrica_alvo for x in raio.referencias.estrategias} == esperado
    estado = ler_estado(rodada_treino_gravada.diretorio)
    assert raio.referencias.metrica_alvo_rodada == estado.metrica_alvo
    acima = [n for n, v in esperado.items() if (estado.metrica_alvo or 0) > (v or 0)]
    assert raio.referencias.acima_de == acima


def test_raiox_gravado_json_e_md(
    rodada_treino_gravada: RodadaTreino,  # noqa: F811
    raio: rx.RaioX,
    tmp_path: Path,
) -> None:
    destino = tmp_path / "raiox"
    rx.gravar_raiox(rodada_treino_gravada.diretorio, destino, cfg_dados=_cfg_dados(rodada_treino_gravada))
    assert sorted(p.name for p in destino.iterdir()) == ["raiox.json", "raiox.md"]
    assert rx.RaioX.model_validate_json((destino / "raiox.json").read_text(encoding="utf-8")) == raio
    md = (destino / "raiox.md").read_text(encoding="utf-8")
    assert md.startswith("# Raio-X do Treino — Rodada v001-treino-amostrada-1\n")
    assert "Trades: 9 (8 fechados, 1 aberto(s) no fim" in md
    assert "## Calibração da convicção" in md and "| 4 | 1 | 1 | 100.0% |" in md
    assert "Acerto cresce com a convicção: não; retorno médio cresce: não." in md
    assert f"| {PETROLEO} | 3 | 2 | 66.7% |" in md
    assert "| alta | 8 | 4 | 50.0% |" in md and "| queda | 8 | 4 | 50.0% |" in md
    assert "Saídas pelo alvo: 2; pelo stop: 3; taxa de alvo antes do stop: 40.0%." in md
    assert "## Teses cuja invalidação ocorreu e a posição não foi fechada" in md
    assert f"| {T3} | 2012-01-05 | 4.50 | 2012-01-19: 4.50 → 4.35 | sim | stop |" in md
    assert "## Stop afrouxado preventivamente" in md
    assert f"| {T9} | {DATAS[4].isoformat()} | 63.50 | {DATAS[5].isoformat()}: 63.50 → 63.00 | não | aberta |" in md
    assert "| **Rodada** |" in md and "| bh_bova11 |" in md
    assert "| 2012-03 | 1 | 1 | 100.0% |" in md
    assert "| 2012-01-05 | alta | baixa |" in md
    # determinístico: de novo, os mesmos bytes
    outro = tmp_path / "de_novo"
    rx.gravar_raiox(rodada_treino_gravada.diretorio, outro, cfg_dados=_cfg_dados(rodada_treino_gravada))
    for nome in ("raiox.json", "raiox.md"):
        assert (outro / nome).read_bytes() == (destino / nome).read_bytes()


def test_parametros_do_ciclo_injetado(rodada_treino_gravada: RodadaTreino, tmp_path: Path) -> None:  # noqa: F811
    """`parametros` é a versão do mesmo `CfgCiclo` que deu as faixas, não a do `config/ciclo.yaml`."""
    padrao = cfg_ciclo_padrao()
    ciclo = padrao.model_copy(
        update={"versao": "ciclo-teste", "raiox": padrao.raiox.model_copy(update={"faixas_prazo_pregoes": (6,)})}
    )
    raio = rx.gravar_raiox(
        rodada_treino_gravada.diretorio, tmp_path / "raiox", cfg_dados=_cfg_dados(rodada_treino_gravada), ciclo=ciclo
    )
    assert raio.parametros == "ciclo-teste" != padrao.versao
    assert _grupos(raio.por_prazo) == {"≤ 6": (1, 0), "> 6": (7, 4)}  # VALE3 (5) só; BOVA11 (8) passa de 6
    assert "parâmetros do raio-X ciclo-teste." in (tmp_path / "raiox" / "raiox.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("d", [DATAS[0], DATAS[1], DATAS[4]])
def test_regimes_e_setores_sem_dados_futuros(rodada_treino_gravada: RodadaTreino, tmp_path: Path, d) -> None:  # noqa: F811
    """Tudo o que só é liberado depois de D vira canário (IBOV 987654,32, Selic, FCA novo de PETR4 com outro setor):
    o contexto de D na base com canários é igual ao da base limpa."""
    ativos = {d: {"PETR4", "VALE3", "BBDC4", "BOVA11", "OGXP3"}}
    cfg = cfg_ciclo_padrao().raiox
    limpo = contextos(ativos, cfg_dados=_cfg_dados(rodada_treino_gravada), cfg=cfg)
    com_canarios = contextos(ativos, cfg_dados=s.gravar(tmp_path / "base", s.com_canarios(s.quadros(), d)), cfg=cfg)
    assert com_canarios == limpo
    assert limpo[d].setores == {"BBDC4": BANCOS, "BOVA11": None, "OGXP3": None, "PETR4": PETROLEO, "VALE3": MINERAL}
    regime = limpo[d].regime
    assert (regime.tendencia_ibov, regime.volatilidade_ibov, regime.ciclo_selic) == ("alta", "baixa", "queda")
    assert regime.ibov is not None and regime.ibov < 987654


def _ciclo_amostra(piores: int, melhores: int, aleatorios: int, semente: int = 0) -> CfgCiclo:
    padrao = cfg_ciclo_padrao()
    amostra = padrao.amostra.model_copy(
        update={"piores": piores, "melhores": melhores, "aleatorios": aleatorios, "semente": semente}
    )
    return padrao.model_copy(update={"amostra": amostra})


def test_amostra_estratificada_com_decisao_e_snapshot(
    rodada_treino_gravada: RodadaTreino,  # noqa: F811
    tmp_path: Path,
) -> None:
    pasta = rodada_treino_gravada.diretorio
    trades = _trades(rodada_treino_gravada)
    destino = tmp_path / "amostra"
    amostra = am.gravar_amostra(pasta, destino, ciclo=_ciclo_amostra(2, 2, 2, semente=0))
    # piores: as duas de VALE3 (stop e prazo); melhores: BBDC4 e PETR4 (alvo); 2 sorteados entre T3, T5, T6 e T8
    sobra = sorted([T3, T5, T6, T8])
    sorteados = sorted(random.Random(0).sample(sobra, 2))
    assert [(x.estrato, x.id_tese) for x in amostra.itens] == [
        ("pior", T7), ("pior", T2), ("melhor", T4), ("melhor", T1), *(("aleatorio", i) for i in sorteados),
    ]  # fmt: skip
    assert [x.pnl_liquido for x in amostra.itens] == [trades[x.id_tese].pnl_liquido for x in amostra.itens]
    assert amostra.fechados == 8 and T9 not in {x.id_tese for x in amostra.itens}  # o aberto não entra
    # uma pasta por Data de decisão de entrada, com a Decisão da visão do revisor e o Snapshot extraído
    datas = sorted({x.d for x in amostra.itens if x.d is not None})
    assert sorted(p.name for p in (destino / "decisoes").iterdir()) == [d.isoformat() for d in datas]
    revisor = pasta / "backtest" / "revisor" / "decisoes"
    for d in datas:
        dia = destino / "decisoes" / d.isoformat()
        for nome in ("decisao.md", "decisao.json", "notas_lidas.json"):
            assert (dia / nome).read_bytes() == (revisor / d.isoformat() / nome).read_bytes()
        assert (dia / "snapshot" / "manifesto.json").is_file()
        assert f"Data de decisão (D): {d.isoformat()}" in (dia / "snapshot" / "resumo.md").read_text(encoding="utf-8")
    # o trade com a operação nova e as revisões (OGXP3, na amostra padrão abaixo)
    amostra = am.gravar_amostra(pasta, destino, ciclo=_ciclo_amostra(3, 0, 0))
    item = next(x for x in amostra.itens if x.id_tese == T3)
    registro = json.loads((destino / item.arquivo).read_text(encoding="utf-8"))
    assert registro["estrato"] == "pior" and registro["decisao"] == "decisoes/2012-01-05"
    assert registro["operacao"]["invalidacao"] == "OGXP3 fechar abaixo de 4.50"
    assert registro["operacao"]["prazo_pregoes"] == 500 and registro["operacao"]["ativo"] == "OGXP3"
    assert [(r["d"], r["revisao"]["acao"], r["revisao"]["novo_stop"]) for r in registro["revisoes"]] == [
        ("2012-01-19", "ajustar", 4.35)
    ]
    assert sorted(p.name for p in (destino / "trades").iterdir()) == [x.arquivo.split("/")[1] for x in amostra.itens]
    assert registro["trade"]["pnl_liquido"] == f"{trades[T3].pnl_liquido:f}"
    md = (destino / "amostra.md").read_text(encoding="utf-8")
    assert md.startswith("# Amostra do Treino — Rodada v001-treino-amostrada-1\n") and f"| {T3} | acao | OGXP3 |" in md
    assert item.instrumento == "acao" and "desempate pelo id da Tese e o instrumento" in amostra.criterio
    # determinística: a mesma amostra de novo dá os mesmos bytes (e substitui a anterior)
    antes = {p.relative_to(destino): p.read_bytes() for p in destino.rglob("*") if p.is_file()}
    am.gravar_amostra(pasta, destino, ciclo=_ciclo_amostra(3, 0, 0))
    assert {p.relative_to(destino): p.read_bytes() for p in destino.rglob("*") if p.is_file()} == antes


def test_amostra_padrao_com_menos_de_30_trades(rodada_treino_gravada: RodadaTreino, tmp_path: Path) -> None:  # noqa: F811
    """Com 8 fechados e 10 piores pedidos, todos vão como "piores" (do pior para o melhor)."""
    amostra = am.gravar_amostra(rodada_treino_gravada.diretorio, tmp_path / "amostra")
    assert [x.estrato for x in amostra.itens] == ["pior"] * 8
    assert [x.pnl_liquido for x in amostra.itens] == sorted(x.pnl_liquido for x in amostra.itens)
    assert (amostra.piores, amostra.melhores, amostra.aleatorios, amostra.semente) == (10, 10, 10, 0)


# --- recusas --------------------------------------------------------------------------------------------------------


def _copia(rodada: RodadaTreino, tmp_path: Path) -> Path:
    destino = tmp_path / "runs" / rodada.diretorio.name
    shutil.copytree(rodada.diretorio, destino, ignore=shutil.ignore_patterns("ws"))
    return destino


def _trocar_split(pasta: Path, split: str) -> None:
    arquivo = pasta / "rodada.yaml"
    dados = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    dados["split"] = split
    arquivo.write_text(yaml.safe_dump(dados, sort_keys=False, allow_unicode=True), encoding="utf-8")


def _recusas(pasta: Path, tmp_path: Path, cfg: Config, erro: type[Exception], padrao: str) -> None:
    with pytest.raises(erro, match=padrao):
        rx.gravar_raiox(pasta, tmp_path / "raiox", cfg_dados=cfg)
    with pytest.raises(erro, match=padrao):
        am.gravar_amostra(pasta, tmp_path / "amostra")
    assert not (tmp_path / "raiox").exists() and not (tmp_path / "amostra").exists()


@pytest.mark.parametrize("split", ["validacao", "teste"])
def test_rodada_fora_do_treino_recusada(
    rodada_treino_gravada: RodadaTreino,  # noqa: F811
    tmp_path: Path,
    split: str,
) -> None:
    pasta = _copia(rodada_treino_gravada, tmp_path)
    _trocar_split(pasta, split)
    _recusas(pasta, tmp_path, _cfg_dados(rodada_treino_gravada), RodadaForaDoTreino, f"Split {split}")


def test_visao_sem_trades_ou_de_outro_split_recusada(rodada_treino_gravada: RodadaTreino, tmp_path: Path) -> None:  # noqa: F811
    """Mesmo com o `rodada.yaml` dizendo Treino, a visão da Validação (só agregados) é recusada."""
    cfg = _cfg_dados(rodada_treino_gravada)
    pasta = _copia(rodada_treino_gravada, tmp_path / "a")
    (pasta / "backtest" / "revisor" / "trades.parquet").unlink()
    _recusas(pasta, tmp_path / "a", cfg, RodadaForaDoTreino, "trades.parquet")
    pasta = _copia(rodada_treino_gravada, tmp_path / "b")
    metricas = pasta / "backtest" / "revisor" / "metricas.json"
    dados = json.loads(metricas.read_text(encoding="utf-8"))
    dados["split"] = "validacao"
    metricas.write_text(json.dumps(dados), encoding="utf-8")
    _recusas(pasta, tmp_path / "b", cfg, RodadaForaDoTreino, "não do Treino")


def test_rodada_nao_concluida_recusada(rodada_treino_gravada: RodadaTreino, tmp_path: Path) -> None:  # noqa: F811
    pasta = _copia(rodada_treino_gravada, tmp_path)
    estado = json.loads((pasta / "estado.json").read_text(encoding="utf-8"))
    estado["status"] = "pausada"
    (pasta / "estado.json").write_text(json.dumps(estado), encoding="utf-8")
    _recusas(pasta, tmp_path, _cfg_dados(rodada_treino_gravada), RodadaRecusada, "pausada")


def test_snapshot_diferente_da_referencia_recusado(rodada_treino_gravada: RodadaTreino, tmp_path: Path) -> None:  # noqa: F811
    pasta = _copia(rodada_treino_gravada, tmp_path)
    arquivo = pasta / "decisoes" / DATAS[0].isoformat() / "snapshot.tar.zst"
    referencia = json.loads(
        (pasta / "backtest" / "revisor" / "decisoes" / DATAS[0].isoformat() / "snapshot.json").read_text("utf-8")
    )
    assert referencia["sha256"] == sha256_arquivo(arquivo)
    arquivo.write_bytes(arquivo.read_bytes() + b"x")
    with pytest.raises(TreinoIlegivel, match="difere do sha256"):
        am.gravar_amostra(pasta, tmp_path / "amostra")
    assert not (tmp_path / "amostra").exists()


def _referencia(pasta: Path, d: date) -> Path:
    return pasta / "backtest" / "revisor" / "decisoes" / d.isoformat() / "snapshot.json"


def _editar_referencia(pasta: Path, d: date, campos: dict[str, object]) -> None:
    arquivo = _referencia(pasta, d)
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    dados.update(campos)
    arquivo.write_text(json.dumps(dados), encoding="utf-8")


@pytest.mark.parametrize(
    ("campos", "padrao"),
    [
        ({"arquivo": "../fora/snapshot.tar.zst"}, "aponta para fora da Rodada"),
        ({"sha256": None}, "não está na Rodada"),
    ],
)
def test_referencia_do_snapshot_recusada_na_amostra(
    rodada_treino_gravada: RodadaTreino,  # noqa: F811
    tmp_path: Path,
    campos: dict[str, object],
    padrao: str,
) -> None:
    """A referência é conferida só quando o Snapshot é extraído (a amostra): o raio-X não precisa dele."""
    pasta = _copia(rodada_treino_gravada, tmp_path)
    fora = pasta.parent / "fora" / "snapshot.tar.zst"  # um Snapshot válido fora da Rodada, com o sha256 certo
    fora.parent.mkdir()
    shutil.copyfile(pasta / "decisoes" / DATAS[0].isoformat() / "snapshot.tar.zst", fora)
    _editar_referencia(pasta, DATAS[0], campos)
    with pytest.raises(TreinoIlegivel, match=padrao):
        am.gravar_amostra(pasta, tmp_path / "amostra")
    assert not (tmp_path / "amostra").exists()
    rx.gravar_raiox(pasta, tmp_path / "raiox", cfg_dados=_cfg_dados(rodada_treino_gravada))


def test_referencia_de_outra_data_recusada(rodada_treino_gravada: RodadaTreino, tmp_path: Path) -> None:  # noqa: F811
    pasta = _copia(rodada_treino_gravada, tmp_path)
    _editar_referencia(pasta, DATAS[1], {"d": DATAS[0].isoformat()})
    _recusas(pasta, tmp_path, _cfg_dados(rodada_treino_gravada), TreinoIlegivel, "snapshot.json é de")


def test_pasta_de_decisao_fora_do_nome_iso_recusada(rodada_treino_gravada: RodadaTreino, tmp_path: Path) -> None:  # noqa: F811
    """`date.fromisoformat` aceita `20120105`: uma pasta assim ao lado da `2012-01-05` seria a mesma Data duas vezes."""
    pasta = _copia(rodada_treino_gravada, tmp_path)
    decisoes = pasta / "backtest" / "revisor" / "decisoes"
    shutil.copytree(decisoes / DATAS[0].isoformat(), decisoes / DATAS[0].strftime("%Y%m%d"))
    _recusas(pasta, tmp_path, _cfg_dados(rodada_treino_gravada), TreinoIlegivel, "Data de decisão em ISO")


def test_trade_repetido_no_parquet_recusado(rodada_treino_gravada: RodadaTreino, tmp_path: Path) -> None:  # noqa: F811
    """Dois trades com o mesmo id de Tese e instrumento (o mesmo id em instrumentos diferentes é o exercício)."""
    pasta = _copia(rodada_treino_gravada, tmp_path)
    arquivo = pasta / "backtest" / "revisor" / "trades.parquet"
    trades = pl.read_parquet(arquivo)
    pl.concat([trades, trades.head(1)]).write_parquet(arquivo)
    _recusas(pasta, tmp_path, _cfg_dados(rodada_treino_gravada), TreinoIlegivel, "trades repetidos")
