"""Peças comuns às páginas HTML de relatório (dashboard da Rodada e comparativo): o documento autocontido com o
aviso, as figuras Plotly, a tabela de métricas por Split, o destaque da `suspeita` e os formatos em pt-BR.

Autocontido (RF-35, techspec "Pontos de Integração"): o plotly.js vai embutido uma única vez (`include_plotlyjs=True`
na primeira figura da página, `False` nas outras), sem CSS, fonte ou script de fora; `referencias_externas` é a
guarda, que `documento` aplica a toda página (nenhum `src`/`href` para `http`, `https` ou `//`). Determinístico: cada
figura tem `div_id` fixo (o Plotly sortearia um uuid), o tema é explícito e nada vem do relógio do sistema; a mesma
Rodada gera os mesmos bytes.
"""

from __future__ import annotations

import html
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from html.parser import HTMLParser

import plotly.graph_objects as go
import plotly.io as pio

from mercado.backtest.metricas import Metricas
from mercado.regras.custos import CENTAVO

AVISO = (
    "Simulação para estudo: resultados passados simulados não garantem resultados futuros e não são recomendação "
    "de investimento."
)
CONFIG_PLOTLY = {"displaylogo": False, "responsive": True}
TEMA = "plotly_white"
VAZIO = "—"


# --- formatos (pt-BR) ------------------------------------------------------------------------------------------------


def fmt_num(valor: float | None, casas: int = 2) -> str:
    """`1234.5` → `1.234,50` (ponto de milhar, vírgula decimal)."""
    if valor is None:
        return VAZIO
    return _pt_br(f"{valor:,.{casas}f}")


def fmt_pct(valor: float | None, casas: int = 2) -> str:
    """Fração em %: `0.1234` → `12,34%`."""
    return VAZIO if valor is None else fmt_num(valor * 100, casas) + "%"


def ao_centavo(valor: Decimal) -> Decimal:
    """Dinheiro como os relatórios o mostram: ao centavo, meio para cima."""
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def fmt_reais(valor: Decimal | None) -> str:
    """`-1234.5` → `-R$ 1.234,50` (`ao_centavo`)."""
    if valor is None:
        return VAZIO
    centavos = ao_centavo(valor)
    sinal = "-" if centavos < 0 else ""
    return f"{sinal}R$ {_pt_br(f'{abs(centavos):,.2f}')}"


def fmt_int(valor: int | None) -> str:
    return VAZIO if valor is None else _pt_br(f"{valor:,d}")


def fmt_data(valor: date | None) -> str:
    return VAZIO if valor is None else valor.isoformat()


def _pt_br(texto: str) -> str:
    return texto.replace(",", "\0").replace(".", ",").replace("\0", ".")


# --- métricas por Split ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class LinhaMetrica:
    grupo: str
    rotulo: str
    valor: Callable[[Metricas], str]
    viola: Callable[[Metricas], bool] = lambda _m: False
    """Destaca a célula (ex.: drawdown acima do limite da Métrica-alvo)."""


