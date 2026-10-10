"""Lote real de 2 notas com o Claude Code (consome o plano): `uv run pytest -m llm tests/llm/test_llm_vault_lote.py -s`.

Roda o curador e o verificador reais (prompts versionados de `prompts/vault/`) numa cópia do Vault real dentro de
um repositório git temporário — nunca no `knowledge/` do projeto. A correção fica desligada (`corrigir=False`)
para caber em 2 chamadas (3 com um retry do executor). Confere: o Lote termina (a verificação volta no schema),
a guarda de escrita não dispara, toda nota do Lote foi verificada e a integridade do Vault como ficaria depois
da aprovação não tem problemas.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fakes.repo_git import copiar_vault_real

from mercado.config import VARIAVEL_CLAUDE_BIN
from mercado.vault.estado_lote import analisar, ler_estado, notas_do_lote
from mercado.vault.guarda import status
from mercado.vault.lote import ConfigLote, rodar_lote

pytestmark = pytest.mark.llm


def test_lote_real_de_duas_notas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(VARIAVEL_CLAUDE_BIN, raising=False)
    repo = tmp_path / "projeto"
    vault = copiar_vault_real(repo)

    resultado = rodar_lote(
        vault,
        "comportamental",
        ["viés de ancoragem", "aversão à perda"],
        hoje=date.today(),
        cfg=ConfigLote(modelo="sonnet", timeout_s=1500, corrigir=False),
    )
    print(f"\n--- relatório: {resultado.relatorio}\n{resultado.relatorio.read_text(encoding='utf-8')}")
    for nota in notas_do_lote(vault, resultado.staging):
        print(f"\n--- {nota.caminho.name}\n{nota.caminho.read_text(encoding='utf-8')}")

    estado = ler_estado(resultado.staging)
    assert resultado.concluido, estado.erro
    assert status(repo) == []  # nada fora do staging (ignorado pelo git) mudou
    notas = notas_do_lote(vault, resultado.staging)
    assert len(notas) >= 2
    analise = analisar(vault, resultado.staging, estado)
    tipos = {p.tipo for s in analise.notas for p in s.pendencias}
    assert all(s.verificacao is not None for s in analise.notas)
    assert "nao_verificada" not in tipos and "destino" not in tipos
    assert analise.problemas == ()
