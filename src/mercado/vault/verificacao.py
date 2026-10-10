"""Saída do verificador do Lote de curadoria e as pendências de uma nota.

`Verificacao` é a **fonte única** do contrato do verificador: `schemas/vault/verificacao.json` (passado ao Claude
Code com `--json-schema`) é gerado dela por `schema_json()` — regenere com
`uv run python -m mercado.vault.verificacao` depois de mudar um modelo (um teste confere que o arquivo está em dia).
O gerador põe as definições aninhadas em linha (sem `$defs`/`$ref`) e tira os `title` que o pydantic cria para cada
campo, para o schema ficar legível e não depender do suporte a referências do CLI.

`Pendencia` é uma pendência de uma nota do Lote (do verificador, da integridade simulada ou do destino), calculada
uma vez (`VerificacaoNota.pendencias`, `estado_lote.analisar`) e só formatada pelo prompt de correção e pelo
relatório (`Pendencia.linha`).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import ConfigDict, Field, model_validator

from mercado.config import SCHEMAS_VAULT
from mercado.problemas import Problema, linha_de_problema
from mercado.vault.nota import nome_de_nota
from mercado.vault.schema import ModeloFechado

ARQUIVO_SCHEMA = SCHEMAS_VAULT / "verificacao.json"


class Afirmacao(ModeloFechado):
    """Uma afirmação factual da nota conferida contra a fonte citada."""

    texto: str = Field(min_length=1, description="A afirmação, como está na nota (ou resumida).")
    fonte_url: str = Field(
        description="URL citada na nota usada para conferir; vazio se a nota não cita fonte para a afirmação."
    )
    classificacao: Literal["confirmada", "divergente", "sem_fonte"]
    comentario: str = Field(description="O que a fonte diz (paráfrase curta) ou por que não foi possível conferir.")


class VerificacaoNota(ModeloFechado):
    """A verificação de uma nota do Lote."""

    nota: str = Field(
        min_length=1, description="Nome da nota verificada: o nome do arquivo sem .md (ex.: delta-de-opcao)."
    )
    afirmacoes: tuple[Afirmacao, ...] = Field(
        description=(
            "Cada afirmação factual da nota (números, regras, prazos, alíquotas, definições com detalhe verificável)."
        )
    )
    trechos_copiados: tuple[str, ...] = Field(
        description="Trechos longos da nota idênticos (ou quase) ao texto da fonte; vazio se não houver."
    )
    recomendacao: Literal["aprovar", "corrigir", "rejeitar"]
    comentario: str = Field(description="Resumo para o usuário: o que corrigir, o que conferir ou por que rejeitar.")

    @property
    def nome(self) -> str:
        """`nota` normalizado como `Nota.nome` (NFC, sem pasta nem `.md`)."""
        return nome_de_nota(self.nota)

    def pendencias(self) -> tuple[Pendencia, ...]:
        """Pendências apontadas pelo verificador: recomendação ≠ aprovar, afirmação não confirmada, trecho copiado."""
        saida: list[Pendencia] = []
        if self.recomendacao != "aprovar":
            saida.append(Pendencia(tipo="recomendacao", texto=self.recomendacao, comentario=self.comentario))
        saida += [
            Pendencia(tipo=a.classificacao, texto=a.texto, fonte_url=a.fonte_url, comentario=a.comentario)
            for a in self.afirmacoes
            if a.classificacao != "confirmada"
        ]
        saida += [Pendencia(tipo="trecho_copiado", texto=t) for t in self.trechos_copiados]
        return tuple(saida)

    @property
    def pendente(self) -> bool:
        return bool(self.pendencias())


class Verificacao(ModeloFechado):
    """Saída do verificador; `schemas/vault/verificacao.json` é gerado deste modelo (`schema_json`)."""

    model_config = ConfigDict(
        title="Verificação de um Lote de curadoria",
        json_schema_extra={
            "description": (
                "Saída do verificador (prompts/vault/verificador.md): por nota do Lote, cada afirmação factual "
                "conferida contra a fonte citada e uma recomendação."
            )
        },
    )

    notas: tuple[VerificacaoNota, ...]

    def por_nome(self) -> dict[str, VerificacaoNota]:
        return {v.nome: v for v in self.notas}


# --- pendências ------------------------------------------------------------------------------------------------

TipoPendencia = Literal[
    "nao_verificada", "recomendacao", "divergente", "sem_fonte", "trecho_copiado", "integridade", "destino"
]
_ROTULO: dict[TipoPendencia, str] = {
    "nao_verificada": "não verificada",
    "recomendacao": "recomendação do verificador",
    "divergente": "divergente",
    "sem_fonte": "sem fonte",
    "trecho_copiado": "trecho copiado",
    "integridade": "integridade",
    "destino": "destino",
}


class Pendencia(ModeloFechado):
    """Uma pendência de uma nota do Lote. `problema` é obrigatório em `integridade` e proibido nos outros tipos
    (formatado por `linha_de_problema`, o mesmo formato da seção de integridade do relatório)."""

    tipo: TipoPendencia
    texto: str
    fonte_url: str = ""
    comentario: str = ""
    problema: Problema | None = None

    @model_validator(mode="after")
    def _problema_so_na_integridade(self) -> Self:
        if (self.tipo == "integridade") != (self.problema is not None):
            raise ValueError("`problema` é obrigatório nas pendências de integridade e proibido nos outros tipos")
        return self

    @classmethod
    def de_problema(cls, problema: Problema) -> Pendencia:
        return cls(tipo="integridade", texto=problema.descricao, problema=problema)

    def linha(self) -> str:
        """A pendência numa linha de Markdown (sem o marcador de item), igual no prompt de correção e no relatório."""
        rotulo = f"**{_ROTULO[self.tipo]}**"
        match self.tipo:
            case "divergente" | "sem_fonte":
                fonte = f"<{self.fonte_url}>" if self.fonte_url else "sem URL"
                return f"{rotulo}: “{self.texto}” — {fonte} — {self.comentario}"
            case "trecho_copiado":
                return f"{rotulo}: “{self.texto}”"
            case "integridade":
                assert self.problema is not None  # garantido por `_problema_so_na_integridade`
                return f"{rotulo}: {linha_de_problema(self.problema)}"
            case "recomendacao":
                return f"{rotulo}: {self.texto}" + (f" — {self.comentario}" if self.comentario else "")
            case _:
                return f"{rotulo}: {self.texto}"


# --- schema ----------------------------------------------------------------------------------------------------


def _sem_titulos(no: Any) -> Any:
    """Tira os `title` que o pydantic põe em cada campo e modelo aninhado (o de cima é recolocado por `schema_json`)."""
    if isinstance(no, dict):
        saida = {}
        for chave, valor in no.items():
            if chave == "title":
                continue
            if chave == "properties":
                saida[chave] = {campo: _sem_titulos(sub) for campo, sub in valor.items()}
            else:
                saida[chave] = _sem_titulos(valor)
        return saida
    if isinstance(no, list):
        return [_sem_titulos(item) for item in no]
    return no


def _em_linha(no: Any, definicoes: dict[str, Any]) -> Any:
    if isinstance(no, dict):
        if "$ref" in no:
            nome = no["$ref"].removeprefix("#/$defs/")
            resto = {chave: valor for chave, valor in no.items() if chave != "$ref"}
            return {**_em_linha(copy.deepcopy(definicoes[nome]), definicoes), **resto}
        return {chave: _em_linha(valor, definicoes) for chave, valor in no.items()}
    if isinstance(no, list):
        return [_em_linha(item, definicoes) for item in no]
    return no


def schema_json() -> dict[str, Any]:
    """JSON Schema de `Verificacao` com as definições em linha (o conteúdo de `schemas/vault/verificacao.json`)."""
    bruto = Verificacao.model_json_schema()
    definicoes = bruto.pop("$defs", {})
    titulo = bruto["title"]
    schema: dict[str, Any] = _sem_titulos(_em_linha(bruto, definicoes))
    return {"title": titulo, **schema}


def gravar_schema(caminho: Path = ARQUIVO_SCHEMA) -> Path:
    caminho.write_text(json.dumps(schema_json(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return caminho


if __name__ == "__main__":
    print(gravar_schema())
