"""Cópia filtrada do Vault em D (`materializar`): reescrita de links, frontmatter, `.origem.json` e cache."""

import fcntl
import json
import os
import subprocess
import threading
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from mercado.regras.calendario import Calendario, CalendarioIndisponivel, Feriados
from mercado.vault.materializar import (
    ARQUIVO_ORIGEM,
    CacheInvalido,
    DataNaoEPregao,
    Origem,
    VazamentoNaCopia,
    ler_origem,
    materializar,
    reescrever_corpo,
)
from mercado.vault.nota import NomeDuplicado, Nota, extrair_links, ler_nota

D = date(2015, 6, 15)

FONTES = "fontes:\n  - url: https://www.b3.com.br/x\n    consultado_em: 2026-10-01\n"
CURADA = "area: derivativos\ntags: [opcoes]\nconfianca: alta\nlote: derivativos-001\n"


def _reescrever(corpo: str, visiveis: set[str]) -> str:
    return reescrever_corpo(corpo, extrair_links(corpo), visiveis)


def _sempre(nota: Nota, d: date) -> bool:
    return True


# --- reescrita do corpo -------------------------------------------------------------------------------------------


def test_paragrafo_que_cita_oculta_sai_inteiro() -> None:
    """Tirar só o link deixaria o resto da frase contando o que ele escondia ("o preço caiu 30%")."""
    corpo = "Antes.\n\nComo em [[crise-x]], o preço caiu 30%.\n\nDepois."
    assert _reescrever(corpo, set()) == "Antes.\n\nDepois."
    assert _reescrever("Veja [[crise-x|o colapso]] aqui.", set()) == ""


def test_paragrafo_quebrado_em_varias_linhas_sai_inteiro() -> None:
    """Review da Tarefa 3.0: a linha não é a unidade da prosa; o parágrafo quebrado sai todo, não só a linha do link."""
    corpo = (
        "Antes.\n\n"
        "A mineradora quebrou após fraude contábil,\n"
        "como em [[crise-zinco]], e as ações caíram\n"
        "noventa por cento em uma semana.\n\n"
        "Depois."
    )
    assert _reescrever(corpo, set()) == "Antes.\n\nDepois."


def test_titulo_que_cita_oculta_leva_a_secao() -> None:
    """`## [[caso]]`: a seção sai até o próximo título de nível igual ou maior (os subtítulos vão junto)."""
    corpo = (
        "# Conceito\n\n"
        "Intro.\n\n"
        "## [[crise-zinco]]\n\n"
        "A mineradora quebrou após fraude contábil.\n\n"
        "### Efeitos\n\n"
        "- o setor parou\n\n"
        "## Fontes\n\n"
        "- B3"
    )
    assert _reescrever(corpo, set()) == "# Conceito\n\nIntro.\n\n## Fontes\n\n- B3"


def test_subtitulo_que_cita_oculta_leva_so_a_subsecao() -> None:
    corpo = "## Casos\n\nTexto.\n\n### [[crise-zinco]]\n\nFato.\n\n### [[delta]]\n\nOutro.\n\n## Fontes"
    assert _reescrever(corpo, {"delta"}) == "## Casos\n\nTexto.\n\n### [[delta]]\n\nOutro.\n\n## Fontes"


def test_continuacao_preguicosa_de_item_sai_com_o_item() -> None:
    """Linha sem recuo logo depois do item ainda é o item (continuação preguiçosa do CommonMark)."""
    corpo = "- [[crise-zinco]] — a mineradora\nfaliu e o setor de extração inteiro parou.\n- [[delta]]"
    assert _reescrever(corpo, {"delta"}) == "- [[delta]]"


def test_continuacao_preguicosa_de_citacao_sai_com_o_paragrafo() -> None:
    corpo = "> Como em [[crise-zinco]], a mineradora\nfaliu.\n\nDepois."
    assert _reescrever(corpo, set()) == "Depois."


def test_secao_que_fica_vazia_perde_o_titulo() -> None:
    """Um título vazio contaria ao analista que havia algo ali."""
    corpo = "# Delta\n\n## Casos\n\n- [[crise-x]]\n\n### Detalhes\n\n[[crise-y]]\n\n## Fontes\n\n- B3"
    assert _reescrever(corpo, set()) == "# Delta\n\n## Fontes\n\n- B3"


def test_titulo_em_citacao_leva_a_secao_dentro_da_citacao() -> None:
    """Review da Tarefa 3.0 (4ª rodada): `> ## [[caso]]` leva o resto da citação sob ele, não só a linha do título."""
    assert _reescrever("> ## [[x]]\n>\n> descricao do evento\n\nfim", set()) == "fim"
    corpo = "> ## [[x]]\n>\n> descricao do evento\n>\n> ## Outra\n>\n> fica\n\nfim"
    assert _reescrever(corpo, set()) == "> ## Outra\n>\n> fica\n\nfim"


