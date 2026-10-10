"""Núcleo v1 (Tarefa 7.0): `mercado vault topicos`, materialização do Vault real em 2012, 2015, 2020 e hoje e o
Vault real com os Casos planejados na lista de tópicos (sintéticos, nas datas candidatas)."""

from __future__ import annotations

import shlex
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml
from fakes.repo_git import escrever
from typer.testing import CliRunner

from mercado.cli import app
from mercado.config import VAULT_PADRAO
from mercado.vault.estado_lote import separar_topicos
from mercado.vault.integridade import checar_vault
from mercado.vault.materializar import materializar
from mercado.vault.nota import carregar_vault, listar_notas
from mercado.vault.nucleo import META_NOTAS, progresso
from mercado.vault.schema import Caso, validar_nota
from mercado.vault.topicos import ARQUIVO_TOPICOS, TopicoCaso, carregar_topicos

runner = CliRunner()
ARQUIVO_REAL = VAULT_PADRAO / ARQUIVO_TOPICOS

# Uma D em cada ano pedido pela tarefa, mais hoje. As materializações usam `calendario=None` de propósito: o que se
# testa é a visibilidade dos Casos em D, não o calendário de pregões (que exigiria a base de pregões gravada e é
# coberto em `test_vault_materializar`). Por isso "hoje" é o dia da execução, sem ajustar para o último pregão.
DATAS = [date(2012, 6, 15), date(2015, 6, 15), date(2020, 6, 15), date.today()]


def _ignorar(pasta: str, nomes: list[str]) -> set[str]:
    if Path(pasta).name == "_lotes":
        return {n for n in nomes if n != ".gitkeep"}
    if Path(pasta).name == ".obsidian":
        return set(nomes)
    return set()


def _caso(t: TopicoCaso) -> str:
    return f"""---
tipo: caso
area: {t.area}
tags: [caso]
fontes:
  - url: https://www.bcb.gov.br/{t.nome}
    consultado_em: 2026-10-10
confianca: media
status: aprovada
lote: macro-099
data_conhecimento: {t.data_conhecimento.isoformat()}
---
# Caso sintético {t.nome}

**O que aconteceu.** {t.escopo}

## O que o caso ensina

- [[mapa-{t.area}]]

## Fontes

- BCB — https://www.bcb.gov.br/{t.nome} (consultado em 2026-10-10)
"""


def _conceito_que_cita(casos: list[TopicoCaso]) -> str:
    itens = "\n".join(f"- Exemplo histórico: [[{t.nome}]]." for t in casos)
    return f"""---
tipo: conceito
area: macro
tags: [teste]
fontes:
  - url: https://www.bcb.gov.br/conceito-de-teste
    consultado_em: 2026-10-10
confianca: media
status: aprovada
lote: macro-098
---
# Conceito de teste

**Definição.** Um conceito que linka cada Caso planejado.

## Exemplos

{itens}

## Links

- [[mapa-macro]]

## Fontes

- BCB — https://www.bcb.gov.br/conceito-de-teste (consultado em 2026-10-10)
"""


@pytest.fixture(scope="module")
def casos_planejados() -> list[TopicoCaso]:
    return list(carregar_topicos().casos.topicos)


@pytest.fixture
def vault_com_casos(tmp_path: Path, casos_planejados: list[TopicoCaso]) -> Path:
    """O Vault real com os Casos da lista de tópicos aprovados nas datas candidatas e um conceito que os linka."""
    raiz = tmp_path / "knowledge"
    shutil.copytree(VAULT_PADRAO, raiz, ignore=_ignorar)
    for t in casos_planejados:
        escrever(raiz, f"casos/{t.nome}.md", _caso(t))
    mapa = raiz / "casos" / "mapa-casos.md"
    itens = "\n".join(f"- [[{t.nome}]]" for t in casos_planejados)
    mapa.write_text(mapa.read_text(encoding="utf-8") + f"\n{itens}\n", encoding="utf-8")
    escrever(raiz, "macro/conceito-de-teste.md", _conceito_que_cita(casos_planejados))
    mapa_macro = raiz / "macro" / "mapa-macro.md"
    mapa_macro.write_text(mapa_macro.read_text(encoding="utf-8") + "\n- [[conceito-de-teste]]\n", encoding="utf-8")
    return raiz


def _texto_da_copia(copia: Path) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(copia.rglob("*")) if p.is_file())


def _datas_dos_casos(copia: Path) -> dict[str, date]:
    """`data_conhecimento` dos Casos da cópia (o frontmatter da cópia não tem os campos de curadoria: lido cru)."""
    return {n.nome: n.meta["data_conhecimento"] for n in listar_notas(copia) if n.meta.get("tipo") == "caso"}


