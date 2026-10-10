"""Cópia do Vault em D sobre a fixture temporal (Casos e regras em várias datas), sobre o Vault real e pela CLI.

Inclui a propriedade anti-lookahead (hypothesis): para qualquer D entre 2012 e hoje, a cópia não contém
arquivo, link, alias nem texto dos blocos do Markdown que citam nota oculta em D.
"""

import json
import re
import subprocess
import tempfile
from datetime import date
from pathlib import Path

import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from markdown_it import MarkdownIt
from markdown_it.token import Token
from typer.testing import CliRunner

from mercado.cli import app
from mercado.config import VAULT_PADRAO
from mercado.tabelas.escrita import caminho_particao
from mercado.vault.materializar import ARQUIVO_ORIGEM, materializar
from mercado.vault.nota import Nota, extrair_links, ler_nota, listar_notas
from mercado.vault.schema import validar_nota
from mercado.vault.temporal import visivel_em

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "vault_temporal"
HOJE = date(2026, 10, 9)

runner = CliRunner()


def _notas_da_copia(copia: Path) -> list[str]:
    return sorted(c.relative_to(copia).as_posix() for c in copia.rglob("*.md"))


def _sempre(nota: Nota, d: date) -> bool:
    return True


SEMPRE = [
    "00-mapa.md",
    "casos/mapa-casos.md",
    "derivativos/mapa-derivativos.md",
    "derivativos/opcao-zeta.md",
    "derivativos/volatilidade-omega.md",
    "tributacao/mapa-tributacao.md",
    "tributacao/regra-tributo-onix-v1.md",
]


@pytest.mark.parametrize(
    ("d", "extras"),
    [
        (date(2013, 3, 1), []),  # alfa conhecido nesta data: ainda oculto
        (date(2013, 3, 4), ["casos/caso-quimera-alfa.md"]),
        (date(2016, 7, 20), ["casos/caso-quimera-alfa.md", "tributacao/regra-tributo-onix-v2.md"]),
        (
            date(2016, 7, 21),
            ["casos/caso-quimera-alfa.md", "casos/caso-quimera-beta.md", "tributacao/regra-tributo-onix-v2.md"],
        ),
        (
            date(2018, 3, 1),
            [
                "casos/caso-quimera-alfa.md",
                "casos/caso-quimera-beta.md",
                "tributacao/regra-taxa-ambar.md",
                "tributacao/regra-tributo-onix-v2.md",
            ],
        ),
        (
            HOJE,
            [
                "casos/caso-quimera-alfa.md",
                "casos/caso-quimera-beta.md",
                "casos/caso-quimera-delta.md",
                "casos/caso-quimera-epsilon.md",
                "casos/caso-quimera-gama.md",
                "tributacao/regra-taxa-ambar.md",
                "tributacao/regra-tributo-onix-v2.md",
            ],
        ),
    ],
)
def test_conjunto_visivel_por_data(tmp_path: Path, d: date, extras: list[str]) -> None:
    assert _notas_da_copia(materializar(FIXTURE, d, destino=tmp_path, calendario=None)) == sorted(SEMPRE + extras)


def test_conceito_reescrito_em_d(tmp_path: Path) -> None:
    """Parágrafo (inclusive quebrado em linhas), item (com subitens e continuação preguiçosa), linha de tabela e
    seção de título que citam nota oculta saem inteiros, sem resíduo de prosa; seção esvaziada perde o título."""
    copia = materializar(FIXTURE, date(2015, 6, 15), destino=tmp_path, calendario=None)
    assert ler_nota(copia / "derivativos" / "opcao-zeta.md").corpo == (
        "# Opção zeta\n\n"
        "A opção zeta reage a choques, como em [[caso-quimera-alfa|o episódio do zinco]].\n\n"
        "![[payoff-zeta.png]]\n\n"
        "## Casos\n\n"
        "- [[caso-quimera-alfa]]\n"
        "- Ver também [[volatilidade-omega]].\n\n"
        "## Fontes\n\n"
        "- B3 Educação, consultado em 2026-10-01."
    )
    assert ler_nota(copia / "casos" / "mapa-casos.md").corpo == (
        "# Casos\n\n"
        "- [[caso-quimera-alfa|o episódio do zinco]]\n\n"
        "| Caso | Efeito |\n"
        "|---|---|\n"
        "| [[caso-quimera-alfa]] | zinco em alta |\n\n"
        "## Leituras\n\n"
        "- [[opcao-zeta]]"
    )
    assert ler_nota(copia / "derivativos" / "volatilidade-omega.md").corpo == (
        "# Volatilidade ômega\n\nComplementa a [[opcao-zeta]].\n\n2. [[opcao-zeta]]"
    )
    assert (copia / "derivativos" / "payoff-zeta.png").is_file()
    assert not (copia / "casos" / "grafico-quimera-delta.png").exists()


