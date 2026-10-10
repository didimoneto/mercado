from mercado.problemas import Problema, Severidade, formatar_markdown, formatar_texto, tem_critico

LINK = Problema(Severidade.CRITICO, "link-quebrado", "derivativos/delta.md", "link para 'gama' sem nota", "[[gama]]")
AVISO = Problema(Severidade.ALERTA, "exemplo", "macro/juros.md", "algo a conferir")


def test_tem_critico() -> None:
    assert tem_critico([LINK, AVISO])
    assert not tem_critico([AVISO])
    assert not tem_critico([])


def test_texto_mostra_onde_severidade_check_e_trecho() -> None:
    texto = formatar_texto([LINK, AVISO])
    assert "derivativos/delta.md: [critico] link-quebrado: link para 'gama' sem nota" in texto
    assert "    [[gama]]" in texto
    assert "macro/juros.md: [alerta] exemplo: algo a conferir" in texto
    assert texto.rstrip().endswith("2 problemas: 1 critico, 1 alerta")


def test_texto_sem_problemas() -> None:
    assert formatar_texto([]).strip() == "nenhum problema"


def test_markdown_agrupa_por_onde_e_protege_o_trecho() -> None:
    com_crase = Problema(Severidade.CRITICO, "ano", "a.md", "ano '2015'", "use `x` em 2015")
    md = formatar_markdown([LINK, com_crase], titulo="Integridade do Vault")
    assert md.startswith("# Integridade do Vault\n")
    assert "2 problemas: 2 critico" in md
    assert "## `derivativos/delta.md`" in md
    assert "- **critico** · link-quebrado — link para 'gama' sem nota" in md
    # O trecho vai em código inline (o wikilink não vira link no Obsidian) com crases suficientes.
    assert "`[[gama]]`" in md
    assert "`` use `x` em 2015 ``" in md


def test_markdown_sem_problemas() -> None:
    assert "nenhum problema" in formatar_markdown([], titulo="X")


def test_linha_de_problema_mostra_a_contagem_quando_ha() -> None:
    from mercado.problemas import linha_de_problema

    contado = Problema(Severidade.ALERTA, "opcoes_sem_objeto", "cotahist/opcoes", "séries sem objeto", "AUAUJ9", 7363)
    assert linha_de_problema(contado) == "`opcoes_sem_objeto` em `cotahist/opcoes`: séries sem objeto (7363) — `AUAUJ9`"
    assert linha_de_problema(AVISO) == "`exemplo` em `macro/juros.md`: algo a conferir"
