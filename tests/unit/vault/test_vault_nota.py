from datetime import date
from pathlib import Path

import pytest

from mercado.vault.nota import (
    Link,
    NomeDuplicado,
    alvo_de_referencia,
    carregar_vault,
    extrair_links,
    ler_nota,
    listar_notas,
    mascarar_codigo,
)

FM_CONCEITO = """---
tipo: conceito
area: derivativos
tags: [opcoes]
fontes:
  - url: https://www.b3.com.br/opcoes
    consultado_em: 2026-10-09
confianca: alta
status: aprovada
lote: derivativos-001
---
"""


def escrever(raiz: Path, relativo: str, texto: str) -> Path:
    caminho = raiz / relativo
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto, encoding="utf-8")
    return caminho


# --- wikilinks -------------------------------------------------------------------------------------


def test_link_simples() -> None:
    (link,) = extrair_links("Veja [[delta]] aqui.")
    assert link == Link(alvo="delta", secao=None, alias=None, embed=False, inicio=5, fim=14, texto="[[delta]]")
    assert link.nome == "delta"


def test_link_com_alias() -> None:
    (link,) = extrair_links("[[delta|o delta da opção]]")
    assert (link.alvo, link.alias, link.secao, link.embed) == ("delta", "o delta da opção", None, False)


def test_link_com_secao() -> None:
    (link,) = extrair_links("[[gregas#Gama e convexidade]]")
    assert (link.alvo, link.secao, link.alias) == ("gregas", "Gama e convexidade", None)


def test_link_com_bloco() -> None:
    (link,) = extrair_links("[[gregas#^def-1]]")
    assert (link.alvo, link.secao) == ("gregas", "^def-1")


def test_link_com_secao_e_alias() -> None:
    (link,) = extrair_links("[[gregas#Gama|gama]]")
    assert (link.alvo, link.secao, link.alias) == ("gregas", "Gama", "gama")


def test_embed() -> None:
    (link,) = extrair_links("![[mapa-derivativos]]")
    assert link.embed and link.alvo == "mapa-derivativos" and link.texto == "![[mapa-derivativos]]"
    assert link.inicio == 0


def test_embed_com_secao() -> None:
    (link,) = extrair_links("![[gregas#Vega]]")
    assert (link.embed, link.alvo, link.secao) == (True, "gregas", "Vega")


def test_nomes_com_acento_normalizados_em_nfc() -> None:
    decomposto = "tributação-de-opções"  # NFD (como o macOS grava)
    (nfd, nfc) = extrair_links(f"[[{decomposto}]] e [[ação-ordinária|ON]]")
    assert nfd.alvo == "tributação-de-opções"
    assert nfd.texto == f"[[{decomposto}]]"  # o texto original não é tocado (posições continuam válidas)
    assert (nfc.alvo, nfc.alias) == ("ação-ordinária", "ON")


def test_caminho_e_extensao_resolvem_pelo_nome_base() -> None:
    (a, b) = extrair_links("[[derivativos/delta]] [[gama.md|Gama]]")
    assert (a.alvo, a.nome) == ("derivativos/delta", "delta")
    assert (b.alvo, b.nome, b.alias) == ("gama", "gama", "Gama")


def test_pipe_escapado_em_tabela() -> None:
    (link,) = extrair_links("| [[delta\\|Δ]] | sensibilidade |")
    assert (link.alvo, link.alias) == ("delta", "Δ")


def test_espacos_em_volta_sao_ignorados() -> None:
    (link,) = extrair_links("[[ delta | Delta ]]")
    assert (link.alvo, link.alias) == ("delta", "Delta")


def test_alias_vazio_vira_none() -> None:
    assert extrair_links("[[delta|]]")[0].alias is None


def test_link_para_secao_da_propria_nota_e_ignorado() -> None:
    assert extrair_links("Ver [[#Armadilhas]] abaixo.") == []


def test_varios_links_na_ordem_e_com_posicoes() -> None:
    texto = "A [[a]], B ![[b|x]] e C [[c#s]]."
    links = extrair_links(texto)
    assert [lk.alvo for lk in links] == ["a", "b", "c"]
    for lk in links:
        assert texto[lk.inicio : lk.fim] == lk.texto


def test_links_em_codigo_sao_ignorados() -> None:
    texto = "Real [[a]].\n\n```\n[[em-bloco]]\n```\n\n~~~python\n![[outro]]\n~~~\n\nInline `[[em-linha]]` e [[b]]."
    assert [lk.alvo for lk in extrair_links(texto)] == ["a", "b"]


def test_bloco_de_codigo_sem_fechamento_vai_ate_o_fim() -> None:
    assert [lk.alvo for lk in extrair_links("[[a]]\n```\n[[b]]\n")] == ["a"]


def test_cerca_de_fechamento_mais_longa_fecha_o_bloco() -> None:
    assert [lk.alvo for lk in extrair_links("````\n[[a]]\n`````\n[[b]]")] == ["b"]


