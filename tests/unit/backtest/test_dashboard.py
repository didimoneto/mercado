"""Seções do dashboard da Rodada (`backtest.relatorio.dashboard` e `relatorio.pagina`) a partir de quadros
sintéticos: curvas contra o `metricas.json`, exposição, custos e IR por mês, tabela de trades, métricas por Split e o
HTML autocontido (sem requisição externa)."""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from typing import Any

import polars as pl
import pytest

from mercado.backtest import ir
from mercado.backtest.metricas import Metricas
from mercado.backtest.persistencia import (
    SCHEMA_EXECUCOES,
    SCHEMA_PATRIMONIO,
    SCHEMA_POSICOES,
    SCHEMA_TRADES,
)
from mercado.backtest.relatorio import dashboard as d
from mercado.backtest.relatorio import figuras as f
from mercado.backtest.relatorio import pagina as p
from mercado.backtest.relatorio.artefatos import DadosRodada

DIAS = [date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6), date(2020, 2, 3)]


def _patrimonio(valores: list[str], *, ibov: list[str | None] | None = None) -> pl.DataFrame:
    linhas = []
    for i, (dia, v) in enumerate(zip(DIAS, valores, strict=True)):
        linhas.append(
            {
                "data": dia,
                "caixa": Decimal(v),
                "valor_posicoes": Decimal(0),
                "patrimonio": Decimal(v),
                "retorno": None,
                "cdi": None if i == 0 else Decimal("0.02"),
                "rendimento_cdi": Decimal(0),
                "ibov": None if ibov is None else (None if ibov[i] is None else Decimal(ibov[i])),
                "bova11": None,
            }
        )
    return pl.DataFrame(linhas, schema=SCHEMA_PATRIMONIO)


def _metricas(**trocas: Any) -> Metricas:
    base: dict[str, Any] = {
        "split": "treino",
        "inicio": "2020-01-02",
        "fim": "2020-02-03",
        "pregoes": 4,
        "metrica_alvo": {
            "nome": "sharpe_cdi",
            "valor": 1.25,
            "limite_drawdown": 0.2,
            "drawdown_maximo": 0.1,
            "violacao_drawdown": False,
        },
        "carteira": {
            "capital_inicial": "100000.00",
            "patrimonio_final": "110000.00",
            "retorno_total": 0.1,
            "retorno_anualizado": 0.2,
            "sortino": None,
            "volatilidade": 0.15,
            "drawdown_pico": "2020-01-03",
            "drawdown_vale": "2020-01-06",
            "drawdown_duracao_pregoes": 2,
            "exposicao_media": 0.5,
            "turnover": 1.0,
            "turnover_anual": 2.0,
        },
        "benchmarks": {
            "cdi_acumulado": 0.0006,
            "vs_cdi": 0.0994,
            "ibov": None,
            "vs_ibov": None,
            "bova11": None,
            "vs_bova11": None,
        },
        "trades": {
            "fechados": 0,
            "abertos_no_fim": 0,
            "hit_rate": None,
            "payoff": None,
            "expectativa": None,
            "expectativa_retorno": None,
            "media_ganho": None,
            "media_perda": None,
            "alvo_antes_do_stop": None,
            "mfe_medio": None,
            "mae_medio": None,
            "day_trades": 0,
            "motivos_saida": {},
        },
        "custos_ir": {
            "custos": "12.34",
            "ir_pago": "0.00",
            "ir_retido_jcp": "0.00",
            "ir_a_pagar_no_fim": "0.00",
            "patrimonio_final_liquido_ir": "110000.00",
            "retorno_total_liquido_ir": 0.1,
        },
        "ordens": {
            "recebidas": 3,
            "recusadas": 1,
            "invalidas_na_leitura": 0,
            "nao_executadas": 0,
            "taxa_recusadas": 1 / 3,
            "taxa_nao_executadas": 0.0,
            "execucoes": 2,
        },
        "saude": {"opcoes_marcadas_por_modelo": 0, "leituras_painel": 10},
        "suspeita": None,
    }
    base.update(trocas)
    return Metricas.model_validate(base)


# --- curvas ----------------------------------------------------------------------------------------------------------