def test_regras_ficam_quando_todas_as_citadas_estao_visiveis(tmp_path: Path) -> None:
    """O parágrafo de duas linhas de `## Regras` só volta quando v1, v2 e âmbar estão todas visíveis."""
    copia = materializar(FIXTURE, HOJE, destino=tmp_path, calendario=None)
    corpo = ler_nota(copia / "derivativos" / "opcao-zeta.md").corpo
    assert "## Regras\n\nTributação em [[regra-tributo-onix-v1]]" in corpo
    assert "Taxa: [[regra-taxa-ambar]]." in corpo
    assert "Notas em revisão" not in corpo
    mapa = ler_nota(copia / "casos" / "mapa-casos.md").corpo
    assert "## [[caso-quimera-delta]]\n\nA fundição de estanho" in mapa
    assert "sem comprador para o cobalto durante um trimestre" in mapa


def test_vigencia_das_regras_em_cada_d(tmp_path: Path) -> None:
    antes = materializar(FIXTURE, date(2015, 6, 15), destino=tmp_path, calendario=None)
    v1 = ler_nota(antes / "tributacao" / "regra-tributo-onix-v1.md")
    assert v1.meta["vigencia"] == {"inicio": date(2005, 1, 1)}
    assert "revogada" not in v1.meta
    assert v1.corpo == ""  # "Sucedida por [[v2]]" contaria que a regra vai mudar: a linha sai inteira

    depois = materializar(FIXTURE, date(2022, 1, 3), destino=tmp_path, calendario=None)
    v1 = ler_nota(depois / "tributacao" / "regra-tributo-onix-v1.md")
    assert v1.meta["revogada"] is True
    assert v1.corpo.startswith("> **Revogada**: esta versão da regra vigorou de 2005-01-01 a 2015-12-31")
    assert v1.corpo.endswith("Sucedida por [[regra-tributo-onix-v2]].")
    ambar = ler_nota(depois / "tributacao" / "regra-taxa-ambar.md")
    assert ambar.meta["vigencia"] == {"inicio": date(2018, 3, 1), "fim": date(2021, 6, 30)}
    assert ambar.meta["revogada"] is True
    v2 = ler_nota(depois / "tributacao" / "regra-tributo-onix-v2.md")
    assert v2.meta["vigencia"] == {"inicio": date(2016, 1, 1)}

    durante = materializar(FIXTURE, date(2019, 1, 2), destino=tmp_path, calendario=None)
    ambar = ler_nota(durante / "tributacao" / "regra-taxa-ambar.md")
    assert ambar.meta["vigencia"] == {"inicio": date(2018, 3, 1)}
    assert "2021" not in (durante / "tributacao" / "regra-taxa-ambar.md").read_text(encoding="utf-8")


def test_licao_com_politica_permissiva_sem_evidencia(tmp_path: Path) -> None:
    copia = materializar(FIXTURE, date(2015, 6, 15), _sempre, tmp_path, calendario=None)
    licao = ler_nota(copia / "licoes" / "licao-cautela-safira.md")
    assert dict(licao.meta) == {"tipo": "licao", "area": "risco", "tags": ["teste"], "conceitos": ["[[opcao-zeta]]"]}
    assert not (copia / "licoes" / "_evidencia").exists()
    assert not (copia / "licoes" / "README.md").exists()
    assert "- [[licao-cautela-safira]]" in ler_nota(copia / "00-mapa.md").corpo


def test_duas_materializacoes_do_mesmo_commit_e_d_sao_identicas(tmp_path: Path) -> None:
    a = materializar(FIXTURE, date(2017, 5, 2), destino=tmp_path / "a", calendario=None)
    b = materializar(FIXTURE, date(2017, 5, 2), destino=tmp_path / "b", calendario=None)
    arvore_a = {c.relative_to(a): c.read_bytes() for c in a.rglob("*") if c.is_file()}
    arvore_b = {c.relative_to(b): c.read_bytes() for c in b.rglob("*") if c.is_file()}
    assert arvore_a == arvore_b