def test_cerca_de_outro_caractere_nao_fecha_o_bloco() -> None:
    assert [lk.alvo for lk in extrair_links("```\n[[a]]\n~~~\n[[b]]\n```\n[[c]]")] == ["c"]


def test_alvo_so_com_extensao_md_nao_vira_link() -> None:
    assert extrair_links("[[.md]]") == []


def test_mascarar_codigo_preserva_posicoes() -> None:
    texto = "a `x` b\n```\n2015\n```\nfim"
    mascarado = mascarar_codigo(texto)
    assert len(mascarado) == len(texto)
    assert "2015" not in mascarado and "x" not in mascarado
    assert mascarado.endswith("fim") and mascarado.count("\n") == texto.count("\n")


def test_colchetes_incompletos_nao_viram_link() -> None:
    assert extrair_links("[[sem fim e [link](https://x.com) e [[ ]]") == []


@pytest.mark.parametrize(
    ("referencia", "nome"),
    [
        ("opcao", "opcao"),
        (" derivativos/opcao.md ", "opcao"),
        ("[[opcao]]", "opcao"),
        ("[[derivativos/opcao.md#Gregas|Opção]]", "opcao"),
        ("![[opcao]]", "opcao"),
        ("[[opcao\\|alias]]", "opcao"),
        ("[[ ]]", ""),
        ("[[#seção]]", ""),
        ("  ", ""),
        ("[[a]] e [[b]]", "[[a]] e [[b]]"),  # não é um wikilink inteiro: fica como texto
    ],
)
def test_alvo_de_referencia(referencia: str, nome: str) -> None:
    assert alvo_de_referencia(referencia) == nome


# --- leitura de nota -------------------------------------------------------------------------------


def test_ler_nota_com_frontmatter(tmp_path: Path) -> None:
    caminho = escrever(tmp_path, "derivativos/delta.md", FM_CONCEITO + "\n# Delta\n\nVer [[gama]].\n")
    nota = ler_nota(caminho)
    assert nota.nome == "delta"
    assert nota.caminho == caminho
    assert nota.erro is None
    assert nota.meta["tipo"] == "conceito"
    assert nota.meta["fontes"] == [{"url": "https://www.b3.com.br/opcoes", "consultado_em": date(2026, 10, 9)}]
    assert nota.corpo.startswith("# Delta")
    assert [lk.alvo for lk in nota.links] == ["gama"]
    assert nota.corpo[nota.links[0].inicio : nota.links[0].fim] == "[[gama]]"


def test_nota_sem_frontmatter_tem_meta_vazia(tmp_path: Path) -> None:
    nota = ler_nota(escrever(tmp_path, "x.md", "# Só corpo [[a]]\n"))
    assert dict(nota.meta) == {} and nota.erro is None
    assert nota.corpo == "# Só corpo [[a]]"


def test_frontmatter_yaml_ilegivel_vira_erro_sem_derrubar(tmp_path: Path) -> None:
    nota = ler_nota(escrever(tmp_path, "x.md", "---\ntags: [a\n---\ncorpo\n"))
    assert dict(nota.meta) == {}
    assert nota.erro is not None and "YAML" in nota.erro


def test_frontmatter_que_nao_e_mapeamento_vira_erro(tmp_path: Path) -> None:
    nota = ler_nota(escrever(tmp_path, "x.md", "---\n- a\n- b\n---\ncorpo\n"))
    assert dict(nota.meta) == {} and nota.erro is not None and "mapeamento" in nota.erro


def test_frontmatter_sem_fechamento_vira_erro(tmp_path: Path) -> None:
    nota = ler_nota(escrever(tmp_path, "x.md", "---\ntipo: conceito\ncorpo sem fechar\n"))
    assert nota.erro is not None and "fechamento" in nota.erro


def test_frontmatter_vazio_e_meta_vazia(tmp_path: Path) -> None:
    nota = ler_nota(escrever(tmp_path, "x.md", "---\n---\ncorpo\n"))
    assert dict(nota.meta) == {} and nota.erro is None and nota.corpo == "corpo"


def test_frontmatter_em_json_nao_e_aceito(tmp_path: Path) -> None:
    """O Obsidian só entende YAML; um corpo que começa com `{` não é frontmatter."""
    nota = ler_nota(escrever(tmp_path, "x.md", '{\n"tipo": "conceito"\n}\ncorpo\n'))
    assert dict(nota.meta) == {} and nota.erro is None and nota.corpo.startswith("{")


def test_bom_e_crlf_sao_tolerados(tmp_path: Path) -> None:
    caminho = tmp_path / "x.md"
    caminho.write_bytes("\ufeff---\r\ntipo: moc\r\n---\r\ncorpo [[a]]\r\n".encode())
    nota = ler_nota(caminho)
    assert nota.meta["tipo"] == "moc" and nota.erro is None and [lk.alvo for lk in nota.links] == ["a"]


