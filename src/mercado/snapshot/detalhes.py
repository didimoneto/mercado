"""Os arquivos de detalhe do Snapshot, cada um ≤ `gerar.ORCAMENTO_DETALHE` tokens aproximados:

- `macro.md` (`macro_md`): as séries macro recentes, o Focus (último e 4 semanas antes) e a curva do Tesouro;
- `carteira.md` (`carteira_md`): o quadro das Regras de risco e cada posição em detalhe, com a Tese;
- `eventos.md` (`eventos_md`): Eventos (IPE) das companhias do Universo e da carteira nos últimos
  `leitura.PREGOES_EVENTOS` pregões, proventos recentes e anunciados, vencimentos de opções;
- `ativos/<TICKER>.md` (`ativo_md`): técnicos, fundamentos, proventos, histórico diário de `PREGOES_DIARIOS` pregões
  e semanal até `PREGOES_SEMANAIS`, em preços ajustados pelos proventos conhecidos em D.

As listas longas (Eventos, proventos) são cortadas por `LIMITE_*` caracteres com uma linha de aviso. A curva do
Tesouro mostra o prazo em anos, não a data de vencimento (que seria uma data posterior a D). Os títulos das seções
em que uma data conhecida em D pode aparecer vêm de `snapshot.secoes` (contrato com `snapshot.conhecidas`).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal

import polars as pl

from mercado.snapshot import formato as f
from mercado.snapshot import secoes
from mercado.snapshot.celulas import cdi_anual, como_float, por_ticker
from mercado.snapshot.conta import CONVICCAO_MAXIMA, ContaView, PosicaoView
from mercado.snapshot.leitura import (
    PREGOES_EVENTOS,
    Agenda,
    Dados,
    Macro,
    Mercado,
    Selecao,
    inicio_janela,
)
from mercado.snapshot.opcoes import PREGOES_NEGOCIO_OPCOES
from mercado.snapshot.tabelas import CABECALHO_PROVENTOS, focus_tabela, prazo_anos, proventos_linhas

PREGOES_DIARIOS = 63
PREGOES_SEMANAIS = 252
LIMITE_EVENTOS = 4500
"""Caracteres da tabela de Eventos de `eventos.md` (os mais recentes primeiro; o resto vira um aviso)."""
LIMITE_PROVENTOS = 2000
"""Caracteres da tabela de proventos de `eventos.md`."""
LIMITE_PROVENTOS_ATIVO = 900
"""Caracteres da tabela de proventos de cada `ativos/<TICKER>.md`."""
ANOS_FOCUS_DETALHE = 3
"""O Focus de `macro.md` mostra o ano de D e os seguintes até este número de anos depois."""

SERIES_MACRO_DETALHE: tuple[tuple[str, str, int, Callable[[Decimal], str]], ...] = (
    # (série, rótulo, quantos pontos mais recentes, formato do valor)
    ("cdi", "CDI (% ao dia; a.a. equivalente)", 10, lambda v: f"{f.num(v, 6)} ({f.pct(cdi_anual(v), 2)} a.a.)"),
    ("selic_meta", "Selic meta (% a.a., decisões do Copom)", 8, lambda v: f.num(v, 2)),
    ("ipca", "IPCA (% no mês)", 13, lambda v: f.num(v, 2)),
    ("ptax_venda", "PTAX venda (R$/US$)", 10, lambda v: f.num(v, 4)),
    ("pib_var_trimestral", "PIB (% no trimestre)", 6, lambda v: f.num(v, 1)),
    ("desemprego_movel", "Desemprego (% trimestre móvel)", 6, lambda v: f.num(v, 1)),
)

TECNICOS_ROTULOS: tuple[tuple[str, str, Callable[[float | None], str]], ...] = (
    ("mm21", "Média móvel 21", lambda v: f.num(v)),
    ("mm50", "Média móvel 50", lambda v: f.num(v)),
    ("mm200", "Média móvel 200", lambda v: f.num(v)),
    ("ret_1m", "Retorno 1 mês (21 pregões)", lambda v: f.pct_sinal(v)),
    ("ret_3m", "Retorno 3 meses (63)", lambda v: f.pct_sinal(v)),
    ("ret_6m", "Retorno 6 meses (126)", lambda v: f.pct_sinal(v)),
    ("ret_12m", "Retorno 12 meses (252)", lambda v: f.pct_sinal(v)),
    ("rsi14", "RSI 14", lambda v: f.num(v, 1)),
    ("atr14", "ATR 14", lambda v: f.num(v)),
    ("atr14_pct", "ATR 14 (% do fechamento)", lambda v: f.pct(v, 2)),
    ("vol21", "Volatilidade 21 (a.a.)", lambda v: f.pct(v)),
    ("vol63", "Volatilidade 63 (a.a.)", lambda v: f.pct(v)),
    ("dist_max_52s", "Distância da máxima de 52 semanas", lambda v: f.pct_sinal(v)),
    ("dist_min_52s", "Distância da mínima de 52 semanas", lambda v: f.pct_sinal(v)),
    ("volume_relativo", "Volume relativo (D / média 21)", lambda v: f.num(v)),
    ("beta252", "Beta 252 vs IBOV", lambda v: f.num(v)),
)

FUNDAMENTOS_ROTULOS: tuple[tuple[str, str, Callable[[float | None], str]], ...] = (
    ("valor_mercado", "Valor de mercado (R$ mi)", lambda v: f.milhoes(v)),
    ("receita_ttm", "Receita 12m (R$ mi)", lambda v: f.milhoes(v)),
    ("ebitda_ttm", "EBITDA 12m (R$ mi)", lambda v: f.milhoes(v)),
    ("lucro_ttm", "Lucro 12m (R$ mi)", lambda v: f.milhoes(v)),
    ("patrimonio_liquido", "Patrimônio líquido (R$ mi)", lambda v: f.milhoes(v)),
    ("divida_liquida", "Dívida líquida (R$ mi)", lambda v: f.milhoes(v)),
    ("p_l", "P/L", lambda v: f.num(v, 1)),
    ("p_vp", "P/VP", lambda v: f.num(v)),
    ("ev_ebitda", "EV/EBITDA", lambda v: f.num(v, 1)),
    ("roe", "ROE", lambda v: f.pct(v)),
    ("roic", "ROIC", lambda v: f.pct(v)),
    ("margem_bruta", "Margem bruta", lambda v: f.pct(v)),
    ("margem_liquida", "Margem líquida", lambda v: f.pct(v)),
    ("divida_liquida_ebitda", "Dívida líquida / EBITDA", lambda v: f.num(v)),
    ("dy_12m", "Dividend yield 12m", lambda v: f.pct(v)),
)

# --- macro.md ------------------------------------------------------------------------------------------------------


def macro_md(d: date, macro: Macro) -> str:
    linhas = f.cabecalho(f"Macro em {f.data(d)}", d)
    for serie, rotulo, n, fmt in SERIES_MACRO_DETALHE:
        ultimos = macro.ultimos(serie, n)
        linhas += [f"## {rotulo}", ""]
        if not ultimos:
            linhas += ["Nada divulgado até D.", ""]
            continue
        linhas += [f.tabela(["Referência", "Valor"], [[f.data(ref), fmt(v)] for ref, v in reversed(ultimos)]), ""]
    ipca = macro.ipca_12m()
    if ipca is not None:
        linhas += [f"IPCA acumulado em 12 meses até {ipca[0].strftime('%Y-%m')}: {f.pct(ipca[1], 2)}.", ""]
    linhas += ["## Focus (medianas)", ""]
    anos = sorted({str(a) for a in macro.focus["data_referencia"].to_list()}) if not macro.focus.is_empty() else []
    anos = [a for a in anos if a.isdigit() and d.year <= int(a) <= d.year + ANOS_FOCUS_DETALHE]
    focus = focus_tabela(macro, anos) if anos else None
    linhas += [focus or "Sem Focus até D.", ""]
    linhas += ["## Curva do Tesouro (taxa de compra)", ""]
    if macro.curva.is_empty() or macro.data_curva is None:
        linhas += ["Sem curva até D.", ""]
    else:
        ref = macro.data_curva
        linhas += [
            f"Data: {f.data(ref)}. Prazo em anos até o vencimento.",
            "",
            f.tabela(
                ["Título", "Prazo (anos)", "Taxa (% a.a.)"],
                [
                    [str(r["titulo"]), prazo_anos(r["vencimento"], ref), f.num(como_float(r["taxa_compra"]), 2)]
                    for r in macro.curva.iter_rows(named=True)
                ],
            ),
            "",
        ]
    return f.documento(linhas)


# --- carteira.md ---------------------------------------------------------------------------------------------------


def _gatilho(p: PosicaoView) -> str:
    return "prêmio" if p.referencia_gatilho == "premio" else "objeto"


def _quadro_risco(conta: ContaView) -> str:
    r = conta.risco
    return f.tabela(
        ["Item", "Valor"],
        [
            ["Patrimônio (R$)", f.reais(r.patrimonio)],
            ["Caixa (R$)", f.reais(r.caixa)],
            ["Caixa reservado por opções vendidas (R$)", f.reais(r.caixa_reservado)],
            ["Caixa livre (R$)", f.reais(r.caixa_livre)],
            ["IR a pagar (R$)", f.reais(r.ir_a_pagar)],
            ["Exposição bruta em ações (R$)", f.reais(r.exposicao_bruta)],
            ["Exposição bruta (% do patrimônio)", f.pct(r.exposicao_pct)],
            ["Margem até o teto de exposição (R$)", f.reais(r.margem_exposicao)],
            ["Teto por ativo (R$)", f.reais(r.teto_ativo)],
            ["Teto por setor (% do patrimônio)", f.pct(r.teto_setor_pct, 0)],
            ["Prêmios investidos em opções (R$)", f.reais(r.premios_investidos)],
            ["Margem até o teto de prêmios (R$)", f.reais(r.margem_premios)],
            ["Prêmio máximo por operação (R$)", f.reais(r.premio_max_operacao)],
            [f"Perda máxima até o stop, convicção {CONVICCAO_MAXIMA} (R$)", f.reais(r.risco_por_operacao)],
            ["Fator por convicção (1 a 5)", " / ".join(f.num(x, 1) for x in r.fatores_conviccao)],
            ["Stop obrigatório", "sim" if r.exigir_stop else "não"],
            ["Instrumentos permitidos", ", ".join(r.instrumentos_permitidos)],
        ],
    )


def _posicao(p: PosicaoView) -> list[str]:
    return [
        f"### {p.id_posicao}",
        "",
        f.tabela(
            ["Campo", "Valor"],
            [
                ["Instrumento", p.instrumento],
                ["Ativo / objeto", p.ativo],
                ["Pernas", ", ".join(p.pernas) if p.pernas else "—"],
                ["Vencimento", f.data(p.vencimento) if p.vencimento else "—"],
                ["Quantidade", str(p.quantidade)],
                ["Custo (R$)", f.reais(p.custo)],
                ["Preço/prêmio no fechamento de D", f.num(p.preco, 2)],
                ["Valor em D (R$)", f.reais(p.valor)],
                ["P&L (R$)", f.reais(p.resultado)],
                ["P&L (%)", f.pct_sinal(p.resultado_pct)],
                ["Aberta em", f.data(p.aberta_em)],
                ["Dias em aberto (pregões)", str(p.dias_em_aberto)],
                ["Stop", f.num(p.stop)],
                ["Alvo", f.num(p.alvo)],
                ["Prazo (pregões)", str(p.prazo_pregoes) if p.prazo_pregoes is not None else "—"],
                ["Gatilho pelo", _gatilho(p)],
                ["Convicção", str(p.conviccao)],
            ],
        ),
        "",
        f"Tese: {f.texto(p.tese)}",
        "",
    ]


def carteira_md(conta: ContaView) -> str:
    linhas = f.cabecalho(f"Carteira em {f.data(conta.d)}", conta.d)
    linhas += ["## Regras de risco e margens", "", _quadro_risco(conta), "", secoes.POSICOES, ""]
    if not conta.posicoes:
        linhas.append("Sem posições abertas.")
    for p in conta.posicoes:
        linhas += _posicao(p)
    return f.documento(linhas)


# --- eventos.md ----------------------------------------------------------------------------------------------------


def eventos_md(d: date, pregoes: Sequence[date], agenda: Agenda) -> str:
    linhas = f.cabecalho(f"Eventos em {f.data(d)}", d)
    desde = f.data(inicio_janela(pregoes, PREGOES_EVENTOS))
    linhas += [f"{secoes.EVENTOS_IPE} desde {desde} (Universo e carteira)", ""]
    if agenda.eventos.is_empty():
        linhas += ["Nenhum.", ""]
    else:
        tabela = [
            [f.data(r["data_entrega"]), str(r["ticker"]), f.texto(r["categoria"], f.CHARS_CATEGORIA),
             f.texto(r["tipo"], f.CHARS_TIPO_EVENTO), f.texto(r["assunto"], f.CHARS_ASSUNTO)]
            for r in agenda.eventos.iter_rows(named=True)
        ]  # fmt: skip
        linhas += [
            f.tabela_cortada(["Entrega", "Ticker", "Categoria", "Tipo", "Assunto"], tabela, LIMITE_EVENTOS, "Eventos"),
            "",
        ]
    linhas += [f"{secoes.PROVENTOS} (últimos 12 meses e anunciados)", ""]
    if agenda.proventos.is_empty():
        linhas += ["Nenhum.", ""]
    else:
        recentes = agenda.proventos.sort(["data_com", "ticker", "tipo"], descending=[True, False, False])
        linhas += [
            f.tabela_cortada(
                ["Ticker", *CABECALHO_PROVENTOS],
                proventos_linhas(recentes, com_ticker=True),
                LIMITE_PROVENTOS,
                "proventos",
            ),
            "",
        ]
    linhas += [
        f"{secoes.VENCIMENTOS_OPCOES} (séries negociadas nos últimos {PREGOES_NEGOCIO_OPCOES} pregões)",
        "",
        "Os próximos vencimentos de cada objeto, de qualquer tipo (semanais inclusive) e sem filtro de strike; a "
        "cadeia de `opcoes/<OBJETO>.md` só mostra vencimentos mensais.",
        "",
    ]
    if agenda.vencimentos.is_empty():
        linhas += ["Nenhum.", ""]
    else:
        linhas += [
            f.tabela(
                ["Objeto", "Vencimento", "Tipo", "Dias corridos", "Séries"],
                [
                    [
                        str(r["objeto"]),
                        f.data(r["vencimento"]),
                        "mensal" if r["mensal"] else "semanal",
                        str((r["vencimento"] - d).days),
                        str(r["series"]),
                    ]
                    for r in agenda.vencimentos.iter_rows(named=True)
                ],
            ),
            "",
        ]
    return f.documento(linhas)


# --- ativos/<TICKER>.md --------------------------------------------------------------------------------------------


def _semanas(historico: pl.DataFrame) -> pl.DataFrame:
    """Barras semanais (semana ISO) dos pregões de `historico`: último fechamento, máxima e mínima."""
    return (
        historico.with_columns(pl.col("data").dt.iso_year().alias("_ano"), pl.col("data").dt.week().alias("_semana"))
        .group_by("_ano", "_semana", maintain_order=True)
        .agg(
            pl.col("data").last(),
            pl.col("fechamento").last(),
            pl.col("maxima").max(),
            pl.col("minima").min(),
        )
        .sort("data", descending=True)
    )


def _papel(ticker: str, selecao: Selecao, conta: ContaView) -> str:
    papeis = []
    if ticker in selecao.acoes:
        papeis.append(f"no Universo (posição {selecao.acoes.index(ticker) + 1} por volume)")
    if ticker in selecao.objetos:
        papeis.append("objeto de opções")
    if any(p.ativo == ticker for p in conta.posicoes):
        papeis.append("na carteira")
    papel = "; ".join(papeis) or "fora do Universo"
    return f"{papel[0].upper()}{papel[1:]}"


def _secao_tecnicos(ticker: str, mercado: Mercado) -> list[str]:
    linhas = ["## Técnicos", ""]
    tec = por_ticker(mercado.tecnicos).get(ticker)
    if tec is None:
        return [*linhas, "Sem preço até D.", ""]
    return [
        *linhas,
        f"Último pregão com negócio: {f.data(tec['data'])} · fechamento {f.num(como_float(tec['fechamento']))}.",
        "",
        f.tabela(["Indicador", "Valor"], [[rot, fmt(como_float(tec[col]))] for col, rot, fmt in TECNICOS_ROTULOS]),
        "",
    ]


def _secao_fundamentos(ticker: str, mercado: Mercado) -> list[str]:
    linhas = ["## Fundamentos", ""]
    ind = por_ticker(mercado.indicadores).get(ticker)
    if ind is None or ind.get("dt_refer") is None:
        return [*linhas, "Sem demonstrações liberadas até D.", ""]
    return [
        *linhas,
        f"Último documento (ITR/DFP) liberado até D: referência {f.data(ind['dt_refer'])}; preço de "
        f"{f.data(ind['data_preco'])}.",
        "",
        f.tabela(["Indicador", "Valor"], [[rot, fmt(como_float(ind[col]))] for col, rot, fmt in FUNDAMENTOS_ROTULOS]),
        "",
    ]


def _secao_proventos_ativo(ticker: str, agenda: Agenda) -> list[str]:
    linhas = [f"{secoes.PROVENTOS} (últimos 12 meses e anunciados)", ""]
    proventos = agenda.proventos.filter(pl.col("ticker") == ticker).sort(["data_com", "tipo"], descending=[True, False])
    if proventos.is_empty():
        return [*linhas, "Nenhum.", ""]
    tabela = f.tabela_cortada(
        CABECALHO_PROVENTOS, proventos_linhas(proventos, com_ticker=False), LIMITE_PROVENTOS_ATIVO, "proventos"
    )
    return [*linhas, tabela, ""]


def _secoes_historico(ticker: str, mercado: Mercado) -> list[str]:
    historico = mercado.precos.filter(pl.col("ticker") == ticker).sort("data").tail(PREGOES_SEMANAIS)
    diario = historico.tail(PREGOES_DIARIOS).sort("data", descending=True)
    linhas = [f"## Histórico diário (últimos {PREGOES_DIARIOS} pregões com negócio, ajustado por proventos até D)", ""]
    if diario.is_empty():
        linhas += ["Sem negócios.", ""]
    else:
        linhas += [
            f.tabela(
                ["Data", "Abert.", "Máx.", "Mín.", "Fech.", "Vol. R$ mi"],
                [
                    [
                        f.data(r["data"]),
                        f.num(como_float(r["abertura"])),
                        f.num(como_float(r["maxima"])),
                        f.num(como_float(r["minima"])),
                        f.num(como_float(r["fechamento"])),
                        f.milhoes(como_float(r["vol_financeiro"])),
                    ]
                    for r in diario.iter_rows(named=True)
                ],
            ),  # fmt: skip
            "",
        ]
    anteriores = historico.head(max(0, historico.height - PREGOES_DIARIOS))
    if anteriores.is_empty():
        return linhas
    return [
        *linhas,
        f"## Histórico semanal (antes dos {PREGOES_DIARIOS} pregões acima, até {PREGOES_SEMANAIS} pregões)",
        "",
        f.tabela(
            ["Semana até", "Fech.", "Máx.", "Mín."],
            [
                [
                    f.data(r["data"]),
                    f.num(como_float(r["fechamento"])),
                    f.num(como_float(r["maxima"])),
                    f.num(como_float(r["minima"])),
                ]
                for r in _semanas(anteriores).iter_rows(named=True)
            ],
        ),  # fmt: skip
        "",
    ]


def ativo_md(dados: Dados, ticker: str, conta: ContaView) -> str:
    empresa = dados.mercado.empresas.filter(pl.col("ticker") == ticker)
    nome = f.texto(empresa["denominacao"][0]) if empresa.height else ticker
    setor = f.texto(empresa["setor"][0]) if empresa.height else f.AUSENTE
    linhas = f.cabecalho(f"{ticker} — {nome}", dados.d)
    linhas += [f"Setor: {setor}. {_papel(ticker, dados.selecao, conta)}.", ""]
    linhas += _secao_tecnicos(ticker, dados.mercado)
    linhas += _secao_fundamentos(ticker, dados.mercado)
    linhas += _secao_proventos_ativo(ticker, dados.agenda)
    linhas += _secoes_historico(ticker, dados.mercado)
    return f.documento(linhas)
