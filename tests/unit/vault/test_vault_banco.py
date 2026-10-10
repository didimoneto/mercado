"""Banco de perguntas de referência (`avaliacao/perguntas.yaml`): formato, validação e o banco versionado."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from mercado.config import AVALIACAO_PADRAO, VAULT_PADRAO
from mercado.problemas import Severidade, tem_critico
from mercado.vault.banco import (
    ARQUIVO_BANCO,
    MIN_APROVADAS,
    MIN_POR_AREA,
    Banco,
    BancoInvalido,
    aprovadas,
    carregar_banco,
    checar_banco,
)
from mercado.vault.schema import AREAS


def pergunta(id_: str, area: str = "tributacao", *, aprovada: bool = True, **extra: Any) -> dict[str, Any]:
    return {
        "id": id_,
        "area": area,
        "pergunta": f"Pergunta conceitual {id_}?",
        "resposta_esperada": f"Resposta esperada de {id_}.",
        "aprovada_por_usuario": aprovada,
        **extra,
    }


def banco_completo(*, aprovada: bool = True) -> list[dict[str, Any]]:
    return [pergunta(f"{area}-{i:02d}", area, aprovada=aprovada) for area in AREAS for i in range(1, MIN_POR_AREA + 1)]


def gravar(tmp_path: Path, perguntas: object) -> Path:
    caminho = tmp_path / "perguntas.yaml"
    caminho.write_text(yaml.safe_dump({"perguntas": perguntas}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return caminho


def checks(banco: Banco) -> list[tuple[str, Severidade, str]]:
    return [(p.check, p.severidade, p.onde) for p in checar_banco(banco)]


# --- formato ---------------------------------------------------------------------------------------------------


def test_banco_valido_carrega(tmp_path: Path) -> None:
    banco = carregar_banco(gravar(tmp_path, banco_completo()))
    assert len(banco.perguntas) == 12 * MIN_POR_AREA
    assert banco.perguntas[0].id == "fundamentalista-01"
    assert checar_banco(banco) == []


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("area", "astrologia"),
        ("area", "geral"),  # só as 12 áreas do núcleo
        ("id", "Trib 01"),  # kebab-case
        ("pergunta", ""),
        ("resposta_esperada", "   "),
        ("aprovada_por_usuario", "sim"),
        ("extra", "x"),
    ],
)
def test_pergunta_fora_do_formato_e_recusada(tmp_path: Path, campo: str, valor: object) -> None:
    item = pergunta("tributacao-01") | {campo: valor}
    with pytest.raises(BancoInvalido, match=campo):
        carregar_banco(gravar(tmp_path, [item]))


@pytest.mark.parametrize("campo", ["id", "area", "pergunta", "resposta_esperada", "aprovada_por_usuario"])
def test_campo_obrigatorio(tmp_path: Path, campo: str) -> None:
    item = pergunta("tributacao-01")
    del item[campo]
    with pytest.raises(BancoInvalido, match=campo):
        carregar_banco(gravar(tmp_path, [item]))


@pytest.mark.parametrize("texto", ["- a\n- b\n", "perguntas: 3\n", ": : :\n", ""])
def test_yaml_ilegivel_ou_fora_do_formato(tmp_path: Path, texto: str) -> None:
    caminho = tmp_path / "perguntas.yaml"
    caminho.write_text(texto, encoding="utf-8")
    with pytest.raises(BancoInvalido, match=str(caminho)):
        carregar_banco(caminho)


def test_banco_inexistente(tmp_path: Path) -> None:
    with pytest.raises(BancoInvalido, match="não encontrado"):
        carregar_banco(tmp_path / "nada.yaml")


# --- validação -------------------------------------------------------------------------------------------------


def test_id_duplicado_e_critico(tmp_path: Path) -> None:
    itens = banco_completo()
    itens.append(pergunta("tributacao-01"))
    problemas = checar_banco(carregar_banco(gravar(tmp_path, itens)))
    assert [(p.check, p.severidade, p.onde) for p in problemas] == [
        ("id-duplicado", Severidade.CRITICO, "tributacao-01")
    ]


@pytest.mark.parametrize(
    ("campo", "texto", "check", "trecho"),
    [
        ("pergunta", "O que mudou na regra em 2019?", "ano-na-pergunta", "2019"),
        ("resposta_esperada", "Desde 1994 o real...", "ano-na-pergunta", "1994"),
        ("pergunta", "Como funciona a opção de PETR4?", "ticker-na-pergunta", "PETR4"),
        ("resposta_esperada", "Units como TAEE11 somam ações.", "ticker-na-pergunta", "TAEE11"),
    ],
)
def test_ano_e_ticker_sao_criticos(tmp_path: Path, campo: str, texto: str, check: str, trecho: str) -> None:
    itens = banco_completo()
    itens[0] = itens[0] | {campo: texto}
    problemas = checar_banco(carregar_banco(gravar(tmp_path, itens)))
    assert len(problemas) == 1
    problema = problemas[0]
    assert (problema.check, problema.severidade, problema.onde) == (check, Severidade.CRITICO, "fundamentalista-01")
    assert trecho in (problema.trecho or "")
    assert campo in problema.descricao


def test_mesma_regex_da_integridade(tmp_path: Path) -> None:
    """Valores e números que não são anos nem códigos de negociação passam (mesmas regex da Tarefa 2.0)."""
    itens = banco_completo()
    itens[0] = itens[0] | {
        "pergunta": "Qual a isenção de R$ 20 mil em vendas mensais e a alíquota de 15%?",
        "resposta_esperada": "Vendas de até R$ 20.000,00 no mês; IRRF de 0,005%; prazo D+2; 1000 ações; IBOV.",
    }
    assert checar_banco(carregar_banco(gravar(tmp_path, itens))) == []


def test_ano_e_ticker_contam_mesmo_sem_aprovacao(tmp_path: Path) -> None:
    itens = banco_completo()
    itens.append(pergunta("tributacao-99", aprovada=False, pergunta="Imposto em 2021?"))
    assert checks(carregar_banco(gravar(tmp_path, itens))) == [("ano-na-pergunta", Severidade.CRITICO, "tributacao-99")]


def test_so_aprovadas_contam_para_o_minimo(tmp_path: Path) -> None:
    banco = carregar_banco(gravar(tmp_path, banco_completo(aprovada=False)))
    assert aprovadas(banco) == ()
    problemas = checar_banco(banco)
    assert not tem_critico(problemas)
    assert {p.severidade for p in problemas} == {Severidade.ALERTA}
    por_area = {p.onde for p in problemas if p.check == "area-incompleta"}
    assert por_area == set(AREAS)
    total = [p for p in problemas if p.check == "banco-incompleto"]
    assert len(total) == 1 and f"0 de {MIN_APROVADAS}" in total[0].descricao


def test_area_com_menos_de_cinco_aprovadas(tmp_path: Path) -> None:
    itens = banco_completo()
    itens = [i for i in itens if i["id"] != "tributacao-05"] + [pergunta("tributacao-05", aprovada=False)]
    problemas = checar_banco(carregar_banco(gravar(tmp_path, itens)))
    assert [(p.check, p.onde) for p in problemas] == [("area-incompleta", "tributacao"), ("banco-incompleto", "banco")]
    assert "4 de 5" in problemas[0].descricao


def test_aprovadas_mantem_a_ordem(tmp_path: Path) -> None:
    itens = [pergunta("b-1", aprovada=True), pergunta("a-1", aprovada=False), pergunta("c-1", aprovada=True)]
    assert [p.id for p in aprovadas(carregar_banco(gravar(tmp_path, itens)))] == ["b-1", "c-1"]


# --- o banco versionado -----------------------------------------------------------------------------------------


def test_banco_fica_fora_do_vault() -> None:
    assert ARQUIVO_BANCO == AVALIACAO_PADRAO / "perguntas.yaml"
    assert not ARQUIVO_BANCO.resolve().is_relative_to(VAULT_PADRAO.resolve())


def test_banco_real_esta_no_formato_e_cobre_as_doze_areas() -> None:
    """O rascunho versionado passa na validação (sem anos nem tickers, ids únicos) e tem ≥ 5 perguntas por área.

    Não confere a aprovação: aprovar cada pergunta é do usuário (só as aprovadas contam para a meta de 60)."""
    banco = carregar_banco(ARQUIVO_BANCO)
    assert not tem_critico(checar_banco(banco))
    por_area = {area: sum(p.area == area for p in banco.perguntas) for area in AREAS}
    assert min(por_area.values()) >= MIN_POR_AREA, por_area
    assert len(banco.perguntas) >= MIN_APROVADAS