def test_secao_em_citacao_nao_passa_do_fim_da_citacao() -> None:
    corpo = "## Casos\n\n> ### [[x]]\n> evento\n\nTexto da seção que fica."
    assert _reescrever(corpo, set()) == "## Casos\n\nTexto da seção que fica."


def test_secao_esvaziada_leva_os_subtitulos_que_ja_eram_vazios() -> None:
    """Review da Tarefa 3.0 (4ª rodada): `### C` vazio no original não fica órfão sob a seção anterior."""
    corpo = "# Nota\n\nIntro.\n\n## A\n### B\nfoo [[x]]\n### C\n\n## D\n\nfica"
    assert _reescrever(corpo, set()) == "# Nota\n\nIntro.\n\n## D\n\nfica"


def test_titulo_vazio_no_original_fica() -> None:
    corpo = "## Regras\n\n## Casos\n\n- [[crise-x]]\n- [[delta]]"
    assert _reescrever(corpo, {"delta"}) == "## Regras\n\n## Casos\n\n- [[delta]]"


def test_link_com_secao_para_oculta_leva_a_linha_e_para_visivel_fica() -> None:
    assert _reescrever("Ver [[crise-x#Efeitos|efeitos]] e [[delta#Uso]].\n\nFim.", {"delta"}) == "Fim."
    assert _reescrever("Ver [[delta#Uso]].", {"delta"}) == "Ver [[delta#Uso]]."


def test_embed_de_oculta_some_com_o_paragrafo() -> None:
    assert _reescrever("Antes.\n\n![[crise-x]]\n\nDepois.", set()) == "Antes.\n\nDepois."
    assert _reescrever("Antes.\n![[crise-x]]\nDepois.", set()) == ""  # um parágrafo só


def test_link_com_pasta_resolve_pelo_nome() -> None:
    assert _reescrever("A.\n\nVer [[casos/crise-x]].", set()) == "A."
    assert _reescrever("Ver [[derivativos/delta]].", {"delta"}) == "Ver [[derivativos/delta]]."


@pytest.mark.parametrize("marcador", ["-", "*", "+", "1.", "2)", "- [ ]", "- [x]", "##", "> -"])
def test_item_ou_titulo_que_cita_oculta_some(marcador: str) -> None:
    corpo = f"Lista:\n\n{marcador} [[crise-x]] — quebrou em 2023\n{marcador} [[delta]]"
    assert _reescrever(corpo, {"delta"}) == f"Lista:\n\n{marcador} [[delta]]"


def test_citacao_com_linhas_seguidas_e_um_paragrafo() -> None:
    """`> a\\n> b` é um parágrafo só (o Obsidian mostra numa linha): sai inteiro."""
    assert _reescrever("Lista:\n\n> [[crise-x]] — quebrou\n> [[delta]]", {"delta"}) == "Lista:"
    assert _reescrever("> [[crise-x]] — quebrou\n>\n> [[delta]]", {"delta"}) == "> [[delta]]"


def test_item_de_lista_sai_com_os_subitens() -> None:
    corpo = (
        "- [[crise-zinco]] — a mineradora quebrou\n"
        "  - ações caíram 90%\n"
        "    - e o setor parou\n"
        "\n"
        "  continuação recuada do item\n"
        "- [[delta]]\n"
        "  - subitem que fica"
    )
    assert _reescrever(corpo, {"delta"}) == "- [[delta]]\n  - subitem que fica"


def test_subitem_que_cita_oculta_sai_sem_levar_o_item_pai() -> None:
    corpo = "- [[delta]]\n  - como em [[crise-x]]\n    - detalhe\n  - outro\n- fim"
    assert _reescrever(corpo, {"delta"}) == "- [[delta]]\n  - outro\n- fim"


def test_item_em_citacao_sai_com_os_subitens_da_citacao() -> None:
    corpo = "> - [[crise-x]]\n>   - detalhe\n> - [[delta]]"
    assert _reescrever(corpo, {"delta"}) == "> - [[delta]]"


def test_callout_que_cita_oculta_sai_inteiro_com_o_titulo() -> None:
    corpo = "Antes.\n\n> [!note] O colapso de 2023\n> Ver ![[crise-x]]\n> e mais\n\nDepois."
    assert _reescrever(corpo, set()) == "Antes.\n\nDepois."


def test_callout_aninhado_em_citacao_leva_a_citacao_externa_se_ela_e_callout() -> None:
    corpo = "> [!warning] Cuidado\n> texto\n> > [!note]\n> > ver [[crise-x]]\n\nDepois."
    assert _reescrever(corpo, set()) == "Depois."


