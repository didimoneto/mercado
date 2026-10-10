"""Problemas encontrados por verificações automáticas e o relatório deles (texto e markdown).

Estrutura compartilhada entre a integridade do Vault (`mercado.vault.integridade`, PRD `memoria-vault`) e os
checks de qualidade da base (`mercado.qualidade`, PRD `dados-b3`, Tarefa 8.0). Cada check devolve
`Problema`s; quem chama decide o efeito (ex.: um problema crítico deixa a base não apta ou impede aprovar um
Lote de curadoria e congelar uma Versão).

- `severidade`: crítico (bloqueia), alerta (conferir) ou informativo.
- `check`: identificador curto e estável do check que achou o problema (ex.: `link-quebrado`).
- `onde`: o que tem o problema — o caminho da nota no Vault, ou `fonte/tabela` na base de dados.
- `descricao`: o problema em uma frase.
- `trecho`: o trecho exato (linha da nota, link, exemplos de linhas da tabela), quando houver.
- `contagem`: quantas ocorrências o problema resume (linhas, pregões, séries), quando o check conta; os checks de
  qualidade da base põem os exemplos no `trecho`.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum


class Severidade(StrEnum):
    CRITICO = "critico"
    ALERTA = "alerta"
    INFORMATIVO = "informativo"


@dataclass(frozen=True)
class Problema:
    severidade: Severidade
    check: str
    onde: str
    descricao: str
    trecho: str | None = None
    contagem: int | None = None


def tem_critico(problemas: Iterable[Problema]) -> bool:
    return any(p.severidade is Severidade.CRITICO for p in problemas)


def _resumo(problemas: Sequence[Problema]) -> str:
    if not problemas:
        return "nenhum problema"
    contagem = Counter(p.severidade for p in problemas)
    partes = ", ".join(f"{contagem[s]} {s}" for s in Severidade if contagem[s])
    return f"{len(problemas)} problema{'s' if len(problemas) > 1 else ''}: {partes}"


def formatar_texto(problemas: Sequence[Problema]) -> str:
    """Relatório para o terminal: uma linha por problema (`onde: [severidade] check: descrição`) e o trecho."""
    linhas: list[str] = []
    for p in problemas:
        linhas.append(f"{p.onde}: [{p.severidade}] {p.check}: {p.descricao}")
        if p.trecho:
            linhas.append(f"    {p.trecho}")
    linhas.append(_resumo(problemas))
    return "\n".join(linhas) + "\n"


def _codigo_inline(texto: str) -> str:
    """`texto` como código inline do markdown, com crases suficientes para conter as crases do próprio texto."""
    maior = max((len(m) for m in re.findall(r"`+", texto)), default=0)
    cerca = "`" * (maior + 1)
    if maior:
        return f"{cerca} {texto} {cerca}"
    return f"{cerca}{texto}{cerca}"


def linha_de_problema(problema: Problema) -> str:
    """Um problema numa linha de markdown, sem o marcador de item e sem a severidade (`check` em `onde`:
    descrição — trecho); a mesma no prompt de correção e no relatório do Lote de curadoria."""
    trecho = f" — {_codigo_inline(problema.trecho)}" if problema.trecho else ""
    contagem = f" ({problema.contagem})" if problema.contagem is not None else ""
    onde = f"{_codigo_inline(problema.check)} em {_codigo_inline(problema.onde)}"
    return f"{onde}: {problema.descricao}{contagem}{trecho}"


def formatar_markdown(problemas: Sequence[Problema], *, titulo: str) -> str:
    """Relatório markdown (legível no Obsidian): resumo e problemas agrupados por `onde`, na ordem recebida."""
    linhas = [f"# {titulo}", "", _resumo(problemas)]
    grupos: dict[str, list[Problema]] = {}
    for p in problemas:
        grupos.setdefault(p.onde, []).append(p)
    for onde, do_grupo in grupos.items():
        linhas += ["", f"## {_codigo_inline(onde)}", ""]
        for p in do_grupo:
            linhas.append(f"- **{p.severidade}** · {p.check} — {p.descricao}")
            if p.trecho:
                linhas.append(f"  - trecho: {_codigo_inline(p.trecho)}")
    return "\n".join(linhas) + "\n"
