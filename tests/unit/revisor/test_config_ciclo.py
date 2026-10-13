"""`config/ciclo.yaml` (`mercado.revisor.config`): os parâmetros da seleção, do contador e do Teste periódico."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from mercado.backtest.metricas import LIMITE_DRAWDOWN
from mercado.revisor.config import ARQUIVO_CFG_CICLO, CfgCicloInvalida, carregar_cfg_ciclo, cfg_ciclo_padrao


def _yaml(**trocas: object) -> dict[str, object]:
    dados = yaml.safe_load(ARQUIVO_CFG_CICLO.read_text(encoding="utf-8"))
    for caminho, valor in trocas.items():
        secao, chave = caminho.split("__")
        dados[secao][chave] = valor
    return dados


def _gravar(tmp_path: Path, dados: dict[str, object]) -> Path:
    arquivo = tmp_path / "ciclo.yaml"
    arquivo.write_text(yaml.safe_dump(dados, allow_unicode=True), encoding="utf-8")
    return arquivo


def test_padrao_tem_os_parametros_do_prd():
    cfg = cfg_ciclo_padrao()
    assert cfg.selecao.delta_sharpe_min == Decimal("0.10")
    assert cfg.selecao.drawdown_max == Decimal("0.20")
    assert cfg.tentativas.alerta_acima_de == 30
    assert cfg.teste.fator_sharpe == Decimal("0.5")
    assert cfg.teste.drawdown_max == Decimal("0.20")
    assert cfg.teste.a_cada_promocoes == 5
    assert (cfg.bootstrap.reamostragens, cfg.bootstrap.confianca, cfg.bootstrap.semente) == (5000, Decimal("0.9"), 0)


def test_padrao_do_raiox_e_da_amostra():
    cfg = cfg_ciclo_padrao()
    assert (cfg.raiox.janela_tendencia_pregoes, cfg.raiox.janela_volatilidade_pregoes) == (200, 21)
    assert (cfg.raiox.volatilidade_baixa, cfg.raiox.volatilidade_alta) == (Decimal("0.15"), Decimal("0.25"))
    assert (cfg.raiox.janela_selic_dias, cfg.raiox.faixas_prazo_pregoes) == (365, (5, 20, 60))
    assert (cfg.amostra.piores, cfg.amostra.melhores, cfg.amostra.aleatorios, cfg.amostra.semente) == (10, 10, 10, 0)


def test_limite_de_drawdown_e_o_da_metrica_alvo():
    """ADR 0003: o limite do `ciclo.yaml` não pode divergir do que o `metricas.json` usa na `violacao_drawdown`."""
    cfg = cfg_ciclo_padrao()
    assert float(cfg.selecao.drawdown_max) == LIMITE_DRAWDOWN == float(cfg.teste.drawdown_max)


@pytest.mark.parametrize("secao", ["selecao", "teste"])
def test_recusa_limite_de_drawdown_diferente_do_adr(tmp_path: Path, secao: str):
    with pytest.raises(CfgCicloInvalida, match="ADR 0003"):
        carregar_cfg_ciclo(_gravar(tmp_path, _yaml(**{f"{secao}__drawdown_max_pct": "25"})))


def test_recusa_numero_como_float_do_yaml(tmp_path: Path):
    with pytest.raises(CfgCicloInvalida, match="texto"):
        carregar_cfg_ciclo(_gravar(tmp_path, _yaml(selecao__delta_sharpe_min=0.1)))


def test_recusa_campo_desconhecido(tmp_path: Path):
    with pytest.raises(CfgCicloInvalida):
        carregar_cfg_ciclo(_gravar(tmp_path, _yaml(selecao__outro="1")))


@pytest.mark.parametrize(
    "troca",
    [
        {"tentativas__alerta_acima_de": 0},
        {"teste__a_cada_promocoes": 0},
        {"bootstrap__reamostragens": 10},
        {"bootstrap__confianca_pct": "100"},
        {"selecao__delta_sharpe_min": "-0.1"},
        {"raiox__volatilidade_baixa_pct": "30"},
        {"raiox__faixas_prazo_pregoes": [20, 5]},
        {"raiox__faixas_prazo_pregoes": [0, 5]},
        {"raiox__faixas_prazo_pregoes": []},
        {"raiox__janela_tendencia_pregoes": 1},
        {"amostra__piores": -1},
    ],
)
def test_recusa_valores_fora_da_faixa(tmp_path: Path, troca: dict[str, object]):
    with pytest.raises(CfgCicloInvalida):
        carregar_cfg_ciclo(_gravar(tmp_path, _yaml(**troca)))


def test_arquivo_inexistente(tmp_path: Path):
    with pytest.raises(CfgCicloInvalida, match="não existe"):
        carregar_cfg_ciclo(tmp_path / "nada.yaml")
