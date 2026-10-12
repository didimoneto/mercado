# Review: Task 2 - Opções no Snapshot (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-12
**Task file**: 2_task.md
**Status**: APPROVED

## Resumo

A rodada 4 fecha os dois menores da rodada 3. A guarda de `iv_atm` (um vencimento por chamada) agora tem teste.
`_secao_volatilidade` foi dividida em `_texto_volatilidade(analise)`, usada nos dois caminhos, e
`_tabela_termo(d, vencimentos)`, chamada só no caminho normal. Com isso, a decisão sobre `sem_series` acontece num
lugar só, o early return de `opcoes_md`. Reli o diff inteiro da task (`src/` e `tests/`) com o contexto completo de
`snapshot/opcoes.py`, `snapshot/opcoes_md.py` e `snapshot/leitura.py`. Não há regressão estrutural, ramo ad hoc,
wrapper sem função nem arquivo acima de 1k linhas. A leitura passa só por `BaseEm(D)`, e a regra de vencimento e de
moneyness fica em `mercado.regras.opcoes`.

Não encontrei problema crítico nem maior, e a Approval Bar thermo-nuclear é atendida. Fica um menor cosmético e
opcional.

## Resolução da rodada 3

| Item | Resolução | Evidência |
|---|---|---|
| m1 guarda de `iv_atm` sem teste | ✅ `test_iv_atm_recusa_mais_de_um_vencimento` (`tests/unit/snapshot/test_snapshot_opcoes.py:257-260`): séries calculadas em D em JUL e AGO → `ValueError` "único vencimento" | suíte verde |
| m2 `sem_series` decidido em dois níveis | ✅ `_texto_volatilidade` (`opcoes_md.py:109-118`) + `_tabela_termo` (`:121-143`); o único teste de `sem_series` está em `opcoes_md.py:189-190`; `grep _secao_volatilidade` não acha nada | testes de render inalterados e verdes |

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/pit/base_em.py` (327 linhas) | ✅ | — |
| `src/mercado/regras/opcoes.py` (283) | ✅ | — |
| `src/mercado/snapshot/opcoes.py` (novo, 388) | ✅ | — |
| `src/mercado/snapshot/opcoes_md.py` (novo, 232) | ⚠️ | m1 |
| `src/mercado/snapshot/leitura.py` (283) | ✅ | — |
| `src/mercado/snapshot/{gerar,resumo,detalhes,secoes,conhecidas,formato}.py` | ✅ | — |
| `tests/unit/{pit,regras,snapshot}/…`, `tests/integracao/snapshot/…` | ✅ | — |
| `tests/fixtures/base_sintetica/{__init__.py,LEIAME.md}` | ✅ | — |
| `tasks/PENDENCIAS.md` | ✅ | só acréscimos |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **m1. A formatação do prazo de um vencimento está repetida três vezes**: `src/mercado/snapshot/opcoes_md.py:125`,
  `:202` e `:221`, todas com `f.AUSENTE if v.pregoes is None else str(v.pregoes)`. Além disso, `_titulo_vencimento`
  aparece depois de `opcoes_md`, que a usa, enquanto os outros auxiliares vêm antes. Correção (opcional): criar
  `def _prazo(v: op.Vencimento) -> str` perto de `_pp`, usar nos três lugares e mover `_titulo_vencimento` para antes
  de `opcoes_md`. O comportamento não muda.

## ✅ Pontos positivos

- A divisão entre texto e tabela da volatilidade tirou a checagem duplicada sem criar flag ou modo. O caminho sem
  séries agora se lê como uma lista do que aparece no arquivo.
- O novo teste cobre exatamente o contrato que protege `_iv_atm_por` de devolver uma linha arbitrária.
- O resto continua como aprovado nas rodadas anteriores. A IV ATM tem uma regra só (`_iv_atm_por` com `spot` como
  `pl.Expr`). O vencimento mensal e o trimestral ficam em `regras.opcoes`. `BaseEm.opcoes(desde=)` tem um
  consumidor real. O orçamento reaproveita `formato.quantas_cabem` e `linha_de_aviso`, e `tabela_cortada` foi
  simplificada para usá-los.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (leitura só por `BaseEm(D)`; série lançada depois de D coberta pelo canário `CNRYD22` com controle positivo; sem relógio do sistema) |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ nenhum arquivo > 1k linhas (o maior do pacote, `detalhes.py`, tem 401); regra numa camada só; sem wrapper, cast ou opcional sem uso; sem ramo ad hoc |
| Qualidade do código Python | ✅ (m1 menor) |
| Segurança | ✅ |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q -p no:cacheprovider`: **6 failed, 2727 passed, 37 deselected em 606s** (+1 teste em relação à
  rodada 3). As 6 falhas são as mesmas da baseline e das rodadas 1 a 3, todas do Vault real e fora do escopo
  (`VazamentoNaCopia` 'drawdown', com o Lote `knowledge/_lotes/risco-001` em staging; pendência `[backtest #1]`):
  `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta,test_vault_real_materializa}`
  e `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-12]`.
  Nenhuma falha nova; snapshot, regras e pit todos verdes.
- `uv run ruff check .`: All checks passed!
- `uv run ruff format --check src tests`: 344 files already formatted
- `uv run mypy src`: Success: no issues found in 146 source files
- `grep -rn _secao_volatilidade src tests`: nenhuma ocorrência
- `wc -l` dos módulos tocados: todos abaixo de 1k linhas
- Não rodei testes `-m llm` (regra do revisor). Também não rodei de novo o `-m lento`, porque esta rodada não mexe
  na análise; o relatório da rodada 3 registra `1 passed`.

## Recomendações

1. m1 (opcional): extrair `_prazo(v)` e ordenar os auxiliares de `opcoes_md.py`.

## Veredito

**APPROVED.** Não há problema crítico nem maior, os itens da rodada 3 foram resolvidos e a Approval Bar
thermo-nuclear é atendida. O menor que resta é cosmético e não bloqueia.