def test_item_que_cita_oculta_e_visivel_sai_inteiro() -> None:
    assert _reescrever("- [[gama]] e [[crise-x]]\n- [[delta]], [[crise-y|y]]\n- fim", {"gama", "delta"}) == "- fim"


def test_linha_de_tabela_que_cita_oculta_sai_inteira() -> None:
    corpo = "| caso | efeito |\n|---|---|\n| [[crise-x]] | caiu 90% |\n| [[delta]] | ok |"
    assert _reescrever(corpo, {"delta"}) == "| caso | efeito |\n|---|---|\n| [[delta]] | ok |"


def test_citacao_que_perde_o_fim_nao_deixa_linha_de_citacao_solta() -> None:
    assert _reescrever("> a\n>\n> [[crise-x]]\n\nB", set()) == "> a\n\nB"
    assert _reescrever("> a\n>\n> [[crise-x]]", set()) == "> a"


def test_link_no_cabecalho_da_tabela_leva_a_tabela() -> None:
    """Tirar só a linha do cabeçalho deixaria uma tabela quebrada (`|---|---|` sem cabeçalho)."""
    corpo = "Antes.\n\n| [[crise-x]] | Efeito |\n|---|---|\n| a | b |\n\nDepois."
    assert _reescrever(corpo, set()) == "Antes.\n\nDepois."


def test_paragrafo_removido_nao_deixa_linhas_em_branco_dobradas() -> None:
    assert _reescrever("A\n\n[[crise-x]]\n\nB", set()) == "A\n\nB"
    assert _reescrever("[[crise-x]]\n\nB", set()) == "B"
    assert _reescrever("A\n\n[[crise-x]]", set()) == "A"


def test_item_removido_antes_de_titulo_preserva_a_linha_em_branco() -> None:
    assert _reescrever("- [[delta]]\n- [[crise-x]]\n  - sub\n\n## Depois", {"delta"}) == "- [[delta]]\n\n## Depois"


def test_linhas_vazias_originais_e_itens_vazios_originais_ficam() -> None:
    corpo = "A\n\n\nB\n-\n- [[delta]]"
    assert _reescrever(corpo, {"delta"}) == corpo


def test_link_quebrado_tambem_leva_a_linha() -> None:
    """Alvo que não é nota visível nem anexo copiado não fica na cópia, seja oculto ou inexistente."""
    corpo = "Ver [[nao-existe]].\n\n![[payoff.png]]"
    assert _reescrever(corpo, {"payoff.png"}) == "![[payoff.png]]"


def test_sem_links_para_ocultas_o_corpo_fica_igual() -> None:
    corpo = "# Delta\n\nVer [[gama]].\n\n```\n[[crise-x]]\n```"
    assert _reescrever(corpo, {"gama"}) == corpo


# --- Vault de teste ----------------------------------------------------------------------------------------------


def _escrever(raiz: Path, relativo: str, frontmatter: str | None, corpo: str) -> Path:
    caminho = raiz / relativo
    caminho.parent.mkdir(parents=True, exist_ok=True)
    texto = corpo if frontmatter is None else f"---\n{frontmatter}---\n\n{corpo}\n"
    caminho.write_text(texto, encoding="utf-8")
    return caminho


def _conceito(raiz: Path, relativo: str, corpo: str, status: str = "aprovada") -> Path:
    return _escrever(raiz, relativo, f"tipo: conceito\n{CURADA}status: {status}\n{FONTES}", corpo)


def _caso(raiz: Path, nome: str, conhecimento: str, corpo: str = "Um fato.") -> Path:
    fm = f"tipo: caso\n{CURADA}status: aprovada\n{FONTES}data_conhecimento: {conhecimento}\n"
    return _escrever(raiz, f"casos/{nome}.md", fm, corpo)


def _regra(raiz: Path, nome: str, inicio: str, fim: str = "null", corpo: str = "Uma regra.") -> Path:
    fm = f"tipo: regra\n{CURADA}status: aprovada\n{FONTES}vigencia:\n  inicio: {inicio}\n  fim: {fim}\n"
    return _escrever(raiz, f"tributacao/{nome}.md", fm, corpo)


def _licao(raiz: Path, nome: str, conceitos: list[str]) -> Path:
    lista = "".join(f"  - '[[{c}]]'\n" for c in conceitos)
    fm = (
        f"tipo: licao\n{CURADA}status: aprovada\nrodada: r-0007\nsplit: treino\n"
        f"periodo_evidencia:\n  inicio: 2013-01-02\n  fim: 2013-12-30\nconceitos:\n{lista}"
    )
    return _escrever(raiz, f"licoes/{nome}.md", fm, "Regra: reduzir a posição.")


def _ler(copia: Path, relativo: str) -> Nota:
    return ler_nota(copia / relativo)


