"""Rodada no mercado de brinquedo de ponta a ponta com persistência: todos os artefatos, `config.json` com a
procedência, métricas, trades, visão do revisor e reprodutibilidade byte a byte (`backtest.persistencia`)."""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fixtures import mercado_brinquedo as b
from fixtures.mercado_brinquedo import esperado as e

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.metricas import Metricas, calcular_metricas
from mercado.backtest.ordens import Ordem
from mercado.backtest.persistencia import (
    ARQUIVOS,
    SCHEMA_EVENTOS,
    SCHEMA_EXECUCOES,
    SCHEMA_PATRIMONIO,
    SCHEMA_POSICOES,
    SCHEMA_TRADES,
    Procedencia,
    capturar_log_do_motor,
    gravar_rodada,
    hashes_dos_artefatos,
)
from mercado.backtest.rodada import PedidoRodada, RodadaGravada, rodar_e_gravar
from mercado.backtest.trades import trades_da_rodada
from mercado.config import Config


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Config:
    return b.gravar_base(tmp_path_factory.mktemp("dados"))


def _ordens() -> list[Ordem]:
    return b.ordens_ir() + b.ordens_opcoes() + b.ordens_eventos()


def _rodar(base: Config, runs: Path, ordens: list[Ordem] | None = None) -> RodadaGravada:
    return rodar_e_gravar(
        _ordens() if ordens is None else ordens,
        PedidoRodada("treino"),
        cfg_backtest_padrao(),
        runs=runs,
        cfg_dados=base,
        calendario=b.CALENDARIO,
    )


@pytest.fixture(scope="module")
def gravada(base: Config, tmp_path_factory: pytest.TempPathFactory) -> RodadaGravada:
    return _rodar(base, tmp_path_factory.mktemp("runs"))


def test_rodada_gera_todos_os_artefatos(gravada: RodadaGravada):
    d = gravada.diretorio
    assert d.name.startswith("treino-") and re.fullmatch(r"treino-[0-9a-f]{12}", d.name)
    assert {a.name for a in d.iterdir()} == {*ARQUIVOS, "revisor"}
    assert {a.name for a in (d / "revisor").iterdir()} == {"metricas.json", "trades.parquet"}
    assert (d / "revisor" / "metricas.json").read_bytes() == (d / "metricas.json").read_bytes()
    assert not list(d.parent.glob(".gravando-*"))  # o diretório temporário virou o da Rodada
    assert not list(d.parent.glob(".antigo-*"))


def test_config_registra_a_procedencia(gravada: RodadaGravada):
    d = gravada.diretorio
    config = json.loads((d / "config.json").read_text(encoding="utf-8"))
    assert config["rodada"] == d.name
    assert (config["split"], config["incluir_teste"], config["contrato_ordem"]) == ("treino", False, 1)
    assert (config["inicio"], config["fim"]) == (b.INICIO.isoformat(), b.FIM.isoformat())
    assert config["ordens"]["sha256"] == hashlib.sha256((d / "ordens.jsonl").read_bytes()).hexdigest()
    assert config["ordens"]["quantidade"] == len(_ordens())
    assert config["base"]["carga_id"] == b.CARGA_ID
    assert config["config_backtest"]["versao"] == cfg_backtest_padrao().versao
    assert config["config_backtest"]["conteudo"] == cfg_backtest_padrao().model_dump(mode="json")
    assert {"custos.yaml", "tributacao.yaml"} <= set(config["regras"])
    assert set(config["codigo"]) == {"commit", "alterado", "diff_sha256"}
    linhas = (d / "ordens.jsonl").read_text(encoding="utf-8").splitlines()
    assert [Ordem.model_validate_json(linha) for linha in linhas] == _ordens()


def test_parquets_seguem_os_schemas_e_a_simulacao(gravada: RodadaGravada):
    d, r = gravada.diretorio, gravada.resultado
    for nome, schema in (
        ("execucoes", SCHEMA_EXECUCOES),
        ("posicoes", SCHEMA_POSICOES),
        ("trades", SCHEMA_TRADES),
        ("eventos", SCHEMA_EVENTOS),
        ("patrimonio", SCHEMA_PATRIMONIO),
    ):
        assert dict(pl.read_parquet_schema(d / f"{nome}.parquet")) == schema, nome
    patrimonio = pl.read_parquet(d / "patrimonio.parquet")
    assert patrimonio["data"].to_list() == list(b.PREGOES)
    assert patrimonio["patrimonio"].to_list()[-1] == r.patrimonio_final.quantize(Decimal("1e-10"))
    assert patrimonio["bova11"].to_list() == [b.fechamento("BOVA11", i) for i in range(len(b.PREGOES))]
    assert pl.read_parquet(d / "execucoes.parquet").height == len(r.execucoes)
    assert pl.read_parquet(d / "eventos.parquet").height == len(r.eventos)
    assert pl.read_parquet(d / "ir.parquet").height == len(r.apuracoes_ir)
    trades = pl.read_parquet(d / "trades.parquet")
    assert trades.height == len(gravada.trades) and trades["id_tese"].to_list() == [t.id_tese for t in gravada.trades]


