"""Listas de tópicos por área (RF-07): formato, validação, pedido do Lote e a lista versionada."""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import Any

import pytest
import yaml

from mercado.problemas import Severidade, tem_critico
from mercado.vault.estado_lote import separar_topicos
from mercado.vault.schema import AREAS
from mercado.vault.topicos import (
    AREAS_COM_REGRA,
    ARQUIVO_TOPICOS,
    LOTE_DE_CASOS,
    MAX_TOPICOS,
    MIN_TOPICOS,
    ListasDeTopicos,
    ListasInvalidas,
    PedidoDeLote,
    carregar_topicos,
    checar_topicos,
)


def topico(nome: str, tipo: str = "conceito", escopo: str | None = None) -> dict[str, Any]:
    return {"nome": nome, "tipo": tipo, "escopo": escopo or f"O que é {nome} e como se usa."}


def lista_da_area(area: str, n: int = MIN_TOPICOS, *, aprovada: bool = True) -> dict[str, Any]:
    topicos = [topico(f"{area}-topico-{i}") for i in range(n)]
    if area in AREAS_COM_REGRA:
        topicos[0] = topico(f"{area}-regra-vigente", "regra", "Regra vigente, com a data de início da vigência.")
    return {"aprovada_por_usuario": aprovada, "topicos": topicos}


def caso_(nome: str = "caso-de-teste-2015", **extra: Any) -> dict[str, Any]:
    return {
        "nome": nome,
        "area": "macro",
        "data_conhecimento": "2015-03-27",
        "escopo": "Um fato de teste e o que ele ensina.",
        **extra,
    }


def listas(**substituir: Any) -> dict[str, Any]:
    bruto: dict[str, Any] = {
        "areas": {area: lista_da_area(area) for area in AREAS},
        "casos": {"aprovada_por_usuario": True, "area_do_lote": "macro", "topicos": [caso_()]},
    }
    bruto.update(substituir)
    return bruto


