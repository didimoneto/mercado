"""Partes do relatório da Rodada lidas das Decisões gravadas (`mercado.rodada.decisoes`) e dos trades
(`mercado.rodada.relatorio`): validade (1ª/2ª tentativa, sem novas posições), falhas e erros de validação mais
frequentes (local sem índice), códigos diferentes entre Decisões, métricas por convicção, reaproveitamento das
referências e a renderização (aviso de simulação, Rodada inválida, contaminação pendente, código misto, nada de uma
Decisão individual fora do Treino); os agregados do revisor e a regra única "Decisão concluída → Ordens"."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from mercado.analista.chamar import (
    IsolamentoDecisao,
    RegistroInvalido,
    ResumoDecisao,
    UsoDecisao,
    UsoTentativa,
    UsoTotal,
    ler_tentativas,
)
from mercado.arquivos import texto_json
from mercado.backtest.ordens import Ordem, linha_jsonl
from mercado.backtest.persistencia import Codigo
from mercado.rodada import modelos as m
from mercado.rodada import relatorio as rel
from mercado.rodada.datas import hash_das_datas
from mercado.rodada.decisoes import (
    AgregadosDecisoes,
    agregados,
    codigos_das_decisoes,
    decisoes_gravadas,
    falhas_e_erros,
    validade,
)
from mercado.rodada.orquestrador import divergencia_da_base
from mercado.rodada.referencias import LadoReferencia, Referencias, semeada
from mercado.rodada.registro import arquivar, ordens_da_decisao

D1, D2, D3, D4 = date(2012, 1, 5), date(2012, 1, 19), date(2012, 2, 2), date(2012, 2, 16)
CODIGO_A = Codigo(commit="a" * 40, diff_sha256=None)
CODIGO_B = Codigo(commit="b" * 40, diff_sha256="c" * 64)


def _registro(
    pasta: Path,
    d: date,
    status: str | None,
    tentativas: list[dict[str, Any]],
    *,
    codigo: Codigo | None = CODIGO_A,
) -> None:
    """Um registro no formato de `chamar.gravar_registro` (`tentativas/<k>.json` com falha e erros)."""
    pasta.mkdir(parents=True, exist_ok=True)
    for k, t in enumerate(tentativas, start=1):
        dados = {"numero": k, "falha": None, "erro": None, "erros_validacao": [], "bruto": None, "uso": {}, **t}
        (pasta / "tentativas").mkdir(exist_ok=True)
        (pasta / "tentativas" / f"{k}.json").write_text(texto_json(dados), encoding="utf-8")
    total = UsoTotal(tentativas=len(tentativas), duracao_s=3.0 * len(tentativas), custo_usd=0.01, tokens={}, modelos=[])
    uso = UsoDecisao(
        por_tentativa=[UsoTentativa(numero=1, duracao_s=3.0, uso={}, limite=None)],
        total=total,
        modelo_pedido="sonnet",
        esforco="low",
    )
    (pasta / "uso.json").write_text(texto_json(uso.model_dump(mode="json")), encoding="utf-8")
    if status is None:
        return
    resumo = ResumoDecisao(
        status=status,  # type: ignore[arg-type]
        motivo="m",
        d=d,
        versao="v001",
        versao_congelada=True,
        tentativas=len(tentativas),
        ordens=0,
        falhas=[t.get("falha") for t in tentativas],
        isolamento=IsolamentoDecisao(acessos_fora=[], permissoes_negadas=[]),
        codigo=codigo,
    )
    (pasta / "resultado.json").write_text(texto_json(resumo.model_dump(mode="json")), encoding="utf-8")


def _invalida(*erros: str) -> dict[str, Any]:
    return {"falha": "validacao", "erros_validacao": list(erros)}


@pytest.fixture
def rodada(tmp_path: Path) -> Path:
    dec = tmp_path / "decisoes"
    _registro(dec / D1.isoformat(), D1, "valida", [{}])
    _registro(
        dec / D2.isoformat(),
        D2,
        "valida",
        [_invalida("novas[0].ativo: XPTO3 fora do Universo em 2012-01-19", "novas[1].stop: stop acima do preço"), {}],
    )
    _registro(
        dec / D3.isoformat(),
        D3,
        "sem_novas_posicoes",
        [_invalida("novas[2].ativo: ABCD4 fora do Universo em 2012-02-02"), {"falha": "formato", "erro": "sem json"}],
        codigo=CODIGO_B,
    )
    _registro(dec / D4.isoformat(), D4, None, [{"falha": "processo", "erro": "morreu"}])  # interrompida
    return tmp_path


def test_validade_separa_1a_2a_e_sem_novas_posicoes(rodada: Path) -> None:
    v = validade(decisoes_gravadas(rodada), total=6)
    assert v == rel.Validade(total=6, feitas=3, valida_1a=1, valida_2a=1, sem_novas_posicoes=1, violacoes=0)
    assert v.taxa == pytest.approx(2 / 3)
    assert rel.Validade(total=2, feitas=0, valida_1a=0, valida_2a=0, sem_novas_posicoes=0, violacoes=0).taxa is None


def test_agregados_do_revisor_sao_funcao_so_das_decisoes_concluidas(rodada: Path) -> None:
    """Sem id de Rodada, uso, durações nem pausas: a mesma Rodada feita de uma vez ou retomada depois de uma pausa
    (registro arquivado em `pausa-<n>/`, com o uso dela) dá o mesmo `decisoes.json`."""
    antes = agregados(decisoes_gravadas(rodada), 6)
    assert set(AgregadosDecisoes.model_fields) == {"validade", "taxa_validade", "falhas"}
    assert antes.taxa_validade == pytest.approx(2 / 3) and antes.falhas == {"formato": 1, "validacao": 2}
    arquivar(rodada / "decisoes" / D4.isoformat(), "pausa")  # a interrompida, arquivada como numa retomada
    assert agregados(decisoes_gravadas(rodada), 6) == antes


def test_falhas_e_erros_mais_frequentes_agrupados_pelo_local(rodada: Path) -> None:
    falhas, erros = falhas_e_erros(decisoes_gravadas(rodada))
    assert falhas == {"formato": 1, "validacao": 2}  # a Decisão interrompida (sem resultado.json) não entra
    assert [(e.local, e.ocorrencias, e.decisoes) for e in erros] == [("novas[*].ativo", 2, 2), ("novas[*].stop", 1, 1)]
    assert erros[0].exemplo == "novas[0].ativo: XPTO3 fora do Universo em 2012-01-19"  # a 1ª, em ordem de Data


def test_codigos_diferentes_entre_decisoes(rodada: Path) -> None:
    codigos = codigos_das_decisoes(decisoes_gravadas(rodada))
    assert codigos == {"a" * 12: [D1, D2], f"{'b' * 12} + mudanças locais {'c' * 12}": [D3]}


def test_tentativa_fora_do_formato_e_erro(rodada: Path) -> None:
    (rodada / "decisoes" / D1.isoformat() / "tentativas" / "1.json").write_text("{", encoding="utf-8")
    with pytest.raises(RegistroInvalido, match="fora do formato"):
        ler_tentativas(rodada / "decisoes" / D1.isoformat())
    assert ler_tentativas(rodada / "nada") == []


def test_metricas_por_conviccao() -> None:
    trades = pl.DataFrame(
        {
            "conviccao": [3, 3, 5, None, 3],
            "aberto": [False, False, False, False, True],
            "pnl_liquido": [Decimal("10.00"), Decimal("-4.00"), Decimal("7.50"), Decimal("1.00"), Decimal("2.00")],
            "retorno": [0.10, -0.04, 0.075, 0.01, None],
        },
        schema={"conviccao": pl.Int64, "aberto": pl.Boolean, "pnl_liquido": pl.Decimal(18, 2), "retorno": pl.Float64},
    )
    linhas = rel.por_conviccao(trades)
    assert [(x.conviccao, x.trades, x.fechados) for x in linhas] == [(3, 3, 2), (5, 1, 1), (None, 1, 1)]
    tres = linhas[0]
    assert tres.hit_rate == pytest.approx(0.5) and tres.retorno_medio == pytest.approx(0.03)
    assert tres.pnl_liquido == Decimal("8.00")  # fechados e abertos no fim


def _config(**campos: Any) -> m.ConfigRodada:
    base: dict[str, Any] = {
        "id": "v001-treino-amostrada-1", "versao": "v001", "versao_tag": "analista-v001", "vault_commit": "f" * 40,
        "modelo": "sonnet", "esforco": "low", "schema_snapshot": 1, "contrato_ordem": 1, "split": "treino",
        "incluir_teste": False, "tipo": "amostrada", "anonimizado": False, "semente": None,
        "inicio": date(2012, 1, 2), "fim": date(2012, 3, 30), "pregoes": 60, "pregoes_sha256": "0" * 64,
        "datas_de_decisao": {"quantidade": 6, "sha256": "1" * 64, "primeira": D1, "ultima": D4},
        "carga_id": "carga-1", "codigo": CODIGO_A,
    }  # fmt: skip
    return m.ConfigRodada.model_validate({**base, **campos})


def test_referencias_so_servem_para_o_mesmo_split_periodo_base_e_sementes() -> None:
    config = _config()
    refs = Referencias(
        split="treino", inicio=config.inicio, fim=config.fim, carga_id="carga-1", incluir_teste=False,
        sementes_aleatoria=5, rodadas=[],
    )  # fmt: skip
    assert refs.serve_para(config, 5)
    assert not refs.serve_para(config, 3)
    assert not refs.serve_para(_config(carga_id="carga-2"), 5)
    assert not refs.serve_para(_config(fim=date(2012, 3, 29)), 5)


def _dados(rodada: Path, estado: m.EstadoRodada, config: m.ConfigRodada) -> rel.DadosRelatorio:
    decisoes = decisoes_gravadas(rodada)
    falhas, erros = falhas_e_erros(decisoes)
    return rel.DadosRelatorio(
        config=config,
        estado=estado,
        metricas=None,
        conviccao=[],
        validade=validade(decisoes, 6),
        falhas=falhas,
        erros=erros,
        codigos=codigos_das_decisoes(decisoes),
        duracao_max_s=6.0,
        referencias=None,
        contaminacao=None,
        situacao_par="o par v001-treino-completa-anon-1 ainda não concluiu (pausada)",
    )


def test_relatorio_de_rodada_invalida_por_vazamento_com_codigo_misto(rodada: Path) -> None:
    estado = m.EstadoRodada(
        status="invalida",
        motivo="vazamento no Snapshot",
        causa="vazamento",
        decisoes=m.ContagemDecisoes(total=6, feitas=3, valida=2, sem_novas_posicoes=1),
    )
    config = _config(par="v001-treino-completa-anon-1", tipo="completa")
    texto = rel.relatorio_md(_dados(rodada, estado, config))
    assert texto.startswith("# Relatório da Rodada v001-treino-amostrada-1\n\n") and rel.AVISO_SIMULACAO in texto
    assert "**Rodada inválida por vazamento** (RF-26)" in texto
    assert "as métricas do motor só existem na Rodada concluída" in texto
    assert "| Válidas na 1ª tentativa | 1 |" in texto and "| Válidas na 2ª tentativa | 1 |" in texto
    assert "**66.7%** (**abaixo da** meta de 98% do PRD)" in texto
    assert "| `novas[*].ativo` | 2 | 2 |" in texto
    assert "Ainda não medida: o par v001-treino-completa-anon-1 ainda não concluiu (pausada)." in texto
    assert "**Decisões tomadas por códigos diferentes**" in texto and f"- {'a' * 12}: 2 Decisões" in texto
    assert texto == rel.relatorio_md(_dados(rodada, estado, config))  # determinístico (sem relógio)


def test_divergencia_nao_e_lida_como_contaminacao(rodada: Path) -> None:
    estado = m.EstadoRodada(
        status="invalida", motivo="retomada divergente", causa="divergencia", decisoes=m.ContagemDecisoes(total=6)
    )
    texto = rel.relatorio_md(_dados(rodada, estado, _config()))
    assert "divergência da retomada" in texto and "Não é contaminação nem vazamento" in texto
    assert "Rodada inválida por vazamento" not in texto and "## Contaminação" not in texto  # sem par


def test_fora_do_treino_o_relatorio_nao_mostra_decisao_individual(rodada: Path) -> None:
    """ADR 0002: na Validação, os erros vão sem a mensagem de exemplo (ativo, data) e o código, sem as Datas."""
    estado = m.EstadoRodada(status="pausada", causa="limite_de_uso", decisoes=m.ContagemDecisoes(total=6, pausas=2))
    treino = rel.relatorio_md(_dados(rodada, estado, _config()))
    validacao = rel.relatorio_md(_dados(rodada, estado, _config(split="validacao")))
    assert "XPTO3" in treino and "| Exemplo |" in treino and "(2012-01-05 a 2012-01-19)" in treino
    assert "| Pausas (limite de uso) | 2 |" in treino  # as pausas vêm do estado.json, não das Decisões
    assert "| `novas[*].ativo` | 2 | 2 |" in validacao and "Sem as mensagens de exemplo" in validacao
    assert "XPTO3" not in validacao and "| Exemplo |" not in validacao
    assert f"- {'a' * 12}: 2 Decisões\n" in validacao and not any(
        d.isoformat() in validacao for d in (D1, D2, D3)
    )  # nenhuma Data de decisão (o período do Split continua)


def _lado(estrategia: str, alvo: float | None, semente: int | None = None) -> LadoReferencia:
    return LadoReferencia(
        estrategia=estrategia, semente=semente, rodada=f"r-{estrategia}-{semente}", metrica_alvo=alvo,
        violacao_drawdown=False, drawdown_maximo=0.1, retorno_total=0.05, hit_rate=None, trades_fechados=0,
    )  # fmt: skip


def test_metrica_alvo_por_estrategia_na_ordem_e_aleatoria_pela_media() -> None:
    config = _config()
    refs = Referencias(
        split="treino", inicio=config.inicio, fim=config.fim, carga_id="carga-1", incluir_teste=False,
        sementes_aleatoria=3,
        rodadas=[_lado("aleatoria", 0.3, 1), _lado("cdi", None), _lado("aleatoria", None, 2), _lado("bh_bova11", 0.4),
                 _lado("aleatoria", 0.1, 3)],
    )  # fmt: skip
    assert list(refs.por_estrategia()) == ["bh_bova11", "cdi", "aleatoria"]
    alvos = refs.metrica_alvo_por_estrategia()
    assert alvos["bh_bova11"] == 0.4 and alvos["cdi"] is None and alvos["aleatoria"] == pytest.approx(0.2)


def test_rotulo_da_semeada_diz_as_sementes_mesmo_com_uma_so() -> None:
    """O rótulo do CLI e do relatório é um só (`Referencias.rotulo`) e decide pela semente, não pelo número de
    Rodadas: com `sementes_sensibilidade = 1` a aleatória continua "média de 1 sementes"."""
    config = _config()
    refs = Referencias(
        split="treino", inicio=config.inicio, fim=config.fim, carga_id="carga-1", incluir_teste=False,
        sementes_aleatoria=1, rodadas=[_lado("aleatoria", 0.3, 7), _lado("cdi", None)],
    )  # fmt: skip
    assert refs.rotulo("aleatoria") == "aleatoria (média de 1 sementes)"
    assert refs.rotulo("cdi") == "cdi"
    assert semeada(refs.por_estrategia()["aleatoria"]) and not semeada(refs.por_estrategia()["cdi"])


def test_divergencia_da_base_confere_carga_pregoes_e_datas() -> None:
    pregoes, datas = (D1, D2, D3, D4), (D1, D3)
    config = _config(
        pregoes_sha256=hash_das_datas(pregoes),
        datas_de_decisao={"quantidade": 2, "sha256": hash_das_datas(datas), "primeira": D1, "ultima": D3},
    )
    assert divergencia_da_base(config, "carga-1", pregoes, datas) is None
    assert divergencia_da_base(config, "carga-2", pregoes, datas) == "carga carga-2 ≠ carga-1"
    assert divergencia_da_base(config, "carga-1", pregoes[:3], datas) == "outros pregões no Split treino"
    assert divergencia_da_base(config, "carga-1", pregoes, (D1,)) == "outras Datas de Decisão"


def _ordem(d: date) -> Ordem:
    return Ordem(
        versao=1, data_decisao=d, id_tese="t1", tese="tese", acao="abrir", instrumento="acao", ativo="PETR4",
        stop=Decimal("20.00"), alvo=Decimal("30.00"), conviccao=3, prazo_pregoes=10,
    )  # fmt: skip


def test_ordens_da_decisao_regra_unica(tmp_path: Path) -> None:
    """Decisão concluída → Ordens: as do `ordens.jsonl` só na válida; ilegíveis ou de outra Data são divergência."""
    registro = tmp_path / "decisoes" / D1.isoformat()
    registro.mkdir(parents=True)
    arquivo = registro / "ordens.jsonl"
    arquivo.write_text(linha_jsonl(_ordem(D1)) + "\n", encoding="utf-8")
    assert ordens_da_decisao(registro, "valida") == [_ordem(D1)]
    assert ordens_da_decisao(registro, "sem_novas_posicoes") == []
    arquivo.write_text(linha_jsonl(_ordem(D2)) + "\n", encoding="utf-8")
    with pytest.raises(m.RodadaDivergente, match="decidida em 2012-01-19") as erro:
        ordens_da_decisao(registro, "valida")
    assert erro.value.em_decisao
    arquivo.write_text('{"versao": 1}\n', encoding="utf-8")
    with pytest.raises(m.RodadaDivergente, match="Ordens inválidas"):
        ordens_da_decisao(registro, "valida")