def test_posicoes_diarias_batem_com_o_patrimonio(gravada: RodadaGravada):
    r = gravada.resultado
    for dia in r.patrimonio:
        do_dia = [p for p in r.posicoes if p.data == dia.data]
        assert sum((p.valor for p in do_dia), Decimal(0)) == dia.valor_posicoes
        assert all(p.minima <= p.preco <= p.maxima for p in do_dia)


def test_trades_reconciliam_com_o_patrimonio(gravada: RodadaGravada):
    """Patrimônio final − capital = Σ resultado líquido dos trades (com os abertos a mercado, os proventos e as
    entregas de exercício a valor econômico) + CDI − IR pago; todo provento creditado é de algum trade."""
    r = gravada.resultado
    cdi = sum((d.rendimento_cdi for d in r.patrimonio), Decimal(0))
    ir_pago = sum((p.pago for p in r.pagamentos_ir), Decimal(0))
    trades = sum((t.pnl_liquido for t in gravada.trades), Decimal(0))
    # Igual até a precisão do contexto Decimal (28 dígitos: o caixa leva o CDI sem arredondar).
    assert abs(r.patrimonio_final - r.capital_inicial - (trades + cdi - ir_pago)) < Decimal("1e-15")
    assert sum((t.proventos for t in gravada.trades), Decimal(0)) == sum((c.liquido for c in r.creditos), Decimal(0))


def test_exercicio_a_valor_economico_na_call(gravada: RodadaGravada):
    (call,) = [t for t in gravada.trades if t.id_tese == "call"]
    serie = b.SERIE["PETRC21"]
    objeto = b.fechamento("PETR4", b.PREGAO_VENCIMENTO)
    assert call.motivo_saida == "exercicio" and objeto > serie.strike
    # A call recebe o intrínseco no fechamento do objeto; o trade da ação começa a esse preço.
    assert call.pnl_liquido == (objeto - serie.strike) * call.quantidade - call.valor_entrada


def test_metricas_da_rodada(gravada: RodadaGravada):
    texto = (gravada.diretorio / "metricas.json").read_text(encoding="utf-8")
    met = json.loads(texto)
    r = gravada.resultado
    assert met == gravada.metricas.model_dump(mode="json")
    assert Metricas.model_validate_json(texto) == gravada.metricas  # o contrato lê o arquivo de volta
    assert (met["split"], met["pregoes"]) == ("treino", len(b.PREGOES))
    assert met["carteira"]["patrimonio_final"] == f"{r.patrimonio_final:.2f}"
    assert met["ordens"]["recebidas"] == len(_ordens())
    assert met["ordens"]["recusadas"] == len(r.recusadas)
    assert met["trades"]["fechados"] + met["trades"]["abertos_no_fim"] == len(gravada.trades)
    assert met["saude"]["opcoes_marcadas_por_modelo"] == r.marcacoes_por_modelo > 0
    assert met["custos_ir"]["ir_a_pagar_no_fim"] == f"{r.conta.ir_a_pagar:.2f}"


def test_100_por_cento_cdi_tem_o_cdi_acumulado_e_sem_sharpe(base: Config, tmp_path: Path):
    g = _rodar(base, tmp_path, ordens=[])
    met = g.metricas
    assert met.benchmarks.cdi_acumulado == pytest.approx(float(e.cdi_acumulado() - 1), abs=1e-12)
    assert met.benchmarks.vs_cdi == pytest.approx(0.0, abs=1e-12)
    assert met.metrica_alvo.valor is None  # rende o CDI exato: excesso sem desvio
    assert met.metrica_alvo.drawdown_maximo == 0.0 and met.trades.fechados == 0
    assert pl.read_parquet(g.diretorio / "trades.parquet").height == 0
    assert dict(pl.read_parquet_schema(g.diretorio / "trades.parquet")) == SCHEMA_TRADES


def test_reprodutivel_byte_a_byte(base: Config, gravada: RodadaGravada, tmp_path: Path):
    outra = _rodar(base, tmp_path)
    assert outra.diretorio.name == gravada.diretorio.name
    assert hashes_dos_artefatos(outra.diretorio) == hashes_dos_artefatos(gravada.diretorio)
    # De novo no mesmo lugar: substitui a gravação anterior com os mesmos bytes.
    antes = hashes_dos_artefatos(outra.diretorio)
    assert hashes_dos_artefatos(_rodar(base, tmp_path).diretorio) == antes


