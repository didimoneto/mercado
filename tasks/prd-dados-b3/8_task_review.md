# Review: Task 8 - Qualidade — checks, relatório, Base apta e conferência com Yahoo

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-10
**Task file**: 8_task.md
**Status**: APPROVED
**Rodada de review**: 4 (rodada 1: CHANGES REQUESTED; rodadas 2 e 3: APPROVED WITH OBSERVATIONS)

## Resumo

Todos os achados da rodada 3 foram corrigidos, e os que tinham risco ganharam teste:

| Rodada 3 | Situação | Onde |
|---|---|---|
| M1, regra de emissor duplicada em SQL (`left(ticker, 4)`) | ✅ resolvido | `regras.classes.PADRAO_EMISSOR_DO_TICKER` é público e `expr_emissor_do_ticker` usa esse padrão. `checks.emissores_sem_proventos` usa `regexp_extract`/`regexp_matches` com o mesmo padrão (`checks.py:589-603`). Há um teste novo, `test_ticker_fora_do_lote_padrao_nao_vira_emissor_sem_proventos` (XPTO3B) |
| m1, literal `"cvm_versoes"` | ✅ resolvido | `FONTE as FONTE_CVM_VERSOES` (`checks.py:36, 646`) |
| m2, `executar_qualidade` longa | ✅ resolvido | `_manifesto` e `_conferencia` foram extraídos (`execucao.py:162-194`), e `_conferencia` tem um único `if obter_yahoo is None: return None` |
| m3, os dois sentidos de `ResultadoConferencia.erro` | ✅ resolvido | o comentário do campo agora diz "Yahoo indisponível ou tabelas fora da base" (`conferencia_yahoo.py:63`) |
| m4, `brutos_vigentes` calculado duas vezes e o nome `vigentes` | ✅ resolvido | `linhas` e `brutos` são calculados uma vez em `execucao`, e `downloads_por_fonte(manifesto, brutos, raw_dir)` recebe esses valores. Resta um resíduo nos checks (m1 abaixo) |
| m5, `feriados.yaml` malformado | ✅ resolvido | `yaml.YAMLError` vira `ValueError` (`calendario.py:84`), com o teste `test_carregar_feriados_com_yaml_invalido_levanta_value_error` |
| m6, cópia de "pid + replace" em `materializar` | ✅ resolvido | `_reaproveitar` usa `gravar_atomico`. `grep getpid src` só encontra `arquivos.py` |
| m7, caixas de `8_task.md` | ✅ resolvido | estão todas marcadas, e a 8.6 registra a delegação de `carregar`/`atualizar` para a 9.7 |

