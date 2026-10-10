"""Vault mínimo num repositório git temporário e notas sintéticas para os testes do Lote de curadoria.

O Vault tem o mapa raiz, os mapas de `derivativos`, `tributacao`, `casos` e `fontes` e uma nota aprovada
(`opcao`, linkada pelo mapa de derivativos), e passa na integridade. As notas geradas por `conceito` e `caso`
também passam (fonte, sem anos fora de `## Fontes`), salvo o que o teste acrescentar.
"""

from __future__ import annotations

from pathlib import Path

from fakes.repo_git import escrever, iniciar_repo

HOJE = "2026-10-10"

_MOC = """---
tipo: moc
area: {area}
tags: [mapa]
confianca: alta
status: aprovada
lote: estrutura-000
---
# {titulo}

Voltar ao [[00-mapa|mapa do Vault]].

## Notas

{itens}

## Áreas relacionadas

- [[00-mapa]]
"""

_RAIZ = """---
tipo: moc
area: geral
tags: [mapa]
confianca: alta
status: aprovada
lote: estrutura-000
---
# Mapa do Vault

- [[mapa-derivativos]]
- [[mapa-tributacao]]
- [[mapa-casos]]
- [[mapa-fontes]]
"""

VAZIO = "_Nenhuma nota aprovada ainda. Os Lotes de curadoria desta área acrescentam os links aqui._"


def conceito(
    titulo: str,
    *,
    area: str = "derivativos",
    links: tuple[str, ...] = ("mapa-derivativos",),
    status: str = "rascunho",
    lote: str = "derivativos-001",
    texto: str = "Explicação em palavras próprias.",
) -> str:
    itens = "\n".join(f"- [[{link}]]" for link in links)
    return f"""---
tipo: conceito
area: {area}
tags: [opcoes]
fontes:
  - url: https://www.b3.com.br/{titulo.lower()}
    consultado_em: {HOJE}
confianca: media
status: {status}  # rascunho | verificada | aprovada
lote: {lote}
---
# {titulo}

**Definição.** {titulo} é um conceito de teste.

## Explicação

{texto}

## Links

{itens}

## Fontes

- B3 — https://www.b3.com.br/{titulo.lower()} (consultado em {HOJE})
"""


def caso(titulo: str, *, data: str = "2020-03-12", lote: str = "derivativos-001", ensina: str = "opcao") -> str:
    return f"""---
tipo: caso
area: derivativos
tags: [crise]
fontes:
  - url: https://www.bcb.gov.br/{titulo.lower()}
    consultado_em: {HOJE}
confianca: media
status: rascunho
lote: {lote}
data_conhecimento: {data}
aliases: [episódio de teste de {titulo.lower()}]
---
# {titulo} em {data[:4]}

**O que aconteceu.** Um fato de teste, público em {data}.

## O que o caso ensina

- [[{ensina}]]

## Fontes

- BCB — https://www.bcb.gov.br/{titulo.lower()} (consultado em {HOJE})
"""


def montar_repo(tmp_path: Path) -> Path:
    """Cria o repositório `tmp_path/projeto` com o Vault mínimo commitado; devolve a raiz do Vault."""
    repo = tmp_path / "projeto"
    escrever(repo, "src/codigo.py", "x = 1\n")
    vault = repo / "knowledge"
    escrever(vault, "00-mapa.md", _RAIZ)
    escrever(
        vault,
        "derivativos/mapa-derivativos.md",
        _MOC.format(area="derivativos", titulo="Derivativos", itens="- [[opcao|Opção]]"),
    )
    escrever(vault, "tributacao/mapa-tributacao.md", _MOC.format(area="tributacao", titulo="Tributação", itens=VAZIO))
    escrever(
        vault, "casos/mapa-casos.md", _MOC.format(area="geral", titulo="Casos", itens="_Nenhuma nota aprovada ainda._")
    )
    escrever(vault, "fontes/mapa-fontes.md", _MOC.format(area="geral", titulo="Fontes", itens=VAZIO))
    escrever(vault, "derivativos/opcao.md", conceito("Opcao", status="aprovada", lote="derivativos-000"))
    escrever(vault, "_config/permitidos.yaml", "permitidos: []\n")
    iniciar_repo(repo)
    return vault


def verificacao(*notas: str, divergentes: tuple[str, ...] = (), rejeitar: tuple[str, ...] = ()) -> dict[str, object]:
    """JSON do verificador: cada nota com uma afirmação confirmada; as `divergentes` com uma divergente."""
    saida = []
    for nome in notas:
        afirmacoes = [
            {
                "texto": f"{nome} é um conceito",
                "fonte_url": f"https://www.b3.com.br/{nome}",
                "classificacao": "confirmada",
                "comentario": "ok",
            }
        ]
        recomendacao = "rejeitar" if nome in rejeitar else "aprovar"
        if nome in divergentes:
            afirmacoes.append(
                {
                    "texto": f"o prazo de {nome} é de três dias",
                    "fonte_url": f"https://www.b3.com.br/{nome}",
                    "classificacao": "divergente",
                    "comentario": "a fonte fala em dois dias",
                }
            )
            recomendacao = "corrigir"
        saida.append(
            {
                "nota": nome,
                "afirmacoes": afirmacoes,
                "trechos_copiados": [],
                "recomendacao": recomendacao,
                "comentario": f"comentário sobre {nome}",
            }
        )
    return {"notas": saida}