def test_vault_com_os_casos_planejados_passa_na_integridade(vault_com_casos: Path) -> None:
    assert checar_vault(vault_com_casos) == []


@pytest.mark.parametrize("d", DATAS, ids=lambda d: d.isoformat())
def test_materializar_mostra_so_os_casos_conhecidos_antes_de_d(
    vault_com_casos: Path, casos_planejados: list[TopicoCaso], tmp_path: Path, d: date
) -> None:
    copia = materializar(vault_com_casos, d, destino=tmp_path / "copias", calendario=None)
    nomes = {p.stem for p in copia.rglob("*.md")}
    visiveis = {t.nome for t in casos_planejados if t.data_conhecimento < d}
    ocultos = {t.nome for t in casos_planejados} - visiveis
    assert {n for n in nomes if n in {t.nome for t in casos_planejados}} == visiveis
    texto = _texto_da_copia(copia)
    for nome in ocultos:
        assert nome not in texto, f"{nome} vazou na cópia em {d}"
    for t in casos_planejados:
        if t.nome in ocultos:
            assert t.escopo not in texto
    assert "conceito-de-teste" in nomes  # o conceito continua, só sem os exemplos futuros
    assert not (copia / "_config").exists()  # a lista de tópicos traz os nomes de todos os Casos planejados


@pytest.mark.parametrize("d", DATAS, ids=lambda d: d.isoformat())
def test_vault_real_em_cada_data_sem_caso_futuro(tmp_path: Path, d: date) -> None:
    """O Vault real (com os Casos que já tiverem sido aprovados) nas datas da tarefa."""
    copia = materializar(VAULT_PADRAO, d, destino=tmp_path, calendario=None)
    assert all(data < d for data in _datas_dos_casos(copia).values())
    reais = carregar_vault(VAULT_PADRAO)
    futuros = [n for n, nota in reais.items() if isinstance(m := validar_nota(nota), Caso) and m.data_conhecimento >= d]
    texto = _texto_da_copia(copia)
    assert [n for n in futuros if n in texto] == []


# --- mercado vault topicos ----------------------------------------------------------------------------------------


def topicos(*args: str) -> tuple[int, str]:
    r = runner.invoke(app, ["vault", "topicos", *args])
    return r.exit_code, r.output


def test_cli_topicos_no_vault_real() -> None:
    codigo, saida = topicos()
    assert codigo == 0, saida
    lst = carregar_topicos()
    for area in lst.areas:
        assert f"\n{area}: lista " in saida
        assert f"uv run mercado vault lote {area} --topicos" in saida
    nucleo = saida[saida.index("\nNúcleo v1:") :]
    falta = progresso(carregar_vault(VAULT_PADRAO)).total < META_NOTAS
    assert nucleo.count(f"de {META_NOTAS} notas aprovadas") == (1 if falta else 0)  # uma vez só, enquanto falta


def test_cli_topicos_lista_so_os_pendentes(vault_com_casos: Path) -> None:
    """Os Casos sintéticos já estão no Vault: a lista de Casos fica sem comando; as áreas continuam com o seu."""
    codigo, saida = topicos("--vault", str(vault_com_casos), "--arquivo", str(ARQUIVO_REAL))
    assert codigo == 0, saida
    lst = carregar_topicos()
    n = len(lst.casos.topicos)
    assert f"casos: lista NÃO aprovada (aprove a lista antes do Lote); {n} de {n} tópicos no Vault" in saida
    linhas = saida.splitlines()
    i = next(i for i, x in enumerate(linhas) if x.startswith("casos: lista "))
    assert not linhas[i + 1].strip().startswith("uv run")
    linha = next(x for x in saida.splitlines() if x.strip().startswith("uv run mercado vault lote tributacao"))
    partes = shlex.split(linha.strip())
    valor = partes[partes.index("--topicos") + 1]
    assert separar_topicos(valor) == tuple(t.texto() for t in lst.areas["tributacao"].topicos)


def test_cli_topicos_com_problema_critico_sai_com_1(tmp_path: Path) -> None:
    bruto = yaml.safe_load(ARQUIVO_REAL.read_text(encoding="utf-8"))
    bruto["areas"]["macro"]["topicos"] = bruto["areas"]["macro"]["topicos"][:3]
    arquivo = tmp_path / "topicos.yaml"
    arquivo.write_text(yaml.safe_dump(bruto, allow_unicode=True), encoding="utf-8")
    codigo, saida = topicos("--arquivo", str(arquivo))
    assert codigo == 1
    assert "macro: [critico] quantidade-de-topicos" in saida


def test_cli_topicos_arquivo_ausente_sai_com_1(tmp_path: Path) -> None:
    codigo, saida = topicos("--arquivo", str(tmp_path / "nao-existe.yaml"))
    assert codigo == 1 and saida.startswith("erro: ")
