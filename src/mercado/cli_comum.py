"""O que os grupos da linha de comando `mercado` compartilham (`mercado.cli` e `mercado.cli_analista`).

Não importa nenhum dos dois (`mercado.cli` importa `mercado.cli_analista`), para não criar ciclo.
"""

from __future__ import annotations

FORMATO_DATA = ["%Y-%m-%d"]
"""Formato das datas nas opções da linha de comando (AAAA-MM-DD)."""
