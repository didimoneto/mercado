# Review: Task 8 - Dashboard HTML por Rodada e comparativo (rodada de review 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-11
**Task file**: 8_task.md
**Status**: APPROVED

## Resumo

A rodada 4 confere as correções dos três menores da rodada 3 e revê de novo todo o working tree da tarefa.

- **n1 (redundâncias em `marcar_rodadas`): corrigido.** O `except` agora é `(ValueError, OSError,
  pl.exceptions.PolarsError)`, com um comentário explicando que `RodadaIlegivel` e `UnicodeDecodeError` são
  `ValueError`. A checagem dupla de `is_file()` saiu: `marcar_rodadas` chama só `dashboard.precisa_refazer(diretorio,
  suspeita)`. Um teste novo cobre o "sem dashboard não há o que refazer".
- **n2 (`chr(10)`): corrigido.** O código usa `"\n".join(nomes)` e o hash é o mesmo.
- **n3 (drawdown com pico ≤ 0): corrigido.** A docstring de `metricas.drawdown` documenta o caso, e
  `test_drawdown_com_pico_nao_positivo_e_zero_e_sem_duracao` o trava.

Não há problema crítico nem maior. A Approval Bar thermo-nuclear continua atendida: não há regressão estrutural nem
code judo óbvio que tenha ficado de fora, e todo arquivo está abaixo de 1k linhas (o maior é `cli.py`, com 761). Ficam
duas observações menores, sobras da própria correção do n1, e nenhuma delas bloqueia.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/backtest/relatorio/dashboard.py` (novo, 285 l.) | ✅ | r1 |
| `src/mercado/backtest/relatorio/pagina.py` (novo, 313 l.) | ✅ | — |
| `src/mercado/backtest/relatorio/figuras.py` (novo, 106 l.) | ✅ | — |
| `src/mercado/backtest/relatorio/comparativo.py` (novo, 103 l.) | ✅ | — |
| `src/mercado/backtest/relatorio/artefatos.py` (novo, 86 l.) | ✅ | — |
| `src/mercado/backtest/relatorio/trades.js` (novo, 98 l.) | ✅ | — |
| `src/mercado/backtest/relatorio/__init__.py` | ✅ | — |
| `src/mercado/backtest/metricas.py` (437 l.) | ✅ | — |
| `src/mercado/backtest/sanidade.py` (550 l.) | ✅ | — |
| `src/mercado/backtest/persistencia.py` (441 l.) | ✅ | — |
| `src/mercado/cli.py` (761 l.) | ✅ | — |
| `pyproject.toml` / `uv.lock` (plotly 7.1.0 e override do mypy) | ✅ | — |
| `tests/unit/backtest/test_dashboard.py`, `tests/unit/backtest/test_metricas.py` | ✅ | — |
| `tests/integracao/backtest/test_backtest_dashboard.py` | ✅ | r2 |
| `tests/integracao/backtest/test_backtest_cli.py`, `test_backtest_referencia.py` | ✅ | — |
| `tasks/prd-backtest/{techspec,tasks,8_task}.md` e a memória | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **r1. `dashboard.dashboard_em_dia` e `dashboard.precisa_refazer` (linhas 276–285) são o mesmo predicado, com o
  operador invertido. Além disso, `dashboard_em_dia` ficou só para os testes.**
  - As duas funções repetem `arquivo = diretorio / ARQUIVO_DASHBOARD; arquivo.is_file() and
    suspeita_no_dashboard(arquivo) ==/!= (suspeita or "")`.
  - O código de produção (`sanidade.marcar_rodadas`) chama só `precisa_refazer`.
  - A docstring do módulo (linhas 10–11) e a de `META_SUSPEITA` (linhas 54–55) ainda dizem que a sanidade decide por
    `dashboard_em_dia`, o que não é mais verdade.

  *Correção:* apagar `dashboard_em_dia`. Os testes podem afirmar direto `d.suspeita_no_dashboard(arquivo) == motivo`
  (e `!=` / `is None`) e `d.precisa_refazer(...)`. As duas docstrings passam a citar `precisa_refazer`. Se a função
  ficar por ser "API externa", então `precisa_refazer` deve ser escrita sobre ela, sem repetir o corpo.
- **r2. `test_sanidade_reprovada_poe_a_suspeita_em_destaque_no_dashboard` (linhas 126–135 de
  `test_backtest_dashboard.py`) monta à mão o mesmo `ResultadoSanidade` que o helper `_reprovada` (linhas 144–155)
  devolve.** *Correção:* usar `reprovada = _reprovada(gravada)` e mover o helper para antes do primeiro uso.

## ✅ Pontos positivos

- **A correção do n1 removeu código em vez de mover.** A marcação ficou com um único predicado (`precisa_refazer`)
  dentro do `try`, e o `except` ficou mínimo, com a razão escrita.
- **O caso degenerado do drawdown tem contrato explícito.** A docstring e o teste fixam que, com pico ≤ 0, o resultado
  é 0, sem pico/vale e sem duração. Antes era um `DivisionByZero` latente; agora é um comportamento definido.
- **Continuam valendo os ganhos das rodadas anteriores:**
  - séries canônicas em `metricas` (`serie_drawdown`, `serie_cdi`, `normalizar_benchmark`, `serie_exposicao`), de modo
    que o fim de cada curva é o número do `metricas.json` por construção (há teste);
  - uma família só de figuras para 1 ou N Rodadas;
  - `trades.js` estático, com os dados entrando por `textContent`;
  - guarda de referências externas aplicada em `documento`;
  - `ler_metas` como inverso de `documento(..., metas=)`;
  - isolamento de falha na marcação, com três tipos de quebra testados;
  - `artefatos.ler_rodada` com fronteira tipada.
- O `dashboard.html` nunca entra em `revisor/` (há teste), e o dashboard só lê artefatos já gravados da Rodada, sem
  acesso à base.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (só artefatos gravados; dashboard fora de `revisor/`; `suspeita` retomável e resistente a falhas) |
| Techspec e ADRs | ✅ (módulos `artefatos`/`figuras`/`pagina`/`trades.js` registrados na techspec) |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida; r1 é sobra pequena, não regressão) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ (sem requisição externa; JSON com `</` escapado; DOM por `textContent`) |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q -p no:cacheprovider` → **5 failed, 2494 passed, 36 deselected em 517,20 s**.
  - As 5 falhas são as mesmas, pré-existentes, do Vault real, iguais ao baseline de `8_task_verification.md` e às
    reviews anteriores: `VazamentoNaCopia` 'drawdown' em `test_vault_materializar_temporal.py::test_vault_real_materializa`
    e 4× em `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro`. Não têm relação com esta tarefa.
  - Em relação à rodada 3 (2493 passing), há 1 teste novo passando: o do drawdown com pico ≤ 0.
