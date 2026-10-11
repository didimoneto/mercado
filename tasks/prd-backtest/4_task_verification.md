# Verification Report — Task 4

## Pre-Change Signal
- git diff --stat baseline (início desta execução): o repositório já trazia trabalho parcial da Tarefa 4 de uma
  execução anterior interrompida — `?? src/mercado/backtest/ir.py`, `tests/unit/backtest/test_ir.py`,
  `tests/integracao/backtest/test_backtest_ir.py` e
  ```
  src/mercado/backtest/conta.py                |  29 ++++++-
  src/mercado/backtest/execucao.py             |   4 +
  src/mercado/backtest/motor.py                |  94 ++++++++++++++++++++--
  tasks/PENDENCIAS.md                          |   2 +
  tasks/prd-backtest/4_task.md                 |   2 +-
  tests/fixtures/mercado_brinquedo/LEIAME.md   |  59 ++++++++++++++
  tests/fixtures/mercado_brinquedo/__init__.py |  15 ++++
  tests/fixtures/mercado_brinquedo/esperado.py | 114 +++++++++++++++++++++++++++
  tests/unit/backtest/test_motor.py            |  64 ++++++++++++++-
  ```
  Esse trabalho foi conferido, completado e verificado.
- Test baseline: antes da Tarefa 4 (fim da Tarefa 3, HEAD `167b97d`): 2111 passed, 5 failed (Vault real,
  `VazamentoNaCopia` 'drawdown', pré-existentes, `[backtest #1]` em PENDENCIAS). Com o trabalho parcial (1ª rodada
  desta execução): 2158 passed, 5 failed (as mesmas 5).

## Etapa 0
Nenhum conflito detectado entre PRD (RF-22 a RF-25), techspec ("Modelos de Dados" IR, passo 9) e ADRs. Dependência
(Tarefa 3) `completed` e `[x]` em tasks.md. Pontos que a IN 1.585 não fecha (soma da isenção, perda em mês isento,
dispensa do IRRF, crédito de IRRF, IRRF de opções) e simplificações da simulação foram decididos e registrados em
`tasks/PENDENCIAS.md` (`[prd-backtest #4]`, 2 itens).

## Execution Checklist
Subtarefas
- [x] 4.1 Casos à mão derivados da IN 1.585, documentados — `tests/unit/backtest/test_ir.py` (35 testes, a conta em cada teste)
- [x] 4.2 Custo médio e day trade (FIFO intradiário) — `test_custo_medio_ponderado_com_custos_vem_da_conta`, `test_day_trade_*`, `test_fifo_intradiario_*`, `test_saida_parcial_*`
- [x] 4.3 Isenção, alíquotas e IRRF — `test_venda_de_acao_de_10_mil_*`, `test_venda_de_etf_de_10_mil_*`, `test_limite_da_isencao_e_inclusivo`, `test_irrf_*`, `test_venda_por_exercicio_*`
- [x] 4.4 Compensação por categoria — `test_prejuizo_*`, `test_perda_com_acoes_em_mes_isento_*`
- [x] 4.5 DARF no mês seguinte e passo 9 do motor — `test_irrf_sai_na_apuracao_e_darf_*`, `test_darf_*` (test_ir e test_motor), `test_ultimo_pregao_do_mes_*`, `test_fim_da_rodada_antes_do_fim_do_painel_fecha_o_mes_dela`
- [x] 4.6 Integração no brinquedo (jan: prejuízo sem isenção; fev: ETF tributado + day trade com perda; mar: ações isentas + day trade compensado) — `tests/integracao/backtest/test_backtest_ir.py` (7)
- [x] 4.7 Rodar todos os testes — abaixo

Critérios de Sucesso
- [x] Casos à mão batem centavo a centavo — test_ir.py (Decimal, igualdade exata) e `test_ir_parquet_bate_centavo_a_centavo`
- [x] ETF de R$ 10 mil com lucro paga IR; ação de R$ 10 mil com lucro não paga — `test_venda_de_etf_de_10_mil_com_lucro_paga_ir`, `test_venda_de_acao_de_10_mil_com_lucro_e_isenta`
- [x] Prejuízo de day trade não compensa lucro comum — `test_prejuizo_de_day_trade_nao_compensa_lucro_comum`, `test_criterios_isencao_etf_e_day_trade`

Testes da Tarefa
- [x] Unidade: custo médio, day trade, isenção, IRRF, compensação, DARF — test_ir.py + 6 de IR em test_motor.py
- [x] Integração: Rodada no brinquedo com `ir.parquet` esperado — test_backtest_ir.py

