# Review: Task 1 - Estrutura do Vault, leitura de notas e schemas de frontmatter

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-09
**Task file**: 1_task.md
**Rodada de review**: 4
**Status**: APPROVED

## Resumo

Quarta rodada. As duas observações cosméticas da rodada 3 foram aplicadas:

- `_BOM` agora fica junto das outras constantes do módulo (`src/mercado/vault/nota.py:43-44`).
- `Nota` ganhou um docstring de uma linha com o contrato (`meta` bruto e `erro`) (`src/mercado/vault/nota.py:76`).

Revisei de novo o diff inteiro, lendo os arquivos completos: `nota.py` (197 linhas), `schema.py` (225), `__init__.py`, os três arquivos de teste, todo o `knowledge/` (mapas, modelos, READMEs, `.obsidian/`), `.gitignore`, `pyproject.toml`/`uv.lock` e os artefatos de task (`PENDENCIAS.md` só recebeu itens novos no fim).

O código continua pequeno, direto e na camada certa (`mercado.vault`). A leitura bruta (`Nota`) fica separada da validação (`validar_nota`), cada fato tem uma fonte única (`AreaNucleo`, `AreaGeral`, `TipoNota`) e os testes impedem que os modelos e os comentários se afastem do schema. Não há wrappers, casts nem ramificações ad hoc, e nenhum arquivo passa de 1k linhas. Não encontrei nenhuma reestruturação ("code judo") que deixaria o código muito mais simples. A Approval Bar thermo-nuclear está atendida.

Testei à mão alguns casos de borda do extrator de wikilinks e achei dois desvios pequenos em relação ao Obsidian/CommonMark (menores 1 e 2). Nenhum deles afeta o `knowledge/` atual nem a integridade temporal.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/vault/__init__.py` | ✅ | — |
| `src/mercado/vault/nota.py` | ✅ | 🟢 cerca de fechamento mais longa não fecha o bloco; 🟢 `[[.md]]` vira `Link` com alvo vazio |
| `src/mercado/vault/schema.py` | ✅ | — |
| `tests/unit/vault/test_vault_nota.py` | ✅ | (testes dos menores 1 e 2 faltando) |
| `tests/unit/vault/test_vault_schema.py` | ✅ | — |
| `tests/integracao/vault/test_vault_knowledge_real.py` | ✅ | — |
| `knowledge/**` (mapas, modelos, READMEs, `.obsidian/`) | ✅ | — |
| `.gitignore`, `pyproject.toml`, `uv.lock` | ✅ | — |
| `tasks/PENDENCIAS.md`, `memory/*`, `1_task.md`, `3_task.md`, `tasks.md`, `1_task_verification.md` | ✅ | pendências só acrescentadas, no formato pedido |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

1. **`src/mercado/vault/nota.py:50-52`: uma cerca de fechamento mais longa que a de abertura não fecha o bloco de código.** `(?P=cerca)` exige uma cerca exatamente igual à de abertura. O CommonMark (e o Obsidian) aceitam uma cerca de fechamento do mesmo caractere com comprimento *maior ou igual*. Reproduzi assim: `extrair_links("````\n[[a]]\n`````\n[[b]]")` devolve `[]`, quando deveria devolver `[b]`. Assim, o bloco "vaza" até o fim do arquivo e os links depois dele somem, o que na Tarefa 2.0 esconderia links quebrados ou órfãos. É raro em notas reais. Correção: aceitar uma cerca de fechamento mais longa, com o mesmo caractere, e acrescentar um teste:
   ```python
   _BLOCO_CODIGO = re.compile(
       r"^[ \t]{0,3}(?P<cerca>(?P<c>[`~])(?P=c){2,})[^\n]*\n.*?(?:^[ \t]{0,3}(?P=cerca)(?P=c)*[ \t]*$|\Z)",
       re.M | re.S,
   )

   def test_cerca_de_fechamento_mais_longa_fecha_o_bloco() -> None:
       assert [lk.alvo for lk in extrair_links("````\n[[a]]\n`````\n[[b]]")] == ["b"]
   ```

2. **`src/mercado/vault/nota.py:121-124`: `[[.md]]` produz `Link(alvo="")`.** O teste de alvo vazio (`_limpar`) roda **antes** de `removesuffix(".md")`. Por isso um alvo que é só `.md` passa pelo filtro e vira um link com nome vazio. A integridade o relataria como "link quebrado para ''". Correção: tirar o `.md` antes do teste de vazio, deixando um único ponto de decisão:
   ```python
   alvo = _limpar(m.group("alvo"))
   alvo = alvo.removesuffix(".md") if alvo else None
   if not alvo:  # `[[#seção]]` (própria nota), `[[ ]]` ou `[[.md]]`
       continue
   ```
   Teste: `assert extrair_links("[[.md]]") == []`.

## ✅ Pontos positivos

- As correções das quatro rodadas foram aplicadas de forma completa e sem efeitos colaterais. O código ficou menor e mais consistente a cada rodada, não maior.
- A separação entre leitura bruta (`Nota.meta`/`Nota.erro`) e validação (`validar_nota`) permite que a integridade da Tarefa 2.0 relate todos os problemas, e não só o primeiro.
- A leitura aguenta bem os casos difíceis: `safe_load` (via `YAMLHandler`), BOM, CRLF, arquivo fora de UTF-8, frontmatter sem fechamento ou que não é um mapeamento, e nomes em NFD normalizados para NFC (inclusive na detecção de duplicados).
- O schema é estrito onde a integridade temporal depende disso: datas `strict` (sem coerção de `2015` nem de datetime), `extra="forbid"`, `Periodo`/`Vigencia` ordenados, Lição só do Treino (ADR 0002), e o Lote de bootstrap `estrutura-000` documentado.
- Os testes de integração validam o `knowledge/` real: 1 clique do mapa raiz para todo MOC, todos os links resolvem, mapas sem anos nem tickers, e modelos instanciados que passam pelo schema do tipo depois de preenchidos.
- As divergências entre PRDs (formato da Lição e do Diário) estão em `PENDENCIAS.md`, não foram decididas em silêncio.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (nenhuma leitura de mercado; Lição só do Treino; `_evidencia/` ignorada; mapas sem anos nem tickers) |
| Techspec e ADRs | ✅ (`links` como `tuple`, coerente com `frozen`; divergências em PENDENCIAS) |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida) |
| Qualidade do código Python | ✅ (dois desvios pequenos no extrator de wikilinks) |
| Segurança | ✅ (`safe_load`; sem rede, credenciais nem agentes) |
| Testes | ✅ (unidade + integração com o Vault real; faltam só os testes dos dois casos de borda) |

## Verificações executadas

- `uv run pytest -q` → `563 passed, 1 deselected in 73.52s`
- `uv run ruff check .` → `All checks passed!`
- `uv run ruff format --check src tests` → `52 files already formatted`
- `uv run mypy src` → `Success: no issues found in 28 source files`
- Teste manual: `extrair_links("[[.md]]")` → `[Link(alvo='', ...)]`; `extrair_links("````\n[[a]]\n`````\n[[b]]")` → `[]`
- `git status` / `git diff`: conferi todas as mudanças do working tree

## Recomendações

1. Corrigir os dois desvios do extrator de wikilinks (menores 1 e 2), cada um com o seu teste. São mudanças de poucas linhas e evitam falsos positivos/negativos na integridade da Tarefa 2.0.

## Veredito

**APPROVED.** Não há problema crítico nem maior, e a Approval Bar thermo-nuclear está atendida. Restam dois desvios menores, não bloqueantes, em casos de borda do extrator de wikilinks.
