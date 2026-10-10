"""Derivados da base: materializados (Universo e gregas, Tarefa 7.0) e consultas sob demanda usadas por
`BaseEm` (preço ajustado e indicadores fundamentalistas), que dependem de D e por isso não são gravados."""

from __future__ import annotations

from importlib.resources import files

from mercado.regras.ajuste import sql_fator_data_ex

_MARCADOR_FATOR = "{fator_data_ex}"


def sql_precos_ajustados() -> str:
    """O SQL de `precos_ajustados.sql` com o fator vindo de `mercado.regras.ajuste`.

    As listas de tipos entram como parâmetros (`$tipos_em_dinheiro`, `$tipos_de_razao`), passados por `BaseEm`.
    """
    sql = files(__package__).joinpath("precos_ajustados.sql").read_text(encoding="utf-8")
    if _MARCADOR_FATOR not in sql:
        raise ValueError(f"precos_ajustados.sql sem o marcador {_MARCADOR_FATOR}")
    return sql.replace(_MARCADOR_FATOR, sql_fator_data_ex("valor_dinheiro", "razao", "fechamento_data_com"))


def sql_indicadores() -> str:
    """O SQL de `indicadores.sql` (os parâmetros vêm de `mercado.regras.fundamentos.parametros_indicadores`)."""
    return files(__package__).joinpath("indicadores.sql").read_text(encoding="utf-8")
