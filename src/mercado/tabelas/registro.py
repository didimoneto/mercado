"""Registro das tabelas normalizadas: schema, chave, partição e versionamento de cada uma.

É a lista que a escrita (`mercado.tabelas.escrita`) e a leitura (`mercado.pit.base_em.BaseEm`) usam,
e que o teste de propriedade anti-lookahead varre: uma tabela nova entra aqui e passa a ser gravada,
exposta por `BaseEm(D)` e testada sem mais nada.

Tabela versionada (ex.: `demonstracoes`, reapresentações da CVM): a coluna de versão faz parte da
chave, e `documento` são as colunas que identificam o documento reapresentado. Em D, `BaseEm` devolve
de cada documento só as linhas da maior versão com `liberado_em <= D` (a versão inteira, nunca uma
mistura de versões conta a conta); `<tabela>_versoes` traz todas as versões liberadas até D, para
auditar reapresentações (RF-32).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

import polars as pl

from mercado.tabelas.schemas import (
    CAPITAL,
    COLUNAS_COMUNS,
    CURVA,
    DEMONSTRACOES,
    EMPRESAS,
    ETTJ,
    ETTJ_SVENSSON,
    EVENTOS,
    FOCUS,
    INDICES,
    MACRO,
    OPCOES,
    OPCOES_GREGAS,
    PRECOS,
    PREGOES,
    PROVENTOS,
    UNIVERSO,
)


@dataclass(frozen=True)
class Versionamento:
    coluna: str  # inteiro crescente: a maior versão é a mais recente
    documento: tuple[str, ...]  # identifica o documento cujas versões competem


@dataclass(frozen=True)
class Tabela:
    nome: str
    schema: pl.Schema
    chave: tuple[str, ...]
    particao: str  # coluna Date que define `ano=AAAA`
    versionamento: Versionamento | None = None

    def __post_init__(self) -> None:
        if not self.nome.isidentifier() or not self.nome.islower():
            raise ValueError(f"tabela {self.nome!r}: o nome precisa ser um identificador SQL em minúsculas")
        faltando = [c for c in COLUNAS_COMUNS if self.schema.get(c) != COLUNAS_COMUNS[c]]
        if faltando:
            raise ValueError(f"tabela {self.nome}: colunas comuns ausentes ou com outro tipo: {faltando}")
        fora = [c for c in (*self.chave, self.particao) if c not in self.schema]
        if not self.chave or fora:
            raise ValueError(f"tabela {self.nome}: chave/partição com colunas fora do schema: {fora}")
        if self.schema[self.particao] != pl.Date():
            raise ValueError(f"tabela {self.nome}: a partição {self.particao} precisa ser Date")
        if self.versionamento is not None:
            versao, documento = self.versionamento.coluna, self.versionamento.documento
            if versao not in self.chave or not self.schema[versao].is_integer():
                raise ValueError(f"tabela {self.nome}: a versão {versao} precisa ser inteira e fazer parte da chave")
            if not documento or versao in documento or not set(documento) <= set(self.chave):
                raise ValueError(f"tabela {self.nome}: o documento {documento} precisa ser parte da chave sem a versão")

    @property
    def relacoes(self) -> tuple[str, ...]:
        """Nomes que `BaseEm(D)` expõe para a tabela: ela e, se versionada, `<nome>_versoes`."""
        return (self.nome, self.nome + SUFIXO_VERSOES) if self.versionamento is not None else (self.nome,)


SUFIXO_VERSOES = "_versoes"  # todas as versões liberadas até D de uma tabela versionada

# O documento reapresentável da CVM (DFP ou ITR de uma companhia numa data de referência): demonstrações e
# composição do capital vêm dele e competem versão a versão.
DOCUMENTO_CVM = ("cnpj", "tipo", "dt_refer")

Registro = Mapping[str, Tabela]


def montar_registro(*tabelas: Tabela) -> Registro:
    """Registro imutável indexado pelo nome; recusa nomes (ou relações expostas) repetidos."""
    por_nome: dict[str, Tabela] = {}
    relacoes: set[str] = set()
    for tabela in tabelas:
        if tabela.nome in por_nome:
            raise ValueError(f"tabela {tabela.nome} registrada duas vezes")
        repetidas = relacoes & set(tabela.relacoes)
        if repetidas:
            raise ValueError(f"tabela {tabela.nome}: relação já exposta por outra tabela: {sorted(repetidas)}")
        por_nome[tabela.nome] = tabela
        relacoes.update(tabela.relacoes)
    return MappingProxyType(por_nome)


REGISTRO: Registro = montar_registro(
    Tabela("pregoes", PREGOES, chave=("data",), particao="data"),
    Tabela("precos", PRECOS, chave=("data", "ticker"), particao="data"),
    Tabela("opcoes", OPCOES, chave=("data", "ticker"), particao="data"),
    Tabela("indices", INDICES, chave=("data", "indice"), particao="data"),
    Tabela(
        "proventos",
        PROVENTOS,
        chave=("isin", "tipo", "data_aprovacao", "data_com", "parcela"),
        particao="data_com",
    ),
    Tabela("macro", MACRO, chave=("serie", "data_ref"), particao="data_ref"),
    Tabela("focus", FOCUS, chave=("indicador", "data_coleta", "data_referencia"), particao="data_coleta"),
    Tabela("curva", CURVA, chave=("data", "titulo", "vencimento"), particao="data"),
    Tabela("ettj", ETTJ, chave=("data", "curva", "vertice_du"), particao="data"),
    Tabela("ettj_svensson", ETTJ_SVENSSON, chave=("data", "curva"), particao="data"),
    Tabela(
        "empresas",
        EMPRESAS,
        chave=("cnpj", "ticker", "id_documento"),
        particao="dt_refer",
        versionamento=Versionamento("id_documento", documento=("cnpj",)),
    ),
    Tabela(
        "demonstracoes",
        DEMONSTRACOES,
        chave=("cnpj", "tipo", "dt_refer", "demonstracao", "consolidado", "cd_conta", "periodo", "versao"),
        particao="dt_refer",
        versionamento=Versionamento("versao", documento=DOCUMENTO_CVM),
    ),
    Tabela(
        "capital",
        CAPITAL,
        chave=("cnpj", "tipo", "dt_refer", "versao"),
        particao="dt_refer",
        versionamento=Versionamento("versao", documento=DOCUMENTO_CVM),
    ),
    Tabela("eventos", EVENTOS, chave=("num_protocolo",), particao="data_entrega"),
    Tabela("universo", UNIVERSO, chave=("mes", "ticker"), particao="mes"),
    Tabela("opcoes_gregas", OPCOES_GREGAS, chave=("data", "ticker"), particao="data"),
)
