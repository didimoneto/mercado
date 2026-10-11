# Review: Task 6 - Métricas por Split, persistência e visão do revisor

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-11
**Task file**: 6_task.md
**Status**: APPROVED
**Rodada de review**: 4

## Resumo

Esta rodada confere as correções dos três menores da rodada 3 e revisa de novo todo o working tree da tarefa (git status/diff), lendo os arquivos inteiros: `persistencia.py`, `relatorio/revisor.py`, `rodada.py`, `metricas.py`, `trades.py`, o diff de `motor.py`, `exercicio.py`, `execucao.py`, `motor_opcoes.py`, `cli.py`, `__init__.py` e os testes (inclusive o novo `test_procedencia_codigo.py`).

Os menores da rodada 3 foram tratados:

- **n1, Split da visão do revisor**: `VISIBILIDADE: Mapping[NomeSplit, tuple[str, ...]]` e `gravar_visao_revisor(dir_rodada, split: NomeSplit)` (`relatorio/revisor.py:21-29`); o `ValueError` continua para chamada dinâmica, e o teste com `"paper"` leva `type: ignore[arg-type]`. O mypy agora garante o contrato.
- **n2, procedência do código**: `Procedencia.codigo_alterado: bool` virou `codigo_diff: str | None` = sha256 de `git diff HEAD --binary -- src config schemas` mais (caminho, conteúdo) de cada arquivo não rastreado nessas pastas (`persistencia.py:93-115`). Entra em `config.json` (`codigo.diff_sha256`) e, portanto, no hash do nome da Rodada; o comentário de `_trocar` (`.antigo-*` órfão tem o mesmo conteúdo) passou a valer também com a árvore suja. `__pycache__`/`*.pyc` ficam fora por `--exclude-standard` (estão no `.gitignore`), então o hash não varia com bytecode. Conferi na árvore real: `('30e748bc…', '1cc03df7…')`, em ~1,6 s com o import.
- **n3, tupla posicional**: `_simular` devolve `_Simulacao(resultado, carga_id, split)` (dataclass frozen, `rodada.py:109-138`).

A integridade da avaliação continua preservada: a única leitura nova de dados no motor (`ultima_barra(ATIVO_REFERENCIA)` e as extremas de t) passa pela `VisaoPregao` do `PainelPIT`; o resto é pós-processamento puro do `ResultadoRodada`. A visão do revisor é por lista de permissões (Treino: `metricas.json` + `trades.parquet`; Validação: só `metricas.json`; Teste: nada, nem com `--incluir-teste`). Não há relógio nos artefatos, e a reprodutibilidade byte a byte está provada por teste.

Não há problema crítico nem maior. A Approval Bar thermo-nuclear está atendida: nenhuma regressão estrutural, nenhum arquivo acima de 1k linhas (`motor.py` 830, `persistencia.py` 422, `trades.py` 494), nenhuma ramificação ad hoc, cada lógica na sua camada. Ficam quatro menores, nenhum bloqueante.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/backtest/persistencia.py` (novo, 422) | ⚠️ | n1, n2 |
| `src/mercado/backtest/relatorio/revisor.py`, `relatorio/__init__.py` (novos) | ✅ | — |
| `src/mercado/backtest/rodada.py` (138) | ✅ | — |
| `src/mercado/backtest/metricas.py` (novo, 374) | ✅ | — |
| `src/mercado/backtest/trades.py` (novo, 494) | ✅ | — |
| `src/mercado/backtest/resultado.py` (novo, 181) | ✅ | — |
| `src/mercado/backtest/motor.py` (830), `execucao.py`, `exercicio.py`, `motor_opcoes.py`, `__init__.py` | ✅ | — |
| `src/mercado/cli.py` | ✅ | — |
| `tests/unit/backtest/test_{metricas,trades,visao_revisor,motor,procedencia_codigo}.py` | ⚠️ | n3 |
| `tests/integracao/backtest/test_backtest_{persistencia,cli,opcoes,anti_lookahead,eventos,benchmarks,ir}.py` | ✅ | — |
| `tasks/PENDENCIAS.md`, `tasks/prd-backtest/{techspec,tasks,6_task}.md`, `memory/` | ⚠️ | n4 |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**n1. `procedencia_do_codigo` cai em silêncio para `(None, None)` em qualquer `OSError`, inclusive na leitura de um arquivo não rastreado**

Arquivo: `src/mercado/backtest/persistencia.py:102-112`.

O `try` cobre tanto "não há git / não é repositório" quanto `(raiz / nome).read_bytes()` de cada arquivo não rastreado. Um arquivo que some entre o `ls-files` e a leitura, ou um não rastreado que é link para diretório (`IsADirectoryError`), faz a função devolver `(None, None)`: perde-se até o commit, que já era conhecido, e nada é logado. Uma Rodada assim recebe o mesmo nome que uma Rodada "sem git" de código diferente, reabrindo exatamente a brecha que n2 da rodada 3 fechou, só que sem aviso. É o padrão de *silent fallback* que a skill thermo-nuclear manda explicitar.

**Correção:** separar as duas fronteiras: só o "sem git" vira `(None, None)`; falha depois de ter o commit propaga (ou, no mínimo, loga WARNING e devolve `(commit, None)` com um marcador). Exemplo:

```python
try:
    commit = git("rev-parse", "HEAD").decode().strip()
except (OSError, subprocess.SubprocessError):
    log.warning("sem procedência do código: %s não é um repositório git utilizável", raiz)
    return None, None
