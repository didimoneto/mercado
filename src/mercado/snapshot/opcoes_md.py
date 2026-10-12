"""Renderização das opções no Snapshot (a análise é de `snapshot.opcoes`):

- `opcoes_md`: o `opcoes/<OBJETO>.md` (≤ `gerar.ORCAMENTO_DETALHE` tokens aproximados) com o fechamento de referência,
  o resumo de volatilidade (IV de referência e percentil, estrutura a termo com IV ATM e skew 25Δ por vencimento), os
  proventos em dinheiro até os vencimentos e a cadeia filtrada de cada vencimento. Objeto sem séries líquidas tem o
  arquivo mesmo assim, explicando por quê (nunca é omitido em silêncio);
- `secao_opcoes_resumo`: a seção `## Opções` do `resumo.md`, uma linha por objeto com o próximo vencimento, a IV ATM
  dele e a IV de referência com o percentil.

Orçamento: o arquivo fica abaixo de `TETO_CHARS` caracteres. O que sobra depois das partes fixas (cabeçalho,
volatilidade, proventos, títulos e cabeçalhos das tabelas) é dividido igualmente entre os vencimentos; cada um mostra
as séries mais líquidas (negócios na janela) que cabem na sua parte, em ordem de tipo e strike, e avisa quantas ficaram
de fora. Os vencimentos são datas posteriores a D conhecidas em D (séries já negociadas); os proventos ficam na seção
`secoes.DIVIDENDOS_OPCOES` (locais em `snapshot.conhecidas`).

Notação: as gregas aparecem como Δ, Γ, Θ e ν, nunca pelo nome por extenso. "delta", "gama", "theta", "vega" e "rho"
são nomes de notas do Vault ainda em staging (Lote `derivativos-001`), que o scanner de vazamento trata como ocultas
em toda D enquanto o Lote não é aprovado.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

import polars as pl

from mercado.snapshot import formato as f
from mercado.snapshot import opcoes as op
from mercado.snapshot import secoes
from mercado.snapshot.celulas import como_float
from mercado.snapshot.rotulos import NOMEADOS, Rotulos

TETO_TOKENS = 2900
"""Teto do `opcoes/<OBJETO>.md` em tokens aproximados, com folga sob `gerar.ORCAMENTO_DETALHE` (testado)."""
TETO_CHARS = TETO_TOKENS * f.CARACTERES_POR_TOKEN
MINIMO_CHARS_VENCIMENTO = 300
"""Piso da parte de cada vencimento (algumas séries), mesmo com partes fixas grandes."""

CABECALHO_SERIES = (
    "Série", "Tipo", "Est.", "Strike", "Mny", "Último", "Neg. 5p", "Neg. há", "IV", "Δ", "Γ", "Θ", "ν",
)  # fmt: skip
ESTILOS = {"americana": "A", "europeia": "E"}
ROTULO_OMITIDAS = "séries menos líquidas"


def _pp(fracao: float | None) -> str:
    """Diferença de vols (fração) em pontos percentuais, com 1 casa."""
    return f.AUSENTE if fracao is None else f.num(fracao * 100, 1)


def _linha_serie(r: Mapping[str, object]) -> list[str]:
    return [
        str(r["ticker"]),
        str(r["tipo"]),
        ESTILOS.get(str(r["estilo"]), f.AUSENTE),
        f.num(como_float(r["strike"])),
        f.num(como_float(r["moneyness"])),
        f.num(como_float(r["fechamento"])),
        str(r["negocios"]),
        str(r["pregoes_sem_negocio"]),
        f.pct(como_float(r["iv"])),
        f.num(como_float(r["delta"])),
        f.num(como_float(r["gama"]), 4),
        f.num(como_float(r["theta"]), 4),
        f.num(como_float(r["vega"]), 4),
    ]


def _aviso(omitidas: int) -> list[str]:
    return f.linha_de_aviso(omitidas, ROTULO_OMITIDAS, len(CABECALHO_SERIES), feminino=True)


_CHARS_FIXOS_TABELA = len(f.tabela(CABECALHO_SERIES, [_aviso(9999)])) + 1
"""Cabeçalho, separador e linha de aviso de uma tabela de séries (o que `quantas_cabem` não conta)."""


def tabela_series(series: pl.DataFrame, limite_chars: int) -> str:
    """As séries de um vencimento (`opcoes.SCHEMA_SERIES`, mais líquidas primeiro): as que cabem em `limite_chars`,
    em ordem de tipo, strike e ticker, e uma linha de aviso com quantas ficaram de fora."""
    n = f.quantas_cabem([_linha_serie(r) for r in series.iter_rows(named=True)], limite_chars)
    mostradas = series.head(n).sort("tipo", "strike", "ticker")
    linhas = [_linha_serie(r) for r in mostradas.iter_rows(named=True)]
    if n < series.height:
        linhas.append(_aviso(series.height - n))
    return f.tabela(CABECALHO_SERIES, linhas)


def _limite_por_vencimento(fixo: Sequence[str], titulos: Sequence[str]) -> int:
    """A parte de `TETO_CHARS` de cada tabela de séries, depois das linhas fixas e dos títulos (ver o módulo)."""
    usado = len(f.documento(fixo)) + sum(len(t) + 3 for t in titulos) + len(titulos) * _CHARS_FIXOS_TABELA
    return max((TETO_CHARS - usado) // len(titulos), MINIMO_CHARS_VENCIMENTO)


def _texto_historico(h: op.HistoricoIV) -> str:
    referencia = (
        f"IV de referência (ATM do 1º vencimento mensal com pelo menos {op.PREGOES_MINIMOS_REFERENCIA} pregões até "
        f"ele) em D: {f.pct(h.atual)}"
    )
    if h.pregoes == 0:
        return f"{referencia}; sem histórico nos últimos {op.PREGOES_HISTORICO_IV} pregões."
    if h.percentil is None:
        posicao = f"percentil n/d ({h.pregoes} pregões com IV de referência; mínimo {op.MINIMO_PREGOES_PERCENTIL})"
    else:
        posicao = f"percentil {f.num(h.percentil, 0)} nos últimos {op.PREGOES_HISTORICO_IV} pregões, D incluído ("
        posicao += f"{h.pregoes} com IV de referência)"
    return f"{referencia}; {posicao}; mínima {f.pct(h.minimo)}, mediana {f.pct(h.mediana)}, máxima {f.pct(h.maximo)}."


def _texto_volatilidade(analise: op.OpcoesObjeto) -> list[str]:
    return [
        "## Volatilidade",
        "",
        _texto_historico(analise.historico),
        "",
        f"Volatilidade histórica do objeto (log-retornos ajustados, a.a.): 21 pregões {f.pct(analise.vol21)}, 63 "
        f"pregões {f.pct(analise.vol63)}.",
        "",
    ]


def _tabela_termo(d: date, vencimentos: tuple[op.Vencimento, ...], rot: Rotulos) -> list[str]:
    tabela = [
        [
            rot.vencimento(v.data, v.pregoes),
            f.AUSENTE if v.pregoes is None else str(v.pregoes),
            str((v.data - d).days),
            "sim" if v.trimestral else "não",
            str(v.series.height),
            f.num(v.strike_atm),
            f.pct(v.iv_atm),
            _pp(v.skew_25d),
        ]
        for v in vencimentos
    ]
    cabecalho = ["Vencimento", "Pregões", "Dias corridos", "Trimestral", "Séries", "Strike ATM", "IV ATM",
                 "Skew 25Δ (p.p.)"]  # fmt: skip
    return [
        "Estrutura a termo (IV ATM = média das IVs do strike mais próximo do fechamento; skew 25Δ = IV da put de Δ "
        f"−{op.DELTA_SKEW} menos IV da call de Δ +{op.DELTA_SKEW}; só séries calculadas em D):",
        "",
        f.tabela(cabecalho, tabela),
        "",
    ]


def _secao_proventos(analise: op.OpcoesObjeto, rot: Rotulos) -> list[str]:
    linhas = [f"{secoes.DIVIDENDOS_OPCOES} (anunciados até D, data-ex depois de D)", ""]
    if analise.proventos.is_empty():
        return [*linhas, "Nenhum com data-ex até o último vencimento mostrado.", ""]
    tabela = [
        [f.texto(r["tipo"]), rot.data(r["data_com"]), rot.data(r["data_ex"]), f.num(como_float(r["valor"]), 4)]
        for r in analise.proventos.iter_rows(named=True)
    ]
    return [*linhas, f.tabela(["Tipo", "Data-com", "Data-ex", "Valor/ação"], tabela), ""]


def _sem_series(analise: op.OpcoesObjeto) -> str:
    if analise.spot is None:
        return (
            f"Sem séries líquidas: {analise.objeto} não negociou nos últimos {op.PREGOES_NEGOCIO_OPCOES} pregões, "
            "então não há fechamento de referência para a cadeia."
        )
    return (
        f"Sem séries líquidas: nenhuma série sobre {analise.objeto} com negócio nos últimos "
        f"{op.PREGOES_NEGOCIO_OPCOES} pregões, vencimento mensal depois de D e strike entre "
        f"{f.pct(op.MONEYNESS_MINIMO, 0)} e {f.pct(op.MONEYNESS_MAXIMO, 0)} do fechamento."
    )


def opcoes_md(d: date, analise: op.OpcoesObjeto, rot: Rotulos = NOMEADOS) -> str:
    """O `opcoes/<OBJETO>.md` de `analise` (ver o módulo)."""
    linhas = f.cabecalho(f"Opções sobre {analise.objeto} em {rot.data(d)}", rot.data(d))
    if analise.spot is not None:
        linhas += [
            f"Fechamento bruto do objeto: {f.num(como_float(analise.spot))} em {rot.data(analise.data_spot)} (strike e "
            "moneyness comparam com ele; sem ajuste por proventos).",
            "",
        ]
    linhas += [
        f"Cadeia: séries com negócio nos últimos {op.PREGOES_NEGOCIO_OPCOES} pregões, vencimentos mensais (os "
        f"{op.VENCIMENTOS_PROXIMOS} próximos e o 1º trimestral depois deles) e strike entre "
        f"{f.pct(op.MONEYNESS_MINIMO, 0)} e {f.pct(op.MONEYNESS_MAXIMO, 0)} do fechamento. Por série: último preço, "
        f"negócios somados nos {op.PREGOES_NEGOCIO_OPCOES} pregões, há quantos pregões foi o último negócio (0 = em D) "
        f"e IV e gregas desse pregão (IV ao ano na base 252; Δ e Γ por {rot.unidade_preco} do objeto; Θ = variação do "
        "prêmio por dia útil; ν = variação do prêmio por 1 p.p. de vol; n/d sem cálculo). Mny = strike / fechamento; "
        "Est. A = americana, E = europeia.",
        "",
    ]
    if analise.sem_series:
        return f.documento([*linhas, _sem_series(analise), "", *_texto_volatilidade(analise)])
    linhas += _texto_volatilidade(analise)
    linhas += _tabela_termo(d, analise.vencimentos, rot)
    linhas += _secao_proventos(analise, rot)
    titulos = [_titulo_vencimento(d, v, rot) for v in analise.vencimentos]
    limite = _limite_por_vencimento(linhas, titulos)
    for titulo, v in zip(titulos, analise.vencimentos, strict=True):
        linhas += [titulo, "", tabela_series(v.series, limite), ""]
    return f.documento(linhas)


def _titulo_vencimento(d: date, v: op.Vencimento, rot: Rotulos) -> str:
    prazo = f.AUSENTE if v.pregoes is None else str(v.pregoes)
    trimestral = " · trimestral" if v.trimestral else ""
    vencimento = rot.vencimento(v.data, v.pregoes)
    return f"## Vencimento {vencimento} · {prazo} pregões ({(v.data - d).days} dias corridos){trimestral}"


def secao_opcoes_resumo(
    objetos: Sequence[str], analises: Mapping[str, op.OpcoesObjeto], rot: Rotulos = NOMEADOS
) -> list[str]:
    """A seção `## Opções` do `resumo.md` (ver o módulo)."""
    linhas = [secoes.OPCOES, ""]
    if not objetos:
        return [*linhas, "Nenhum objeto de opções no Universo de D.", ""]
    tabela = []
    for objeto in objetos:
        a = analises[objeto]
        h = a.historico
        percentil = f.AUSENTE if h.percentil is None else f.num(h.percentil, 0)
        if a.sem_series:
            tabela.append([objeto, "sem séries líquidas", "", "", f.pct(h.atual), percentil, ""])
            continue
        v = a.vencimentos[0]
        prazo = f.AUSENTE if v.pregoes is None else str(v.pregoes)
        tabela.append(
            [objeto, rot.vencimento(v.data, v.pregoes), prazo, f.pct(v.iv_atm), f.pct(h.atual), percentil,
             _pp(v.skew_25d)]
        )  # fmt: skip
    cabecalho = ["Objeto", "Próx. vencimento", "Pregões", "IV ATM", "IV ref.", f"Percentil {op.PREGOES_HISTORICO_IV}",
                 "Skew 25Δ (p.p.)"]  # fmt: skip
    return [
        *linhas,
        f.tabela(cabecalho, tabela),
        "",
        "Cadeias filtradas, estrutura a termo, IV de referência e proventos até os vencimentos em "
        "`opcoes/<OBJETO>.md`.",
        "",
    ]
