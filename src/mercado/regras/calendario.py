"""Calendário de pregões da B3: a régua de tempo de todo o sistema.

- Passado: pregões são as datas presentes no COTAHIST (tabela `pregoes`). Um dia útil ausente do
  COTAHIST não é pregão, mesmo que não seja feriado (o relatório de qualidade aponta buracos).
- Futuro (depois do último pregão conhecido): dias de semana menos `config/feriados.yaml`, que cobre
  o ano corrente e o próximo. Um ano sem feriados cadastrados levanta `CalendarioIndisponivel`, para
  nunca contar dias úteis com um calendário inventado.
- Antes do primeiro pregão conhecido não há calendário (`CalendarioIndisponivel`).

`dias_uteis(inicio, fim)` conta os pregões `d` com `inicio < d <= fim`: em D, o número de pregões até o
vencimento (0 no próprio vencimento).

`calendario_da_base(parquet_dir)` monta o calendário real: pregões gravados na base + `config/feriados.yaml`.
"""

from __future__ import annotations

import bisect
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from mercado.config import RAIZ_PROJETO
from mercado.tabelas.escrita import anos_gravados, caminho_particao

ARQUIVO_FERIADOS = RAIZ_PROJETO / "config" / "feriados.yaml"
_UM_DIA = timedelta(days=1)


class DataNaoEPregao(ValueError):
    """A Data de decisão D não é pregão: D é o fechamento de um pregão (o Snapshot de D lê a base até ele, e a regra
    "data sem hora vale a partir do pregão seguinte" da cópia do Vault pede um pregão). Levantada por
    `vault.materializar` e `snapshot.leitura`, para quem chama tratar a mesma D com uma só exceção."""


class CalendarioIndisponivel(LookupError):
    """A data está fora do que o calendário conhece (antes do COTAHIST ou ano sem feriados cadastrados)."""


class Feriados:
    """Dias de semana sem pregão, por ano, para a projeção de pregões futuros."""

    def __init__(self, por_ano: Mapping[int, frozenset[date]]):
        self._por_ano = dict(por_ano)

    @property
    def anos(self) -> frozenset[int]:
        return frozenset(self._por_ano)

    def do_ano(self, ano: int) -> frozenset[date]:
        """Feriados de `ano`; `CalendarioIndisponivel` se o ano não está cadastrado."""
        try:
            return self._por_ano[ano]
        except KeyError:
            raise CalendarioIndisponivel(
                f"sem feriados cadastrados para {ano} em config/feriados.yaml; não dá para projetar pregões"
            ) from None


