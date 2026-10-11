"""`config/estrategias.yaml`: parâmetros das Estratégias de referência e tolerâncias da sanidade (Tarefa 7)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from mercado.backtest.estrategias.config import (
    ARQUIVO_ESTRATEGIAS,
    MIN_SEMENTES_SANIDADE,
    carregar_cfg_estrategias,
    cfg_do_motor,
)


def test_configuracao_versionada_carrega_com_as_tolerancias_do_prd():
    cfg = carregar_cfg_estrategias()
    s = cfg.sanidade
    assert s.splits == ("treino", "validacao")
    assert s.sementes >= MIN_SEMENTES_SANIDADE == 20
    assert (s.bh_erro_anual_pp, s.cdi_erro, s.aleatoria_desvios) == (Decimal("0.5"), Decimal("0.0001"), 2)
    assert s.desempenho_max_segundos == 300 and s.multiplicador_sensibilidade == Decimal("1.5")
    assert 126 <= cfg.momentum.janela_pregoes <= 252  # 6–12 meses (RF-27)
    assert cfg.momentum.stop == Decimal("0.10") and cfg.venda_coberta.objeto == "BOVA11"


def test_benchmarks_usam_a_config_de_benchmark_e_as_demais_a_do_analista():
    cfg = carregar_cfg_estrategias()
    for benchmark in (cfg.bh_bova11, cfg.cdi, cfg.venda_coberta):
        assert cfg_do_motor(benchmark).versao.startswith("benchmark-")
    for analista in (cfg.momentum, cfg.aleatoria):
        motor = cfg_do_motor(analista)
        assert motor.risco.exigir_stop is True and not motor.versao.startswith("benchmark-")


def _yaml(tmp_path: Path, trocar: str, por: str) -> Path:
    texto = ARQUIVO_ESTRATEGIAS.read_text(encoding="utf-8")
    assert trocar in texto
    arquivo = tmp_path / "estrategias.yaml"
    arquivo.write_text(texto.replace(trocar, por), encoding="utf-8")
    return arquivo


@pytest.mark.parametrize(
    ("trocar", "por", "erro"),
    [
        ('stop_pct: "10"', "stop_pct: 10.0", "texto"),
        ("splits: [treino, validacao]", "splits: [treino, teste]", "travado"),
        ('stop_min_pct: "5"', 'stop_min_pct: "50"', "mínimo acima do máximo"),
        ("prazo_min_pregoes: 5", "prazo_min_pregoes: 500", "prazo_min_pregoes"),
        ("  n: 10", "  n: 0", "greater than or equal"),
    ],
)
def test_configuracao_invalida_e_recusada_com_o_caminho(tmp_path: Path, trocar: str, por: str, erro: str):
    arquivo = _yaml(tmp_path, trocar, por)
    with pytest.raises(ValueError, match=str(arquivo)) as excecao:
        carregar_cfg_estrategias(arquivo)
    assert erro in str(excecao.value)
