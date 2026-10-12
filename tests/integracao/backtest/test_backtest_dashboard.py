"""Dashboard da Rodada e comparativo a partir de Rodadas do mercado de brinquedo (`backtest.relatorio`): o
`dashboard.html` entra nos artefatos, abre offline (plotly embutido, sem requisição externa), bate com o
`metricas.json`, acompanha a `suspeita` da sanidade e o comparativo de 3 Rodadas (função e CLI)."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fixtures import mercado_brinquedo as b
from typer.testing import CliRunner

from mercado.arquivos import texto_json
from mercado.backtest import sanidade as sn
from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.metricas import Metricas
from mercado.backtest.ordens import Ordem
from mercado.backtest.persistencia import diretorios_de_rodadas
from mercado.backtest.relatorio import comparativo as cmp
from mercado.backtest.relatorio import dashboard as d
from mercado.backtest.relatorio.artefatos import RodadaIlegivel, ler_rodada
from mercado.backtest.relatorio.figuras import curvas
from mercado.backtest.relatorio.pagina import AVISO, referencias_externas
from mercado.backtest.rodada import PedidoRodada, RodadaGravada, rodar_e_gravar
from mercado.cli import app
from mercado.config import Config

LIMITE_BYTES = 20 * 1024 * 1024
SECOES = ("cabecalho", "metricas", "patrimonio", "drawdown", "exposicao", "custos-ir", "trades")


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Config:
    return b.gravar_base(tmp_path_factory.mktemp("dados"))


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("runs")


def _rodar(base: Config, runs: Path, ordens: list[Ordem]) -> RodadaGravada:
    return rodar_e_gravar(
        ordens, PedidoRodada("treino"), cfg_backtest_padrao(), runs=runs, cfg_dados=base, calendario=b.CALENDARIO
    )


@pytest.fixture(scope="module")
def rodadas(base: Config, runs: Path) -> list[RodadaGravada]:
    return [_rodar(base, runs, o) for o in (b.ordens_ir(), b.ordens_opcoes(), b.ordens_eventos())]


def _dados_trades(html: str) -> dict:
    m = re.search(r'<script type="application/json" id="trades-dados">(.*?)</script>', html, re.S)
    assert m is not None
    return json.loads(m.group(1))


def test_dashboard_entra_nos_artefatos_e_fora_do_revisor(rodadas: list[RodadaGravada]):
    for r in rodadas:
        assert (r.diretorio / d.ARQUIVO_DASHBOARD).is_file()
        assert not (r.diretorio / "revisor" / d.ARQUIVO_DASHBOARD).exists()
        assert not list(r.diretorio.glob("*.tmp"))


def test_dashboard_abre_offline_com_todas_as_secoes(rodadas: list[RodadaGravada]):
    for r in rodadas:
        html = (r.diretorio / d.ARQUIVO_DASHBOARD).read_text(encoding="utf-8")
        assert html.startswith("<!DOCTYPE html>") and html.rstrip().endswith("</html>")
        assert AVISO in html
        assert f"Rodada {r.diretorio.name}" in html
        for secao in SECOES:
            assert f'<section id="{secao}"' in html or f'<header id="{secao}"' in html, secao
        for grafico in ("patrimonio", "drawdown", "exposicao", "custos-ir"):
            assert f'id="grafico-{grafico}"' in html
        assert len(re.findall(r"\* plotly\.js v\d", html)) == 1  # embutido uma vez
        assert not re.search(r"<script[^>]*\bsrc=", html)  # nenhum script de fora
        assert referencias_externas(html) == []
        assert len(html.encode()) < LIMITE_BYTES
        assert 'id="suspeita"' not in html  # Rodada sem suspeita


def test_tabela_de_trades_tem_todos_os_trades(rodadas: list[RodadaGravada]):
    for r in rodadas:
        html = (r.diretorio / d.ARQUIVO_DASHBOARD).read_text(encoding="utf-8")
        dados = _dados_trades(html)
        trades = pl.read_parquet(r.diretorio / "trades.parquet")
        assert len(dados["linhas"]) == trades.height == len(r.trades)
        campos = [c["campo"] for c in dados["colunas"]]
        ids = [linha[campos.index("id_tese")] for linha in dados["linhas"]]
        assert ids == [t.id_tese for t in r.trades]
        assert f"<h2>Trades ({trades.height})</h2>" in html


def test_secoes_batem_com_o_metricas_json(rodadas: list[RodadaGravada]):
    for r in rodadas:
        dados = ler_rodada(r.diretorio)
        m = dados.metricas
        assert m == r.metricas
        c = curvas(dados.patrimonio, dados.capital_inicial)
        assert c.carteira[-1] - 1 == pytest.approx(m.carteira.retorno_total, abs=1e-12)
        assert c.cdi[-1] - 1 == pytest.approx(m.benchmarks.cdi_acumulado, abs=1e-12)
        assert m.benchmarks.ibov is not None and c.ibov[-1] is not None
        assert c.ibov[-1] - 1 == pytest.approx(m.benchmarks.ibov, abs=1e-12)
        assert max(c.drawdown) == pytest.approx(m.metrica_alvo.drawdown_maximo, abs=1e-12)
        exp = d.exposicao(dados.posicoes, dados.patrimonio)
        assert m.carteira.exposicao_media is not None
        assert sum(exp.total) / len(exp.total) == pytest.approx(m.carteira.exposicao_media, abs=1e-12)
        meses = d.custos_ir_por_mes(dados.execucoes, dados.ir)
        assert sum((x.custos for x in meses), Decimal(0)).quantize(Decimal("0.01")) == m.custos_ir.custos


def test_dashboard_e_reprodutivel(rodadas: list[RodadaGravada]):
    r = rodadas[0]
    antes = (r.diretorio / d.ARQUIVO_DASHBOARD).read_bytes()
    d.gerar_dashboard(r.diretorio)
    assert (r.diretorio / d.ARQUIVO_DASHBOARD).read_bytes() == antes


def test_sanidade_reprovada_poe_a_suspeita_em_destaque_no_dashboard(base: Config, tmp_path: Path):
    gravada = _rodar(base, tmp_path, b.ordens_ir())
    assert gravada.chave.texto is not None
    reprovada = sn.ResultadoSanidade(
        chave=gravada.chave.texto,
        carga_id=gravada.chave.carga_id,
        commit=gravada.chave.commit,
        diff_sha256=gravada.chave.diff_sha256,
        base_apta=True,
        versao_estrategias="estrategias-1",
        checagens=(sn.Checagem(nome="cdi", split="treino", ok=False, valor=1, limite=0.01, detalhe="x"),),
        rodadas=(),
    )
    assert sn.marcar_rodadas(tmp_path, reprovada) == [gravada.diretorio]
    html = (gravada.diretorio / d.ARQUIVO_DASHBOARD).read_text(encoding="utf-8")
    assert '<section id="suspeita"><div class="suspeita" role="alert"><strong>RODADA SUSPEITA' in html
    assert html.index('id="suspeita"') < html.index('id="metricas"')  # antes dos números
    metricas = Metricas.model_validate_json((gravada.diretorio / "metricas.json").read_text(encoding="utf-8"))
    assert metricas.suspeita == sn.motivo_da_sanidade(reprovada)


def _reprovada(gravada: RodadaGravada) -> sn.ResultadoSanidade:
    assert gravada.chave.texto is not None
    return sn.ResultadoSanidade(
        chave=gravada.chave.texto,
        carga_id=gravada.chave.carga_id,
        commit=gravada.chave.commit,
        diff_sha256=gravada.chave.diff_sha256,
        base_apta=True,
        versao_estrategias="estrategias-1",
        checagens=(sn.Checagem(nome="cdi", split="treino", ok=False, valor=1, limite=0.01, detalhe="x"),),
        rodadas=(),
    )


def _gravar_suspeita_sem_refazer_o_dashboard(diretorio: Path, suspeita: str | None) -> None:
    """Simula uma marcação interrompida entre os JSON e o HTML (ou um dashboard que falhou)."""
    for arquivo in (diretorio / "metricas.json", diretorio / "revisor" / "metricas.json"):
        metricas = Metricas.model_validate_json(arquivo.read_text(encoding="utf-8"))
        arquivo.write_text(texto_json(metricas.model_copy(update={"suspeita": suspeita}).model_dump(mode="json")))


def test_marcacao_refaz_o_dashboard_que_ficou_para_tras(base: Config, tmp_path: Path):
    gravada = _rodar(base, tmp_path, b.ordens_ir())
    reprovada = _reprovada(gravada)
    _gravar_suspeita_sem_refazer_o_dashboard(gravada.diretorio, sn.motivo_da_sanidade(reprovada))
    arquivo = gravada.diretorio / d.ARQUIVO_DASHBOARD
    assert 'class="suspeita"' not in arquivo.read_text(encoding="utf-8")
    assert not d.dashboard_em_dia(gravada.diretorio, sn.motivo_da_sanidade(reprovada))
    # O metricas.json já está certo; o dashboard não: a marcação o refaz mesmo assim.
    assert sn.marcar_rodadas(tmp_path, reprovada) == [gravada.diretorio]
    html = arquivo.read_text(encoding="utf-8")
    assert 'class="suspeita"' in html
    assert d.suspeita_no_dashboard(arquivo) == sn.motivo_da_sanidade(reprovada)
    assert sn.marcar_rodadas(tmp_path, reprovada) == []  # em dia: nada a refazer


def test_dashboard_que_falha_nao_impede_a_marcacao_das_outras(
    base: Config, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    gravadas = sorted(
        (_rodar(base, tmp_path, o) for o in (b.ordens_ir(), b.ordens_opcoes())), key=lambda g: g.diretorio.name
    )
    quebrada, boa = gravadas
    reprovada = _reprovada(boa)
    assert _reprovada(quebrada).chave == reprovada.chave
    (quebrada.diretorio / "patrimonio.parquet").write_bytes(b"isto nao e parquet")
    with caplog.at_level("ERROR", logger=sn.__name__):
        alteradas = sn.marcar_rodadas(tmp_path, reprovada)
    assert alteradas == [quebrada.diretorio, boa.diretorio]  # o metricas.json da quebrada mudou mesmo assim
    assert any(str(quebrada.diretorio) in r.getMessage() for r in caplog.records)
    motivo = sn.motivo_da_sanidade(reprovada)
    for g in gravadas:
        assert (
            Metricas.model_validate_json((g.diretorio / "metricas.json").read_text(encoding="utf-8")).suspeita == motivo
        )
    assert d.dashboard_em_dia(boa.diretorio, motivo)
    assert not d.dashboard_em_dia(quebrada.diretorio, motivo)  # fica para a próxima marcação
    assert not d.precisa_refazer(boa.diretorio, motivo)
    assert d.precisa_refazer(quebrada.diretorio, motivo)
    (boa.diretorio / d.ARQUIVO_DASHBOARD).unlink()
    assert not d.precisa_refazer(boa.diretorio, motivo)  # sem dashboard não há o que refazer


def test_parquet_fora_do_contrato_nao_impede_a_marcacao_das_outras(
    base: Config, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    gravadas = sorted(
        (_rodar(base, tmp_path, o) for o in (b.ordens_ir(), b.ordens_opcoes())), key=lambda g: g.diretorio.name
    )
    quebrada, boa = gravadas
    reprovada = _reprovada(boa)
    # Parquet legível, mas sem as colunas que o dashboard usa: passa por `ler_rodada` e falha ao montar.
    for nome in ("execucoes", "ir"):
        pl.DataFrame({"x": [1]}).write_parquet(quebrada.diretorio / f"{nome}.parquet")
    with caplog.at_level("ERROR", logger=sn.__name__):
        alteradas = sn.marcar_rodadas(tmp_path, reprovada)
    assert alteradas == [quebrada.diretorio, boa.diretorio]
    assert any(str(quebrada.diretorio) in r.getMessage() for r in caplog.records)
    motivo = sn.motivo_da_sanidade(reprovada)
    assert d.dashboard_em_dia(boa.diretorio, motivo)
    assert not d.dashboard_em_dia(quebrada.diretorio, motivo)


def test_dashboard_corrompido_e_refeito_na_marcacao(base: Config, tmp_path: Path):
    gravada = _rodar(base, tmp_path, b.ordens_ir())
    reprovada = _reprovada(gravada)
    arquivo = gravada.diretorio / d.ARQUIVO_DASHBOARD
    arquivo.write_bytes(b"\xff\xfe\x00 nao e utf-8 \x80\x81")
    assert d.suspeita_no_dashboard(arquivo) is None
    assert sn.marcar_rodadas(tmp_path, reprovada) == [gravada.diretorio]
    assert d.suspeita_no_dashboard(arquivo) == sn.motivo_da_sanidade(reprovada)


# --- comparativo -----------------------------------------------------------------------------------------------------


def test_comparativo_de_tres_rodadas(rodadas: list[RodadaGravada], runs: Path):
    diretorios = [r.diretorio for r in rodadas]
    caminho = cmp.gerar_comparativo(diretorios)
    assert caminho == runs / cmp.DIR_COMPARATIVOS / cmp.nome_do_comparativo([p.name for p in diretorios])
    html = caminho.read_text(encoding="utf-8")
    assert AVISO in html and "Comparativo de 3 Rodadas" in html
    cabecalho = re.search(r'<table class="metricas"><thead><tr>(.*?)</tr></thead>', html, re.S)
    assert cabecalho is not None
    colunas = re.findall(r"<th>(.*?)</th>", cabecalho.group(1))
    assert colunas == ["Métrica", *(f"{r.diretorio.name} ({cfg_backtest_padrao().versao})" for r in rodadas)]
    linha_sharpe = re.search(r"<tr><th>Sharpe sobre o CDI</th>((?:<td[^>]*>.*?</td>){3})</tr>", html)
    assert linha_sharpe is not None
    for grafico in ("patrimonio", "drawdown"):
        assert f'id="grafico-{grafico}"' in html
    for r in rodadas:  # uma curva por Rodada nas duas figuras
        assert html.count(f'"name":"{r.diretorio.name} ({cfg_backtest_padrao().versao})"') == 2
    assert len(re.findall(r"\* plotly\.js v\d", html)) == 1
    assert referencias_externas(html) == [] and len(html.encode()) < LIMITE_BYTES
    # Determinístico e fora da lista de Rodadas.
    assert cmp.gerar_comparativo(diretorios).read_bytes() == caminho.read_bytes()
    assert set(diretorios_de_rodadas(runs)) == set(diretorios)


def test_comparativo_recusa_menos_de_duas_repetida_e_o_que_nao_e_rodada(rodadas: list[RodadaGravada], tmp_path: Path):
    um = rodadas[0].diretorio
    with pytest.raises(cmp.ComparacaoInvalida, match="ao menos 2"):
        cmp.gerar_comparativo([um])
    with pytest.raises(cmp.ComparacaoInvalida, match="repetida"):
        cmp.gerar_comparativo([um, um])
    with pytest.raises(RodadaIlegivel, match="não é uma Rodada"):
        cmp.gerar_comparativo([um, tmp_path])


def test_cli_comparar(rodadas: list[RodadaGravada], runs: Path, tmp_path: Path):
    runner = CliRunner()
    saida = tmp_path / "comp.html"
    nomes = [r.diretorio.name for r in rodadas]
    resultado = runner.invoke(app, ["backtest", "comparar", *nomes, "--runs", str(runs), "--saida", str(saida)])
    assert resultado.exit_code == 0, resultado.output
    assert f"comparativo: {saida}" in resultado.stdout and AVISO in resultado.stdout
    assert saida.is_file()
    # Diretório (caminho) também vale; uma Rodada só é recusada (2).
    resultado = runner.invoke(app, ["backtest", "comparar", str(rodadas[0].diretorio), "--runs", str(runs)])
    assert resultado.exit_code == 2 and "Comparação recusada" in resultado.output
    resultado = runner.invoke(app, ["backtest", "comparar", nomes[0], "nao-existe", "--runs", str(runs)])
    assert resultado.exit_code == 2 and "não é uma Rodada gravada" in resultado.output


def test_cli_comparar_prefere_a_rodada_em_runs_a_uma_pasta_local_homonima(
    rodadas: list[RodadaGravada], runs: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    nomes = [r.diretorio.name for r in rodadas[:2]]
    monkeypatch.chdir(tmp_path)
    for nome in nomes:
        (tmp_path / nome).mkdir()  # pasta local vazia com o nome da Rodada
    saida = tmp_path / "comp.html"
    resultado = CliRunner().invoke(app, ["backtest", "comparar", *nomes, "--runs", str(runs), "--saida", str(saida)])
    assert resultado.exit_code == 0, resultado.output
    assert saida.is_file()
