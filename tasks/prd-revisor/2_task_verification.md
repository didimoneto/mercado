# Verification Report — Task 2

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (`git status --short` vazio; HEAD 72c268f "tarefa 1.0").
- Test baseline (subconjunto revisor + reuso da Rodada): 108 passed.
- Test baseline (suíte inteira, `uv run pytest -q`): 3254 passed, 8 failed, 40 deselected. As 8 falhas: 6 do Vault real
  (`test_vault_materializar_temporal` ×2, `test_vault_nucleo_real` ×4: `VazamentoNaCopia` em `knowledge/` real,
  pré-existentes e já em `tasks/PENDENCIAS.md`) e 2 de `test_config_ciclo` causadas por uma corrida (o `config/ciclo.yaml`
  foi editado com a suíte de baseline já rodando, antes do código que aceita as seções novas).

## Etapa 0
Nenhum conflito detectado entre PRD, techspec e ADRs para esta tarefa; `dependencies: []`.

## Execution Checklist
- [x] 2.1 Fixture: Rodada de Treino gravada (`tests/fixtures/rodada_treino.py`, 9 trades, Claude falso; desvio: sem `--reusar-decisoes`, ver memory/task_2.md)
- [x] 2.2 Cada estatística com teste de valor conhecido (`tests/unit/revisor/test_raiox.py`)
- [x] 2.3 Regimes sem dados futuros, com teste (base com canários = base limpa; `test_regimes_e_setores_sem_dados_futuros`; classificadores em `test_regimes.py`)
- [x] 2.4 Amostra determinística e só do Treino (`test_amostra.py`, testes de integração e recusas)
- [x] 2.5 Render do `raiox.md` com teste de conteúdo (`test_raiox_gravado_json_e_md`)
- [x] 2.6 Rodar todos os testes
- [x] Critério: estatísticas do brinquedo iguais às calculadas à mão (`test_estatisticas_do_brinquedo_iguais_as_calculadas_a_mao`)
- [x] Critério: Rodada de Validação recusada (`test_rodada_fora_do_treino_recusada[validacao|teste]`, `test_visao_sem_trades_ou_de_outro_split_recusada`)
- [x] Testes de unidade: estatísticas, regimes, amostra
- [x] Testes de integração: raio-X e amostra de uma Rodada gravada
- [x] Requisito: `revisor/raiox.py` → `raiox.json` + `raiox.md` (instrumento, convicção, prazo, motivo, setor; regimes IBOV tendência/vol e Selic ponto-no-tempo; MFE/MAE; alvo antes do stop; calibração; Teses com stop afrouxado; overtrading e tempo em posição; Estratégias de referência)
- [x] Requisito: `revisor/amostra.py` (10 piores, 10 melhores, 10 aleatórios com semente, só Treino; `decisao.md`, Snapshot extraído da Data de entrada, notas lidas)
- [x] Requisito: recusar Rodadas que não sejam do Treino
- [x] Etapa 4b: leitura de mercado só por `BaseEm(D)`; Snapshot extraído com conferência de caminho e sha256 (`extrair` com filtro `data`); nenhum dado de Validação/Teste; Decimal no dinheiro; determinístico (bytes iguais em duas gerações).

## Verification
VERIFICATION REPORT
-------------------
Claim: raio-X e amostra do Treino implementados e testados, sem regressão.
Command: `uv run pytest -q -p no:cacheprovider tests/unit/revisor tests/integracao/revisor`
Exit code: 0
Output summary: 150 passed in 15.54s

Command: `uv run pytest -q -p no:cacheprovider` (suíte inteira)
Exit code: 1 (só as falhas pré-existentes do Vault real)
Output summary: 6 failed, 3303 passed, 40 deselected in 930.42s — as 6 falhas são as mesmas do baseline
(`tests/integracao/vault/test_vault_materializar_temporal.py` ×2, `tests/integracao/vault/test_vault_nucleo_real.py` ×4),
fora do escopo; as 2 de `test_config_ciclo` do baseline sumiram; +49 testes novos passando.

Command: `uv run ruff check src tests/integracao/revisor tests/unit/revisor tests/fixtures` / `uv run ruff format --check` / `uv run mypy`
Exit code: 0 / 0 / 0 (mypy: "Success: no issues found in 183 source files")
Verdict: PASS

## Verification — review thermo-nuclear (rodada 2) aplicada

