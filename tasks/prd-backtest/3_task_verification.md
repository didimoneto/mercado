# Verification Report — Task 3

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (o único diff era a troca de `status: pending` → `in_progress` no
  frontmatter de `3_task.md`, feita na Etapa 2). Nenhum trabalho parcial da Tarefa 3 no repositório.
- Test baseline (`uv run pytest -q`): 2009 testes, 2001 passing, 8 failing. Das 8: 5 são do Vault real
  (`tests/integracao/vault/...`, `VazamentoNaCopia` 'drawdown' do Lote risco-001 em staging; pré-existentes e já em
  `tasks/PENDENCIAS.md` como `[backtest #1]`); 3 de `test_cfg_backtest.py` foram contaminação da própria baseline
  (a suíte rodava em background enquanto `config/backtest.yaml` ganhava a seção `eventos` antes de `config.py`);
  passam na rodada final.

## Etapa 0
Nenhum conflito bloqueante PRD/TechSpec/ADRs. Duas observações de desenho, resolvidas sem contradizer o PRD:
- RF-20 diz "liquidada pelo último preço negociado"; a techspec diz "no último pregão negociado". Saber no pregão t
  que um ativo não volta a negociar seria lookahead (a base não traz a data de deslistagem). Decisão: detectar após
  `eventos.deslistagem_pregoes_sem_negocio` (21) pregões seguidos sem negócio e liquidar pelo último preço negociado
  no pregão da detecção (preço do RF-20; só a data do caixa difere). Pendência do usuário registrada.
- A techspec lista vencimento/exercício em `eventos.py`; ficam com a Tarefa 5 (opções).
- Dependência (Tarefa 2) `completed`.

## Execution Checklist
Subtarefas
- [x] 3.1 Gatilhos com testes (gap, mesmo pregão, objeto vs prêmio, prazo, day trade) — `tests/unit/backtest/test_gatilhos.py` (23), `test_execucao.py` (gatilho/day trade), `test_motor.py`
- [x] 3.2 Eventos corporativos com testes (1:2, 10:1 com fração, bonificação) — `test_eventos.py`
- [x] 3.3 Proventos com testes (direito na data-com, crédito no pagamento, JCP 15% e 17,5%) — `test_eventos.py`, `test_motor.py`
- [x] 3.4 Deslistagem com teste — `test_eventos.py`, `test_execucao.py`, `test_motor.py`, integração
- [x] 3.5 Integração no mercado de brinquedo com eventos e gatilhos — `tests/integracao/backtest/test_backtest_eventos.py` (10), anti-lookahead estendido
- [x] 3.6 Rodar todos os testes

Critérios de Sucesso
- [x] Patrimônio preservado no desdobramento (exceto a fração em dinheiro) — `test_desdobramento_1_para_2_preserva_patrimonio_e_custo_total`, `test_grupamento_10_para_1_com_fracao_em_dinheiro`, `test_desdobramento_preserva_patrimonio_e_ajusta_gatilhos`
- [x] Provento creditado só na data de pagamento e só para quem tinha posição na data-com — `test_proventos_creditados_no_pagamento_para_quem_tinha_a_data_com`, `test_compra_no_data_ex_nao_tem_direito_ao_provento`, `test_quem_vende_no_data_ex_recebe_o_provento_da_data_com`, `test_provento_tardio_sem_posicao_na_data_com_e_registrado_sem_direito`
- [x] Stop prioritário quando stop e alvo são tocados no mesmo pregão — `test_stop_e_alvo_no_mesmo_pregao_assume_o_stop` (alta e queda)

Testes da Tarefa
- [x] Testes de unidade: gatilhos, eventos, proventos, deslistagem
- [x] Testes de integração: Rodada no brinquedo com resultados esperados (`esperado.py` + LEIAME "Gatilhos, eventos e proventos")

Requirements
- [x] `backtest/gatilhos.py`: mínima/máxima; gap além do stop na abertura; stop e alvo no mesmo pregão → stop; prazo vencido → saída na abertura seguinte; gatilho pelo objeto ou pelo prêmio (`serie_de_referencia` + `ganha_com_alta`; caminho de opções completado na Tarefa 5); aberta e fechada no mesmo pregão → day trade (`Execucao.day_trade`, taxa `vista_day_trade`)
- [x] `backtest/eventos.py`: na data-ex ajusta quantidade e preço médio; fração em dinheiro; direito para posições no fechamento da data-com; crédito no pagamento (JCP líquido do IR vigente da Tarefa 1); deslistagem → liquidação pelo último preço negociado
- [x] Todos os eventos registrados com motivo na trilha (`gatilho`, `prazo_vencido`, `saida_agendada`, `saida_adiada`, `provento_direito`, `provento_sem_direito`, `provento_credito`, `evento_corporativo`, `evento_sem_efeito`, `subscricao_ignorada`, `deslistagem`; `Execucao.motivo_saida`)
- [x] Só usa eventos liberados até t via PainelPIT (`VisaoPregao.proventos_efetivos`; adulteração de proventos liberados depois de t não muda nada até t)

