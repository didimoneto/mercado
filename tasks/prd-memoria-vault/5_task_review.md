# Review: Task 5 - Lote de curadoria — curador, verificador, relatório e aprovação

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-10
**Task file**: 5_task.md
**Rodada de review**: 4
**Status**: APPROVED

## Resumo

A rodada 3 aprovou a tarefa e deixou três menores (m1–m3). Esta rodada confirma que os três foram corrigidos, cada
um com teste:

- **m1 (invariante de `Pendencia`)**: `Pendencia._problema_so_na_integridade` (`verificacao.py:127-131`) exige
  `problema` quando `tipo == "integridade"` e o proíbe nos outros tipos. O guard sumiu do `match` em `linha()`.
  O teste é `test_pendencia_de_integridade_exige_problema_e_as_outras_o_proibem`. O `assert` local da linha 147
  serve só ao mypy e o validador garante a condição, como a rodada 3 tinha aceitado.
- **m2 (helper de teste duplicado)**: `fakes.repo_git.copiar_vault_real` substitui o `_ignorar` + `copytree`
  repetidos. O e2e e o `-m llm` usam esse helper.
- **m3 (janela do `rev-parse`)**: `_gravar_e_commitar` só desfaz quando o commit do Lote ainda não está no `HEAD`
  (`aprovar.py:158-165`). O teste é `test_aprovar_interrompido_no_rev_parse_depois_do_commit_nao_desfaz_e_retoma`:
  a árvore fica limpa e o próximo `aprovar` retoma pelo commit.

Reli o contexto completo de todos os arquivos novos e alterados. Resultado: 1435 passed, e ruff e mypy estão
limpos. A Approval Bar thermo-nuclear está atendida. Não há regressão estrutural nem simplificação dramática
deixada de lado. Nenhum arquivo passa de 1k linhas: o maior novo é `lote.py`, com 354. Também não há crescimento
espaguete, wrapper inútil ou lógica fora da camada. Ficam dois menores novos, nenhum bloqueante. Um deles
(**m1** abaixo) foi reproduzido com um script.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| src/mercado/vault/lote.py (novo, 354 linhas) | ✅ | — |
| src/mercado/vault/estado_lote.py (novo, 286) | ✅ | — |
| src/mercado/vault/verificacao.py (novo, 202) | ✅ | — |
| src/mercado/vault/relatorio_lote.py (novo, 128) | ✅ | — |
| src/mercado/vault/aprovar.py (novo, 165) | ✅ | m1, m2 |
| src/mercado/vault/guarda.py (novo, 263) | ✅ | m1 |
| src/mercado/vault/incorporar.py (novo, 207) | ✅ | — |
| src/mercado/vault/nota.py, schema.py, \_\_init\_\_.py | ✅ | — |
| src/mercado/problemas.py (`linha_de_problema`) | ✅ | — |
| src/mercado/cli.py, config.py | ✅ | — |
| prompts/vault/curador.md, verificador.md | ✅ (rascunho v001, aprovação pendente do usuário) | — |
| schemas/vault/verificacao.json (gerado) | ✅ | — |
| knowledge/\_modelos/regra.md, .gitignore | ✅ | — |
| tests/unit/vault/test_vault_{lote,guarda,incorporar,nota}.py, tests/conftest.py, tests/fakes/{repo_git,vault_lote}.py | ✅ | — |
| tests/integracao/vault/test_vault_lote_e2e.py, tests/llm/test_llm_vault_lote.py | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **m1. Um Ctrl+C entre o `git add` e o fim do `git commit` deixa o índice sujo**
  (`guarda.py:254-263`, `aprovar.py:150-165`). `guarda.commitar` só restaura o índice em `except ErroGit`. Se
  um `KeyboardInterrupt` chegar durante o `git commit` (por exemplo, com um hook `pre-commit` lento) ou logo
  depois do `git add`, `_gravar_e_commitar` cai no caminho de desfazer: o commit não está no `HEAD`, as notas
  são apagadas e os mapas são restaurados no worktree, mas o índice continua com tudo o que entrou no
  `git add`. Reproduzi com um script (`guarda.git` levantando `KeyboardInterrupt` no `commit`): o status fica
  `AD knowledge/derivativos/delta.md` e `MM knowledge/derivativos/mapa-derivativos.md`, e o próximo `aprovar`
  para em `ArvoreSuja`. Nada se perde (o Lote continua `concluido` e o staging fica intacto), mas sair dessa
  situação exige um `git restore --staged` manual. A docstring de `_gravar_e_commitar`, "em qualquer erro
  **antes** de o commit existir, desfaz o que gravou", não vale para esse caso.
  **Correção**: em `commitar`, trocar `except ErroGit:` por `except BaseException:`. O
  `git restore --staged -- <caminhos>` é inofensivo se o commit tiver saído, porque aí o índice já é igual ao
  `HEAD`. Outra opção é `_gravar_e_commitar` rodar `git restore --staged` sobre `gravados` no próprio caminho de
  desfazer. Acrescentar um teste irmão do de `rev-parse`, com `guarda.git` interrompido em `args[0] == "commit"`,
  que verifique `status(vault.parent) == []`.
