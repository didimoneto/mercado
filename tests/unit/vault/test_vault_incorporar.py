"""Incorporar notas do Lote ao Vault: campos do frontmatter, mapa da área, destino e integridade simulada."""

from __future__ import annotations

from pathlib import Path

import pytest
from fakes.repo_git import escrever
from fakes.vault_lote import VAZIO, caso, conceito, montar_repo

from mercado.vault.incorporar import (
    DestinoInvalido,
    acrescentar_ao_mapa,
    aplicar,
    definir_campo,
    planejar,
    simular,
)
from mercado.vault.integridade import checar_vault
from mercado.vault.nota import ler_nota

# --- definir_campo ---------------------------------------------------------------------------------------------


def test_definir_campo_troca_so_a_linha_do_campo() -> None:
    texto = "---\ntipo: conceito\nstatus: rascunho  # comentário\nlote: x-001\n---\n# T\nstatus: no corpo\n"
    assert definir_campo(texto, "status", "aprovada") == (
        "---\ntipo: conceito\nstatus: aprovada\nlote: x-001\n---\n# T\nstatus: no corpo\n"
    )


def test_definir_campo_acrescenta_no_fim_do_frontmatter() -> None:
    assert (
        definir_campo("---\ntipo: conceito\n---\n# T\n", "lote", "d-001")
        == "---\ntipo: conceito\nlote: d-001\n---\n# T\n"
    )


def test_definir_campo_nao_confunde_prefixo_nem_campo_aninhado() -> None:
    texto = "---\nstatus_extra: a\nvigencia:\n  status: b\n---\n"
    assert definir_campo(texto, "status", "c") == "---\nstatus_extra: a\nvigencia:\n  status: b\nstatus: c\n---\n"


def test_definir_campo_sem_frontmatter_nao_muda() -> None:
    assert definir_campo("# Sem frontmatter\n", "status", "aprovada") == "# Sem frontmatter\n"
    assert definir_campo("---\nsem fechamento\n", "status", "aprovada") == "---\nsem fechamento\n"


# --- mapa da área ----------------------------------------------------------------------------------------------

MAPA = f"---\ntipo: moc\n---\n# Derivativos\n\n## Notas\n\n{VAZIO}\n\n## Áreas relacionadas\n\n- [[00-mapa]]\n"


def test_acrescentar_tira_o_aviso_de_mapa_vazio_e_mantem_as_secoes_seguintes() -> None:
    novo = acrescentar_ao_mapa(MAPA, ["- [[delta|Delta]]", "- [[gama]]"])
    assert novo == (
        "---\ntipo: moc\n---\n# Derivativos\n\n## Notas\n\n- [[delta|Delta]]\n- [[gama]]\n\n"
        "## Áreas relacionadas\n\n- [[00-mapa]]\n"
    )


def test_acrescentar_no_fim_dos_itens_existentes_sem_repetir() -> None:
    mapa = "# M\n\n## Notas\n\n- [[opcao]]\n"
    assert acrescentar_ao_mapa(mapa, ["- [[opcao]]", "- [[delta]]"]) == "# M\n\n## Notas\n\n- [[opcao]]\n- [[delta]]\n"


def test_acrescentar_cria_a_secao_se_faltar() -> None:
    assert acrescentar_ao_mapa("# M\n\nTexto.\n", ["- [[delta]]"]) == "# M\n\nTexto.\n\n## Notas\n\n- [[delta]]\n"


def test_subtitulo_de_nivel_3_continua_dentro_da_secao() -> None:
    mapa = "# M\n\n## Notas\n\n### Opções\n\n- [[opcao]]\n\n## Outras\n"
    assert (
        acrescentar_ao_mapa(mapa, ["- [[delta]]"])
        == "# M\n\n## Notas\n\n### Opções\n\n- [[opcao]]\n- [[delta]]\n\n## Outras\n"
    )


# --- planejar, aplicar, simular --------------------------------------------------------------------------------


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    return montar_repo(tmp_path)


def no_staging(vault: Path, nome: str, texto: str) -> Path:
    return escrever(vault, f"_lotes/derivativos-001/{nome}.md", texto)


def test_vault_minimo_passa_na_integridade(vault: Path) -> None:
    assert checar_vault(vault) == []


