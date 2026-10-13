"""`Metricas` sintéticas para os testes (dashboard do backtest, seleção do revisor): a Métrica-alvo, o Split e o
período são argumentos; o resto é um preenchimento válido do contrato `backtest.metricas.Metricas` (congelado, sem
campos extras) que cada teste ajusta por `**trocas`. É o único builder do contrato nos testes: quando `Metricas` muda,
só ele muda."""

from __future__ import annotations

from typing import Any

from mercado.backtest.metricas import LIMITE_DRAWDOWN, Metricas

INICIO_VALIDACAO, FIM_VALIDACAO, PREGOES_VALIDACAO = "2020-01-02", "2022-12-29", 745
INICIO_TESTE, FIM_TESTE, PREGOES_TESTE = "2023-01-02", "2025-12-30", 747


def metricas(
    sharpe: float | None,
    drawdown: float = 0.10,
    *,
    split: str = "validacao",
    inicio: str | None = None,
    fim: str | None = None,
    pregoes: int | None = None,
    **trocas: Any,
) -> Metricas:
    """As `Metricas` de uma Rodada com a Métrica-alvo `sharpe` e o drawdown máximo `drawdown` (o período padrão é o
    do Split). `trocas` substitui campos do topo; numa seção (dict), só as chaves dadas
    (`custos_ir={"custos": "12.34"}`)."""
    teste = split == "teste"
    base: dict[str, Any] = {
        "split": split,
        "inicio": inicio if inicio is not None else (INICIO_TESTE if teste else INICIO_VALIDACAO),
        "fim": fim if fim is not None else (FIM_TESTE if teste else FIM_VALIDACAO),
        "pregoes": pregoes if pregoes is not None else (PREGOES_TESTE if teste else PREGOES_VALIDACAO),
        "metrica_alvo": {
            "nome": "sharpe_cdi",
            "valor": sharpe,
            "limite_drawdown": LIMITE_DRAWDOWN,
            "drawdown_maximo": drawdown,
            "violacao_drawdown": drawdown > LIMITE_DRAWDOWN,
        },
        "carteira": {
            "capital_inicial": "100000.00",
            "patrimonio_final": "110000.00",
            "retorno_total": 0.1,
            "retorno_anualizado": 0.03,
            "sortino": None,
            "volatilidade": 0.15,
            "drawdown_pico": None,
            "drawdown_vale": None,
            "drawdown_duracao_pregoes": 0,
            "exposicao_media": 0.5,
            "turnover": 1.0,
            "turnover_anual": 0.5,
        },
        "benchmarks": {
            "cdi_acumulado": 0.2,
            "vs_cdi": -0.1,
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
            "custos": "0.00",
            "ir_pago": "0.00",
            "ir_retido_jcp": "0.00",
            "ir_a_pagar_no_fim": "0.00",
            "patrimonio_final_liquido_ir": "110000.00",
            "retorno_total_liquido_ir": 0.1,
        },
        "ordens": {
            "recebidas": 0,
            "recusadas": 0,
            "invalidas_na_leitura": 0,
            "nao_executadas": 0,
            "taxa_recusadas": None,
            "taxa_nao_executadas": None,
            "execucoes": 0,
        },
        "saude": {"opcoes_marcadas_por_modelo": 0, "leituras_painel": 0},
        "suspeita": None,
    }
    for chave, valor in trocas.items():
        atual = base.get(chave)
        base[chave] = {**atual, **valor} if isinstance(atual, dict) and isinstance(valor, dict) else valor
    return Metricas.model_validate(base)