def _arvore(raiz: Path) -> dict[str, bytes]:
    return {c.relative_to(raiz).as_posix(): c.read_bytes() for c in sorted(raiz.rglob("*")) if c.is_file()}


def _origem(copia: Path) -> dict[str, object]:
    dados: dict[str, object] = json.loads((copia / ARQUIVO_ORIGEM).read_text(encoding="utf-8"))
    return dados


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    raiz = tmp_path / "knowledge"
    _conceito(raiz, "derivativos/delta.md", "Delta mede a sensibilidade.\n\n- [[crise-futura|o colapso]]\n- [[gama]]")
    _conceito(raiz, "derivativos/gama.md", "Gama é a derivada do [[delta]]. Ver [[crise-passada]].")
    _caso(raiz, "crise-passada", "2010-05-06")
    _caso(raiz, "crise-futura", "2020-03-12")
    return raiz


# --- seleção de notas --------------------------------------------------------------------------------------------


def test_copia_so_notas_visiveis(vault: Path, tmp_path: Path) -> None:
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    notas = sorted(c.relative_to(copia).as_posix() for c in copia.rglob("*.md"))
    assert notas == ["casos/crise-passada.md", "derivativos/delta.md", "derivativos/gama.md"]
    assert copia.parent == tmp_path / "runs"


def test_nao_copia_staging_modelos_config_readme_nem_evidencia(vault: Path, tmp_path: Path) -> None:
    _conceito(vault, "_lotes/derivativos-002/vega.md", "Rascunho.", status="rascunho")
    _escrever(vault, "_modelos/conceito.md", "tipo: conceito\n", "Modelo.")
    _escrever(vault, "_config/permitidos.yaml", None, "permitidos: []\n")
    _escrever(vault, "licoes/README.md", None, "# Lições\n")
    _escrever(vault, "licoes/_evidencia/licao-x.json", None, '{"rodada": "r-0007"}')
    _escrever(vault, ".obsidian/app.json", None, "{}")
    copia = materializar(vault, D, _sempre, tmp_path / "runs", calendario=None)
    arquivos = sorted(c.relative_to(copia).as_posix() for c in copia.rglob("*") if c.is_file())
    assert arquivos == [ARQUIVO_ORIGEM, "casos/crise-passada.md", "derivativos/delta.md", "derivativos/gama.md"]


def test_links_para_ocultas_somem_e_para_visiveis_ficam(vault: Path, tmp_path: Path) -> None:
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert _ler(copia, "derivativos/delta.md").corpo == "Delta mede a sensibilidade.\n\n- [[gama]]"
    assert _ler(copia, "derivativos/gama.md").corpo == "Gama é a derivada do [[delta]]. Ver [[crise-passada]]."


def test_caso_conhecido_em_d_fica_fora(vault: Path, tmp_path: Path) -> None:
    copia = materializar(vault, date(2010, 5, 6), destino=tmp_path / "runs", calendario=None)
    assert not (copia / "casos" / "crise-passada.md").exists()
    assert "crise-passada" not in (copia / "derivativos" / "gama.md").read_text(encoding="utf-8")


def test_nome_duplicado_interrompe(vault: Path, tmp_path: Path) -> None:
    _conceito(vault, "macro/delta.md", "Outro delta.")
    with pytest.raises(NomeDuplicado):
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)


