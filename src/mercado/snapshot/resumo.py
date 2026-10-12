"""O `resumo.md` do Snapshot (≤ `gerar.ORCAMENTO_RESUMO` tokens aproximados), feito para ser lido sem abrir os
detalhes: aviso de simulação no topo; mercado (IBOV, volatilidade, amplitude), macro (juros, inflação, câmbio, Focus,
curva), o Universo ranqueado com técnicos e fundamentos principais, as opções de cada objeto (próximo vencimento, IV
ATM, IV de referência e percentil; `snapshot.opcoes_md`), Eventos recentes e próximos (proventos, vencimentos de
opções) e a carteira (posições, P&L, Teses, stops e alvos, dias em aberto, exposição e margem pelas
Regras de risco).
"""

from __future__ import annotations

from datetime import date

import polars as pl

from mercado.snapshot import formato as f
from mercado.snapshot import secoes
from mercado.snapshot.celulas import cdi_anual, como_float, por_ticker, relativo
from mercado.snapshot.conta import CONVICCAO_MAXIMA, ContaView
from mercado.snapshot.leitura import TITULOS_CURVA, Dados, Macro, Mercado, Selecao, inicio_janela
from mercado.snapshot.opcoes_md import secao_opcoes_resumo
from mercado.snapshot.rotulos import NOMEADOS, Rotulos
from mercado.snapshot.tabelas import CABECALHO_PROVENTOS, focus_tabela, prazo_anos, proventos_linhas

PREGOES_EVENTOS_RESUMO = 5
"""Os Eventos do resumo são os entregues nos últimos pregões até D."""
EVENTOS_NO_RESUMO = 12
PROVENTOS_NO_RESUMO = 15
VENCIMENTOS_NO_RESUMO = 3


def _secao_mercado(d: date, selecao: Selecao, mercado: Mercado) -> list[str]:
    linhas = ["## Mercado", ""]
    t = mercado.tecnicos_ibov
    if t is None:
        return [*linhas, "IBOV indisponível até D.", ""]
    linhas.append(
        f.tabela(
            ["IBOV", "Ret 1m", "Ret 3m", "Ret 6m", "Ret 12m", "vs MM50", "vs MM200", "Vol 21", "Vol 63", "RSI 14"],
            [
                [
                    f.num(como_float(t["fechamento"]), 0),
                    f.pct_sinal(como_float(t["ret_1m"])),
                    f.pct_sinal(como_float(t["ret_3m"])),
                    f.pct_sinal(como_float(t["ret_6m"])),
                    f.pct_sinal(como_float(t["ret_12m"])),
                    f.pct_sinal(relativo(t["fechamento"], t["mm50"])),
                    f.pct_sinal(relativo(t["fechamento"], t["mm200"])),
                    f.pct(como_float(t["vol21"])),
                    f.pct(como_float(t["vol63"])),
                    f.num(como_float(t["rsi14"]), 0),
                ]
            ],
        )
    )
    tec = mercado.tecnicos.filter(pl.col("ticker").is_in(list(selecao.acoes)))
    n = tec.height
    if n:
        acima50 = tec.filter(pl.col("fechamento") > pl.col("mm50")).height
        acima200 = tec.filter(pl.col("fechamento") > pl.col("mm200")).height
        com200 = tec.filter(pl.col("mm200").is_not_null()).height
        altas, baixas = _altas_baixas(d, selecao, mercado)
        linhas += [
            "",
            f"Amplitude do Universo ({n} ações/ETFs): {acima50} acima da MM50; {acima200} de {com200} acima da "
            f"MM200; no pregão de D, {altas} em alta e {baixas} em baixa.",
        ]
    return [*linhas, ""]


def _altas_baixas(d: date, selecao: Selecao, mercado: Mercado) -> tuple[int, int]:
    ultimos = (
        mercado.precos.filter(pl.col("ticker").is_in(list(selecao.acoes)))
        .sort("ticker", "data")
        .group_by("ticker", maintain_order=True)
        .tail(2)
        .group_by("ticker", maintain_order=True)
        .agg(
            pl.len().alias("n"),
            pl.col("data").last(),
            pl.col("fechamento").first().alias("antes"),
            pl.col("fechamento").last(),
        )
        .filter((pl.col("data") == d) & (pl.col("n") == 2))
    )
    altas = ultimos.filter(pl.col("fechamento") > pl.col("antes")).height
    baixas = ultimos.filter(pl.col("fechamento") < pl.col("antes")).height
    return altas, baixas