- `uv run ruff check .` → All checks passed!
- `uv run ruff format --check src tests` → 304 files already formatted. Na raiz, o `ruff format --check .` só
  reclama de blocos de código em `.md` de outros PRDs, sem relação com esta tarefa.
- `uv run mypy src` → Success: no issues found in 125 source files.
- `git status` / `git diff`: revisei todos os arquivos alterados e novos com contexto completo (`dashboard`, `pagina`,
  `figuras`, `comparativo`, `artefatos`, `trades.js`, os diffs de `metricas`/`sanidade`/`persistencia`/`cli`/
  `pyproject` e os testes).
- Testes `-m llm` e `-m rede` não foram executados (não são necessários para esta tarefa).

## Recomendações

1. r1 e r2 são ajustes de poucas linhas. Podem entrar junto com a próxima tarefa que mexer em `relatorio/dashboard.py`
   ou nos testes do dashboard (por exemplo, a Tarefa 9).

## Veredito

**APPROVED.** A quarta rodada confirma que as três observações da rodada 3 foram fechadas no lugar certo e sem
complexidade nova. Não há problema crítico nem maior, e a Approval Bar thermo-nuclear está atendida. Restam duas
observações menores: um predicado duplicado que sobrou só para os testes (com docstrings desatualizadas) e um
`ResultadoSanidade` repetido num teste.
