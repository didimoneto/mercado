# Review: Task 2 - Verificação de integridade do Vault (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-09
**Task file**: 2_task.md
**Status**: APPROVED

## Resumo

Quarta rodada. Os dois menores da rodada 3 foram corrigidos exatamente como pedido:

- **Menor 1 (`anexos` com default vazio)**: `checar(notas, *, raiz, anexos: frozenset[str], permitidos=())`
  (`src/mercado/vault/integridade.py:298-300`) — `anexos` agora é keyword obrigatório; esquecer o argumento é erro de
  tipo (mypy) e `TypeError` em runtime, não um `link-quebrado` falso em todo embed. Os testes que chamam `checar`
  diretamente passam `anexos` explicitamente (`test_vault_integridade.py:86, 410-411`).
- **Menor 2 (docstring)**: `permitido-sem-nota` voltou para a mesma lista dos demais checks
  (`integridade.py:18-21`).

Releitura completa do diff da task (`problemas.py`, `vault/integridade.py`, `vault/schema.py`, `vault/nota.py`,
`vault/__init__.py`, `config.py`, `cli.py`, `knowledge/_config/permitidos.yaml`, modelos, fixtures e testes) não
encontrou problema novo. Suíte verde (689 passed), ruff/format/mypy limpos, Vault real íntegro com e sem
`--incluir-staging`, fixture defeituosa sai com 1. Nenhum arquivo perto de 1k linhas (`integridade.py` 337,
`schema.py` 271, `nota.py` 206, `cli.py` 150, `test_vault_integridade.py` 509). A Approval Bar thermo-nuclear está
atendida.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/problemas.py` (novo) | ✅ | — |
| `src/mercado/vault/integridade.py` (novo) | ✅ | — |
| `src/mercado/vault/schema.py` | ✅ | — |
| `src/mercado/vault/nota.py` | ✅ | — |
| `src/mercado/vault/__init__.py` | ✅ | — |
| `src/mercado/config.py` | ✅ | — |
| `src/mercado/cli.py` | ✅ | — |
| `knowledge/_config/permitidos.yaml` (novo) | ✅ | — |
| `knowledge/00-mapa.md`, `knowledge/_modelos/{conceito,licao,regra,setor}.md` | ✅ | — |
| `tests/unit/test_problemas.py` (novo) | ✅ | — |
| `tests/unit/vault/test_vault_integridade.py` (novo) | ✅ | — |
| `tests/integracao/vault/test_vault_integridade_cli.py` (novo) | ✅ | — |
| `tests/unit/vault/test_vault_nota.py`, `test_vault_schema.py` | ✅ | — |
| `tests/fixtures/vault/{limpo,defeituoso}/` (novos) | ✅ | — |
| `tasks/prd-memoria-vault/{2_task.md,tasks.md,memory/*}`, `tasks/prd-dados-b3/memory/MEMORY.md` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

Nenhum.

## ✅ Pontos positivos

- `checar` é puro sobre entradas explícitas e obrigatórias (notas, anexos); a leitura de disco e a decisão de staging
  ficam só em `checar_vault`. O contrato não tem mais fallback silencioso.
- O schema é a fonte única de "quem precisa de fonte" e "Caso precisa de data" (`_CHECK_DO_ERRO` por
  `(campo, tipo do erro)`), sem pré-check duplicado.
- `nota.no_vault` é o único filtro de pastas para notas e anexos; `mascarar_codigo` é reutilizado pela integridade em
  vez de um segundo mascarador.
- `RegraTemporal`/`REGRAS_TEMPORAIS` deixam os checks temporais como dados, sem ramificação por tipo; `ANO` e
  `TICKER` ficam públicos para a Tarefa 6.0.
- Regra anti-lookahead para links de Caso coerente: só `[[nome-do-caso` é isento; seção e alias contam.
- CLI com contrato de saída claro (0/1/2), erros de I/O e de `permitidos.yaml` viram `erro: …` com código 1, cada
  caminho com teste.
- Memória da tarefa registra cada rodada e o que a Tarefa 5.0 precisa saber (`listar_notas` e `listar_anexos` com o
  mesmo `incluir_staging`, ou `checar_vault`).

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ (desvios de assinatura justificados na memória) |
| Qualidade estrutural (thermo-nuclear) | ✅ |
| Qualidade do código Python | ✅ |
| Segurança | ✅ (`yaml.safe_load`, pydantic `extra=forbid`) |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q` → `689 passed, 1 deselected in 116.36s`
- `uv run ruff check .` → `All checks passed!`
- `uv run ruff format --check src tests` → `71 files already formatted`
- `uv run mypy src` → `Success: no issues found in 30 source files`
- `uv run mercado vault integridade` → `nenhum problema`, saída 0
- `uv run mercado vault integridade --incluir-staging` → `nenhum problema`, saída 0
- `uv run mercado vault integridade --vault tests/fixtures/vault/defeituoso` → `11 problemas: 11 critico`, saída 1
  (inclui `ticker-em-nota-atemporal` com a linha exata `Vale para a PETR4 desde 2005. [[delta]]` em nota de regra,
  sem acusar o ano)

## Recomendações

Nenhuma pendente para esta task. Para a Tarefa 5.0: chamar `checar_vault(raiz, incluir_staging=True)` sobre o estado
pós-movimento (ou `listar_notas`/`listar_anexos` com o mesmo `incluir_staging`).

## Veredito

**APPROVED.** Sem problemas críticos, maiores ou menores; a Approval Bar thermo-nuclear está atendida (sem regressão
estrutural, sem simplificação óbvia perdida, sem crescimento de arquivo, sem ramificação ad-hoc, sem wrapper, cast ou
opcionalidade desnecessária, filtro, mascarador e schema canônicos reutilizados).
