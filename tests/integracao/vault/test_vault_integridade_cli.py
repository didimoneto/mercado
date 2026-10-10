"""`mercado vault integridade` sobre as fixtures (limpa e defeituosa) e sobre o Vault real do repositório."""

import os
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mercado.cli import app
from mercado.config import VAULT_PADRAO
from mercado.vault.integridade import carregar_permitidos, checar_vault

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "vault"
LIMPO = FIXTURES / "limpo"
DEFEITUOSO = FIXTURES / "defeituoso"

runner = CliRunner()

# (onde, check, trecho) de cada problema plantado na fixture defeituosa.
ESPERADOS = [
    ("00-mapa.md", "aprovada-linka-nao-aprovada", "[[vega]]"),
    ("casos/crise-2008.md", "caso-sem-data", None),
    ("derivativos/delta.md", "nome-duplicado", "derivativos/delta.md, macro/delta.md"),
    ("derivativos/delta.md", "link-quebrado", "[[gama-inexistente]]"),
    ("derivativos/delta.md", "aprovada-linka-nao-aprovada", "[[vega]]"),
    ("derivativos/delta.md", "ano-em-nota-atemporal", "O conceito ficou famoso em 2015."),
    ("derivativos/orfa.md", "orfa", None),
    ("derivativos/sem-fonte.md", "sem-fonte", None),
    ("derivativos/sem-frontmatter.md", "frontmatter", None),
    ("macro/delta.md", "nome-duplicado", "derivativos/delta.md, macro/delta.md"),
    ("tributacao/aliquota-swing-trade.md", "ticker-em-nota-atemporal", "Vale para a PETR4 desde 2005. [[delta]]"),
]


def integridade(*args: str) -> tuple[int, str]:
    r = runner.invoke(app, ["vault", "integridade", *args])
    return r.exit_code, r.output


def test_help_lista_o_grupo_vault() -> None:
    r = runner.invoke(app, ["vault", "--help"])
    assert r.exit_code == 0
    assert "integridade" in r.output


def test_fixture_defeituosa_acha_cada_problema_com_o_trecho() -> None:
    assert [(p.onde, p.check, p.trecho) for p in checar_vault(DEFEITUOSO)] == ESPERADOS


def test_cli_na_fixture_defeituosa_sai_com_1_e_mostra_os_trechos() -> None:
    codigo, saida = integridade("--vault", str(DEFEITUOSO))
    assert codigo == 1
    for onde, check, trecho in ESPERADOS:
        assert f"{onde}: [critico] {check}:" in saida
        if trecho:
            assert f"    {trecho}\n" in saida
    assert saida.rstrip().endswith(f"{len(ESPERADOS)} problemas: {len(ESPERADOS)} critico")


def test_cli_na_fixture_limpa_sai_com_0() -> None:
    assert integridade("--vault", str(LIMPO)) == (0, "nenhum problema\n")


def test_cli_incluir_staging_verifica_os_lotes() -> None:
    codigo, saida = integridade("--vault", str(LIMPO), "--incluir-staging")
    assert codigo == 1
    assert "_lotes/derivativos-002/gama.md: [critico] ano-em-nota-atemporal: ano '2015'" in saida
    assert "_lotes/derivativos-002/gama.md: [critico] ticker-em-nota-atemporal: código de negociação 'VALE3'" in saida


def test_cli_grava_relatorio_markdown(tmp_path: Path) -> None:
    destino = tmp_path / "rel" / "integridade.md"
    codigo, _ = integridade("--vault", str(DEFEITUOSO), "--relatorio", str(destino))
    assert codigo == 1
    md = destino.read_text(encoding="utf-8")
    assert md.startswith("# Integridade do Vault\n")
    assert "## `derivativos/delta.md`" in md
    assert "`[[gama-inexistente]]`" in md


def test_cli_relatorio_que_nao_pode_ser_gravado_sai_com_1_e_erro(tmp_path: Path) -> None:
    (tmp_path / "x").write_text("", encoding="utf-8")
    codigo, saida = integridade("--vault", str(LIMPO), "--relatorio", str(tmp_path / "x" / "r.md"))
    assert codigo == 1
    assert "erro: " in saida and "Traceback" not in saida


def test_cli_vault_inexistente_sai_com_1(tmp_path: Path) -> None:
    codigo, saida = integridade("--vault", str(tmp_path / "nao-existe"))
    assert codigo == 1
    assert "Vault não encontrado" in saida


def test_cli_permitidos_invalido_sai_com_1(tmp_path: Path) -> None:
    (tmp_path / "_config").mkdir()
    (tmp_path / "_config" / "permitidos.yaml").write_text("permitidos: [\n", encoding="utf-8")
    codigo, saida = integridade("--vault", str(tmp_path))
    assert codigo == 1
    assert "permitidos.yaml" in saida


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root lê arquivos sem permissão")
def test_cli_nota_sem_permissao_de_leitura_sai_com_1(tmp_path: Path) -> None:
    raiz = tmp_path / "knowledge"
    shutil.copytree(LIMPO, raiz)
    nota = raiz / "derivativos" / "delta.md"
    nota.chmod(0)
    try:
        codigo, saida = integridade("--vault", str(raiz))
    finally:
        nota.chmod(0o644)
    assert codigo == 1
    assert saida.startswith("erro: ") and "delta.md" in saida


def test_vault_real_esta_integro() -> None:
    # Sem o staging: um Lote em revisão tem notas em rascunho ainda fora dos mapas.
    assert checar_vault(VAULT_PADRAO) == []


def test_permitidos_do_vault_real_e_valido() -> None:
    assert all(p.motivo for p in carregar_permitidos(VAULT_PADRAO))


def test_cli_no_vault_real_sai_com_0() -> None:
    assert integridade() == (0, "nenhum problema\n")