# --- propriedade anti-lookahead ----------------------------------------------------------------------------------


def _ocultas(d: date) -> set[str]:
    """Nomes de toda nota fora da cópia em D, inclusive as do staging. Os `_modelos/` ficam de fora: o nome de um
    modelo é o `tipo` (`conceito`, `caso`), que a cópia traz em todo frontmatter; que eles não são copiados, o
    teste confere pelos arquivos."""
    notas = listar_notas(FIXTURE, incluir_staging=True)
    return {n.nome for n in notas if not visivel_em(n, d, raiz=FIXTURE)}


def _aliases_de_ocultas(ocultas: set[str]) -> set[str]:
    """Aliases dos links para notas ocultas e `aliases` do frontmatter das notas ocultas (exceto Diários)."""
    notas = listar_notas(FIXTURE, incluir_staging=True)
    dos_links = {lk.alias for n in notas for lk in n.links if lk.nome in ocultas and lk.alias}
    do_frontmatter = {
        alias
        for n in notas
        if n.nome in ocultas and n.meta.get("tipo") != "diario"
        for alias in n.meta.get("aliases", [])
    }
    return dos_links | do_frontmatter


_MARKDOWN = MarkdownIt("commonmark").enable("table")
_MARCADORES = " \t>|#-*+.,;:()[]—–0123456789"


def _fechamento(tokens: list[Token], abertura: int) -> int:
    """Índice do token que fecha o bloco aberto em `abertura`."""
    aberto = tokens[abertura]
    return next(
        j
        for j in range(abertura + 1, len(tokens))
        if tokens[j].nesting == -1 and tokens[j].level == aberto.level and tokens[j].tag == aberto.tag
    )


def _abertos_em(tokens: list[Token], i: int) -> list[int]:
    """Índices dos blocos que contêm o token `i`, do mais interno ao mais externo (pela profundidade dos tokens)."""
    abertos: list[int] = []
    nivel = tokens[i].level
    for j in range(i - 1, -1, -1):
        if tokens[j].nesting == 1 and tokens[j].level < nivel:
            abertos.append(j)
            nivel = tokens[j].level
    return abertos


def _contexto(tokens: list[Token], i: int) -> list[str]:
    """Textos do bloco do Markdown que o link no inline `i` contamina: o callout que o contém, o item de lista, a
    tabela (link no cabeçalho) ou a linha dela, a seção (título, dentro do bloco pai) ou o próprio parágrafo."""
    abertos = _abertos_em(tokens, i)
    tipos = {tokens[j].type: j for j in reversed(abertos)}  # para cada tipo, o bloco mais interno
    callouts = [
        j
        for j in abertos
        if tokens[j].type == "blockquote_open"
        and tokens[j + 2].type == "inline"
        and tokens[j + 2].content.startswith("[!")
    ]
    if callouts:
        inicio, fim = callouts[-1], _fechamento(tokens, callouts[-1])
    elif "list_item_open" in tipos:
        inicio = tipos["list_item_open"]
        fim = _fechamento(tokens, inicio)
    elif "thead_open" in tipos:
        inicio = tipos["table_open"]
        fim = _fechamento(tokens, inicio)
    elif "tr_open" in tipos:
        inicio = tipos["tr_open"]
        fim = _fechamento(tokens, inicio)
    elif tokens[i - 1].type == "heading_open":
        # Seção: até o próximo título de nível <= no mesmo bloco pai, ou o fechamento do pai (token mais raso).
        inicio, nivel, profundidade = i - 1, int(tokens[i - 1].tag[1:]), tokens[i - 1].level
        fim = next(
            (
                j
                for j in range(i + 1, len(tokens))
                if tokens[j].level < profundidade
                or (
                    tokens[j].type == "heading_open"
                    and tokens[j].level == profundidade
                    and int(tokens[j].tag[1:]) <= nivel
                )
            ),
            len(tokens),
        )
    else:
        inicio, fim = i, i + 1
    return [t.content for t in tokens[inicio:fim] if t.type == "inline"]


