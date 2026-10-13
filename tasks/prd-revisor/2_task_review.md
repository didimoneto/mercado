# Review: Task 2 - Raio-X do Treino e amostra estratificada

**Reviewer**: AI Code Reviewer (rodada de review 4)
**Date**: 2026-10-13
**Task file**: 2_task.md
**Status**: APPROVED WITH OBSERVATIONS

## Resumo

Rodada 4 do review da Tarefa 2.0. O executor aplicou os seis menores da rodada 3 (m1–m6), todos fechados no código e
com teste quando o item pedia:

- a Data de decisão de entrada passou a morar em `treino.Entrada(d, operacao, operacoes_na_decisao)`, e `ligar` ficou
  com uma linha só para `d` (saiu o `and` que só estreitava tipo);
- `operacao`, `operacoes_na_decisao`, `prazo` e `invalidacao` são propriedades de `TradeDoTreino`; `raiox.TradeAnotado`
  ficou só com `ligado`, `setor`, `regime` e um delegado `trade`;
- `TreinoGravado.fechados` (`cached_property`) substituiu `amostra.fechados(treino)` e é calculado uma vez;
- `_ler_decisao` exige o nome ISO da pasta, e `decisoes` virou `{x.d: x ...}` sem o `sorted` de tuplas não ordenáveis;
- `raiox.sentido(trade)` é usado por `afrouxamentos` e `stop_rompido` (este agora também dá None com alvo = stop);
- a fixture usa `id_tese_nova` direto.

A integridade da avaliação não mudou: só a visão `backtest/revisor/`, três portões de Split, `BaseEm(D)` restrita a
`indices`/`macro`/`empresas`, saídas determinísticas. ruff, format e mypy estão limpos; os testes do revisor e do
analista dão 368 passed e a suíte inteira dá 3330 passed, com só as 6 falhas do Vault real que já existiam antes.

Não há problema crítico nem maior, e a Approval Bar thermo-nuclear está atendida: nenhuma regressão estrutural, maior
arquivo `raiox.py` com 639 linhas (era 654), nenhum ramo novo em fluxo existente, e as mudanças fora do `revisor/`
seguem sendo extrações que apagam duplicação. Restam três menores de forma, nenhum bloqueante.

## Rodada 3 → Rodada 4

