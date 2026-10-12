# Review: Task 6 - Modo anonimizado, pares completos e indicador de contaminação (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-12
**Task file**: 6_task.md
**Status**: APPROVED WITH OBSERVATIONS

## Resumo

Esta é a quarta rodada. A rodada 3 aprovou com observações e deixou quatro menores (m1–m4) mais a observação O1. Os
quatro foram corrigidos. Conferi cada um no código e nos testes. Depois da rodada 3 mudaram estes arquivos:
`rodada/{orquestrador,par}.py`, `snapshot/{vazamento,anonimizar,modo}.py`, `cli_rodada.py`, os testes
`test_rodada_{cli,par_completo}.py`, `test_snapshot_vazamento_anonimizado.py` e `test_vault_sem_casos.py`, e também
`tasks/PENDENCIAS.md`. Revisei esses arquivos inteiros e não só o diff. O resto da tarefa foi revisado nas rodadas 1–3
e não mudou.

| Rodada 3 | Correção | Evidência |
|---|---|---|
| m1 `par.py` importava nomes privados do orquestrador | A API de montagem de Rodada agora é pública (`Preparo`, `preparar`, `criar`, `executar`, `proximo_diretorio`) e está documentada no docstring do módulo. `RECUSAS` também é pública. `par.py` só importa nomes públicos | `rodada/orquestrador.py:171`, `rodada/par.py:16-28` |
| m2 booleano `datas` dentro de `ProibidosAnonimizado` | Os eixos foram separados: `datas: DatasAnonimizado = DatasAbsolutas \| SemDatas`, e cada variante tem o próprio `ocorrencias`. Saíram o `if` do laço e os dois `isinstance` (`do_caminho` e `linhas` são polimórficos) | `snapshot/vazamento.py`, `MapaAnonimo.proibidos(datas=)`, `SnapshotAnonimizado.escanear_vault` |
| m3 o par perdia a nomeada quando a anonimizada era recusada | `try/except RECUSAS` em volta do `retomar`. O motivo vai para o `rodada.log` e para `DesfechoPar.recusa`. Um teste real usa a trava ocupada por outro "processo" (`ExitStack` + `trava_da_rodada`) e retoma depois | `rodada/par.py:76-81`, `test_anonimizada_recusada_depois_da_nomeada_concluida_nao_perde_a_nomeada` |
| m4 a CLI não mostrava a nomeada | `_resumo` (só imprime) foi separado de `_informar(*desfechos)` (aviso uma vez, resumos, contaminação, saída). `_informar_par` mostra nomeada → anonimizada → contaminação e informa a recusa | `cli_rodada.py:83-135`, `test_rodar_completa_agenda_o_par_e_mede_a_contaminacao` (ordem e linhas) e `test_rodar_completa_com_a_anonimizada_recusada_mostra_a_nomeada_concluida` (saída 1) |
| O1 `knowledge/.obsidian/` | Não foi tocado. Ficou registrado como pendência para a etapa de commit e para o usuário | `tasks/PENDENCIAS.md:163` |

`cli_rodada._RECUSAS = o.RECUSAS` tem exatamente as mesmas classes da tupla antiga da CLI, então nenhum código de saída
mudou. Não encontrei problema crítico nem maior. A Approval Bar thermo-nuclear está atendida:

- não há regressão estrutural;
- a última forma de modo opcional (o booleano de datas do scanner) virou tipo;
- não há wrapper novo;
- nenhum arquivo passa de 1000 linhas: `orquestrador.py` tem 825 linhas (+14, todas de docstring e da tupla `RECUSAS`)
  e `par.py` tem 82.

