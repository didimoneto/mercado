"""Formatação pt-BR dos números da qualidade, usada pelos checks (texto dos `Problema`s) e pelo relatório."""

from __future__ import annotations


def numero(valor: int) -> str:
    """Inteiro com separador de milhar pt-BR (1.234.567)."""
    return f"{valor:,}".replace(",", ".")


def percentual(fracao: float, casas: int = 1) -> str:
    return f"{fracao * 100:.{casas}f}%".replace(".", ",")


def tamanho(nbytes: int) -> str:
    """Bytes em B, KB, MB ou GB (base 1000), com vírgula decimal."""
    for unidade, escala in (("GB", 10**9), ("MB", 10**6), ("KB", 10**3)):
        if nbytes >= escala:
            return f"{nbytes / escala:.1f} {unidade}".replace(".", ",")
    return f"{nbytes} B"


def segundos(valor: float) -> str:
    return f"{valor:.2f} s".replace(".", ",")