def test_arquivo_nao_utf8_vira_erro(tmp_path: Path) -> None:
    caminho = tmp_path / "x.md"
    caminho.write_bytes("---\ntipo: conceito\n---\nação".encode("latin-1"))
    nota = ler_nota(caminho)
    assert nota.erro is not None and "UTF-8" in nota.erro


def test_nome_do_arquivo_com_acento_em_nfc(tmp_path: Path) -> None:
    nota = ler_nota(escrever(tmp_path, "tributação.md", "corpo"))
    assert nota.nome == "tributação"


def test_meta_e_somente_leitura(tmp_path: Path) -> None:
    nota = ler_nota(escrever(tmp_path, "x.md", FM_CONCEITO))
    with pytest.raises(TypeError):
        nota.meta["tipo"] = "caso"  # type: ignore[index]


# --- carregar o Vault ------------------------------------------------------------------------------


def montar_vault(raiz: Path) -> None:
    escrever(raiz, "00-mapa.md", "---\ntipo: moc\n---\n[[mapa-derivativos]]")
    escrever(raiz, "derivativos/mapa-derivativos.md", "---\ntipo: moc\n---\n[[delta]]")
    escrever(raiz, "derivativos/delta.md", FM_CONCEITO)
    escrever(raiz, "licoes/README.md", "formato das lições")
    escrever(raiz, "licoes/_evidencia/l-001.md", "evidência fora do Vault")
    escrever(raiz, "_modelos/conceito.md", "---\ntipo: conceito\nfontes:\n  - consultado_em: {{date}}\n---\n")
    escrever(raiz, "_lotes/derivativos-002/gama.md", "---\ntipo: conceito\nstatus: rascunho\n---\n")
    escrever(raiz, "_config/permitidos.md", "não é nota")
    escrever(raiz, ".obsidian/snippets/x.md", "não é nota")
    escrever(raiz, ".trash/velha.md", "não é nota")
    escrever(raiz, "fontes/anexo.pdf", "binário")


def test_carregar_vault_ignora_staging_modelos_config_ocultos_e_readmes(tmp_path: Path) -> None:
    montar_vault(tmp_path)
    vault = carregar_vault(tmp_path)
    assert sorted(vault) == ["00-mapa", "delta", "mapa-derivativos"]
    assert vault["delta"].caminho == tmp_path / "derivativos" / "delta.md"


def test_carregar_vault_com_staging(tmp_path: Path) -> None:
    montar_vault(tmp_path)
    vault = carregar_vault(tmp_path, incluir_staging=True)
    assert sorted(vault) == ["00-mapa", "delta", "gama", "mapa-derivativos"]


def test_arquivos_do_lote_nao_sao_notas(tmp_path: Path) -> None:
    # pedido, relatório e notas do curador ficam na raiz do Lote e não são notas do Vault (nem com staging).
    montar_vault(tmp_path)
    for nome in ("pedido.md", "relatorio.md", "notas-do-curador.md", "Relatorio.md"):
        escrever(tmp_path, f"_lotes/derivativos-002/{nome}", "documento do Lote")
    escrever(tmp_path, "_lotes/derivativos-002/sub/pedido.md", "---\ntipo: conceito\n---\n")
    escrever(tmp_path, "derivativos/relatorio.md", FM_CONCEITO)
    vault = carregar_vault(tmp_path, incluir_staging=True)
    assert sorted(vault) == ["00-mapa", "delta", "gama", "mapa-derivativos", "pedido", "relatorio"]
    assert vault["relatorio"].caminho == tmp_path / "derivativos" / "relatorio.md"
    assert vault["pedido"].caminho == tmp_path / "_lotes" / "derivativos-002" / "sub" / "pedido.md"


def test_listar_notas_ordena_por_caminho_e_mostra_duplicadas(tmp_path: Path) -> None:
    escrever(tmp_path, "macro/juros.md", "a")
    escrever(tmp_path, "micro/juros.md", "b")
    notas = listar_notas(tmp_path)
    assert [n.caminho.relative_to(tmp_path).as_posix() for n in notas] == ["macro/juros.md", "micro/juros.md"]


def test_carregar_vault_recusa_nomes_duplicados(tmp_path: Path) -> None:
    escrever(tmp_path, "macro/juros.md", "a")
    escrever(tmp_path, "micro/juros.md", "b")
    with pytest.raises(NomeDuplicado) as erro:
        carregar_vault(tmp_path)
    assert erro.value.nome == "juros"
    assert len(erro.value.caminhos) == 2
    assert "macro/juros.md" in str(erro.value) and "micro/juros.md" in str(erro.value)


def test_duplicado_por_normalizacao_unicode(tmp_path: Path) -> None:
    escrever(tmp_path, "a/ação.md", "nfd")
    escrever(tmp_path, "b/ação.md", "nfc")
    with pytest.raises(NomeDuplicado):
        carregar_vault(tmp_path)


def test_raiz_inexistente(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        carregar_vault(tmp_path / "nao-existe")
