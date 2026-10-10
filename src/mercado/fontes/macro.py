"""Carga das fontes macro (BCB SGS e Focus, IBGE, Tesouro Direto, ANBIMA) num passo só.

As fontes dividem tabelas: `macro` recebe o SGS e o SIDRA, e `escrever_tabelas` substitui a partição
`ano=AAAA` inteira. Por isso a carga normaliza todas as fontes antes de gravar e grava cada tabela com as
linhas de todas as que contribuem para ela. Se uma fonte falha na normalização, nenhuma tabela dela é
regravada (as partições gravadas continuam intactas): regravar `macro` só com o SGS apagaria o SIDRA.
Um ano que não vira partição válida também não é regravado; a carga segue com os demais.

`FontesMacro.passos()` é o registro único (rótulo, fonte, tabelas que ela grava): download, normalização e
o conjunto de tabelas a não regravar percorrem a mesma tupla. O IPCA do SGS usa o calendário do IBGE, que
a fonte `bcb` recebe no construtor (`IbgeFonte.divulgacoes`).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from mercado.fontes import Fonte
from mercado.fontes.anbima_ettj import AnbimaEttjFonte
from mercado.fontes.bcb import BcbFocusFonte, BcbSgsFonte
from mercado.fontes.formato_macro import ErroFormatoMacro
from mercado.fontes.ibge import CalendarioIbgeAusente, IbgeFonte
from mercado.fontes.tesouro import TesouroFonte
from mercado.raw.armazem import Armazem, ResultadoDownload
from mercado.regras.calendario import Calendario, CalendarioIndisponivel
from mercado.tabelas.escrita import ParticaoInvalida, escrever_tabelas
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import SchemaInvalido

log = logging.getLogger(__name__)

INICIO_PADRAO = date(2010, 1, 1)

# Erros de dado que isolam a fonte (ou o ano); erros de uso (outros ValueError, KeyError) abortam a carga.
_ERROS_DE_FONTE = (ErroFormatoMacro, CalendarioIndisponivel, CalendarioIbgeAusente, OSError)
_ERROS_DE_ESCRITA = (ParticaoInvalida, SchemaInvalido, OSError)


@dataclass(frozen=True)
class PassoMacro:
    """Uma fonte da carga macro e as tabelas que ela grava (se ela falha, nenhuma delas é regravada)."""

    rotulo: str
    fonte: Fonte[Any]
    tabelas: tuple[str, ...]

    def normalizar(self) -> dict[str, pl.DataFrame]:
        """As tabelas da fonte a partir dos brutos que valem; uma tabela não declarada é erro de uso."""
        tabelas = self.fonte.normalizar(self.fonte.disponiveis())
        extras = sorted(set(tabelas) - set(self.tabelas))
        if extras:
            raise ValueError(f"{self.rotulo}: devolveu tabelas não declaradas {extras} (declaradas: {self.tabelas})")
        return dict(tabelas)


@dataclass(frozen=True)
class FontesMacro:
    sgs: BcbSgsFonte
    focus: BcbFocusFonte
    ibge: IbgeFonte
    tesouro: TesouroFonte
    anbima: AnbimaEttjFonte

    @classmethod
    def criar(cls, armazem: Armazem, calendario: Calendario, *, desde: date = INICIO_PADRAO) -> FontesMacro:
        ibge = IbgeFonte(armazem, calendario=calendario, desde=desde)
        return cls(
            sgs=BcbSgsFonte(armazem, calendario=calendario, divulgacoes=ibge.divulgacoes, desde=desde),
            focus=BcbFocusFonte(armazem, calendario=calendario, desde=desde),
            ibge=ibge,
            tesouro=TesouroFonte(armazem, calendario=calendario, desde=desde),
            anbima=AnbimaEttjFonte(armazem, calendario=calendario),
        )

    def passos(self) -> tuple[PassoMacro, ...]:
        return (
            PassoMacro("bcb_sgs", self.sgs, ("macro",)),
            PassoMacro("bcb_focus", self.focus, ("focus",)),
            PassoMacro("ibge", self.ibge, ("macro",)),
            PassoMacro("tesouro", self.tesouro, ("curva",)),
            PassoMacro("anbima_ettj", self.anbima, ("ettj", "ettj_svensson")),
        )


@dataclass
class ResumoMacro:
    """O que uma carga macro fez (log e, na Tarefa 8.0, relatório de qualidade)."""

    baixados: list[ResultadoDownload] = field(default_factory=list)
    falhas: list[ResultadoDownload] = field(default_factory=list)
    anos_gravados: dict[str, list[int]] = field(default_factory=dict)  # tabela -> anos regravados
    linhas: dict[str, int] = field(default_factory=dict)  # tabela -> linhas gravadas
    erros_de_fonte: dict[str, str] = field(default_factory=dict)  # rótulo do passo -> erro da normalização
    tabelas_nao_regravadas: dict[str, str] = field(default_factory=dict)  # tabela -> motivo (fonte dela falhou)
    anos_com_erro: dict[str, dict[int, str]] = field(default_factory=dict)  # tabela -> ano -> erro da escrita

    @property
    def ok(self) -> bool:
        """Se nenhuma fonte, tabela ou ano ficou de fora."""
        return not (self.erros_de_fonte or self.tabelas_nao_regravadas or self.anos_com_erro)


def carregar_macro(fontes: FontesMacro, raiz_parquet: Path, ate: date) -> ResumoMacro:
    """Baixa o que falta até `ate` em cada fonte e regrava, ano a ano, `macro`, `focus`, `curva`, `ettj` e
    `ettj_svensson` com as linhas de todas as fontes que não falharam."""
    resumo = ResumoMacro()
    passos = fontes.passos()
    for passo in passos:
        for item in passo.fonte.pendentes(ate):
            resultado = passo.fonte.baixar(item)
            (resumo.baixados if resultado.ok else resumo.falhas).append(resultado)
        log.info("%s: %d baixados, %d falhas até agora", passo.rotulo, len(resumo.baixados), len(resumo.falhas))

    por_tabela: dict[str, list[pl.DataFrame]] = defaultdict(list)
    falharam: set[str] = set()
    for passo in passos:
        try:
            tabelas = passo.normalizar()
        except _ERROS_DE_FONTE as erro:
            log.error("%s não normalizada: %s", passo.rotulo, erro)
            resumo.erros_de_fonte[passo.rotulo] = str(erro)
            falharam.update(passo.tabelas)
            continue
        for nome, df in tabelas.items():
            por_tabela[nome].append(df)
    for nome in sorted(set(por_tabela) | falharam):
        if nome in falharam:
            log.error("%s não regravada: uma fonte dela falhou na normalização", nome)
            falhas = sorted(p.rotulo for p in passos if nome in p.tabelas and p.rotulo in resumo.erros_de_fonte)
            resumo.tabelas_nao_regravadas[nome] = f"fonte com erro de normalização: {', '.join(falhas)}"
            continue
        _gravar(nome, pl.concat(por_tabela[nome]), raiz_parquet, resumo)
    return resumo


def _gravar(nome: str, df: pl.DataFrame, raiz_parquet: Path, resumo: ResumoMacro) -> None:
    tabela = REGISTRO[nome]
    anos = sorted(df.select(pl.col(tabela.particao).dt.year().unique()).to_series().to_list())
    for ano in anos:
        parte = df.filter(pl.col(tabela.particao).dt.year() == ano).sort(tabela.chave)
        try:
            escrever_tabelas({nome: parte}, raiz_parquet, anos=[ano])
        except _ERROS_DE_ESCRITA as erro:
            log.error("%s %d não regravada: %s", nome, ano, erro)
            resumo.anos_com_erro.setdefault(nome, {})[ano] = str(erro)
            continue
        resumo.anos_gravados.setdefault(nome, []).append(ano)
        resumo.linhas[nome] = resumo.linhas.get(nome, 0) + parte.height
    log.info("%s: %d linhas em %d anos", nome, resumo.linhas.get(nome, 0), len(resumo.anos_gravados.get(nome, [])))
