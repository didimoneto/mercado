"""Contrato de Ordem v1 (PRD RF-01 a RF-03): o único formato que o motor aceita, do analista (via PRD 4) e das
Estratégias de referência.

`schemas/ordem.v1.json` é gerado do modelo `Ordem` (`uv run python -m mercado.backtest.ordens`); um teste confere
que o arquivo está em dia. As Ordens de uma Rodada vêm de um JSONL (uma Ordem por linha). Uma linha inválida
(JSON quebrado, campo fora do contrato, instrumento não permitido, stop incoerente com o alvo) vira uma
`OrdemInvalida` com o número da linha e o motivo, e a leitura segue: uma Ordem ruim nunca interrompe a Rodada
(RF-02). As checagens que dependem do mercado em D (Universo, preço, Regras de risco) ficam em `risco`.

Stop e alvo são `Decimal` (dinheiro, Etapa 4b) com no máximo 2 casas (o tick de R$ 0,01 da B3). O número JSON
passa por float binário na leitura (pydantic); a conversão float → texto → `Decimal` é exata para preços de até ~15
dígitos significativos (todo preço real da B3: um absurdo como 100000000000000.07 viraria ...06); um preço com mais
de 2 casas é recusado em vez de arredondado. No JSONL eles são gravados como número.

Em `ajustar`, stop, alvo e prazo nulos **mantêm** o gatilho atual da posição (ver `risco`).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Final, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from mercado.config import RAIZ_PROJETO

CONTRATO_ORDEM = 1
"""Versão do contrato que este motor aceita; a Rodada registra qual usou (RF-03)."""
ARQUIVO_SCHEMA_ORDEM = RAIZ_PROJETO / "schemas" / "ordem.v1.json"

AcaoOrdem = Literal["abrir", "fechar", "ajustar"]
Instrumento = Literal["acao", "call", "put", "trava_alta", "trava_baixa", "venda_coberta", "put_coberta"]
"""Instrumentos permitidos (CONTEXT.md). Venda a descoberto e opção vendida descoberta não existem no contrato."""
INSTRUMENTOS: tuple[Instrumento, ...] = get_args(Instrumento)
INSTRUMENTO_ACAO: Final[Instrumento] = "acao"
"""O instrumento de ação (o resto são estruturas de opções); `backtest.trades` o usa no trade de uma ação."""
ReferenciaGatilho = Literal["objeto", "premio"]
CONVICCOES = range(1, 6)
"""Faixa da convicção (1 a 5): a única fonte da Ordem, da `Posicao` e do fator de risco em `CfgRisco`."""
Conviccao = Annotated[int, Field(ge=CONVICCOES.start, le=CONVICCOES.stop - 1)]


@dataclass(frozen=True)
class Gatilhos:
    """Stop, alvo e prazo de uma posição (os da Ordem que a abriu ou do último `ajustar` aceito)."""

    stop: Decimal | None = None
    alvo: Decimal | None = None
    prazo_pregoes: int | None = None
    referencia_gatilho: ReferenciaGatilho = "objeto"


PERNAS_NA_ABERTURA: dict[Instrumento, int] = {
    "acao": 0,
    "call": 1,
    "put": 1,
    "venda_coberta": 1,
    "put_coberta": 1,
    "trava_alta": 2,
    "trava_baixa": 2,
}
"""Séries de opção (pernas) que uma Ordem `abrir` de cada instrumento traz."""


def ganha_com_alta(instrumento: Instrumento, referencia: ReferenciaGatilho, *, credito: bool = False) -> bool:
    """Se a posição ganha quando o preço de referência do gatilho sobe (aí o stop fica abaixo do alvo).

    Pelo objeto: ação, call, trava de alta, venda coberta e put vendida coberta ganham com a alta; put e trava de
    baixa, com a queda. Pelo prêmio: as opções compradas e a trava de débito (o prêmio líquido, compradas − vendidas)
    ganham com a alta; a venda coberta, a put coberta (o prêmio da opção vendida) e a trava de crédito (`credito`:
    alta com puts, baixa com calls; a referência é o custo de recompra, vendidas − compradas) ganham com a queda.
    Numa trava pelo prêmio o sentido depende do tipo das séries, que só o risco conhece
    (`estruturas.alta_do_gatilho`)."""
    if referencia == "objeto":
        return instrumento not in ("put", "trava_baixa")
    if instrumento in ("trava_alta", "trava_baixa"):
        return not credito
    return instrumento not in ("venda_coberta", "put_coberta")


class Ordem(BaseModel):
    """Uma Ordem do contrato v1 (techspec, "Interfaces Principais")."""

    model_config = ConfigDict(frozen=True, extra="forbid", title="Ordem")

    versao: Literal[1]
    data_decisao: date
    id_tese: str = Field(min_length=1)
    tese: str = Field(min_length=1)
    acao: AcaoOrdem
    instrumento: Instrumento
    ativo: str = Field(pattern=r"^[A-Z0-9]{4,12}$")
    series: tuple[str, ...] = ()
    stop: Decimal | None = Field(
        gt=0, decimal_places=2, description="Até 2 casas (tick de R$ 0,01). Em `ajustar`, nulo mantém o stop atual."
    )
    alvo: Decimal | None = Field(
        gt=0, decimal_places=2, description="Até 2 casas (tick de R$ 0,01). Em `ajustar`, nulo mantém o alvo atual."
    )
    referencia_gatilho: ReferenciaGatilho = "objeto"
    conviccao: Conviccao
    prazo_pregoes: int | None = Field(ge=1, description="Em `ajustar`, nulo mantém o prazo atual da posição.")

    @property
    def gatilhos(self) -> Gatilhos:
        """Os gatilhos da Ordem como vêm (em `ajustar`, os nulos ainda não foram resolvidos contra a posição)."""
        return Gatilhos(self.stop, self.alvo, self.prazo_pregoes, self.referencia_gatilho)

    @model_validator(mode="after")
    def _coerente(self) -> Ordem:
        pernas = PERNAS_NA_ABERTURA[self.instrumento]
        if self.instrumento == "acao" and self.series:
            raise ValueError("Ordem de ação não leva séries de opção")
        if self.acao == "abrir" and len(self.series) != pernas:
            raise ValueError(f"abrir {self.instrumento} exige {pernas} série(s) de opção, veio {len(self.series)}")
        if len(set(self.series)) != len(self.series):
            raise ValueError("séries repetidas")
        if self.instrumento == "acao" and self.referencia_gatilho == "premio":
            raise ValueError("gatilho pelo prêmio só vale para opções")
        # Trava pelo prêmio: débito ou crédito depende do tipo das séries, que a Ordem não traz; o risco confere o
        # sentido contra a referência de D (`risco.gatilhos_fora_da_referencia`).
        trava_pelo_premio = self.instrumento in ("trava_alta", "trava_baixa") and self.referencia_gatilho == "premio"
        if self.stop is not None and self.alvo is not None and not trava_pelo_premio:
            alta = ganha_com_alta(self.instrumento, self.referencia_gatilho)
            if alta and self.stop >= self.alvo:
                raise ValueError(f"stop incoerente: {self.stop} precisa ficar abaixo do alvo {self.alvo}")
            if not alta and self.stop <= self.alvo:
                raise ValueError(f"stop incoerente: {self.stop} precisa ficar acima do alvo {self.alvo}")
        return self


@dataclass(frozen=True)
class OrdemInvalida:
    """Linha do JSONL recusada antes de chegar ao motor (formato ou contrato)."""

    linha: int
    motivo: str
    texto: str


@dataclass(frozen=True)
class LeituraOrdens:
    ordens: tuple[Ordem, ...]
    invalidas: tuple[OrdemInvalida, ...]


def motivo_de_validacao(erro: ValidationError) -> str:
    """Os erros do pydantic numa linha legível (`campo: mensagem; ...`)."""
    partes = []
    for item in erro.errors(include_url=False):
        campo = ".".join(str(p) for p in item["loc"]) or "ordem"
        partes.append(f"{campo}: {item['msg']}")
    return "; ".join(partes)


def ler_ordem(texto: str) -> Ordem:
    """Uma Ordem a partir de uma linha JSON (`ValidationError` se fora do contrato)."""
    return Ordem.model_validate_json(texto)


def ler_ordens(caminho: Path) -> LeituraOrdens:
    """Ordens válidas e linhas recusadas (com o motivo) de um JSONL; linhas em branco são ignoradas."""
    return ler_ordens_de_texto(caminho.read_text(encoding="utf-8"))


def ler_ordens_de_texto(texto: str) -> LeituraOrdens:
    """`ler_ordens` do conteúdo de um JSONL."""
    ordens: list[Ordem] = []
    invalidas: list[OrdemInvalida] = []
    for numero, linha in enumerate(texto.splitlines(), start=1):
        if not linha.strip():
            continue
        try:
            ordens.append(ler_ordem(linha))
        except ValidationError as erro:
            invalidas.append(OrdemInvalida(numero, motivo_de_validacao(erro), linha))
    return LeituraOrdens(tuple(ordens), tuple(invalidas))


def linha_jsonl(ordem: Ordem) -> str:
    """A Ordem como uma linha JSON (chaves na ordem do modelo; stop e alvo, com até 2 casas, como número)."""
    dados = ordem.model_dump(mode="json")
    for campo in ("stop", "alvo"):
        if dados[campo] is not None:
            dados[campo] = json.loads(dados[campo]) if isinstance(dados[campo], str) else dados[campo]
    return json.dumps(dados, ensure_ascii=False)


def escrever_ordens(caminho: Path, ordens: Iterable[Ordem]) -> Path:
    """Grava as Ordens num JSONL (UTF-8, uma por linha, com quebra de linha no fim)."""
    caminho.write_text("".join(linha_jsonl(o) + "\n" for o in ordens), encoding="utf-8")
    return caminho


if __name__ == "__main__":  # pragma: no cover - regenera o schema versionado
    from mercado.vault.esquema_json import gravar

    print(gravar(Ordem, ARQUIVO_SCHEMA_ORDEM))