def _fragmentos_de_blocos_que_citam_ocultas(ocultas: set[str]) -> set[str]:
    """O texto de cada bloco do Markdown que cita nota oculta (docstring de `_contexto`), sem os links.

    Só trechos com 12 caracteres ou mais contam, para não acusar palavras soltas que a cópia usa em outro lugar.
    """
    fragmentos: set[str] = set()
    for nota in listar_notas(FIXTURE, incluir_staging=True):
        tokens = _MARKDOWN.parse(nota.corpo)
        for i, token in enumerate(tokens):
            if token.type != "inline" or not any(lk.nome in ocultas for lk in extrair_links(token.content)):
                continue
            for texto in _contexto(tokens, i):
                for linha in texto.split("\n"):
                    for parte in re.split(r"!?\[\[[^\]]*\]\]", linha):
                        parte = parte.strip(_MARCADORES)
                        if len(parte) >= 12:
                            fragmentos.add(parte.lower())
    return fragmentos


def test_fragmentos_cobrem_paragrafo_quebrado_secao_e_continuacao() -> None:
    """O detector da propriedade enxerga as formas da review: parágrafo em várias linhas, seção de título que é
    link e continuação preguiçosa de item."""
    fragmentos = _fragmentos_de_blocos_que_citam_ocultas(_ocultas(date(2015, 6, 15)))
    assert "quando os vendedores de volatilidade sumiram das mesas por semanas" in fragmentos
    assert "depois da fusão e as mineradoras perderam metade do valor" in fragmentos
    assert "sem comprador para o cobalto durante um trimestre" in fragmentos
    assert "o setor de extração inteiro parou" in fragmentos


@settings(max_examples=60, deadline=None)
@given(d=st.dates(min_value=date(2012, 1, 1), max_value=HOJE))
def test_propriedade_copia_nao_menciona_nota_oculta(d: date) -> None:
    ocultas = _ocultas(d)
    proibidos = {nome.lower() for nome in ocultas} | {alias.lower() for alias in _aliases_de_ocultas(ocultas)}
    fragmentos = _fragmentos_de_blocos_que_citam_ocultas(ocultas)
    with tempfile.TemporaryDirectory() as tmp:
        copia = materializar(FIXTURE, d, destino=Path(tmp), calendario=None)
        arquivos = [c for c in copia.rglob("*") if c.is_file()]
        visiveis = {n.nome for n in listar_notas(FIXTURE) if visivel_em(n, d)}
        assert {c.stem for c in arquivos if c.suffix == ".md"} == visiveis
        for arquivo in arquivos:
            relativo = arquivo.relative_to(copia).as_posix().lower()
            conteudo = "" if arquivo.suffix == ".png" else arquivo.read_text(encoding="utf-8").lower()
            texto = f"{relativo}\n{conteudo}"
            achados = sorted(p for p in proibidos if p in texto)
            assert not achados, f"{relativo} menciona notas ocultas em {d}: {achados}"
            restos = sorted(f for f in fragmentos if f in conteudo)
            assert not restos, f"{relativo} guarda texto de blocos que citam notas ocultas em {d}: {restos}"
        origem = json.loads((copia / ARQUIVO_ORIGEM).read_text(encoding="utf-8"))
        assert origem["d"] == d.isoformat()


# --- Vault real --------------------------------------------------------------------------------------------------


def _aprovadas_do_vault_real() -> list[str]:
    aprovadas = []
    for nota in listar_notas(VAULT_PADRAO):
        modelo = validar_nota(nota)
        if getattr(modelo, "status", None) == "aprovada" and modelo.tipo in {"conceito", "setor", "moc", "fonte"}:
            aprovadas.append(nota.caminho.relative_to(VAULT_PADRAO).as_posix())
    return sorted(aprovadas)


def test_vault_real_materializa(tmp_path: Path) -> None:
    copia = materializar(VAULT_PADRAO, date(2015, 6, 15), destino=tmp_path, calendario=None)
    notas = _notas_da_copia(copia)
    assert "00-mapa.md" in notas
    assert set(_aprovadas_do_vault_real()) <= set(notas)
    assert not any(n.startswith(("_lotes/", "_modelos/", "diario/", "licoes/")) for n in notas)
    origem = json.loads((copia / ARQUIVO_ORIGEM).read_text(encoding="utf-8"))
    git = subprocess.run(["git", "rev-parse", "HEAD:./"], cwd=VAULT_PADRAO, capture_output=True, text=True)
    assert origem["commit"] == (git.stdout.strip() if git.returncode == 0 else None)
    for relativo in notas:
        meta = ler_nota(copia / relativo).meta
        assert not {"lote", "status", "confianca"} & set(meta)


# --- CLI ---------------------------------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _base_sem_pregoes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A CLI lê os pregões da base de `MERCADO_DATA`: os testes nunca dependem da base real."""
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))


