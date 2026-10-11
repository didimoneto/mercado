"""Checagens da sanidade (funções puras), benchmark da aleatória, registro e marca `suspeita` (Tarefa 7)."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import mercado_brinquedo as b
from pydantic import ValidationError

from mercado.backtest import sanidade as sn
from mercado.backtest.config import carregar_cfg_backtest
from mercado.backtest.metricas import Metricas, anualizar, calcular_metricas
from mercado.backtest.motor import Motor
from mercado.backtest.persistencia import texto_json
from mercado.backtest.trades import trades_da_rodada
from mercado.config import RAIZ_PROJETO

BENCHMARK = carregar_cfg_backtest(RAIZ_PROJETO / "config" / "backtest_benchmark.yaml")
PADRAO = carregar_cfg_backtest()


# --- checagens --------------------------------------------------------------------------------------------------------


def test_bh_dentro_e_fora_da_tolerancia_anual():
    n = 1975  # ~ 8 anos de retornos diários
    etf = 0.95
    dentro = sn.checar_bh("treino", 0.94, etf, n, Decimal("0.5"))
    erro = abs(anualizar(0.94, n) - anualizar(etf, n)) * 100  # type: ignore[operator]
    assert dentro.ok is True and dentro.valor == pytest.approx(erro) and dentro.limite == 0.5
    fora = sn.checar_bh("treino", 0.80, etf, n, Decimal("0.5"))
    assert fora.ok is False and fora.valor > 0.5  # type: ignore[operator]


def test_cdi_com_erro_absoluto_em_pontos_percentuais():
    assert sn.checar_cdi("validacao", 0.200000, 0.200050, Decimal("0.0001")).ok is True  # 0,005%
    fora = sn.checar_cdi("validacao", 0.2000, 0.2002, Decimal("0.0001"))  # 0,02%
    assert fora.ok is False and fora.valor == pytest.approx(0.02) and fora.limite == pytest.approx(0.01)


def _amostras(retornos: list[float], benchmark: float = 0.10, custos: float = 0.01) -> list[sn.AmostraAleatoria]:
    return [sn.AmostraAleatoria(i, r, benchmark, custos) for i, r in enumerate(retornos, start=1)]


def test_aleatoria_dentro_da_faixa_e_sem_lucro_sistematico():
    retornos = [0.09 + 0.004 * ((-1) ** i) * (i % 5) for i in range(20)]  # em torno de b − k = 9%
    faixa, lucro = sn.checar_aleatoria("treino", _amostras(retornos), Decimal(2), 20)
    assert faixa.ok is True and lucro.ok is True
    assert faixa.valor is not None and faixa.limite is not None and faixa.valor <= faixa.limite


def test_aleatoria_com_lucro_sistematico_reprova():
    retornos = [0.30 + 0.001 * i for i in range(20)]  # todas as sementes muito acima de b − k
    faixa, lucro = sn.checar_aleatoria("treino", _amostras(retornos), Decimal(2), 20)
    assert faixa.ok is False and lucro.ok is False


def test_aleatoria_com_poucas_sementes_reprova():
    faixa, _ = sn.checar_aleatoria("treino", _amostras([0.09, 0.091, 0.089]), Decimal(2), 20)
    assert faixa.ok is False and "mínimo de 20" in faixa.detalhe
    faixa, lucro = sn.checar_aleatoria("treino", _amostras([0.09]), Decimal(2), 20)
    assert faixa.ok is False and lucro.ok is False


def _vencimento(fechamento: str, desfecho: str, entregue: int) -> sn.VencimentoConferido:
    return sn.VencimentoConferido(
        data=date(2021, 5, 21),
        serie="BOVAE110",
        strike=Decimal("110.00"),
        fechamento_base=Decimal(fechamento),
        desfecho=desfecho,
        quantidade=1000,
        entregue=entregue,
    )


def test_venda_coberta_coerente_com_o_fechamento_do_objeto():
    exercida = _vencimento("110.01", "exercicio", 1000)  # R$ 0,01 dentro do dinheiro: exercício
    po = _vencimento("110.00", "po", 0)  # no strike: pó
    assert exercida.esperado == "exercicio" and po.esperado == "po"
    checagem = sn.checar_venda_coberta("validacao", [exercida, po], antecipados=1)
    assert checagem.ok is True and "1 exercícios, 1 pós, 1 exercício(s) antecipado(s)" in checagem.detalhe


def test_venda_coberta_incoerente_reprova():
    errados = [_vencimento("109.00", "exercicio", 1000), _vencimento("120.00", "exercicio", 500)]
    checagem = sn.checar_venda_coberta("validacao", errados, antecipados=0)
    assert checagem.ok is False and checagem.valor == 2 and "incoerentes" in checagem.detalhe


def test_venda_coberta_sem_vencimento_nao_se_aplica():
    checagem = sn.checar_venda_coberta("treino", [], antecipados=0)
    assert checagem.ok is None and "não era objeto de opções" in checagem.detalhe


def test_desempenho_e_sensibilidade():
    assert sn.checar_desempenho("treino", {"a": 12.0, "b": 290.0}, Decimal(300)).ok is True
    lenta = sn.checar_desempenho("treino", {"a": 12.0, "b": 301.0}, Decimal(300))
    assert lenta.ok is False and "b (301.0 s)" in lenta.detalhe
    assert sn.checar_desempenho("treino", {}, Decimal(300)).ok is None
    ok = sn.checar_sensibilidade("treino", Decimal("1.5"), (0.94, 0.93), {"aleatoria (média)": (0.5, 0.49)})
    assert ok.ok is True and "aleatoria (média)" in ok.detalhe
    assert sn.checar_sensibilidade("treino", Decimal("1.5"), (0.94, 0.95), {}).ok is False


def test_resultado_aprovado_so_sem_reprovadas():
    checagens = (
        sn.Checagem(nome="cdi", split="treino", ok=True, valor=0, limite=0.01, detalhe=""),
        sn.Checagem(nome="venda_coberta", split="treino", ok=None, valor=None, limite=None, detalhe=""),
    )
    resultado = _resultado(checagens)
    assert resultado.aprovada and sn.motivo_da_sanidade(resultado) is None
    reprovada = _resultado(
        (*checagens, sn.Checagem(nome="bh_bova11", split="validacao", ok=False, valor=1, limite=0.5, detalhe=""))
    )
    assert not reprovada.aprovada
    assert sn.motivo_da_sanidade(reprovada) == f"sanidade {reprovada.chave} fora da tolerância: bh_bova11/validacao"


# --- benchmark da aleatória -------------------------------------------------------------------------------------------


def test_benchmark_com_exposicao_zero_e_o_cdi_e_com_exposicao_total_segue_o_etf():
    caixa = Motor.novo(b.painel(), PADRAO).rodar([])
    m = calcular_metricas(caixa, [], split="treino")
    assert sn.benchmark_com_exposicao(caixa) == pytest.approx(m.benchmarks.cdi_acumulado, abs=1e-12)
    bh = Motor.novo(b.painel(), BENCHMARK).rodar([b.ordem("BOVA11", b.INICIO)])
    # ~100% em BOVA11 desde o pregão 1: o benchmark fica perto do retorno do ETF (65,90 / 60,00 − 1 = 9,833%).
    assert sn.benchmark_com_exposicao(bh) == pytest.approx(0.0983, abs=0.002)


def test_amostra_aleatoria_soma_custos_e_ir_sobre_o_capital():
    resultado = Motor.novo(b.painel(), PADRAO).rodar(b.ordens_ir())
    metricas = calcular_metricas(resultado, trades_da_rodada(resultado), split="treino")
    amostra = sn.amostra_aleatoria(3, resultado, metricas)
    c = metricas.custos_ir
    assert amostra.custos == pytest.approx(float((c.custos + c.ir_pago + c.ir_a_pagar_no_fim) / b.CAPITAL))
    assert amostra.retorno == metricas.carteira.retorno_total and amostra.semente == 3
    assert amostra.excesso == pytest.approx(amostra.retorno - (amostra.benchmark - amostra.custos))


# --- registro e suspeita ----------------------------------------------------------------------------------------------

CHAVE = sn.ChaveSanidade("carga-x", "a" * 40, None)


def _resultado(checagens: tuple[sn.Checagem, ...], *, base_apta: bool = True) -> sn.ResultadoSanidade:
    assert CHAVE.texto is not None
    return sn.ResultadoSanidade(
        chave=CHAVE.texto,
        carga_id=CHAVE.carga_id,
        commit=CHAVE.commit,
        diff_sha256=None,
        base_apta=base_apta,
        versao_estrategias="estrategias-1",
        checagens=checagens,
        rodadas=(),
    )


def test_chave_sem_commit_nao_existe_e_com_commit_resume_o_codigo():
    assert sn.ChaveSanidade("c", None, None).texto is None
    assert CHAVE.texto == f"carga-x-{'a' * 12}-limpo"
    assert sn.ChaveSanidade("c", "b" * 40, "d" * 64).texto == f"c-{'b' * 12}-{'d' * 12}"
    config = {"base": {"carga_id": "c"}, "codigo": {"commit": "b" * 40, "alterado": True, "diff_sha256": "d" * 64}}
    assert sn.ChaveSanidade.do_config(config) == sn.ChaveSanidade("c", "b" * 40, "d" * 64)


def _rodada_gravada(runs: Path, nome: str, chave: sn.ChaveSanidade, *, revisor: bool = True) -> Path:
    resultado = Motor.novo(b.painel(), PADRAO).rodar([])
    metricas = calcular_metricas(resultado, [], split="treino")
    diretorio = runs / nome
    (diretorio / "revisor").mkdir(parents=True)
    config = {
        "base": {"carga_id": chave.carga_id},
        "codigo": {"commit": chave.commit, "diff_sha256": chave.diff_sha256},
    }
    (diretorio / "config.json").write_text(json.dumps(config), encoding="utf-8")
    texto = texto_json(metricas.model_dump(mode="json"))
    (diretorio / "metricas.json").write_text(texto, encoding="utf-8")
    if revisor:
        (diretorio / "revisor" / "metricas.json").write_text(texto, encoding="utf-8")
    return diretorio


def _suspeita(arquivo: Path) -> str | None:
    return Metricas.model_validate_json(arquivo.read_text(encoding="utf-8")).suspeita


def test_sanidade_reprovada_marca_as_rodadas_da_mesma_chave_e_as_futuras(tmp_path: Path):
    reprovada = _resultado((sn.Checagem(nome="cdi", split="treino", ok=False, valor=1, limite=0.01, detalhe="x"),))
    mesma = _rodada_gravada(tmp_path, "treino-aaa", CHAVE)
    outra = _rodada_gravada(tmp_path, "treino-bbb", sn.ChaveSanidade("carga-y", "a" * 40, None))
    sn.gravar_sanidade(tmp_path, reprovada)
    assert sn.ler_sanidade(tmp_path, CHAVE) == reprovada
    gravado = json.loads((tmp_path / "sanidade" / f"{CHAVE.texto}.json").read_text(encoding="utf-8"))
    assert gravado["aprovada"] is False
    assert sn.marcar_rodadas(tmp_path, reprovada) == [mesma]
    motivo = sn.motivo_da_sanidade(reprovada)
    assert _suspeita(mesma / "metricas.json") == motivo and _suspeita(mesma / "revisor" / "metricas.json") == motivo
    assert _suspeita(outra / "metricas.json") is None
    # Uma Rodada nova com a mesma chave já nasce suspeita; base não apta soma o motivo dela.
    assert sn.suspeita_da_rodada(tmp_path, CHAVE, base_apta=True) == motivo
    assert sn.suspeita_da_rodada(tmp_path, CHAVE, base_apta=False) == f"{sn.motivo_base_nao_apta('carga-x')}; {motivo}"
    assert sn.suspeita_da_rodada(tmp_path, sn.ChaveSanidade("carga-y", "a" * 40, None), base_apta=True) is None
    # Sanidade aprovada depois (mesma chave): a marca sai.
    aprovada = _resultado((sn.Checagem(nome="cdi", split="treino", ok=True, valor=0, limite=0.01, detalhe=""),))
    sn.gravar_sanidade(tmp_path, aprovada)
    assert sn.marcar_rodadas(tmp_path, aprovada) == [mesma]
    assert _suspeita(mesma / "metricas.json") is None
    assert sn.marcar_rodadas(tmp_path, aprovada) == []  # nada muda na segunda vez


def test_sem_commit_nada_e_lido(tmp_path: Path):
    assert sn.ler_sanidade(tmp_path, sn.ChaveSanidade("c", None, None)) is None
    assert sn.suspeita_da_rodada(tmp_path, sn.ChaveSanidade("c", None, None), base_apta=True) is None


def test_texto_suspeita_compoe_base_nao_apta_e_sanidade_reprovada():
    reprovada = _resultado((sn.Checagem(nome="cdi", split="treino", ok=False, valor=1, limite=0.01, detalhe="x"),))
    aprovada = _resultado((sn.Checagem(nome="cdi", split="treino", ok=True, valor=0, limite=0.01, detalhe=""),))
    motivo = sn.motivo_da_sanidade(reprovada)
    base = sn.motivo_base_nao_apta("carga-x")
    assert sn.texto_suspeita(True, "carga-x", None) is None
    assert sn.texto_suspeita(True, "carga-x", aprovada) is None
    assert sn.texto_suspeita(False, "carga-x", aprovada) == base
    assert sn.texto_suspeita(True, "carga-x", reprovada) == motivo
    assert sn.texto_suspeita(False, "carga-x", reprovada) == f"{base}; {motivo}"


def test_marcar_rodadas_e_gravar_sanidade_nao_deixam_temporarios(tmp_path: Path):
    reprovada = _resultado((sn.Checagem(nome="cdi", split="treino", ok=False, valor=1, limite=0.01, detalhe="x"),))
    mesma = _rodada_gravada(tmp_path, "treino-aaa", CHAVE)
    sn.gravar_sanidade(tmp_path, reprovada)
    assert sn.marcar_rodadas(tmp_path, reprovada) == [mesma]
    assert not [p for p in tmp_path.rglob("*") if p.name.endswith((".tmp", ".gravando"))]


def test_chave_do_config_sem_a_procedencia_e_erro():
    """O `config.json` tem um contrato (`persistencia.montar_config`): sem as chaves da procedência não há chave."""
    with pytest.raises(ValidationError):
        sn.ChaveSanidade.do_config({"base": {"carga_id": "c"}})
    with pytest.raises(ValidationError):
        sn.ChaveSanidade.do_config({"base": {"carga_id": 1}, "codigo": {"commit": None, "diff_sha256": None}})
    vazia = {"base": {"carga_id": None}, "codigo": {"commit": None, "alterado": None, "diff_sha256": None}}
    assert sn.ChaveSanidade.do_config(vazia) == sn.ChaveSanidade(None, None, None)


def test_marcar_rodadas_ignora_sobras_de_gravacao_e_o_diretorio_da_sanidade(tmp_path: Path):
    """`.gravando-*`/`.antigo-*` (gravação interrompida ou concorrente) podem ter `config.json` truncado: não são
    Rodada e não podem derrubar a marcação; o diretório da sanidade também não é Rodada."""
    reprovada = _resultado((sn.Checagem(nome="cdi", split="treino", ok=False, valor=1, limite=0.01, detalhe="x"),))
    mesma = _rodada_gravada(tmp_path, "treino-aaa", CHAVE)
    for sobra in (".gravando-x", ".antigo-treino-aaa", sn.DIR_SANIDADE):
        (tmp_path / sobra).mkdir(exist_ok=True)
        (tmp_path / sobra / "config.json").write_text('{"base": {"carga_', encoding="utf-8")
    sn.gravar_sanidade(tmp_path, reprovada)
    assert sn.marcar_rodadas(tmp_path, reprovada) == [mesma]
    assert _suspeita(mesma / "metricas.json") == sn.motivo_da_sanidade(reprovada)
