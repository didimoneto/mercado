"""Progresso do núcleo v1 (Tarefa 7.0): notas aprovadas por área, mapas completos e a meta de ~150 notas."""

from __future__ import annotations

from pathlib import Path

import pytest
from fakes.repo_git import escrever

from mercado.vault.nota import carregar_vault
from mercado.vault.nucleo import META_NOTAS, MIN_NOTAS_POR_AREA, progresso
from mercado.vault.schema import AREAS

HOJE = "2026-10-10"


def _nota(tipo: str, area: str, *, status: str = "aprovada", extra: str = "") -> str:
    return f"""---
tipo: {tipo}
area: {area}
tags: [teste]
fontes:
  - url: https://www.b3.com.br/teste
    consultado_em: {HOJE}
confianca: media
status: {status}
lote: {area}-001
{extra}---
# Nota de teste

Texto.
"""


def _mapa(area: str, links: list[str]) -> str:
    itens = "\n".join(f"- [[{n}]]" for n in links)
    return f"""---
tipo: moc
area: {area}
tags: [mapa]
confianca: alta
status: aprovada
lote: estrutura-000
---
# Mapa

{itens}
"""


def montar(raiz: Path, notas_por_area: dict[str, int], *, fora_do_mapa: set[str] = frozenset(), casos: int = 0) -> Path:
    for area in AREAS:
        nomes = [f"{area}-nota-{i}" for i in range(notas_por_area.get(area, 0))]
        for nome in nomes:
            escrever(raiz, f"{area}/{nome}.md", _nota("conceito", area))
        escrever(raiz, f"{area}/mapa-{area}.md", _mapa(area, [n for n in nomes if n not in fora_do_mapa]))
    nomes_casos = [f"caso-{i}" for i in range(casos)]
    for nome in nomes_casos:
        escrever(raiz, f"casos/{nome}.md", _nota("caso", "macro", extra="data_conhecimento: 2015-03-27\n"))
    escrever(raiz, "casos/mapa-casos.md", _mapa("geral", nomes_casos))
    return raiz


def test_vault_vazio_lista_todas_as_faltas(tmp_path: Path) -> None:
    p = progresso(carregar_vault(montar(tmp_path, {})))
    assert p.total == 0
    assert [a.area for a in p.areas] == list(AREAS)
    assert not any(a.completa for a in p.areas)
    faltas = p.faltas()
    assert f"0 de {META_NOTAS} notas aprovadas" in faltas
    assert sum(f.startswith("área ") for f in faltas) == len(AREAS)
    assert not p.meta_atingida


def test_meta_atingida(tmp_path: Path) -> None:
    por_area = {area: 12 for area in AREAS}
    p = progresso(carregar_vault(montar(tmp_path, por_area, casos=10)))
    assert p.total == 12 * len(AREAS) + 10
    assert p.total >= META_NOTAS
    assert all(a.completa for a in p.areas)
    assert p.faltas() == [] and p.meta_atingida


def test_area_com_poucas_notas(tmp_path: Path) -> None:
    por_area = {area: 13 for area in AREAS} | {"micro": MIN_NOTAS_POR_AREA - 1}
    p = progresso(carregar_vault(montar(tmp_path, por_area)))
    micro = next(a for a in p.areas if a.area == "micro")
    assert len(micro.notas) == MIN_NOTAS_POR_AREA - 1 and not micro.completa
    assert p.faltas() == [f"área micro: {MIN_NOTAS_POR_AREA - 1} de {MIN_NOTAS_POR_AREA} notas aprovadas"]


def test_nota_fora_do_mapa_deixa_a_area_incompleta(tmp_path: Path) -> None:
    por_area = {area: 13 for area in AREAS}
    p = progresso(carregar_vault(montar(tmp_path, por_area, fora_do_mapa={"risco-nota-3"})))
    risco = next(a for a in p.areas if a.area == "risco")
    assert risco.fora_do_mapa == ("risco-nota-3",) and not risco.completa
    assert p.faltas() == ["área risco: fora do mapa-risco: risco-nota-3"]


def test_caso_fora_do_mapa_de_casos(tmp_path: Path) -> None:
    raiz = montar(tmp_path, {area: 13 for area in AREAS}, casos=2)
    escrever(raiz, "casos/mapa-casos.md", _mapa("geral", ["caso-0"]))
    p = progresso(carregar_vault(raiz))
    assert p.casos.notas == ("caso-0", "caso-1") and p.casos.fora_do_mapa == ("caso-1",)
    assert p.faltas() == ["casos: fora do mapa-casos: caso-1"]


@pytest.mark.parametrize("casos", [0, 2])
def test_mapa_de_casos_ausente_e_falta_propria(tmp_path: Path, casos: int) -> None:
    """Como nas áreas: sem `mapa-casos` é falta, haja Casos ou não, e não vira "todos fora do mapa"."""
    raiz = montar(tmp_path, {area: 13 for area in AREAS}, casos=casos)
    (raiz / "casos" / "mapa-casos.md").unlink()
    p = progresso(carregar_vault(raiz))
    assert not p.casos.tem_mapa and not p.casos.completa
    assert p.faltas() == ["casos: sem mapa-casos"]


def test_mapa_ausente(tmp_path: Path) -> None:
    raiz = montar(tmp_path, {area: 13 for area in AREAS})
    (raiz / "setores" / "mapa-setores.md").unlink()
    p = progresso(carregar_vault(raiz))
    setores = next(a for a in p.areas if a.area == "setores")
    assert not setores.tem_mapa and not setores.completa
    assert p.faltas() == ["área setores: sem mapa-setores"]


@pytest.mark.parametrize("status", ["rascunho", "verificada"])
def test_so_aprovadas_contam_e_as_outras_aparecem(tmp_path: Path, status: str) -> None:
    raiz = montar(tmp_path, {area: 13 for area in AREAS})
    escrever(raiz, "macro/macro-pendente.md", _nota("conceito", "macro", status=status))
    p = progresso(carregar_vault(raiz))
    assert "macro-pendente" not in next(a for a in p.areas if a.area == "macro").notas
    assert p.nao_aprovadas == ("macro-pendente",)
    assert "notas fora do staging sem status aprovada: macro-pendente" in p.faltas()


def test_regra_e_setor_contam_na_area_e_mapas_nao_contam(tmp_path: Path) -> None:
    raiz = montar(tmp_path, {})
    escrever(raiz, "tributacao/regra-x.md", _nota("regra", "tributacao", extra="vigencia:\n  inicio: 2005-01-01\n"))
    escrever(raiz, "setores/setor-x.md", _nota("setor", "setores"))
    escrever(raiz, "tributacao/mapa-tributacao.md", _mapa("tributacao", ["regra-x"]))
    escrever(raiz, "setores/mapa-setores.md", _mapa("setores", ["setor-x"]))
    p = progresso(carregar_vault(raiz))
    assert next(a for a in p.areas if a.area == "tributacao").notas == ("regra-x",)
    assert next(a for a in p.areas if a.area == "setores").notas == ("setor-x",)
    assert p.total == 2


def test_frontmatter_invalido_nao_conta(tmp_path: Path) -> None:
    raiz = montar(tmp_path, {})
    escrever(raiz, "macro/quebrada.md", "---\ntipo: conceito\n---\n# x\n")
    p = progresso(carregar_vault(raiz))
    assert p.total == 0 and p.invalidas == ("quebrada",)
    assert "notas com frontmatter inválido: quebrada" in p.faltas()