def test_vault_inexistente(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        materializar(tmp_path / "nao-existe", D, destino=tmp_path / "runs", calendario=None)


# --- guarda contra vazamento -------------------------------------------------------------------------------------


def test_nome_de_oculta_em_bloco_de_codigo_interrompe(vault: Path, tmp_path: Path) -> None:
    _conceito(vault, "derivativos/vega.md", "Exemplo:\n\n```\n[[crise-futura]]\n```")
    with pytest.raises(VazamentoNaCopia) as erro:
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert erro.value.ocorrencias == [("derivativos/vega.md", "crise-futura")]
    assert not (tmp_path / "runs").exists() or not any((tmp_path / "runs").iterdir())


def test_mencao_em_texto_puro_a_oculta_interrompe(vault: Path, tmp_path: Path) -> None:
    _conceito(vault, "derivativos/vega.md", "Lembra a Crise-Futura, mas não a crise-futuras.")
    with pytest.raises(VazamentoNaCopia) as erro:
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert erro.value.ocorrencias == [("derivativos/vega.md", "crise-futura")]


def test_alias_de_oculta_em_texto_puro_interrompe(vault: Path, tmp_path: Path) -> None:
    """ADR 0009: aliases de notas ocultas também são removidos; o alias do frontmatter conta como o nome."""
    fm = f"tipo: caso\n{CURADA}status: aprovada\n{FONTES}data_conhecimento: 2021-01-05\naliases:\n  - Fraude do Zinco\n"
    _escrever(vault, "casos/caso-zinco.md", fm, "Fato.")
    _conceito(vault, "derivativos/vega.md", "Lembra a fraude do zinco.")
    with pytest.raises(VazamentoNaCopia) as erro:
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert erro.value.ocorrencias == [("derivativos/vega.md", "Fraude do Zinco")]


def test_alias_de_nota_visivel_nao_entra_na_guarda(vault: Path, tmp_path: Path) -> None:
    fm = f"tipo: caso\n{CURADA}status: aprovada\n{FONTES}data_conhecimento: 2010-01-05\naliases: [Fraude do Zinco]\n"
    _escrever(vault, "casos/caso-zinco.md", fm, "Fato.")
    _conceito(vault, "derivativos/vega.md", "Lembra a fraude do zinco.")
    materializar(vault, D, destino=tmp_path / "runs", calendario=None)


def test_nome_de_oculta_dentro_de_outra_palavra_nao_e_mencao(vault: Path, tmp_path: Path) -> None:
    _conceito(vault, "derivativos/vega.md", "Ver pre-crise-futura-x e crise-futura2.")
    materializar(vault, D, destino=tmp_path / "runs", calendario=None)


def test_nome_de_nota_do_staging_em_texto_puro_interrompe(vault: Path, tmp_path: Path) -> None:
    """O staging (`_lotes/`) fica fora da cópia: o nome de uma nota em revisão também não pode aparecer nela."""
    fm = f"tipo: caso\n{CURADA}status: rascunho\n{FONTES}data_conhecimento: 2010-03-08\n"
    _escrever(vault, "_lotes/casos-003/crise-do-niquel.md", fm, "Fato.")  # conhecido antes de D: só o staging esconde
    _conceito(vault, "derivativos/vega.md", "Lembra a crise-do-niquel.")
    with pytest.raises(VazamentoNaCopia) as erro:
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert erro.value.ocorrencias == [("derivativos/vega.md", "crise-do-niquel")]


def test_nota_do_staging_com_o_nome_de_uma_visivel_nao_entra_na_guarda(vault: Path, tmp_path: Path) -> None:
    _conceito(vault, "_lotes/derivativos-002/gama.md", "Nova versão do gama.", status="rascunho")
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert (copia / "derivativos" / "gama.md").is_file()


def test_nome_de_modelo_nao_entra_na_guarda(vault: Path, tmp_path: Path) -> None:
    """O nome de um modelo é o `tipo` (`conceito`), que toda nota da cópia traz no frontmatter."""
    _escrever(vault, "_modelos/conceito.md", "tipo: conceito\n", "Modelo.")
    materializar(vault, D, destino=tmp_path / "runs", calendario=None)


def test_nome_de_diario_nao_entra_na_guarda(vault: Path, tmp_path: Path) -> None:
    """O nome de um Diário é a data do pregão, que aparece legitimamente nas datas de consulta das fontes."""
    _escrever(vault, "diario/2026-10-01.md", "tipo: diario\ndata: 2026-10-01\nversao: v001\nstatus: completo\n", "x")
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert not (copia / "diario").exists()


# --- frontmatter -------------------------------------------------------------------------------------------------


def test_campos_de_curadoria_saem_do_frontmatter(vault: Path, tmp_path: Path) -> None:
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    meta = _ler(copia, "derivativos/delta.md").meta
    assert list(meta) == ["tipo", "area", "tags", "fontes"]
    assert meta["fontes"] == [{"url": "https://www.b3.com.br/x", "consultado_em": date(2026, 10, 1)}]


def test_licao_visivel_perde_evidencia_e_links_ocultos_do_frontmatter(vault: Path, tmp_path: Path) -> None:
    _licao(vault, "licao-cautela", ["delta", "crise-futura"])
    copia = materializar(vault, D, _sempre, tmp_path / "runs", calendario=None)
    meta = _ler(copia, "licoes/licao-cautela.md").meta
    assert dict(meta) == {"tipo": "licao", "area": "derivativos", "tags": ["opcoes"], "conceitos": ["[[delta]]"]}


def _fonte_com_titulo(titulo: str) -> str:
    return f"fontes:\n  - url: https://www.b3.com.br/x\n    consultado_em: 2026-10-01\n    titulo: '{titulo}'\n"


def test_campo_de_texto_do_frontmatter_que_cita_oculta_sai(vault: Path, tmp_path: Path) -> None:
    fm = f"tipo: conceito\n{CURADA}status: aprovada\n{_fonte_com_titulo('como em [[crise-futura]], caiu 30%')}"
    _escrever(vault, "derivativos/vega.md", fm, "Texto.")
    meta = _ler(materializar(vault, D, destino=tmp_path / "runs", calendario=None), "derivativos/vega.md").meta
    assert meta["fontes"] == [{"url": "https://www.b3.com.br/x", "consultado_em": date(2026, 10, 1)}]


def test_licao_oculta_pela_politica_padrao(vault: Path, tmp_path: Path) -> None:
    _licao(vault, "licao-cautela", ["delta"])
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert not (copia / "licoes").exists()


def test_regra_com_fim_futuro_perde_o_fim(tmp_path: Path) -> None:
    raiz = tmp_path / "knowledge"
    _regra(raiz, "isencao-v1", "2005-01-01", "2016-12-31")
    copia = materializar(raiz, D, destino=tmp_path / "runs", calendario=None)
    nota = _ler(copia, "tributacao/isencao-v1.md")
    assert nota.meta["vigencia"] == {"inicio": date(2005, 1, 1)}
    assert "2016" not in (copia / "tributacao" / "isencao-v1.md").read_text(encoding="utf-8")
    assert "revogada" not in nota.meta
    assert nota.corpo == "Uma regra."


def test_regra_vigente_perde_o_fim_nulo(tmp_path: Path) -> None:
    raiz = tmp_path / "knowledge"
    _regra(raiz, "isencao-v2", "2005-01-01")
    copia = materializar(raiz, D, destino=tmp_path / "runs", calendario=None)
    assert _ler(copia, "tributacao/isencao-v2.md").meta["vigencia"] == {"inicio": date(2005, 1, 1)}


@pytest.mark.parametrize("fim", ["2015-06-15", "2010-12-31"])
def test_regra_com_fim_ate_d_fica_marcada_revogada(tmp_path: Path, fim: str) -> None:
    raiz = tmp_path / "knowledge"
    _regra(raiz, "isencao-v1", "2005-01-01", fim)
    copia = materializar(raiz, D, destino=tmp_path / "runs", calendario=None)
    nota = _ler(copia, "tributacao/isencao-v1.md")
    assert nota.meta["vigencia"] == {"inicio": date(2005, 1, 1), "fim": date.fromisoformat(fim)}
    assert nota.meta["revogada"] is True
    assert nota.corpo.startswith(f"> **Revogada**: esta versão da regra vigorou de 2005-01-01 a {fim}")
    assert nota.corpo.endswith("Uma regra.")


def test_regra_futura_fica_fora_e_seu_link_some(tmp_path: Path) -> None:
    raiz = tmp_path / "knowledge"
    _regra(raiz, "isencao-v1", "2005-01-01", "2016-12-31", corpo="Substituída por [[isencao-v2]].")
    _regra(raiz, "isencao-v2", "2017-01-01")
    copia = materializar(raiz, D, destino=tmp_path / "runs", calendario=None)
    assert not (copia / "tributacao" / "isencao-v2.md").exists()
    assert _ler(copia, "tributacao/isencao-v1.md").corpo == ""


# --- anexos ------------------------------------------------------------------------------------------------------


def test_anexo_de_nota_visivel_e_copiado_e_o_de_oculta_nao(vault: Path, tmp_path: Path) -> None:
    (vault / "derivativos" / "payoff.png").write_bytes(b"\x89PNG-visivel")
    (vault / "casos" / "grafico-colapso.png").write_bytes(b"\x89PNG-oculto")
    (vault / "derivativos" / "solto.png").write_bytes(b"\x89PNG-sem-link")
    _conceito(vault, "derivativos/vega.md", "![[payoff.png]]\n\nTexto.")
    _caso(vault, "crise-futura", "2020-03-12", corpo="![[grafico-colapso.png]]")
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert (copia / "derivativos" / "payoff.png").read_bytes() == b"\x89PNG-visivel"
    assert not (copia / "casos" / "grafico-colapso.png").exists()
    assert not (copia / "derivativos" / "solto.png").exists()
    assert _ler(copia, "derivativos/vega.md").corpo == "![[payoff.png]]\n\nTexto."
    assert _origem(copia)["anexos"] == ["derivativos/payoff.png"]


def test_anexo_linkado_so_no_frontmatter_e_copiado(vault: Path, tmp_path: Path) -> None:
    (vault / "derivativos" / "capa.png").write_bytes(b"\x89PNG-capa")
    fm = f"tipo: conceito\n{CURADA}status: aprovada\n{_fonte_com_titulo('[[capa.png]]')}"
    _escrever(vault, "derivativos/vega.md", fm, "Texto.")
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert (copia / "derivativos" / "capa.png").read_bytes() == b"\x89PNG-capa"
    assert _ler(copia, "derivativos/vega.md").meta["fontes"][0]["titulo"] == "[[capa.png]]"


def test_anexo_numa_linha_removida_nao_e_copiado(vault: Path, tmp_path: Path) -> None:
    (vault / "derivativos" / "payoff.png").write_bytes(b"\x89PNG")
    _conceito(vault, "derivativos/vega.md", "- [[crise-futura]] ![[payoff.png]]\n- fim")
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert not (copia / "derivativos" / "payoff.png").exists()
    assert _origem(copia)["anexos"] == []


def test_anexo_de_texto_que_cita_oculta_interrompe(vault: Path, tmp_path: Path) -> None:
    (vault / "derivativos" / "mapa.canvas").write_text('{"nodes": [{"file": "casos/crise-futura.md"}]}')
    _conceito(vault, "derivativos/vega.md", "![[mapa.canvas]]")
    with pytest.raises(VazamentoNaCopia) as erro:
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert erro.value.ocorrencias == [("derivativos/mapa.canvas", "crise-futura")]


def test_anexos_com_o_mesmo_nome_interrompem(vault: Path, tmp_path: Path) -> None:
    (vault / "derivativos" / "payoff.png").write_bytes(b"a")
    (vault / "casos" / "payoff.png").write_bytes(b"b")
    with pytest.raises(NomeDuplicado, match="anexo duplicado 'payoff.png'"):
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)


