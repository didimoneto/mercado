"""Dashboard HTML de uma Rodada (`runs/backtest/<rodada>/dashboard.html`, RF-35, PRD "Experiência do Usuário").

Seções, nesta ordem: cabeçalho (Rodada, Split, período, configuração e o aviso de que é simulação e não
recomendação), o destaque `suspeita` (quando houver), métricas por Split, curva de patrimônio vs IBOV e CDI (e
BOVA11), drawdown, exposição, IR e custos por mês e a tabela de trades (filtro, ordenação e paginação em JS simples
embutido: o arquivo estático `trades.js` do pacote).

O dashboard é montado só a partir dos artefatos já gravados da Rodada (`relatorio.artefatos.ler_rodada`: `config.json`,
`metricas.json`, os Parquets): pode ser refeito a qualquer momento (`gerar_dashboard`), como faz a sanidade quando a
`suspeita` do `metricas.json` difere da que o dashboard mostra (a `<meta name="mercado:suspeita">`,
`dashboard_em_dia`). São artefatos da Rodada, não dados de mercado: nada aqui lê a base. As curvas e a exposição vêm
das mesmas funções de `backtest.metricas` que geram o `metricas.json` (`relatorio.figuras`, `metricas.serie_*`).

Autocontido e determinístico (ver `relatorio.pagina`): abre offline, sem servidor, e a mesma Rodada gera os mesmos
bytes. Tamanho: o plotly.js embutido tem ~4,8 MB; as curvas diárias de 2012 até hoje (~3.500 pregões) e milhares de
trades somam pouco além disso (teste com 5.000 pregões e 20.000 trades fica bem abaixo dos ~20 MB do PRD), então a
curva vai inteira, sem amostragem.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal

import plotly.graph_objects as go
import polars as pl

from mercado.arquivos import gravar_atomico
from mercado.backtest.conta import ZERO
from mercado.backtest.metricas import SerieExposicao, serie_exposicao
from mercado.backtest.relatorio.artefatos import DadosRodada, ler_rodada
from mercado.backtest.relatorio.figuras import HOVER_PCT, Curvas, curvas, figura_drawdown, figura_patrimonio
from mercado.backtest.relatorio.pagina import (
    ao_centavo,
    aviso_suspeita,
    documento,
    esc,
    fmt_data,
    html_da_figura,
    json_em_script,
    ler_metas,
    tabela_metricas,
)

ARQUIVO_DASHBOARD = "dashboard.html"
TRADES_POR_PAGINA = 50
META_SUSPEITA = "mercado:suspeita"
"""`<meta>` com a `suspeita` do `metricas.json` de quando o dashboard foi montado (vazio sem suspeita): a sanidade
compara com o `metricas.json` atual para saber se o dashboard ficou para trás (`dashboard_em_dia`)."""


def exposicao(posicoes: pl.DataFrame, patrimonio: pl.DataFrame) -> SerieExposicao:
    """A exposição bruta diária por classe e total (`metricas.serie_exposicao`; a média do total é
    `carteira.exposicao_media`) a partir dos Parquets de posições e patrimônio."""
    return serie_exposicao(
        patrimonio["data"].to_list(),
        patrimonio["patrimonio"].to_list(),
        posicoes.select("data", "classe", "valor").iter_rows(),
    )


# --- custos e IR por mês ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CustosIRMes:
    """Custos das execuções do mês; IRRF retido nas operações do mês (comum + day trade); DARF no mês do vencimento
    (o do último mês vence depois da Rodada: é o "IR a pagar no fim")."""

    mes: date
    custos: Decimal
    irrf: Decimal
    darf: Decimal


def custos_ir_por_mes(execucoes: pl.DataFrame, ir: pl.DataFrame) -> list[CustosIRMes]:
    custos: dict[date, Decimal] = defaultdict(lambda: ZERO)
    irrf: dict[date, Decimal] = defaultdict(lambda: ZERO)
    darf: dict[date, Decimal] = defaultdict(lambda: ZERO)
    for dia, custo in execucoes.select("data", "custo").iter_rows():
        custos[dia.replace(day=1)] += custo or ZERO
    for mes, irrf_comum, irrf_dt, valor_darf, vencimento in ir.select(
        "mes", "irrf_comum", "irrf_day_trade", "darf", "vencimento_darf"
    ).iter_rows():
        irrf[mes.replace(day=1)] += (irrf_comum or ZERO) + (irrf_dt or ZERO)
        if valor_darf:
            darf[vencimento.replace(day=1)] += valor_darf
    meses = sorted(set(custos) | {m for m, v in irrf.items() if v} | set(darf))
    return [CustosIRMes(m, custos[m], irrf[m], darf[m]) for m in meses]


# --- trades ----------------------------------------------------------------------------------------------------------

TipoColuna = Literal["texto", "data", "dinheiro", "pct", "int"]
COLUNAS_TRADES: tuple[tuple[str, str, TipoColuna], ...] = (
    ("id_tese", "Tese", "texto"),
    ("ativo", "Ativo", "texto"),
    ("instrumento", "Instrumento", "texto"),
    ("data_entrada", "Entrada", "data"),
    ("preco_entrada", "Preço entrada", "dinheiro"),
    ("data_saida", "Saída", "data"),
    ("preco_saida", "Preço saída", "dinheiro"),
    ("motivo_saida", "Motivo", "texto"),
    ("situacao", "Situação", "texto"),
    ("quantidade", "Qtd.", "int"),
    ("pregoes", "Pregões", "int"),
    ("valor_entrada", "Valor entrada", "dinheiro"),
    ("custos", "Custos", "dinheiro"),
    ("proventos", "Proventos", "dinheiro"),
    ("pnl_liquido", "P&L líquido", "dinheiro"),
    ("retorno", "Retorno", "pct"),
    ("mfe", "MFE", "pct"),
    ("mae", "MAE", "pct"),
    ("tese", "Texto da Tese", "texto"),
)
"""Colunas da tabela de trades (campo, rótulo, tipo para formatar e ordenar no JS); `situacao` = aberto/fechado."""


def dados_trades(trades: pl.DataFrame) -> dict[str, Any]:
    """Os trades como dados JSON da tabela: dinheiro ao centavo em texto (exato), razões em float, datas ISO."""
    linhas: list[list[object]] = []
    for t in trades.iter_rows(named=True):
        t = {**t, "situacao": "aberto" if t["aberto"] else "fechado"}
        linhas.append([_valor_json(t[campo], tipo) for campo, _, tipo in COLUNAS_TRADES])
    return {
        "colunas": [{"campo": c, "rotulo": r, "tipo": tipo} for c, r, tipo in COLUNAS_TRADES],
        "linhas": linhas,
        "por_pagina": TRADES_POR_PAGINA,
    }


def _valor_json(valor: object, tipo: TipoColuna) -> object:
    if valor is None:
        return None
    if tipo == "dinheiro" and isinstance(valor, Decimal):
        return f"{ao_centavo(valor):f}"
    if tipo == "data" and isinstance(valor, date):
        return valor.isoformat()
    if tipo == "pct" and isinstance(valor, float):
        return None if math.isnan(valor) else valor
    return valor


def _opcoes(valores: list[str | None]) -> str:
    return "".join(f'<option value="{esc(v)}">{esc(v)}</option>' for v in sorted({v for v in valores if v}))


def script_trades() -> str:
    """O JS da tabela de trades (`trades.js`, arquivo estático do pacote, sem template)."""
    texto = files(__name__.rpartition(".")[0]).joinpath("trades.js").read_text(encoding="utf-8")
    if "</script" in texto.lower():
        raise RuntimeError("trades.js não pode conter </script>")
    return texto


def secao_trades(trades: pl.DataFrame) -> str:
    """A tabela de trades: busca por texto (Tese, ativo), filtros de motivo, instrumento e situação, ordenação por
    coluna e paginação (`TRADES_POR_PAGINA`, que vai nos dados), feitas pelo `trades.js`. Os dados vão como JSON e
    entram na tabela por `textContent` (nunca como HTML)."""
    motivos = _opcoes(trades["motivo_saida"].to_list())
    instrumentos = _opcoes(trades["instrumento"].to_list())
    return f"""<section id="trades">
