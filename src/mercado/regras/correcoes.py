"""Correções versionadas de eventos da B3 (`config/regras/correcoes_proventos.yaml`).

A B3 às vezes publica um evento errado (ex.: o grupamento de 31/10/2011 do Itaú sem o desdobramento
simultâneo). A lista diz quais eventos (isin, tipo, data-com) a fonte `b3_proventos` deve ignorar; cada um
leva o motivo, que vai para o relatório de qualidade. É regra (versionada e revisável), não dado baixado.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from mercado.config import RAIZ_PROJETO
from mercado.regras.ajuste import TIPOS

ARQUIVO_CORRECOES = RAIZ_PROJETO / "config" / "regras" / "correcoes_proventos.yaml"

_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")

ChaveEvento = tuple[str, str, date]  # (isin, tipo, data-com)


class _Ignorar(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    isin: str
    tipo: str
    data_com: date
    motivo: str

    @field_validator("isin")
    @classmethod
    def _isin_valido(cls, isin: str) -> str:
        if not _ISIN.fullmatch(isin):
            raise ValueError(f"ISIN inválido: {isin!r}")
        return isin

    @field_validator("tipo")
    @classmethod
    def _tipo_valido(cls, tipo: str) -> str:
        if tipo not in TIPOS:
            raise ValueError(f"tipo {tipo!r} fora de {TIPOS}")
        return tipo


class _ArquivoCorrecoes(BaseModel):
    """O YAML inteiro. `fonte` é a fonte cujos eventos a lista corrige; só `b3_proventos` aplica correções hoje, e
    um valor diferente é recusado (lista trocada de arquivo). A procedência de cada item vai no comentário do YAML."""

    model_config = ConfigDict(extra="forbid")
    fonte: Literal["b3_proventos"]
    ignorar: list[_Ignorar]


@dataclass(frozen=True)
class CorrecoesProventos:
    """Eventos a ignorar: chave (isin, tipo, data-com) -> motivo."""

    ignorar: dict[ChaveEvento, str]

    def motivo(self, isin: str, tipo: str, data_com: date) -> str | None:
        """O motivo de ignorar o evento, ou None se ele vale."""
        return self.ignorar.get((isin, tipo, data_com))


def carregar_correcoes(arquivo: Path | None = None) -> CorrecoesProventos:
    """As correções de `config/regras/correcoes_proventos.yaml` (ou de `arquivo`); chave repetida é erro."""
    arquivo = arquivo or ARQUIVO_CORRECOES
    try:
        conteudo = _ArquivoCorrecoes.model_validate(yaml.safe_load(arquivo.read_text(encoding="utf-8")))
    except ValidationError as erro:
        raise ValueError(f"{arquivo}: lista de correções inválida\n{erro}") from erro
    ignorar: dict[ChaveEvento, str] = {}
    for item in conteudo.ignorar:
        chave = (item.isin, item.tipo, item.data_com)
        if chave in ignorar:
            raise ValueError(f"{arquivo}: evento repetido {chave}")
        ignorar[chave] = item.motivo
    return CorrecoesProventos(ignorar)
