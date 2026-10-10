"""Banco de perguntas de referência (RF-22; techspec, "Modelos de Dados"): `avaliacao/perguntas.yaml`.

O banco fica **fora** de `knowledge/` para o respondedor da avaliação nunca ver as respostas esperadas. Formato:

    perguntas:
      - id: tributacao-01            # kebab-case, único
        area: tributacao             # uma das 12 áreas do núcleo (`schema.AreaNucleo`)
        pergunta: "..."              # conceitual: sem anos nem códigos de negociação
        resposta_esperada: "..."     # o que uma resposta correta precisa dizer (mesma restrição)
        aprovada_por_usuario: false  # o rascunho pode vir do Claude; só conta depois que o usuário aprova

`carregar_banco` valida o formato (`BancoInvalido`). `checar_banco` devolve `Problema`s (`mercado.problemas`):

- críticos (impedem a avaliação): `id-duplicado`; `ano-na-pergunta` e `ticker-na-pergunta`, com as mesmas regex
  da integridade do Vault (`integridade.ANO`, `integridade.TICKER`), na pergunta e na resposta esperada, aprovada
  ou não — as perguntas avaliam conhecimento conceitual e não citam desempenho de ativos (PRD, "Integridade dos
  Dados e da Avaliação");
- alertas (a avaliação roda, mas o banco ainda não cumpre o RF-22): `area-incompleta` (menos de `MIN_POR_AREA`
  perguntas aprovadas na área) e `banco-incompleto` (menos de `MIN_APROVADAS` aprovadas no total).
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import StringConstraints, ValidationError

from mercado.config import AVALIACAO_PADRAO
from mercado.problemas import Problema, Severidade
from mercado.vault.integridade import ANO, TICKER
from mercado.vault.schema import AREAS, AreaNucleo, Kebab, ModeloFechado

ARQUIVO_BANCO = AVALIACAO_PADRAO / "perguntas.yaml"
MIN_POR_AREA = 5
"""Perguntas aprovadas exigidas em cada uma das 12 áreas."""
MIN_APROVADAS = 60
"""Perguntas aprovadas exigidas no banco (RF-22)."""

Texto = Annotated[str, StringConstraints(pattern=r"\S")]


class BancoInvalido(ValueError):
    """`perguntas.yaml` ausente, ilegível ou fora do formato."""


class Pergunta(ModeloFechado):
    id: Kebab
    area: AreaNucleo
    pergunta: Texto
    resposta_esperada: Texto
    aprovada_por_usuario: bool


class Banco(ModeloFechado):
    perguntas: tuple[Pergunta, ...]


def carregar_banco(caminho: Path = ARQUIVO_BANCO) -> Banco:
    if not caminho.is_file():
        raise BancoInvalido(f"{caminho}: banco de perguntas não encontrado")
    try:
        bruto = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as erro:
        raise BancoInvalido(f"{caminho}: YAML ilegível: {erro}") from erro
    if not isinstance(bruto, dict):
        raise BancoInvalido(f"{caminho}: esperado um mapeamento com a lista `perguntas` no topo")
    try:
        return Banco.model_validate(bruto, strict=False)
    except ValidationError as erro:
        raise BancoInvalido(f"{caminho}: banco fora do formato\n{erro}") from erro


def aprovadas(banco: Banco) -> tuple[Pergunta, ...]:
    """As perguntas aprovadas pelo usuário, na ordem do arquivo (só elas são avaliadas e contam para a meta)."""
    return tuple(p for p in banco.perguntas if p.aprovada_por_usuario)


def _critico(check: str, onde: str, descricao: str, trecho: str | None = None) -> Problema:
    return Problema(Severidade.CRITICO, check, onde, descricao, trecho)


def checar_banco(banco: Banco) -> list[Problema]:
    problemas: list[Problema] = []
    repetidos = Counter(p.id for p in banco.perguntas)
    for id_, n in repetidos.items():
        if n > 1:
            problemas.append(_critico("id-duplicado", id_, f"id usado por {n} perguntas"))
    for p in banco.perguntas:
        for campo in ("pergunta", "resposta_esperada"):
            texto: str = getattr(p, campo)
            for check, regex, rotulo in (("ano-na-pergunta", ANO, "ano"), ("ticker-na-pergunta", TICKER, "ticker")):
                if achado := regex.search(texto):
                    problemas.append(
                        _critico(check, p.id, f"{rotulo} em `{campo}` (pergunta não é conceitual)", achado.group())
                    )
    contagem: Counter[str] = Counter(p.area for p in aprovadas(banco))
    for area in AREAS:
        if contagem[area] < MIN_POR_AREA:
            problemas.append(
                Problema(
                    Severidade.ALERTA,
                    "area-incompleta",
                    area,
                    f"{contagem[area]} de {MIN_POR_AREA} perguntas aprovadas na área",
                )
            )
    total = sum(contagem.values())
    if total < MIN_APROVADAS:
        problemas.append(
            Problema(Severidade.ALERTA, "banco-incompleto", "banco", f"{total} de {MIN_APROVADAS} perguntas aprovadas")
        )
    return problemas