def test_curva_de_patrimonio_cdi_ibov_e_drawdown():
    c = f.curvas(_patrimonio(["100", "110", "99", "121"], ibov=[None, "1000", "1100", "1200"]), Decimal(100))
    assert c.datas == DIAS
    assert c.carteira == pytest.approx([1.0, 1.1, 0.99, 1.21])
    # CDI acumulado a partir do segundo pregão (o primeiro não rende), como `metricas.cdi_diario`.
    assert c.cdi == pytest.approx([1.0, 1.0002, 1.0002**2, 1.0002**3])
    # IBOV normalizado pelo primeiro valor conhecido; antes dele, nada.
    assert c.ibov == [None, pytest.approx(1.0), pytest.approx(1.1), pytest.approx(1.2)]
    assert c.bova11 == [None, None, None, None]
    assert c.drawdown == pytest.approx([0.0, 0.0, 0.1, 0.0])  # `metricas.serie_drawdown` (≥ 0)


def test_curva_termina_nos_numeros_do_metricas_json():
    from mercado.backtest import metricas as m

    patrimonio = _patrimonio(["100000", "101000", "95000", "99000"], ibov=["1000", "990", "1010", "1050"])
    c = f.curvas(patrimonio, Decimal(100000))
    valores = patrimonio["patrimonio"].to_list()
    assert c.carteira[-1] - 1 == pytest.approx(0.99 - 1)
    assert c.cdi[-1] - 1 == pytest.approx(m.math.prod(1 + x for x in m.cdi_diario(patrimonio["cdi"].to_list())) - 1)
    assert c.ibov[-1] is not None and c.ibov[-1] - 1 == pytest.approx(
        m.retorno_do_benchmark(patrimonio["ibov"].to_list())
    )
    assert max(c.drawdown) == pytest.approx(m.drawdown(valores, DIAS).maximo)


def test_exposicao_por_classe_e_total():
    patrimonio = _patrimonio(["100", "100", "200", "100"])
    posicoes = pl.DataFrame(
        [
            _posicao(DIAS[1], "PETR4", "acao", "50"),
            _posicao(DIAS[1], "PETR4X@2020-02-17", "opcao", "-10"),
            _posicao(DIAS[2], "PETR4", "acao", "100"),
        ],
        schema=SCHEMA_POSICOES,
    )
    exp = d.exposicao(posicoes, patrimonio)
    assert list(exp.por_classe) == ["acao", "opcao"]
    assert exp.por_classe["acao"] == pytest.approx([0.0, 0.5, 0.5, 0.0])
    assert exp.por_classe["opcao"] == pytest.approx([0.0, 0.1, 0.0, 0.0])  # valor absoluto (vendida conta)
    assert exp.total == pytest.approx([0.0, 0.6, 0.5, 0.0])


def test_exposicao_com_classe_chamada_total_nao_se_confunde_com_o_total():
    patrimonio = _patrimonio(["100", "100", "100", "100"])
    posicoes = pl.DataFrame(
        [_posicao(DIAS[1], "PETR4", "acao", "50"), _posicao(DIAS[1], "X", "total", "10")], schema=SCHEMA_POSICOES
    )
    exp = d.exposicao(posicoes, patrimonio)
    assert exp.por_classe["total"] == pytest.approx([0.0, 0.1, 0.0, 0.0])
    assert exp.total == pytest.approx([0.0, 0.6, 0.0, 0.0])
    figura = d.figura_exposicao(f.curvas(patrimonio, Decimal(100)), exp)
    assert [t.name for t in figura.data] == ["acao", "total", "total"]  # a classe empilhada e a linha do total


def test_exposicao_sem_posicoes_e_so_o_total_zerado():
    exp = d.exposicao(pl.DataFrame(schema=SCHEMA_POSICOES), _patrimonio(["100", "100", "100", "100"]))
    assert exp.por_classe == {} and exp.total == [0.0, 0.0, 0.0, 0.0]


def _posicao(dia: date, ativo: str, classe: str, valor: str) -> dict[str, Any]:
    return {
        "data": dia,
        "ativo": ativo,
        "id_tese": "t1",
        "classe": classe,
        "objeto": None,
        "quantidade": 1,
        "custo_medio": Decimal(1),
        "preco": Decimal(1),
        "minima": Decimal(1),
        "maxima": Decimal(1),
        "valor": Decimal(valor),
    }


# --- custos e IR por mês ---------------------------------------------------------------------------------------------


