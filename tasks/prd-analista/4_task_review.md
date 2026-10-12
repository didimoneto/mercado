# Review: Task 4 - Versões, workspace e chamada do analista (rodada de review 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-12
**Task file**: 4_task.md
**Status**: APPROVED

## Resumo

Quarta rodada. Conferi no código e nos testes os 4 menores da rodada 3:

- **n1 (resolvido)**: `cli_analista.analista_decidir` põe `CalendarioIndisponivel`, `PregaoAusente` e `SemPregoes`
  no grupo de uso inválido (saída 2). O caso `depois_da_base` (D = 2012-03-28) está em `test_uso_invalido` e passa.
  O docstring de `decidir_isolada` lista essas exceções.
- **n2 (resolvido)**: `config.RUNS_PADRAO` vem primeiro. `COPIAS_VAULT_PADRAO`, `RUNS_AVALIACAO`, `SNAPSHOTS_PADRAO`,
  `DECISOES_PADRAO` e `backtest.persistencia.RUNS_BACKTEST` derivam dele, e o literal `"runs"` não se repete.
- **n3 (resolvido)**: `isolada._contexto_de_d` devolve `_ContextoDeD(ctx, conhecidas, aviso)` (`NamedTuple`) e não
  usa mais uma lista mutável de saída. Quem monta `avisos` é `decidir_isolada`.
- **n4 (resolvido)**: `chamar._rodar` usa uma closure `guardar()` (reverte o `ws/`, invalida o cache e lê o status do
  repositório). Se o executor levanta uma exceção, `guardar()` roda dentro de `try/except Exception` com
  `logger.exception` e a exceção original sobe de novo. O docstring de `decidir` documenta que um erro de
  infraestrutura sobe sem registro. Dois testes novos cobrem isso: `test_erro_do_executor_nao_e_escondido_por_falha_da_reversao`
  e `test_erro_do_executor_ainda_reverte_o_workspace`.

Revisei de novo o diff inteiro da tarefa: `chamar`, `isolada`, `versao`, `workspace`, `llm.claude`, a CLI, `config`,
`painel`/`avanco` e `vault.guarda`. Não há nenhum problema crítico ou maior. A Approval Bar thermo-nuclear está
atendida:
- nenhum arquivo passa de 1k linhas (`chamar.py` 586, `llm/claude.py` 590, `painel.py` 866, `cli_analista.py` 282);
- a falha tem um modelo tipado único (`Categoria`/`Falha`), e `_desfecho` é um `match` puro;
- o resultado deriva das tentativas;
- não há branching ad hoc espalhado nem duplicação de helper canônico;
- cada lógica fica na sua camada: a política de limite em `llm.claude`, os helpers de caminho em `vault.guarda`,
  `painel_da_conta` em `backtest.painel` e as Regras em `analista.regras`.