Reli por inteiro todos os arquivos do diff (`checks.py`, `execucao.py`, `conferencia_yahoo.py`, `relatorio.py`, `formato.py`, `estado.py`, `fontes/yahoo_conferencia.py`, os trechos novos de `armazem.py`, `base_em.py`, `problemas.py`, `config.py`, `cli.py`, `classes.py`, `calendario.py`, `arquivos.py`, `vault/estado_lote.py` e `vault/materializar.py`), e também a lista de testes. Não encontrei nenhum problema crítico nem maior. Ficaram três observações menores de estrutura, nenhuma bloqueante. A suíte, o lint, o format e o mypy passam.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/qualidade/checks.py` (novo, 870 l.) | ✅ | m1, m3 |
| `src/mercado/qualidade/execucao.py` (novo, 258 l.) | ✅ | m1, m2 |
| `src/mercado/qualidade/conferencia_yahoo.py` (novo, 158 l.) | ✅ | — |
| `src/mercado/qualidade/relatorio.py` (novo, 227 l.) | ✅ | — |
| `src/mercado/qualidade/formato.py` (novo) | ✅ | — |
| `src/mercado/qualidade/estado.py` | ✅ | — |
| `src/mercado/fontes/yahoo_conferencia.py` (novo, só o adaptador) | ✅ | — |
| `src/mercado/arquivos.py` (`gravar_atomico`) | ✅ | — |
| `src/mercado/cli.py` (`dados qualidade`) | ✅ | — |
| `src/mercado/config.py`, `config/dados.yaml` | ✅ | — |
| `src/mercado/pit/base_em.py` (`particoes_conferidas` público) | ✅ | — |
| `src/mercado/raw/armazem.py` (`ler_manifesto`, `brutos_vigentes`, `por_fonte`, `falhas_pendentes`) | ✅ | — |
| `src/mercado/problemas.py` (`contagem`) | ✅ | — |
| `src/mercado/regras/classes.py`, `src/mercado/regras/calendario.py` | ✅ | — |
| `src/mercado/vault/estado_lote.py`, `src/mercado/vault/materializar.py` (usam `gravar_atomico`) | ✅ | — |
| `pyproject.toml` | ✅ | — |
| `tests/**` da tarefa (fakes, unit, integração, rede, fixtures) | ✅ | — |
| `tasks/PENDENCIAS.md`, `techspec.md`, `tasks.md`, `8_task.md`, `9_task.md`, `memory/*` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **m1. O resumo do armazém ainda é derivado do manifesto em três lugares** (`checks.py:646`, `checks.py:768-779`, `checks.py:137-139`). A rodada 3 passou a calcular `brutos` uma vez em `execucao`, mas o `Contexto` continua recebendo só o manifesto bruto. Por isso o check `downloads` recalcula `brutos_vigentes(ctx.manifesto)` e `brutos_ausentes(...)`, o que faz um `stat` em todos os brutos, repetido depois por `downloads_por_fonte`. `falhas_pendentes` roda três vezes (em `downloads`, `versoes_cvm` e `downloads_por_fonte`). O custo é trivial (214 linhas no manifesto real; `check downloads` leva 0,00 s), mas são três cópias do mesmo levantamento. Uma mudança futura em uma delas, por exemplo um sha256 na conferência rápida, pode deixar as outras divergentes. Correção (code judo): `execucao` monta uma vez um `ResumoArmazem(brutos, falhas, ausentes)`, ou o próprio `ManifestoIndisponivel`, e o passa no lugar de `Contexto.manifesto`. `downloads`, `versoes_cvm` e `downloads_por_fonte` passam a só ler esse resumo, e `brutos_ausentes` sai dos checks.
- **m2. `_conferencia` devolve o tempo por parâmetro de saída** (`execucao.py:175-194`). Ela recebe `tempos: dict` e `relogio` só para escrever `tempos["conferencia_yahoo"]`, enquanto todas as outras etapas são cronometradas no corpo de `executar_qualidade`. Correção: cronometrar a chamada no próprio `executar_qualidade`, como já é feito em `levantamentos` e em `BaseEm(D).precos()`. Outra opção é `_conferencia` devolver `(resultado, segundos | None)`. Assim a função fica pura.
- **m3. `checks.py` está com 870 linhas e a 9.0 vai acrescentar checks** (por exemplo `comparar_com_csv` e as amostras das versões CVM). Ainda está abaixo de 1k e está bem organizado em seções. Mesmo assim, vale transformar em pacote `qualidade/checks/` (`calendario`, `precos`, `proventos`, `cvm`, `armazem`, com `CHECKS` no `__init__`) antes que a 9.0 passe desse limite, e não depois. Fica como follow-up registrado. Não bloqueia esta tarefa.

## ✅ Pontos positivos

- O M1 foi corrigido no lugar certo: o padrão público em `mercado.regras.classes` é a única fonte da convenção de emissor, tanto para o Polars quanto para o DuckDB (RE2), e há teste do caso que divergia.
- `executar_qualidade` ficou com a sequência dos passos do docstring. Os ramos do manifesto e do Yahoo estão em funções pequenas com retorno explícito, sem `if` aninhado.
- `gravar_atomico` é o único helper de escrita atômica em `src`, com pid no temporário e limpeza em caso de falha.
- A estrutura se manteve das rodadas anteriores: `CheckPorConsulta` declarativo, `Protocol` `Check`, tupla `CHECKS` com nomes únicos e grafo de dependências acíclico (`fontes ← qualidade.conferencia_yahoo ← checks/execucao`).
- Integridade e determinismo: toda leitura de dado passa por `BaseEm(último pregão)`. O schema é conferido só pelos metadados, e o crítico vale só para a tabela afetada. O Yahoo nunca é gravado. Relógio e cronômetro são injetados, o sorteio usa semente em texto, há snapshot do relatório e o estado é gravado por último, com teste de falha real.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ (`carregar`/`atualizar` com o código de saída ficaram para a 9.7, registrado em `8_task.md` e `9_task.md`) |
| Qualidade estrutural (thermo-nuclear) | ✅ (nenhuma regressão estrutural; nenhum arquivo passa de 1k linhas; regras de mercado em `mercado.regras`; m1–m3 menores) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ (Yahoo nunca gravado; `except Exception` só na fronteira do yfinance; manifesto aberto só para leitura) |
| Testes | ✅ (1648 passando; +2 desde a rodada 3: XPTO3B e YAML malformado) |

## Verificações executadas

- `uv run pytest -q`: **1648 passed, 25 deselected in 298.92s** (rodada 3: 1646)
- `uv run ruff check .`: All checks passed!
- `uv run ruff format --check src tests`: 212 files already formatted
- `uv run mypy src`: Success: no issues found in 80 source files
- `grep -rn getpid src`: só `src/mercado/arquivos.py:22`
- Leitura de `data/mercado.duckdb` (somente leitura): o manifesto tem 214 linhas e 210 caminhos. Na seção de tempos de `data/qualidade/20261010T205323Z.md`, `check downloads` leva 0,00 s e o total é 19,31 s (12,80 s da conferência com o Yahoo).
- Não rodei `-m llm` nem `-m rede`. O teste de rede do Yahoo e a execução real (saída 2, esperada; PENDENCIAS #8) aparecem como passando em `8_task_verification.md`.

## Recomendações

1. m1 e m2: fazer quando a 9.7 mexer em `executar_qualidade`, que passa a receber o manifesto e os problemas da carga.
2. m3: decompor `checks.py` em pacote antes de acrescentar os checks da 9.0.

## Veredito

**APPROVED.** As oito observações da rodada 3 (M1 e m1–m7) foram resolvidas, e as que tinham risco têm teste. A suíte, o lint, o format e os tipos passam. Não há problema crítico nem maior. A Approval Bar thermo-nuclear está atendida: não há regressão estrutural, arquivo acima de 1k linhas, ramificação ad hoc, wrapper desnecessário nem duplicação de helper canônico. As três observações menores que restam são follow-ups para a 9.0.