def test_custos_e_ir_por_mes():
    execucoes = pl.DataFrame(
        [_execucao(date(2020, 1, 3), "1.10"), _execucao(date(2020, 1, 20), "2.00"), _execucao(date(2020, 3, 2), "0.5")],
        schema=SCHEMA_EXECUCOES,
    )
    quadro_ir = pl.DataFrame(
        [
            _apuracao(date(2020, 1, 1), irrf_comum="0.05", irrf_day_trade="1.00", darf="30.00", venc=date(2020, 2, 1)),
            _apuracao(date(2020, 2, 1), irrf_comum="0", irrf_day_trade="0", darf="0", venc=date(2020, 3, 1)),
        ],
        schema=ir.SCHEMA_IR,
    )
    meses = d.custos_ir_por_mes(execucoes, quadro_ir)
    assert [(x.mes, x.custos, x.irrf, x.darf) for x in meses] == [
        (date(2020, 1, 1), Decimal("3.10"), Decimal("1.05"), Decimal(0)),
        (date(2020, 2, 1), Decimal(0), Decimal(0), Decimal("30.00")),  # DARF no mês do vencimento
        (date(2020, 3, 1), Decimal("0.5"), Decimal(0), Decimal(0)),
    ]


def test_custos_e_ir_por_mes_vazios():
    assert d.custos_ir_por_mes(pl.DataFrame(schema=SCHEMA_EXECUCOES), pl.DataFrame(schema=ir.SCHEMA_IR)) == []


def _execucao(dia: date, custo: str) -> dict[str, Any]:
    linha: dict[str, Any] = dict.fromkeys(SCHEMA_EXECUCOES)
    linha.update(data=dia, ativo="PETR4", lado="compra", classe="acao", quantidade=100, custo=Decimal(custo))
    return linha


def _apuracao(mes: date, *, irrf_comum: str, irrf_day_trade: str, darf: str, venc: date) -> dict[str, Any]:
    linha: dict[str, Any] = {c: Decimal(0) for c, t in ir.SCHEMA_IR.items() if isinstance(t, pl.Decimal)}
    linha.update(
        mes=mes,
        data_apuracao=mes,
        isento=False,
        irrf_comum=Decimal(irrf_comum),
        irrf_day_trade=Decimal(irrf_day_trade),
        darf=Decimal(darf),
        vencimento_darf=venc,
    )
    for c, t in ir.SCHEMA_IR.items():
        if t == pl.Float64:
            linha.setdefault(c, 0.0)
    return linha


# --- trades ----------------------------------------------------------------------------------------------------------


def _trade(id_tese: str, **campos: Any) -> dict[str, Any]:
    linha: dict[str, Any] = {
        "id_tese": id_tese,
        "tese": "tese <b>com html</b>",
        "instrumento": "acao",
        "ativo": "PETR4",
        "pernas": "",
        "conviccao": 3,
        "stop": None,
        "alvo": None,
        "referencia_gatilho": None,
        "data_entrada": date(2020, 1, 3),
        "quantidade": 100,
        "preco_entrada": Decimal("10.1234567891"),
        "data_saida": date(2020, 1, 6),
        "preco_saida": Decimal("11"),
        "motivo_saida": "alvo",
        "aberto": False,
        "day_trade": False,
        "pregoes": 2,
        "valor_entrada": Decimal("1012.35"),
        "pnl_bruto": Decimal("87.65"),
        "custos": Decimal("0.6"),
        "proventos": Decimal(0),
        "pnl_liquido": Decimal("87.05"),
        "retorno": 0.086,
        "mfe": 0.1,
        "mae": -0.02,
        "alvo_antes_do_stop": True,
    }
    linha.update(campos)
    return linha


def test_dados_da_tabela_de_trades():
    trades = pl.DataFrame(
        [_trade("t1"), _trade("t2", aberto=True, data_saida=None, preco_saida=None, motivo_saida=None, retorno=None)],
        schema=SCHEMA_TRADES,
    )
    dados = d.dados_trades(trades)
    campos = [c["campo"] for c in dados["colunas"]]
    assert {"id_tese", "ativo", "instrumento", "data_entrada", "data_saida", "motivo_saida", "pnl_liquido"} <= set(
        campos
    )
    t1 = dict(zip(campos, dados["linhas"][0], strict=True))
    assert t1["pnl_liquido"] == "87.05"  # dinheiro exato, como texto ao centavo
    assert t1["preco_entrada"] == "10.12"
    assert t1["data_saida"] == "2020-01-06"
    assert t1["retorno"] == pytest.approx(0.086)
    t2 = dict(zip(campos, dados["linhas"][1], strict=True))
    assert t2["data_saida"] is None and t2["motivo_saida"] is None and t2["situacao"] == "aberto"
    json.dumps(dados, allow_nan=False)  # serializável