def _curva(macro: Macro, rot: Rotulos) -> str:
    if macro.curva.is_empty() or macro.data_curva is None:
        return ""
    partes = []
    for titulo in TITULOS_CURVA:
        do_titulo = macro.curva.filter(pl.col("titulo") == titulo)
        if do_titulo.is_empty():
            continue
        pontos = [
            f"{prazo_anos(r['vencimento'], macro.data_curva)}a: {f.num(como_float(r['taxa_compra']), 2)}%"
            for r in do_titulo.iter_rows(named=True)
        ]
        partes.append(f"{titulo} ({'; '.join(pontos)})")
    return f"Curva do Tesouro em {rot.data(macro.data_curva)} (prazo em anos: taxa a.a.): " + " · ".join(partes) + "."


def _secao_macro(dados: Dados, rot: Rotulos) -> list[str]:
    macro = dados.macro
    linhas = ["## Macro", ""]
    itens = []
    cdi = macro.ultimos("cdi", 1)
    if cdi:
        itens.append(f"CDI {f.pct(cdi_anual(cdi[0][1]), 2)} a.a. ({rot.data(cdi[0][0])})")
    selic = macro.ultimos("selic_meta", 1)
    if selic:
        itens.append(f"Selic meta {f.num(selic[0][1], 2)}% a.a. (desde {rot.data(selic[0][0])})")
    ipca = macro.ipca_12m()
    if ipca is not None:
        itens.append(f"IPCA 12 meses {f.pct(ipca[1], 2)} (até {rot.mes(ipca[0])})")
    ptax = macro.ultimos("ptax_venda", 1)
    if ptax:
        itens.append(f"PTAX venda R$ {f.num(ptax[0][1], 4)} ({rot.data(ptax[0][0])})")
    pib = macro.ultimos("pib_var_trimestral", 1)
    if pib:
        itens.append(f"PIB {f.num(pib[0][1], 1)}% no trimestre de {rot.mes(pib[0][0])}")
    linhas += [f"- {item}" for item in itens] or ["Sem séries macro até D."]
    focus = focus_tabela(macro, (str(dados.d.year), str(dados.d.year + 1)), rot)
    if focus is not None:
        linhas += ["", focus]
    curva = _curva(macro, rot)
    if curva:
        linhas += ["", curva]
    return [*linhas, ""]


def _linha_universo(
    ticker: str,
    posicao: int,
    tec: dict[str, dict[str, object]],
    ind: dict[str, dict[str, object]],
    setores: dict[str, object],
) -> list[str]:
    t = tec.get(ticker, {})
    i = ind.get(ticker, {})
    return [
        str(posicao),
        ticker,
        f.texto(setores.get(ticker), f.CHARS_SETOR),
        f.num(como_float(t.get("fechamento"))),
        f.pct_sinal(como_float(t.get("ret_1m"))),
        f.pct_sinal(como_float(t.get("ret_3m"))),
        f.pct_sinal(como_float(t.get("ret_12m"))),
        f.pct_sinal(relativo(t.get("fechamento"), t.get("mm200"))),
        f.num(como_float(t.get("rsi14")), 0),
        f.pct(como_float(t.get("vol21")), 0),
        f.num(como_float(t.get("beta252")), 2),
        f.num(como_float(i.get("p_l")), 1),
        f.num(como_float(i.get("p_vp")), 2),
        f.pct(como_float(i.get("dy_12m"))),
    ]


def _secao_universo(selecao: Selecao, mercado: Mercado) -> list[str]:
    linhas = ["## Universo (ranqueado pelo volume financeiro médio)", ""]
    if not selecao.acoes:
        return [*linhas, "Universo indisponível em D.", ""]
    tec = por_ticker(mercado.tecnicos)
    ind = por_ticker(mercado.indicadores)
    setores = mercado.setores()
    tabela = [_linha_universo(t, n, tec, ind, setores) for n, t in enumerate(selecao.acoes, start=1)]
    linhas.append(
        f.tabela(
            ["#", "Ticker", "Setor", "Fech.", "Ret 1m", "Ret 3m", "Ret 12m", "vs MM200", "RSI", "Vol21", "Beta",
             "P/L", "P/VP", "DY 12m"],
            tabela,
        )
    )  # fmt: skip
    objetos = ", ".join(selecao.objetos) if selecao.objetos else "nenhum"
    return [
        *linhas,
        "",
        f"Objetos de opções: {objetos}. Detalhes por ativo em `ativos/<TICKER>.md` (preços ajustados por proventos "
        "até D).",
        "",
    ]


