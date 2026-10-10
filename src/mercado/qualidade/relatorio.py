"""Relatório de qualidade de uma carga em markdown (`data/qualidade/<carga_id>.md`, legível no Obsidian).

Seções: frontmatter (para o Dataview), resumo, problemas por severidade, cobertura por fonte e ano, pregões por
ano, dados revisados/aproximados, conferência com o Yahoo, downloads e brutos usados (sha256 do conjunto de cada
fonte; a lista completa fica em `<carga_id>-brutos.csv` ao lado), tamanho da base e tempos. O texto depende só do
`ResultadoQualidade`: os mesmos dados dão o mesmo relatório.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING

import polars as pl

from mercado.problemas import Problema, Severidade, linha_de_problema
from mercado.qualidade.formato import numero, percentual, segundos, tamanho
from mercado.raw.armazem import LinhaManifesto, por_fonte

if TYPE_CHECKING:
    from mercado.qualidade.execucao import ResultadoQualidade

_TITULOS_SEVERIDADE = {
    Severidade.CRITICO: "Problemas críticos",
    Severidade.ALERTA: "Alertas",
    Severidade.INFORMATIVO: "Informativos",
}
_PIORES_PONTOS = 10  # maiores divergências listadas na conferência com o Yahoo


def _decimal(valor: float) -> str:
    return f"{valor:.6f}".replace(".", ",")


def digest_dos_brutos(brutos: Iterable[LinhaManifesto]) -> str:
    """sha256 do conjunto (`caminho<TAB>sha256` por linha, em ordem de caminho): um valor para comparar cargas."""
    texto = "".join(f"{b.caminho}\t{b.sha256}\n" for b in sorted(brutos, key=lambda b: b.caminho))
    return hashlib.sha256(texto.encode()).hexdigest()


def _tabela(cabecalho: Sequence[str], linhas: Iterable[Sequence[object]]) -> list[str]:
    def celula(valor: object) -> str:
        return str(valor).replace("|", "\\|")

    saida = ["| " + " | ".join(cabecalho) + " |", "|" + "|".join(" --- " for _ in cabecalho) + "|"]
    saida += ["| " + " | ".join(celula(v) for v in linha) + " |" for linha in linhas]
    return saida


def relatorio_markdown(resultado: ResultadoQualidade, lista_de_brutos: str) -> str:
    """O relatório completo; `lista_de_brutos` é o nome do CSV com todos os brutos usados (mesma pasta)."""
    secoes = [
        _frontmatter(resultado),
        [f"# Qualidade da base — carga {resultado.carga_id}"],
        _resumo(resultado),
        *(_problemas(resultado.problemas, s) for s in Severidade),
        _cobertura(resultado.cobertura),
        _pregoes(resultado.pregoes_por_ano),
        _marcados(resultado.qualidade_por_tabela),
        _conferencia(resultado),
        _downloads(resultado, lista_de_brutos),
        _tamanhos(resultado.tamanhos),
        _tempos(resultado.tempos),
    ]
    return "\n\n".join("\n".join(s) for s in secoes) + "\n"


def _frontmatter(r: ResultadoQualidade) -> list[str]:
    return [
        "---",
        "tipo: relatorio-qualidade",
        f"carga_id: {r.carga_id}",
        f"apta: {'true' if r.apta else 'false'}",
        f"ultimo_pregao: {r.ultimo_pregao.isoformat() if r.ultimo_pregao else 'null'}",
        f"gerado_em: {r.gerado_em.isoformat()}",
        f"criticos: {r.contagem(Severidade.CRITICO)}",
        f"alertas: {r.contagem(Severidade.ALERTA)}",
        f"informativos: {r.contagem(Severidade.INFORMATIVO)}",
        "---",
    ]


def _resumo(r: ResultadoQualidade) -> list[str]:
    criticos = r.contagem(Severidade.CRITICO)
    apta = "**sim**" if r.apta else f"**não** ({criticos} problema{_plural(criticos)} crítico{_plural(criticos)})"
    linhas = [
        "## Resumo",
        "",
        f"- Base apta: {apta}",
        f"- Último pregão: {r.ultimo_pregao.isoformat() if r.ultimo_pregao else 'nenhum'}",
        f"- Gerado em: {r.gerado_em.isoformat()}",
        f"- Problemas: críticos {criticos} · alertas {r.contagem(Severidade.ALERTA)} · "
        f"informativos {r.contagem(Severidade.INFORMATIVO)}",
        f"- Conferência com o Yahoo: {_resumo_conferencia(r)}",
    ]
    if "total" in r.tamanhos:
        linhas.append(f"- Tamanho da base: {tamanho(r.tamanhos['total'])}")
    if "total" in r.tempos:
        linhas.append(f"- Tempo da qualidade: {segundos(r.tempos['total'])}")
    return linhas


def _plural(n: int) -> str:
    return "" if n == 1 else "s"


def _resumo_conferencia(r: ResultadoQualidade) -> str:
    c = r.conferencia
    if c is None:
        return "não executada"
    if c.erro is not None:
        return f"indisponível ({c.erro})"
    fracao = c.fracao_dentro
    if fracao is None:
        return "sem pontos"
    veredito = "aprovada" if c.aprovada else "**reprovada**"
    return (
        f"{veredito}: {numero(c.dentro)} de {numero(c.pontos.height)} pontos ({percentual(fracao)}) com divergência "
        f"até {percentual(c.cfg.tolerancia)} (mínimo {percentual(c.cfg.fracao_minima, 0)})"
    )


def _problemas(problemas: Sequence[Problema], severidade: Severidade) -> list[str]:
    da_severidade = [p for p in problemas if p.severidade is severidade]
    linhas = [f"## {_TITULOS_SEVERIDADE[severidade]} ({len(da_severidade)})", ""]
    if not da_severidade:
        return [*linhas, "Nenhum."]
    return [*linhas, *(f"- {linha_de_problema(p)}" for p in da_severidade)]


def _cobertura(cobertura: pl.DataFrame) -> list[str]:
    linhas = ["## Cobertura por fonte e ano", "", "Linhas liberadas até o último pregão, pelo ano da partição.", ""]
    if cobertura.is_empty():
        return [*linhas, "Nenhuma linha na base."]
    anos = sorted(set(cobertura["ano"].to_list()))
    corpo = []
    for (tabela, fonte), grupo in cobertura.group_by("tabela", "fonte", maintain_order=True):
        por_ano = dict(grupo.select("ano", "linhas").iter_rows())
        corpo.append(
            [tabela, fonte, *(numero(por_ano[a]) if a in por_ano else "–" for a in anos), numero(sum(por_ano.values()))]
        )
    return [*linhas, *_tabela(["Tabela", "Fonte", *map(str, anos), "Total"], corpo)]


def _pregoes(por_ano: pl.DataFrame) -> list[str]:
    linhas = ["## Pregões por ano", ""]
    if por_ano.is_empty():
        return [*linhas, "Nenhum pregão."]
    corpo = [
        [ano, numero(n), primeiro.isoformat(), ultimo.isoformat(), "sim" if completo else "não"]
        for ano, n, primeiro, ultimo, completo in por_ano.iter_rows()
    ]
    return [*linhas, *_tabela(["Ano", "Pregões", "Primeiro", "Último", "Ano completo"], corpo)]


def _marcados(por_tabela: pl.DataFrame) -> list[str]:
    linhas = ["## Dados revisados e aproximados", ""]
    corpo = [
        [tabela, numero(total), numero(original), numero(revisado), numero(aproximado)]
        for tabela, total, original, revisado, aproximado in por_tabela.iter_rows()
        if total
    ]
    if not corpo:
        return [*linhas, "Nenhuma linha na base."]
    return [*linhas, *_tabela(["Tabela", "Linhas", "Original", "Revisado", "Aproximado"], corpo)]


def _conferencia(r: ResultadoQualidade) -> list[str]:
    linhas = ["## Conferência com o Yahoo", "", f"Resultado: {_resumo_conferencia(r)}."]
    c = r.conferencia
    if c is None or c.erro is not None:
        return linhas
    linhas += ["", f"- Tickers ({len(c.tickers)}): {', '.join(c.tickers) or 'nenhum'}"]
    if c.sem_dados:
        linhas.append(f"- Sem pregões em comum com o Yahoo: {', '.join(c.sem_dados)}")
    if c.pontos.is_empty():
        return linhas
    piores = c.piores().head(_PIORES_PONTOS)
    corpo = [
        [t, t1.isoformat(), t2.isoformat(), _decimal(rb), _decimal(ry), percentual(d, 2)]
        for t, t1, t2, rb, ry, d in piores.iter_rows()
    ]
    titulo = f"Maiores divergências ({len(corpo)}):"
    return [
        *linhas,
        "",
        titulo,
        "",
        *_tabela(["Ticker", "t1", "t2", "Razão base", "Razão Yahoo", "Divergência"], corpo),
    ]


def _downloads(r: ResultadoQualidade, lista_de_brutos: str) -> list[str]:
    linhas = ["## Downloads e brutos usados", ""]
    if r.downloads.is_empty():
        return [*linhas, "Manifesto vazio ou indisponível."]
    brutos_por_fonte = por_fonte(r.brutos)
    corpo = [
        [
            fonte,
            numero(brutos),
            tamanho(nbytes),
            numero(falhas),
            numero(ausentes),
            f"`{digest_dos_brutos(brutos_por_fonte.get(fonte, []))[:16]}`",
        ]
        for fonte, brutos, nbytes, falhas, ausentes in r.downloads.iter_rows()
    ]
    cabecalho = ["Fonte", "Brutos", "Tamanho", "Falhas pendentes", "Ausentes do disco", "sha256 do conjunto"]
    return [
        *linhas,
        *_tabela(cabecalho, corpo),
        "",
        f"sha256 de todos os brutos usados: `{digest_dos_brutos(r.brutos)}`. Lista completa (fonte, caminho, sha256, "
        f"bytes, data do download, carga): [{lista_de_brutos}]({lista_de_brutos}).",
    ]


def _tamanhos(tamanhos: dict[str, int]) -> list[str]:
    linhas = ["## Tamanho da base", ""]
    corpo = [[parte, tamanho(n)] for parte, n in tamanhos.items() if n or parte == "total"]
    return [*linhas, *_tabela(["Parte", "Tamanho"], corpo)]


def _tempos(tempos: dict[str, float]) -> list[str]:
    return ["## Tempos", "", *_tabela(["Etapa", "Tempo"], [[etapa, segundos(t)] for etapa, t in tempos.items()])]
