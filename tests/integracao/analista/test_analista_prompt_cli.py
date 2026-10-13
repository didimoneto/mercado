"""`mercado analista rascunhar-prompt` (copia o modelo da v001 e nunca sobrescreve) e `conferir-prompt` (tarefa 8.0)."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from mercado.analista.prompt import IDS_V001, MODELO_V001, conferir_prompt, ler_secoes
from mercado.cli import app
from mercado.snapshot.formato import tokens_aprox

runner = CliRunner()


def test_grava_o_rascunho_e_recusa_sobrescrever(tmp_path: Path) -> None:
    destino = tmp_path / "prompts" / "analista" / "v001-rascunho.md"
    r = runner.invoke(app, ["analista", "rascunhar-prompt", "--destino", str(destino)])
    assert r.exit_code == 0, r.output
    texto = destino.read_text(encoding="utf-8")
    assert texto == MODELO_V001.read_text(encoding="utf-8")  # cópia do modelo, a única fonte do texto
    assert r.stdout.startswith(f"{destino} ({len(IDS_V001)} seções, ~{tokens_aprox(texto)} tokens)")
    assert ler_secoes(texto).ids() == IDS_V001 and conferir_prompt(texto) == []

    destino.write_text(texto + "\nEditado pelo usuário.\n", encoding="utf-8")
    r = runner.invoke(app, ["analista", "rascunhar-prompt", "--destino", str(destino)])
    assert r.exit_code == 2
    assert "já existe" in r.output
    assert destino.read_text(encoding="utf-8").endswith("Editado pelo usuário.\n")


def test_erro_de_gravacao_sai_com_1(tmp_path: Path) -> None:
    bloqueio = tmp_path / "arquivo"
    bloqueio.write_text("x", encoding="utf-8")
    r = runner.invoke(app, ["analista", "rascunhar-prompt", "--destino", str(bloqueio / "v001.md")])
    assert r.exit_code == 1
    assert "erro:" in r.output


def test_rascunho_vira_o_prompt_de_uma_versao(tmp_path: Path) -> None:
    destino = tmp_path / "v001-rascunho.md"
    assert runner.invoke(app, ["analista", "rascunhar-prompt", "--destino", str(destino)]).exit_code == 0
    versoes = tmp_path / "versoes"
    r = runner.invoke(app, ["analista", "versao", "nova", "--prompt", str(destino), "--versoes", str(versoes)])
    assert r.exit_code == 0, r.output
    assert r.stdout.startswith("v001 ") and "modelo sonnet, esforço medium" in r.stdout
    assert (versoes / "v001" / "prompt.md").read_text(encoding="utf-8") == MODELO_V001.read_text(encoding="utf-8")


def test_conferir_prompt_ok_problemas_e_arquivo_ilegivel(tmp_path: Path) -> None:
    r = runner.invoke(app, ["analista", "conferir-prompt", str(MODELO_V001)])
    assert r.exit_code == 0, r.output
    assert r.stdout.startswith(f"{MODELO_V001}: ok")

    editado = tmp_path / "v001-rascunho.md"
    texto = MODELO_V001.read_text(encoding="utf-8")
    editado.write_text(texto.replace("Tudo é simulação", "Tudo é simulação com PETR4"), encoding="utf-8")
    r = runner.invoke(app, ["analista", "conferir-prompt", str(editado)])
    assert r.exit_code == 2
    assert "problema: forma de ticker" in r.stderr and r.stdout == ""

    r = runner.invoke(app, ["analista", "conferir-prompt", str(tmp_path / "nao-existe.md")])
    assert r.exit_code == 1
    assert "erro:" in r.stderr