LINHAS_METRICAS: tuple[LinhaMetrica, ...] = (
    LinhaMetrica("Métrica-alvo", "Sharpe sobre o CDI", lambda m: fmt_num(m.metrica_alvo.valor)),
    LinhaMetrica(
        "Métrica-alvo",
        "Drawdown máximo",
        lambda m: fmt_pct(m.metrica_alvo.drawdown_maximo),
        viola=lambda m: m.metrica_alvo.violacao_drawdown,
    ),
    LinhaMetrica("Métrica-alvo", "Limite de drawdown", lambda m: fmt_pct(m.metrica_alvo.limite_drawdown)),
    LinhaMetrica("Período", "Início", lambda m: fmt_data(m.inicio)),
    LinhaMetrica("Período", "Fim", lambda m: fmt_data(m.fim)),
    LinhaMetrica("Período", "Pregões", lambda m: fmt_int(m.pregoes)),
    LinhaMetrica("Carteira", "Capital inicial", lambda m: fmt_reais(m.carteira.capital_inicial)),
    LinhaMetrica("Carteira", "Patrimônio final", lambda m: fmt_reais(m.carteira.patrimonio_final)),
    LinhaMetrica("Carteira", "Retorno total", lambda m: fmt_pct(m.carteira.retorno_total)),
    LinhaMetrica("Carteira", "Retorno anualizado", lambda m: fmt_pct(m.carteira.retorno_anualizado)),
    LinhaMetrica("Carteira", "Volatilidade anual", lambda m: fmt_pct(m.carteira.volatilidade)),
    LinhaMetrica("Carteira", "Sortino", lambda m: fmt_num(m.carteira.sortino)),
    LinhaMetrica(
        "Carteira",
        "Drawdown (pico → vale)",
        lambda m: f"{fmt_data(m.carteira.drawdown_pico)} → {fmt_data(m.carteira.drawdown_vale)}",
    ),
    LinhaMetrica("Carteira", "Duração do drawdown (pregões)", lambda m: fmt_int(m.carteira.drawdown_duracao_pregoes)),
    LinhaMetrica("Carteira", "Exposição média", lambda m: fmt_pct(m.carteira.exposicao_media)),
    LinhaMetrica("Carteira", "Turnover anual", lambda m: fmt_num(m.carteira.turnover_anual)),
    LinhaMetrica("Benchmarks", "CDI acumulado", lambda m: fmt_pct(m.benchmarks.cdi_acumulado)),
    LinhaMetrica("Benchmarks", "Carteira − CDI", lambda m: fmt_pct(m.benchmarks.vs_cdi)),
    LinhaMetrica("Benchmarks", "IBOV", lambda m: fmt_pct(m.benchmarks.ibov)),
    LinhaMetrica("Benchmarks", "Carteira − IBOV", lambda m: fmt_pct(m.benchmarks.vs_ibov)),
    LinhaMetrica("Benchmarks", "BOVA11", lambda m: fmt_pct(m.benchmarks.bova11)),
    LinhaMetrica("Benchmarks", "Carteira − BOVA11", lambda m: fmt_pct(m.benchmarks.vs_bova11)),
    LinhaMetrica("Trades", "Fechados", lambda m: fmt_int(m.trades.fechados)),
    LinhaMetrica("Trades", "Abertos no fim", lambda m: fmt_int(m.trades.abertos_no_fim)),
    LinhaMetrica("Trades", "Hit rate", lambda m: fmt_pct(m.trades.hit_rate)),
    LinhaMetrica("Trades", "Payoff", lambda m: fmt_num(m.trades.payoff)),
    LinhaMetrica("Trades", "Expectativa por trade", lambda m: fmt_reais(m.trades.expectativa)),
    LinhaMetrica("Trades", "Retorno médio por trade", lambda m: fmt_pct(m.trades.expectativa_retorno)),
    LinhaMetrica("Trades", "Alvo antes do stop", lambda m: fmt_pct(m.trades.alvo_antes_do_stop)),
    LinhaMetrica("Trades", "MFE médio", lambda m: fmt_pct(m.trades.mfe_medio)),
    LinhaMetrica("Trades", "MAE médio", lambda m: fmt_pct(m.trades.mae_medio)),
    LinhaMetrica("Trades", "Day trades", lambda m: fmt_int(m.trades.day_trades)),
    LinhaMetrica(
        "Trades",
        "Motivos de saída",
        lambda m: ", ".join(f"{k}: {v}" for k, v in sorted(m.trades.motivos_saida.items())) or VAZIO,
    ),
    LinhaMetrica("Custos e IR", "Custos", lambda m: fmt_reais(m.custos_ir.custos)),
    LinhaMetrica("Custos e IR", "IR pago", lambda m: fmt_reais(m.custos_ir.ir_pago)),
    LinhaMetrica("Custos e IR", "IR retido no JCP", lambda m: fmt_reais(m.custos_ir.ir_retido_jcp)),
    LinhaMetrica("Custos e IR", "IR a pagar no fim", lambda m: fmt_reais(m.custos_ir.ir_a_pagar_no_fim)),
    LinhaMetrica(
        "Custos e IR", "Patrimônio final líquido de IR", lambda m: fmt_reais(m.custos_ir.patrimonio_final_liquido_ir)
    ),
    LinhaMetrica("Custos e IR", "Retorno total líquido de IR", lambda m: fmt_pct(m.custos_ir.retorno_total_liquido_ir)),
    LinhaMetrica("Ordens", "Recebidas", lambda m: fmt_int(m.ordens.recebidas)),
    LinhaMetrica(
        "Ordens", "Recusadas", lambda m: f"{fmt_int(m.ordens.recusadas)} ({fmt_pct(m.ordens.taxa_recusadas)})"
    ),
    LinhaMetrica(
        "Ordens",
        "Não executadas",
        lambda m: f"{fmt_int(m.ordens.nao_executadas)} ({fmt_pct(m.ordens.taxa_nao_executadas)})",
    ),
    LinhaMetrica("Ordens", "Execuções", lambda m: fmt_int(m.ordens.execucoes)),
    LinhaMetrica("Saúde", "Opções marcadas por modelo", lambda m: fmt_int(m.saude.opcoes_marcadas_por_modelo)),
    LinhaMetrica("Saúde", "Leituras do painel", lambda m: fmt_int(m.saude.leituras_painel)),
)
"""As linhas da tabela de métricas (rótulo, valor formatado e destaque), na ordem de exibição."""


