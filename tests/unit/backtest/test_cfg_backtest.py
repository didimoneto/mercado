"""`config/backtest.yaml` (Regras de risco, lote, execução, eventos) e os Splits da Rodada."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from mercado.backtest.config import ARQUIVO_CFG_BACKTEST, carregar_cfg_backtest, cfg_backtest_padrao
from mercado.backtest.splits import SPLITS, SplitDesconhecido, SplitTravado, split_da_rodada
from mercado.config import RAIZ_PROJETO

D = Decimal
BENCHMARK = RAIZ_PROJETO / "config" / "backtest_benchmark.yaml"


def test_config_padrao_tem_os_valores_da_techspec():
    cfg = cfg_backtest_padrao()
    assert cfg.capital_inicial == Decimal("100000")
    r = cfg.risco
    assert r.risco_por_operacao == Decimal("0.01")
    assert [r.fator(c) for c in range(1, 6)] == [Decimal(f) for f in ("0.2", "0.4", "0.6", "0.8", "1.0")]
    with pytest.raises(ValueError, match="convicção"):
        r.fator(6)
    assert (r.premio_opcao_max, r.teto_ativo, r.teto_setor) == (Decimal("0.02"), Decimal("0.20"), Decimal("0.35"))
    assert (r.teto_premio_opcoes, r.exposicao_bruta_max) == (Decimal("0.10"), Decimal(1))
    assert r.exigir_stop is True
    assert (cfg.lote.padrao, cfg.lote.fracionario, cfg.lote.minimo) == (100, True, 1)
    e = cfg.execucao
    assert (e.janela_liquidez_pregoes, e.participacao_max) == (21, Decimal("0.10"))
    assert [(f.volume_minimo, f.bps) for f in e.slippage_acoes] == [
        (Decimal("100000000"), Decimal(5)),
        (Decimal("20000000"), Decimal(10)),
        (Decimal("5000000"), Decimal(25)),
        (Decimal(0), Decimal(50)),
    ]
    assert cfg.eventos.deslistagem_pregoes_sem_negocio == 21


def test_config_de_benchmark_so_relaxa_tetos_e_stop():
    padrao, bench = cfg_backtest_padrao(), carregar_cfg_backtest(BENCHMARK)
    assert (bench.risco.teto_ativo, bench.risco.teto_setor, bench.risco.exigir_stop) == (Decimal(1), Decimal(1), False)
    mesmos = padrao.risco.model_copy(update={"teto_ativo": Decimal(1), "teto_setor": Decimal(1), "exigir_stop": False})
    assert bench.risco == mesmos
    assert (bench.lote, bench.execucao, bench.capital_inicial) == (padrao.lote, padrao.execucao, padrao.capital_inicial)
    assert bench.versao == f"benchmark-1+{padrao.versao}"


def test_config_de_benchmark_so_guarda_as_sobreposicoes():
    """O arquivo de benchmark herda da padrão (`base`): slippage, lote e risco só se editam num lugar."""
    bruto = yaml.safe_load(BENCHMARK.read_text(encoding="utf-8"))
    assert bruto["base"] == "backtest.yaml"
    assert set(bruto) == {"base", "versao", "risco"}
    assert set(bruto["risco"]) == {"teto_ativo_pct", "teto_setor_pct", "exigir_stop"}


def test_base_mescla_por_secao_e_a_sobreposicao_vence(tmp_path: Path):
    base = _yaml_alterado(tmp_path, lambda c: c["execucao"].update(participacao_max_pct="7"))
    filho = tmp_path / "filho.yaml"
    filho.write_text(f"base: {base.name}\nversao: filho-1\nrisco:\n  teto_ativo_pct: '30'\n", encoding="utf-8")
    cfg = carregar_cfg_backtest(filho)
    assert (cfg.versao, cfg.risco.teto_ativo, cfg.execucao.participacao_max) == (
        f"filho-1+{cfg_backtest_padrao().versao}",
        D("0.30"),
        D("0.07"),
    )
    assert cfg.risco.teto_setor == cfg_backtest_padrao().risco.teto_setor  # o resto da seção vem da base


def test_versao_encadeada_leva_as_versoes_das_bases(tmp_path: Path):
    """Editar a base (trocando a versão dela) muda o rótulo de quem herda: Rodadas com Regras diferentes não
    registram a mesma versão."""
    (tmp_path / "backtest.yaml").write_text(ARQUIVO_CFG_BACKTEST.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "filho.yaml").write_text("base: backtest.yaml\nversao: filho-1\n", encoding="utf-8")
    (tmp_path / "neto.yaml").write_text("base: filho.yaml\nversao: neto-1\n", encoding="utf-8")
    assert carregar_cfg_backtest(tmp_path / "neto.yaml").versao == f"neto-1+filho-1+{cfg_backtest_padrao().versao}"


@pytest.mark.parametrize(
    ("conteudo", "trecho"),
    [
        ("base: nao_existe.yaml\nversao: x\n", "não existe"),
        ("base: 3\nversao: x\n", "caminho"),
        ("base: ciclo.yaml\nversao: x\n", "ciclo"),
        ("base: backtest.yaml\nversao: x\nrisco:\n  teto_ativo_pct: 20.0\n", "texto"),
        ("base: backtest.yaml\nrisco:\n  teto_ativo_pct: '20'\n", "própria `versao`"),
    ],
)
def test_base_invalida(tmp_path: Path, conteudo: str, trecho: str):
    (tmp_path / "backtest.yaml").write_text(ARQUIVO_CFG_BACKTEST.read_text(encoding="utf-8"), encoding="utf-8")
    arquivo = tmp_path / "ciclo.yaml"
    arquivo.write_text(conteudo, encoding="utf-8")
    with pytest.raises(ValueError, match=trecho):
        carregar_cfg_backtest(arquivo)


def test_base_sem_versao_e_recusada(tmp_path: Path):
    """Sem a versão da base, a versão composta esconderia a herança (`<filho>` em vez de `<filho>+<base>`)."""
    bruto = yaml.safe_load(ARQUIVO_CFG_BACKTEST.read_text(encoding="utf-8"))
    del bruto["versao"]
    (tmp_path / "backtest.yaml").write_text(yaml.safe_dump(bruto), encoding="utf-8")
    (tmp_path / "filho.yaml").write_text("base: backtest.yaml\nversao: filho-1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="configuração base sem versao"):
        carregar_cfg_backtest(tmp_path / "filho.yaml")


@pytest.mark.parametrize("conviccao", [0, 6])
def test_fator_fora_da_faixa_de_conviccao(conviccao: int):
    with pytest.raises(ValueError, match="fora de 1 a 5"):
        cfg_backtest_padrao().risco.fator(conviccao)


def _yaml_alterado(tmp_path: Path, alterar) -> Path:  # type: ignore[no-untyped-def]
    bruto = yaml.safe_load(ARQUIVO_CFG_BACKTEST.read_text(encoding="utf-8"))
    alterar(bruto)
    arquivo = tmp_path / "cfg.yaml"
    arquivo.write_text(yaml.safe_dump(bruto, allow_unicode=True), encoding="utf-8")
    return arquivo


@pytest.mark.parametrize(
    ("alterar", "trecho"),
    [
        (lambda c: c.update(capital_inicial=100000.0), "texto"),
        (lambda c: c["risco"].update(teto_ativo_pct=20.0), "texto"),
        (lambda c: c["risco"]["fator_conviccao"].pop(3), "fator_conviccao"),
        (lambda c: c["risco"]["fator_conviccao"].__setitem__(4, "0.1"), "não pode cair"),
        (lambda c: c["risco"]["fator_conviccao"].__setitem__(0, "0"), r"\(0, 1\]"),
        (lambda c: c["risco"].update(teto_ativo_pct="120"), "less than or equal"),
        (lambda c: c["risco"].update(instrumentos_permitidos=["acao", "venda_descoberta"]), "instrumentos"),
        (lambda c: c["execucao"]["slippage_acoes"].reverse(), "decrescente"),
        (lambda c: c["execucao"]["slippage_acoes"].pop(), "volume_minimo 0"),
        (lambda c: c.update(extra=1), "extra"),
    ],
)
def test_config_invalida(tmp_path: Path, alterar, trecho: str):  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError, match=trecho):
        carregar_cfg_backtest(_yaml_alterado(tmp_path, alterar))


def test_dump_da_config_recarrega_igual(tmp_path: Path):
    cfg = cfg_backtest_padrao()
    arquivo = tmp_path / "dump.yaml"
    dados = cfg.model_dump(mode="json")
    arquivo.write_text(yaml.safe_dump(dados, allow_unicode=True), encoding="utf-8")
    assert carregar_cfg_backtest(arquivo) == cfg


# --- Splits ----------------------------------------------------------------------------------------------------


def test_splits_do_adr_0002():
    assert {n: (s.inicio, s.fim) for n, s in SPLITS.items()} == {
        "treino": (date(2012, 1, 1), date(2019, 12, 31)),
        "validacao": (date(2020, 1, 1), date(2022, 12, 31)),
        "teste": (date(2023, 1, 1), date(2025, 12, 31)),
    }


def test_teste_travado_sem_pedido_explicito():
    with pytest.raises(SplitTravado, match="--incluir-teste"):
        split_da_rodada("teste")
    assert split_da_rodada("teste", incluir_teste=True).nome == "teste"
    assert split_da_rodada("treino").nome == "treino"


def test_split_desconhecido():
    with pytest.raises(SplitDesconhecido, match="desconhecido"):
        split_da_rodada("paper")


def test_deslistagem_precisa_de_pelo_menos_um_pregao(tmp_path: Path):
    bruto = yaml.safe_load(ARQUIVO_CFG_BACKTEST.read_text(encoding="utf-8"))
    bruto["eventos"]["deslistagem_pregoes_sem_negocio"] = 0
    arquivo = tmp_path / "backtest.yaml"
    arquivo.write_text(yaml.safe_dump(bruto), encoding="utf-8")
    with pytest.raises(ValueError, match="deslistagem_pregoes_sem_negocio"):
        carregar_cfg_backtest(arquivo)


def test_config_padrao_tem_a_secao_de_opcoes():
    opcoes = cfg_backtest_padrao().opcoes
    assert opcoes.lote == 100
    assert [(f.volume_minimo, f.k) for f in opcoes.slippage] == [
        (Decimal(1_000_000), Decimal("0.02")),
        (Decimal(100_000), Decimal("0.05")),
        (Decimal(0), Decimal("0.10")),
    ]
    assert (opcoes.passos_tempo, opcoes.passos_preco) == (50, 100)
    assert carregar_cfg_backtest(BENCHMARK).opcoes == opcoes


def test_faixas_de_slippage_de_opcoes_precisam_terminar_em_zero(tmp_path: Path):
    bruto = yaml.safe_load(ARQUIVO_CFG_BACKTEST.read_text(encoding="utf-8"))
    bruto["opcoes"]["slippage"] = [{"volume_minimo": "100", "k_pct": "5"}]
    arquivo = tmp_path / "backtest.yaml"
    arquivo.write_text(yaml.safe_dump(bruto), encoding="utf-8")
    with pytest.raises(ValueError, match="volume_minimo 0"):
        carregar_cfg_backtest(arquivo)
