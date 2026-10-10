# Review: Task 6 - Avaliação pelo Banco de perguntas de referência (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-10
**Task file**: 6_task.md
**Status**: APPROVED

## Resumo

A rodada 4 confere as correções dos três menores da rodada 3. Os três foram resolvidos como a review pedia.

- **m1 (contrato de `.origem.json` sem tipo) resolvido.** `materializar.Origem(ModeloFechado)` tem `hash`,
  `commit`, `alterado`, `d`, `notas` e `anexos`. `ler_origem(copia)` converte `OSError` e `ValidationError` em
  `CacheInvalido`. Os dois leitores usam esse caminho: `_reaproveitar` (o cache) e `avaliar`. `_json` serializa o
  modelo, então gravação e leitura têm um único contrato. O formato no disco não mudou: a versão em `HEAD` já
  gravava as seis chaves, e as cópias existentes continuam válidas. Há dois testes novos:
  `test_ler_origem_devolve_o_contrato_tipado`, que inclui chave extra recusada, e a extensão de
  `test_cache_com_origem_divergente_e_recusado`, que cobre JSON no contrato com hash de outra cópia.
- **m2 ("a cópia é sempre nova") resolvido.** `reservar_rotulo` também pula o rótulo quando
  `pasta_das_copias(execucoes)/<rótulo>` existe (`avaliacao.py:205-209`). O teste está em
  `test_reservar_rotulo_nao_sobrescreve_nem_divide_execucao:125-126`. Com isso, o comentário de
  `avaliacao.py:458-459` e as docstrings de `OrigemCopia` ("quando a avaliação rodou") voltam a ser verdade.
- **m3 (wrappers sem função em `verificacao.py`) resolvido.** `schema_json` e `gravar_schema` foram apagados. O
  `__main__` chama `gravar(Verificacao, ARQUIVO_SCHEMA)` e o teste compara com `schema_de(Verificacao)`. Os três
  schemas agora são gerados pelo mesmo caminho.

Reli o diff inteiro da task, não só o delta desta rodada. Isso inclui guarda, lote, estado_lote, verificação, nota,
materializar, CLI, config, executor, os seis módulos novos, prompts, schemas, testes e fakes. Não encontrei
regressão. A suíte passa (1515 passed), e ruff, ruff format e mypy estão limpos.

A Approval Bar thermo-nuclear está atendida:

- Nenhum arquivo passa de 1k linhas. O maior do diff é `materializar.py`, com 511.
- Nenhum fluxo ganhou ramificação ad hoc.
- Os helpers canônicos (`sha256_arquivo`, `resumo_das_negadas`, `alvo_de_referencia`, `esquema_json`,
  `fotografar_pasta`/`reverter_pasta` e agora `Origem`/`ler_origem`) **substituem** cópias que existiam. Não se
  somam a elas.

