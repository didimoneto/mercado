# Verification Report — Task 2

## Pre-Change Signal
- git diff --stat baseline: o diretório não é um repositório git nesta sessão (`git status`/`git diff` sem saída útil);
  baseline registrado pela suíte. Não havia `src/mercado/backtest/`, `config/backtest.yaml` nem `schemas/ordem.v1.json`.
- Test baseline: 1827 testes, 1822 passing, 5 failing (`tests/integracao/vault/...` — `VazamentoNaCopia` 'drawdown' do
  Lote risco-001 em staging; pré-existente e já em tasks/PENDENCIAS.md).

## Etapa 0
Nenhum conflito bloqueante detectado. Tensão PRD RF-30 ("mesmas Regras de risco") × objetivo de fidelidade do buy & hold
(teto de 20% por ativo e stop obrigatório impedem 100% em BOVA11): resolvida por parâmetro de configuração (RF-12),
`config/backtest_benchmark.yaml`, e registrada como pendência do usuário. Dependência (tarefa 1) completed.

## Execution Checklist
Subtarefas
- [x] 2.1 Mercado de brinquedo com resultados esperados documentados (`tests/fixtures/mercado_brinquedo/`, `esperado.py`, `LEIAME.md`)
- [x] 2.2 PainelPIT com testes (erro no futuro; cursor monotônico) — `test_painel.py` (19)
- [x] 2.3 Ordens + schema com testes de validação — `test_ordens.py` (27), `schemas/ordem.v1.json` em dia
- [x] 2.4 Conta com testes de invariantes — `test_conta.py` (inclui propriedade hypothesis)
- [x] 2.5 Risco com testes (convicção, tetos, lote, proibidos) — `test_risco.py` (30)
- [x] 2.6 Execução com testes (abertura D+1 ≠ fechamento D; sem negócio; slippage por faixa; participação) — `test_execucao.py` (19)
- [x] 2.7 Motor mínimo + CDI + CLI — `test_motor.py`, `test_backtest_cli.py`
- [x] 2.8 Propriedade: dados futuros adulterados após t não mudam nenhum resultado até t — `test_backtest_anti_lookahead.py`
- [x] 2.9 Integração: buy & hold e 100% CDI batem com o esperado — `test_backtest_benchmarks.py`
- [x] 2.10 Rodar todos os testes

Critérios de Sucesso
- [x] 100% CDI no brinquedo = CDI acumulado exato (igualdade em todos os pregões; final 102.260,09)
- [x] Buy & hold no brinquedo = retorno esperado menos custos de entrada (1.663 × 60,09, custo 34,48; final 109.668,49)
- [x] Qualquer acesso ao futuro levanta erro; teste de adulteração passa (hypothesis 40 exemplos + 6 cortes pela base em disco)

Testes da Tarefa
- [x] Unidade: painel, ordens, conta, risco, execução (+ config/splits, motor)
- [x] Integração: Rodadas de buy & hold e CDI; propriedade anti-lookahead; CLI

Requirements
- [x] Mercado de brinquedo (3 ativos, 1 objeto com opções, CDI, 60 pregões, resultados à mão)
- [x] `painel.py`: construído com `BaseEm(fim)`; cursor só avança; `AcessoFuturoError` para data/liberado_em > t; contador; carrega só Universo do Split + extras (ativos com posição/BOVA11) + objetos de opções
- [x] `ordens.py` + `schemas/ordem.v1.json` (inclui `referencia_gatilho`); JSONL; inválida → recusada com motivo, sem interromper
- [x] `conta.py`: caixa, posições (custo médio), direitos, IR a pagar, prejuízos por categoria; patrimônio = caixa + posições
- [x] `risco.py`: convicção × 1%, tetos de `config/backtest.yaml`, lote (100 + fracionário), recusa de proibidos/não permitidos e abaixo do lote
- [x] `execucao.py`: abertura de D+1; sem negócio → não executa; slippage por faixa; participação ≤ 10%; taxa de leilão
- [x] `motor.py`: 10 passos (2, 4, 6, 7, 9 como no-op explícito; teste-espião da ordem); CDI diário no caixa
- [x] Rodada recusada se a base não está apta (CLI código 2; `BaseNaoApta`)
- [x] CLI `mercado backtest rodar --ordens --split [--incluir-teste]`; Teste recusado sem a flag

