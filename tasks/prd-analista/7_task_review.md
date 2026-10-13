# Review: Task 7 - Relatório da Rodada, exportação ao revisor e reuso de Decisões (rodada de review 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-13
**Task file**: 7_task.md
**Status**: CHANGES REQUESTED

## Resumo

Rodada 4 do review thermo-nuclear, sobre o working tree inteiro da Tarefa 7.0. Os cinco menores da rodada 3 foram
aplicados como pedido:

- **m1** → `relatorio.montar(pasta, config, estado, *, runs, referencias)` recebe o `rodada.yaml`/`estado.json` lidos
  uma vez por `gerar_relatorio`.
- **m2/m3** → `Ambiente` em `rodada/ambiente.py`; `rodada.modelos` voltou a ser só contratos em disco; nenhum
  `o.Ambiente` restante em `src/` ou `tests/`.
- **m4** → `DesfechoReuso.so_procedencia` em `rodada/reuso.py`, testado em `tests/unit/rodada/test_rodada_reuso.py`;
  a CLI só imprime.
- **m5** → docstring de `exportar_ao_revisor` sem o nome privado.

Mas, relendo o fluxo do reuso por inteiro, achei um defeito que as rodadas anteriores não pegaram e que **reproduzi**:
`--destino` aceita qualquer diretório e o motor **substitui o diretório inteiro** (`persistencia.gravar_rodada` →
`arquivos.gravacao_atomica(destino)` → `trocar_diretorio`). Com `--destino runs/<id>/backtest`, o backtest original é
sobrescrito e comparado consigo mesmo: o reuso diz **"idêntico"** mesmo com as Ordens gravadas alteradas. Com qualquer
outra pasta que já exista, o conteúdo dela é apagado. Isso derruba o critério de sucesso central da task ("Reuso
reproduz exatamente o backtest original") e destrói dados. Por isso, CHANGES REQUESTED.

O resto continua como na rodada 3: `relatorio.md` completo, visibilidade por Split correta e testada (ADR 0002),
reuso byte a byte sem LLM no caminho padrão.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/rodada/reuso.py` (151 l.) | ❌ | C1, m1 |
| `src/mercado/cli_rodada.py` (381 l.) | ❌ | C1 (opção `--destino`) |
| `src/mercado/rodada/ambiente.py` (32 l., novo) | ✅ | — |
| `src/mercado/rodada/modelos.py` (252 l.) | ✅ | — |
| `src/mercado/rodada/relatorio.py` (526 l.) | ✅ | — |
| `src/mercado/rodada/decisoes.py` (200 l.) | ✅ | — |
| `src/mercado/rodada/referencias.py` (215 l.) | ✅ | — |
| `src/mercado/rodada/fechamento.py` (64 l.) | ✅ | — |
| `src/mercado/rodada/orquestrador.py` (826 l.) | ✅ | — |
| `src/mercado/rodada/par.py`, `registro.py`, `contaminacao.py`, `__init__.py` | ✅ | — |
| `src/mercado/backtest/relatorio/revisor.py` (144 l.) | ✅ | — |
| `src/mercado/arquivos.py`, `backtest/persistencia.py`, `backtest/avanco.py` | ✅ | — (movimentação pura) |
| `src/mercado/analista/chamar.py` | ✅ | — |
| `.gitignore`, `tasks/prd-analista/techspec.md`, `tasks/PENDENCIAS.md` | ✅ | — |
| `tests/unit/rodada/test_rodada_reuso.py` (novo) | ⚠️ | m1, m2 |
| Demais testes novos/alterados (`test_visao_revisor_decisoes.py`, `test_rodada_relatorio_partes.py`, `test_rodada_relatorio_reuso.py`, `test_rodada_{cli,orquestrador,par_completo}.py`, `test_persistencia_diretorios.py`, `test_visao_revisor.py`, `test_backtest_avanco.py`, `fixtures/rodada_analista.py`) | ⚠️ | C1 (falta o caso negativo do `--destino`) |

## Problemas encontrados

### 🔴 Críticos

- **C1 — `--destino` do reuso apaga o diretório dado e pode dar um falso "idêntico"** (`rodada/reuso.py:163-183`,
  `cli_rodada.py` opção `--destino`). `reusar_decisoes` passa `destino` direto a `rodar_decisor_e_gravar`, que grava
  com `gravacao_atomica(destino)`. Essa função **troca o diretório inteiro**: o anterior é afastado e apagado. Não há
  nenhuma conferência do destino. Reproduzido com um teste temporário (sobre as fixtures de
  `test_rodada_relatorio_reuso.py`, apagado depois):
  1. esvaziar `decisoes/<D1>/ordens.jsonl` e chamar `_reusar(area, destino=pasta / "backtest")` →
     `identico == True`. O original foi sobrescrito pelo refeito, e `hashes_dos_artefatos(original)` foi calculado
     **depois** da gravação, então a comparação é do refeito com ele mesmo.
  2. `destino=<pasta existente com precioso.txt>` → depois do reuso, `precioso.txt` sumiu.

  Consequências: (a) o reuso é a prova de reprodutibilidade da task, e ele pode dizer "idêntico" quando não é;
  (b) os artefatos do motor da Rodada concluída (fonte das métricas, do revisor e da comparação de Versões) são
  perdidos; (c) `--destino .` ou `--destino runs` troca e apaga uma árvore inteira do usuário.

  Correção: validar o destino em `reusar_decisoes` antes de rodar o motor e recusar com `RodadaRecusada` (saída 2):
  ```python
  saida = (destino if destino is not None else pasta / PASTA_REUSO).resolve()
  original = (pasta / (estado.backtest or PASTA_BACKTEST)).resolve()
  if saida == original or saida in original.parents or original in saida.parents:
      raise RodadaRecusada(f"--destino {saida} sobrepõe o backtest original {original}")
  if saida.exists() and not (saida / ARQUIVO_CONFIG_BACKTEST).is_file():
      raise RodadaRecusada(f"--destino {saida} já existe e não é um backtest refeito: não será apagado")
  ```
  Também: tirar os hashes do original **antes** de gravar (dentro da trava), e não depois, para que a comparação
  nunca leia o que acabou de ser gravado. Uma alternativa mais simples é exigir que o destino não exista, menos o
  `reuso/` padrão. Testes: um de integração para cada recusa (destino = original, destino que contém a Rodada,
  pasta existente que não é backtest) que confira que nada foi apagado, e um da CLI com saída 2.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **m1 — `ARQUIVO_CONFIG_BACKTEST` repete um nome que já pertence ao motor e tem um teste tautológico**
  (`rodada/reuso.py:86`; `test_rodada_reuso.py::test_config_backtest_e_o_artefato_do_motor_com_o_codigo`). O nome
  `"config.json"` é definido por `backtest/persistencia.gravar_rodada`, que o escreve como literal. O reuso cria uma
  segunda fonte, e o teste `assert ARQUIVO_CONFIG_BACKTEST == "config.json"` só repete o literal: não protege contra
  o motor mudar o nome. Correção: `ARQUIVO_CONFIG = "config.json"` em `backtest/persistencia.py`, usado por
  `gravar_rodada` e importado pelo reuso; apagar o teste tautológico.
- **m2 — Teste de unidade com `cast(RodadaGravada, None)`** (`tests/unit/rodada/test_rodada_reuso.py:22`). O
  diagnóstico (`identico`, `so_procedencia`) só depende das três tuplas da comparação, mas está preso a um
  `DesfechoReuso` que exige uma `RodadaGravada`, e o teste mente o tipo para construí-lo. Correção: separar a
  comparação num valor pequeno, por exemplo `Comparacao(diferentes, so_no_original, so_no_reuso)` com `identico` e
  `so_procedencia`, construído por uma função pura `comparar(antes, depois)` (que também tira as três compreensões de
  `reusar_decisoes`). `DesfechoReuso` passa a ter um campo `comparacao`. O teste não precisa mais de `cast`.

## ✅ Pontos positivos

- Todos os itens da rodada 3 resolvidos estruturalmente. `rodada.modelos` voltou a ser só contratos em disco
  (`Ambiente` em `rodada/ambiente.py`, sem reexport de compatibilidade), e `montar` recebe config e estado lidos uma
  vez.
- A regra "só a procedência mudou" saiu da CLI e foi para o reuso, com testes parametrizados dos casos negativos.
- Continuam valendo os pontos das rodadas anteriores: regra única de replay (`ordens_da_decisao`), conferência única
  da base (`divergencia_da_base`), tabela `VISIBILIDADE` tipada, agregados do revisor puros (contínua × retomada
  idênticas), gravação atômica do `revisor/`, `backtest/` sem importar `rodada`.
- Todos os arquivos abaixo de 1k linhas (o maior, `orquestrador.py`, tem 826).

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ⚠️ (Splits ok; a prova de reprodutibilidade do reuso pode dar falso positivo, C1) |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ⚠️ (m1, m2) |
| Qualidade do código Python | ✅ |
| Segurança | ❌ (C1: apaga um diretório arbitrário dado na CLI) |
| Testes | ⚠️ (falta o caso negativo do `--destino`) |

## Verificações executadas

- `uv run ruff check .` → All checks passed!
- `uv run mypy src` → Success: no issues found in 173 source files.
- Reprodução de C1: teste temporário `tests/integracao/rodada/test_zz_review_destino_tmp.py` (apagado logo depois)
  → `IDENTICO True` com as Ordens alteradas e `destino` = `backtest/`; `PRECIOSO_EXISTE False` com um diretório
  existente como destino.
- `uv run pytest -q -p no:cacheprovider -o tmp_path_retention_policy=failed` → **6 failed, 3109 passed, 39 deselected em 871 s**. As 6 falhas são as
  pré-existentes do baseline (Vault real com `VazamentoNaCopia`, pendência `[prd-analista #4]`), as mesmas das rodadas
  1–3: `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta, test_vault_real_materializa}`
  e `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-12]`.
  Nenhuma falha nova (+8 testes que passam em relação à rodada 3).
- Nenhum teste `-m llm`/`-m rede` executado (não eram necessários).

## Recomendações

1. Corrigir C1 (validar o destino, tirar os hashes do original antes de gravar, testes das recusas). É o único
   bloqueio.
2. m1 e m2 no mesmo passe, porque tocam o mesmo arquivo (`rodada/reuso.py`).
3. Ambiente: o disco continua em 98% (pendência `[prd-analista #7]` já registrada).

## Veredito

**CHANGES REQUESTED.** O resto da task está pronto para aprovar, mas C1 é um bug do caminho que prova o critério de
sucesso central do reuso: ele pode afirmar "idêntico" sem ser, e a opção `--destino` apaga diretórios do usuário sem
aviso. Com C1 corrigido e testado (e, de preferência, m1/m2), a Approval Bar thermo-nuclear fica atendida.