Restam dois menores de polimento, que não bloqueiam.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/vault/avaliacao.py` (novo, 495 linhas) | ✅ | m1, m2 |
| `src/mercado/vault/resultado_avaliacao.py` (novo, 178) | ✅ | m1 |
| `src/mercado/vault/relatorio_avaliacao.py` (novo, 134) | ✅ | — |
| `src/mercado/vault/calibracao.py` (novo, 137) | ✅ | — |
| `src/mercado/vault/banco.py` (novo, 115) | ✅ | — |
| `src/mercado/vault/esquema_json.py` (novo, 60), `src/mercado/arquivos.py` (novo) | ✅ | — |
| `src/mercado/vault/materializar.py` (`Origem`, `ler_origem`) | ✅ | — |
| `src/mercado/vault/verificacao.py` (wrappers removidos) | ✅ | — |
| `src/mercado/vault/guarda.py`, `lote.py`, `estado_lote.py`, `nota.py`, `__init__.py` | ✅ | — |
| `src/mercado/llm/claude.py`, `config.py`, `cli.py` | ✅ | — |
| `prompts/vault/{respondedor,juiz}.md`, `schemas/vault/{resposta,julgamento}.json` | ✅ | aguardam aprovação do usuário (PENDENCIAS) |
| `avaliacao/perguntas.yaml` | ⚠️ | 72 em rascunho, 0 aprovadas (pendência do usuário, não é defeito) |
| `tests/fakes/{claude_fake,vault_avaliacao}.py`, `tests/unit/vault/test_vault_{avaliacao,banco,guarda,nota,lote,materializar}.py`, `tests/integracao/vault/test_vault_avaliacao_e2e.py`, `tests/llm/test_llm_vault_avaliacao.py` | ✅ | — |
| `tasks/PENDENCIAS.md`, `techspec.md`, `tasks.md`, `6_task.md`, memória | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**m1. `OrigemCopia` repete campos de `Origem` e é montado com `**dict`** (`avaliacao.py:470`;
`resultado_avaliacao.py:153-160`).

```python
copia=OrigemCopia(caminho=str(copia), **origem.model_dump(include={"hash", "commit", "alterado"})),
```

Depois da rodada 3, `hash`, `commit` e `alterado` passaram a ter um tipo canônico (`materializar.Origem`).
`OrigemCopia` os redeclara à mão, e o splat de um `dict` tira o mypy da conferência. Se um campo for renomeado em
`Origem`, o erro só aparece em tempo de execução. O padrão `_comum(...) -> dict[str, object]` espalhado com `**`
(`avaliacao.py:327-367`, já citado como observação na rodada 3) tem o mesmo custo.

**Correção:** a mais simples é passar os argumentos nomeados.

```python
copia=OrigemCopia(caminho=str(copia), hash=origem.hash, commit=origem.commit, alterado=origem.alterado),
```

Também serve compor em vez de repetir: `class OrigemCopia(ModeloFechado): caminho: str; origem: Origem`. Essa
opção muda o JSON do resultado; registrar se for adotada. Para `_comum`, devolver um `TypedDict` com os sete campos
deixa o mypy conferir os nomes.

**m2. Quebra de linha errada na docstring do módulo** (`avaliacao.py:26-29`). A frase "O rótulo é a data D (...
ou cópia com ele):" termina numa linha e continua na seguinte ("nada nos artefatos vem do relógio..."), como se
fosse outro parágrafo. Isso sobrou da edição que acrescentou "ou cópia".

**Correção:** juntar as linhas 26-29 num parágrafo só, reflowed a 120 colunas.

**Observações (sem ação nesta task):**
- `PENDENCIAS.md`: o item `[memoria-vault #6]` dos prompts v001 ainda diz que a leitura fora do cwd "continua sem
  evidência direta". O item seguinte, da review thermo-nuclear, registra que a evidência saiu
  (`data/logs/task6_review_m8_llm.out`). A lista só aceita acréscimos, então o item mais novo vale. Quando o usuário
  fechar os itens, vale marcar o anterior como superado.
- Ainda não há limpeza de `runs/avaliacao-copias/`, que ganha uma cópia por avaliação. Isso fica para quando houver
  avaliações periódicas (`vault status`, Tarefa 7.0+).

## ✅ Pontos positivos

- `Origem` e `ler_origem` apagaram a validação manual do cache: `isinstance`, `get("hash")` e
  `date.fromisoformat`. Agora `extra="forbid"` também pega lixo no `.origem.json`. A atualização de `d` usa
  `model_copy(update=...)` com escrita atômica (tmp + `replace`) sob `flock`.
- `reservar_rotulo` garante a invariante "cópia sempre nova" no ponto que já cuidava da unicidade do rótulo. Não
  precisou de mais um ramo em `avaliar`.
- Os três schemas dos agentes saem de `esquema_json.gravar`, sem caminho paralelo em `verificacao.py`.
- Itens das rodadas anteriores que continuam valendo:
  - um núcleo só de foto/reversão para a guarda do Lote e para a cópia da avaliação;
  - `Item` como união discriminada;
  - amostra cega e determinística;
  - o gabarito nunca chega ao respondedor;
  - o juiz roda sem tools num diretório vazio;
  - a cópia fica fora da pasta dos logs;
  - há evidência `-m llm` de que `--restricted` nega `Read` fora do cwd.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ (acréscimos `encontrado`/`lacuna` documentados na techspec e em PENDENCIAS) |
| Qualidade estrutural (thermo-nuclear) | ✅ (m1 e m2 são polimento) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ✅ |
| ≥ 60 perguntas aprovadas (critério de sucesso) | ⚠️ pendente do usuário: 72 em rascunho, 0 aprovadas (PENDENCIAS `[memoria-vault #6]`) |

## Verificações executadas

- `uv run pytest -q`: **1515 passed, 17 deselected in 275.18s**, exit 0. A rodada 3 teve 1514; a diferença é
  `test_ler_origem_devolve_o_contrato_tipado`.
- `uv run ruff check .`: All checks passed!
- `uv run ruff format --check src tests`: 191 files already formatted.
- `uv run mypy src`: Success: no issues found in 72 source files.
- `grep` por `schema_json`, `gravar_schema`, `estado_lote.sha` e `_negadas` em `src/` e `tests/`: nenhuma referência
  restante aos helpers removidos.
- `git show HEAD:src/mercado/vault/materializar.py`: o `.origem.json` anterior já tinha as seis chaves de `Origem`,
  então as cópias em cache continuam válidas.
- Testes `-m llm` não foram rodados por este revisor. O smoke real está em `data/logs/task6_memoria_vault_llm.out` e
  `data/logs/task6_review_m8_llm.out`.

## Recomendações

1. m1: argumentos nomeados (ou composição com `Origem`) em `OrigemCopia`, e `TypedDict` em `_comum`.
2. m2: juntar o parágrafo do rótulo na docstring de `avaliacao.py`.
3. Usuário: aprovar o Banco (≥ 60, ≥ 5 por área), os prompts v001 e os schemas, e depois rodar a primeira avaliação
   real e a calibração. Tudo isso já está em PENDENCIAS.

## Veredito

**APPROVED.** As três observações da rodada 3 foram resolvidas, com testes. Não há problemas críticos nem maiores, e
a Approval Bar thermo-nuclear está atendida. Os dois menores acima são polimento e não bloqueiam. O critério
"≥ 60 perguntas aprovadas" depende de uma decisão do usuário (subtarefa 6.5), já registrada em PENDENCIAS, e não de
uma mudança de código.
