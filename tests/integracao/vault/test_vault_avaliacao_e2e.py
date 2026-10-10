"""Avaliação ponta a ponta pela CLI, com o Claude falso: `mercado vault avaliar` → resultado por área, lacunas e
amostra → o usuário marca a amostra → `mercado vault calibrar` calcula a concordância usuário × juiz."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from fakes.vault_avaliacao import CASO, D, gravar_banco, juiz, julgamento, montar_vault, pergunta, respondedor, resposta
from typer.testing import CliRunner

from mercado import cli as modulo_cli
from mercado.cli import app
from mercado.vault.resultado_avaliacao import NAO_ENCONTRADO

if TYPE_CHECKING:
    from conftest import ClaudeFalso

runner = CliRunner()


@pytest.fixture(autouse=True)
def _isolar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Base de dados vazia (sem pregões) e "hoje" fixo: D = `D`, quando o Caso do Vault ainda é oculto."""
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))
    monkeypatch.setattr(modulo_cli, "data_da_avaliacao", lambda hoje, cal: date.fromisoformat(D))


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    return montar_vault(tmp_path)


def cli(*args: str) -> tuple[int, str]:
    r = runner.invoke(app, ["vault", *args])
    return r.exit_code, r.output


def opcoes(tmp_path: Path, vault: Path) -> list[str]:
    pasta = tmp_path / "avaliacao"
    return [
        "--vault",
        str(vault),
        "--banco",
        str(pasta / "perguntas.yaml"),
        "--pasta",
        str(pasta),
        "--execucoes",
        str(tmp_path / "runs"),
    ]


def test_avaliar_e_calibrar_pela_cli(tmp_path: Path, vault: Path, claude_falso: ClaudeFalso) -> None:
    pasta = tmp_path / "avaliacao"
    gravar_banco(
        pasta,
        pergunta("delta"),
        pergunta("gama", "tributacao"),
        pergunta("vega", "tributacao"),
        pergunta(CASO, "derivativos", pergunta=f"O que é {CASO}?"),
        pergunta("teta", aprovada=False),
    )
    claude_falso.passos(
        respondedor("delta", resposta("Delta mede a sensibilidade.", "opcao")),
        juiz("delta", julgamento()),
        respondedor("gama", resposta("Gama...", "opcao")),
        juiz("gama", julgamento(correta=False, lacuna="nota sobre gama")),
        respondedor("vega", resposta(NAO_ENCONTRADO, encontrado=False)),
        respondedor(CASO, resposta(NAO_ENCONTRADO, encontrado=False)),
    )
    codigo, saida = cli("avaliar", "--amostra", "1.0", *opcoes(tmp_path, vault))
    assert codigo == 0, saida
    assert "aviso: a base não tem pregões" in saida
    assert "aviso: banco-incompleto (banco): 4 de 60 perguntas aprovadas" in saida
    assert f"Vault em {D}: 4 perguntas, cobertura 50%, acerto 25% (meta 90%)" in saida
    md = pasta / "resultados" / f"{D}.md"
    assert f"relatório: {md}" in saida and f"amostra: {pasta / f'amostra-{D}.md'}" in saida
    relatorio = md.read_text(encoding="utf-8")
    assert "| derivativos | 2 | 0 | 50% | 50% |" in relatorio
    assert "| tributacao | 2 | 0 | 50% | 0% |" in relatorio
    assert "nota sobre gama" in relatorio and f"`{CASO}`" in relatorio

    # O Caso oculto em D não chega ao respondedor, que só vê a cópia filtrada.
    [chamada_caso] = [c for c in claude_falso.chamadas() if CASO in c["prompt"]]
    copia = Path(chamada_caso["cwd"])
    assert not list(copia.rglob(f"{CASO}.md")) and not list(copia.rglob("perguntas.yaml"))

    # O usuário concorda com o juiz em delta e discorda em gama.
    amostra = pasta / f"amostra-{D}.md"
    texto = amostra.read_text(encoding="utf-8")
    assert texto.count("\n## ") == 2  # só delta e gama foram julgados pelo juiz
    delta, gama = texto.split("## gama")
    amostra.write_text(
        delta.replace("- [ ] correta", "- [x] correta") + "## gama" + gama.replace("- [ ] correta", "- [x] correta"),
        encoding="utf-8",
    )
    codigo, saida = cli("calibrar", str(amostra))
    assert codigo == 0, saida
    assert "concordância usuário × juiz: 50% (mínimo 90%)" in saida
    assert "divergências: gama" in saida and "revisar o prompt do juiz" in saida
    calibracao = pasta / "resultados" / f"{D}-calibracao.json"
    assert f"calibração: {calibracao}" in saida
    assert json.loads(calibracao.read_text(encoding="utf-8"))["concordancia"] == 0.5


def test_codigos_de_saida(tmp_path: Path, vault: Path, claude_falso: ClaudeFalso) -> None:
    pasta = tmp_path / "avaliacao"
    gravar_banco(pasta, pergunta("delta", aprovada=False))
    codigo, saida = cli("avaliar", *opcoes(tmp_path, vault))
    assert codigo == 2 and "nenhuma pergunta aprovada" in saida

    gravar_banco(pasta, pergunta("delta"))
    assert cli("avaliar", "--amostra", "0", *opcoes(tmp_path, vault))[0] == 2
    assert cli("avaliar", "--amostra", "1.5", *opcoes(tmp_path, vault))[0] == 2
    codigo, saida = cli("avaliar", "--area", "astrologia", *opcoes(tmp_path, vault))
    assert codigo == 2 and "área desconhecida: astrologia" in saida

    gravar_banco(pasta, pergunta("delta", resposta_esperada="Mudou em 2019."))
    codigo, saida = cli("avaliar", *opcoes(tmp_path, vault))
    assert codigo == 1 and "ano-na-pergunta" in saida
    (pasta / "perguntas.yaml").write_text("perguntas: 3\n", encoding="utf-8")
    assert cli("avaliar", *opcoes(tmp_path, vault))[0] == 1

    assert cli("calibrar", str(tmp_path / "nada.md"))[0] == 1
    assert claude_falso.chamadas() == []
