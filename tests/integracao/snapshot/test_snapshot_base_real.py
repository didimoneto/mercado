"""Snapshot na base real (techspec, "Testes de Sanidade"): 20 Datas de decisão sorteadas (semente fixa) no Treino e
na Validação passam no scanner de vazamento (datas posteriores a D e notas do Vault ocultas em D) e no orçamento de
tamanho. Marcado `lento` (~5 s por data); pula sem a base real em `data/`. Enquanto a base real não estiver apta, roda
com `permitir_nao_apta` (exploração: o Snapshot é o mesmo, só o aviso muda)."""

from __future__ import annotations

import random
from datetime import date
from pathlib import Path

import pytest

from mercado.config import VAULT_PADRAO, carregar_config
from mercado.pit.base_em import BaseEm
from mercado.snapshot import gerar as g
from mercado.snapshot.isolado import snapshot_isolado

pytestmark = pytest.mark.lento

SEMENTE = 20261011
N_DATAS = 20
INICIO, FIM = "2012-01-01", "2022-12-31"  # Treino e Validação; o Teste fica de fora


def _datas() -> list[date]:
    cfg = carregar_config()
    if not (cfg.parquet_dir / "pregoes").exists():
        pytest.skip("base real ausente em data/")
    with BaseEm(date(int(FIM[:4]), 12, 31), cfg=cfg, permitir_nao_apta=True) as base:
        pregoes = base.sql(
            f"SELECT data FROM pregoes WHERE data BETWEEN DATE '{INICIO}' AND DATE '{FIM}' ORDER BY data"
        )["data"].to_list()
    return sorted(random.Random(SEMENTE).sample(pregoes, N_DATAS))


def test_snapshot_de_20_datas_da_base_real(tmp_path: Path):
    datas = _datas()
    relatorio = []
    for d in datas:
        r = snapshot_isolado(d, tmp_path / d.isoformat(), vault=VAULT_PADRAO, permitir_nao_apta=True)
        tokens = {c: e.tokens_aprox for c, e in r.manifesto.arquivos.items()}
        relatorio.append((d, tokens["resumo.md"], max(v for c, v in tokens.items() if c != "resumo.md"), len(tokens)))
        assert r.ocorrencias == (), f"{d}: {r.ocorrencias[:5]}"
        assert tokens["resumo.md"] <= g.ORCAMENTO_RESUMO
        assert all(v <= g.ORCAMENTO_DETALHE for c, v in tokens.items() if c != "resumo.md")
        assert len(r.manifesto.universo) >= 20, f"{d}: Universo com {len(r.manifesto.universo)} ativos"
    for linha in relatorio:
        print("snapshot real", *linha)


def test_snapshot_anonimizado_de_20_datas_da_base_real(tmp_path: Path):
    """As mesmas 20 datas no modo anonimizado: o scanner do anonimizado (nenhuma data absoluta, ticker ou denominação
    real da base; notas ocultas da cópia sem Casos) fica limpo e o orçamento continua valendo."""
    for d in _datas():
        r = snapshot_isolado(d, tmp_path / d.isoformat(), vault=VAULT_PADRAO, permitir_nao_apta=True, semente=SEMENTE)
        tokens = {c: e.tokens_aprox for c, e in r.manifesto.arquivos.items()}
        assert r.ocorrencias == (), f"{d}: {r.ocorrencias[:5]}"
        assert r.mapa is not None and r.mapa.exists() and r.manifesto.d is None
        assert tokens["resumo.md"] <= g.ORCAMENTO_RESUMO
        assert all(v <= g.ORCAMENTO_DETALHE for c, v in tokens.items() if c != "resumo.md")
