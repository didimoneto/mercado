"""Dashboard comparativo entre Rodadas/Versões (RF-36, `mercado backtest comparar <rodada> <rodada> …`).

Métricas lado a lado (uma coluna por Rodada, as mesmas linhas do dashboard da Rodada, `relatorio.pagina`) e curvas
sobrepostas (as figuras de `relatorio.figuras`, as mesmas do dashboard): patrimônio em base 1 no início de cada Rodada
e drawdown (com uma linha por limite distinto das Rodadas), no eixo de datas (Rodadas de Splits ou períodos diferentes
ficam cada uma no seu trecho), mais o CDI e o IBOV de cada período distinto, tracejados. Rodada `suspeita` e violação
de drawdown ficam destacadas.

Lido dos artefatos gravados (`artefatos.ler_rodada`); autocontido, sem requisição externa e determinístico (a mesma
lista de Rodadas gera os mesmos bytes). O arquivo padrão fica em `<runs>/comparativos/` (um diretório sem
`config.json`, então não é tomado por Rodada) com o nome derivado das Rodadas comparadas, na ordem dada.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path

from mercado.arquivos import gravar_atomico
from mercado.backtest.relatorio.artefatos import DadosRodada, ler_rodada
from mercado.backtest.relatorio.figuras import curvas, figura_drawdown, figura_patrimonio
from mercado.backtest.relatorio.pagina import (
    aviso_suspeita,
    documento,
    esc,
    fmt_data,
    html_da_figura,
    tabela_metricas,
)

DIR_COMPARATIVOS = "comparativos"
MINIMO_RODADAS = 2


class ComparacaoInvalida(ValueError):
    """Menos de duas Rodadas, ou a mesma Rodada repetida."""


def rotulo(dados: DadosRodada) -> str:
    """Como a Rodada aparece no comparativo: o nome e a configuração (a Versão)."""
    return f"{dados.nome} ({dados.versao})"


def nome_do_comparativo(nomes: Sequence[str]) -> str:
    """`comparativo-<12 hex>.html`, do hash dos nomes das Rodadas na ordem dada."""
    chave = "\n".join(nomes)
    return f"comparativo-{hashlib.sha256(chave.encode()).hexdigest()[:12]}.html"


def montar_comparativo(rodadas: Sequence[DadosRodada]) -> str:
    """O HTML do comparativo das `rodadas` (na ordem dada)."""
    nomes = [r.nome for r in rodadas]
    if len(rodadas) < MINIMO_RODADAS:
        raise ComparacaoInvalida(f"comparar pede ao menos {MINIMO_RODADAS} Rodadas (recebeu {len(rodadas)})")
    if len(set(nomes)) != len(nomes):
        raise ComparacaoInvalida(f"Rodada repetida na comparação: {nomes}")
    com_curvas = [(rotulo(r), curvas(r.patrimonio, r.capital_inicial)) for r in rodadas]
    patrimonios = figura_patrimonio(
        com_curvas, titulo="Patrimônio (base 1 no início de cada Rodada) vs CDI e IBOV", com_bova11=False
    )
    drawdowns = figura_drawdown(com_curvas, (r.metricas.metrica_alvo.limite_drawdown for r in rodadas))
    itens = "".join(
        f"<li><strong>{esc(r.nome)}</strong>: Split {esc(r.metricas.split)}, {fmt_data(r.metricas.inicio)} a "
        f"{fmt_data(r.metricas.fim)}, configuração {esc(r.versao)}</li>"
        for r in rodadas
    )
    splits = sorted({r.metricas.split for r in rodadas})
    mistura = (
        f'<p class="aviso">Rodadas de Splits diferentes ({esc(", ".join(splits))}): os períodos não se sobrepõem; '
        "compare as métricas, não o desenho das curvas.</p>"
        if len(splits) > 1
        else ""
    )
    suspeitas = "".join(aviso_suspeita(r.metricas, r.nome) for r in rodadas)
    corpo = "\n".join(
        s
        for s in (
            f'<header id="cabecalho"><h1>Comparativo de {len(rodadas)} Rodadas</h1><ul class="sub">{itens}</ul>'
            f"{mistura}</header>",
            f'<section id="suspeita">{suspeitas}</section>' if suspeitas else "",
            '<section id="metricas"><h2>Métricas lado a lado</h2><div class="rolagem">'
            f"{tabela_metricas([(rotulo(r), r.metricas) for r in rodadas])}</div></section>",
            '<section id="patrimonio"><h2>Patrimônio</h2>'
            f"{html_da_figura(patrimonios, 'grafico-patrimonio', com_plotlyjs=True)}</section>",
            '<section id="drawdown"><h2>Drawdown</h2>'
            f"{html_da_figura(drawdowns, 'grafico-drawdown', com_plotlyjs=False)}</section>",
        )
        if s
    )
    return documento(f"Comparativo de {len(rodadas)} Rodadas", corpo)


def gerar_comparativo(diretorios: Sequence[Path], destino: Path | None = None, *, runs: Path | None = None) -> Path:
    """Grava o comparativo das Rodadas em `diretorios` (na ordem dada) em `destino` ou, sem ele, em
    `<runs>/comparativos/<nome_do_comparativo>` (`runs` padrão: a pasta acima da primeira Rodada). Levanta
    `artefatos.RodadaIlegivel` para um diretório que não é Rodada e `ComparacaoInvalida`."""
    rodadas = [ler_rodada(d) for d in diretorios]
    pagina = montar_comparativo(rodadas)
    if destino is None:
        base = runs if runs is not None else diretorios[0].parent
        destino = base / DIR_COMPARATIVOS / nome_do_comparativo([r.nome for r in rodadas])
    return gravar_atomico(destino, pagina, newline="\n")
