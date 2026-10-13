# Verification Report — Task 1

## Pre-Change Signal
- git diff --stat baseline: árvore limpa em `502417e` (só `tasks/prd-revisor/1_task.md` com status → in_progress).
- Test baseline (`uv run pytest -q`, antes de qualquer arquivo da tarefa): 3159 coletados, **3153 passed, 6 failed**,
  40 deselected (978 s). As 6 falhas são pré-existentes, do Vault real (`knowledge/`), já registradas em
  `tasks/PENDENCIAS.md` como `[backtest #1]` (VazamentoNaCopia 'drawdown' pelo Lote risco-001 em staging) e
  `[backtest #9]` (Hypothesis sorteia d=2026-09-30, falso positivo no `.origem.json`):
  - `tests/integracao/vault/test_vault_materializar_temporal.py::test_propriedade_copia_nao_menciona_nota_oculta`
  - `tests/integracao/vault/test_vault_materializar_temporal.py::test_vault_real_materializa`
  - `tests/integracao/vault/test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-13]`

## Etapa 0
Nenhum conflito detectado entre PRD, TechSpec e ADRs 0002/0003/0013 (critério ΔSharpe ≥ 0,10 e DD ≤ 20%; estatísticas
robustas informativas; Teste a cada 5 Promoções com alerta 0,5×/20%). Sem dependências.

## Execution Checklist
- [x] 1.1 Critérios com testes de fronteira (+0,09/+0,10 em 5 pares, inclusive 1,10→1,20; DD 20,0%/20,1%)
- [x] 1.2 Sharpe deflacionado contra o exemplo publicado (Bailey & López de Prado 2014: SR0 0,1132; DSR 0,9004)
- [x] 1.3 Bootstrap pareado (semente reprodutível, IC [0,0] para séries iguais, IC > 0 / < 0 em casos claros)
- [x] 1.4 Contador (`validacao/contador.json` por carga_id, idempotente, alerta 30/31) e alerta do Teste (0,5×; DD)
- [x] 1.5 Todos os testes rodados (suíte inteira + ruff + mypy)
- [x] Todos os casos de fronteira corretos
- [x] Sharpe deflacionado reproduz o exemplo de referência
- [x] Testes de unidade: todas as funções (`tests/unit/revisor/test_selecao.py`, `test_config_ciclo.py`)
- [x] Testes de integração: critérios, bootstrap, contador/DSR e alerta sobre Rodadas gravadas do brinquedo
  (`tests/integracao/revisor/test_selecao_rodadas_brinquedo.py`)
- [x] `revisor/selecao.py` sem I/O de LLM, com `criterio_candidata`, `criterio_promocao`, `sharpe_deflacionado`,
  `bootstrap_pareado`, contador e `alerta_teste`
- [x] Parâmetros (0,10; 20%; 30; 0,5; 5 Promoções; bootstrap) em `config/ciclo.yaml`

## Etapa 4b (integridade)
- Sem leitura de dados de mercado (funções recebem `Metricas`/patrimônio do chamador); sem LLM; sem relógio;
  bootstrap com semente; contador fora de qualquer workspace de agente; nenhuma credencial; nenhuma ordem real.
- Seleção recusa `Metricas` fora da Validação; alerta do Teste exige Teste + Validação (ADR 0002).

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 1.0 implementada; testes novos passam e não há regressão (mesmas 6 falhas pré-existentes do baseline).
Command: `uv run pytest -q -p no:cacheprovider` ; `uv run pytest -q tests/unit/revisor tests/integracao/revisor` ;
`uv run ruff check src tests` ; `uv run ruff format --check <arquivos novos>` ; `uv run mypy`
Exit code: suíte inteira 1 (só as 6 falhas pré-existentes, idênticas às do baseline — diff vazio da lista FAILED);
testes da tarefa 0; ruff 0; mypy 0.
Output summary: suíte: `6 failed, 3249 passed, 40 deselected in 974.45s` (+96 testes novos, todos passando);
tarefa: `96 passed`; ruff `All checks passed!`; format `7 files already formatted`; mypy
`Success: no issues found in 177 source files`.
Verdict: PASS

## Review
Etapa 7 (review @task-reviewer) pulada por instrução do orquestrador: outra etapa fará a review.

---

# Verification Report — Task 1 (review thermo-nuclear aplicada, 2026-10-13)

## Mudanças (itens da `1_task_review.md`)
- m1 `bootstrap_pareado(r_cand, r_vig, cfg: CfgBootstrap | None = None)`; checagem redundante de n/nível removida.
- m2 `ContagemTentativas(carga_id, sharpes, limite)` com `tentativas`/`variancia`/`alerta` como `@computed_field`.
- m3 `sharpe_deflacionado_da_rodada` levanta `ValueError` com contagem vazia (sem `max(..., 1)`).
- m4 `registrar_na_validacao(*, caminho=ARQUIVO_CONTADOR, carga_id, versao, sharpe, cfg=None)`.
- m5 `_exigir_carga`: `if not carga_id` (teste só com `""`, sem `type: ignore`).
- m6 **não aplicado**: decisão do usuário (PENDENCIAS `[prd-revisor #1]` m6, já registrada); mantido como está.
- m7 casos com Sharpe da Validação ≤ 0 fixados em `test_alerta_do_teste_pelo_sharpe`; regra literal mantida até a
  decisão do usuário (PENDENCIAS `[prd-revisor #1]` m7, já registrada).