Itens aplicados: todos os da review (2_task_review.md), com uma variante justificada: a unicidade do trade passou a
ser (id da Tese, instrumento) em vez do id sozinho, porque o objeto entregue num exercício leva o id da Tese da
estrutura (`backtest/exercicio.py:203/213`, `backtest/trades.py:421`); a recusa de "id duplicado no Parquet" virou
recusa do par duplicado (`TreinoIlegivel`), com teste. Detalhes em `memory/task_2.md` ("Review thermo-nuclear
(rodada 2)").

VERIFICATION REPORT
-------------------
Claim: correções da review aplicadas (TradeDoTreino resolvido uma vez, CfgCiclo na borda com `parametros` correto,
raio-X gravado atomicamente, invalidação ocorrida = stop afrouxado + stop original rompido, menores), sem regressão.
Command: `uv run pytest -q -p no:cacheprovider tests/unit/revisor tests/integracao/revisor`
Exit code: 0
Output summary: 158 passed in 14.37s

Command: suíte inteira (`uv run pytest -q`) em blocos com `--basetemp` apagado entre eles (disco a 98%):
tests/unit, tests/sanidade, tests/integracao (sem vault/rodada/analista/backtest), tests/integracao/{backtest,
analista,rodada,vault}, tests/llm, tests/rede
Exit code: 0 em todos, exceto tests/integracao/vault (1) e os blocos só com testes desmarcados (5, "no tests ran")
Output summary: 3311 passed, 6 failed, 40 deselected — as 6 falhas são as pré-existentes do Vault real
(`test_vault_materializar_temporal.py` ×2, `test_vault_nucleo_real.py` ×4: `VazamentoNaCopia` em `knowledge/` real,
já em `tasks/PENDENCIAS.md`), idênticas ao baseline; nenhuma falha nova.

Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy`
Exit code: 0 / 0 / 0 (mypy: "Success: no issues found in 183 source files")
Verdict: PASS

## Verification — review thermo-nuclear (rodada 3) aplicada

Itens aplicados: os 10 menores da review (MEMORY/task_2 atualizados; `TradeAnotado` por composição com
`TradeAnotado.de`; `calcular(treino, ctx, ciclo)`; `escolher` sobre `TradeDoTreino` sem `por_chave` nem checagem
duplicada; `treino.Entrada`; `conversao.ler_id_tese_nova` com ida e volta; `ItemAmostra.instrumento` + coluna no md +
critério; `tests/unit/revisor/test_treino.py`; validadores de `CfgRaiox` separados; `backtest.ordens.INSTRUMENTO_ACAO`).
Nenhum recusado. Detalhes em `memory/task_2.md` ("Review thermo-nuclear (rodada 3)").

VERIFICATION REPORT
-------------------
Claim: correções da rodada 3 aplicadas sem regressão.
Command: `uv run pytest -q -p no:cacheprovider tests/unit/revisor tests/integracao/revisor tests/unit/analista tests/unit/backtest`
Exit code: 0
Output summary: 986 passed in 81.99s (antes do teste de integração do `instrumento`; depois, test_raiox_amostra_treino: 19 passed)

Command: `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>` (suíte inteira; log em `data/logs/pytest_task2_review3.log`)
Exit code: 1 (só as falhas pré-existentes do Vault real)
Output summary: 6 failed, 3328 passed, 40 deselected in 968.52s — as 6 falhas são as mesmas do baseline e das rodadas
anteriores (`test_vault_materializar_temporal.py` ×2, `test_vault_nucleo_real.py` ×4: `knowledge/` real), fora do
escopo; +17 testes novos passando, nenhuma falha nova.

Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy`
Exit code: 0 / 0 / 0 (mypy: "Success: no issues found in 183 source files")
Verdict: PASS

## Verification — review thermo-nuclear (rodada 4) aplicada

Itens aplicados (os 6 menores, nenhum recusado): `TradeAnotado` só com `ligado`/`setor`/`regime` + delegado `trade`,
fatos da entrada em `TradeDoTreino` (`operacao`, `operacoes_na_decisao`, `prazo`, `invalidacao`);
`Entrada(d, operacao, operacoes_na_decisao)` e `ligar` sem o estreitamento de tipo; `TreinoGravado.fechados`
(`cached_property`) no lugar de `amostra.fechados`; `_ler_decisao` exige nome de pasta ISO e `decisoes` sem `sorted`
de tuplas; `raiox.sentido` único para `afrouxamentos` e `stop_rompido`; fixture usa `analista.conversao.id_tese_nova`.
Detalhes em `memory/task_2.md` ("Review thermo-nuclear (rodada 4)").

VERIFICATION REPORT
-------------------
Claim: correções da rodada 4 aplicadas sem regressão.
Command: `uv run pytest -q tests/unit/revisor tests/integracao/revisor`
Exit code: 0
Output summary: 171 passed in 14.56s (inclui os novos `test_sentido_pela_ordem_de_abertura` e
`test_pasta_de_decisao_fora_do_nome_iso_recusada`)

Command: `uv run pytest -q` (suíte inteira)
Exit code: 1 (só as falhas pré-existentes do Vault real)
Output summary: 6 failed, 3330 passed, 40 deselected in 922.37s — as 6 falhas são as mesmas do baseline e das
rodadas anteriores (`test_vault_materializar_temporal.py` ×2, `test_vault_nucleo_real.py` ×4: `knowledge/` real, já em
`tasks/PENDENCIAS.md`), fora do escopo; nenhuma falha nova (+2 testes novos).

Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy`
Exit code: 0 / 0 / 0 (mypy: "Success: no issues found in 183 source files")
Verdict: PASS
