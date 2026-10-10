"""JSON Schemas das saídas estruturadas dos agentes do Vault, gerados dos modelos pydantic (fonte única).

Os arquivos de `schemas/vault/` são passados ao Claude Code com `--json-schema`. Cada um é gerado do modelo que
valida a saída do agente (`verificacao.Verificacao`, `avaliacao.Resposta`, `avaliacao.Julgamento`): as definições
aninhadas vão em linha (sem `$defs`/`$ref`) e saem os `title` que o pydantic cria para cada campo, para o schema
ficar legível e não depender do suporte a referências do CLI. Um teste por schema confere que o arquivo está em dia.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel


def _sem_titulos(no: Any) -> Any:
    """Tira os `title` que o pydantic põe em cada campo e modelo aninhado (o de cima é recolocado por `schema_de`)."""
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


def schema_de(modelo: type[BaseModel]) -> dict[str, Any]:
    """JSON Schema de `modelo` com as definições em linha e só o `title` do topo."""
    bruto = modelo.model_json_schema()
    definicoes = bruto.pop("$defs", {})
    titulo = bruto["title"]
    schema: dict[str, Any] = _sem_titulos(_em_linha(bruto, definicoes))
    return {"title": titulo, **schema}


def gravar(modelo: type[BaseModel], caminho: Path) -> Path:
    """Grava `schema_de(modelo)` em `caminho` (JSON indentado, UTF-8, com quebra de linha no fim)."""
    caminho.write_text(json.dumps(schema_de(modelo), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return caminho