def test_arquivo_oculto_nao_e_anexo(vault: Path, tmp_path: Path) -> None:
    """`.gitkeep` em várias pastas não é anexo (nem conta como nome duplicado)."""
    (vault / "derivativos" / ".gitkeep").write_bytes(b"")
    (vault / "casos" / ".gitkeep").write_bytes(b"")
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    assert not list(copia.rglob(".gitkeep"))


# --- D é pregão --------------------------------------------------------------------------------------------------


def _calendario() -> Calendario:
    """Pregões = dias de semana de 2015, menos o feriado de 2015-06-04 (Corpus Christi)."""
    dias = [date(2015, 1, 1) + timedelta(days=i) for i in range(365)]
    pregoes = [d for d in dias if d.weekday() < 5 and d != date(2015, 6, 4)]
    return Calendario(pregoes, Feriados({}))


@pytest.mark.parametrize("d", [date(2015, 6, 13), date(2015, 6, 4)])
def test_d_que_nao_e_pregao_e_recusada(vault: Path, tmp_path: Path, d: date) -> None:
    with pytest.raises(DataNaoEPregao):
        materializar(vault, d, destino=tmp_path / "runs", calendario=_calendario())
    assert not (tmp_path / "runs").exists()


def test_calendario_e_obrigatorio_e_so_por_nome(vault: Path, tmp_path: Path) -> None:
    """Pular a conferência de pregão é escolha explícita de quem chama (`calendario=None`)."""
    with pytest.raises(TypeError):
        materializar(vault, D, destino=tmp_path / "runs")  # type: ignore[call-arg]