Etapa 4b (integridade)
- [x] Dados só via `PainelPIT` (proventos com guarda `_entregue`); nenhum acesso direto a Parquet/DuckDB
- [x] Nada com `liberado_em > t`: provento tardio só entra no pregão da liberação; teste de adulteração cobre proventos
- [x] Sem rede, sem LLM, sem corretora, sem credenciais
- [x] Regras de mercado: alíquota do JCP de `regras.tributacao`, taxas de `regras.custos`, tipos de evento de `regras.ajuste`; limite de deslistagem é parâmetro de simulação em `config/backtest.yaml` (versão `padrao-2`)
- [x] Dinheiro em `Decimal`, ao centavo; determinístico (posições iteradas em ordem de ticker; sem relógio)

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 3.0 implementada (gatilhos, eventos corporativos, proventos, deslistagem) sem regressão; lint, formato e
mypy strict limpos.
Command: `uv run ruff check -q src tests && uv run ruff format --check -q src tests && uv run mypy` e `uv run pytest -q`
Exit code: ruff/format/mypy 0 ("Success: no issues found in 97 source files"); pytest 1 (só as 5 falhas
pré-existentes do Vault real)
Output summary: `5 failed, 2089 passed, 35 deselected in 380.83s`. Falhas: `test_vault_real_materializa` e
`test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]` (`VazamentoNaCopia`
'drawdown', Lote risco-001 — externo, já em PENDENCIAS). Backtest: `tests/unit/backtest` + `tests/integracao/backtest`
= 269 passed. Testes novos: 85 (2009 → 2094 coletados).
Smoke na base real (não apta, `permitir_nao_apta`): buy & hold ITUB4 2012–2019 com a config de benchmark em 3,4 s;
124 créditos de proventos (R$ 41.287 líquidos, R$ 3.925 de IR no JCP), desdobramento de 2018-11-21 2931 → 4396
(razão 1,5) com fração de R$ 17,57; nenhum gatilho, deslistagem ou evento sem efeito espúrio.
Verdict: PASS

Ajuste final (depois da suíte inteira): o motor passou a registrar `evento_sem_efeito` também quando um
desdobramento/grupamento chega para uma posição que existia na data-com mas já saiu. Re-verificado com
`uv run ruff check -q src && uv run ruff format --check -q src && uv run mypy` (limpo) e
`uv run pytest -q tests/unit/backtest tests/integracao/backtest` → 269 passed (exit 0). Verdict: PASS

## Verification — correções da review thermo-nuclear (rodada 1)

Aplicados todos os 10 itens de `3_task_review.md`: C1 (cancelamento da Abertura na fila no data-ex de evento de razão,
opção (a); a escolha (a)/(b) ficou como pendência do usuário), M1 (`eventos.aplicar_grupo` com fatos tipados), M2
(`_vender` como única fábrica de venda e `_vender_no_leilao`), M3 (`saidas: dict[str, Saida]`, limpas num ponto só),
e os menores 1–6 (preço da data-com por `ultima_barra(ate=)`, contagem explícita contra o histórico carregado, `_num`
na trilha, `serie_de_referencia` removida, `eventos.deslistagem` no lugar do wrapper, `ResultadoGatilho`). O item de
Requirements acima que cita `serie_de_referencia` fica substituído: a escolha da série das opções entra na Tarefa 5.

VERIFICATION REPORT
-------------------
Claim: correções da review da Tarefa 3.0 aplicadas sem regressão; o bug C1 está coberto por testes que falham sem a
correção; lint, formato e mypy strict limpos.
Command: `uv run ruff check -q src tests && uv run ruff format --check -q src tests && uv run mypy` e `uv run pytest -q`
Exit code: ruff/format/mypy 0 ("Success: no issues found in 97 source files"); pytest 1 (só as 5 falhas
pré-existentes do Vault real)
Output summary: `5 failed, 2101 passed, 35 deselected in 387.98s`. Falhas: `test_vault_real_materializa` e
`test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]` (`VazamentoNaCopia`
'drawdown' em 00-mapa.md/risco/mapa-risco.md, Lote risco-001: dado externo do Vault, já em PENDENCIAS, idênticas às
da verificação anterior). Backtest: `tests/unit/backtest` + `tests/integracao/backtest` = 282 passed (eram 269).
Reprodução de C1 com `eventos.cancela_abertura` desligado: compra 260 a 17,03 e venda no stop como day trade no
pregão 40 (a trilha já mostra "a 17.01", normalizado); com a correção, `NaoExecutada` no 40, sem execução nem gatilho.
Testes novos: aplicar_grupo (5 ramos), cancela_abertura, deslistagem (detecção inteira), ultima_barra(ate=), motor
(cancelamento no data-ex, compra no data-ex executa, fração de evento tardio sem negócio na data-com no 1º pregão de
Conta recebida, prazo antes do histórico carregado falha, trilha sem escala crua, saída agendada velha não vende a
recompra) e cenário no brinquedo.
Ajuste depois da suíte inteira: a limpeza das saídas foi movida para antes das compras do passo 3 (com a limpeza no
fim do passo, a saída de uma posição que saiu no gatilho vendia a recompra do mesmo ativo; o teste novo falhava
antes da mudança). Re-verificado: ruff/format/mypy limpos e `uv run pytest -q tests/unit/backtest
tests/integracao/backtest` → 282 passed (exit 0).
Verdict: PASS