def gravar(tmp_path: Path, bruto: object) -> Path:
    caminho = tmp_path / "topicos.yaml"
    caminho.write_text(yaml.safe_dump(bruto, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return caminho


def checks(lst: ListasDeTopicos) -> list[tuple[str, Severidade, str]]:
    return [(p.check, p.severidade, p.onde) for p in checar_topicos(lst)]


def carregar(tmp_path: Path, bruto: object) -> ListasDeTopicos:
    return carregar_topicos(gravar(tmp_path, bruto))


# --- formato ---------------------------------------------------------------------------------------------------


def test_listas_validas_carregam_sem_problemas(tmp_path: Path) -> None:
    lst = carregar(tmp_path, listas())
    assert tuple(lst.areas) == AREAS
    assert lst.casos.topicos[0].nome == "caso-de-teste-2015"
    assert checar_topicos(lst) == []


def test_arquivo_ausente_ou_ilegivel(tmp_path: Path) -> None:
    with pytest.raises(ListasInvalidas, match="não encontrad"):
        carregar_topicos(tmp_path / "nao-existe.yaml")
    ruim = tmp_path / "ruim.yaml"
    ruim.write_text("areas: [\n", encoding="utf-8")
    with pytest.raises(ListasInvalidas, match="ilegível"):
        carregar_topicos(ruim)
    with pytest.raises(ListasInvalidas, match="mapeamento"):
        carregar(tmp_path, ["lista"])


@pytest.mark.parametrize(
    "mexer",
    [
        lambda b: b["areas"].update({"astrologia": lista_da_area("macro")}),
        lambda b: b["areas"]["macro"]["topicos"][0].update({"nome": "Nome Com Espaço"}),
        lambda b: b["areas"]["macro"]["topicos"][0].update({"tipo": "caso"}),
        lambda b: b["areas"]["macro"]["topicos"][0].update({"escopo": "   "}),
        lambda b: b["areas"]["macro"].update({"extra": 1}),
        lambda b: b["casos"]["topicos"][0].update({"area": "geral"}),
        lambda b: b["casos"]["topicos"][0].pop("data_conhecimento"),
        lambda b: b["casos"].update({"area_do_lote": "casos"}),
    ],
    ids=["area-desconhecida", "nome-fora-de-kebab", "tipo-caso-na-area", "escopo-vazio", "campo-extra",
         "caso-com-area-geral", "caso-sem-data", "lote-de-casos-sem-area-do-nucleo"],
)  # fmt: skip
def test_formato_invalido(tmp_path: Path, mexer: Any) -> None:
    bruto = listas()
    mexer(bruto)
    with pytest.raises(ListasInvalidas, match="fora do formato"):
        carregar(tmp_path, bruto)


# --- checks --------------------------------------------------------------------------------------------------


def test_area_ausente_e_critica(tmp_path: Path) -> None:
    bruto = listas()
    del bruto["areas"]["setores"]
    assert ("area-ausente", Severidade.CRITICO, "setores") in checks(carregar(tmp_path, bruto))


def test_topicos_de_menos_e_critico(tmp_path: Path) -> None:
    bruto = listas()
    bruto["areas"]["micro"] = lista_da_area("micro", MIN_TOPICOS - 1)
    assert checks(carregar(tmp_path, bruto)) == [("quantidade-de-topicos", Severidade.CRITICO, "micro")]


def test_topicos_demais_e_so_alerta(tmp_path: Path) -> None:
    """Os Lotes de lacunas acrescentam tópicos à lista: passar de 20 não bloqueia o `vault topicos`."""
    bruto = listas()
    bruto["areas"]["micro"] = lista_da_area("micro", MAX_TOPICOS + 1)
    assert checks(carregar(tmp_path, bruto)) == [("topicos-demais", Severidade.ALERTA, "micro")]


@pytest.mark.parametrize("n", [MIN_TOPICOS, MAX_TOPICOS])
def test_quantidade_nos_limites_passa(tmp_path: Path, n: int) -> None:
    bruto = listas()
    bruto["areas"]["micro"] = lista_da_area("micro", n)
    assert checar_topicos(carregar(tmp_path, bruto)) == []


def test_lote_de_casos_vazio_e_critico(tmp_path: Path) -> None:
    bruto = listas()
    bruto["casos"]["topicos"] = []
    assert checks(carregar(tmp_path, bruto)) == [("quantidade-de-topicos", Severidade.CRITICO, LOTE_DE_CASOS)]


@pytest.mark.parametrize("area", AREAS_COM_REGRA)
def test_tributacao_e_b3_regras_precisam_de_nota_de_regra(tmp_path: Path, area: str) -> None:
    bruto = listas()
    bruto["areas"][area]["topicos"][0]["tipo"] = "conceito"
    assert checks(carregar(tmp_path, bruto)) == [("area-sem-regra", Severidade.CRITICO, area)]


def test_nome_repetido_em_qualquer_lista_e_critico(tmp_path: Path) -> None:
    bruto = listas()
    bruto["areas"]["risco"]["topicos"][1]["nome"] = "macro-topico-1"
    bruto["casos"]["topicos"].append(caso_("macro-topico-1"))
    assert checks(carregar(tmp_path, bruto)) == [("topico-duplicado", Severidade.CRITICO, "macro-topico-1")]


def test_nome_reservado_do_vault_e_critico(tmp_path: Path) -> None:
    bruto = listas()
    bruto["areas"]["risco"]["topicos"][1]["nome"] = "mapa-risco"
    assert checks(carregar(tmp_path, bruto)) == [("nome-reservado", Severidade.CRITICO, "risco/mapa-risco")]


@pytest.mark.parametrize(
    ("tipo", "campo", "texto", "check"),
    [
        ("conceito", "nome", "crise-de-2008", "ano-no-topico"),
        ("setor", "escopo", "O setor elétrico depois de 2015.", "ano-no-topico"),
        ("regra", "nome", "regra-de-2019", "ano-no-topico"),
        ("conceito", "escopo", "Como PETR4 se comporta.", "ticker-no-topico"),
        ("regra", "escopo", "Vale para BOVA11.", "ticker-no-topico"),
    ],
)
def test_ano_ou_ticker_em_topico_atemporal(tmp_path: Path, tipo: str, campo: str, texto: str, check: str) -> None:
    bruto = listas()
    alvo = bruto["areas"]["micro"]["topicos"][2]
    alvo["tipo"] = tipo
    alvo[campo] = texto
    nome = alvo["nome"]
    problemas = checar_topicos(carregar(tmp_path, bruto))
    assert [(p.check, p.severidade, p.onde) for p in problemas] == [(check, Severidade.CRITICO, f"micro/{nome}")]


def test_regra_pode_citar_ano_no_escopo(tmp_path: Path) -> None:
    """Notas de regra podem citar anos (lei e vigência); só o nome, que outras notas linkam, não pode."""
    bruto = listas()
    bruto["areas"]["tributacao"]["topicos"][0]["escopo"] = "Isenção da Lei 11.033/2004, desde a vigência."
    assert checar_topicos(carregar(tmp_path, bruto)) == []


def test_caso_pode_ter_ano_e_ticker(tmp_path: Path) -> None:
    bruto = listas()
    bruto["casos"]["topicos"] = [caso_("queda-de-petr4-em-2015", escopo="PETR4 caiu em 2015.")]
    assert checar_topicos(carregar(tmp_path, bruto)) == []


def test_ponto_e_virgula_quebraria_o_pedido(tmp_path: Path) -> None:
    bruto = listas()
    bruto["areas"]["macro"]["topicos"][3]["escopo"] = "Juros; inflação."
    assert checks(carregar(tmp_path, bruto)) == [("ponto-e-virgula", Severidade.CRITICO, "macro/macro-topico-3")]


def test_lista_nao_aprovada_e_alerta(tmp_path: Path) -> None:
    bruto = listas()
    bruto["areas"]["macro"]["aprovada_por_usuario"] = False
    bruto["casos"]["aprovada_por_usuario"] = False
    problemas = checar_topicos(carregar(tmp_path, bruto))
    assert [(p.check, p.severidade, p.onde) for p in problemas] == [
        ("lista-nao-aprovada", Severidade.ALERTA, "macro"),
        ("lista-nao-aprovada", Severidade.ALERTA, LOTE_DE_CASOS),
    ]
    assert not tem_critico(problemas)


# --- pedido do Lote ------------------------------------------------------------------------------------------


def valor_de_topicos(comando: str) -> str:
    partes = shlex.split(comando)
    return partes[partes.index("--topicos") + 1]


def test_texto_do_topico_vira_um_item_do_pedido(tmp_path: Path) -> None:
    lst = carregar(tmp_path, listas())
    regra = lst.areas["tributacao"].topicos[0]
    assert regra.texto() == "tributacao-regra-vigente (regra): Regra vigente, com a data de início da vigência."
    caso = lst.casos.topicos[0]
    assert caso.texto() == (
        "caso-de-teste-2015 (caso de macro, conhecido em 2015-03-27 — confirmar): Um fato de teste e o que ele ensina."
    )


def test_pedidos_sao_as_doze_areas_e_os_casos(tmp_path: Path) -> None:
    bruto = listas()
    bruto["areas"]["risco"]["aprovada_por_usuario"] = False
    lst = carregar(tmp_path, bruto)
    pedidos = lst.pedidos()
    assert tuple(p.chave for p in pedidos) == (*AREAS, LOTE_DE_CASOS)
    assert [p.chave for p in pedidos if not p.aprovada] == ["risco"]
    por_chave = {p.chave: p for p in pedidos}
    assert por_chave["micro"].area_do_lote == "micro" and por_chave["micro"].topicos == lst.areas["micro"].topicos
    casos = por_chave[LOTE_DE_CASOS]
    assert casos.area_do_lote == "macro" and casos.topicos == lst.casos.topicos


def pedido(lst: ListasDeTopicos, chave: str) -> PedidoDeLote:
    return next(p for p in lst.pedidos() if p.chave == chave)


def test_comando_do_lote_reproduz_os_topicos(tmp_path: Path) -> None:
    lst = carregar(tmp_path, listas())
    comando = pedido(lst, "macro").comando()
    partes = shlex.split(comando)
    assert partes[:7] == ["uv", "run", "mercado", "vault", "lote", "macro", "--topicos"]
    assert separar_topicos(valor_de_topicos(comando)) == tuple(t.texto() for t in lst.areas["macro"].topicos)


def test_comando_do_lote_de_casos_usa_a_area_do_lote(tmp_path: Path) -> None:
    bruto = listas()
    bruto["casos"]["topicos"][0]["escopo"] = "Fato com aspas 'simples' e \"duplas\"."
    lst = carregar(tmp_path, bruto)
    comando = pedido(lst, LOTE_DE_CASOS).comando()
    assert shlex.split(comando)[5] == "macro"
    assert separar_topicos(valor_de_topicos(comando)) == (lst.casos.topicos[0].texto(),)


def test_comando_so_com_os_pendentes(tmp_path: Path) -> None:
    macro = pedido(carregar(tmp_path, listas()), "macro")
    feitos = {"macro-topico-0", "macro-topico-1"}
    assert [t.nome for t in macro.pendentes(feitos)] == [f"macro-topico-{i}" for i in range(2, MIN_TOPICOS)]
    assert len(separar_topicos(valor_de_topicos(macro.comando(feitos)))) == MIN_TOPICOS - 2


# --- lista versionada ----------------------------------------------------------------------------------------


def test_arquivo_padrao_fica_em_config_do_vault(tmp_path: Path) -> None:
    assert not ARQUIVO_TOPICOS.is_absolute()
    (tmp_path / ARQUIVO_TOPICOS).parent.mkdir()
    gravar(tmp_path, listas()).rename(tmp_path / ARQUIVO_TOPICOS)
    assert tuple(carregar_topicos(raiz=tmp_path).areas) == AREAS


def test_lista_versionada_e_valida_e_cobre_as_doze_areas() -> None:
    lst = carregar_topicos()
    problemas = checar_topicos(lst)
    assert not tem_critico(problemas), [p for p in problemas if p.severidade is Severidade.CRITICO]
    assert tuple(lst.areas) == AREAS
    total = sum(len(a.topicos) for a in lst.areas.values()) + len(lst.casos.topicos)
    assert 140 <= total <= 200, total  # núcleo v1: ~150 notas


def test_lista_versionada_tem_casos_em_datas_variadas() -> None:
    """Os Casos alimentam o teste de materialização em várias Ds (2012, 2015, 2020, hoje)."""
    anos = {t.data_conhecimento.year for t in carregar_topicos().casos.topicos}
    assert min(anos) <= 2012 and max(anos) >= 2020