Requirements
- [x] `backtest/ir.py`: custo médio ponderado (da Conta); day trade FIFO intradiário
- [x] comum 15%, day trade 20% (de `regras_ir(t).aliquota`)
- [x] isenção ≤ R$ 20 mil só para ações à vista (exclui ETF, opções, exercício; day trade fora)
- [x] prêmio no custo/preço no exercício (`ir.valor_com_premio`); pó = venda a zero (`motivo_saida="po"`): ganchos para a Tarefa 5
- [x] IRRF 0,005% (venda à vista; soma positiva dos prêmios do dia; não no exercício; dispensa ≤ R$ 1) e 1% day trade, abatidos do DARF
- [x] prejuízo sem prazo por categoria
- [x] apuração no último pregão do mês; DARF no último pregão do mês seguinte
- [x] registro mensal `ir.parquet` (`ir.SCHEMA_IR`, `quadro_ir`/`gravar_ir`: base, isenção, prejuízo usado/acumulado, IRRF, DARF)
- [x] regras e alíquotas só de `regras/tributacao.py` (nenhum número em `ir.py`)

Etapa 4b (integridade)
- [x] Nenhuma leitura de dados nova: `ir.py` só recebe execuções do motor; o motor usa `painel.pregoes` (exceção
      declarada do calendário) para o último pregão do mês.
- [x] Nada futuro chega ao IR (classificação por pregão já processado; apuração no último pregão do mês).
- [x] Sem relógio do sistema; dinheiro em `Decimal` ao centavo (ROUND_HALF_UP); determinístico.
- [x] Regras de tributação só em `mercado.regras.tributacao` + `config/regras/tributacao.yaml`.
- [x] Sem rede, sem LLM, sem corretora, sem credenciais; revisor/Teste não tocados.

## Verification
VERIFICATION REPORT
-------------------
Claim: IR mensal completo (ir.py + passo 9 do motor + brinquedo) implementado; testes novos passam; nenhuma regressão
(as únicas falhas são as 5 pré-existentes do Vault real, alheias ao backtest).
Command: `uv run pytest -q -p no:cacheprovider` (+ `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy src`)
Exit code: pytest 1 (só as 5 falhas pré-existentes do Vault); ruff 0; ruff format 0; mypy 0
Output summary: `5 failed, 2159 passed, 35 deselected in 380.62s`; falhas = `tests/integracao/vault/test_vault_materializar_temporal.py::test_vault_real_materializa` e 4 × `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro` (`VazamentoNaCopia` 'drawdown', `[backtest #1]`). Testes da tarefa: `test_ir.py` 35, `test_backtest_ir.py` 7, `test_motor.py` 38 — todos passam. ruff "All checks passed!", "255 files already formatted"; mypy "Success: no issues found in 98 source files".
Verdict: PASS

## Verification (correções da review thermo-nuclear, 2026-10-11)
Itens da `4_task_review.md` aplicados:
1. (major) Fechamento escrito uma vez: `_passo_marcacao` só marca (preços, último negócio, quantidades da data-com);
   `Motor._registrar_fechamento(t)` grava `PatrimonioDia` e a base do CDI de t+1 uma única vez, no fim de
   `processar_ate_fechamento`, depois dos passos 1–9. Saíram o `dataclasses.replace`, `caixa_antes` e o ramo de
   correção; docstring do módulo atualizada. Os 10 passos da techspec seguem os mesmos (`PASSOS` inalterado): o
   registro é o fim da fase 1, não um 11º passo, nem troca 8↔9 (a techspec fixa a ordem e o teste a confere).
2. (major) Fim da Rodada: PENDENCIAS `[prd-backtest #4]` item (d), docstring do teste e do motor corrigidos (o último
   pregão só apura; o DARF fica em `conta.ir_pendente`/`ir_a_pagar`); novo teste
   `test_darf_do_ultimo_mes_da_rodada_fica_a_pagar_na_conta` (fim=P[40]: DARF de fev pendente, sem pagamento de DARF);
   nova pendência sobre como as métricas da Tarefa 6 tratam `ir_a_pagar`. O motor não antecipa o DARF (RF-24).
3. (minor) `_parear` devolve todas as pernas; prêmios das opções = vendas comuns − Σ financeiro × livre / quantidade
   das compras; `_financeiro_livre` removida. Novo teste paramétrico
   `test_irrf_das_opcoes_desconta_so_a_parte_comum_das_compras` (compra antes/depois da venda).
4. (minor) `Execucao.classe` e `OperacaoIR.classe` são `ClasseIR`; `regras.tributacao.classe_ir(str)` valida na
   fronteira (execução, antes de mexer na Conta; fração de evento no motor); `cast` e `CLASSE_OPCAO` removidos
   (literal `"opcao"` de `ClasseIR`). `Posicao.classe` e `Barra.classe` seguem `str` (limpeza futura).
5. (minor) `PregaoIR.irrf: Mapping[Categoria, Decimal]` e `ApuracaoMensal.categorias: Mapping[Categoria,
   ApuracaoCategoria]` (dict na ordem de `CATEGORIAS`, só-leitura pelo tipo; sem MappingProxyType para não quebrar
   deepcopy/pickle); `irrf_de` e `categoria()` removidos, acesso direto.
6. (minor) `Motor.rodar` recusa segunda chamada (ou chamada depois de pregões processados à mão); teste
   `test_motor_roda_uma_rodada_so`.

