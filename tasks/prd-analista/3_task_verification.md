# Verification Report — Task 3

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. PRD RF-12 a RF-16 (Decisão estruturada, revisão obrigatória, 0–3 novas, Decisão inválida →
nova tentativa, markdown, conversão com rejeição por regra) e techspec (`Decisao`/`RevisaoPosicao`/`OperacaoNova`,
validação em duas camadas, `conversao.py`, `render.py`) coincidem; ADRs 0001/0011 respeitados. Única extensão:
a validação recebe um `ContextoDecisao` (Conta + Universo + preços/séries de D) em vez de `(d, conta)`
(assinatura final: `v = validar(bruto, ctx, anon)` → `para_ordens(v)`, com o `ctx` guardado na `Validacao`), porque a assinatura da techspec não tinha o Universo que o próprio requisito exige (registrado na memória).
Dependências da task: nenhuma (`dependencies: []`).

## Pre-Change Signal
- `git status --short` / `git diff --stat` baseline: só `tasks/prd-analista/3_task.md` (status `in_progress`).
- Test baseline (`uv run pytest -q`): 2733 testes, **2727 passando, 6 falhando** (pré-existentes, Vault real do PRD
  `memoria-vault`: `VazamentoNaCopia` por 'drawdown' em `knowledge/00-mapa.md` e `risco/mapa-risco.md`; já em
  `tasks/PENDENCIAS.md` `[backtest #1]`):
  `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta,test_vault_real_materializa}`,
  `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-12]`.

## Execution Checklist
- [x] 3.1 Schema e modelos com testes (válidos e inválidos): `schemas/decisao.v1.json` gerado de `Decisao` (teste de
      atualização), `test_schema_*` (4 novas, convicção 0/6, prazo 0/−3, campos ausentes/extras/enum/texto vazio,
      stop ≤ 0, JSON quebrado, versão errada).
- [x] 3.2 Validação semântica, um teste por regra: posição sem revisão; revisada 2×; id inexistente; novo_stop fora de
      `ajustar`; `ajustar` vazio; stop de ação afrouxado além do risco da convicção da abertura; stop/alvo do lado errado no ajuste (ação, call pelo objeto, trava de crédito pelo
      prêmio, com e sem série resolvida); > 2 casas; fora do Universo; instrumento não permitido; lado errado em ação,
      put pelo objeto e venda coberta pelo prêmio; prêmio em ação; ação com séries; objeto fora do Universo de opções;
      8 casos de séries incoerentes + vencimentos diferentes; série sem prêmio; uma posição por ativo; venda coberta sem
      ações (inclusive fechando a ação, e não bloqueada por fechar uma estrutura); várias violações juntas.
- [x] 3.3 Conversão em Ordens com testes por tipo (manter, abrir ação, abrir estrutura, ajustar ação, ajustar estrutura
      pelo prêmio, fechar, ordem revisões→novas, tudo-ou-nada, gancho do anonimizado) + propriedade (300 exemplos):
      Decisão válida → Ordens que voltam idênticas por `linha_jsonl`/`ler_ordens_de_texto` e conferem com
      `schemas/ordem.v1.json`; inválida → `DecisaoInvalida`.
- [x] 3.4 Render com teste de conteúdo (aviso, D, seções, revisão por posição, novas com Tese/invalidação, notas como
      `[[links]]`, Conta vazia, posição fora da carteira, determinismo).
- [x] 3.5 Todos os testes rodados (abaixo).
- [x] Critério: cada violação gera mensagem específica (asserts de texto exato por regra).
- [x] Critério: toda Decisão válida gera Ordens aceitas pelo validador do motor (propriedade + integração com
      `receber_ordens` do motor sem nenhuma recusa).
- [x] Testes de unidade: schema, regras, conversão, render (`tests/unit/analista/`, 64).
- [x] Testes de integração: Decisão → Ordens → motor no mercado de brinquedo (`tests/integracao/analista/`, 5): abre
      ação + call + trava; depois ajusta, fecha a call, mantém a trava e abre ETF + venda coberta + put; nenhuma
      recusa; posições e execuções conferidas; Decisão inválida não converte nada; markdown da revisão.