class _DiaSemPregao(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    data: date
    motivo: str


class _AnoFeriados(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    status: Literal["confirmado", "parcial", "previsto"]
    conferido_ate: date | None = None
    dias: list[_DiaSemPregao]


class _ArquivoFeriados(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    anos: dict[int, _AnoFeriados]


def carregar_feriados(arquivo: Path | None = None) -> Feriados:
    """Lê `config/feriados.yaml` (ou `arquivo`); recusa fim de semana e data fora do ano em que está."""
    arquivo = arquivo or ARQUIVO_FERIADOS
    try:
        conteudo = _ArquivoFeriados.model_validate(yaml.safe_load(arquivo.read_text(encoding="utf-8")))
    except ValidationError as erro:
        raise ValueError(f"{arquivo}: feriados inválidos\n{erro}") from erro
    except yaml.YAMLError as erro:
        raise ValueError(f"{arquivo}: YAML inválido\n{erro}") from erro
    por_ano: dict[int, frozenset[date]] = {}
    for ano, bloco in conteudo.anos.items():
        for dia in bloco.dias:
            if dia.data.year != ano:
                raise ValueError(f"{arquivo}: {dia.data} está cadastrado no ano {ano}")
            if dia.data.weekday() >= 5:
                raise ValueError(f"{arquivo}: {dia.data} cai em fim de semana; liste só dias de semana")
        por_ano[ano] = frozenset(d.data for d in bloco.dias)
    return Feriados(por_ano)


class Calendario:
    """Pregões passados (do COTAHIST) + projeção dos futuros (dias úteis menos feriados)."""

    def __init__(self, pregoes_passados: Iterable[date], feriados: Feriados):
        self._passados: list[date] = sorted(set(pregoes_passados))
        self._conjunto = frozenset(self._passados)
        self._feriados = feriados

    @property
    def primeiro_pregao_conhecido(self) -> date | None:
        """Primeiro pregão vindo do COTAHIST; antes dele o calendário não responde."""
        return self._passados[0] if self._passados else None

    @property
    def ultimo_pregao_conhecido(self) -> date | None:
        """Último pregão vindo do COTAHIST; depois dele vale a projeção."""
        return self._passados[-1] if self._passados else None

    def eh_pregao(self, d: date) -> bool:
        if self._no_passado(d):
            return d in self._conjunto
        return self._projetado(d)

    def proximo_pregao(self, d: date) -> date:
        """Primeiro pregão estritamente depois de `d`."""
        ultimo = self.ultimo_pregao_conhecido
        if ultimo is not None and d < ultimo:
            self._exigir_conhecido(d)
            return self._passados[bisect.bisect_right(self._passados, d)]
        candidato = d + _UM_DIA
        while not self._projetado(candidato):
            candidato += _UM_DIA
        return candidato

    def pregao_anterior(self, d: date) -> date:
        """Último pregão estritamente antes de `d`."""
        candidato = d - _UM_DIA
        while not self._no_passado(candidato):
            if self._projetado(candidato):
                return candidato
            candidato -= _UM_DIA
        indice = bisect.bisect_right(self._passados, candidato)
        if indice == 0:
            raise CalendarioIndisponivel(f"não há pregão conhecido antes de {d} (antes do primeiro pregão)")
        return self._passados[indice - 1]

    def pregoes_entre(self, inicio: date, fim: date) -> list[date]:
        """Pregões de `inicio` a `fim`, inclusive as duas pontas (vazio se `fim < inicio`)."""
        if fim < inicio:
            return []
        self._exigir_conhecido(inicio)
        ultimo = self.ultimo_pregao_conhecido
        resultado: list[date] = []
        if ultimo is not None and inicio <= ultimo:
            de = bisect.bisect_left(self._passados, inicio)
            ate = bisect.bisect_right(self._passados, min(fim, ultimo))
            resultado.extend(self._passados[de:ate])
            inicio = ultimo + _UM_DIA
        dia = inicio
        while dia <= fim:
            if self._projetado(dia):
                resultado.append(dia)
            dia += _UM_DIA
        return resultado

    def dias_uteis(self, inicio: date, fim: date) -> int:
        """Número de pregões `d` com `inicio < d <= fim` (ex.: pregões de D até o vencimento)."""
        if fim < inicio:
            raise ValueError(f"fim ({fim}) antes do início ({inicio})")
        if fim == inicio:
            return 0
        return len(self.pregoes_entre(inicio + _UM_DIA, fim))

    def _no_passado(self, d: date) -> bool:
        """`d` está na faixa coberta pelo COTAHIST (levanta se for antes do primeiro pregão)."""
        ultimo = self.ultimo_pregao_conhecido
        if ultimo is None or d > ultimo:
            return False
        self._exigir_conhecido(d)
        return True

    def _exigir_conhecido(self, d: date) -> None:
        if self._passados and d < self._passados[0]:
            raise CalendarioIndisponivel(
                f"{d} é antes do primeiro pregão conhecido ({self._passados[0]}); carregue o COTAHIST desse período"
            )

    def _projetado(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self._feriados.do_ano(d.year)


def calendario_da_base(parquet_dir: Path, feriados: Feriados | None = None) -> Calendario | None:
    """Calendário com os pregões gravados na tabela `pregoes` de `parquet_dir` e os `feriados` (padrão:
    `config/feriados.yaml`); None se a base não tem pregões (quem usa o Vault sem a camada de dados decide o que
    fazer, como avisar que D não foi conferida)."""
    anos = anos_gravados(parquet_dir, "pregoes")
    if not anos:
        return None
    datas = pl.concat(
        [pl.read_parquet(caminho_particao(parquet_dir, "pregoes", ano), columns=["data"]) for ano in anos]
    )
    return Calendario(datas["data"].to_list(), feriados if feriados is not None else carregar_feriados())
