"""O `knowledge/` versionado no repositório: estrutura, mapas, modelos de nota e configuração do Obsidian."""

import json
import re
from datetime import date
from pathlib import Path
from typing import Any, get_args

import pytest

from mercado.vault.nota import Nota, carregar_vault, ler_nota, listar_notas
from mercado.vault.schema import (
    AREAS,
    AreaGeral,
    FrontmatterInvalido,
    Moc,
    TipoNota,
    validar_frontmatter,
    validar_nota,
)

REPO = Path(__file__).resolve().parents[3]
KNOWLEDGE = REPO / "knowledge"

PASTAS = (
    *AREAS,
    "casos",
    "licoes",
    "diario",
    "fontes",
    "_modelos",
    "_lotes",
    "_config",
)
MAPAS_EXTRAS = ("mapa-casos", "mapa-fontes")
TIPOS = get_args(TipoNota)


@pytest.fixture(scope="module")
def vault() -> dict[str, Nota]:
    return carregar_vault(KNOWLEDGE)


def test_pastas_do_vault() -> None:
    for pasta in PASTAS:
        assert (KNOWLEDGE / pasta).is_dir(), pasta


def test_carrega_o_vault_inteiro_sem_erros(vault: dict[str, Nota]) -> None:
    assert len(vault) == len(listar_notas(KNOWLEDGE)) >= 1 + len(AREAS) + len(MAPAS_EXTRAS)
    for nota in vault.values():
        assert nota.erro is None, nota.caminho
        validar_nota(nota)  # levanta FrontmatterInvalido


def test_mapa_raiz_leva_a_todos_os_mapas_em_um_clique(vault: dict[str, Nota]) -> None:
    raiz = vault["00-mapa"]
    assert raiz.caminho == KNOWLEDGE / "00-mapa.md"
    destinos = {lk.nome for lk in raiz.links}
    esperados = {f"mapa-{a}" for a in AREAS} | set(MAPAS_EXTRAS)
    assert esperados <= destinos
    mocs = {nome for nome, nota in vault.items() if isinstance(validar_nota(nota), Moc)} - {"00-mapa"}
    assert mocs <= destinos, "todo mapa de conteúdo precisa estar no mapa raiz"


def test_mapa_raiz_avisa_que_nao_e_recomendacao(vault: dict[str, Nota]) -> None:
    assert "não é recomendação de investimento" in vault["00-mapa"].corpo.lower()


@pytest.mark.parametrize("area", AREAS)
def test_mapa_de_cada_area(vault: dict[str, Nota], area: str) -> None:
    nota = vault[f"mapa-{area}"]
    assert nota.caminho == KNOWLEDGE / area / f"mapa-{area}.md"
    meta = validar_nota(nota)
    assert isinstance(meta, Moc) and meta.area == area and meta.status == "aprovada"
    destinos = {lk.nome for lk in nota.links}
    assert "00-mapa" in destinos
    assert destinos - {"00-mapa"}, "cada mapa liga ao menos uma área relacionada"


def test_todos_os_links_resolvem(vault: dict[str, Nota]) -> None:
    quebrados = [(n.nome, lk.alvo) for n in vault.values() for lk in n.links if lk.nome not in vault]
    assert quebrados == []


def test_todo_mapa_tem_link_de_entrada(vault: dict[str, Nota]) -> None:
    com_entrada = {lk.nome for n in vault.values() for lk in n.links if lk.nome != n.nome}
    assert set(vault) - {"00-mapa"} <= com_entrada


def test_mapas_sem_anos_nem_tickers(vault: dict[str, Nota]) -> None:
    """Os mapas entram na cópia do analista em qualquer D: nada datado nem códigos de negociação."""
    mapas = [n for n in vault.values() if isinstance(validar_nota(n), Moc)]
    assert mapas
    for nota in mapas:
        assert not re.search(r"\b(19|20)\d{2}\b", nota.corpo), nota.nome
        assert not re.search(r"\b[A-Z]{4}(3|4|5|6|11)\b", nota.corpo), nota.nome


def test_readmes_de_licoes_e_diario_documentam_o_formato() -> None:
    licoes = (KNOWLEDGE / "licoes" / "README.md").read_text(encoding="utf-8")
    for campo in ("tipo: licao", "rodada", "split", "periodo_evidencia", "conceitos", "status"):
        assert campo in licoes, campo
    diario = (KNOWLEDGE / "diario" / "README.md").read_text(encoding="utf-8")
    for campo in ("tipo: diario", "data:", "versao:", "status:", "mercado-real"):
        assert campo in diario, campo


# --- configuração do Obsidian ----------------------------------------------------------------------