def test_tabela_de_trades_tem_filtro_e_paginacao_sem_html_dos_dados():
    trades = pl.DataFrame([_trade(f"t{i}") for i in range(120)], schema=SCHEMA_TRADES)
    secao = d.secao_trades(trades)
    for controle in ('id="trades-busca"', 'id="trades-motivo"', 'id="trades-instrumento"', 'id="trades-situacao"'):
        assert controle in secao
    assert 'id="trades-anterior"' in secao and 'id="trades-proxima"' in secao
    assert _json_dos_trades(secao)["por_pagina"] == d.TRADES_POR_PAGINA
    assert f"<script>{d.script_trades()}</script>" in secao  # o trades.js embutido como está, sem template
    assert '<option value="alvo">alvo</option>' in secao
    # A Tese vai como dado JSON (texto), nunca como HTML: "<" escapado dentro do <script>.
    assert "<b>com html</b>" not in secao
    assert "textContent" in secao and "innerHTML" not in secao


def _json_dos_trades(secao: str) -> dict[str, Any]:
    achado = re.search(r'<script type="application/json" id="trades-dados">(.*?)</script>', secao, re.S)
    assert achado is not None
    dados: dict[str, Any] = json.loads(achado.group(1))
    return dados


def test_trades_js_vem_do_pacote():
    """`trades.js` é recurso do pacote (lido por `importlib.resources`): sem ele o dashboard não se monta."""
    from importlib.resources import files

    recurso = files("mercado.backtest.relatorio").joinpath("trades.js")
    assert recurso.is_file()
    texto = recurso.read_text(encoding="utf-8")
    assert texto == d.script_trades()
    assert "dados.por_pagina" in texto and "textContent" in texto and "innerHTML" not in texto
    assert "{{" not in texto and "</script" not in texto.lower()


# --- figuras ---------------------------------------------------------------------------------------------------------


def test_figuras_sao_as_mesmas_para_uma_ou_n_rodadas():
    c = f.curvas(_patrimonio(["100", "110", "99", "121"], ibov=[None, "1000", "1100", "1200"]), Decimal(100))
    uma = f.figura_patrimonio([("Carteira", c)], titulo="t", com_bova11=True)
    assert [t.name for t in uma.data] == ["Carteira", "CDI", "IBOV"]  # sem BOVA11 na base: fora
    duas = f.figura_patrimonio([("a", c), ("b", c)], titulo="t", com_bova11=False)
    assert [t.name for t in duas.data] == ["a", "b", "CDI", "IBOV"]  # benchmarks uma vez por período
    dd = f.figura_drawdown([("Drawdown", c)], [0.2])
    assert list(dd.data[0].y) == pytest.approx([0.0, 0.0, -0.1, 0.0])  # desenhado para baixo


def test_drawdown_tem_uma_linha_por_limite_distinto():
    c = f.curvas(_patrimonio(["100", "110", "99", "121"]), Decimal(100))
    fig = f.figura_drawdown([("a", c), ("b", c), ("c", c)], [0.2, 0.15, 0.2])
    linhas = sorted(forma.y0 for forma in fig.layout.shapes)
    assert linhas == pytest.approx([-0.2, -0.15])


# --- métricas por Split e página -------------------------------------------------------------------------------------


def test_tabela_de_metricas_por_split():
    tabela = p.tabela_metricas([("treino", _metricas())])
    assert "<th>treino</th>" in tabela
    assert "Sharpe sobre o CDI" in tabela and "1,25" in tabela
    assert "Drawdown máximo" in tabela and "10,00%" in tabela
    assert "R$ 110.000,00" in tabela
    assert "Custos" in tabela and "R$ 12,34" in tabela
    assert "—" in tabela  # Sortino ausente


def test_violacao_de_drawdown_em_destaque():
    m = _metricas(
        metrica_alvo={**_metricas().metrica_alvo.model_dump(), "drawdown_maximo": 0.25, "violacao_drawdown": True}
    )
    assert 'class="viola"' in p.tabela_metricas([("treino", m)])


def test_suspeita_em_destaque():
    assert p.aviso_suspeita(_metricas()) == ""
    aviso = p.aviso_suspeita(_metricas(suspeita="base não apta <x>"))
    assert 'class="suspeita"' in aviso and "SUSPEITA" in aviso and "base não apta &lt;x&gt;" in aviso


def test_formatos_pt_br():
    assert p.fmt_pct(0.123456) == "12,35%"
    assert p.fmt_pct(None) == "—"
    assert p.fmt_reais(Decimal("-1234567.891")) == "-R$ 1.234.567,89"
    assert p.fmt_num(1.5, 2) == "1,50"


def test_json_em_script_nao_fecha_a_tag():
    texto = p.json_em_script("x", {"a": "</script><script>alert(1)</script>"})
    assert texto.count("</script>") == 1
    assert texto.startswith('<script type="application/json" id="x">')


