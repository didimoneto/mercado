"""Fontes de dados: cada módulo diz o que falta baixar, baixa pelo armazém e normaliza em tabelas.

Contrato (techspec, "Interfaces Principais"), adaptado ao armazém da Tarefa 1.0: a fonte recebe o
`Armazem` no construtor; `baixar` devolve o `ResultadoDownload` do armazém (que nunca levanta por
falha de rede); `disponiveis` diz quais brutos ok a fonte tem, cada um identificado pela chave da
própria fonte (ex.: `ArquivoB3` no COTAHIST); e `normalizar` recebe esse mapa, porque a extração de
ZIP passa por `Armazem.extrair(resultado)` e a fonte precisa saber o que cada bruto cobre.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Protocol, TypeVar

import polars as pl

from mercado.raw.armazem import Armazem, ResultadoDownload

log = logging.getLogger(__name__)

Bruto = TypeVar("Bruto")  # como a fonte identifica cada bruto (hashable)


@dataclass(frozen=True)
class ItemDownload:
    """Um arquivo a baixar, com os mesmos argumentos de `Armazem.obter`.

    `alternativas` são tentadas em ordem se o download principal falhar (ex.: COTAHIST mensal no
    lugar de um diário). `datado` pede a cópia datada do dia (fontes que se sobrescrevem). `formulario`
    são os campos de um POST de formulário (ex.: ANBIMA ETTJ); vazio = GET. `aceita_vazio=False` faz da
    resposta sem corpo uma falha de download (o item continua pendente), para fontes em que o corpo vazio
    é indisponibilidade e não "nada a informar". `preparar` transforma o arquivo baixado antes de o armazém
    registrá-lo (`Armazem.obter(preparar=)`; ex.: descartar o PDF dos documentos da CVM).
    """

    fonte: str
    url: str
    nome: str | None = None
    alternativas: tuple[ItemDownload, ...] = ()
    datado: bool = False
    formulario: tuple[tuple[str, str], ...] = ()
    aceita_vazio: bool = True
    preparar: Callable[[Path], object] | None = None


def baixar_item(armazem: Armazem, item: ItemDownload) -> ResultadoDownload:
    """Baixa `item`; se falhar, tenta as alternativas em ordem e devolve a primeira ok (ou a falha original)."""
    http: dict[str, Any] = {} if item.aceita_vazio else {"aceita_vazio": False}
    if item.formulario:
        http |= {"metodo": "POST", "data": dict(item.formulario)}
    if item.preparar is not None:
        http["preparar"] = item.preparar
    resultado = armazem.obter(item.fonte, item.url, item.nome, datado=item.datado, **http)
    if resultado.ok:
        return resultado
    for alternativa in item.alternativas:
        log.warning("%s: %s falhou, tentando %s", item.fonte, item.url, alternativa.url)
        outro = baixar_item(armazem, alternativa)
        if outro.ok:
            return outro
    return resultado


class Fonte(Protocol[Bruto]):
    """Uma fonte de dados. `normalizar` pode aceitar argumentos keyword-only opcionais de contexto
    (ex.: o mapa ISIN -> ticker dos anos já gravados, no COTAHIST)."""

    nome: str

    def pendentes(self, ate: date) -> list[ItemDownload]:
        """O que falta no armazém para cobrir a fonte até `ate`."""
        ...

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        """Baixa `item` (ou uma alternativa) pelo armazém (`baixar_item`); idempotente."""
        ...

    def disponiveis(self) -> dict[Bruto, ResultadoDownload]:
        """Brutos ok no armazém (conferidos com o disco), pela chave da fonte. Uma fonte com várias cópias
        do mesmo conteúdo pode devolver só as que valem (ex.: `b3_proventos`, uma cópia por consulta)."""
        ...

    def normalizar(self, brutos: Mapping[Bruto, ResultadoDownload]) -> dict[str, pl.DataFrame]:
        """Tabela -> linhas normalizadas a partir dos brutos ok (um subconjunto de `disponiveis`)."""
        ...
