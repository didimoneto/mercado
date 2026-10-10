"""Modelos da avaliação do Vault (`mercado.vault.avaliacao`): saídas dos agentes (fonte dos schemas
`schemas/vault/{resposta,julgamento}.json`), itens avaliados e o resultado gravado em
`avaliacao/resultados/<rótulo>.json`. O relatório e a amostra ficam em `relatorio_avaliacao`; a calibração, em
`calibracao`.

Um item é `ItemJulgado` (o juiz, ou a regra do "não encontrado no Vault", deu um veredito) ou `ItemFalhou` (uma
chamada falhou depois do retry do executor, ou a saída veio fora do schema; guarda a resposta se só o juiz falhou).
**coberta** = o juiz achou nota relevante entre as citadas **e** ao menos uma nota citada existe na cópia;
**acerto** = coberta e correta (resposta correta sem nota do Vault que a sustente veio da memória do modelo, não do
Vault). Item que falhou não é coberto nem acerto.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from mercado.vault.schema import AreaNucleo, ModeloFechado

NAO_ENCONTRADO = "não encontrado no Vault"
META_ACERTO = 0.9
"""Meta do PRD: ≥ 90% das perguntas respondidas corretamente consultando só o Vault."""
PASTA_RESULTADOS = "resultados"


# --- saídas dos agentes (fonte dos schemas) --------------------------------------------------------------------


class Resposta(ModeloFechado):
    """Saída do respondedor; `schemas/vault/resposta.json` é gerado deste modelo."""

    model_config = ConfigDict(
        title="Resposta do respondedor",
        json_schema_extra={
            "description": (
                "Resposta a uma pergunta do Banco de perguntas consultando só as notas do Vault no diretório atual "
                "(prompts/vault/respondedor.md)."
            )
        },
    )

    resposta: str = Field(
        description=f'A resposta, em português, só com o que as notas dizem; "{NAO_ENCONTRADO}" se elas não trazem.'
    )
    encontrado: bool = Field(description="true se as notas do Vault trazem a resposta; false se não trazem.")
    notas_usadas: tuple[str, ...] = Field(
        description="Nome (arquivo sem .md) de cada nota usada na resposta; vazio se nada foi encontrado."
    )


class Julgamento(ModeloFechado):
    """Saída do juiz; `schemas/vault/julgamento.json` é gerado deste modelo."""

    model_config = ConfigDict(
        title="Julgamento do juiz",
        json_schema_extra={
            "description": (
                "Comparação da resposta do respondedor com a resposta esperada do Banco de perguntas "
                "(prompts/vault/juiz.md)."
            )
        },
    )

    correta: bool = Field(
        description="true se a resposta diz o essencial da resposta esperada sem afirmação errada relevante."
    )
    nota_relevante: bool = Field(
        description="true se ao menos uma nota citada trata do assunto e sustenta o essencial da resposta esperada."
    )
    justificativa: str = Field(description="Uma ou duas frases: o que bate, o que falta ou o que está errado.")
    lacuna: str = Field(
        description=(
            "Tópico de nota que falta no Vault para responder bem (sugestão para um próximo Lote); vazio se nada falta."
        )
    )


# --- itens -----------------------------------------------------------------------------------------------------


class _ItemBase(ModeloFechado):
    id: str
    area: AreaNucleo
    pergunta: str
    resposta_esperada: str
    notas_citadas: tuple[str, ...]
    """Notas de `resposta.notas_usadas` que existem na cópia (nome normalizado, sem repetição)."""
    notas_inexistentes: tuple[str, ...]
    permissoes_negadas: tuple[str, ...]

    @property
    def coberta(self) -> bool:
        return False

    @property
    def acerto(self) -> bool:
        return False


class ItemFalhou(_ItemBase):
    """Pergunta que não pôde ser julgada: `erro` diz qual chamada falhou; `resposta` existe se só o juiz falhou."""

    situacao: Literal["falhou"] = "falhou"
    erro: str
    resposta: Resposta | None


class ItemJulgado(_ItemBase):
    """Pergunta julgada pelo juiz ou, quando a resposta é "não encontrado no Vault", pela regra."""

    situacao: Literal["ok"] = "ok"
    resposta: Resposta
    julgamento: Julgamento
    julgado_por: Literal["juiz", "regra"]

    @property
    def coberta(self) -> bool:
        return self.julgamento.nota_relevante and bool(self.notas_citadas)

    @property
    def acerto(self) -> bool:
        return self.coberta and self.julgamento.correta


Item = Annotated[ItemFalhou | ItemJulgado, Field(discriminator="situacao")]


# --- resultado -------------------------------------------------------------------------------------------------


class ResumoArea(ModeloFechado):
    area: str
    perguntas: int
    falhas: int
    cobertas: int
    acertos: int

    @property
    def avaliadas(self) -> int:
        return self.perguntas - self.falhas

    @property
    def cobertura(self) -> float | None:
        return self.cobertas / self.avaliadas if self.avaliadas else None

    @property
    def acerto(self) -> float | None:
        return self.acertos / self.avaliadas if self.avaliadas else None


class OrigemCopia(ModeloFechado):
    caminho: str
    hash: str
    """Hash do conteúdo da cópia (`.origem.json`)."""
    commit: str | None
    """Árvore de `knowledge/` no `HEAD` quando a avaliação rodou (`git rev-parse HEAD:knowledge`); None fora do git."""
    alterado: bool | None
    """O Vault tinha mudanças não commitadas (fora do staging) quando a avaliação rodou."""


class ResultadoAvaliacao(ModeloFechado):
    rotulo: str
    d: date
    modelo: str | None
    copia: OrigemCopia
    prompts: dict[str, str]
    """sha256 dos prompts de sistema do respondedor e do juiz."""
    banco_sha256: str
    filtro_areas: tuple[str, ...]
    """Áreas pedidas (`--area`); vazio = todas."""
    alertas_banco: tuple[str, ...]
    itens: tuple[Item, ...]
    areas: tuple[ResumoArea, ...]
    total: ResumoArea
    amostra: tuple[str, ...]
    """Ids da amostra para o usuário calibrar o juiz (`amostra-<rótulo>.md`)."""