def test_d_pregao_com_calendario_materializa(vault: Path, tmp_path: Path) -> None:
    com = materializar(vault, D, destino=tmp_path / "a", calendario=_calendario())
    sem = materializar(vault, D, destino=tmp_path / "b", calendario=None)
    assert _arvore(com) == _arvore(sem)


def test_d_fora_do_calendario_levanta(vault: Path, tmp_path: Path) -> None:
    with pytest.raises(CalendarioIndisponivel):
        materializar(vault, date(2010, 6, 15), destino=tmp_path / "runs", calendario=_calendario())


# --- .origem.json e cache ----------------------------------------------------------------------------------------


def test_origem_fora_do_git(vault: Path, tmp_path: Path) -> None:
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    origem = _origem(copia)
    assert origem["d"] == "2015-06-15"
    assert origem["commit"] is None
    assert origem["alterado"] is None
    assert origem["notas"] == ["casos/crise-passada.md", "derivativos/delta.md", "derivativos/gama.md"]
    assert origem["anexos"] == []
    assert isinstance(origem["hash"], str) and len(origem["hash"]) == 64
    assert copia.name == origem["hash"][:16]


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def test_origem_no_git_guarda_o_hash_de_knowledge(vault: Path, tmp_path: Path) -> None:
    repo = vault.parent
    _git(repo, "init", "-q")
    _git(repo, "add", "knowledge")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "vault")
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    origem = _origem(copia)
    assert origem["commit"] == _git(repo, "rev-parse", "HEAD:knowledge")
    assert origem["alterado"] is False

    _conceito(vault, "_lotes/derivativos-002/vega.md", "Staging não conta.", status="rascunho")
    assert _origem(materializar(vault, D, destino=tmp_path / "outro", calendario=None))["alterado"] is False

    _conceito(vault, "derivativos/gama.md", "Gama editado.")
    assert _origem(materializar(vault, D, destino=tmp_path / "mais-um", calendario=None))["alterado"] is True


def test_duas_materializacoes_identicas(vault: Path, tmp_path: Path) -> None:
    a = materializar(vault, D, destino=tmp_path / "a", calendario=None)
    b = materializar(vault, D, destino=tmp_path / "b", calendario=None)
    assert a.name == b.name
    assert _arvore(a) == _arvore(b)


