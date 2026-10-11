"""Estratégias de referência e sanidade de ponta a ponta no mercado de brinquedo gravado em disco (Tarefa 7):
Rodadas de cada estratégia (invariantes contábeis), reprodução pelo `ordens.jsonl`, CLI `referencia` e `sanidade`
e a marca `suspeita`."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import mercado_brinquedo as b
from typer.testing import CliRunner

from mercado import cli
from mercado.backtest import sanidade as sn
from mercado.backtest.estrategias.config import ARQUIVO_ESTRATEGIAS, CfgEstrategias, carregar_cfg_estrategias
from mercado.backtest.metricas import Metricas
from mercado.backtest.ordens import ler_ordens
from mercado.backtest.persistencia import hashes_dos_artefatos
from mercado.backtest.referencia import RodadaReferencia, rodar_referencia, rodar_sanidade
from mercado.backtest.rodada import PedidoRodada, rodar_e_gravar
from mercado.cli import app
from mercado.config import Config

runner = CliRunner()


def _cfg_brinquedo(sementes: int = 20, sementes_sensibilidade: int = 2) -> CfgEstrategias:
    """A configuração versionada com o que o brinquedo exige: 60 pregões (janela curta), opções só de PETR4."""
    cfg = carregar_cfg_estrategias()
    return cfg.model_copy(
        update={
            "momentum": cfg.momentum.model_copy(update={"janela_pregoes": 10, "n": 2}),
            "venda_coberta": cfg.venda_coberta.model_copy(update={"objeto": "PETR4", "pregoes_minimos": 5}),
            "sanidade": cfg.sanidade.model_copy(
                update={
                    "splits": ("treino",),
                    "sementes": sementes,
                    "sementes_sensibilidade": sementes_sensibilidade,
                }
            ),
        }
    )


def _yaml_brinquedo(tmp_path: Path, *, sementes: int, bh_erro: str = "0.5") -> Path:
    texto = ARQUIVO_ESTRATEGIAS.read_text(encoding="utf-8")
    trocas = {
        "janela_pregoes: 252": "janela_pregoes: 10",
        "objeto: BOVA11": "objeto: PETR4",
        "pregoes_minimos: 10": "pregoes_minimos: 5",
        "splits: [treino, validacao]": "splits: [treino]",
        "sementes: 20 ": f"sementes: {sementes} ",
        "sementes_sensibilidade: 5": "sementes_sensibilidade: 1",
        'bh_erro_anual_pp: "0.5"': f'bh_erro_anual_pp: "{bh_erro}"',
    }
    for de, para in trocas.items():
        assert de in texto, de
        texto = texto.replace(de, para)
    arquivo = tmp_path / "estrategias.yaml"
    for nome in ("backtest.yaml", "backtest_benchmark.yaml"):  # o `config` é relativo à pasta do arquivo
        (tmp_path / nome).write_text((ARQUIVO_ESTRATEGIAS.parent / nome).read_text(encoding="utf-8"))
    arquivo.write_text(texto, encoding="utf-8")
    return arquivo


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))
    return b.gravar_base(tmp_path / "dados")


def _rodar(nome: str, base: Config, runs: Path, **extra: object) -> list[RodadaReferencia]:
    return rodar_referencia(
        nome,  # type: ignore[arg-type]
        "treino",
        cfg_estrategias=_cfg_brinquedo(),
        runs=runs,
        cfg_dados=base,
        calendario=b.CALENDARIO,
        **extra,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize("nome", ["bh_bova11", "cdi", "momentum", "venda_coberta"])
def test_rodada_de_cada_estrategia_fecha_a_conta(nome: str, base: Config, tmp_path: Path):
    (rodada,) = _rodar(nome, base, tmp_path / "runs")
    resultado = rodada.gravada.resultado
    for dia in resultado.patrimonio:
        assert dia.patrimonio == dia.caixa + dia.valor_posicoes
        assert dia.caixa >= 0
    assert all(p.quantidade > 0 for p in resultado.posicoes if p.classe != "opcao")
    assert not resultado.recusadas, [r.motivo for r in resultado.recusadas]
    ordens = ler_ordens(rodada.gravada.diretorio / "ordens.jsonl")
    assert ordens.ordens == rodada.gravada.ordens and not ordens.invalidas
    assert rodada.gravada.metricas.suspeita is None  # base apta, sem sanidade registrada


def test_buy_and_hold_e_cdi_batem_com_o_esperado_do_brinquedo(base: Config, tmp_path: Path):
    (bh,) = _rodar("bh_bova11", base, tmp_path / "runs")
    (cdi,) = _rodar("cdi", base, tmp_path / "runs")
    assert bh.gravada.resultado.patrimonio_final.quantize(Decimal("0.01")) == Decimal("109668.49")  # LEIAME
    assert len(bh.gravada.ordens) == 1 and not cdi.gravada.ordens
    assert cdi.gravada.metricas.carteira.retorno_total == pytest.approx(cdi.gravada.metricas.benchmarks.cdi_acumulado)


def test_venda_coberta_lanca_a_call_e_e_exercida_no_vencimento(base: Config, tmp_path: Path):
    (rodada,) = _rodar("venda_coberta", base, tmp_path / "runs")
    instrumentos = [(o.acao, o.instrumento, o.series) for o in rodada.gravada.ordens]
    assert instrumentos == [("abrir", "acao", ()), ("abrir", "venda_coberta", ("PETRC22",))]
    (fato,) = rodada.gravada.resultado.fatos_opcoes
    assert fato.tipo == "vencimento" and fato.desfechos[0][2] == "exercicio"  # PETR4 a 22,65 > strike 22


def test_estrategia_reproduz_byte_a_byte_pelo_ordens_jsonl(base: Config, tmp_path: Path):
    """A Rodada decidida pregão a pregão e a mesma Rodada lida do `ordens.jsonl` dela gravam os mesmos bytes."""
    (rodada,) = _rodar("aleatoria", base, tmp_path / "estrategia", sementes=1, semente_inicial=5)
    gravada = rodada.gravada
    leitura = ler_ordens(gravada.diretorio / "ordens.jsonl")
    assert len(leitura.ordens) > 3
    de_novo = rodar_e_gravar(
        leitura.ordens,
        PedidoRodada("treino"),
        gravada.resultado.cfg,
        runs=tmp_path / "arquivo",
        cfg_dados=base,
        calendario=b.CALENDARIO,
    )
    assert de_novo.diretorio.name == gravada.diretorio.name
    assert hashes_dos_artefatos(de_novo.diretorio) == hashes_dos_artefatos(gravada.diretorio)


def test_aleatoria_uma_rodada_por_semente(base: Config, tmp_path: Path):
    rodadas = _rodar("aleatoria", base, tmp_path / "runs", sementes=3)
    assert [r.semente for r in rodadas] == [1, 2, 3]
    assert len({r.gravada.diretorio for r in rodadas}) == 3
    with pytest.raises(ValueError, match="sementes"):
        _rodar("bh_bova11", base, tmp_path / "runs", sementes=2)


def test_sanidade_no_brinquedo_grava_resultado_e_marca_as_rodadas(base: Config, tmp_path: Path):
    runs = tmp_path / "runs"
    avisos: list[str] = []
    resultado = rodar_sanidade(
        cfg_estrategias=_cfg_brinquedo(), runs=runs, cfg_dados=base, calendario=b.CALENDARIO, progresso=avisos.append
    )
    por_nome = {c.nome: c for c in resultado.checagens}
    assert set(por_nome) == {
        "bh_bova11",
        "cdi",
        "aleatoria",
        "aleatoria_sem_lucro",
        "venda_coberta",
        "desempenho",
        "sensibilidade_custos",
    }
    assert por_nome["cdi"].ok is True and por_nome["cdi"].valor == pytest.approx(0, abs=1e-9)
    assert por_nome["venda_coberta"].ok is True and "1 exercícios" in por_nome["venda_coberta"].detalhe
    assert por_nome["aleatoria"].ok is True and por_nome["aleatoria_sem_lucro"].ok is True
    assert por_nome["desempenho"].ok is True and por_nome["sensibilidade_custos"].ok is True
    # 59 retornos diários: o custo de entrada anualizado passa de 0,5 p.p. (só a base real mede a tolerância).
    assert por_nome["bh_bova11"].ok is False
    assert not resultado.aprovada and resultado.base_apta
    assert len(resultado.rodadas) == 3 + 20 + 2 + 2  # bh, cdi, vc, 20 sementes; sensibilidade: bh, vc, 2 sementes
    arquivo = runs / "sanidade" / f"{resultado.chave}.json"
    assert json.loads(arquivo.read_text(encoding="utf-8"))["aprovada"] is False
    motivo = sn.motivo_da_sanidade(resultado)
    assert motivo is not None and "bh_bova11/treino" in motivo
    for nome in resultado.rodadas:
        for metricas in (runs / nome / "metricas.json", runs / nome / "revisor" / "metricas.json"):
            assert Metricas.model_validate_json(metricas.read_text(encoding="utf-8")).suspeita == motivo
    assert any(a.startswith("suspeita atualizada:") for a in avisos)
    # Uma Rodada nova na mesma base e código já nasce suspeita.
    (nova,) = rodar_referencia(
        "momentum",
        "treino",
        cfg_estrategias=_cfg_brinquedo(),
        runs=runs,
        cfg_dados=base,
        calendario=b.CALENDARIO,
    )
    assert nova.gravada.metricas.suspeita == motivo


# --- CLI --------------------------------------------------------------------------------------------------------------


def test_cli_referencia_aleatoria_com_sementes(base: Config, tmp_path: Path):
    arquivo = _yaml_brinquedo(tmp_path, sementes=20)
    resultado = runner.invoke(
        app,
        [
            "backtest",
            "referencia",
            "aleatoria",
            "--split",
            "treino",
            "--sementes",
            "2",
            "--estrategias",
            str(arquivo),
            "--runs",
            str(tmp_path / "runs"),
        ],
    )
    assert resultado.exit_code == 0, resultado.output
    assert "aleatoria (semente 1) treino 2012-01-02 a 2012-03-27: retorno" in resultado.stdout
    assert "aleatoria (semente 2)" in resultado.stdout and "nem é recomendação" in resultado.stdout
    assert len(list((tmp_path / "runs").iterdir())) == 2


@pytest.mark.parametrize(
    ("argumentos", "mensagem"),
    [
        (["martingale", "--split", "treino"], "estratégia desconhecida"),
        (["bh_bova11", "--split", "treino", "--sementes", "3"], "só vale para a estratégia aleatória"),
        (["aleatoria", "--split", "treino", "--sementes", "0"], "sementes precisa ser >= 1"),
        (["cdi", "--split", "teste"], "--incluir-teste"),
        (["cdi", "--split", "futuro"], "Split desconhecido"),
    ],
)
def test_cli_referencia_recusada(base: Config, tmp_path: Path, argumentos: list[str], mensagem: str):
    resultado = runner.invoke(app, ["backtest", "referencia", *argumentos, "--runs", str(tmp_path / "runs")])
    assert resultado.exit_code == 2, resultado.output
    assert mensagem in resultado.stderr


def test_cli_referencia_erro_interno_nao_vira_recusa(base: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Um ValueError de dentro da simulação (invariante do motor, CDI ausente) é erro (1), não Rodada recusada (2)."""

    def quebrada(*_args: object, **_kwargs: object) -> None:
        raise ValueError("invariante do motor violado")

    monkeypatch.setattr(cli, "rodar_referencia", quebrada)
    resultado = runner.invoke(app, ["backtest", "referencia", "cdi", "--split", "treino", "--runs", str(tmp_path)])
    assert resultado.exit_code == 1
    assert isinstance(resultado.exception, ValueError)


