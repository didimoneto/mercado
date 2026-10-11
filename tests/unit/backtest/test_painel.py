"""PainelPIT: guarda anti-futuro, cursor monotônico, contador de acessos e carga via BaseEm (ADR 0010)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.painel import (
    AcessoFuturoError,
    CursorRetroativo,
    PainelPIT,
    SemPregoes,
    painel_da_base,
)
from mercado.pit.base_em import BaseEm, BaseNaoApta
from mercado.tabelas.registro import REGISTRO

P = b.PREGOES


def test_visao_entrega_a_barra_do_pregao():
    visao = b.painel().em(P[3])
    barra = visao.barra("PETR4")
    assert barra is not None
    assert (barra.data, barra.abertura, barra.fechamento) == (P[3], Decimal("20.18"), Decimal("20.15"))
    assert barra.classe == "acao" and barra.quantidade == 1_500_000


def test_leitura_de_data_futura_levanta_erro():
    painel = b.painel()
    visao = painel.em(P[3])
    with pytest.raises(AcessoFuturoError):
        visao.barra("PETR4", P[4])
    with pytest.raises(AcessoFuturoError):
        visao.cdi(P[4])


def test_cdi_do_pregao_so_aparece_no_seguinte():
    painel = b.painel()
    visao = painel.em(P[3])
    assert visao.cdi(P[3]) is None  # o CDI de t é liberado em t+1
    assert visao.cdi(P[2]) == Decimal("0.039270")
    assert visao.ultimo_cdi() == (P[2], Decimal("0.039270"))


def test_cursor_so_avanca():
    painel = b.painel()
    painel.em(P[5])
    assert painel.em(P[5]).t == P[5]  # o mesmo pregão de novo é permitido
    with pytest.raises(CursorRetroativo):
        painel.em(P[4])
    painel.em(P[9])
    assert painel.cursor == P[9]


def test_em_depois_do_fim_e_acesso_ao_futuro():
    painel = b.painel(fim=P[20])
    with pytest.raises(AcessoFuturoError):
        painel.em(P[21])


def test_em_data_que_nao_e_pregao():
    with pytest.raises(ValueError, match="não é pregão"):
        b.painel().em(date(2012, 1, 7))  # sábado


def test_visao_antiga_continua_lendo_o_passado():
    painel = b.painel()
    antiga = painel.em(P[2])
    painel.em(P[10])
    assert antiga.barra("BOVA11") is not None
    with pytest.raises(AcessoFuturoError):
        antiga.barra("BOVA11", P[3])


def test_linha_passada_ainda_nao_liberada_fica_invisivel():
    tabelas = b.quadros()
    precos = tabelas["precos"]
    tardia = (pl.col("ticker") == "PETR4") & (pl.col("data") == P[5])
    tabelas["precos"] = precos.with_columns(
        pl.when(tardia).then(pl.lit(P[7])).otherwise(pl.col("liberado_em")).alias("liberado_em")
    )
    painel = b.painel(tabelas)
    visao = painel.em(P[5])
    assert visao.barra("PETR4") is None
    ultima = visao.ultima_barra("PETR4")
    assert ultima is not None and ultima.data == P[4]
    assert painel.em(P[7]).barra("PETR4", P[5]) is not None


def test_ultima_barra_cobre_pregao_sem_negocio():
    visao = b.painel().em(b.SEM_NEGOCIO_VALE3)
    assert visao.barra("VALE3") is None
    ultima = visao.ultima_barra("VALE3")
    assert ultima is not None and ultima.data == P[9]


def test_ultima_barra_ate_uma_data_passada():
    """O último fechamento até a data-com de um evento, mesmo que o ativo tenha negociado depois dela."""
    visao = b.painel().em(P[12])
    ate_10 = visao.ultima_barra("VALE3", ate=b.SEM_NEGOCIO_VALE3)  # sem negócio no 10: o do 9
    assert ate_10 is not None and ate_10.data == P[9]
    ate_11 = visao.ultima_barra("VALE3", ate=P[11])
    assert ate_11 is not None and ate_11.data == P[11]
    with pytest.raises(AcessoFuturoError):
        visao.ultima_barra("VALE3", ate=P[13])


def test_volume_medio_conta_sem_negocio_como_zero():
    visao = b.painel().em(P[11])  # janela de 21 pregões alcança só os 11 anteriores, um deles sem negócio
    assert visao.volume_medio("VALE3", 21) == Decimal("3000000.00") * 10 / 11
    assert visao.volume_medio("BOVA11", 21) == Decimal("120000000.00")
    assert b.painel().em(P[0]).volume_medio("BOVA11", 21) == 0  # sem histórico


def test_universo_do_mes_vigente():
    painel = b.painel()
    fevereiro = max(d for d in P if d.month == 2)
    assert painel.em(fevereiro).universo() == {"BOVA11", "PETR4", "VALE3", "BBDC4", "OGXP3"}
    marco = painel.em(min(d for d in P if d.month == 3))
    assert marco.universo() == {"BOVA11", "PETR4", "BBDC4"}
    assert marco.objetos_opcoes() == {"PETR4"}


def test_setor_do_fca():
    visao = b.painel().em(P[0])
    assert visao.setor("PETR4") == "Petróleo, Gás e Biocombustíveis"
    assert visao.setor("BOVA11") is None


def test_setor_e_o_da_versao_liberada_mais_recente_nao_o_do_maior_id():
    tabelas = b.quadros()
    petr4 = tabelas["empresas"].filter(pl.col("ticker") == "PETR4")
    versoes = pl.concat(
        [
            petr4.with_columns(
                pl.lit(900).alias("id_documento"), pl.lit("Setor B").alias("setor"), pl.lit(P[2]).alias("liberado_em")
            ),
            # Reapresentação liberada depois, com id_documento menor: é ela que vale.
            petr4.with_columns(
                pl.lit(150).alias("id_documento"), pl.lit("Setor C").alias("setor"), pl.lit(P[5]).alias("liberado_em")
            ),
        ]
    )
    tabelas["empresas"] = pl.concat([tabelas["empresas"], versoes.cast(tabelas["empresas"].schema)])
    painel = b.painel(tabelas)
    assert painel.em(P[1]).setor("PETR4") == "Petróleo, Gás e Biocombustíveis"
    assert painel.em(P[3]).setor("PETR4") == "Setor B"
    assert painel.em(P[6]).setor("PETR4") == "Setor C"


def test_ibov_do_pregao():
    assert b.painel().em(P[4]).ibov() == Decimal("57200.00")


def test_contador_de_acessos_e_maior_data_lida():
    painel = b.painel()
    assert painel.acessos == 0 and painel.maior_data_lida is None
    visao = painel.em(P[6])
    visao.barra("BOVA11")
    visao.cdi(P[5])
    assert painel.acessos == 2
    assert painel.maior_data_lida == P[6]


def test_painel_recusa_pregoes_depois_do_fim():
    tabelas = b.quadros()
    with pytest.raises(ValueError, match="depois do fim"):
        PainelPIT(
            inicio=P[0],
            fim=P[10],
            pregoes=list(P),
            precos=tabelas["precos"],
            macro=tabelas["macro"],
            universo=tabelas["universo"],
        )


def test_calendario_da_rodada():
    painel = b.painel(inicio=P[2], fim=P[30])
    assert painel.pregoes == P[2:31]
    assert painel.pregoes_antes(P[2], 21) == P[:2]


# --- carga via BaseEm -----------------------------------------------------------------------------------------


def test_painel_da_base_carrega_so_universo_e_extras(tmp_path: Path):
    tabelas = b.quadros()
    fora = (
        tabelas["precos"]
        .filter(pl.col("ticker") == "PETR4")
        .with_columns(pl.lit("ITUB4").alias("ticker"), pl.lit("BRITUBACNPR1").alias("isin"))
    )
    tabelas["precos"] = pl.concat([tabelas["precos"], fora]).cast(REGISTRO["precos"].schema)
    cfg = b.gravar_base(tmp_path, tabelas)
    with BaseEm(b.FIM, cfg=cfg) as base:
        so_universo = painel_da_base(base, b.INICIO).em(P[5])
        com_extra = painel_da_base(base, b.INICIO, extras=("ITUB4",)).em(P[5])
    assert so_universo.barra("ITUB4") is None
    assert so_universo.barra("PETR4") is not None
    assert com_extra.barra("ITUB4") is not None


def test_painel_da_base_em_d_no_meio_nao_ve_o_resto(tmp_path: Path):
    cfg = b.gravar_base(tmp_path)
    with BaseEm(P[20], cfg=cfg) as base:
        painel = painel_da_base(base, b.INICIO)
    assert painel.pregoes[-1] == P[20]
    with pytest.raises(AcessoFuturoError):
        painel.em(P[21])


def test_base_nao_apta_nao_chega_ao_painel(tmp_path: Path):
    cfg = b.gravar_base(tmp_path, apta=False)
    with pytest.raises(BaseNaoApta), BaseEm(b.FIM, cfg=cfg) as base:
        painel_da_base(base, b.INICIO)


def test_painel_da_base_vai_do_primeiro_ao_ultimo_pregao_do_periodo(tmp_path: Path):
    """Um Split vai de 1/jan a 31/dez: as datas pedidas não precisam ser pregões (uma leitura dos pregões só)."""
    cfg = b.gravar_base(tmp_path)
    with BaseEm(b.FIM, cfg=cfg) as base:
        painel = painel_da_base(base, date(2012, 1, 1), fim=date(2012, 2, 5))
        assert (painel.inicio, painel.fim) == (P[0], max(d for d in P if d <= date(2012, 2, 5)))
        with pytest.raises(SemPregoes, match="não tem pregões"):
            painel_da_base(base, date(2012, 3, 28))


def test_contar_pregoes_inclusive():
    painel = b.painel()
    assert painel.contar_pregoes(P[3], P[3]) == 1
    assert painel.contar_pregoes(P[3], P[7]) == 5
    assert painel.contar_pregoes(P[7], P[3]) == 0
    assert painel.contar_pregoes(date(2012, 2, 18), date(2012, 2, 23)) == 2  # carnaval: 20 e 21 sem pregão


def test_proventos_efetivos_entregam_cada_evento_uma_vez_no_data_ex():
    """Pedidos pregão a pregão com o pregão anterior, os eventos saem cada um no seu `efetivo_em`; o tardio (data-ex
    no pregão 43, liberado no 45) sai no pregão da liberação."""
    painel = b.painel()
    entregues: dict[date, list[str]] = {}
    anterior = None
    for t in P:
        lote = painel.em(t).proventos_efetivos(anterior)
        if lote:
            entregues[t] = [p.tipo for p in lote]
        anterior = t
    assert entregues == {
        P[15]: ["dividendo", "jcp"],
        P[21]: ["subscricao"],
        P[40]: ["desdobramento"],
        P[45]: ["dividendo"],
    }


def test_proventos_efetivos_nao_entregam_data_ex_futuro_mesmo_liberado():
    visao = b.painel().em(P[14])  # dividendo e JCP liberados no pregão 6, data-ex no 15
    assert visao.proventos_efetivos(None) == ()
    assert len(b.painel().em(P[15]).proventos_efetivos(None)) == 2


def test_provento_tardio_nao_aparece_antes_da_liberacao():
    painel = b.painel()
    assert painel.em(P[44]).proventos_efetivos(P[42]) == ()
    (tardio,) = painel.em(P[45]).proventos_efetivos(P[44])
    assert (tardio.data_ex, tardio.liberado_em, tardio.efetivo_em) == (P[43], P[45], P[45])
    assert painel.maior_data_lida is not None and painel.maior_data_lida <= P[45]


def test_opcoes_no_painel_pela_chave_com_classe_opcao_e_iv_do_ultimo_negocio():
    painel = b.painel()
    visao = painel.em(b.PREGOES[5])
    serie = visao.serie_opcao("PETRC21")
    assert serie is not None and (serie.tipo, serie.estilo, serie.vencimento) == ("call", "americana", b.VENCIMENTO)
    assert visao.barra(serie.chave) is None  # PETRC21 não negocia nos pregões ímpares
    ultima = visao.ultima_barra(serie.chave)
    assert ultima is not None and (ultima.data, ultima.classe) == (b.PREGOES[4], "opcao")
    iv = visao.iv_ultimo_negocio(serie.chave)
    assert iv is not None and iv[0] == b.PREGOES[4]
    assert painel.maior_data_lida is not None and painel.maior_data_lida <= b.PREGOES[5]
    assert visao.serie_opcao("NAOEXISTE") is None


def test_proventos_na_data_com_so_os_liberados():
    painel = b.painel()
    for i in range(14):
        painel.em(b.PREGOES[i])
    visao = painel.em(b.PREGOES[14])  # data-com do dividendo e do JCP de BBDC4 (liberados no 6)
    assert sorted(p.provento.tipo for p in visao.proventos_na_data_com("BBDC4")) == ["dividendo", "jcp"]
    assert visao.proventos_na_data_com("PETR4") == ()
    tardio = b.painel()
    for i in range(42):
        tardio.em(b.PREGOES[i])
    assert tardio.em(b.PREGOES[42]).proventos_na_data_com("BBDC4") == ()  # o de data-com 42 só sai no 45
