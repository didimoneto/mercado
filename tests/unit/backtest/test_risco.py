"""Regras de risco: dimensionamento por convicção e stop, tetos, lote e recusas (RF-09 a RF-12)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import CfgBacktest, cfg_backtest_padrao
from mercado.backtest.conta import Conta, Posicao
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.risco import (
    Abertura,
    Ajuste,
    Comprometido,
    Fechamento,
    Recusada,
    arredondar_ao_lote,
    avaliar_ordem,
    dimensionar_acao,
    limites_da_conta,
    risco_da_operacao,
)

D = Decimal
P = b.PREGOES
MARCO = min(d for d in P if d.month == 3)


def _cfg(**risco: object) -> CfgBacktest:
    cfg = cfg_backtest_padrao()
    return cfg.model_copy(update={"risco": cfg.risco.model_copy(update=risco)})


def _cfg_lote(fracionario: bool) -> CfgBacktest:
    cfg = cfg_backtest_padrao()
    return cfg.model_copy(update={"lote": cfg.lote.model_copy(update={"fracionario": fracionario})})


def _avaliar(ordem, cfg=None, conta=None, t=None, comprometido=None, precos=None):  # type: ignore[no-untyped-def]
    t = t or ordem.data_decisao
    visao = b.painel().em(t)
    conta = conta or Conta.nova(D("100000"))
    return avaliar_ordem(
        ordem,
        visao,
        conta,
        cfg or cfg_backtest_padrao(),
        precos=precos or {},
        comprometido=comprometido or Comprometido(),
    )


@pytest.mark.parametrize(("conviccao", "risco"), [(1, "200"), (2, "400"), (3, "600"), (4, "800"), (5, "1000")])
def test_risco_por_conviccao(conviccao: int, risco: str):
    assert risco_da_operacao(D("100000"), conviccao, cfg_backtest_padrao()) == D(risco)


def test_limites_da_conta_pelas_regras():
    cfg = _cfg(fator_conviccao=(D("0.1"), D("0.2"), D("0.3"), D("0.4"), D("0.5")))
    r = cfg.risco
    t = limites_da_conta(D("200000"), cfg)
    assert t.teto_ativo == D("200000") * r.teto_ativo and t.teto_setor == D("200000") * r.teto_setor
    assert t.margem_exposicao(D("50000")) == D("200000") * r.exposicao_bruta_max - D("50000")
    assert t.margem_premios(D("3000")) == D("200000") * r.teto_premio_opcoes - D("3000")
    assert t.premio_max_operacao == D("200000") * r.premio_opcao_max
    assert t.risco_da_operacao(5) == risco_da_operacao(D("200000"), 5, cfg) == D("200000") * r.risco_por_operacao / 2
    assert t.riscos_por_conviccao == tuple(risco_da_operacao(D("200000"), c, cfg) for c in range(1, 6))
    for fora in (0, 6):  # sem índice negativo nem estouro silencioso
        with pytest.raises(ValueError, match="convicção fora de 1 a 5"):
            t.risco_da_operacao(fora)


def _dimensionar(stop, conviccao, limites, cfg=None, preco="20"):  # type: ignore[no-untyped-def]
    return dimensionar_acao(
        b.ordem("PETR4", P[3], stop=stop, conviccao=conviccao),
        patrimonio=D("100000"),
        preco_referencia=D(preco),
        limites=limites,
        cfg=cfg or cfg_backtest_padrao(),
    )


def test_dimensionamento_pelo_stop():
    abertura = _dimensionar(D("19"), 3, {"caixa livre": D("100000")})
    assert isinstance(abertura, Abertura)
    assert (abertura.quantidade, abertura.referencia, abertura.ajustes) == (600, D("20"), ())  # 1.000 × 0,6 / 1


def test_teto_reduz_e_registra_o_motivo():
    abertura = _dimensionar(D("19.90"), 5, {"teto por ativo": D("20000"), "caixa livre": D("100000")})
    assert isinstance(abertura, Abertura)
    assert abertura.quantidade == 1000  # risco pediria 1.000 / 0,10 = 10.000 ações; o teto de 20% paga 1.000
    assert abertura.ajustes == ("reduzida pelo teto por ativo: de 10000 para 1000",)


@pytest.mark.parametrize(("fracionario", "esperado"), [(True, 650), (False, 600)])
def test_arredondamento_ao_lote(fracionario: bool, esperado: int):
    cfg = _cfg_lote(fracionario)
    assert arredondar_ao_lote(D("650.9"), cfg.lote) == esperado
    assert arredondar_ao_lote(D("-3"), cfg.lote) == 0


def test_abaixo_do_lote_minimo_e_recusada():
    recusada = _dimensionar(D("10"), 1, {"caixa livre": D("100000")}, cfg=_cfg_lote(False))
    assert isinstance(recusada, Recusada)
    assert recusada.motivo == "abaixo do lote mínimo (100)"  # 200 / 10 = 20 ações < 100
    recusada = _dimensionar(D("19"), 5, {"caixa livre": D("15")})
    assert isinstance(recusada, Recusada)
    assert recusada.motivo == "abaixo do lote mínimo (1), limitada pelo caixa livre"


def test_sem_stop_so_os_limites_dimensionam():
    abertura = _dimensionar(None, 5, {"teto por ativo": D("100000"), "caixa livre": D("90000")}, preco="60")
    assert isinstance(abertura, Abertura)
    assert (abertura.quantidade, abertura.ajustes) == (1500, ())


# --- avaliar_ordem no brinquedo --------------------------------------------------------------------------------


def test_abertura_aceita_com_preco_de_fechamento_de_d():
    avaliacao = _avaliar(b.ordem("PETR4", P[3], stop=D("19.15"), conviccao=3))
    assert isinstance(avaliacao, Abertura)
    assert avaliacao.referencia == D("20.15")  # fechamento de D
    assert avaliacao.quantidade == 600  # 600 / (20,15 − 19,15)


def test_teto_por_ativo_no_brinquedo():
    avaliacao = _avaliar(b.ordem("PETR4", P[3], stop=D("20.05"), conviccao=5))
    assert isinstance(avaliacao, Abertura)
    assert avaliacao.quantidade == 992  # 20.000 / 20,15 = 992,5 (risco pediria 10.000)
    assert avaliacao.ajustes == ("reduzida pelo teto por ativo: de 10000 para 992",)


def test_teto_por_setor():
    avaliacao = _avaliar(b.ordem("PETR4", P[3], stop=D("20.05")), cfg=_cfg(teto_setor=D("0.05")))
    assert isinstance(avaliacao, Abertura)
    assert avaliacao.quantidade == 248  # 5.000 / 20,15
    assert avaliacao.ajustes[0].startswith("reduzida pelo teto por setor")


def test_teto_por_setor_soma_posicoes_do_mesmo_setor():
    conta = Conta.nova(D("96000"))
    conta.posicoes["VALE3"] = Posicao("VALE3", 100, D("40"), "acao", "t", P[0], 5)
    cfg = _cfg(teto_setor=D("0.05"))
    precos = {"VALE3": D("39.88")}
    # VALE3 é de outro setor: o teto de PETR4 continua 5% do patrimônio inteiro.
    avaliacao = _avaliar(b.ordem("PETR4", P[3], stop=D("20.05")), cfg=cfg, conta=conta, precos=precos)
    assert isinstance(avaliacao, Abertura)
    patrimonio = D("96000") + 100 * D("39.88")
    assert avaliacao.quantidade == int(patrimonio * D("0.05") / D("20.15"))


def test_etf_fica_fora_do_teto_de_setor():
    avaliacao = _avaliar(b.ordem("BOVA11", P[3], stop=D("60.20")), cfg=_cfg(teto_setor=D("0.01")))
    assert isinstance(avaliacao, Abertura)
    assert "setor" not in " ".join(avaliacao.ajustes)


def test_exposicao_bruta_e_caixa_comprometidos_no_mesmo_pregao():
    cfg = _cfg(teto_ativo=D(1), exigir_stop=False)
    comprometido = Comprometido()
    primeira = _avaliar(b.ordem("BOVA11", P[3]), cfg=cfg, comprometido=comprometido)
    assert isinstance(primeira, Abertura) and primeira.quantidade == 1658  # 100.000 / 60,30 = 1.658,4
    segunda = _avaliar(b.ordem("PETR4", P[3]), cfg=cfg, comprometido=comprometido)
    assert isinstance(segunda, Abertura) and segunda.quantidade == 1  # sobram 100.000 − 99.977,40 = 22,60
    terceira = _avaliar(b.ordem("VALE3", P[3]), cfg=cfg, comprometido=comprometido)
    assert isinstance(terceira, Recusada)
    assert terceira.motivo.startswith("abaixo do lote mínimo (1), limitada pelo")


@pytest.mark.parametrize(
    ("ordem", "trecho"),
    [
        (b.ordem("VALE3", MARCO, stop=D("30")), "fora do Universo"),
        (b.ordem("ITUB4", P[3], stop=D("30")), "fora do Universo"),
        (b.ordem("PETR4", P[3]), "sem stop"),
        (b.ordem("PETR4", P[3], stop=D("20.15")), "stop 20.15 não fica abaixo"),
        (b.ordem("PETR4", P[3], stop=D("19"), alvo=D("20.10")), "alvo 20.10 não fica acima"),
        (b.ordem("PETR4", P[3], instrumento="call", series=["PETRC21"]), "Ordem de abertura sem stop"),
        (b.ordem("PETR4", P[3], acao="fechar"), "sem posição em PETR4 para fechar"),
        (b.ordem("PETR4", P[3], acao="ajustar", stop=D("19")), "sem posição em PETR4 para ajustar"),
    ],
)
def test_recusas(ordem, trecho: str):  # type: ignore[no-untyped-def]
    avaliacao = _avaliar(ordem)
    assert isinstance(avaliacao, Recusada)
    assert trecho in avaliacao.motivo


def test_instrumento_nao_permitido_pelas_regras():
    cfg = _cfg(instrumentos_permitidos=("acao",))
    avaliacao = _avaliar(b.ordem("PETR4", P[3], instrumento="call", series=["PETRC21"]), cfg=cfg)
    assert isinstance(avaliacao, Recusada)
    assert avaliacao.motivo == "instrumento call não permitido pelas Regras de risco"


def test_posicao_existente_exige_ajustar_ou_fechar():
    conta = Conta.nova(D("90000"))
    conta.posicoes["PETR4"] = Posicao("PETR4", 100, D("20"), "acao", "t", P[0], 5)
    precos = {"PETR4": D("20.15")}
    avaliacao = _avaliar(b.ordem("PETR4", P[3], stop=D("19")), conta=conta, precos=precos)
    assert isinstance(avaliacao, Recusada) and "já há posição" in avaliacao.motivo
    fechar = _avaliar(b.ordem("PETR4", P[3], acao="fechar"), conta=conta, precos=precos)
    assert isinstance(fechar, Fechamento) and fechar.quantidade == 100
    ajustar = _avaliar(b.ordem("PETR4", P[3], acao="ajustar", stop=D("19")), conta=conta, precos=precos)
    assert ajustar == Ajuste(ajustar.ordem, Gatilhos(stop=D("19")))


def test_fechamento_repetido_no_mesmo_pregao():
    conta = Conta.nova(D("90000"))
    conta.posicoes["PETR4"] = Posicao("PETR4", 100, D("20"), "acao", "t", P[0], 5)
    comprometido = Comprometido()
    precos = {"PETR4": D("20.15")}
    fechar = b.ordem("PETR4", P[3], acao="fechar")
    assert isinstance(_avaliar(fechar, conta=conta, precos=precos, comprometido=comprometido), Fechamento)
    assert isinstance(_avaliar(fechar, conta=conta, precos=precos, comprometido=comprometido), Recusada)


def test_abertura_repetida_no_mesmo_pregao():
    comprometido = Comprometido()
    ordem = b.ordem("PETR4", P[3], stop=D("19"))
    assert isinstance(_avaliar(ordem, comprometido=comprometido), Abertura)
    segunda = _avaliar(ordem, comprometido=comprometido)
    assert isinstance(segunda, Recusada) and "já há posição" in segunda.motivo


def test_fechamento_do_dia_libera_caixa_e_exposicao_para_a_abertura():
    conta = Conta.nova(D("10"))
    conta.posicoes["VALE3"] = Posicao("VALE3", 2500, D("40"), "acao", "t", P[0], 5)
    precos = {"VALE3": D("39.88")}  # fechamento de P[3]
    cfg = _cfg(teto_ativo=D(1), teto_setor=D(1), exigir_stop=False)
    comprometido = Comprometido()
    sem_fechar = _avaliar(b.ordem("BOVA11", P[3]), cfg=cfg, conta=conta, precos=precos, comprometido=Comprometido())
    assert isinstance(sem_fechar, Recusada)
    fechar = _avaliar(b.ordem("VALE3", P[3], acao="fechar"), conta=conta, precos=precos, comprometido=comprometido)
    assert isinstance(fechar, Fechamento) and comprometido.liberado == 2500 * D("39.88")
    abrir = _avaliar(b.ordem("BOVA11", P[3]), cfg=cfg, conta=conta, precos=precos, comprometido=comprometido)
    assert isinstance(abrir, Abertura)
    assert abrir.quantidade == int((D("10") + 2500 * D("39.88")) / D("60.30"))


def test_comprometido_soma_compras_por_setor_e_fechamentos():
    comprometido = Comprometido()
    abertura = _avaliar(b.ordem("PETR4", P[3], stop=D("19.15"), conviccao=3), comprometido=comprometido)
    assert isinstance(abertura, Abertura)
    assert comprometido.compras == {"PETR4": ("Petróleo, Gás e Biocombustíveis", 600 * D("20.15"))}
    assert comprometido.total == comprometido.no_setor("Petróleo, Gás e Biocombustíveis") == 600 * D("20.15")
    assert comprometido.no_setor("Extração Mineral") == 0 and comprometido.liberado == 0


# --- ajustar: os gatilhos resultantes passam pelas Regras de risco (RF-09) ------------------------------------

REF = D("20.15")  # fechamento de PETR4 em P[3]


def _conta_com_petr4(quantidade: int = 100, stop: str | None = "19", caixa: str = "90000", conviccao: int = 5) -> Conta:
    """PETR4 aberta com `conviccao`, stop (19), alvo 25 e prazo 10; precificada a 20,15 no fechamento de P[3]."""
    conta = Conta.nova(D(caixa))
    gatilhos = Gatilhos(stop=None if stop is None else D(stop), alvo=D("25"), prazo_pregoes=10)
    conta.posicoes["PETR4"] = Posicao("PETR4", quantidade, D("20"), "acao", "t", P[0], conviccao, gatilhos)
    return conta


def _ajustar(conta: Conta, cfg: CfgBacktest | None = None, **campos: object):  # type: ignore[no-untyped-def]
    ordem = b.ordem("PETR4", P[3], acao="ajustar", **campos)
    return _avaliar(ordem, cfg=cfg, conta=conta, precos={"PETR4": REF})


def test_ajuste_so_de_stop_mantem_alvo_e_prazo():
    ajuste = _ajustar(_conta_com_petr4(), stop=D("19.50"))
    assert isinstance(ajuste, Ajuste)
    assert ajuste.gatilhos == Gatilhos(D("19.50"), D("25"), 10)


def test_ajuste_com_campos_nulos_mantem_os_gatilhos():
    ajuste = _ajustar(_conta_com_petr4(), prazo_pregoes=3)
    assert isinstance(ajuste, Ajuste)
    assert ajuste.gatilhos == Gatilhos(D("19"), D("25"), 3)


def test_ajuste_que_deixa_a_posicao_sem_stop_e_recusado():
    recusada = _ajustar(_conta_com_petr4(stop=None), alvo=D("26"))
    assert isinstance(recusada, Recusada)
    assert recusada.motivo == "ajuste deixaria PETR4 sem stop (as Regras de risco exigem stop)"


def test_sem_exigir_stop_o_ajuste_pode_seguir_sem_stop_e_o_primeiro_stop_e_livre():
    cfg = _cfg(exigir_stop=False)
    sem_stop = _conta_com_petr4(quantidade=10_000, stop=None, caixa="0")
    assert _ajustar(sem_stop, cfg=cfg, alvo=D("26")) == Ajuste(
        b.ordem("PETR4", P[3], acao="ajustar", alvo=D("26")), Gatilhos(None, D("26"), 10)
    )
    # Perda até o stop (10.000 × 10,15) muito acima do risco, mas qualquer stop aperta uma posição sem stop.
    primeiro = _ajustar(sem_stop, cfg=cfg, stop=D("10"), conviccao=1)
    assert isinstance(primeiro, Ajuste) and primeiro.gatilhos.stop == D("10")


def test_stop_apertado_e_sempre_aceito():
    # 10.000 ações: a perda até 19,10 (10.500) passa do risco (convicção 1: 403), mas o stop só aperta.
    ajuste = _ajustar(_conta_com_petr4(quantidade=10_000, caixa="0", conviccao=1), stop=D("19.10"), conviccao=1)
    assert isinstance(ajuste, Ajuste) and ajuste.gatilhos.stop == D("19.10")


def test_stop_afrouxado_dentro_do_risco_e_aceito():
    # 100 ações, de 19 para 18: perda até o stop 100 × 2,15 = 215 <= 92.015 × 1% = 920,15.
    ajuste = _ajustar(_conta_com_petr4(), stop=D("18"))
    assert isinstance(ajuste, Ajuste) and ajuste.gatilhos.stop == D("18")


def test_stop_afrouxado_alem_do_risco_e_recusado():
    # 10.000 ações, de 19 para 0,01: perda até o stop 201.400 >> 201.500 × 1% × 0,2 = 403.
    recusada = _ajustar(_conta_com_petr4(quantidade=10_000, caixa="0", conviccao=1), stop=D("0.01"), conviccao=1)
    assert isinstance(recusada, Recusada)
    assert recusada.motivo == (
        "stop afrouxado de 19 para 0.01: perda até o stop (201400.00) passa do risco da operação da convicção da "
        "abertura (1: 403.00)"
    )


def test_stop_afrouxado_usa_a_conviccao_da_abertura_nao_a_do_ajuste():
    # Aberta com convicção 1: de 19 para 18 perde 100 × 2,15 = 215 > 92.015 × 1% × 0,2 = 184,03 (cabia nos 920,15
    # da convicção 5 do ajuste, mas o ajuste não renova o orçamento de risco).
    recusada = _ajustar(_conta_com_petr4(conviccao=1), stop=D("18"), conviccao=5)
    assert isinstance(recusada, Recusada)
    assert recusada.motivo.endswith("passa do risco da operação da convicção da abertura (1: 184.03)")
    # A mesma posição aberta com convicção 5 aceita, mesmo com o ajuste em convicção 1.
    ajuste = _ajustar(_conta_com_petr4(conviccao=5), stop=D("18"), conviccao=1)
    assert isinstance(ajuste, Ajuste) and ajuste.gatilhos.stop == D("18")


@pytest.mark.parametrize(
    ("campos", "trecho"),
    [
        ({"stop": D("20.15")}, "stop 20.15 não fica abaixo do preço de referência 20.15"),
        ({"stop": D("21")}, "stop 21 não fica abaixo"),
        ({"alvo": D("20.10")}, "alvo 20.10 não fica acima do preço de referência 20.15"),
    ],
)
def test_ajuste_com_gatilho_do_lado_errado_da_referencia_e_recusado(campos: dict[str, D], trecho: str):
    recusada = _ajustar(_conta_com_petr4(), **campos)
    assert isinstance(recusada, Recusada) and trecho in recusada.motivo
