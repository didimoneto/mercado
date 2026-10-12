"""Formatação determinística do Snapshot: números, datas, tabelas markdown, cabeçalho dos arquivos e contagem
aproximada de tokens.

Regras (mesmo D + mesma base + mesma Conta → mesmos bytes): ponto como separador decimal e nenhum separador de
milhar (o mesmo formato dos números que o analista devolve na Decisão), casas fixas por grandeza, `n/d` para valor
ausente (nulo, NaN ou infinito), `-0.00` vira `0.00`, datas sempre `aaaa-mm-dd`, nenhuma hora nem relógio do sistema.
`Decimal` é formatado por `quantize` (nunca `str`, que pode dar `1E+2`).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

AUSENTE = "n/d"
CARACTERES_POR_TOKEN = 3
"""Contagem aproximada e conservadora: markdown em português com tabelas de números fica perto de 3 caracteres por
token (4 subestima)."""
AVISO = (
    "> **Simulação.** Uso pessoal e educacional: as Decisões tomadas a partir deste Snapshot são simuladas e não "
    "constituem recomendação de investimento."
)

# Larguras máximas (caracteres) das células de texto livre nas tabelas.
CHARS_SETOR = 18
CHARS_ID = 24
CHARS_TIPO_EVENTO = 25
CHARS_CATEGORIA = 30
CHARS_TESE_RESUMO = 60
CHARS_ASSUNTO_RESUMO = 70
CHARS_ASSUNTO = 80


def tokens_aprox(texto: str) -> int:
    """Tokens aproximados de `texto` (para o orçamento de tamanho do Snapshot)."""
    return math.ceil(len(texto) / CARACTERES_POR_TOKEN)


def _valido(valor: float | Decimal | None) -> bool:
    if valor is None:
        return False
    if isinstance(valor, Decimal):
        return valor.is_finite()
    return math.isfinite(valor)


def num(valor: float | Decimal | int | None, casas: int = 2) -> str:
    """Número com `casas` decimais (ponto decimal, sem milhar)."""
    if isinstance(valor, int) and not isinstance(valor, bool):
        valor = Decimal(valor)
    if not _valido(valor):
        return AUSENTE
    assert valor is not None
    quantum = Decimal(1).scaleb(-casas)
    texto = f"{Decimal(str(valor)).quantize(quantum, rounding=ROUND_HALF_UP):f}"
    return texto[1:] if texto.startswith("-") and Decimal(texto) == 0 else texto


def pct(fracao: float | Decimal | None, casas: int = 1) -> str:
    """Fração como porcentagem (0.0123 → `1.2%`)."""
    if not _valido(fracao):
        return AUSENTE
    assert fracao is not None
    return f"{num(Decimal(str(fracao)) * 100, casas)}%"


def pct_sinal(fracao: float | Decimal | None, casas: int = 1) -> str:
    """Porcentagem com sinal explícito (`+1.2%`, `-0.4%`, `0.0%`)."""
    texto = pct(fracao, casas)
    if texto == AUSENTE or texto.startswith("-") or Decimal(texto[:-1]) == 0:
        return texto
    return "+" + texto


def milhoes(valor: float | Decimal | None, casas: int = 1) -> str:
    """Valor em R$ milhões (`1234567` → `1.2`)."""
    if not _valido(valor):
        return AUSENTE
    assert valor is not None
    return num(Decimal(str(valor)) / Decimal(1_000_000), casas)


def reais(valor: float | Decimal | None) -> str:
    """Valor em reais, ao centavo."""
    return num(valor, 2)


def data(valor: object) -> str:
    """Data `aaaa-mm-dd` (`n/d` se nula); qualquer outra coisa é erro de programação."""
    if valor is None:
        return AUSENTE
    if not isinstance(valor, date):
        raise TypeError(f"não é data: {valor!r}")
    return valor.isoformat()


def texto(valor: object, limite: int | None = None) -> str:
    """Texto numa célula de tabela: sem quebras nem `|`, cortado em `limite` caracteres (com `…`)."""
    if valor is None:
        return AUSENTE
    limpo = " ".join(str(valor).replace("|", "/").split())
    if not limpo:
        return AUSENTE
    if limite is not None and len(limpo) > limite:
        return limpo[: limite - 1].rstrip() + "…"
    return limpo


def tabela(cabecalho: Sequence[str], linhas: Sequence[Sequence[str]]) -> str:
    """Tabela markdown (sem linha em branco no fim)."""
    saida = ["| " + " | ".join(cabecalho) + " |", "|" + "|".join("---" for _ in cabecalho) + "|"]
    saida += ["| " + " | ".join(linha) + " |" for linha in linhas]
    return "\n".join(saida)


def quantas_cabem(linhas: Sequence[Sequence[str]], limite_chars: int) -> int:
    """Quantas das primeiras `linhas` de uma tabela cabem em `limite_chars` caracteres."""
    usado = 0
    for n, linha in enumerate(linhas):
        usado += sum(len(c) + 3 for c in linha) + 2
        if usado > limite_chars:
            return n
    return len(linhas)


def linha_de_aviso(omitidas: int, rotulo: str, colunas: int, *, feminino: bool = False) -> list[str]:
    """A linha final de uma tabela cortada pelo orçamento: quantos `rotulo` ficaram de fora."""
    participio = "omitidas" if feminino else "omitidos"
    return [f"… {omitidas} {rotulo} {participio} pelo orçamento de tamanho", *([""] * (colunas - 1))]


def tabela_cortada(cabecalho: Sequence[str], linhas: Sequence[Sequence[str]], limite_chars: int, rotulo: str) -> str:
    """Tabela com as primeiras `linhas` que cabem em `limite_chars` e, se alguma ficou de fora, uma linha final
    avisando quantas (o orçamento de tamanho manda; a ordem das linhas diz quais ficam)."""
    n = quantas_cabem(linhas, limite_chars)
    cabidas = list(linhas[:n])
    if n < len(linhas):
        cabidas.append(linha_de_aviso(len(linhas) - n, rotulo, len(cabecalho)))
    return tabela(cabecalho, cabidas)


def cabecalho(titulo: str, d: date | str) -> list[str]:
    """As primeiras linhas de todo arquivo do Snapshot: título, aviso de simulação e D (a data, ou o rótulo de D já
    escrito, como o `P0` do modo anonimizado)."""
    rotulo = d if isinstance(d, str) else data(d)
    return [f"# {titulo}", "", AVISO, "", f"Data de decisão (D): {rotulo}, no fechamento do pregão.", ""]


def documento(linhas: Sequence[str]) -> str:
    """As linhas de um arquivo como texto, terminado por exatamente uma quebra de linha."""
    return "\n".join(linhas).rstrip("\n") + "\n"