def test_cache_reaproveita_a_copia_do_mesmo_conjunto_visivel(vault: Path, tmp_path: Path) -> None:
    primeira = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    marca = primeira / "derivativos" / "delta.md"
    os.utime(marca, (0, 0))
    assert materializar(vault, D, destino=tmp_path / "runs", calendario=None) == primeira
    assert marca.stat().st_mtime == 0
    assert [p.name for p in (tmp_path / "runs").iterdir()] == [primeira.name]


def test_cache_entre_datas_guarda_a_menor_d(vault: Path, tmp_path: Path) -> None:
    """Mesmo conjunto visível em outra D: mesma cópia; `d` fica a menor, para não revelar uma D posterior."""
    depois = materializar(vault, date(2018, 1, 2), destino=tmp_path / "runs", calendario=None)
    antes = materializar(vault, date(2012, 1, 2), destino=tmp_path / "runs", calendario=None)
    assert antes == depois
    assert _origem(antes)["d"] == "2012-01-02"
    assert materializar(vault, date(2019, 1, 2), destino=tmp_path / "runs", calendario=None) == antes
    assert _origem(antes)["d"] == "2012-01-02"


def test_reaproveitar_espera_a_trava_da_pasta_da_copia(vault: Path, tmp_path: Path) -> None:
    """Quem baixa `d` lê e regrava o `.origem.json` com a pasta travada: outra materialização espera a vez."""
    copia = materializar(vault, date(2018, 1, 2), destino=tmp_path / "runs", calendario=None)
    pasta = os.open(copia, os.O_RDONLY)
    resultado: list[Path] = []
    try:
        fcntl.flock(pasta, fcntl.LOCK_EX)
        outra = threading.Thread(
            target=lambda: resultado.append(
                materializar(vault, date(2012, 1, 2), destino=tmp_path / "runs", calendario=None)
            )
        )
        outra.start()
        outra.join(timeout=0.5)
        assert outra.is_alive()
        assert _origem(copia)["d"] == "2018-01-02"
    finally:
        os.close(pasta)
    outra.join(timeout=10)
    assert resultado == [copia]
    assert _origem(copia)["d"] == "2012-01-02"


def test_conjunto_visivel_diferente_gera_outra_copia(vault: Path, tmp_path: Path) -> None:
    antes = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    depois = materializar(vault, date(2021, 1, 4), destino=tmp_path / "runs", calendario=None)
    assert antes != depois
    assert (depois / "casos" / "crise-futura.md").exists()


def test_cache_com_origem_divergente_e_recusado(vault: Path, tmp_path: Path) -> None:
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    _origem_hash_real = _origem(copia)["hash"]
    (copia / ARQUIVO_ORIGEM).write_text('{"hash": "outro"}', encoding="utf-8")
    with pytest.raises(CacheInvalido):
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    (copia / ARQUIVO_ORIGEM).write_text(json.dumps({"hash": _origem_hash_real}), encoding="utf-8")
    with pytest.raises(CacheInvalido):
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    completa = {**_origem(materializar(vault, D, destino=tmp_path / "limpa", calendario=None)), "hash": "outro"}
    (copia / ARQUIVO_ORIGEM).write_text(json.dumps(completa), encoding="utf-8")  # no contrato, hash de outra cópia
    with pytest.raises(CacheInvalido, match="não confere com o conteúdo"):
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    (copia / ARQUIVO_ORIGEM).unlink()
    with pytest.raises(CacheInvalido):
        materializar(vault, D, destino=tmp_path / "runs", calendario=None)


def test_ler_origem_devolve_o_contrato_tipado(vault: Path, tmp_path: Path) -> None:
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    origem = ler_origem(copia)
    assert origem == Origem(
        hash=_origem(copia)["hash"],
        commit=None,
        alterado=None,
        d=D,
        notas=("casos/crise-passada.md", "derivativos/delta.md", "derivativos/gama.md"),
        anexos=(),
    )
    (copia / ARQUIVO_ORIGEM).write_text(json.dumps({**_origem(copia), "extra": 1}), encoding="utf-8")
    with pytest.raises(CacheInvalido, match="contrato"):
        ler_origem(copia)


def test_frontmatter_da_copia_e_yaml_legivel(vault: Path, tmp_path: Path) -> None:
    copia = materializar(vault, D, destino=tmp_path / "runs", calendario=None)
    texto = (copia / "derivativos" / "delta.md").read_text(encoding="utf-8")
    assert texto.startswith("---\ntipo: conceito\n")
    bruto = texto.split("---\n")[1]
    assert yaml.safe_load(bruto)["area"] == "derivativos"
    assert texto.endswith("- [[gama]]\n")