## Verification — correções da review thermo-nuclear (rodada 2)

Aplicados os 6 itens: (crítico) `eventos.aplicar_grupo` decide se a razão de um evento se aplica à posição atual por
`posicao.aberta_em > grupo.data_com` → `SemEfeito("aberta_depois_da_data_com")` (antes `na_data_com == 0`, que deixava
um evento tardio multiplicar uma posição reaberta entre o data-ex e a liberação); `na_data_com` decide só o direito em
dinheiro; fixture do teste antigo corrigida (`aberta_em=EX`). Menores: `rodar` registra `saida_adiada` ("a Rodada
terminou antes do leilão de execução") para cada saída que restar e limpa `_estado.saidas`; sem fracionário, o resto
abaixo do lote de uma saída da posição inteira vai junto (`execucao._quantidade_da_saida`, usado no leilão e no
gatilho; pendência "só conferir" registrada); teste da deslistagem antes do primeiro pregão carregado;
`_cancelar_aberturas` numa passada (`fica`/`canceladas`, sem igualdade de dataclass); parágrafo de `aplicar_grupo`
movido para depois da lista de tópicos na docstring de `eventos`.

VERIFICATION REPORT
-------------------
Claim: correções da rodada 2 da review da Tarefa 3.0 aplicadas sem regressão; o bug crítico está coberto por testes
que falham sem a correção; lint, formato e mypy strict limpos.
Command: `uv run ruff check -q src tests && uv run ruff format --check -q src tests && uv run mypy` e `uv run pytest -q`
Exit code: ruff/format/mypy 0 ("Success: no issues found in 97 source files"); pytest 1 (só as 5 falhas
pré-existentes do Vault real)
Output summary: `5 failed, 2111 passed, 35 deselected in 376.02s`. Falhas: `test_vault_real_materializa` e
`test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]` (`VazamentoNaCopia`
'drawdown', Lote risco-001: dado externo do Vault, já em PENDENCIAS como [backtest #1], idênticas às das verificações
anteriores). Backtest: `tests/unit/backtest` + `tests/integracao/backtest` = 291 passed (eram 282).
Reprodução do crítico com a condição antiga (`elif na_data_com == 0`) restaurada temporariamente:
`test_eventos.py::test_razao_tardia_nao_ajusta_posicao_reaberta_depois_da_data_com` e
`test_motor.py::test_razao_tardia_nao_ajusta_a_posicao_reaberta_entre_o_data_ex_e_a_liberacao` falham (posição
multiplicada); com a correção, passam. Testes novos (9): eventos (reprodução 1:2 200 ações aberta em 15/05, liberação
20/05 → SemEfeito com quantidade, stop e custo intactos; aberta na própria data-com é ajustada), motor (venda no 13 e
recompra no 15 entre o data-ex 11 e a liberação 20 de PETR4; deslistagem com último negócio antes do histórico
carregado → RuntimeError; saída agendada no último pregão fica como `saida_adiada`), execução sem fracionário
(saída e fechamento de 30 ações; 550/850 com teto 500; gatilho 830 → 530 e resta 300).
Verdict: PASS

## Verification — correções da review thermo-nuclear (rodada 3)

Único item (menor, só documentação): o evento de razão liberado depois do data-ex não tinha pendência para o usuário,
só nota na memória. Acrescentado em `tasks/PENDENCIAS.md` o item `[prd-backtest #3] Evento de razão liberado depois do
data-ex (1–2 casos na base)`. Ele descreve: Abertura da data-com não cancelada e executada no data-ex na escala antiga,
com stop que pode disparar como day trade; stop/alvo na escala antiga depois da liberação; posição da data-com com
quantidade antiga marcada ao preço ajustado até a liberação; sem lookahead. Opções: (a) aceitar, (b) tratar como
conhecido no data-ex (olha o futuro), (c) excluir do Universo. Nenhum código mudou.

VERIFICATION REPORT
-------------------
Claim: item da rodada 3 aplicado (pendência registrada) sem mudança de código e sem regressão.
Command: `uv run pytest -q`
Exit code: 1 (só as 5 falhas pré-existentes do Vault real)
Output summary: `5 failed, 2111 passed, 35 deselected in 374.72s`. Falhas: `test_vault_real_materializa` e
`test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]` (`VazamentoNaCopia`
'drawdown', Lote risco-001: dado externo do Vault que depende de decisão do usuário, já em PENDENCIAS como
[backtest #1]; idênticas às das verificações anteriores). Mesma contagem de testes da rodada 2.
Verdict: PASS