- [x] Requirements: modelos e schema; validação com mensagens; conversão com Tese/`id_tese` e gancho
      `Desanonimizador`; `decisao.md` com aviso, cenário, revisão, novas com Tese e invalidação, notas do Vault.

Nota: depois da primeira verificação (2795 passados), o afrouxamento de stop de ação além do risco da convicção da
abertura (`risco._avaliar_ajuste`) virou regra da camada 2 (`ContextoDecisao.cfg`), para que o critério "toda Decisão
válida gera Ordens aceitas" valha também nesse caso; a verificação abaixo é a rodada nova, completa.

## Etapa 4b — Integridade
- [x] Nenhuma leitura de dados fora de `PainelPIT`/`VisaoPregao` (contexto do motor) e `ContaView`; nada de D+1.
- [x] Sem relógio do sistema: ids e markdown determinísticos; dinheiro como `Decimal` na fronteira da Ordem
      (`em_reais`, sem arredondar).
- [x] Sem credenciais, sem corretora, sem arquivo baixado; nenhum agente chamado (task sem LLM).
- [x] Regras de direção/séries reusadas do motor (`risco`, `risco_opcoes`, `estruturas`), sem duplicar.

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 3.0 implementada; testes novos (69) passam; nenhuma regressão (as 6 falhas são as mesmas do baseline,
pré-existentes e fora do escopo).
Command: `uv run pytest -q -p no:cacheprovider` (+ `uv run pytest -q tests/unit/analista tests/integracao/analista`,
`uv run ruff check`/`ruff format --check` nos arquivos novos, `uv run mypy src/mercado/analista`)
Exit code: 1 na suíte inteira (só as 6 falhas pré-existentes do Vault real); 0 nos testes da task, ruff e mypy.
Output summary: `6 failed, 2796 passed, 37 deselected in 579.91s` (baseline `6 failed, 2727 passed`; +69 testes
novos, mesmas 6 falhas); `tests/unit/analista tests/integracao/analista`: `69 passed`; ruff "All checks passed!";
mypy "Success: no issues found in 4 source files".
Verdict: PASS

## Verification — correções da revisão thermo-nuclear (2026-10-12)
VERIFICATION REPORT
-------------------
Claim: Todas as 12 correções da `3_task_review.md` aplicadas (C1, M1–M3, m1–m8). Highlights: C1 (fechar ações
que cobrem venda coberta → erro específico da camada 2). Referência do `ajustar` e laço de séries agora pelo motor
(`referencia_do_gatilho`, `resolver_series`, `stop_afrouxado_demais`). Camada 2 movida para `analista/regras.py`.
Porta única `validar(bruto, ctx, anon)` → `para_ordens(validacao, ctx)`. Nova propriedade contra o motor
(`risco.avaliar_ordem` sobre a Conta real com venda coberta). Sem regressão.
Command: `uv run pytest -q -p no:cacheprovider` (log: `data/logs/pytest_analista_t3_fix.log`), mais
`uv run pytest -q tests/unit/analista tests/integracao/analista tests/unit/backtest`, `uv run ruff check`/`ruff format
--check` e `uv run mypy src/mercado/analista src/mercado/snapshot src/mercado/backtest`.
Exit code: 1 na suíte inteira. Só falham as mesmas 6 do baseline (Vault real, `VazamentoNaCopia` 'drawdown', já em
`tasks/PENDENCIAS.md` `[backtest #1]`, fora do escopo). 0 nos testes da task e do motor, em ruff e em mypy.
Output summary:
- Suíte inteira: `6 failed, 2804 passed, 37 deselected in 583.90s`. Antes: `6 failed, 2796 passed`, ou seja +8 testes
  líquidos. A lista de falhas é idêntica: `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta,test_vault_real_materializa}`
  e `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-12]`.
- `tests/unit/analista`: 71 passed. `tests/integracao/analista`: 6 passed. `tests/unit/backtest`: 612 passed.
- ruff: "All checks passed!". mypy: "Success: no issues found in 64 source files".
- Teste de mutação manual: desligando a regra C1, a nova propriedade do motor falha (`assert 600 == 1000`, um
  Fechamento parcial). Restaurada depois.
Verdict: PASS

