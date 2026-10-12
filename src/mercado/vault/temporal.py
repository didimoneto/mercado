"""Visibilidade de uma nota do Vault numa Data de decisão D (techspec, tabela "Visibilidade em D").

| Tipo | Visível em D se |
|---|---|
| conceito, setor, moc, fonte | aprovada |
| caso | aprovada e `data_conhecimento < D` (data sem hora vale a partir do pregão seguinte; ver abaixo) |
| regra | aprovada e `vigencia.inicio <= D` (o `fim` não esconde: regra revogada aparece com aviso na cópia) |
| licao | aprovada e `politica_licoes(nota, D)` (política do PRD `revisor`; padrão: oculta) |
| diario | nunca (nem no ao vivo; ADR 0014) |
| staging (`_lotes/`), `_modelos/` | nunca (com `raiz`, pelo caminho; sem `raiz`, quem chama usa o loader) |

Só notas aprovadas contam para o analista (RF-16, RF-18), inclusive Lições: a política de Lições decide entre
as aprovadas. Nota com frontmatter inválido fica oculta, porque não dá para saber se é aprovada nem quando
ficou conhecida.

**D é um pregão.** A regra do Caso é `liberado_em(data_conhecimento, None, cal) <= D` (`mercado.regras.liberacao`:
data sem hora libera no primeiro pregão seguinte). Quando D é pregão, isso equivale a `data_conhecimento < D`,
que não precisa de calendário (e vale para Casos anteriores ao primeiro pregão do COTAHIST, onde o calendário
não existe). Quem conhece o calendário confere que D é pregão uma vez: `materializar(..., calendario=cal)`, com `cal` de
`regras.calendario.calendario_da_base`.

**Pastas fora do Vault.** `carregar_vault` já deixa de fora staging, `_modelos/` e as demais pastas ignoradas.
Para uma nota avulsa, passe `raiz`: o caminho relativo a ela passa por `nota.no_vault` (a mesma regra do loader).

A reescrita do conteúdo visível (links, `fim` da regra, campos de curadoria) é do
`mercado.vault.materializar`.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path

from mercado.vault.nota import Nota, no_vault
from mercado.vault.schema import Caso, Diario, FrontmatterInvalido, Licao, ModeloNota, Regra, validar_nota

PoliticaLicoes = Callable[[Nota, date], bool]
"""Decide se uma Lição aprovada é visível em D. Definida pelo PRD `revisor` (ADR 0012)."""


def licoes_ocultas(nota: Nota, d: date) -> bool:
    """Política padrão enquanto o PRD `revisor` não define a sua: nenhuma Lição é visível."""
    return False


def modelo_visivel_em(
    nota: Nota,
    modelo: ModeloNota,
    d: date,
    politica_licoes: PoliticaLicoes = licoes_ocultas,
    *,
    casos: bool = True,
) -> bool:
    """`visivel_em` para uma nota cujo frontmatter já foi validado (`modelo = validar_nota(nota)`). `casos=False`
    esconde todo Caso (modo anonimizado do PRD `analista`, RF-07: um Caso identifica empresa e época)."""
    if isinstance(modelo, Diario) or modelo.status != "aprovada":
        return False
    if isinstance(modelo, Caso):
        return casos and modelo.data_conhecimento < d
    if isinstance(modelo, Regra):
        return modelo.vigencia.inicio <= d
    if isinstance(modelo, Licao):
        return politica_licoes(nota, d)
    return True


def visivel_em(
    nota: Nota, d: date, politica_licoes: PoliticaLicoes = licoes_ocultas, *, raiz: Path | None = None
) -> bool:
    """Se `nota` faz parte do Vault como visto em `d` (tabela no docstring do módulo).

    Com `raiz`, uma nota em staging, `_modelos/` ou outra pasta ignorada (relativa a `raiz`) fica oculta.
    """
    if raiz is not None and not no_vault(nota.caminho.relative_to(raiz), incluir_staging=False):
        return False
    try:
        modelo = validar_nota(nota)
    except FrontmatterInvalido:
        return False
    return modelo_visivel_em(nota, modelo, d, politica_licoes)