def test_entrada_diferente_muda_o_nome_da_rodada(base: Config, gravada: RodadaGravada, tmp_path: Path):
    assert _rodar(base, tmp_path, ordens=b.ordens_ir()).diretorio.name != gravada.diretorio.name


def test_motor_log_sem_relogio(gravada: RodadaGravada):
    log = (gravada.diretorio / "motor.log").read_text(encoding="utf-8")
    linhas = log.splitlines()
    assert sum(1 for linha in linhas if linha.startswith("DEBUG mercado.backtest.motor: 2012-")) == len(b.PREGOES)
    (resumo,) = [linha for linha in linhas if linha.startswith("INFO mercado.backtest.motor:")]
    r = gravada.resultado
    assert f"{len(b.PREGOES)} pregões" in resumo and f"{r.patrimonio_final:.2f}" in resumo
    assert f"{len(r.execucoes)} execuções" in resumo and f"{r.ordens_recebidas} entregues ao motor" in resumo
    assert not re.search(r"\d{2}:\d{2}:\d{2}", log)


def test_visao_do_revisor_por_split(base: Config, gravada: RodadaGravada, tmp_path: Path):
    """A mesma simulação gravada como Validação e como Teste: só agregados e nada, respectivamente."""
    r = gravada.resultado
    trades = trades_da_rodada(r)
    for split, esperado in (("validacao", {"metricas.json"}), ("teste", None)):
        d = gravar_rodada(
            tmp_path,
            r,
            ordens=_ordens(),
            trades=trades,
            metricas=calcular_metricas(r, trades, split=split),
            procedencia=Procedencia(split, split == "teste", b.CARGA_ID, None, None),
            log_motor="",
        )
        assert d.name.startswith(f"{split}-")
        assert (d / "trades.parquet").exists()  # os artefatos completos ficam para o usuário
        if esperado is None:
            assert not (d / "revisor").exists()
        else:
            assert {a.name for a in (d / "revisor").iterdir()} == esperado


def test_trades_iguais_de_um_resultado_remontado(gravada: RodadaGravada):
    """O valor econômico das entregas de exercício está nas execuções: uma cópia (como um resultado lido do disco ou
    de um estado persistido) dá os mesmos trades."""
    r = copy.deepcopy(gravada.resultado)
    assert any(x.entrega_exercicio is not None for x in r.execucoes)
    assert tuple(trades_da_rodada(r)) == gravada.trades


def test_execucoes_parquet_traz_a_entrega_de_exercicio(gravada: RodadaGravada):
    execucoes = pl.read_parquet(gravada.diretorio / "execucoes.parquet")
    entregas = execucoes.filter(pl.col("entrega_id_tese").is_not_null())
    esperadas = [x for x in gravada.resultado.execucoes if x.entrega_exercicio is not None]
    assert entregas["entrega_id_tese"].to_list() == [
        x.entrega_exercicio.id_tese for x in esperadas if x.entrega_exercicio
    ]
    assert entregas["entrega_preco_referencia"].to_list() == [
        x.entrega_exercicio.preco_referencia.quantize(Decimal("1e-10")) for x in esperadas if x.entrega_exercicio
    ]


def test_regravar_substitui_sem_perder_a_anterior_se_a_troca_falha(
    gravada: RodadaGravada, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Se o diretório novo não entra no lugar, a gravação anterior volta e o temporário some."""
    r = gravada.resultado

    def gravar() -> Path:
        return gravar_rodada(
            tmp_path,
            r,
            ordens=_ordens(),
            trades=gravada.trades,
            metricas=gravada.metricas,
            procedencia=Procedencia("treino", False, b.CARGA_ID, None, None),
            log_motor="",
        )

    d = gravar()
    antes = hashes_dos_artefatos(d)
    original = Path.rename

    def rename(self: Path, alvo: Path) -> Path:
        if self.name.startswith(".gravando-"):
            raise OSError("falha simulada na troca")
        return original(self, alvo)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(OSError, match="falha simulada"):
        gravar()
    monkeypatch.undo()
    assert hashes_dos_artefatos(d) == antes
    assert sorted(a.name for a in tmp_path.iterdir()) == [d.name]  # sem .gravando-* nem .antigo-*


def test_avisos_do_motor_chegam_ao_terminal_e_ao_motor_log(caplog: pytest.LogCaptureFixture):
    """A captura do `motor.log` não corta a propagação: um WARNING ainda chega aos handlers de cima (o stderr)."""
    logger = logging.getLogger("mercado.backtest.motor")
    with caplog.at_level(logging.WARNING, logger="mercado"), capturar_log_do_motor() as buffer:
        logger.debug("por pregão")
        logger.warning("aviso do motor")
    assert "aviso do motor" in caplog.text and "por pregão" not in caplog.text
    assert buffer.getvalue().splitlines() == [
        "DEBUG mercado.backtest.motor: por pregão",
        "WARNING mercado.backtest.motor: aviso do motor",
    ]