- **m2. `--rejeitar` normaliza nomes por conta própria em vez de usar o helper canônico** (`aprovar.py:75`).
  `{r.strip().removesuffix(".md") ...}` duplica parte de `nota.nome_de_nota`, que já é a normalização oficial
  (NFC, `./x.md`, `pasta/x.md`) e que o verificador usa (`VerificacaoNota.nome`). Um nome acentuado digitado em
  NFD (comum ao colar de um nome de arquivo no macOS) ou com pasta (`derivativos/gama.md`) cai em
  `desconhecidas` e vira `LoteInvalido`. **Correção**:
  `rejeitadas = {nome_de_nota(r) for r in rejeitar if r.strip()}`, com um caso NFD/pasta no teste de rejeição.

## ✅ Pontos positivos

- As três correções da rodada 3 foram feitas no lugar certo e têm teste. O validador de `Pendencia` levou o
  invariante para o tipo. O helper `copiar_vault_real` tirou a duplicação. A checagem
  `_commit_do_lote_no_head` no `except` reaproveita a mesma função do caminho de retomada, sem lógica nova.
- `lote.py` só orquestra. Há um único `finally` em `_agente`, para os dois agentes e todas as etapas. `ETAPAS`
  é uma tupla tipada, e a retomada é um `next(...)` sobre ela.
- As pendências são calculadas uma vez (`analisar`) e só formatadas (`Pendencia.linha`). O formato de problema
  (`mercado.problemas.linha_de_problema`) é o mesmo no prompt de correção e no relatório.
- A guarda continua sólida. Ela fotografa o Vault byte a byte, inclusive os arquivos ignorados e os outros
  Lotes, trata links simbólicos e desfaz pelo git o que está fora do Vault. `simular` serve ao Lote e ao
  `aprovar` com o mesmo plano.
- O `aprovar` é retomável e tem testes de interrupção depois do commit, no `rev-parse` e na limpeza do staging.
- Os limites residuais (SIGKILL; edição de outros Lotes durante uma chamada) e as decisões de desenho estão em
  PENDENCIAS para o usuário decidir.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (o staging não chega à cópia em D; os documentos do Lote ficam fora de `listar_notas`) |
| Techspec e ADRs | ✅ (o desvio de `--incluir-staging` para a simulação pós-movimento está documentado na techspec, na task e em PENDENCIAS) |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida) |
| Qualidade do código Python | ✅ (m2: normalização duplicada) |
| Segurança | ✅ (`--restricted`, tools mínimos, cwd no staging, guarda de escrita, estado regravado ao fim de toda chamada; SIGKILL registrado) |
| Testes | ✅ (m1 sem teste) |

## Verificações executadas

- `uv run pytest -q` → **1435 passed, 14 deselected** em 322,2 s
- `uv run ruff check .` → All checks passed!
- `uv run mypy src` → Success: no issues found in 65 source files
- `wc -l src/mercado/vault/*.py` → o maior arquivo novo é `lote.py`, com 354 linhas (nenhum passa de 1k)
- Reprodução de m1, por script no scratchpad: `_gravar_e_commitar` com `git commit` interrompido deixa `AD`/`MM`
  no `git status` e `exigir_arvore_limpa` levanta `ArvoreSuja`
- `-m llm` não foi rodado pelo revisor (o executor registrou 1 passed, 2 chamadas, US$ 0,37, `corrigir=False`)

## Recomendações

1. m1: `commitar` restaura o índice em qualquer `BaseException`, com um teste de `git commit` interrompido.
2. m2: `aprovar` normaliza `--rejeitar` com `nota.nome_de_nota`.

## Veredito

**APPROVED.** As pendências da rodada 3 foram resolvidas com teste. A suíte, o ruff e o mypy estão limpos, e a
Approval Bar thermo-nuclear está atendida. Os dois menores novos não perdem dados nem quebram invariantes de
avaliação, e podem entrar numa limpeza posterior. Continuam com o usuário as decisões registradas em PENDENCIAS:
aprovar os prompts v001 e o schema, as decisões de desenho do Lote, o primeiro Lote real e a mudança do estado
para fora da árvore gravável.
