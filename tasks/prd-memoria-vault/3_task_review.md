# Review: Task 3 - Visibilidade em D e cópia filtrada do Vault (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-09
**Task file**: 3_task.md
**Status**: APPROVED

## Resumo

A rodada 4 tratou os três menores da rodada 3, e as correções apagaram código em vez de acrescentar casos:

1. **Título dentro de citação**: `_e_titulo_da_raiz` foi apagado. A seção agora é "os blocos que dividem o mesmo
   `pai`": `_fim_da_secao(titulo, blocos, n_linhas)` vai até o próximo título de nível `<=` com o mesmo pai
   (comparado por identidade) e para no `pai.fim`. O ramo `heading` de `_unidade` vale para qualquer pai. Conferi
   com uma sonda: `"> ## [[x]]\n>\n> descricao do evento\n\nfim"` → `"fim"`, e `"intro\n\n> texto\n> ## [[x]]\n> corpo\n\nfim"`
   → `"intro\n\n> texto\n\nfim"` (a seção não passa da citação).
2. **Subtítulo órfão**: `_titulos_esvaziados` olha todos os títulos e tira a seção esvaziada inteira (título e
   subtítulos que já eram vazios). `"## A\n### B\nfoo [[x]]\n### C\n\n## D\nbar"` → `"## D\nbar"`. Linhas `>` vazias
   contam como brancas (`_vazia`), então uma citação esvaziada não deixa o título no lugar.
3. **Setext (`parágrafo\n---`)**: o código não muda, e isso está certo (a remoção a mais é a falha segura). O cuidado
   foi documentado no docstring do módulo, virou requirement em `5_task.md` (prompt do curador) e uma pendência
   nova em `tasks/PENDENCIAS.md`.

O oráculo da propriedade (`_contexto` na integração) acompanhou a mudança: a seção para no token de nível mais
raso, de forma independente da produção. Há quatro testes de unidade novos (título em citação ×2, seção limitada à
citação, seção esvaziada com subtítulo vazio).

Approval Bar thermo-nuclear: atendida. Nenhum arquivo passa de 1k linhas (`materializar.py` tem 494, `temporal.py`
75). A correção tirou um caso especial em vez de juntar outro. Nenhum ramo ad hoc entrou em fluxo compartilhado.
O calendário continua na camada canônica (`mercado.regras.calendario`) e não sobrou wrapper nem cast. Sobra uma
observação cosmética (abaixo), que não bloqueia.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/vault/materializar.py` (novo, 494 l.) | ✅ | menor 1 |
| `src/mercado/vault/temporal.py` (novo, 75 l.) | ✅ | — |
| `src/mercado/regras/calendario.py` (`calendario_da_base`) | ✅ | — |
| `src/mercado/cli.py` (`vault materializar`) | ✅ | — |
| `src/mercado/vault/nota.py`, `integridade.py` | ✅ | — |
| `src/mercado/config.py`, `vault/__init__.py`, `.gitignore`, `pyproject.toml`, `uv.lock` | ✅ | — |
| `tests/unit/vault/test_vault_materializar.py` (72 testes), `test_vault_temporal.py`, `test_vault_integridade.py` | ✅ | — |
| `tests/unit/regras/test_calendario.py` | ✅ | — |
| `tests/integracao/vault/test_vault_materializar_temporal.py` | ✅ | — |
| `tests/fixtures/vault_temporal/` | ✅ | — |
| `tasks/prd-memoria-vault/techspec.md`, `5_task.md`, `tasks/PENDENCIAS.md` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

1. **Régua horizontal conta como conteúdo da seção** (`src/mercado/vault/materializar.py:226`, `sobrou` em
   `_titulos_esvaziados`). Em `"## A\n\n[[x]]\n\n---\n\n## B\nb"` o resultado é `"## A\n\n---\n\n## B\nb"`: a seção
   A perdeu todo o texto, mas o `---` (bloco `hr`) a mantém, e o título vazio fica. O efeito é só cosmético, sem
   vazamento: o título não cita a nota oculta. **Correção**: contar como "sobrou" só as linhas que pertencem a um
   bloco de `_FOLHAS` que não é título (por exemplo, com o conjunto de linhas de folhas não-título montado como
   `linhas_de_titulo`), em vez de "toda linha não vazia". Assim `hr` deixa de contar sem um caso novo. Teste:
   seção com só `[[x]]` e `---` perde o título.

## ✅ Pontos positivos

- A correção do menor 1 da rodada 3 tirou um conceito: com a seção definida por "mesmo pai", o predicado de raiz
  e o caso especial sumiram.
- `_titulos_esvaziados` ficou mais simples de explicar: sai a seção inteira, e por isso não sobra título órfão.
- O oráculo da propriedade foi atualizado de forma independente (tokens por aninhamento) e não copia a produção.
- O setext foi tratado como decisão de curadoria (prompt da Tarefa 5.0 e pendência), e não como heurística no código.
- O que já estava bom continua: gravação atômica, hash determinístico, `flock` na pasta, guarda fail-closed com
  nome, `aliases` e staging, e `calendario` keyword-only sem padrão.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q` → **834 passed, 1 deselected** (78,4 s), exit 0
- `uv run ruff check .` → All checks passed!
- `uv run ruff format --check src tests` → 96 files already formatted
- `uv run mypy src` → Success: no issues found in 32 source files
- Sondas sobre `reescrever_corpo` (scratchpad):
  - `> ## [[x]]` em citação → leva o resto da citação.
  - Título no meio da citação → a seção para no fim da citação.
  - `## A / ### B (cita) / ### C vazio` → A, B e C saem.
  - Título em item → o item sai.
  - Callout sob título → o callout e o título esvaziado saem.
  - Lista toda oculta → a seção sai.
  - Seção com bloco de código ou `html_block` → o título fica (correto).
  - Seção com só `---` → o título fica (menor 1).
  - Setext `Titulo\n======` com link → a seção sai e o título seguinte fica.
  - Citação com parágrafo do meio/início/fim citando oculta → sem linha `>` solta.

## Recomendações

1. (Opcional) Ignorar `hr` ao decidir se a seção esvaziou (menor 1).

## Veredito

**APPROVED.** Os três menores da rodada 3 foram resolvidos com menos código, não com mais. Suíte, ruff, format e
mypy estão verdes e a Approval Bar thermo-nuclear está atendida. O único menor que sobra é cosmético e pode ir num
passe curto.
