from datetime import date
from pathlib import Path
from typing import Any

import pytest

from mercado.vault.nota import ler_nota
from mercado.vault.schema import (
    AREAS,
    Caso,
    Conceito,
    Diario,
    ErroDeCampo,
    Fonte,
    FrontmatterInvalido,
    Licao,
    Moc,
    NotaFonte,
    Regra,
    Setor,
    validar_frontmatter,
    validar_nota,
)

FONTES = [{"url": "https://www.b3.com.br/pt_br/produtos", "consultado_em": date(2026, 10, 9)}]


def comum(tipo: str, **extra: Any) -> dict[str, Any]:
    return {
        "tipo": tipo,
        "area": "derivativos",
        "tags": ["opcoes"],
        "confianca": "alta",
        "status": "aprovada",
        "lote": "derivativos-001",
        **extra,
    }


VALIDOS: dict[str, tuple[dict[str, Any], type]] = {
    "conceito": (comum("conceito", fontes=FONTES), Conceito),
    "setor": (comum("setor", area="setores", fontes=FONTES), Setor),
    "fonte": (comum("fonte", area="geral", fontes=FONTES), NotaFonte),
    "moc": (comum("moc"), Moc),
    "caso": (comum("caso", fontes=FONTES, data_conhecimento=date(2015, 3, 27)), Caso),
    "regra": (
        comum("regra", area="tributacao", fontes=FONTES, vigencia={"inicio": date(2005, 1, 1), "fim": None}),
        Regra,
    ),
    "licao": (
        comum(
            "licao",
            lote="revisor-c001",
            rodada="r-0007",
            split="treino",
            periodo_evidencia={"inicio": date(2014, 1, 2), "fim": date(2015, 6, 30)},
            conceitos=["[[delta]]", "[[gestao-de-risco|risco]]"],
        ),
        Licao,
    ),
    "diario": ({"tipo": "diario", "data": date(2026, 10, 13), "versao": "v004", "status": "completo"}, Diario),
}


@pytest.mark.parametrize("tipo", sorted(VALIDOS))
def test_cada_tipo_valido(tipo: str) -> None:
    meta, modelo = VALIDOS[tipo]
    resultado = validar_frontmatter(meta)
    assert isinstance(resultado, modelo)
    assert resultado.tipo == tipo


def test_campos_tipados() -> None:
    caso = validar_frontmatter(VALIDOS["caso"][0])
    assert isinstance(caso, Caso)
    assert caso.data_conhecimento == date(2015, 3, 27)
    assert caso.fontes == (Fonte(url="https://www.b3.com.br/pt_br/produtos", consultado_em=date(2026, 10, 9)),)
    regra = validar_frontmatter(VALIDOS["regra"][0])
    assert isinstance(regra, Regra) and regra.vigencia.fim is None


def test_url_da_fonte_fica_exatamente_como_citada() -> None:
    url = "https://www.gov.br/receita/pt-br/assuntos/meu-imposto-de-renda?x=1#secao"
    meta = comum("conceito", fontes=[{"url": url, "consultado_em": date(2026, 10, 9)}])
    resultado = validar_frontmatter(meta)
    assert isinstance(resultado, Conceito) and resultado.fontes[0].url == url


# --- inválidos -------------------------------------------------------------------------------------


def sem(meta: dict[str, Any], campo: str) -> dict[str, Any]:
    return {k: v for k, v in meta.items() if k != campo}


def com(meta: dict[str, Any], **campos: Any) -> dict[str, Any]:
    return {**meta, **campos}


def falha(meta: dict[str, Any], trecho: str) -> None:
    with pytest.raises(FrontmatterInvalido) as erro:
        validar_frontmatter(meta)
    assert trecho in str(erro.value), str(erro.value)


def test_caso_sem_data_conhecimento_e_rejeitado() -> None:
    falha(sem(VALIDOS["caso"][0], "data_conhecimento"), "data_conhecimento")


def test_regra_sem_vigencia_e_rejeitada() -> None:
    falha(sem(VALIDOS["regra"][0], "vigencia"), "vigencia")


def test_regra_sem_inicio_de_vigencia_e_rejeitada() -> None:
    falha(com(VALIDOS["regra"][0], vigencia={"fim": date(2020, 1, 1)}), "vigencia.inicio")


def test_regra_com_fim_antes_do_inicio_e_rejeitada() -> None:
    falha(com(VALIDOS["regra"][0], vigencia={"inicio": date(2020, 1, 1), "fim": date(2019, 1, 1)}), "fim")


def test_regra_com_fim_definido_e_valida() -> None:
    meta = com(VALIDOS["regra"][0], vigencia={"inicio": date(2005, 1, 1), "fim": date(2019, 12, 31)})
    regra = validar_frontmatter(meta)
    assert isinstance(regra, Regra) and regra.vigencia.fim == date(2019, 12, 31)