def tabela_metricas(colunas: Sequence[tuple[str, Metricas]]) -> str:
    """A tabela de métricas com uma coluna por (rótulo, métricas): o Split da Rodada no dashboard, cada Rodada no
    comparativo. Linhas agrupadas como em `LINHAS_METRICAS`; a violação de drawdown fica destacada."""
    cabecalho = "".join(f"<th>{esc(rotulo)}</th>" for rotulo, _ in colunas)
    linhas: list[str] = [f'<table class="metricas"><thead><tr><th>Métrica</th>{cabecalho}</tr></thead><tbody>']
    grupo = None
    for linha in LINHAS_METRICAS:
        if linha.grupo != grupo:
            grupo = linha.grupo
            linhas.append(f'<tr class="grupo"><th colspan="{len(colunas) + 1}">{esc(grupo)}</th></tr>')
        celulas = "".join(
            f'<td class="viola">{esc(linha.valor(m))}</td>' if linha.viola(m) else f"<td>{esc(linha.valor(m))}</td>"
            for _, m in colunas
        )
        linhas.append(f"<tr><th>{esc(linha.rotulo)}</th>{celulas}</tr>")
    linhas.append("</tbody></table>")
    return "\n".join(linhas)


def aviso_suspeita(metricas: Metricas, rotulo: str | None = None) -> str:
    """O destaque da Rodada `suspeita` (sanidade fora da tolerância ou base não apta); vazio sem suspeita."""
    if metricas.suspeita is None:
        return ""
    quem = "" if rotulo is None else f" {esc(rotulo)}"
    return (
        f'<div class="suspeita" role="alert"><strong>RODADA SUSPEITA{quem}:</strong> {esc(metricas.suspeita)}. '
        "Os resultados não devem ser usados para comparar Versões até a sanidade aprovar.</div>"
    )


# --- figuras e documento ---------------------------------------------------------------------------------------------


def html_da_figura(figura: go.Figure, div_id: str, *, com_plotlyjs: bool) -> str:
    """A `<div>` da figura com id fixo (determinística). `com_plotlyjs` embute o plotly.js (`include_plotlyjs=True`):
    só na primeira figura da página."""
    # Título no topo e a legenda (horizontal) logo abaixo dele, acima do gráfico: com várias Rodadas a legenda
    # quebra em linhas e não pode cobrir o título nem o eixo de datas/rangeslider.
    figura.update_layout(
        template=TEMA,
        margin={"t": 120},
        title={"y": 0.98, "yanchor": "top"},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
    )
    texto: str = pio.to_html(
        figura,
        full_html=False,
        include_plotlyjs=com_plotlyjs,
        div_id=div_id,
        config=CONFIG_PLOTLY,
        default_height="480px",
    )
    return texto


