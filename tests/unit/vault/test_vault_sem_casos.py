"""Cópia do Vault sem Casos (modo anonimizado do PRD `analista`, RF-07): `materializar(..., copia=SEM_CASOS)` não traz
nenhum Caso (nem os já conhecidos em D), o que cita um Caso sai da cópia como sai o que cita nota oculta, e o nome
do Caso entra nos termos ocultos que o scanner do Snapshot procura."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

from mercado.snapshot.vazamento import SEM_DATAS, ProibidosAnonimizado, escanear
from mercado.vault.materializar import AVISO_REVOGADA_SEM_DATAS, SEM_CASOS, materializar, termos_ocultos
from mercado.vault.nota import ler_nota
from mercado.vault.schema import validar_nota
from mercado.vault.temporal import modelo_visivel_em

VAULT = Path(__file__).resolve().parents[2] / "fixtures" / "vault" / "limpo"
D = date(2012, 3, 1)
"""Depois da `data_conhecimento` do Caso `crise-2008` (2008-09-15): no nomeado ele é visível."""


def _md(copia: Path) -> list[str]:
    return sorted(p.relative_to(copia).as_posix() for p in copia.rglob("*.md"))


def test_copia_sem_casos(tmp_path: Path) -> None:
    com = materializar(VAULT, D, destino=tmp_path, calendario=None)
    sem = materializar(VAULT, D, destino=tmp_path, calendario=None, copia=SEM_CASOS)
    assert "casos/crise-2008.md" in _md(com)
    assert _md(sem) == [p for p in _md(com) if not p.startswith("casos/")]
    assert com != sem  # o cache separa as duas cópias pelo conteúdo
    assert "[[crise-2008]]" in (com / "00-mapa.md").read_text(encoding="utf-8")
    assert "crise-2008" not in (sem / "00-mapa.md").read_text(encoding="utf-8")  # o item que citava o Caso saiu


def test_casos_entram_nos_termos_ocultos() -> None:
    assert "crise-2008" not in termos_ocultos(VAULT, D)
    assert "crise-2008" in termos_ocultos(VAULT, D, copia=SEM_CASOS)


def test_visibilidade_do_caso() -> None:
    nota = ler_nota(VAULT / "casos" / "crise-2008.md")
    modelo = validar_nota(nota)
    assert modelo_visivel_em(nota, modelo, D)
    assert not modelo_visivel_em(nota, modelo, D, casos=False)


def test_caso_cita_ticker_e_so_a_copia_sem_casos_passa_no_scanner_do_anonimizado(tmp_path: Path) -> None:
    """O Caso da fixture cita PETR4: na cópia com Casos o scanner do anonimizado (sem datas, como na Rodada) acusa;
    na sem Casos, nada."""
    proibidos = ProibidosAnonimizado(frozenset({"PETR4"}), frozenset(), datas=SEM_DATAS)
    com = materializar(VAULT, D, destino=tmp_path, calendario=None)
    sem = materializar(VAULT, D, destino=tmp_path, calendario=None, copia=SEM_CASOS)
    assert [o.trecho for o in escanear(com, D, datas=proibidos) if o.arquivo.endswith(".md")] == ["PETR4"]
    assert [o for o in escanear(sem, D, datas=proibidos) if o.arquivo.endswith(".md")] == []


def test_copia_sem_casos_sem_vigencia_nem_data_de_consulta(tmp_path: Path) -> None:
    """A cópia sem Casos (modo anonimizado) não leva as datas de frontmatter que limitariam D: a vigência das Regras
    (o início dela é um limite inferior para D) e o `consultado_em` das fontes. A prosa fica como está."""
    com = materializar(VAULT, D, destino=tmp_path, calendario=None)
    sem = materializar(VAULT, D, destino=tmp_path, calendario=None, copia=SEM_CASOS)
    regra_com = ler_nota(com / "tributacao" / "aliquota-swing-trade.md")
    regra_sem = ler_nota(sem / "tributacao" / "aliquota-swing-trade.md")
    assert regra_com.meta["vigencia"] == {"inicio": date(2005, 1, 1)}
    assert "vigencia" not in regra_sem.meta and "revogada" not in regra_sem.meta
    assert all("consultado_em" in f for f in regra_com.meta["fontes"])
    assert regra_sem.meta["fontes"] == [{k: v for k, v in f.items() if k != "consultado_em"}
                                        for f in regra_com.meta["fontes"]]  # fmt: skip
    for nota in sem.rglob("*.md"):
        assert "consultado_em" not in nota.read_text(encoding="utf-8"), nota
    assert regra_sem.corpo == regra_com.corpo  # a prosa ("desde 2005-01-01") não é tocada: pendência registrada


def test_regra_revogada_sem_casos_tem_aviso_sem_datas(tmp_path: Path) -> None:
    raiz = tmp_path / "knowledge"
    shutil.copytree(VAULT, raiz)
    regra = raiz / "tributacao" / "aliquota-swing-trade.md"
    regra.write_text(regra.read_text(encoding="utf-8").replace("fim: null", "fim: 2010-12-31"), encoding="utf-8")
    sem = materializar(raiz, D, destino=tmp_path / "copias", calendario=None, copia=SEM_CASOS)
    nota = ler_nota(sem / "tributacao" / "aliquota-swing-trade.md")
    assert nota.meta["revogada"] is True and "vigencia" not in nota.meta
    assert nota.corpo.startswith(AVISO_REVOGADA_SEM_DATAS)
    assert "2010" not in nota.corpo
