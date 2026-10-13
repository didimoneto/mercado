"""Modelo do prompt da v001, conferência dos invariantes do código (`conferir_prompt`, toda Versão), da redação da
v001 (só o modelo e os rascunhos) e contrato das seções marcadas (`mercado.analista.prompt`, tarefa 8.0)."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import get_args

import pytest

import mercado.analista.prompt as modulo
from mercado.analista.prompt import (
    CHECKLIST_DO_INSTRUMENTO,
    IDS_V001,
    MODELO_V001,
    ORCAMENTO_PROMPT,
    PromptInvalido,
    conferir_prompt,
    ler_secoes,
    marcador,
    montar,
)
from mercado.backtest.ordens import Instrumento
from mercado.config import RAIZ_PROJETO, RASCUNHO_V001_PADRAO, VERSOES_PADRAO
from mercado.snapshot.formato import tokens_aprox
from mercado.snapshot.gerar import ORCAMENTO_RESUMO

PROMPTS_DO_PROJETO = sorted(
    {MODELO_V001, *RASCUNHO_V001_PADRAO.parent.glob("*.md"), *VERSOES_PADRAO.glob("*/prompt.md")}
)
"""O modelo, os rascunhos (`prompts/analista/*.md`, que o usuário edita) e o prompt de toda Versão."""
MODELO_E_RASCUNHOS = sorted({MODELO_V001, *RASCUNHO_V001_PADRAO.parent.glob("*.md")})
"""Onde vale a redação da v001: nunca uma Versão congelada (imutável), que o revisor pode ter reescrito."""

_ETAPAS = ("**Macro**", "**Setor**", "**Ativo**", "**Instrumento**", "**Risco**")
_FRASES_V001: dict[str, tuple[str, ...]] = {
    "papel": ("simulação", "recomendação de investimento", "Nenhuma operação nova", "certezas"),
    "revisao-carteira": ("**cada** posição aberta",),
    "vault": ("00-mapa.md", "mapa-<area>.md", "vigência", "revogada: true"),
    "snapshot": ("`snapshot/resumo.md` primeiro", "A07", "P0"),
}
"""Frases fixas da redação da v001 (não são invariantes do código: o revisor pode reescrevê-las numa Versão)."""


def _problemas_da_redacao_v001(texto: str) -> list[str]:
    p = ler_secoes(texto)
    problemas = [
        f"seção {id_secao!r} sem {frase!r}"
        for id_secao, frases in _FRASES_V001.items()
        for frase in frases
        if frase not in p.secao(id_secao).texto
    ]
    s = p.secao("processo").texto
    if any(e not in s for e in _ETAPAS) or [s.index(e) for e in _ETAPAS] != sorted(s.index(e) for e in _ETAPAS):
        problemas.append(f"seção 'processo' sem as etapas {_ETAPAS} nessa ordem")
    return problemas


@pytest.fixture(scope="module")
def texto() -> str:
    return MODELO_V001.read_text(encoding="utf-8")


def _id_do_arquivo(caminho: Path) -> str:
    return str(caminho.relative_to(RAIZ_PROJETO))


@pytest.mark.parametrize("caminho", PROMPTS_DO_PROJETO, ids=_id_do_arquivo)
def test_prompts_do_projeto_passam_na_conferencia(caminho: Path) -> None:
    assert conferir_prompt(caminho.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("caminho", MODELO_E_RASCUNHOS, ids=_id_do_arquivo)
def test_modelo_e_rascunhos_tem_a_redacao_da_v001(caminho: Path) -> None:
    assert _problemas_da_redacao_v001(caminho.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    ("mudar", "trecho"),
    [
        (lambda t: t.replace("**cada** posição", "toda posição"), "'**cada** posição aberta'"),
        (lambda t: t.replace("**Macro**", "**Macro2**").replace("**Risco**", "**Macro**"), "etapas"),
        (lambda t: t.replace("certezas", "garantias"), "'certezas'"),
        (lambda t: t.replace("00-mapa.md", "mapa.md"), "'00-mapa.md'"),
    ],
)
def test_redacao_da_v001_aponta_o_problema(texto: str, mudar: Callable[[str], str], trecho: str) -> None:
    problemas = _problemas_da_redacao_v001(mudar(texto))
    assert any(trecho in p for p in problemas), problemas


def test_conferir_prompt_aceita_redacao_reescrita_pelo_revisor(texto: str) -> None:
    # Uma Versão do revisor pode reescrever as frases da v001: só os invariantes do código valem para toda Versão.
    reescrito = texto.replace("certezas", "garantias").replace("**cada** posição", "toda posição")
    reescrito = reescrito.replace("**Macro**", "**Macro2**").replace("00-mapa.md", "mapa.md")
    assert _problemas_da_redacao_v001(reescrito) != []
    assert conferir_prompt(reescrito) == []


def test_modelo_ids_na_ordem_e_formato_das_secoes(texto: str) -> None:
    p = ler_secoes(texto)
    assert p.ids() == IDS_V001
    assert re.fullmatch(r"# [^\n]+\n\n", p.preambulo)
    for s in p.secoes:
        assert s.texto.startswith(f"<!-- secao: {s.id} -->\n## {s.titulo}\n\n")
        assert s.texto.endswith("\n")
    assert montar(p) == texto


def test_todo_instrumento_tem_checklist() -> None:
    assert set(CHECKLIST_DO_INSTRUMENTO) == set(get_args(Instrumento))
    assert set(CHECKLIST_DO_INSTRUMENTO.values()) <= set(IDS_V001)


def test_orcamento_e_metade_do_resumo(texto: str) -> None:
    # Vai em toda Decisão (`--append-system-prompt-file`); a mesma contagem do Snapshot.
    assert ORCAMENTO_PROMPT == ORCAMENTO_RESUMO // 2
    assert tokens_aprox(texto) <= ORCAMENTO_PROMPT


def _sem_secao(texto: str, id_secao: str) -> str:
    p = ler_secoes(texto)
    return montar(type(p)(preambulo=p.preambulo, secoes=tuple(s for s in p.secoes if s.id != id_secao)))


@pytest.mark.parametrize(
    ("mudar", "trecho"),
    [
        (lambda t: t.replace("<!-- secao: risco -->\n", ""), "sem o marcador"),
        (lambda t: _sem_secao(t, "checklist-travas"), "faltam as seções ['checklist-travas']"),
        (lambda t: t.replace("Tudo é simulação", "Tudo é simulação com PETR4"), "forma de ticker"),
        (lambda t: t.replace("Tudo é simulação", "Tudo é simulação desde 2015"), "ano ou data"),
        (lambda t: t.replace("Tudo é simulação", "Tudo é simulação (2% do patrimônio)"), "`%`"),
        (lambda t: t.replace("`invalidacao`", "invalidação"), "não cita os campos da Decisão ['invalidacao']"),
        (lambda t: t.replace("de 0 a 3 operações", "algumas operações"), "'de 0 a 3 operações'"),
        (lambda t: t.replace("Convicção de 1 a 5", "Convicção"), "'Convicção de 1 a 5'"),
        (lambda t: t.replace("2 casas decimais", "duas casas"), "'2 casas decimais'"),
        (lambda t: t.replace("`referencia_gatilho: premio`", "prêmio"), "`referencia_gatilho: premio`"),
        (lambda t: re.sub("(?i)liquidez", "volume", t), "não cobre liquidez"),
        (lambda t: re.sub(r"\bIV\b", "vol", t), "não cobre IV"),
        (lambda t: t + "\n" + "x" * 3 * ORCAMENTO_PROMPT, "orçamento"),
    ],
)
def test_conferir_prompt_aponta_o_problema(texto: str, mudar: Callable[[str], str], trecho: str) -> None:
    problemas = conferir_prompt(mudar(texto))
    assert any(trecho in p for p in problemas), problemas


def test_conferir_prompt_aceita_secao_nova_do_revisor(texto: str) -> None:
    extra = f"{marcador('licao-extra')}\n## Lição extra\n\nConfira o volume antes de operar.\n"
    assert conferir_prompt(texto + extra) == []


def test_numeros_do_contrato_vem_do_codigo(texto: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # Mudar o contrato da Decisão sem mudar o prompt é um problema (os números não são copiados à mão).
    monkeypatch.setattr(modulo, "MAXIMO_NOVAS", 4)
    monkeypatch.setattr(modulo, "CONVICCOES", range(1, 4))
    monkeypatch.setattr(modulo, "CASAS_PRECO", 3)
    problemas = "\n".join(conferir_prompt(texto))
    assert "'de 0 a 4 operações'" in problemas
    assert "'Convicção de 1 a 3'" in problemas
    assert "'3 casas decimais'" in problemas


# --- contrato das seções -------------------------------------------------------------------------------------------


def test_ler_secoes_aceita_subtitulos_e_texto_livre() -> None:
    t = "# P\n\nIntro.\n<!-- secao: a-1 -->\n## A\n\n### sub\n\nx\n<!-- secao: b -->\n## B\ny"
    p = ler_secoes(t)
    assert p.ids() == ("a-1", "b")
    assert p.preambulo == "# P\n\nIntro.\n"
    assert p.secao("b").titulo == "B" and p.secao("b").texto == "<!-- secao: b -->\n## B\ny"
    assert montar(p) == t
    with pytest.raises(KeyError):
        p.secao("c")


@pytest.mark.parametrize(
    ("texto", "trecho"),
    [
        ("# P\n", "nenhuma seção"),
        ("<!-- secao: a -->\n## A\n<!-- secao: a -->\n## A2\n", "repetida"),
        ("<!-- secao: a -->\ntexto\n## A\n", "não é seguido"),
        ("<!-- secao: a -->\n## A\n## B\n", "sem o marcador"),
        ("## A\n", "sem o marcador"),
        ("<!-- secao: A_1 -->\n## A\n", "fora do formato"),
        ("<!--secao: a-->\n## A\n", "fora do formato"),
        ("<!-- seção: a -->\n## A\n", "fora do formato"),
        ("<!-- secao: a -->", "não é seguido"),
    ],
)
def test_ler_secoes_recusa_fora_do_contrato(texto: str, trecho: str) -> None:
    with pytest.raises(PromptInvalido, match=trecho):
        ler_secoes(texto)


def test_marcador() -> None:
    assert marcador("checklist-acao") == "<!-- secao: checklist-acao -->"
    for ruim in ("", "Acao", "a_b", "a--b", "-a", "a b"):
        with pytest.raises(PromptInvalido):
            marcador(ruim)