def test_planejar_destino_por_tipo_e_area(vault: Path) -> None:
    notas = [
        ler_nota(no_staging(vault, "delta", conceito("Delta"))),
        ler_nota(no_staging(vault, "aliquota", conceito("Aliquota", area="tributacao", links=("mapa-tributacao",)))),
        ler_nota(no_staging(vault, "crash-de-teste", caso("Crash"))),
    ]
    movimentos = {m.nome: m for m in planejar(vault, notas, "derivativos-001")}
    assert movimentos["delta"].destino == Path("derivativos/delta.md")
    assert movimentos["delta"].mapa == Path("derivativos/mapa-derivativos.md")
    assert movimentos["delta"].entrada == "- [[delta|Delta]]"
    assert movimentos["aliquota"].destino == Path("tributacao/aliquota.md")
    assert movimentos["crash-de-teste"].destino == Path("casos/crash-de-teste.md")
    assert movimentos["crash-de-teste"].entrada == "- [[crash-de-teste]]"  # Caso sem alias: o título tem ano
    assert "status: aprovada\n" in movimentos["delta"].texto
    assert "lote: derivativos-001\n" in movimentos["delta"].texto


def test_planejar_junta_todos_os_erros(vault: Path) -> None:
    notas = [
        ler_nota(no_staging(vault, "opcao", conceito("Opcao"))),
        ler_nota(no_staging(vault, "geral", conceito("Geral", area="geral"))),
        ler_nota(no_staging(vault, "mapa-novo", "---\ntipo: moc\narea: derivativos\n---\n# M\n")),
        ler_nota(no_staging(vault, "macro-x", conceito("Macro", area="macro"))),
        ler_nota(no_staging(vault, "quebrada", "---\ntipo: [\n---\n")),
    ]
    with pytest.raises(DestinoInvalido) as erro:
        planejar(vault, notas, "derivativos-001")
    assert sorted(erro.value.erros) == ["geral", "macro-x", "mapa-novo", "opcao", "quebrada"]
    assert "já existe" in erro.value.erros["opcao"]
    assert "mapa da pasta não encontrado" in erro.value.erros["macro-x"]


def test_planejar_recusa_nome_repetido_dentro_do_lote(vault: Path) -> None:
    a = ler_nota(no_staging(vault, "delta", conceito("Delta")))
    b = ler_nota(escrever(vault, "_lotes/derivativos-001/sub/delta.md", conceito("Delta")))
    with pytest.raises(DestinoInvalido, match="nome repetido"):
        planejar(vault, [a, b], "derivativos-001")


def test_simular_ve_o_estado_depois_do_movimento_sem_tocar_o_vault(vault: Path) -> None:
    nota = ler_nota(no_staging(vault, "delta", conceito("Delta", links=("mapa-derivativos", "opcao"))))
    antes = (vault / "derivativos/mapa-derivativos.md").read_text(encoding="utf-8")
    # A nota nova não fica órfã: o mapa simulado já tem o link para ela.
    assert simular(vault, planejar(vault, [nota], "derivativos-001")) == []
    assert (vault / "derivativos/mapa-derivativos.md").read_text(encoding="utf-8") == antes
    assert not (vault / "derivativos/delta.md").exists()


def test_simular_acusa_link_para_nota_que_nao_vai(vault: Path) -> None:
    delta = ler_nota(no_staging(vault, "delta", conceito("Delta", links=("mapa-derivativos", "gama"))))
    no_staging(vault, "gama", conceito("Gama"))
    problemas = simular(vault, planejar(vault, [delta], "derivativos-001"))
    assert [(p.check, p.onde, p.trecho) for p in problemas] == [("link-quebrado", "derivativos/delta.md", "[[gama]]")]


def test_simular_acusa_ano_em_conceito_no_destino(vault: Path) -> None:
    delta = ler_nota(no_staging(vault, "delta", conceito("Delta", texto="Mudou em 2015.")))
    problemas = simular(vault, planejar(vault, [delta], "derivativos-001"))
    assert [(p.check, p.onde) for p in problemas] == [("ano-em-nota-atemporal", "derivativos/delta.md")]


def test_aplicar_grava_notas_e_mapas(vault: Path) -> None:
    nota = ler_nota(no_staging(vault, "delta", conceito("Delta")))
    gravados = aplicar(vault, planejar(vault, [nota], "derivativos-001"))
    assert gravados == [Path("derivativos/delta.md"), Path("derivativos/mapa-derivativos.md")]
    assert "- [[opcao|Opção]]\n- [[delta|Delta]]\n" in (vault / "derivativos/mapa-derivativos.md").read_text(
        encoding="utf-8"
    )
    assert checar_vault(vault) == []