diff = git("diff", "HEAD", "--binary", "--", *PASTAS_CODIGO)  # erro aqui propaga
...
```

O `if not commit: return None, None` (`:113-114`) também pode sair: `rev-parse HEAD` com sucesso nunca devolve vazio.

**n2. `codigo.alterado` em `config.json` é derivado de `codigo.diff_sha256`**

Arquivo: `src/mercado/backtest/persistencia.py:336-340`.

`alterado = None if commit is None else diff_sha256 is not None`: o mesmo fato aparece duas vezes no contrato (a rodada 1 tirou justamente as duplicatas de `metricas.json`). Não é bug, mas é um campo a mais para leitores (Tarefa 7, dashboard) manterem coerente.

**Correção:** manter só `commit` e `diff_sha256` (árvore limpa ⇔ `diff_sha256 is None`) e documentar isso na docstring do módulo; ou, se o booleano for útil para leitura humana, dizer na docstring que ele é derivado.

**n3. Falta o teste de ponta a ponta "diff diferente → nome de Rodada diferente"**

Arquivos: `tests/unit/backtest/test_procedencia_codigo.py`, `tests/integracao/backtest/test_backtest_persistencia.py`.

Os testes novos provam que `procedencia_do_codigo` muda com o diff, e `test_config_registra_a_procedencia` confere as chaves de `codigo`. Mas a propriedade que motivou a correção (o nome da Rodada distingue código local diferente no mesmo commit) só vale por composição; ninguém trava que `codigo_diff` entra no hash do nome.

**Correção:** um teste de `montar_config` com duas `Procedencia` que só diferem em `codigo_diff` e `assert nome_da_rodada(c1) != nome_da_rodada(c2)`.

**n4. Pendência da Tarefa 6 descreve o nome da Rodada sem o hash do diff**

Arquivo: `tasks/PENDENCIAS.md` (item "[prd-backtest #6] Visão do revisor e tempo de execução").

O texto diz "Nome da Rodada = `<split>-<12 hex do hash das entradas>` (Ordens, config, regras, `carga_id`, commit)", sem o `diff_sha256`. O usuário vai decidir sobre um texto desatualizado.

**Correção:** como o arquivo é só de acréscimo, acrescentar uma linha (ou um sub-item) dizendo que o nome também inclui `codigo.diff_sha256` e que a Tarefa 7 ("mesmo `carga_id` e commit") deve comparar `codigo.commit` **e** `codigo.diff_sha256`.

## ✅ Pontos positivos

- **Correções certeiras e pequenas.** `NomeSplit` agora atravessa todo o caminho (`Metricas`, `calcular_metricas`, `Procedencia`, visão do revisor); `_Simulacao` dá nome às três saídas de `_simular`.
- **Procedência fechada no lugar certo.** O hash do diff entra no `config.json` e, por ele, no nome: mudanças locais diferentes no mesmo commit dão Rodadas diferentes, sem nenhum caso especial em `_trocar` ou `gravar_rodada`. Não rastreados entram com caminho e conteúdo, ordenados (determinístico), e `.gitignore` exclui bytecode.
- **Teste com repositório git temporário** (`test_procedencia_codigo.py`): fora do git, árvore limpa, diffs diferentes, não rastreado contando e mudança fora das pastas ignorada; pulado se não há `git`.
- **Fronteiras limpas mantidas.** `resultado.py` é a camada de dados; métricas no contrato pydantic congelado; trades por política (`_Regras` ABC); I/O e atomicidade só em `persistencia`; visão do revisor por cópia de uma lista de permissões.
- **Reprodutibilidade byte a byte, troca atômica por diretório e WARNING propagado** continuam provados por teste.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ |
| Qualidade do código Python | ✅ (menores n1, n2) |
| Segurança | ✅ |
| Testes | ✅ (menor n3) |

## Verificações executadas

- `uv run pytest -q`: **5 failed, 2367 passed, 35 deselected in 556.03s**.
  - As 5 falhas são as mesmas do baseline anterior à tarefa e das rodadas 1 a 3: `test_vault_materializar_temporal.py::test_vault_real_materializa` e `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]`.
  - A causa é `VazamentoNaCopia` 'drawdown' (`00-mapa.md`, `risco/mapa-risco.md`) do Lote `risco-001` em staging, já registrada como pendência `[backtest #1]`. Está fora do escopo desta tarefa, que não toca `vault/`.
  - Todos os testes de backtest passam (4 a mais que na rodada 3: os de `test_procedencia_codigo.py`).
- `uv run ruff check .`: All checks passed!
- `uv run mypy src`: Success: no issues found in 110 source files.
- `procedencia_do_codigo()` na árvore real: commit `30e748bc…` e `diff_sha256` `1cc03df7…` (árvore suja, como esperado).
- `wc -l`: nenhum arquivo da tarefa acima de 1k linhas (`motor.py` 830).
- Não rodei `-m llm` nem `-m rede` (a tarefa não os exige).

## Recomendações

1. n1 antes das primeiras Rodadas reais: a procedência não deve cair em silêncio.
2. n3 é um teste de cinco linhas que trava a propriedade que motivou a rodada 3.
3. n4: acrescentar a nota na `PENDENCIAS.md`.
4. n2 é opcional.

## Veredito

**APPROVED.** Não há problema crítico nem maior, e a Approval Bar thermo-nuclear está atendida. Todas as observações das rodadas 1 a 3 foram resolvidas no código e nos testes. Os quatro menores acima não bloqueiam.
