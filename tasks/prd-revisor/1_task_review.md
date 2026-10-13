# Review: Task 1 - Seleção estatística de Versões (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-13
**Task file**: 1_task.md
**Status**: APPROVED

## Resumo

A rodada 4 confere as correções dos quatro achados menores da rodada 3 e revisa de novo todo o working tree da tarefa:

- `mercado.revisor.selecao` (puro, 316 linhas);
- `mercado.revisor.contador` (140 linhas);
- `mercado.revisor.modelos` e `mercado.revisor.config` com `config/ciclo.yaml`;
- `backtest.metricas.DESVIO_NULO` público;
- o builder `tests/fixtures/metricas_sinteticas.py` e a delegação em `test_dashboard`;
- techspec, memória, tasks e `PENDENCIAS.md`.

Todas as correções da rodada 3 foram aplicadas e conferidas:

- **m1 (r3)**: o desvio do excesso é calculado uma vez só e usado na guarda e no Sharpe
  (`src/mercado/revisor/selecao.py:189-192`).
- **m2 (r3)**: `ContagemTentativas.variancia` usa `statistics.variance`, e o numpy saiu de `contador.py`
  (`contador.py:66-69`). A guarda `_exigir_carga` em `contagem()` ficou, com um comentário que justifica a redundância
  pela mensagem de domínio (`contador.py:95`).
- **m3 (r3)**: `memory/task_1.md`, em "Arquivos e Superficies Afetadas", cita `metricas_sinteticas.py`, `contador.py`,
  `modelos.py` e `test_contador.py`.
- **m4 (r3)**: `MEMORY.md` tem o Handoff "Modelos novos do revisor herdam `revisor.modelos.ModeloRevisor`" e o
  "Estado Atual" completo.

Não há problema crítico nem maior. A Approval Bar thermo-nuclear está atendida:

- nenhuma regressão estrutural;
- nenhum arquivo perto de 1k linhas;
- nenhum branching ad hoc em fluxo compartilhado (fora do pacote, a única mudança em `src` é `_DESVIO_NULO` →
  `DESVIO_NULO`, sem mudar comportamento);
- nenhum wrapper, cast ou opcionalidade gratuita;
- a lógica está na camada certa (`excesso_diario` reusa `retornos_diarios`/`cdi_diario`, e `DESVIO_NULO` e
  `PREGOES_POR_ANO` vêm de `backtest.metricas`);
- nenhuma simplificação dramática visível que tenha sido perdida.

Ficam três observações menores, todas não bloqueantes.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/revisor/selecao.py` (novo, 316 l.) | ✅ | m2 (nota para a Tarefa 6) |
| `src/mercado/revisor/contador.py` (novo, 140 l.) | ✅ | — |
| `src/mercado/revisor/modelos.py` (novo, 10 l.) | ✅ | — |
| `src/mercado/revisor/config.py` (novo, 100 l.) | ✅ | (m6 da rodada 1: decisão do usuário, pendência registrada) |
| `src/mercado/revisor/__init__.py` (novo) | ✅ | — |
| `config/ciclo.yaml` (novo) | ✅ | — |
| `src/mercado/backtest/metricas.py` (`DESVIO_NULO` público) | ✅ | — |
| `tests/unit/revisor/test_selecao.py` (novo, 361 l.) | ✅ | — |
| `tests/unit/revisor/test_contador.py` (novo, 106 l.) | ✅ | — |
| `tests/unit/revisor/test_config_ciclo.py` (novo, 79 l.) | ✅ | — |
| `tests/integracao/revisor/test_selecao_rodadas_brinquedo.py` (novo, 117 l.) | ✅ | — |
| `tests/fixtures/metricas_sinteticas.py` (novo, 102 l.) | ✅ | — |
| `tests/unit/backtest/test_dashboard.py` (delegação ao builder) | ✅ | m3 |
| `tasks/prd-revisor/techspec.md` | ✅ | — |
| `tasks/prd-revisor/memory/task_1.md`, `MEMORY.md`, `1_task.md`, `tasks.md`, `PENDENCIAS.md` | ✅ | m1 |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**m1. `memory/task_1.md` acumula notas superadas em camadas** (`tasks/prd-revisor/memory/task_1.md`).
As seções de review (rodadas 1 a 3) foram anexadas ao fim, e algumas notas antigas ficaram em cima sem correção. Três
exemplos:

- "Decisoes Importantes" diz que o bootstrap usa os padrões "quando os argumentos são None". Hoje o parâmetro é
  `cfg: CfgBootstrap | None`.
- A nota "m2" descreve `tentativas`/`variancia`/`alerta` como `@computed_field`. A rodada 2 trocou por `@property` e
  diz "substitui a nota do m2 acima".
- O primeiro "Pronto para Proxima Execucao" chama `registrar_na_validacao(carga_id=, ...)` sem `caminho`. Há um
  segundo bloco que o substitui.

As Tarefas 2–6 leem esse arquivo primeiro, e o leitor tem de reconciliar as camadas sozinho.

*Correção*: consolidar `task_1.md` no estado atual, reescrevendo "Decisoes Importantes" e "Pronto para Proxima
Execucao" com as assinaturas reais. O histórico das rodadas pode ficar resumido numa linha por rodada, ou só no
`1_task_verification.md`.

**m2. (Nota para a Tarefa 6) Dois padrões repetidos em `selecao.py`** (`selecao.py:110-128,131-136,291-316`).

- A checagem "Split errado → `MetricasIncomparaveis`" aparece em `_exigir_validacao` e duas vezes em `alerta_teste`.
- O padrão "lista `motivos` → `aprovado`/`alerta = bool(motivos)`" aparece em `_veredito` e em `alerta_teste`.

Hoje são só duas ocorrências e o código é legível, então não bloqueia.

*Correção*: se a Tarefa 6 acrescentar mais uma regra (estagnação, teto de iterações), extrair antes um helper
`_exigir_split(m, split, papel)`. Os limiares podem virar uma lista de `(condição, motivo)` avaliada num lugar só.

**m3. `test_dashboard._metricas` passa `split`/`inicio`/`fim`/`pregoes` fixos e também `**trocas`**
(`tests/unit/backtest/test_dashboard.py:52-54`).
Uma chamada futura como `_metricas(split="validacao")` ou `_metricas(pregoes=10)` quebra com
`TypeError: got multiple values for keyword argument`. Isso não acontece hoje: nenhum chamador passa essas chaves
(linhas 300, 310, 315-316, 409).

*Correção*: ler esses campos de `trocas` com padrão.

```python
def _metricas(**trocas: Any) -> Metricas:
    trocas["custos_ir"] = {"custos": "12.34", **trocas.get("custos_ir", {})}
    periodo = {"split": "treino", "inicio": "2020-01-02", "fim": "2020-02-03", "pregoes": 4}
    return metricas(1.25, 0.1, **(periodo | trocas))
