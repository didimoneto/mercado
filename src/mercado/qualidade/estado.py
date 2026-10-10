"""`data/estado.json`: se a base está apta, de qual carga e até qual pregão (techspec, Monitoramento).

Só uma Base apta alimenta Rodadas e o Paper trading: `mercado.pit.base_em.BaseEm` lê este arquivo e
recusa a base quando `apta` é falso, quando o arquivo não existe ou quando ele é inválido. Quem gera o
estado a cada carga é o relatório de qualidade (`mercado.qualidade.execucao`): a base é apta quando nenhum check
achou problema crítico (RF-34), e continua não apta até a próxima carga limpa.

Códigos de saída de `mercado dados carregar|atualizar|qualidade` (techspec): 0 = base apta, 2 = não apta, 1 = erro.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from mercado.arquivos import gravar_atomico
from mercado.config import Config
from mercado.problemas import Problema, tem_critico

SAIDA_APTA = 0
SAIDA_ERRO = 1
SAIDA_NAO_APTA = 2


class Estado(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    apta: bool
    carga_id: str
    ultima_carga: AwareDatetime
    ultimo_pregao: date | None


class EstadoInvalido(ValueError):
    """`data/estado.json` existe mas não é um estado válido."""


def ler_estado(cfg: Config) -> Estado | None:
    """Estado gravado em `cfg.estado_path`; None se a base ainda não tem estado."""
    caminho = cfg.estado_path
    try:
        texto = caminho.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        return Estado.model_validate_json(texto)
    except ValidationError as erro:
        raise EstadoInvalido(f"{caminho}: estado.json inválido\n{erro}") from erro


def gravar_estado(cfg: Config, estado: Estado) -> Path:
    """Grava o estado de forma atômica (temporário + `os.replace`) e devolve o caminho."""
    return gravar_atomico(cfg.estado_path, estado.model_dump_json(indent=2) + "\n")


def estado_da_qualidade(
    carga_id: str, problemas: Iterable[Problema], *, ultimo_pregao: date | None, agora: datetime
) -> Estado:
    """O estado depois dos checks de uma carga: apta se nenhum problema é crítico."""
    return Estado(apta=not tem_critico(problemas), carga_id=carga_id, ultima_carga=agora, ultimo_pregao=ultimo_pregao)


def codigo_de_saida(estado: Estado) -> int:
    """0 se a base está apta, 2 se não (o erro, 1, é de quem não chegou a gerar o estado)."""
    return SAIDA_APTA if estado.apta else SAIDA_NAO_APTA