def _base_com_pregoes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pregoes: list[date]) -> None:
    df = pl.DataFrame({"data": pregoes})
    for ano in sorted({d.year for d in pregoes}):
        caminho = caminho_particao(tmp_path / "dados" / "parquet", "pregoes", ano)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        df.filter(pl.col("data").dt.year() == ano).write_parquet(caminho)


def test_cli_sem_pregoes_na_base_avisa_e_materializa(tmp_path: Path) -> None:
    r = runner.invoke(
        app, ["vault", "materializar", "--em", "2015-06-13", "--destino", str(tmp_path / "r"), "--vault", str(FIXTURE)]
    )
    assert r.exit_code == 0, r.output
    assert "não foi conferido que D é pregão" in r.stderr


def test_cli_d_que_nao_e_pregao_e_uso_invalido(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _base_com_pregoes(monkeypatch, tmp_path, [date(2015, 6, 12), date(2015, 6, 15)])
    destino = tmp_path / "r"
    args = ["vault", "materializar", "--destino", str(destino), "--vault", str(FIXTURE), "--em"]
    r = runner.invoke(app, [*args, "2015-06-13"])
    assert r.exit_code == 2
    assert "não é pregão" in r.stderr
    assert not destino.exists()
    r = runner.invoke(app, [*args, "2015-06-15"])
    assert r.exit_code == 0, r.output
    assert "aviso" not in r.stderr


def test_cli_d_antes_dos_pregoes_da_base_sai_com_erro(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _base_com_pregoes(monkeypatch, tmp_path, [date(2015, 6, 12), date(2015, 6, 15)])
    r = runner.invoke(
        app, ["vault", "materializar", "--em", "2014-06-13", "--destino", str(tmp_path / "r"), "--vault", str(FIXTURE)]
    )
    assert r.exit_code == 1
    assert "erro:" in r.stderr


def test_cli_materializa_e_imprime_o_caminho(tmp_path: Path) -> None:
    r = runner.invoke(
        app, ["vault", "materializar", "--em", "2015-06-15", "--destino", str(tmp_path), "--vault", str(FIXTURE)]
    )
    assert r.exit_code == 0, r.output
    copia = Path(r.stdout.strip())
    assert copia.parent == tmp_path
    assert (copia / ARQUIVO_ORIGEM).is_file()
    assert _notas_da_copia(copia) == sorted(SEMPRE + ["casos/caso-quimera-alfa.md"])


def test_cli_data_invalida_e_uso_invalido(tmp_path: Path) -> None:
    r = runner.invoke(app, ["vault", "materializar", "--em", "15/06/2015", "--destino", str(tmp_path)])
    assert r.exit_code == 2
    r = runner.invoke(app, ["vault", "materializar", "--destino", str(tmp_path)])
    assert r.exit_code == 2


def test_cli_vault_inexistente_sai_com_erro(tmp_path: Path) -> None:
    r = runner.invoke(
        app,
        ["vault", "materializar", "--em", "2015-06-15", "--destino", str(tmp_path), "--vault", str(tmp_path / "x")],
    )
    assert r.exit_code == 1
    assert "erro:" in r.output


def test_cli_vazamento_sai_com_erro_e_nao_grava(tmp_path: Path) -> None:
    raiz = tmp_path / "knowledge"
    (raiz / "derivativos").mkdir(parents=True)
    (raiz / "casos").mkdir()
    curada = "area: derivativos\ntags: [x]\nconfianca: alta\nstatus: aprovada\nlote: derivativos-001\n"
    fontes = "fontes:\n  - url: https://www.b3.com.br/x\n    consultado_em: 2026-10-01\n"
    (raiz / "derivativos" / "vega.md").write_text(
        f"---\ntipo: conceito\n{curada}{fontes}---\n\nComo na crise-futura.\n", encoding="utf-8"
    )
    (raiz / "casos" / "crise-futura.md").write_text(
        f"---\ntipo: caso\n{curada}{fontes}data_conhecimento: 2020-03-12\n---\n\nFato.\n", encoding="utf-8"
    )
    destino = tmp_path / "runs"
    r = runner.invoke(
        app, ["vault", "materializar", "--em", "2015-06-15", "--destino", str(destino), "--vault", str(raiz)]
    )
    assert r.exit_code == 1
    assert "crise-futura" in r.output
    assert not destino.exists()