def test_cli_referencia_em_base_nao_apta(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))
    b.gravar_base(tmp_path / "dados", apta=False)
    comando = ["backtest", "referencia", "cdi", "--split", "treino", "--runs", str(tmp_path / "runs")]
    recusada = runner.invoke(app, comando)
    assert recusada.exit_code == 2 and "não apta" in recusada.stderr
    explorada = runner.invoke(app, [*comando, "--permitir-nao-apta"])
    assert explorada.exit_code == 0, explorada.output
    assert "SUSPEITA: base não apta (carga brinquedo): Rodada só para exploração" in explorada.stdout


def test_cli_sanidade_reprovada_e_aprovada(base: Config, tmp_path: Path):
    reprovada = runner.invoke(
        app,
        [
            "backtest",
            "sanidade",
            "--estrategias",
            str(_yaml_brinquedo(tmp_path, sementes=3)),
            "--runs",
            str(tmp_path / "runs"),
        ],
    )
    assert reprovada.exit_code == 1, reprovada.output
    assert "[FORA DA TOLERÂNCIA] aleatoria (treino)" in reprovada.stdout  # 3 sementes < 20
    assert "sanidade REPROVADA" in reprovada.stdout
    tolerante = tmp_path / "tolerante"
    tolerante.mkdir()
    aprovada = runner.invoke(
        app,
        [
            "backtest",
            "sanidade",
            "--estrategias",
            str(_yaml_brinquedo(tolerante, sementes=20, bh_erro="5")),
            "--runs",
            str(tmp_path / "runs"),
        ],
    )
    assert aprovada.exit_code == 0, aprovada.output
    assert "[ok] cdi (treino)" in aprovada.stdout and "sanidade aprovada" in aprovada.stdout
    # A aprovada (mesma base e código) tira a marca das Rodadas da reprovada.
    for config in (tmp_path / "runs").glob("*/config.json"):
        metricas = Metricas.model_validate_json((config.parent / "metricas.json").read_text(encoding="utf-8"))
        assert metricas.suspeita is None
