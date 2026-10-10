# Review: Task 7 - Universo mensal e gregas das opções (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-10
**Task file**: 7_task.md
**Status**: APPROVED

## Resumo

Quarta rodada. A rodada 3 aprovou e deixou um único menor opcional (o1: linhas dos insumos em `dict[str, Any]`).
Revisei de novo todo o working tree da tarefa (arquivos novos lidos por inteiro; diffs dos alterados lidos no
contexto do arquivo):

- **o1 corrigido.** `opcoes_gregas._LinhaDosInsumos` (`TypedDict` total, com as colunas de `_SCHEMA_DOS_INSUMOS` e
  a nulidade de cada uma comentada pela `situacao` que a causa) tipa `dos_insumos`, par simétrico com
  `_LinhaDoCalculo`. O teste novo `test_linhas_tipadas_tem_as_colunas_dos_schemas` amarra os dois `TypedDict` aos
  schemas e garante que a união deles é exatamente `OPCOES_GREGAS`: uma coluna nova no schema quebra o teste em vez
  de virar nula em silêncio.
- Nenhuma regressão no restante: integridade ponto-no-tempo (Universo de `BaseEm(pregão anterior à referência)`,
  gregas de `BaseEm(D)`, último CDI divulgado até D com limite de idade, proventos liberados até D com data-ex em
  (D, vencimento], `liberado_em` = pregão de referência), regras em `mercado.regras.opcoes`, schemas/registro,
  `BaseEm.universo()` e `BaseEm.opcoes(com_gregas=True)`.

Suíte, ruff, format e mypy limpos. Nenhum problema crítico ou maior; a Approval Bar thermo-nuclear está atendida.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/derivados/opcoes_gregas.py` (novo, 373 linhas) | ✅ | m1 |
| `src/mercado/derivados/precificacao.py` (novo, 248) | ✅ | — |
| `src/mercado/derivados/universo.py` (novo, 200) | ✅ | — |
| `src/mercado/derivados/gravacao.py` (novo, 21) | ✅ | — |
| `src/mercado/tabelas/schemas.py` (498), `registro.py` | ✅ | — |
| `src/mercado/pit/base_em.py` (312) | ✅ | — |
| `src/mercado/regras/opcoes.py` | ✅ | — |
| `src/mercado/config.py`, `config/dados.yaml` | ✅ | — |
| `pyproject.toml`, `uv.lock` | ✅ | — |
| `tests/unit/derivados/*`, `tests/integracao/test_universo_gregas_pit.py`, `tests/fakes/linhas_canonicas.py` | ✅ | — |
| `tests/unit/{pit,regras,tabelas}/…`, `tests/unit/test_config.py` | ✅ | — |
| `techspec.md`, `tasks.md`, `PENDENCIAS.md`, `MEMORY.md`, `memory/task_7.md`, `7_task_verification.md` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**m1. `_preparar(opcao: dict[str, Any], ...)` ainda recebe a linha do polars sem tipo**
(`src/mercado/derivados/opcoes_gregas.py:266`). É o último `Any` do módulo; a origem é
`insumos.opcoes.iter_rows(named=True)`, cujo shape está documentado em `InsumosDoPregao.opcoes` mas não no tipo.
Não bloqueia (as colunas vêm de um SELECT explícito em `ler_insumos`, e um nome errado falha alto com `KeyError`).
Correção opcional: um `TypedDict` `_LinhaDaOpcao` (ticker, objeto_ticker, tipo, estilo, strike, vencimento,
fechamento, negocios, qualidade, carga_id) e `cast` único no `for` de `calcular_gregas`; ou deixar como está.

**Observações (pendências do usuário já registradas em `PENDENCIAS.md`, não bloqueiam):**
- Put americana sem provento precificada como europeia (literal da techspec; 0 puts americanas líquidas nos dados reais).
- Dias úteis até o vencimento pelo calendário da base (inclusive datas depois de D).
- Meta de 95% de IV nos dados reais (89–93%) e possível proteção do strike por proventos.
- Valor de `gregas.cdi_defasagem_maxima` (5 pregões).
- Universo e gregas ainda não gravados em `data/` (dependem de macro/proventos em `data/`).

## ✅ Pontos positivos

- Os dois lados da linha de `opcoes_gregas` (insumos e cálculo) agora são tipados, e um teste os amarra ao schema.
- Regra única do pior insumo (`pior_qualidade` + Enum ordenado) usada pelo Universo e pelas gregas.
- `_preparar -> _Precificavel | Situacao`, montagem final por um único join e `_quadro` contra a conversão
  silenciosa para nulo do `pl.Enum`.
- `gravar_por_ano` compartilhado pelos dois derivados; `modelo` gravado também em `sem_solucao`.
- Testes PIT objetivos (Universo calculado à mão, deslistado, nada do próprio mês), round-trips < 1e-4 nos dois
  modelos, determinismo (série = paralelo) e property test anti-lookahead cobrindo as tabelas novas.
- Todos os arquivos bem abaixo de 1k linhas.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (calendário futuro: pendência registrada) |
| Techspec e ADRs | ✅ (desvios documentados na techspec e em PENDENCIAS) |
| Qualidade estrutural (thermo-nuclear) | ✅ |
| Qualidade do código Python | ✅ (m1, menor opcional) |
| Segurança | ✅ |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q` -> **1327 passed, 13 deselected** em 254,9 s.
- `uv run ruff check .` -> All checks passed!
- `uv run ruff format --check src tests` -> 165 files already formatted.
- `uv run mypy src` -> Success: no issues found in 58 source files.
- `wc -l` dos módulos novos/alterados: maior arquivo `schemas.py` com 498 linhas.
- Testes `-m llm` e `-m rede` não executados (não necessários).

## Recomendações

1. (Opcional) m1: `TypedDict` para a linha da opção em `_preparar`.
2. 8.0: usar `modelo` em `sem_solucao` e `ResumoUniverso.sem_janela` nos checks de qualidade.

## Veredito

**APPROVED.** O menor da rodada 3 foi corrigido com a estrutura pedida e um teste que o protege; não há problema
crítico ou maior, e a Approval Bar thermo-nuclear está atendida. Resta um menor opcional (m1).