## Verification — correções da 2ª revisão thermo-nuclear (2026-10-12)
VERIFICATION REPORT
-------------------
Claim: As 5 correções menores da 2ª revisão foram aplicadas, sem regressão:
- m1: memória e verificação agora com a API real, `v = validar(bruto, ctx, anon)` → `para_ordens(v)`, e `regras` na
  lista de módulos.
- m2: `PosicaoView.acoes_cobertas` grava `Conta.acoes_cobertas` do motor. `ContaView.acoes_cobertas/acoes_livres` e
  `_regra_fechamento` leem esse campo; a view não refaz a conta.
- m3: `RiscoView.das_regras(cfg)` confere todas as Regras e todos os tetos calculados, e `ContextoDecisao` usa essa
  conferência.
- m4: pendência `[prd-analista #3]` (c) completada, só com acréscimo.
- m5: `Validacao` guarda o `ctx` e `para_ordens(validacao)` converte nesse contexto. A assinatura perdeu o `ctx`, e
  não há mais como converter contra outra Conta ou outro D.
Command: `uv run pytest -q` (suíte inteira), `uv run pytest -q tests/unit/analista tests/integracao/analista`,
`uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy src`.
Exit code: 1 na suíte inteira. Só falham as mesmas 6 do baseline (Vault real, `VazamentoNaCopia` 'drawdown',
pendência `[backtest #1]`, fora do escopo). 0 nos testes da task, em ruff e em mypy.
Output summary:
- Suíte inteira: `6 failed, 2815 passed, 37 deselected in 597.99s`. Antes: `6 failed, 2804 passed`, ou seja +11 testes
  (9 casos de `test_contexto_recusa_conta_montada_com_outras_regras`, `test_acoes_cobertas_vem_do_motor_e_nao_da_view`
  e `test_para_ordens_converte_no_contexto_da_validacao`). A lista de falhas é idêntica à do baseline.
- `tests/unit/analista tests/integracao/analista`: 88 passed. ruff: "All checks passed!" e "354 files already
  formatted". mypy: "Success: no issues found in 151 source files".
- Teste de mutação manual (m3): com a guarda antiga (só `instrumentos_permitidos`), 8 dos 9 casos do teste novo
  falham. Restaurada depois.
Verdict: PASS

## Verification — correções da 3ª revisão thermo-nuclear (2026-10-12)
VERIFICATION REPORT
-------------------
Claim: As 3 correções menores da 3ª revisão foram aplicadas, sem regressão:
- Fonte única do quadro das Regras: `_numeros_das_regras(...) -> _NumerosDasRegras` (TypedDict) em
  `snapshot/conta.py`. `conta_view` monta `RiscoView(..., **_numeros_das_regras(...))` e `RiscoView.das_regras`
  confere campo a campo contra a mesma função.
- Memória `task_3.md`: `regras.py` entrou nos arquivos novos. Os 3 arquivos existentes modificados (`backtest/risco.py`,
  `backtest/risco_opcoes.py`, `snapshot/conta.py`) estão listados, cada um com o que mudou.
- `_Carteira` sem `acoes`: `_regras_nova_acao` e `_regra_venda_coberta` usam `ctx.conta.acao(op.ativo)`.
Command: `uv run pytest -q` (suíte inteira), `uv run pytest -q --lf`,
`uv run pytest -q tests/unit/analista tests/integracao/analista tests/unit/snapshot`, `uv run ruff check .`,
`uv run ruff format --check src tests`, `uv run mypy src`.
Exit code: 1 na suíte inteira. Só falham as mesmas 6 do baseline (Vault real, pendência `[backtest #1]`, fora do
escopo). 0 nos testes da task, em ruff e em mypy.
Output summary:
- Suíte inteira: `6 failed, 2816 passed, 37 deselected in 575.75s`. Antes: `6 failed, 2815 passed`, ou seja +1 teste
  (`test_das_regras_confere_cada_campo_que_vem_das_regras`). `--lf` dá as mesmas 6: 2 em
  `test_vault_materializar_temporal` e 4 em `test_vault_nucleo_real`.
- analista + snapshot: 211 passed. ruff: "All checks passed!" e "354 files already formatted". mypy: "Success: no
  issues found in 151 source files". O mypy também confere o `**` do TypedDict contra os campos de `RiscoView`.
Verdict: PASS
