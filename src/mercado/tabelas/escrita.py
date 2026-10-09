"""Escritor de Parquet particionado por ano, determinístico e idempotente, guiado pelo registro.

Cada partição é um único arquivo `<raiz>/<tabela>/ano=AAAA/dados.parquet`, reescrito inteiro a cada
carga. Schema, chave e coluna de partição vêm de `mercado.tabelas.registro`: as linhas precisam estar
exatamente no schema canônico (`mercado.tabelas.schemas.validar_schema`) e são ordenadas pela chave
antes de gravar, então a mesma entrada gera o mesmo arquivo, byte a byte.

Várias tabelas de uma mesma carga (ex.: `pregoes`, `precos` e `opcoes` de um ano do COTAHIST) são
gravadas juntas por `escrever_tabelas`: todas são validadas antes de gravar qualquer arquivo, todas
as partições vão primeiro para temporários `.tmp` e só então os temporários substituem os arquivos
(`os.replace`, um por partição). Uma entrada inválida ou um erro ao gravar os temporários não muda
nenhuma partição; um leitor nunca vê arquivo pela metade. O que resta é a troca: se um `os.replace`
levanta exceção, os temporários ainda não trocados são apagados e a exceção sobe; se o processo é
interrompido entre um `os.replace` e o seguinte, o `.tmp` restante fica no disco (é sobrescrito na
próxima gravação). Nos dois casos parte das partições já foi trocada e parte não, e a carga seguinte
(que regrava o ano inteiro) corrige.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import polars as pl

from mercado.tabelas.registro import REGISTRO, Registro, Tabela
from mercado.tabelas.schemas import validar_schema

NOME_ARQUIVO = "dados.parquet"
_PARTICAO = re.compile(r"^ano=(\d{4})$")


class ParticaoInvalida(ValueError):
    """As linhas não podem virar partições: data nula, ano fora dos pedidos ou chave duplicada."""


def caminho_particao(raiz: Path, tabela: str, ano: int) -> Path:
    return raiz / tabela / f"ano={ano}" / NOME_ARQUIVO


def _validar(df: pl.DataFrame, tabela: Tabela, anos: Sequence[int] | None) -> list[int]:
    """Anos das partições que `df` substitui (os pedidos em `anos` ou, sem eles, os presentes em `df`).

    Levanta `SchemaInvalido` se `df` não estiver no schema canônico da tabela e `ParticaoInvalida`
    se a coluna de partição tiver nulo, se houver linha de um ano fora de `anos` ou se a chave se
    repetir. Não grava nada.
    """
    validar_schema(df, tabela.nome, tabela.schema)
    coluna_data = tabela.particao
    nulas = df[coluna_data].null_count()
    if nulas:
        raise ParticaoInvalida(f"{tabela.nome}: {coluna_data} nula em {nulas} linha(s)")
    presentes = set(df.select(pl.col(coluna_data).dt.year().unique()).to_series().to_list())
    alvo = sorted(presentes if anos is None else set(anos))
    fora = sorted(presentes - set(alvo))
    if fora:
        raise ParticaoInvalida(f"{tabela.nome}: linhas de {fora} fora dos anos pedidos {alvo}")
    duplicadas = df.select(tabela.chave).is_duplicated().sum()
    if duplicadas:
        raise ParticaoInvalida(f"{tabela.nome}: {duplicadas} linha(s) com chave duplicada {list(tabela.chave)}")
    return alvo


def escrever_tabelas(
    tabelas: Mapping[str, pl.DataFrame],
    raiz: Path,
    *,
    anos: Iterable[int] | None = None,
    registro: Registro = REGISTRO,
) -> list[Path]:
    """Grava cada tabela particionada pelo ano da sua coluna de partição e devolve os arquivos gravados.

    Toda tabela precisa estar em `registro` e no seu schema canônico (`SchemaInvalido` senão).
    `anos` (padrão: os anos presentes em cada tabela) são as partições substituídas; um ano pedido
    sem linhas vira uma partição vazia com o schema da tabela. Ver o módulo para a ordem
    validar -> temporários -> `os.replace`.
    """
    desconhecidas = sorted(set(tabelas) - set(registro))
    if desconhecidas:
        raise KeyError(f"tabelas fora do registro: {desconhecidas}")
    pedidos = None if anos is None else sorted(set(anos))
    alvos: dict[str, list[int]] = {}
    for nome, df in tabelas.items():
        alvos[nome] = _validar(df, registro[nome], pedidos)

    preparados: list[tuple[Path, Path]] = []  # (temporário, destino)
    try:
        for nome, df in tabelas.items():
            tabela = registro[nome]
            for ano in alvos[nome]:
                destino = caminho_particao(raiz, nome, ano)
                destino.parent.mkdir(parents=True, exist_ok=True)
                temporario = destino.with_name(destino.name + ".tmp")
                preparados.append((temporario, destino))
                particao = df.filter(pl.col(tabela.particao).dt.year() == ano).sort(tabela.chave)
                particao.write_parquet(temporario)
        for temporario, destino in preparados:
            os.replace(temporario, destino)
    except BaseException:
        # Os temporários já trocados não existem mais; sobram (e são apagados) só os não trocados.
        for temporario, _ in preparados:
            temporario.unlink(missing_ok=True)
        raise
    return [destino for _, destino in preparados]


def anos_gravados(raiz: Path, tabela: str) -> list[int]:
    pasta = raiz / tabela
    if not pasta.is_dir():
        return []
    anos = []
    for item in pasta.iterdir():
        casamento = _PARTICAO.fullmatch(item.name)
        if casamento and (item / NOME_ARQUIVO).is_file():
            anos.append(int(casamento.group(1)))
    return sorted(anos)