@pytest.mark.parametrize("tipo", ["conceito", "caso", "regra", "setor", "fonte"])
def test_tipos_que_exigem_fonte(tipo: str) -> None:
    meta = VALIDOS[tipo][0]
    falha(sem(meta, "fontes"), "fontes")
    falha(com(meta, fontes=[]), "fontes")


@pytest.mark.parametrize("tipo", ["moc", "licao"])
def test_moc_e_licao_aceitam_fontes_opcionais(tipo: str) -> None:
    assert validar_frontmatter(com(VALIDOS[tipo][0], fontes=FONTES)).tipo == tipo


@pytest.mark.parametrize("campo", ["tipo", "area", "tags", "confianca", "status", "lote"])
@pytest.mark.parametrize("tipo", ["conceito", "caso", "regra", "setor", "moc", "licao", "fonte"])
def test_campos_comuns_obrigatorios(tipo: str, campo: str) -> None:
    with pytest.raises(FrontmatterInvalido):
        validar_frontmatter(sem(VALIDOS[tipo][0], campo))


@pytest.mark.parametrize("campo", ["data", "versao", "status"])
def test_diario_campos_obrigatorios(campo: str) -> None:
    falha(sem(VALIDOS["diario"][0], campo), campo)


def test_diario_usa_status_proprio() -> None:
    falha(com(VALIDOS["diario"][0], status="aprovada"), "status")
    assert validar_frontmatter(com(VALIDOS["diario"][0], status="parcial")).tipo == "diario"


@pytest.mark.parametrize("campo", ["rodada", "split", "periodo_evidencia", "conceitos"])
def test_licao_campos_obrigatorios(campo: str) -> None:
    falha(sem(VALIDOS["licao"][0], campo), campo)


def test_licao_so_nasce_do_treino() -> None:
    falha(com(VALIDOS["licao"][0], split="teste"), "split")


def test_licao_conceitos_sao_wikilinks() -> None:
    falha(com(VALIDOS["licao"][0], conceitos=["delta"]), "conceitos")
    falha(com(VALIDOS["licao"][0], conceitos=[]), "conceitos")


def test_licao_periodo_invertido() -> None:
    falha(com(VALIDOS["licao"][0], periodo_evidencia={"inicio": date(2016, 1, 1), "fim": date(2015, 1, 1)}), "fim")


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("tipo", "artigo"),
        ("area", "cripto"),
        ("confianca", "altissima"),
        ("status", "publicada"),
        ("tags", "opcoes"),
        ("tags", ["com espaco"]),
        ("lote", "Derivativos 1"),
        ("lote", ""),
    ],
)
def test_valores_fora_do_dominio(campo: str, valor: Any) -> None:
    falha(com(VALIDOS["conceito"][0], **{campo: valor}), campo)


@pytest.mark.parametrize(
    "fonte",
    [
        {"url": "www.b3.com.br", "consultado_em": date(2026, 10, 9)},
        {"url": "ftp://b3.com.br/x", "consultado_em": date(2026, 10, 9)},
        {"url": "https://b3.com.br/x"},
        {"url": "https://b3.com.br/x", "consultado_em": "ontem"},
        {"url": "https://b3.com.br/x", "consultado_em": 20261009},
        {"url": "https://b3.com.br/x", "consultado_em": date(2026, 10, 9), "nota": "?"},
    ],
)
def test_fonte_invalida(fonte: dict[str, Any]) -> None:
    falha(com(VALIDOS["conceito"][0], fontes=[fonte]), "fontes")


def test_datas_numericas_nao_viram_timestamp() -> None:
    """`data_conhecimento: 2015` (só o ano) não pode virar 1970-01-01 por coerção do pydantic."""
    falha(com(VALIDOS["caso"][0], data_conhecimento=2015), "data_conhecimento")


def test_data_com_hora_e_rejeitada() -> None:
    from datetime import datetime

    falha(com(VALIDOS["caso"][0], data_conhecimento=datetime(2015, 3, 27, 18, 0)), "data_conhecimento")


def test_campo_desconhecido_e_rejeitado() -> None:
    falha(com(VALIDOS["conceito"][0], data_conhecimeto=date(2015, 3, 27)), "data_conhecimeto")


def test_campo_de_outro_tipo_e_rejeitado() -> None:
    """Um conceito com `data_conhecimento` é um Caso disfarçado."""
    falha(com(VALIDOS["conceito"][0], data_conhecimento=date(2015, 3, 27)), "data_conhecimento")


def test_campos_do_obsidian_sao_aceitos() -> None:
    meta = com(VALIDOS["conceito"][0], aliases=["Delta da opção"], cssclasses=["larga"])
    assert validar_frontmatter(meta).tipo == "conceito"


def test_frontmatter_vazio() -> None:
    falha({}, "tipo")