```

## ✅ Pontos positivos

- **A separação puro/estado está correta e explícita**:
  - `selecao.py` só toca o disco para ler a config padrão.
  - `contador.py` concentra o arquivo, o contrato, a idempotência e a gravação atômica (`gravar_atomico`), e só grava
    quando o contador mudou.
  - O padrão `ARQUIVO_CONTADOR` existe num único ponto de entrada, keyword-only.
- **Contrato coerente por construção**: `ContagemTentativas` deriva N, variância e alerta dos Sharpes, e o dump volta
  pelo validate.
- **Uma fonte por conceito**:
  - `DESVIO_NULO` e `PREGOES_POR_ANO` vêm do `backtest.metricas`.
  - `excesso_diario` reusa as funções canônicas.
  - O 20% do `ciclo.yaml` fica travado em `LIMITE_DRAWDOWN`.
  - Há um builder único de `Metricas` nos testes.
- **Fronteiras e exemplo publicado**:
  - O DSR reproduz o exemplo do artigo (SR0 0,1132; DSR 0,9004).
  - As fronteiras +0,09/+0,10 (inclusive `1,20 − 1,10` em float) e DD 20,0%/20,1% são testadas na candidata, na
    Promoção e no alerta do Teste.
- **Integridade (ADR 0002)**:
  - Os critérios recusam Splits errados e períodos diferentes.
  - `excessos_pareados` recusa datas diferentes.
  - O bootstrap é determinístico pela semente, sem relógio nem LLM.
  - A anonimizada só informa a contaminação.
- **Teste integrado sobre Rodadas gravadas e lidas de volta**: prova que `excesso_diario` reproduz o `metricas.json` com
  rel 1e-9 e exercita o contador e o DSR num arquivo em `tmp_path`.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ (techspec atualizada; m6/m7 da rodada 1 com o usuário em `PENDENCIAS.md`) |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ✅ (m3 é robustez de helper de teste) |

## Verificações executadas

- `uv run pytest -q -p no:cacheprovider tests/unit/revisor tests/integracao/revisor tests/unit/backtest/test_dashboard.py`:
  **126 passed in 7.45s**.
- `uv run ruff check src tests`: All checks passed!
- `uv run ruff format --check` (arquivos da tarefa): 12 files already formatted.
- `uv run mypy`: Success: no issues found in 179 source files.
- `grep -rn "_DESVIO_NULO\|metricas_revisor" src tests docs`: nenhuma ocorrência.
- `git check-ignore src/mercado/revisor/__pycache__`: ignorado, então os `.pyc` não entram no commit.
- `uv run pytest -q -p no:cacheprovider` (suíte inteira): **6 failed, 3256 passed, 40 deselected in 941.23s**.
  As 6 falhas são idênticas às do baseline e da rodada 3, todas do Vault real (pendências `[backtest #1]`/`[backtest #9]`):
  - `test_vault_materializar_temporal.py::test_propriedade_copia_nao_menciona_nota_oculta`
  - `test_vault_materializar_temporal.py::test_vault_real_materializa`
  - `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-13]`

  A tarefa não causou regressão.
- Depois da suíte, `ls validacao/` mostra que a pasta não existe: nenhum teste gravou o `contador.json` real.
  O `git status` mostra só os arquivos da tarefa.

## Recomendações

1. m1 antes de iniciar a Tarefa 2, porque a memória é a primeira coisa que a próxima execução lê.
2. m2 quando `selecao.py` for tocado na Tarefa 6.
3. m3 quando o `test_dashboard` for tocado de novo.
4. As pendências m6/m7 (`[prd-revisor #1]` em `PENDENCIAS.md`) continuam com o usuário e não bloqueiam esta tarefa.

## Veredito

**APPROVED.** Todos os requisitos e critérios de sucesso da Tarefa 1.0 estão atendidos, as correções da rodada 3 foram
aplicadas sem efeito colateral, e a suíte não tem regressão. Não há problema crítico nem maior, e a Approval Bar
thermo-nuclear está atendida. Os três achados menores são de higiene (memória em camadas, nota preventiva para a
Tarefa 6, robustez de um helper de teste).
