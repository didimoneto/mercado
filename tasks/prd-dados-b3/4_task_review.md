# Review: Task 4 - Proventos, preço ajustado sob demanda e índices

**Reviewer**: AI Code Reviewer (rodada 4)
**Date**: 2026-10-10
**Task file**: 4_task.md
**Status**: CHANGES REQUESTED

## Resumo

Rodada 4. O foco foram as correções dos menores da rodada 3 (m9, m10, m11). Reli inteiros `src/mercado/fontes/b3_indices.py` e `src/mercado/raw/armazem.py`, além dos testes novos de `tests/unit/fontes/test_b3_indices.py` e `tests/unit/raw/test_armazem.py`. O restante do working tree da tarefa (proventos, ajuste, SQL, `BaseEm`, regras, tabelas) não mudou desde a rodada 3, que o aprovou.

O que está bem:

- m9 e m10 foram corrigidos de forma limpa.
- A suíte passa, e ruff, format e mypy estão limpos.

O que bloqueia: a correção do m11 abriu uma regressão (M5, maior). Quando a cópia sem data de um **ano fechado** é inválida, `disponiveis()` passa a usar a última cópia datada daquele ano. O ano é então regravado sem os últimos pregões, sem nenhum registro em `ResumoIndices.erros`, e a cópia inválida nunca volta a ser pendente. Resultado: um buraco permanente e silencioso no fim do ano. Antes da rodada 3, esse mesmo caso aparecia em `ResumoIndices.erros`. Confirmei o comportamento com um teste descartável (descrito abaixo), e nenhum teste da suíte cobre o caso.

### Correções da rodada 3, conferidas no código