def json_em_script(id_: str, dados: object) -> str:
    """Dados para o JS da página num `<script type="application/json">` (texto, nunca HTML: `</` é escapado)."""
    texto = json.dumps(dados, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    texto = texto.replace("</", "<\\/").replace("<!--", "<\\!--")
    return f'<script type="application/json" id="{esc(id_)}">{texto}</script>'


def esc(texto: str) -> str:
    return html.escape(texto, quote=True)


_CSS = """
:root { --texto: #1f2328; --fundo: #ffffff; --suave: #f6f8fa; --borda: #d0d7de; --alerta: #b42318;
        --alerta-fundo: #fef3f2; --aviso-fundo: #fff8e1; --aviso-borda: #e0b400; }
* { box-sizing: border-box; }
body { margin: 0; padding: 16px; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
       color: var(--texto); background: var(--fundo); line-height: 1.4; }
main { max-width: 1280px; margin: 0 auto; }
h1 { font-size: 1.5rem; margin: 0 0 4px; }
h2 { font-size: 1.15rem; margin: 28px 0 8px; border-bottom: 1px solid var(--borda); padding-bottom: 4px; }
.sub { color: #57606a; margin: 0 0 12px; }
.aviso { background: var(--aviso-fundo); border: 1px solid var(--aviso-borda); border-radius: 6px; padding: 8px 12px; }
.suspeita { background: var(--alerta-fundo); border: 2px solid var(--alerta); color: var(--alerta);
            border-radius: 6px; padding: 12px 16px; margin: 12px 0; font-size: 1.05rem; }
table { border-collapse: collapse; font-size: 0.9rem; }
th, td { border: 1px solid var(--borda); padding: 4px 8px; text-align: left; vertical-align: top; }
thead th { background: var(--suave); position: sticky; top: 0; }
tr.grupo th { background: var(--suave); font-weight: 600; }
td.viola { color: var(--alerta); font-weight: 700; background: var(--alerta-fundo); }
.rolagem { overflow-x: auto; }
.controles { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 8px 0; }
.controles input, .controles select, .controles button { font: inherit; padding: 4px 8px; }
th.ordenavel { cursor: pointer; user-select: none; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
.vazio { color: #57606a; font-style: italic; }
"""


def documento(titulo: str, corpo: str, *, metas: Mapping[str, str] | None = None) -> str:
    """A página inteira (HTML5, UTF-8), com o aviso de simulação no cabeçalho de toda página de relatório e as
    `<meta name content>` de `metas` no `<head>`. `RuntimeError` se a página buscaria algo fora do arquivo
    (`referencias_externas`): a guarda vale para toda página de relatório."""
    extras = "".join(f'<meta name="{esc(k)}" content="{esc(v)}">\n' for k, v in (metas or {}).items())
    pagina = (
        "<!DOCTYPE html>\n"
        '<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"{extras}<title>{esc(titulo)}</title>\n<style>{_CSS}</style>\n</head>\n<body>\n<main>\n"
        f'<p class="aviso" id="aviso"><strong>Aviso:</strong> {esc(AVISO)}</p>\n'
        f"{corpo}\n</main>\n</body>\n</html>\n"
    )
    if externas := referencias_externas(pagina):
        raise RuntimeError(f"página {titulo!r} com referências externas: {externas}")
    return pagina


class _Referencias(HTMLParser):
    _ATRIBUTOS = frozenset({"src", "href", "data", "action", "poster", "srcset"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.externas: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for nome, valor in attrs:
            if nome in self._ATRIBUTOS and valor and valor.strip().lower().startswith(("http:", "https:", "//")):
                self.externas.append(valor.strip())


class _Metas(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.metas: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "meta":
            return
        atributos = dict(attrs)
        nome, conteudo = atributos.get("name"), atributos.get("content")
        if nome is not None and conteudo is not None:
            self.metas[nome] = conteudo


def ler_metas(texto_html: str) -> dict[str, str]:
    """As `<meta name content>` da página (o inverso das `metas` de `documento`: `ler_metas(documento(..., metas=X))`
    traz X). Aceita um trecho (ex.: só o começo do arquivo, com o `<head>`)."""
    leitor = _Metas()
    leitor.feed(texto_html)
    leitor.close()
    return leitor.metas


def referencias_externas(texto_html: str) -> list[str]:
    """Os `src`/`href` (e afins) que buscariam algo fora do arquivo; vazio numa página autocontida. O plotly.js tem
    URLs dentro do código (documentação), que não são requisições: só os atributos das tags contam."""
    leitor = _Referencias()
    leitor.feed(texto_html)
    leitor.close()
    return leitor.externas
