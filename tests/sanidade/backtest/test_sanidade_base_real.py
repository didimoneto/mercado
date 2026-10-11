"""Sanidade do motor na base real (PRD "Objetivos"; Tarefa 7.4): `-m lento`, ~10–15 min.

Pulado quando a base não está apta (a sanidade na base não apta é só exploração: `mercado backtest sanidade
--permitir-nao-apta`). Numa base apta, todas as tolerâncias têm de passar (ou o desvio ser explicado e a tolerância
revista em `config/estrategias.yaml`).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from mercado.backtest.estrategias.config import carregar_cfg_estrategias
from mercado.backtest.referencia import rodar_sanidade
from mercado.config import carregar_config
from mercado.pit.base_em import BaseEm, BaseNaoApta

pytestmark = pytest.mark.lento


def test_sanidade_na_base_real(tmp_path: Path):
    cfg_dados = carregar_config()
    try:
        with BaseEm(date(2022, 12, 31), cfg=cfg_dados):
            pass
    except BaseNaoApta as erro:
        pytest.skip(f"base real não apta: {erro}")
    resultado = rodar_sanidade(cfg_estrategias=carregar_cfg_estrategias(), runs=tmp_path, cfg_dados=cfg_dados)
    reprovadas = [f"{c.nome}/{c.split}: {c.detalhe}" for c in resultado.reprovadas]
    assert resultado.aprovada, reprovadas
    assert {c.split for c in resultado.checagens} == {"treino", "validacao"}