- m8 `backtest.metricas.DESVIO_NULO` público, importado por `revisor.selecao`.
- m9 contador movido para `src/mercado/revisor/contador.py` (testes em `tests/unit/revisor/test_contador.py`);
  `selecao.py` só com funções puras. Trava entre processos não adicionada (condicional a Ciclo paralelo; follow-up).
- m10 `tests/fixtures/metricas_revisor.py` → `tests/fixtures/metricas_sinteticas.py` com `**trocas` (merge por seção);
  `tests/unit/backtest/test_dashboard.py::_metricas` delega a ela.

VERIFICATION REPORT
-------------------
Claim: Correções m1–m5 e m7–m10 da review aplicadas (m6 pendente de decisão do usuário); sem regressão.
Command: `uv run pytest -q -p no:cacheprovider -o tmp_path_retention_count=1` (log em
`data/logs/revisor_t1_review_pytest.log`) ; `uv run pytest -q tests/unit/revisor tests/integracao/revisor
tests/unit/backtest` ; `uv run ruff check src tests` ; `uv run ruff format --check <arquivos tocados>` ; `uv run mypy`
Exit code: suíte inteira 1 (só as 6 falhas pré-existentes do Vault real, idênticas ao baseline:
`test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta,test_vault_real_materializa}` e
`test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-13]`,
pendências `[backtest #1]`/`[backtest #9]`); alvos 0; ruff 0; format 0; mypy 0.
Output summary: suíte `6 failed, 3255 passed, 40 deselected in 956.13s`; alvos `722 passed`; ruff `All checks
passed!`; format `11 files left unchanged`; mypy `Success: no issues found in 178 source files`.
Verdict: PASS

---

# Verification Report — Task 1 (review thermo-nuclear rodada 2 aplicada, 2026-10-13)

## Mudanças
- `ContagemTentativas`: `tentativas`/`variancia`/`alerta` como `@property` comum; dump de 3 campos com ida e volta
  (`model_validate(k.model_dump()) == k`, também via JSON) fixada em `test_contagem_deriva_dos_sharpes`.
- `ler_contador(caminho)` / `gravar_contador(contador, caminho)` com caminho obrigatório; padrão `ARQUIVO_CONTADOR` só
  no `registrar_na_validacao` (por nome). Novo `test_io_do_contador_exige_caminho`.
- `ModeloRevisor` em `src/mercado/revisor/modelos.py`, usado por `selecao` e `contador` (sem `_Modelo` duplicado).
- `tests/fixtures/metricas_sinteticas.py` com `is not None`; `test_dashboard._metricas` mescla `custos_ir`; teste de
  drawdown sem o spread redundante.
- `techspec.md` "Interfaces Principais": assinaturas reais + `revisor/contador.py` + nota de desvio (memory/task_1.md).

VERIFICATION REPORT
-------------------
Claim: Os 5 itens da review rodada 2 aplicados, sem regressão.
Command: `uv run pytest -q -p no:cacheprovider -o tmp_path_retention_count=1` (log em
`data/logs/revisor_t1_review2_pytest.log`) ; `uv run pytest -q tests/unit/revisor tests/integracao/revisor
tests/unit/backtest` ; `uv run ruff check src tests` ; `uv run ruff format <arquivos tocados>` ; `uv run mypy`
Exit code: suíte inteira 1 (só as 6 falhas pré-existentes do Vault real, idênticas ao baseline:
`test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta,test_vault_real_materializa}` e
`test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-13]`,
pendências `[backtest #1]`/`[backtest #9]`); alvos 0; ruff 0; format 0; mypy 0.
Output summary: suíte `6 failed, 3256 passed, 40 deselected in 919.68s`; alvos `723 passed`; ruff `All checks
passed!`; format `10 files left unchanged`; mypy `Success: no issues found in 179 source files`.
Verdict: PASS

---

# Verification Report — Task 1 (review thermo-nuclear rodada 3 aplicada, 2026-10-13)

## Mudanças
- `selecao.sharpe_deflacionado_da_rodada`: `np.std(x, ddof=1)` calculado uma vez (`desvio`), usado na guarda e no SR.
- `contador.ContagemTentativas.variancia`: `statistics.variance` (None com < 2); import de numpy removido.
- `contador.contagem`: `_exigir_carga` mantido pela mensagem de domínio, com comentário sobre a redundância com
  `min_length=1`.
- `memory/task_1.md`: lista de arquivos corrigida (`metricas_sinteticas.py`, `contador.py`, `modelos.py`,
  `test_contador.py`); `memory/MEMORY.md`: Handoff `ModeloRevisor` e "Estado Atual" com selecao + contador + modelos +
  config.

VERIFICATION REPORT
-------------------
Claim: Os 4 itens da review rodada 3 aplicados, sem regressão.
Command: `uv run pytest -q -p no:cacheprovider` (log em `data/logs/revisor_t1_review3_pytest.log`) ;
`uv run pytest -q tests/unit/revisor tests/integracao/revisor tests/unit/backtest` ; `uv run ruff check src tests` ;
`uv run ruff format --check src/mercado/revisor` ; `uv run mypy`
Exit code: suíte inteira 1 (só as 6 falhas pré-existentes do Vault real, idênticas ao baseline:
`test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta,test_vault_real_materializa}` e
`test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-13]`,
pendências `[backtest #1]`/`[backtest #9]`); alvos 0; ruff 0; format 0; mypy 0.
Output summary: suíte `6 failed, 3256 passed, 40 deselected in 980.61s`; alvos `723 passed`; ruff `All checks
passed!`; format `5 files already formatted`; mypy `Success: no issues found in 179 source files`.
Verdict: PASS
