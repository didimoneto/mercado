"""A Decisão do analista (PRD RF-12 a RF-14): o modelo, o schema (camada 1) e os erros de validação.

`schemas/decisao.v1.json` é gerado de `Decisao` (`uv run python -m mercado.analista.decisao`); um teste confere que o
arquivo está em dia. Ele vai ao Claude Code com `--json-schema` e garante a **forma** (camada 1: campos, tipos, no
máximo `MAXIMO_NOVAS` operações novas, convicção de 1 a 5, prazo de pelo menos 1 pregão). `ler_decisao` repete essa
checagem em Python e traduz os erros do pydantic para mensagens em português (`ErroDecisao`).

A camada 2 (as regras de D contra a Conta e o mercado) e a porta de validação (`validar`) ficam em
`analista.regras`; a conversão em Ordens, em `analista.conversao`.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mercado.backtest.ordens import CONVICCOES, Instrumento, ReferenciaGatilho
from mercado.config import RAIZ_PROJETO

CONTRATO_DECISAO = 1
"""Versão do schema da Decisão (faz parte da Versão do analista)."""
ARQUIVO_SCHEMA_DECISAO = RAIZ_PROJETO / "schemas" / "decisao.v1.json"
MAXIMO_NOVAS = 3
"""Operações novas por Decisão (RF-12)."""
CASAS_PRECO = 2
"""Stop e alvo andam no tick de R$ 0,01 (o mesmo limite da Ordem v1)."""

AcaoRevisao = Literal["manter", "ajustar", "fechar"]
InstrumentoPermitido = Instrumento
"""Os instrumentos do contrato de Ordem v1 (CONTEXT.md); as Regras de risco da Versão podem restringir mais."""


class RevisaoPosicao(BaseModel):
    """A revisão de uma posição aberta: manter, ajustar stop/alvo ou fechar, sempre com justificativa."""

    model_config = ConfigDict(frozen=True, extra="forbid", title="RevisaoPosicao")

    id_posicao: str = Field(min_length=1, description="O id da posição como está em carteira.md.")
    acao: AcaoRevisao
    novo_stop: float | None = Field(
        default=None, gt=0, description="Só em `ajustar`: o novo stop (nulo mantém o atual). Até 2 casas."
    )
    novo_alvo: float | None = Field(
        default=None, gt=0, description="Só em `ajustar`: o novo alvo (nulo mantém o atual). Até 2 casas."
    )
    justificativa: str = Field(min_length=1)


class OperacaoNova(BaseModel):
    """Uma operação nova com Tese, stop, alvo e gatilho de invalidação."""

    model_config = ConfigDict(frozen=True, extra="forbid", title="OperacaoNova")

    instrumento: InstrumentoPermitido
    ativo: str = Field(min_length=1, description="A ação/ETF ou, em opções, o ativo-objeto.")
    series: tuple[str, ...] = Field(
        default=(),
        description="Séries de opção (vazio em ação; 1 em call, put, venda_coberta e put_coberta; 2 nas travas).",
    )
    stop: float = Field(gt=0, description="Até 2 casas, no preço de `referencia_gatilho`.")
    alvo: float = Field(gt=0, description="Até 2 casas, no preço de `referencia_gatilho`.")
    referencia_gatilho: ReferenciaGatilho = Field(
        description="`objeto`: stop e alvo no preço do ativo/objeto; `premio`: no prêmio da opção (só opções)."
    )
    conviccao: int = Field(ge=min(CONVICCOES), le=max(CONVICCOES))
    prazo_pregoes: int = Field(ge=1, description="Pregões até a saída por prazo.")
    tese: str = Field(min_length=1)
    invalidacao: str = Field(min_length=1, description="O que, se acontecer, mostra que a Tese estava errada.")


class Decisao(BaseModel):
    """A Decisão do analista numa Data de decisão (`schemas/decisao.v1.json`)."""

    model_config = ConfigDict(frozen=True, extra="forbid", title="Decisao")

    versao: Literal[1]
    cenario: str = Field(min_length=1, description="A leitura do cenário em D.")
    revisao: tuple[RevisaoPosicao, ...] = Field(description="Exatamente uma revisão por posição aberta.")
    novas: tuple[OperacaoNova, ...] = Field(max_length=MAXIMO_NOVAS, description="De 0 a 3 operações novas.")
    notas_vault: tuple[str, ...] = Field(default=(), description="As notas do Vault consultadas.")


# --- erros ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ErroDecisao:
    """Uma violação: onde (`novas[1].stop`, `revisao`) e o que está errado, em português, para o analista."""

    local: str
    mensagem: str

    def __str__(self) -> str:
        return f"{self.local}: {self.mensagem}"


class DecisaoInvalida(ValueError):
    """A Decisão viola o schema ou as regras; `erros` traz cada violação."""

    def __init__(self, erros: Sequence[ErroDecisao]):
        self.erros = tuple(erros)
        super().__init__("; ".join(str(e) for e in self.erros))


def lista_de_erros(erros: Iterable[ErroDecisao | str]) -> str:
    """Os erros, um por linha (`- local: mensagem`): a forma única de mostrá-los ao analista e no `decisao.md`."""
    return "\n".join(f"- {e}" for e in erros)


def _local(loc: Sequence[str | int]) -> str:
    texto = ""
    for parte in loc:
        texto += f"[{parte}]" if isinstance(parte, int) else (f".{parte}" if texto else str(parte))
    return texto or "decisao"


def _limite(valor: object) -> object:
    """Um limite do pydantic sem o `.0` dos floats inteiros (`gt=0` vira `0.0` no schema de float)."""
    return int(valor) if isinstance(valor, float) and valor.is_integer() else valor


def _mensagem_schema(item: Mapping[str, Any]) -> str:
    ctx = {chave: _limite(valor) for chave, valor in (item.get("ctx") or {}).items()}
    match item["type"]:
        case "missing":
            return "campo obrigatório ausente"
        case "extra_forbidden":
            return "campo que não existe na Decisão v1"
        case "too_long" if tuple(item["loc"]) == ("novas",):
            return f"no máximo {MAXIMO_NOVAS} operações novas por Decisão (vieram {ctx.get('actual_length')})"
        case "too_long":
            return f"no máximo {ctx.get('max_length')} itens (vieram {ctx.get('actual_length')})"
        case "greater_than_equal":
            return f"precisa ser maior ou igual a {ctx.get('ge')}"
        case "less_than_equal":
            return f"precisa ser menor ou igual a {ctx.get('le')}"
        case "greater_than":
            return f"precisa ser maior que {ctx.get('gt')}"
        case "string_too_short":
            return "texto vazio"
        case "literal_error" | "enum":
            return f"valor {item.get('input')!r} inválido; use {ctx.get('expected')}"
        case "int_type" | "int_parsing" | "int_from_float":
            return f"precisa ser um número inteiro (veio {item.get('input')!r})"
        case "float_type" | "float_parsing":
            return f"precisa ser um número (veio {item.get('input')!r})"
        case "json_invalid":
            return f"JSON inválido: {ctx.get('error')}"
        case "model_type" | "model_attributes_type" | "dict_type":
            return "precisa ser um objeto JSON"
    return str(item["msg"])


def erros_de_schema(erro: ValidationError) -> tuple[ErroDecisao, ...]:
    """Os erros do pydantic (camada 1) como `ErroDecisao`, um por campo."""
    return tuple(ErroDecisao(_local(i["loc"]), _mensagem_schema(i)) for i in erro.errors(include_url=False))


def ler_decisao(bruto: str | bytes | Mapping[str, Any] | Decisao) -> Decisao:
    """A Decisão de um JSON (texto) ou de um objeto já decodificado (`DecisaoInvalida` se fora do schema)."""
    if isinstance(bruto, Decisao):
        return bruto
    try:
        if isinstance(bruto, str | bytes):
            return Decisao.model_validate_json(bruto)
        return Decisao.model_validate(bruto)
    except ValidationError as erro:
        raise DecisaoInvalida(erros_de_schema(erro)) from erro


def em_reais(valor: float) -> Decimal:
    """Um preço da Decisão como `Decimal` exato (o texto do float); `ValueError` com mais de `CASAS_PRECO` casas."""
    try:
        exato = Decimal(str(valor))
    except InvalidOperation as erro:  # pragma: no cover - o schema já garante número finito
        raise ValueError(f"{valor!r} não é preço") from erro
    expoente = exato.as_tuple().exponent
    if not isinstance(expoente, int) or expoente < -CASAS_PRECO:  # expoente não inteiro: NaN ou infinito
        raise ValueError(f"{valor} tem mais de {CASAS_PRECO} casas decimais (o tick é R$ 0,01)")
    return exato


def decisao_json(dec: Decisao) -> str:
    """A Decisão como JSON indentado e estável (o `decisao.json` da Rodada)."""
    return json.dumps(dec.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":  # pragma: no cover - regenera o schema versionado
    from mercado.vault.esquema_json import gravar

    print(gravar(Decisao, ARQUIVO_SCHEMA_DECISAO))
