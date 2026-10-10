"""Serviços JSON não documentados da B3 (`sistemaswebb3-listados.b3.com.br`): URL e valores pt-BR.

Os parâmetros vão no último segmento da URL, como JSON compacto em base64 (docs/fontes-de-dados.md). O
base64 pode ter `/`, então o nome do bruto no armazém sempre é explícito (nunca o último segmento).
Números vêm em pt-BR (`"126.601,55"`, `"0,47156696000"`) e datas como `dd/mm/aaaa`, com `31/12/9999`
no lugar de "sem data".
"""

from __future__ import annotations

import base64
import json
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

HOST = "https://sistemaswebb3-listados.b3.com.br"

_NUMERO_BR = re.compile(r"^-?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?$")
_SEM_DATA = "31/12/9999"


class ErroFormatoB3(ValueError):
    """Resposta da B3 fora do formato esperado (o bruto fica no armazém para análise)."""


def url_b3(servico: str, parametros: dict[str, Any]) -> str:
    """`HOST/<servico>/<base64 do JSON compacto>` (a ordem das chaves faz parte da URL)."""
    codificado = base64.b64encode(json.dumps(parametros, separators=(",", ":")).encode()).decode()
    return f"{HOST}/{servico}/{codificado}"


def parametros_b3(url: str) -> tuple[str, dict[str, Any]]:
    """O inverso de `url_b3`: (serviço, parâmetros)."""
    if not url.startswith(HOST + "/"):
        raise ValueError(f"não é uma URL dos serviços da B3: {url}")
    servico, codificado = url.removeprefix(HOST + "/").rsplit("/", 1)
    parametros = json.loads(base64.b64decode(codificado))
    if not isinstance(parametros, dict):
        raise ValueError(f"parâmetros da URL não são um objeto: {url}")
    return servico, parametros


def numero_br(texto: str | None) -> Decimal | None:
    """`"126.601,55"` -> `Decimal("126601.55")`; vazio ou None -> None; outro formato -> `ErroFormatoB3`."""
    if texto is None or not texto.strip():
        return None
    limpo = texto.strip()
    if not _NUMERO_BR.fullmatch(limpo):
        raise ErroFormatoB3(f"número fora do formato pt-BR: {texto!r}")
    return Decimal(limpo.replace(".", "").replace(",", "."))


def data_br(texto: str | None) -> date | None:
    """`"25/04/2024"` -> `date(2024, 4, 25)`; vazio, None ou `31/12/9999` -> None; outro formato -> erro."""
    if texto is None or not texto.strip() or texto.strip() == _SEM_DATA:
        return None
    try:
        return datetime.strptime(texto.strip(), "%d/%m/%Y").date()
    except ValueError as erro:
        raise ErroFormatoB3(f"data fora do formato dd/mm/aaaa: {texto!r}") from erro


def ler_json(conteudo: bytes, onde: str) -> Any:
    """JSON da resposta; corpo vazio vira None (a B3 responde 200 sem corpo a emissor desconhecido)."""
    if not conteudo.strip():
        return None
    try:
        return json.loads(conteudo)
    except (json.JSONDecodeError, UnicodeDecodeError) as erro:
        raise ErroFormatoB3(f"{onde}: resposta não é JSON: {erro}") from erro
