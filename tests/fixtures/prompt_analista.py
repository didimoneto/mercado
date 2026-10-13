"""Prompt mínimo no contrato das seções marcadas (`analista.prompt.ler_secoes`), para Versões que vão ser
congeladas nos testes (`congelar_versao` recusa prompt fora do contrato)."""

from __future__ import annotations


def prompt_secionado(texto: str = "Você é o analista de teste.") -> str:
    """Um preâmbulo e uma seção `papel` com `texto`."""
    return f"# Analista de teste\n\n<!-- secao: papel -->\n## Papel\n\n{texto}\n"