| Item | Situação | Onde |
|---|---|---|
| m9: seleção da cópia em dois lugares | ✅ Corrigido. `selecionar_copias` foi apagada. `normalizar` usa os brutos recebidos e levanta `ValueError` se houver mais de uma cópia por (índice, ano). Teste: `test_normalizar_recusa_mais_de_uma_copia_por_ano`. | `b3_indices.py:213-223` |
| m10: `ok_conferido(datado=True)` aceitava relógio sem fuso | ✅ Corrigido. `Armazem._momento()` agora é usado por `obter` e por `ok_conferido`. Teste: `test_ok_conferido_datado_recusa_relogio_sem_fuso`. | `armazem.py:175, 204-209, 246-247` |
| m11: cópia fora do formato bloqueava o ano corrente | ⚠️ Corrigido para o ano corrente (`test_disponiveis_pula_copia_fora_do_formato`, `test_disponiveis_sem_copia_valida_devolve_a_que_vale_no_disco`). Para o ano fechado, introduziu M5. | `b3_indices.py:194-211` |

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/fontes/b3_indices.py` (274 l.) | ⚠️ | M5, m12 |
| `src/mercado/raw/armazem.py` (398 l.) | ✅ | — |
| `src/mercado/fontes/b3_proventos.py` (752 l.), `b3_proventos_brutos.py`, `b3_json.py` | ✅ (sem mudança desde a rodada 3) | — |
| `src/mercado/regras/*`, `src/mercado/derivados/*`, `src/mercado/pit/base_em.py`, `src/mercado/tabelas/*`, `config.py`, `config/dados.yaml` | ✅ (sem mudança desde a rodada 3) | — |
| `tests/unit/fontes/test_b3_indices.py`, `tests/unit/raw/test_armazem.py` | ⚠️ | M5 (falta teste do ano fechado) |
| demais testes, fixtures, docs, `techspec.md`, `9_task.md`, `PENDENCIAS.md` | ✅ | — |

Nenhum arquivo passa de 1.000 linhas.

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

- **M5. Fallback silencioso e permanente quando a cópia de um ano fechado é inválida.** Fica em `src/mercado/fontes/b3_indices.py:194-211`, no `_copia_que_vale`, e em `pendentes` (`:155-162`).

  O cenário:

  1. Em 30/12/2025 é baixada a cópia datada de 2025, válida.
  2. Em 02/01/2026 é baixada a cópia sem data de 2025, o ano fechado, e ela vem como HTML de erro com HTTP 200.
  3. `_copia_que_vale` pula essa cópia com um `log.warning` e usa a datada de 30/12. Dela só entram os pregões anteriores a 30/12.
  4. `carregar_indices` regrava 2025 sem 30/12 e 31/12 e devolve `erros == {}`.
  5. `pendentes` usa `tem_ok(..., datado=False)`, e o bruto inválido está "ok" no manifesto. Por isso ele nunca é baixado de novo.

  O resultado é um buraco permanente nos últimos pregões do ano, visível só num warning de log. Reproduzi com um teste descartável: `carregar_indices(..., date(2026, 1, 2))` devolveu `erros {} gravados [2025, 2026]`, e `pendentes(date(2026, 1, 2))` não trouxe `IBOV/2025.json`. Antes da rodada 3, o mesmo caso ia para `ResumoIndices.erros[2025]`.

  É o padrão que a Approval Bar condena: um fallback silencioso escondendo um invariante. O invariante aqui é "o ano fechado vem da cópia completa".

  **Correção** (a mais simples): restringir o fallback ao ano corrente. Para um ano fechado, a única cópia que vale é a sem data. Se ela estiver no disco e for inválida, devolva-a para que `normalizar` falhe e o ano vá para `ResumoIndices.erros`, como antes. As datadas de um ano fechado nunca são lidas. Isso apaga casos em vez de criar outros. Por exemplo, em `_copia_que_vale`:

  ```python
  ordem = sorted(copias, key=_prioridade)
  if ordem[0].dia is None:  # ano fechado: só a cópia completa vale; inválida -> erro visível na carga
      ordem = ordem[:1]
  ```

  A alternativa é manter o fallback, mas registrar a cópia pulada num campo de `ResumoIndices` (por exemplo `copias_invalidas`) e fazer `pendentes` tratar como pendente a cópia sem data inválida.

  Qualquer que seja a escolha, falta o teste `test_ano_fechado_com_copia_invalida_vai_para_erros`: cópia datada válida e cópia sem data em HTML, com a asserção de que `resumo.erros` tem o ano.

### 🟢 Menores

- **m12.** `src/mercado/fontes/b3_indices.py:16-17`: a docstring do módulo diz que vale a cópia do ano fechado e, "sem ela (ou se ela sumiu do disco ou está fora do formato)", a datada mais recente. Ela documenta exatamente o comportamento de M5. Atualizar junto com a correção. Se o fallback ficar restrito ao ano corrente, a frase fica mais curta.

## ✅ Pontos positivos

- m9 apagou uma função inteira (`selecionar_copias`). A regra de qual cópia vale ficou num lugar só, e `normalizar` passou a ter um contrato explícito, que falha alto em caso de erro de uso.
- `_momento()` é o tipo de helper que se paga: uma validação de invariante usada pelos dois pontos que dependem do dia local.
- `_copia_que_vale` é curto e simétrico com `B3ProventosFonte._copia_que_vale`. O problema de M5 está na política para o ano fechado, não na forma do código.
- A integridade ponto-no-tempo segue intacta: o preço ajustado só usa as relações filtradas de `BaseEm(D)`, `liberado_em` vem de `regras.liberacao` e o anti-lookahead cobre `proventos` e `indices`.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ⚠️ (M5: fallback silencioso que esconde um invariante) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ⚠️ (o caso do ano fechado com cópia inválida não tem teste) |

## Verificações executadas

- `uv run pytest -q`: **1006 passed, 7 deselected** em 114,2 s
- `uv run ruff check .`: All checks passed!
- `uv run ruff format --check src tests`: 118 files already formatted
- `uv run mypy src`: Success: no issues found in 40 source files
- Teste descartável para reproduzir M5, com `armazem_falso`: cópia datada de 30/12/2025 válida e cópia sem data de 2025 em HTML. Resultado: `erros {}`, 2025 regravado com 1 linha, e o ano fora de `pendentes`. O arquivo foi apagado depois da execução.
- Testes `-m rede` e `-m llm` não foram executados.

## Recomendações

1. Corrigir M5 restringindo o fallback ao ano corrente (o caminho recomendado) e adicionar o teste do ano fechado.
2. Ajustar a docstring do módulo (m12).

## Veredito

**CHANGES REQUESTED.** Não há problema crítico. A correção do m11 introduziu uma regressão maior: com a cópia de um ano fechado inválida, os últimos pregões do ano somem de forma silenciosa e permanente, e isso não tem teste. A correção é pequena e apaga caminhos de código. Depois dela, a tarefa está pronta para aprovação.