VERIFICATION REPORT
-------------------
Claim: correções da review da Tarefa 4 aplicadas sem regressão; as únicas falhas da suíte são as 5 pré-existentes do
Vault real (`VazamentoNaCopia` 'drawdown', `[prd-backtest #1]`, alheias ao backtest e iguais às do relatório anterior).
Command: `uv run pytest -q -p no:cacheprovider` (+ `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy src`)
Exit code: pytest 1 (só as 5 pré-existentes do Vault real); ruff 0; ruff format 0; mypy 0
Output summary: `5 failed, 2163 passed, 35 deselected in 380.66s` (antes: 2159 passed; +4 testes novos: 2 do parametrizado de opções, 2 do motor). Backtest (`tests/unit/backtest tests/integracao/backtest`): 343 passed. ruff "All checks passed!"; "255 files already formatted"; mypy "Success: no issues found in 98 source files".
Verdict: PASS

VERIFICATION REPORT (correções da review, rodada 2 — 2026-10-11)
-------------------
Claim: as 4 correções da segunda review da Tarefa 4 foram aplicadas sem regressão: (1) último pregão do mês (calendário,
apura e vence) separado do fim da Rodada (só apura): um `fim` no meio do mês não antecipa o DARF nem o IRRF; (2)
prioridade de `pagar_ir` documentada e testada; (3) alias `ir.Tabela` removido; (4) `AjusteCorporativo.classe` e
`ir.operacao_da_fracao(ajuste)`, sem lógica de IR no `match` do motor. As únicas falhas da suíte são as 5
pré-existentes do Vault real (`VazamentoNaCopia` 'drawdown', `[prd-backtest #1]`), alheias ao backtest.
Command: `uv run pytest -q -p no:cacheprovider` (+ `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy src`)
Exit code: pytest 1 (só as 5 pré-existentes do Vault real); ruff 0; ruff format 0; mypy 0
Output summary: `5 failed, 2166 passed, 35 deselected in 385.65s` (antes: 2163 passed; +3 testes novos: 2 do motor com
fim no meio do mês (P[45] e P[50]), 1 de prioridade em `pagar_ir`). Backtest (`tests/unit/backtest tests/integracao/backtest`):
345 passed antes do teste de prioridade (+1 = 346). ruff "All checks passed!"; "255 files already formatted"; mypy
"Success: no issues found in 98 source files".
Verdict: PASS

## Correções da review (rodada 3, 2026-10-11)
1. (minor, m1) O último pregão do mês vem só do calendário da B3, nunca do fim do painel. `PainelPIT` ganhou
   `calendario: Calendario | None` (padrão: os próprios pregões + projeção de `config/feriados.yaml`; valida que
   `inicio`/`fim` são pregões dele); `painel_da_base(..., calendario=)`; `executar_rodada(..., calendario=)` usa por
   padrão `calendario_da_base(cfg_dados.parquet_dir)` (pregões gravados, inclusive depois do Split). O predicado do
   motor virou `_ultimo_pregao_do_mes_no_calendario`: `painel.calendario.proximo_pregao(t).month != t.month`; o ramo
   `i == len(pregoes)` saiu. Se o calendário não sabe o pregão seguinte (`CalendarioIndisponivel`), nada vence em `t`
   (débitos ficam em `conta.ir_pendente`) e o motor avisa no log. Brinquedo: `b.CALENDARIO` (pregões + 28–30/03/2012
   fictícios sem pregão, 59 segue último pregão de março; LEIAME "Calendário"), usado por `b.painel` e passado às
   Rodadas pela base em disco nos testes de eventos e anti-lookahead. Testes novos:
   `test_painel_truncado_no_meio_do_mes_nao_antecipa_o_darf` (b.painel(fim=P[45]): DARF de fev em `ir_pendente`),
   `test_ultimo_pregao_do_painel_vence_quando_o_calendario_diz_que_o_mes_acabou`,
   `test_ultimo_pregao_sem_calendario_que_projete_nao_vence_nada`; `pagamentos_ir` comparados no teste da base em disco.

VERIFICATION REPORT (correções da review, rodada 3 — 2026-10-11)
-------------------
Claim: o último pregão do mês é decidido pelo calendário da B3 (`painel.calendario`), não pelo fim do painel; um painel
truncado no meio do mês não antecipa o DARF; sem regressão. As únicas falhas da suíte são as 5 pré-existentes do
Vault real (`VazamentoNaCopia` 'drawdown', `[prd-backtest #1]`), alheias ao backtest.
Command: `uv run pytest -q` (+ `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy src`)
Exit code: pytest 1 (só as 5 pré-existentes do Vault real); ruff 0; ruff format 0; mypy 0
Output summary: `5 failed, 2169 passed, 35 deselected in 379.05s` (antes: 2166 passed; +3 testes novos do motor).
Backtest (`tests/unit/backtest tests/integracao/backtest`): 349 passed. ruff "All checks passed!"; "255 files already
formatted"; mypy "Success: no issues found in 98 source files".
Verdict: PASS