| Item da rodada 3 | Situação | Onde |
|---|---|---|
| m1 delegações em `TradeAnotado` | ✅ propriedades em `TradeDoTreino`; `TradeAnotado` só com `trade` | `treino.py:117-147`, `raiox.py:70-87` |
| m2 `and` redundante em `ligar` | ✅ `Entrada.d`; `d = entrada.d if entrada else max(...)` | `treino.py:106-114, 181-193` |
| m3 `amostra.fechados` duplicado | ✅ `TreinoGravado.fechados` (uma vez) | `treino.py:165-169`, `amostra.py:201, 214` |
| m4 `sorted` frágil / nome não ISO | ✅ `pasta.name == d.isoformat()`; dict direto | `treino.py:232-233, 271-273`; `test_pasta_de_decisao_fora_do_nome_iso_recusada` |
| m5 `sentido` em dois lugares | ✅ `raiox.sentido` | `raiox.py:338-380`; `test_sentido_pela_ordem_de_abertura`, caso alvo = stop |
| m6 helper de id na fixture | ✅ `id_tese_nova as tese` | `tests/fixtures/rodada_treino.py:53` |

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/revisor/treino.py` (novo, 282) | ✅ | m1, m3 |
| `src/mercado/revisor/regimes.py` (novo, 168) | ✅ | — |
| `src/mercado/revisor/raiox.py` (novo, 639) | ✅ | m1, m2 |
| `src/mercado/revisor/amostra.py` (novo, 240) | ✅ | — |
| `src/mercado/revisor/config.py`, `config/ciclo.yaml` | ✅ | — |
| `src/mercado/revisor/selecao.py` (`valor_comparavel`) | ✅ | — |
| `src/mercado/analista/conversao.py` (`IdTeseNova`, `ler_id_tese_nova`) | ✅ | — |
| `src/mercado/arquivos.py`, `src/mercado/analista/regras.py` | ✅ | — |
| `src/mercado/backtest/ordens.py`, `src/mercado/backtest/trades.py` (`INSTRUMENTO_ACAO`) | ✅ | — |
| `tests/unit/revisor/test_{treino,raiox,amostra,regimes,config_ciclo}.py` | ✅ | — |
| `tests/unit/analista/test_analista_conversao.py` | ✅ | — |
| `tests/integracao/revisor/test_raiox_amostra_treino.py` | ✅ | — |
| `tests/fixtures/{rodada_treino,trades_sinteticos}.py` | ✅ | — |
| `tasks/prd-revisor/{techspec,tasks,2_task}.md`, `memory/{MEMORY,task_2}.md`, `tasks/PENDENCIAS.md` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **m1** `raiox.py:431-432` e `treino.py:165-169`: o conjunto dos fechados ainda tem duas fontes. A amostra usa
  `treino.fechados`, mas `raiox.calcular` refaz `trades_fechados([a.trade for a in anotados])`. E
  `TreinoGravado.fechados` reescreve o predicado (`not x.trade.aberto`) em vez de usar o canônico, embora o docstring
  diga "o filtro de `backtest.trades.trades_fechados`". Hoje os dois dão o mesmo resultado, mas a regra "o que é
  fechado" pode divergir no dia em que mudar num lugar só. Correção: em `calcular`, usar
  `fechados = [x.trade for x in treino.fechados]` (e `abertos = len(treino.trades) - len(treino.fechados)`). Em
  `fechados`, ou o docstring diz só "os trades com `trade.aberto` falso", ou o filtro de `backtest.trades` vira um
  predicado reutilizável (`fechado(t) -> bool`) que `trades_fechados` e `TreinoGravado.fechados` usam.
- **m2** `raiox.py:358-360`: `lado, stop = sentido(trade), trade.stop; if lado is None or stop is None` repete o padrão
  que o m2 da rodada 3 tirou de `ligar`. `stop is None` só existe para o mypy, porque `sentido` já devolve None sem
  stop. Correção: `sentido` devolve também o stop (`tuple[Literal[1, -1], Decimal] | None`), ou `afrouxamentos` lê
  `stop = trade.stop` depois de `if lado is None: return None` com um `assert stop is not None` documentando o
  invariante.
- **m3** `treino.py:185`: `entrada.d if entrada else ...` testa a verdade de um dataclass, que é sempre verdadeiro e só
  funciona porque `Entrada` não define `__len__`/`__bool__`. Correção: `entrada.d if entrada is not None else ...`,
  como o resto do módulo faz.

Continua valendo a observação das rodadas 2 e 3, que não é defeito: as revisões de uma estrutura também se ligam ao
trade de ação do objeto entregue (mesmo id da Tese), e `trades_por_decisao` conta os dois. Vale citar no prompt do
revisor (Tarefa 5).

## ✅ Pontos positivos

- `Entrada(d, ...)` deixou `TradeDoTreino` honesto: `d` só é opcional por conta própria e a Data da entrada não pode
  divergir da operação.
- Os fatos da entrada ficaram no tipo que os possui (`TradeDoTreino`). O raio-X e a amostra leem as mesmas
  propriedades, sem desembrulhar `None` nos consumidores.
- Exigir o nome ISO da pasta apagou um `sorted` frágil e uma classe inteira de colisão de Datas. O comentário em
  `ler_treino` explica por que o dict direto basta.
- `sentido` com o caso alvo = stop testado nas duas funções que o usam.
- Ciclo de review saudável: quatro rodadas, cada uma fechando todos os itens da anterior sem abrir ramos novos.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ (desvio do fixture 2.1 aceito nas rodadas anteriores) |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida) |
| Qualidade do código Python | ⚠️ (m1–m3, menores) |
| Segurança | ✅ |
| Testes | ✅ |

## Verificações executadas

- `uv run ruff check .` deu "All checks passed!". `uv run ruff format --check src tests` deu "424 files already
  formatted". `uv run mypy src` deu "Success: no issues found in 183 source files".
- `uv run pytest -q -p no:cacheprovider -o tmp_path_retention_policy=failed --basetemp=<scratchpad>
  tests/unit/revisor tests/integracao/revisor tests/unit/analista` deu **368 passed** em 24 s.
- `uv run pytest -q -p no:cacheprovider -o tmp_path_retention_policy=failed --basetemp=<scratchpad>` (suíte inteira):
  **3330 passed, 6 failed, 40 deselected** em 15 min 36 s, sem ENOSPC. As 6 falhas são exatamente as do Vault real
  que já existiam antes da tarefa (as mesmas das rodadas 1–3):
  `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta, test_vault_real_materializa}`
  e `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro` [2012-06-15, 2015-06-15, 2020-06-15,
  2026-10-13]. Nenhuma regressão; os 2 testes a mais que na rodada 3 (3328 → 3330) são os novos da rodada 4.
- Disco: a primeira tentativa de `uv run pytest -q` sem `--basetemp` deixou o `/` com 208 MB livres (1,7 GB em
  `/tmp/pytest-of-didimo/pytest-33`). Ela foi interrompida, o diretório dela foi apagado, e a suíte foi rodada de novo
  com `tmp_path_retention_policy=failed`. A pendência de disco do `[prd-revisor #2]` continua aberta.

## Recomendações

1. m1: uma fonte só para os fechados (`treino.fechados` no `calcular`).
2. m2 e m3 quando tocar nesses arquivos.

## Veredito

**APPROVED WITH OBSERVATIONS.** Os seis menores da rodada 3 foram resolvidos, com teste onde cabia. Não há problema
crítico nem maior. O isolamento de Splits e o ponto-no-tempo seguem corretos e testados, e a Approval Bar
thermo-nuclear está atendida. Os três itens restantes são menores de forma e não bloqueiam.