def test_mensagem_traz_o_caminho() -> None:
    with pytest.raises(FrontmatterInvalido) as erro:
        validar_frontmatter(sem(VALIDOS["caso"][0], "data_conhecimento"), caminho=Path("casos/x.md"))
    assert erro.value.caminho == Path("casos/x.md")
    assert "casos/x.md" in str(erro.value)
    assert erro.value.erros == [ErroDeCampo("data_conhecimento", "missing", "Field required")]


def test_areas_estaveis() -> None:
    assert AREAS == (
        "fundamentalista",
        "tecnica",
        "macro",
        "micro",
        "derivativos",
        "estrategias-opcoes",
        "risco",
        "b3-regras",
        "tributacao",
        "setores",
        "comportamental",
        "academico",
    )


# --- validar_nota ----------------------------------------------------------------------------------


def test_validar_nota_lida_do_disco(tmp_path: Path) -> None:
    caminho = tmp_path / "casos" / "caso-x.md"
    caminho.parent.mkdir()
    caminho.write_text(
        "---\ntipo: caso\narea: macro\ntags: []\nfontes:\n  - url: https://www.bcb.gov.br/x\n"
        "    consultado_em: 2026-10-09\nconfianca: media\nstatus: rascunho\nlote: macro-001\n"
        "data_conhecimento: 2015-03-27\n---\ncorpo\n",
        encoding="utf-8",
    )
    caso = validar_nota(ler_nota(caminho))
    assert isinstance(caso, Caso) and caso.data_conhecimento == date(2015, 3, 27)


def test_validar_nota_com_erro_de_leitura(tmp_path: Path) -> None:
    caminho = tmp_path / "x.md"
    caminho.write_text("---\ntags: [a\n---\n", encoding="utf-8")
    with pytest.raises(FrontmatterInvalido) as erro:
        validar_nota(ler_nota(caminho))
    assert "YAML" in str(erro.value) and erro.value.caminho == caminho


def erros(meta: dict[str, Any]) -> list[tuple[str, str]]:
    """(campo, tipo) de cada erro do schema para `meta`."""
    with pytest.raises(FrontmatterInvalido) as erro:
        validar_frontmatter(meta)
    return [(e.campo, e.tipo) for e in erro.value.erros]


@pytest.mark.parametrize("tipo", sorted(VALIDOS))
def test_fontes_obrigatorio_so_nos_tipos_com_fontes(tipo: str) -> None:
    meta = sem(VALIDOS[tipo][0], "fontes")
    if tipo in {"conceito", "caso", "regra", "setor", "fonte"}:
        assert erros(meta) == [("fontes", "missing")]
        assert erros(com(meta, fontes=None)) == [("fontes", "missing")]  # `fontes:` em branco
        assert erros(com(meta, fontes=[])) == [("fontes", "too_short")]
    else:
        validar_frontmatter(meta)
        if tipo != "diario":  # `fontes:` em branco é o mesmo que ausente onde é opcional
            modelo = validar_frontmatter(com(meta, fontes=None))
            assert isinstance(modelo, Moc | Licao) and modelo.fontes == ()


def test_tipo_do_erro_distingue_campo_em_branco_de_valor_errado() -> None:
    caso = VALIDOS["caso"][0]
    assert erros(com(caso, data_conhecimento=None)) == [("data_conhecimento", "missing")]
    assert erros(com(caso, data_conhecimento=2015)) == [("data_conhecimento", "date_type")]
    # Campo desconhecido em branco continua desconhecido.
    assert erros(com(VALIDOS["conceito"][0], data_conhecimento=None)) == [("data_conhecimento", "extra_forbidden")]
    assert erros({}) == [("tipo", "union_tag_not_found")]


def test_erro_de_leitura_tem_tipo_leitura(tmp_path: Path) -> None:
    caminho = tmp_path / "x.md"
    caminho.write_text("---\ntags: [a\n---\n", encoding="utf-8")
    with pytest.raises(FrontmatterInvalido) as erro:
        validar_nota(ler_nota(caminho))
    ((campo, tipo, _),) = erro.value.erros
    assert (campo, tipo) == ("", "leitura")


def test_item_invalido_nao_gera_falso_erro_de_lista_vazia() -> None:
    fontes = [{"url": "ftp://x", "consultado_em": date(2026, 10, 9)}]
    with pytest.raises(FrontmatterInvalido) as erro:
        validar_frontmatter(com(VALIDOS["conceito"][0], fontes=fontes))
    assert [e.campo for e in erro.value.erros] == ["fontes.0.url"]
    with pytest.raises(FrontmatterInvalido) as erro:
        validar_frontmatter(com(VALIDOS["licao"][0], conceitos=["delta"]))
    assert [e.campo for e in erro.value.erros] == ["conceitos.0"]