def ler_json(nome: str) -> Any:
    return json.loads((KNOWLEDGE / ".obsidian" / nome).read_text(encoding="utf-8"))


def test_config_minima_do_obsidian() -> None:
    nucleo = ler_json("core-plugins.json")
    assert {"graph", "backlink", "templates", "file-explorer"} <= set(nucleo)
    assert ler_json("community-plugins.json") == ["dataview"]
    assert ler_json("templates.json")["folder"] == "_modelos"
    assert ler_json("app.json")["useMarkdownLinks"] is False
    assert isinstance(ler_json("graph.json"), dict)


def test_estado_local_do_obsidian_fora_do_git() -> None:
    linhas = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "knowledge/.obsidian/workspace*" in linhas
    assert "knowledge/.obsidian/plugins/" in linhas


# --- modelos de nota -------------------------------------------------------------------------------

# Valores de exemplo para os campos que o modelo deixa em branco de propósito (o usuário/curador preenche).
EXEMPLOS: dict[tuple[str | int, ...], object] = {
    ("area",): "derivativos",
    ("lote",): "derivativos-001",
    ("fontes", 0, "url"): "https://www.b3.com.br/pt_br/produtos-e-servicos",
    ("data_conhecimento",): date(2015, 3, 27),
    ("vigencia", "inicio"): date(2005, 1, 1),
    ("rodada",): "r-0001",
    ("periodo_evidencia", "inicio"): date(2014, 1, 2),
    ("periodo_evidencia", "fim"): date(2015, 6, 30),
    ("versao",): "v001",
}
VAZIOS_PERMITIDOS = {("vigencia", "fim")}


def preencher(valor: Any, caminho: tuple[str | int, ...] = ()) -> Any:
    if isinstance(valor, dict):
        return {k: preencher(v, (*caminho, k)) for k, v in valor.items()}
    if isinstance(valor, list):
        return [preencher(v, (*caminho, i)) for i, v in enumerate(valor)]
    if valor is None and caminho not in VAZIOS_PERMITIDOS:
        assert caminho in EXEMPLOS, f"campo em branco sem exemplo no teste: {caminho}"
        return EXEMPLOS[caminho]
    return valor


def instanciar_modelo(tipo: str, destino: Path) -> Path:
    """Simula o plugin Templates do Obsidian: substitui `{{title}}` e `{{date:...}}`."""
    texto = (KNOWLEDGE / "_modelos" / f"{tipo}.md").read_text(encoding="utf-8")
    texto = texto.replace("{{title}}", f"nota-de-{tipo}").replace("{{date:YYYY-MM-DD}}", "2026-10-09")
    assert "{{" not in texto, "placeholder do Obsidian não suportado pelo teste"
    caminho = destino / f"nota-de-{tipo}.md"
    caminho.write_text(texto, encoding="utf-8")
    return caminho


def test_um_modelo_por_tipo() -> None:
    assert sorted(p.stem for p in (KNOWLEDGE / "_modelos").glob("*.md")) == sorted(TIPOS)


@pytest.mark.parametrize("tipo", TIPOS)
def test_modelo_segue_o_schema_do_tipo(tipo: str, tmp_path: Path) -> None:
    nota = ler_nota(instanciar_modelo(tipo, tmp_path))
    assert nota.erro is None
    assert nota.meta["tipo"] == tipo
    with pytest.raises(FrontmatterInvalido):  # campos em branco obrigam o preenchimento
        validar_nota(nota)
    assert validar_frontmatter(preencher(dict(nota.meta))).tipo == tipo


@pytest.mark.parametrize("tipo", [t for t in TIPOS if t != "diario"])
def test_comentario_de_area_do_modelo_lista_exatamente_as_areas_do_schema(tipo: str) -> None:
    """O comentário de ajuda do campo `area` não pode envelhecer em silêncio quando o schema ganha uma área."""
    texto = (KNOWLEDGE / "_modelos" / f"{tipo}.md").read_text(encoding="utf-8")
    linha = re.search(r"^area:\s*#(.*)$", texto, flags=re.MULTILINE)
    assert linha, f"modelo {tipo} sem comentário de ajuda no campo area"
    listadas = tuple(a.strip() for a in linha.group(1).split("|"))
    assert listadas == (*AREAS, *get_args(AreaGeral))


def test_modelo_de_conceito_traz_as_secoes_da_nota() -> None:
    texto = (KNOWLEDGE / "_modelos" / "conceito.md").read_text(encoding="utf-8")
    for secao in ("**Definição.**", "## Explicação", "## Aplicação na B3", "## Armadilhas", "## Links", "## Fontes"):
        assert secao in texto, secao