def test_referencias_externas():
    assert p.referencias_externas('<script>var u = "https://x";</script><a href="#a">a</a>') == []
    assert p.referencias_externas('<script src="https://cdn.plot.ly/x.js"></script>') == ["https://cdn.plot.ly/x.js"]
    assert p.referencias_externas('<link rel="stylesheet" href="//fonts/x.css">') == ["//fonts/x.css"]
    assert p.referencias_externas('<img src="http://a/b.png">') == ["http://a/b.png"]


def test_documento_recusa_referencia_externa_e_poe_as_metas():
    with pytest.raises(RuntimeError, match="referências externas"):
        p.documento("x", '<img src="http://a/b.png">')
    pagina = p.documento("x", "", metas={"mercado:suspeita": 'base "não" <apta>'})
    assert '<meta name="mercado:suspeita" content="base &quot;não&quot; &lt;apta&gt;">' in pagina


def test_ler_metas_e_o_inverso_das_metas_do_documento():
    metas = {"mercado:suspeita": 'base "não" <apta> & cia', "outra": ""}
    pagina = p.documento("x", "<p>corpo</p>", metas=metas)
    assert {k: v for k, v in p.ler_metas(pagina).items() if k in metas} == metas
    assert p.ler_metas(pagina[: pagina.index("</head>")]) == p.ler_metas(pagina)  # basta o começo
    assert "mercado:suspeita" not in p.ler_metas(p.documento("x", ""))


def test_ao_centavo_meio_para_cima():
    assert p.ao_centavo(Decimal("1.005")) == Decimal("1.01")
    assert p.ao_centavo(Decimal("-1.005")) == Decimal("-1.01")


def test_documento_traz_o_aviso_e_embute_o_plotly_uma_vez():
    import plotly.graph_objects as go

    figuras = [p.html_da_figura(go.Figure(), f"g{i}", com_plotlyjs=i == 0) for i in range(3)]
    html = p.documento("Rodada x", "".join(figuras))
    assert html.startswith("<!DOCTYPE html>")
    assert '<meta charset="utf-8">' in html
    assert p.AVISO in html
    assert len(re.findall(r"plotly\.js v\d", html)) == 1
    assert p.referencias_externas(html) == []
    assert all(f'id="g{i}"' in html for i in range(3))


def test_rodada_grande_fica_abaixo_de_20_mb():
    """~20 anos de pregões, 20.000 trades e 5 posições por dia: a curva vai inteira e o HTML fica bem abaixo dos
    ~20 MB do PRD (o plotly.js embutido é a maior parte)."""
    from datetime import timedelta

    n = 5000
    dias = [date(2006, 1, 2) + timedelta(days=i) for i in range(n)]
    patrimonio = pl.DataFrame(
        {
            "data": dias,
            "caixa": [Decimal("1000.1234567891")] * n,
            "valor_posicoes": [Decimal("99000.1234567891")] * n,
            "patrimonio": [Decimal(100000 + (i % 977) * 13) / Decimal(1) for i in range(n)],
            "retorno": [0.0] * n,
            "cdi": [Decimal("0.0412345678")] * n,
            "rendimento_cdi": [Decimal("0.4123456789")] * n,
            "ibov": [Decimal(100000 + i * 7) for i in range(n)],
            "bova11": [Decimal(100 + i) for i in range(n)],
        },
        schema=SCHEMA_PATRIMONIO,
    )
    posicoes = pl.DataFrame(
        [_posicao(dia, f"ATV{k}", "acao" if k < 4 else "opcao", "19800.1234567891") for dia in dias for k in range(5)],
        schema=SCHEMA_POSICOES,
    )
    trades = pl.DataFrame(
        [
            _trade(f"tese-{i:05d}", ativo=f"ATV{i % 50}", motivo_saida=("alvo", "stop", "prazo")[i % 3])
            for i in range(20000)
        ],
        schema=SCHEMA_TRADES,
    )
    execucoes = pl.DataFrame([_execucao(dias[i * 2], "1.23") for i in range(n // 2)], schema=SCHEMA_EXECUCOES)
    dados = DadosRodada(
        nome="treino-grande",
        versao="padrao-3",
        metricas=_metricas(),
        patrimonio=patrimonio,
        posicoes=posicoes,
        trades=trades,
        execucoes=execucoes,
        ir=pl.DataFrame(schema=ir.SCHEMA_IR),
    )
    html = d.montar_dashboard(dados)
    tamanho = len(html.encode())
    assert tamanho < 20 * 1024 * 1024, tamanho
    assert p.referencias_externas(html) == []