Ficam 2 menores, nenhum na integridade da avaliação.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/analista/chamar.py` (novo, 586) | ✅ | — |
| `src/mercado/analista/isolada.py` (novo, 185) | ⚠️ | m1 |
| `src/mercado/analista/versao.py` (novo, 379) | ✅ | — |
| `src/mercado/analista/workspace.py` (novo, 119) | ✅ | — |
| `src/mercado/analista/decisao.py` / `regras.py` | ✅ | — |
| `src/mercado/llm/claude.py` (+216) | ⚠️ | m2 |
| `src/mercado/cli_analista.py` (+193) | ✅ | — |
| `src/mercado/config.py`, `backtest/persistencia.py` | ✅ | — |
| `src/mercado/vault/guarda.py` | ✅ | — |
| `src/mercado/backtest/painel.py` / `avanco.py` / `cli.py` | ✅ | — |
| `src/mercado/snapshot/isolado.py` | ✅ | — |
| `tests/fakes/claude_fake.py`, `tests/unit/llm/test_llm_claude.py` | ✅ | — |
| `tests/unit/analista/test_analista_{chamar,versao,workspace}.py` | ✅ | — |
| `tests/integracao/analista/test_analista_{decidir,versao_cli}.py` | ✅ | — |
| `tests/llm/test_llm_analista_decisao.py`, `tests/fixtures/claude/saida_real_stream_analista.jsonl` | ✅ | — |
| `tasks/PENDENCIAS.md` (só acréscimos) | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**m1. `analista/isolada.py:155–158`: o workspace é criado antes da conferência de D e da Conta, e uma falha nesse
ponto deixa a pasta pela metade.** `criar_workspace(pasta / "ws", copia)` roda antes de `_contexto_de_d`. Várias
exceções de uso inválido saem depois dele: `ContaForaDeD`, `ContaIncompativel`, `PregaoAusente`, `SemPregoes` e
`DataNaoEPregao` vinda de `BaseEm`. Quando uma delas sai, `pasta/ws/` fica com `vault/`, `LEIA-ME.md` e às vezes um
Snapshot parcial. A pasta não tem `contexto.json` nem `resultado.json`. Com `--destino`, repetir o comando dá
`FileExistsError` ("destino não vazio"). Com a pasta padrão, sobra um `runs/decisoes/<v>/<D>-NN/` órfão. A sonda com
sábado não deixa resto, porque a recusa vem antes, em `materializar`. O analista nunca é chamado, então a integridade
não é afetada. Correção: envolver os passos 2 a 4 num `try/except BaseException` que apague a `pasta` quando foi esta
chamada que a criou (`shutil.rmtree`) e relance a exceção. A alternativa é gravar `contexto.json` com o erro antes de
relançar. Nos dois casos, acrescentar ao `test_uso_invalido` um `assert` de que o destino continua vazio ou inexistente.

**m2. `llm/claude.py` (`Execucao.timeout: bool`): um booleano avulso ao lado de `erro: str | None`.**
`interpretar_execucao` faz `"timeout" if execucao.timeout else "binario"`. O estado real tem três valores: terminou,
timeout ou binário que não abriu. Ele está espalhado em dois campos que precisam ficar coerentes entre si, e nada
impede `timeout=True` com `erro=None`. Correção: trocar os dois campos por um `falha_previa: Literal["timeout",
"binario"] | None` (com o texto em `erro`), ou fazer `Execucao` levar a própria `Categoria | None`. Assim
`interpretar_execucao` copia a categoria e o booleano some.

## ✅ Pontos positivos

- As observações das rodadas 1 a 3 (22 no total) foram aplicadas como sugerido e cada uma tem teste. O desenho
  final é enxuto: as tentativas são funções puras (`_rodar`, `_tentar`, `_avaliar`, `_desfecho`), a falha tem uma
  categoria tipada só e o `ResultadoDecisao` é derivado.
- A guarda de escrita é robusta: o `ws/` volta byte a byte, a comparação do `git status` ignora os logs do executor,
  a cópia em cache é invalidada quando muda um inode compartilhado, e uma falha da reversão não esconde o erro
  original.
- O workspace é mínimo (`CONTEUDO` exato, hardlinks somente leitura) e é conferido antes da chamada. O scanner de
  vazamento roda antes da chamada, e com vazamento o analista não roda.
- A CLI segue o contrato de saídas do docstring (0/1/2), e `--rodada` fica confinado a `runs/`.
- As pendências novas em `tasks/PENDENCIAS.md` foram só acrescentadas, cada uma com o que o usuário precisa decidir.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (BaseEm/PainelPIT, scanner antes da chamada, ws mínimo, guarda) |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida) |
| Qualidade do código Python | ✅ (menores m1, m2) |
| Segurança | ✅ (`--restricted`, Read/Glob/Grep, cwd = ws, `--rodada` confinado a `runs/`) |
| Testes | ✅ (as 6 falhas da suíte já existiam e não são desta tarefa) |

## Verificações executadas

- `uv run pytest -q -p no:cacheprovider`: **6 failed, 2935 passed, 38 deselected in 600.8 s**. As 6 falhas já
  existiam: são as do Vault real (`VazamentoNaCopia` de "drawdown", do Lote em staging `knowledge/_lotes/risco-001`,
  ignorado pelo git; pendência `[prd-analista #4]` registrada), as mesmas das rodadas 1 a 3:
  - `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta, test_vault_real_materializa}`;
  - `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-12]`.

  Nenhuma delas toca código desta tarefa. Os testes que passam foram de 2932 para 2935, com os testes novos da rodada 3.
- `uv run ruff check src tests`: All checks passed!
- `uv run ruff format --check src tests`: 364 files already formatted
- `uv run mypy src`: Success: no issues found in 155 source files
- Sonda no scratchpad (base sintética, CLI): D = sábado sai com 2 e não deixa nada no destino, porque a recusa vem
  antes do workspace. Uma Decisão seguinte no mesmo destino roda normalmente. A análise do m1 vem da ordem dos passos
  em `decidir_isolada`.
- Não rodei testes `-m llm`. O executor rodou 1 chamada real, registrada na verificação.

## Recomendações

1. m1 quando a Tarefa 5 mexer no fluxo de Decisão. A Rodada vai precisar da mesma limpeza das pastas de Decisão
   abortadas.
2. m2 quando `llm.claude` for tocado de novo.

## Veredito

**APPROVED.** Não há nenhum problema crítico ou maior, e a Approval Bar thermo-nuclear está atendida. Os 4 menores da
rodada 3 foram resolvidos e têm teste. Os 2 menores acima não bloqueiam.
