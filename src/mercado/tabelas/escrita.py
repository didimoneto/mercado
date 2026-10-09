"""Escritor simples de Parquet particionado por ano, determinístico e idempotente.

Cada partição é um único arquivo `<raiz>/<tabela>/ano=AAAA/dados.parquet`, reescrito inteiro a cada
carga. As linhas são ordenadas pela chave antes de gravar: a mesma entrada gera o mesmo arquivo, byte
a byte. A Tarefa 3.0 adota este escritor e acrescenta schemas canônicos e registro de tabelas.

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

NOME_ARQUIVO = "dados.parquet"
_PARTICAO = re.compile(r"^ano=(\d{4})$")


class ParticaoInvalida(ValueError):
    """As linhas não podem virar partições: data nula, ano fora dos pedidos ou chave duplicada."""


def caminho_particao(raiz: Path, tabela: str, ano: int) -> Path:
    return raiz / tabela / f"ano={ano}" / NOME_ARQUIVO


def validar_particoes(
    df: pl.DataFrame, tabela: str, *, coluna_data: str, chave: Sequence[str], anos: Iterable[int] | None = None
) -> list[int]:
    """Anos das partições que `df` substitui (os pedidos em `anos` ou, sem eles, os presentes em `df`).

    Levanta `ParticaoInvalida` se `coluna_data` tiver nulo, se houver linha de um ano fora de `anos`
    ou se a chave se repetir. Não grava nada.
    """
    nulas = df[coluna_data].null_count()
    if nulas:
        raise ParticaoInvalida(f"{tabela}: {coluna_data} nula em {nulas} linha(s)")
    presentes = set(df.select(pl.col(coluna_data).dt.year().unique()).to_series().to_list())
    alvo = sorted(presentes if anos is None else set(anos))
    fora = sorted(presentes - set(alvo))
    if fora:
        raise ParticaoInvalida(f"{tabela}: linhas de {fora} fora dos anos pedidos {alvo}")
    duplicadas = df.select(chave).is_duplicated().sum()
    if duplicadas:
        raise ParticaoInvalida(f"{tabela}: {duplicadas} linha(s) com chave duplicada {list(chave)}")
    return alvo


def escrever_tabelas(
    tabelas: Mapping[str, pl.DataFrame],
    raiz: Path,
    *,
    chaves: Mapping[str, Sequence[str]],
    coluna_data: str,
    anos: Iterable[int] | None = None,
) -> list[Path]:
    """Grava cada tabela particionada pelo ano de `coluna_data` e devolve os arquivos gravados.

    `anos` (padrão: os anos presentes em cada tabela) são as partições substituídas; um ano pedido
    sem linhas vira uma partição vazia com o schema da tabela. Ver o módulo para a ordem
    validar -> temporários -> `os.replace`.
    """
    pedidos = None if anos is None else sorted(set(anos))
    alvos = {
        tabela: validar_particoes(df, tabela, coluna_data=coluna_data, chave=chaves[tabela], anos=pedidos)
        for tabela, df in tabelas.items()
    }

    preparados: list[tuple[Path, Path]] = []  # (temporário, destino)
    try:
        for tabela, df in tabelas.items():
            for ano in alvos[tabela]:
                destino = caminho_particao(raiz, tabela, ano)
                destino.parent.mkdir(parents=True, exist_ok=True)
                temporario = destino.with_name(destino.name + ".tmp")
                preparados.append((temporario, destino))
                df.filter(pl.col(coluna_data).dt.year() == ano).sort(chaves[tabela]).write_parquet(temporario)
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