def _secao_eventos(dados: Dados, rot: Rotulos) -> list[str]:
    d, agenda = dados.d, dados.agenda
    linhas = [secoes.AGENDA, ""]
    limite = inicio_janela(dados.pregoes, PREGOES_EVENTOS_RESUMO)
    recentes = agenda.eventos.filter(pl.col("data_entrega") >= limite).head(EVENTOS_NO_RESUMO)
    if recentes.is_empty():
        linhas.append(f"Nenhum Evento (IPE) das companhias do Universo desde {rot.data(limite)}.")
    else:
        linhas.append(
            f.tabela(
                ["Entrega", "Ticker", "Categoria", "Assunto"],
                [
                    [
                        rot.data(r["data_entrega"]),
                        str(r["ticker"]),
                        f.texto(r["categoria"], f.CHARS_CATEGORIA),
                        f.texto(r["assunto"], f.CHARS_ASSUNTO_RESUMO),
                    ]
                    for r in recentes.iter_rows(named=True)
                ],
            )
        )
    anunciados = agenda.proventos.filter(
        (pl.col("data_com") > d) | (pl.col("data_ex") > d) | (pl.col("data_pagamento") > d)
    )
    if not anunciados.is_empty():
        linhas += [
            "",
            "Proventos anunciados (data-com, data-ex ou pagamento depois de D):",
            "",
            f.tabela(
                ["Ticker", *CABECALHO_PROVENTOS],
                proventos_linhas(anunciados.head(PROVENTOS_NO_RESUMO), com_ticker=True, rot=rot),
            ),
        ]
    if not agenda.vencimentos.is_empty():
        proximos = (
            agenda.vencimentos.group_by("vencimento")
            .agg(pl.col("objeto").sort())
            .sort("vencimento")
            .head(VENCIMENTOS_NO_RESUMO)
        )
        itens = [
            f"{rot.data(r['vencimento'])} ({(r['vencimento'] - d).days} dias corridos; {', '.join(r['objeto'])})"
            for r in proximos.iter_rows(named=True)
        ]
        linhas += ["", "Próximos vencimentos de opções (qualquer tipo, semanais inclusive): " + "; ".join(itens) + "."]
    return [*linhas, "", "Mais em `eventos.md`.", ""]


def _secao_carteira(conta: ContaView, rot: Rotulos) -> list[str]:
    r = conta.risco
    linhas = [
        "## Carteira",
        "",
        f"Patrimônio R$ {f.reais(r.patrimonio)} · caixa livre R$ {f.reais(r.caixa_livre)} · exposição bruta "
        f"R$ {f.reais(r.exposicao_bruta)} ({f.pct(r.exposicao_pct)}) · margem de exposição R$ "
        f"{f.reais(r.margem_exposicao)} · teto por ativo R$ {f.reais(r.teto_ativo)} · risco por operação "
        f"(convicção {CONVICCAO_MAXIMA}) R$ {f.reais(r.risco_por_operacao)}.",
        "",
    ]
    if not conta.posicoes:
        return [*linhas, "Sem posições abertas.", ""]
    linhas.append(
        f.tabela(
            ["Id", "Instrumento", "Ativo", "Qtd.", "P&L", "P&L %", "Dias", "Stop", "Alvo", "Tese"],
            [
                [
                    f.texto(p.id_posicao, f.CHARS_ID),
                    p.instrumento,
                    p.ativo,
                    rot.quantidade(p.quantidade),
                    f.reais(p.resultado),
                    f.pct_sinal(p.resultado_pct),
                    str(p.dias_em_aberto),
                    f.num(p.stop),
                    f.num(p.alvo),
                    f.texto(p.tese, f.CHARS_TESE_RESUMO),
                ]
                for p in conta.posicoes
            ],
        )
    )
    return [*linhas, "", "Toda posição aberta precisa ser revisada na Decisão (manter, ajustar ou fechar).", ""]


def resumo_md(dados: Dados, conta: ContaView, schema: str, rot: Rotulos = NOMEADOS) -> str:
    linhas = f.cabecalho(f"Snapshot de {rot.data(dados.d)}", rot.data(dados.d))
    linhas += [
        f"Schema do Snapshot: {schema}. Detalhes: `macro.md`, `carteira.md`, `eventos.md`, `ativos/<TICKER>.md` e "
        "`opcoes/<OBJETO>.md`.",
        "",
    ]
    linhas += _secao_mercado(dados.d, dados.selecao, dados.mercado)
    linhas += _secao_macro(dados, rot)
    linhas += _secao_universo(dados.selecao, dados.mercado)
    linhas += secao_opcoes_resumo(dados.selecao.objetos, dados.opcoes, rot)
    linhas += _secao_eventos(dados, rot)
    linhas += _secao_carteira(conta, rot)
    return f.documento(linhas)