<h2>Trades ({trades.height})</h2>
<div class="controles">
<input id="trades-busca" type="search" placeholder="Buscar Tese ou ativo" aria-label="Buscar Tese ou ativo">
<select id="trades-motivo" aria-label="Motivo de saída"><option value="">Todos os motivos</option>{motivos}</select>
<select id="trades-instrumento" aria-label="Instrumento">
<option value="">Todos os instrumentos</option>{instrumentos}</select>
<select id="trades-situacao" aria-label="Situação"><option value="">Abertos e fechados</option>
<option value="fechado">Fechados</option><option value="aberto">Abertos no fim</option></select>
<button id="trades-anterior" type="button">‹ Anterior</button>
<span id="trades-info"></span>
<button id="trades-proxima" type="button">Próxima ›</button>
</div>
<div class="rolagem"><table id="trades-tabela"><thead><tr></tr></thead><tbody></tbody></table></div>
{json_em_script("trades-dados", dados_trades(trades))}
<script>{script_trades()}</script>
</section>"""


# --- figuras ---------------------------------------------------------------------------------------------------------


def figura_exposicao(c: Curvas, serie: SerieExposicao) -> go.Figure:
    fig = go.Figure()
    for classe, valores in serie.por_classe.items():
        fig.add_trace(go.Scatter(x=c.x, y=valores, name=classe, stackgroup="classes", hovertemplate=HOVER_PCT))
    fig.add_trace(go.Scatter(x=c.x, y=serie.total, name="total", line={"color": "#1f2328"}, hovertemplate=HOVER_PCT))
    fig.update_layout(
        title="Exposição bruta (Σ |valor das posições| / patrimônio)",
        yaxis={"tickformat": ".0%"},
        hovermode="x unified",
    )
    return fig


def figura_custos_ir(meses: list[CustosIRMes]) -> go.Figure:
    x = [m.mes.isoformat() for m in meses]
    fig = go.Figure()
    for nome, valores in (
        ("Custos", [float(m.custos) for m in meses]),
        ("IRRF", [float(m.irrf) for m in meses]),
        ("DARF (no vencimento)", [float(m.darf) for m in meses]),
    ):
        fig.add_trace(
            go.Bar(x=x, y=valores, name=nome, hovertemplate="%{x|%Y-%m}: R$ %{y:,.2f}<extra>%{fullData.name}</extra>")
        )
    fig.update_layout(
        title="Custos e IR por mês",
        barmode="group",
        yaxis_title="R$",
        xaxis={"tickformat": "%Y-%m"},
    )
    return fig


# --- página ----------------------------------------------------------------------------------------------------------


def montar_dashboard(dados: DadosRodada) -> str:
    """O HTML do dashboard da Rodada (ver o módulo)."""
    m = dados.metricas
    c = curvas(dados.patrimonio, dados.capital_inicial)
    meses = custos_ir_por_mes(dados.execucoes, dados.ir)
    figuras = [
        (
            "patrimonio",
            "Patrimônio vs IBOV e CDI",
            figura_patrimonio([("Carteira", c)], titulo="Patrimônio vs IBOV e CDI (base 1 no início)", com_bova11=True),
        ),
        ("drawdown", "Drawdown", figura_drawdown([("Drawdown", c)], [m.metrica_alvo.limite_drawdown])),
        ("exposicao", "Exposição", figura_exposicao(c, exposicao(dados.posicoes, dados.patrimonio))),
        ("custos-ir", "IR e custos por mês", figura_custos_ir(meses)),
    ]
    secoes = [
        f'<header id="cabecalho"><h1>Rodada {esc(dados.nome)}</h1>'
        f'<p class="sub">Split <strong>{esc(m.split)}</strong> · {fmt_data(m.inicio)} a {fmt_data(m.fim)} · '
        f"{m.pregoes} pregões · configuração {esc(dados.versao)}</p></header>",
        f'<section id="suspeita">{aviso_suspeita(m)}</section>' if m.suspeita is not None else "",
        f'<section id="metricas"><h2>Métricas do Split</h2><div class="rolagem">'
        f"{tabela_metricas([(m.split, m)])}</div></section>",
    ]
    for i, (id_, titulo, figura) in enumerate(figuras):
        secoes.append(
            f'<section id="{id_}"><h2>{esc(titulo)}</h2>'
            f"{html_da_figura(figura, f'grafico-{id_}', com_plotlyjs=i == 0)}</section>"
        )
    secoes.append(secao_trades(dados.trades))
    return documento(f"Rodada {dados.nome}", "\n".join(s for s in secoes if s), metas={META_SUSPEITA: m.suspeita or ""})


def gerar_dashboard(diretorio: Path) -> Path:
    """Grava (ou regrava) `dashboard.html` na Rodada em `diretorio` a partir dos artefatos dela e devolve o caminho."""
    return gravar_atomico(diretorio / ARQUIVO_DASHBOARD, montar_dashboard(ler_rodada(diretorio)), newline="\n")


_BYTES_CABECALHO = 16_384
"""Quanto do começo do `dashboard.html` basta para o `<head>` (menos de 4 KB; o plotly.js embutido vem depois)."""


def suspeita_no_dashboard(arquivo: Path) -> str | None:
    """A `suspeita` com que o `dashboard.html` foi montado ("" sem suspeita; None se o arquivo não traz a marca, como
    um dashboard anterior a ela ou corrompido). Lê só o começo do arquivo (`_BYTES_CABECALHO`), onde fica o `<head>`."""
    with arquivo.open("rb") as f:
        inicio = f.read(_BYTES_CABECALHO).decode("utf-8", errors="replace")
    fim = inicio.find("</head>")
    return ler_metas(inicio if fim < 0 else inicio[:fim]).get(META_SUSPEITA)


def dashboard_em_dia(diretorio: Path, suspeita: str | None) -> bool:
    """Se o `dashboard.html` da Rodada mostra a `suspeita` dada (a do `metricas.json`); False se ele não existe."""
    arquivo = diretorio / ARQUIVO_DASHBOARD
    return arquivo.is_file() and suspeita_no_dashboard(arquivo) == (suspeita or "")


def precisa_refazer(diretorio: Path, suspeita: str | None) -> bool:
    """Se a Rodada tem um `dashboard.html` que não mostra a `suspeita` dada (sem dashboard não há o que refazer)."""
    arquivo = diretorio / ARQUIVO_DASHBOARD
    return arquivo.is_file() and suspeita_no_dashboard(arquivo) != (suspeita or "")