Ficam três menores, nenhum bloqueante, e a observação O1.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/rodada/par.py` (82 l.) | ⚠️ | n2 |
| `src/mercado/rodada/orquestrador.py` (825 l.) | ⚠️ | n3 |
| `src/mercado/snapshot/vazamento.py` (428 l.) | ⚠️ | n1 |
| `src/mercado/snapshot/anonimizar.py` (626 l.) | ✅ | — |
| `src/mercado/snapshot/modo.py` (162 l.) | ✅ | — |
| `src/mercado/cli_rodada.py` (264 l.) | ✅ | — |
| `src/mercado/rodada/contaminacao.py`, `modelos.py` | ✅ | — (sem mudança desde a rodada 3) |
| demais arquivos da tarefa (`snapshot/*`, `vault/*`, `analista/*`, `cli_analista.py`) | ✅ | — (revisados nas rodadas 1–3, sem mudança) |
| testes novos/ajustados | ✅ | — |
| `knowledge/.obsidian/*` | ⚠️ | O1 |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **n1. O parâmetro `datas` do scanner hoje carrega a identidade inteira** (`snapshot/vazamento.py`:
  `escanear(..., datas: RegraDatas)`, `escanear_texto(..., datas=)`, `RegraDatas = DatasFuturas | ProibidosAnonimizado`).
  A separação dos eixos ficou certa *dentro* do `ProibidosAnonimizado`, mas o nome externo continua sendo "regra de
  datas". Por isso os chamadores escrevem `escanear(pasta, d, datas=self.mapa.proibidos(datas=SEM_DATAS))` (um
  `datas` dentro de outro `datas`), e o tipo chamado `RegraDatas` traz tickers e denominações. Um leitor que veja
  `datas=` não imagina que o argumento decide `ticker_real` e `nome_real`.
  Correção: renomear para o que o objeto é, a regra do modo. Por exemplo `regra: RegraModo = DatasFuturas |
  ProibidosAnonimizado`, com `escanear(pasta, d, regra=...)`. É só um renomeio: nenhum comportamento muda.
- **n2. Um erro que não é recusa na retomada da anonimizada ainda esconde a nomeada concluída na CLI**
  (`rodada/par.py:76-81`). O `except RECUSAS` cobre as recusas. Já `RodadaDivergente` (escolha documentada) e os
  `_ERROS` da CLI levantados durante a execução da anonimizada (`PrecoAusente`, `OrcamentoExcedido`,
  `WorkspaceInvalido` etc.) saem de `rodar_par`. Nesse caso a CLI imprime só o erro, com saída 1, e o resumo da
  nomeada, que acabou de concluir e gravar `backtest/`, não aparece. O dado fica no disco (`mercado rodada status`
  mostra), por isso é menor. Correção: em `cli_rodada._informar_par`/`rodar_par`, imprimir o resumo da nomeada antes de
  retomar a anonimizada. Uma forma é um callback `ao_concluir_nomeada`. Outra é a CLI chamar `_resumo(primeira)` a
  partir de um desfecho parcial. Assim nenhum erro posterior apaga a nomeada da saída.
- **n3. A docstring de `rodar` lista recusas que `RECUSAS` não contém** (`rodada/orquestrador.py:421-423` cita
  `SemPregoes` e `ValueError`, mas `RECUSAS:171` diz ser "as recusas de `rodar` e `retomar`" e não as inclui). A CLI
  trata `SemPregoes` como erro (saída 1), não como recusa. A tupla é a fonte da verdade: a docstring está errada. Agora
  que o par usa `RECUSAS` para decidir o que fica registrado, a divergência pode enganar.
  Correção: alinhar a docstring de `rodar` com a tupla (`SemPregoes`/`ValueError` como erros) ou, se forem recusas de
  fato, colocá-las em `RECUSAS`, que também muda a saída da CLI para 2. Prefiro a primeira opção, que não muda nada.

### Observação (fora do código da tarefa)

- **O1. `knowledge/.obsidian/{app,core-plugins,graph}.json` modificados e `appearance.json` novo.** São gravações do
  Obsidian e mudam a fotografia do Vault (`vault/guarda.py`). Não devem entrar no commit da Tarefa 6. A pendência
  `[prd-analista #6]` já registra isso.

## ✅ Pontos positivos

- **Os quatro menores foram resolvidos na estrutura**:
  - a API de montagem de Rodada ficou pública e documentada;
  - `RECUSAS` tem um dono só (o orquestrador), compartilhado pela CLI e pelo par, então o que o par registra é
    exatamente o que a CLI recusa com saída 2;
  - as variantes polimórficas tiraram o `if` e os `isinstance` do scanner.
- **O teste de m3 é real, não um mock**: a trava da anonimizada é tomada de verdade no meio da nomeada. O teste confere
  o `rodada.log`, confere que o analista não foi chamado em P0 e conclui o par com `retomar`, com contaminação. Na CLI,
  o teste com monkeypatch cobre a saída 1, não 2.
- `_resumo` / `_informar(*desfechos)` deixam um caminho só para Rodada avulsa e par (aviso de simulação uma vez,
  contaminação no fim), sem ramificação nova.
- Pendências novas claras e marcadas como "só conferir" (`tasks/PENDENCIAS.md:163-164`).

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (resíduos de época aceitos e registrados como pendência do usuário) |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ (n1 é de nome, não de estrutura) |
| Qualidade do código Python | ⚠️ (n2, n3) |
| Segurança | ✅ |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/bt` → `6 failed, 3066 passed, 39 deselected in
  739.35s`. As 6 falhas são exatamente as do baseline (as mesmas das rodadas 1–3 e de `6_task_verification.md`):
  - `test_vault_materializar_temporal.py::test_propriedade_copia_nao_menciona_nota_oculta` (hypothesis intermitente);
  - `::test_vault_real_materializa`;
  - `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15, 2015-06-15, 2020-06-15,
    2026-10-12]` (`VazamentoNaCopia` do Vault real, pendência `[prd-analista #4]`).

  Nenhuma regressão: são 2 testes a mais que na rodada 3 (os novos de m3/m4), e todos passam.
- `uv run ruff check .` → `All checks passed!`.
- `uv run ruff format --check src tests` → `387 files already formatted`.
- `uv run mypy src` → `Success: no issues found in 167 source files`.
- `-m llm` não foi rodado (regra do revisor).

## Recomendações

1. n3: corrigir a docstring de `rodar` (uma linha).
2. n1: renomear `datas=` / `RegraDatas` para `regra=` / `RegraModo` no scanner, quando a Tarefa 7 mexer nele.
3. n2: imprimir o resumo da nomeada antes da retomada da anonimizada, junto com o relatório do par da Tarefa 7.
4. O1: deixar `knowledge/.obsidian/` fora do commit da tarefa.

## Veredito

**APPROVED WITH OBSERVATIONS.** Todos os problemas das rodadas 1–3 foram corrigidos e não há problema crítico nem
maior. A Approval Bar thermo-nuclear está atendida: sem regressão estrutural, sem arquivo acima de 1000 linhas, sem
ramificação ad hoc nem wrapper novo. Os três menores são de nome, de docstring e de uma borda da saída da CLI, e
nenhum bloqueia.