Etapa 4b (integridade)
- [x] Dados só via `BaseEm` (painel_da_base) e `PainelPIT` no motor; nenhum Parquet/DuckDB direto
- [x] Nada com liberado_em > t chega ao motor (guarda + teste de adulteração + contador)
- [x] Sem integração com corretora, sem credenciais, sem relógio do sistema; dinheiro em Decimal
- [x] Custos via `mercado.regras.custos`

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 2.0 implementada; testes novos passam e não há regressão (as 5 falhas são as mesmas do baseline, externas).
Command: `uv run pytest -q` (suíte completa) ; `uv run pytest -q tests/unit/backtest tests/integracao/backtest` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy`
Exit code: suíte completa 1 (só as 5 falhas pré-existentes do Vault real); backtest 0; ruff 0; mypy 0
Output summary: suíte completa "5 failed, 1973 passed, 35 deselected in 374.47s" (baseline 5 failed, 1822 passed: +151 testes, mesmas 5 falhas `VazamentoNaCopia`); backtest "153 passed in 9.23s"; ruff "All checks passed!", "247 files already formatted"; mypy "Success: no issues found in 95 source files"
Verdict: PASS

## Verification (correções da review thermo-nuclear, 2026-10-11)
VERIFICATION REPORT
-------------------
Claim: Todas as correções da review da Tarefa 2.0 foram aplicadas, menos a observação sobre a execução (participação e "sem negócio" calculados sobre o dia inteiro), que a techspec pede e que já está em PENDENCIAS. As mudanças: o ajustar agora passa pelas Regras de risco; avaliar_ordem devolve variantes tipadas (Abertura, Fechamento, Ajuste, Recusada) e o motor despacha por match; o Comprometido foi enxugado; SplitDesconhecido; config de benchmark como sobreposição sobre a padrão (chave `base`); stop e alvo com até 2 casas; tupla de passos; capital_inicial vindo da Conta; setor escolhido por liberação; ponto de entrada único do painel; recusas datadas dentro da Rodada. Não há regressão.
Command: `uv run pytest -q` (suíte completa) ; `uv run pytest -q tests/unit/backtest tests/integracao/backtest` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy`
Exit code: suíte completa 1 (só as 5 falhas pré-existentes do Vault real, `VazamentoNaCopia` 'drawdown' do Lote risco-001 em staging, já em PENDENCIAS); backtest 0; ruff 0; format 0; mypy 0
Output summary: suíte completa "5 failed, 1996 passed, 35 deselected in 390.95s" (antes: 5 failed, 1973 passed; +23 testes, as mesmas 5 falhas); backtest "176 passed in 9.27s"; ruff "All checks passed!"; "247 files already formatted"; mypy "Success: no issues found in 95 source files"
Verdict: PASS

## Verification (correções da 2ª review thermo-nuclear, 2026-10-11)
VERIFICATION REPORT
-------------------
Claim: Os 11 itens da review foram aplicados, incluindo as reestruturações. (1) `Gatilhos` frozen substitui o trio stop/alvo/prazo em Posicao, Conta.comprar, Conta.ajustar_gatilhos e risco.Ajuste. (2) `Posicao.conviccao` guarda a convicção da abertura, e o stop afrouxado é medido contra ela. (3) `PASSOS_ATE_FECHAMENTO` é tipado `Callable[[Motor, date], None]` e `_passo_ordens` é chamado direto. (4) `TipoEvento` é Literal. (5) `resultado()` faz deepcopy da Conta. (6) `abrir_painel` foi removida (`painel_da_base` é o único ponto de entrada). (7) API sem consumidor removida: `pregao_anterior`/`pregao_seguinte`, `INICIO_PAPER_TRADING`, `Split.contem`. (8) A CLI captura `SemPregoes`. (9) A versão de config com `base` é composta (`benchmark-1+padrao-1`) e o overlay precisa declarar `versao`. (10) Os motivos de participação e de caixa são juntados. (11) Docstring de float → Decimal corrigida. Nenhum item contradiz PRD, techspec ou ADRs. Não há regressão.
Command: `uv run pytest -q` (suíte completa) ; `uv run pytest -q tests/unit/backtest tests/integracao/backtest` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy`
Exit code: suíte completa 1 (só as 5 falhas pré-existentes do Vault real, `VazamentoNaCopia` 'drawdown' do Lote risco-001 em staging, já em PENDENCIAS); backtest 0; ruff 0; format 0; mypy 0
Output summary: suíte completa "5 failed, 2001 passed, 35 deselected in 378.77s" (antes: 5 failed, 1996 passed; +5 testes, as mesmas 5 falhas); backtest "181 passed in 13.05s"; ruff "All checks passed!"; "247 files already formatted"; mypy "Success: no issues found in 95 source files"
Verdict: PASS

## Verification (correções da 3ª review thermo-nuclear, 2026-10-11)
VERIFICATION REPORT
-------------------
Claim: Os 6 itens da review foram aplicados, e nenhum contradiz PRD, techspec ou ADRs. (1) `backtest rodar` usa `SAIDA_NAO_APTA` e `SAIDA_ERRO` em vez dos literais 2 e 1. (2) A faixa da convicção agora tem uma única fonte, `ordens.CONVICCOES = range(1, 6)` + `Conviccao = Annotated[int, Field(ge=1, le=5)]`; `Ordem.conviccao`, `Posicao.__post_init__` e `CfgRisco.fator` usam essa fonte, e o schema JSON não mudou. (3) Uma config base sem `versao` é recusada com "configuração base sem versao". (4) `risco.Compra(setor, valor)` (NamedTuple) é usado em `Comprometido.compras`. (5) Em `execucao` ficou `quantidade = pedida` / `motivos: list[str] = []`. (6) A docstring do pacote foi corrigida para "os Splits fixos (ADR 0002) e a trava do Teste". Não há regressão.
Command: `uv run pytest -q` (suíte completa) ; `uv run pytest -q tests/unit/backtest` ; `uv run ruff check src tests` ; `uv run ruff format src tests` ; `uv run mypy`
Exit code: suíte completa 1 (só as 5 falhas pré-existentes do Vault real, `VazamentoNaCopia` 'drawdown' do Lote risco-001 em staging, já em PENDENCIAS); backtest 0; ruff 0; format 0; mypy 0
Output summary: suíte completa "5 failed, 2004 passed, 35 deselected in 375.44s" (antes: 5 failed, 2001 passed; +3 testes, as mesmas 5 falhas); unit/backtest "166 passed in 4.40s"; ruff "All checks passed!"; "247 files left unchanged"; mypy "Success: no issues found in 95 source files"
Verdict: PASS
