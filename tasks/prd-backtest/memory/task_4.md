# Memoria da Tarefa: task_4.md

## Snapshot do Objetivo
Apuração mensal do IR da Conta simulada (Lei 11.033/2004, IN RFB 1.585/2015, simplificada): comum 15% e day trade
20%, isenção de ações à vista ≤ R$ 20 mil, IRRF (0,005% e 1%), prejuízo por categoria sem prazo, DARF no último
pregão do mês seguinte, passo 9 do motor e registro mensal `ir.parquet`.

## Decisoes Importantes
- `backtest/ir.py` é puro e recebe tudo do motor: `classificar_pregao(t, execucoes_de_t, fracoes)` → `PregaoIR`
  (operações comum/day trade + IRRF do pregão por categoria, ao centavo); `apurar_mes(t, pregoes, prejuizos=,
  credito_irrf=)` → `ApuracaoMensal`; `registrar_apuracao(conta, ap)`; `pagar_ir(conta, t, ultimo_pregao_do_mes=)`.
  Todas as taxas via `regras_ir(t)`; nenhum número no módulo.
- Custo médio = o da `Conta` (`Execucao.resultado`). Day trade = FIFO intradiário por ativo, em qualquer sentido
  (venda antes da compra também pareia); parte pareada = venda líquida − compra do pregão; resto = comum com a fração
  proporcional do `resultado`.
- Isenção: só operações em que `RegrasIR.isencao_aplica` vale entram na soma dos R$ 20 mil (ações à vista comuns, sem
  exercício; day trade, ETF e opções fora). Ganho isento é excluído; resultado líquido negativo delas fica na base
  comum (perda em mês isento é compensável). Fração de evento e deslistagem contam como venda à vista.
- IRRF: dispensa ≤ R$ 1 por categoria no total do mês; retido sai do caixa na apuração (não na venda); abate o IR do
  mês de qualquer categoria; sobra vira `Conta.saldo_irrf` (crédito). Opções: 0,005% da soma positiva dos prêmios
  do pregão (vendas − compras, partes comuns).
- Compensação: primeiro o prejuízo da própria categoria, depois as que `pode_compensar` permitir (hoje nenhuma
  cruzada).
- DARF: `DebitoIR` em `Conta.ir_pendente` (`ir_a_pagar` virou property somando os débitos). No vencimento sem caixa,
  paga o que der e o resto fica em atraso, pago inteiro no 1º pregão em que o caixa cobrir (evento `ir_em_atraso`).
- Motor, passo 9: o débito vem depois da marcação (passo 8) e corrige o `patrimonio[-1]` e
  `caixa_fechamento_anterior` (base do CDI de t+1). Último pregão do mês: injetável (`Motor(...,
  ultimo_pregao_do_mes=)`); padrão = pregão seguinte do painel em outro mês, sem pregão seguinte, ou o `fim` pedido
  a `rodar` (corrigido nesta execução: antes `rodar(fim=X)` num painel mais longo nunca fechava o mês parcial).
- `Execucao.classe` (obrigatório) leva a classe do ativo ao IR.
- Novos tipos de evento: `ir_apuracao` (só em mês com movimento), `ir_pagamento`, `ir_em_atraso`.
- `ResultadoRodada.apuracoes_ir` (uma por mês, inclusive meses parados) e `.pagamentos_ir`.
- Interpretações e simplificações (pontos que a IN não fecha) em `tasks/PENDENCIAS.md` `[prd-backtest #4]` (2 itens).

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); só stdlib/polars já usados no repo
  (`pl.Decimal(18, 2)` volta igual do Parquet).
- Esta execução retomou trabalho parcial de uma execução anterior interrompida (ir.py, testes, brinquedo e PENDENCIAS
  já escritos); conferido, completado e verificado.
- Suíte: 5 falhas pré-existentes do Vault real (`VazamentoNaCopia` 'drawdown', `[backtest #1]`).

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/backtest/ir.py`, `tests/unit/backtest/test_ir.py` (35),
  `tests/integracao/backtest/test_backtest_ir.py` (7).
- Modificados: `src/mercado/backtest/{conta,execucao,motor}.py`, `tests/unit/backtest/test_motor.py` (+6 de IR),
  `tests/fixtures/mercado_brinquedo/{__init__.py (ordens_ir),esperado.py (IR_*, patrimonio_ir),LEIAME.md ("IR mensal")}`,
  `tasks/PENDENCIAS.md`.

## Erros e Correcoes
- `rodar(fim=X)` com painel mais longo não apurava o mês parcial (DARF pendente silencioso) → `Motor._fim_da_rodada`
  entra no critério de último pregão do mês; teste `test_fim_da_rodada_antes_do_fim_do_painel_fecha_o_mes_dela`
  (RED → GREEN).

## Pronto para Proxima Execucao
- Tarefa 5 (opções): exercício → `Execucao` de venda com `motivo_saida` em `ir.MOTIVOS_EXERCICIO` (fora da isenção e
  do IRRF); pó = venda a zero com `motivo_saida="po"` e `resultado` = perda do titular (ganho do lançador: precisa
  de uma "compra a zero" ou resultado positivo na perna vendida — decidir); prêmio no custo/preço do objeto via
  `ir.valor_com_premio(lado, valor, premio_com_sinal)`; `classe == "opcao"` (literal de `ClasseIR`) liga o IRRF de
  prêmios. Venda de posição antiga + recompra no mesmo pregão: custo médio da Conta deixaria de ser o fiscal.
- Tarefa 6: `ir.gravar_ir(resultado.apuracoes_ir, runs/<rodada>/ir.parquet)` (schema `ir.SCHEMA_IR`); eventos `ir_*`
  para `eventos.parquet`; IR pago por mês = `pagamentos_ir`.
- Tarefa 9 (Paper trading): estado persistido precisa de `Conta.ir_pendente`, `saldo_irrf`, `prejuizos` e
  `_Estado.pregoes_ir_do_mes`; passar `ultimo_pregao_do_mes` (o calendário do painel não sabe o futuro).

## Follow-up Notes
- Entrada de day trade continua pagando taxa de leilão (o IR usa os custos como cobrados).
- Sem DARF mínimo (R$ 10), sem multa/juros; risco não reserva caixa para IR a pagar; patrimônio não desconta IR a
  pagar (pendência registrada).
- IRRF na data da venda (realidade) × na apuração (simulação): diferença só de CDI de alguns dias.

## Correções da review (thermo-nuclear, 2026-10-11)
- Motor: `_passo_marcacao` só marca; `_registrar_fechamento(t)` (fim de `processar_ate_fechamento`, depois do passo 9)
  grava o `PatrimonioDia` e `caixa_fechamento_anterior` uma vez. Movimento de caixa novo em qualquer passo 1–9 (ex.:
  exercício da Tarefa 5) já entra no fechamento sem remendo. `PASSOS` continua com os 10 da techspec.
- `Motor.rodar` só uma vez por Motor (e não depois de pregões processados à mão): `ValueError("rodar só uma vez...")`.
- Fim da Rodada só APURA o último mês; o DARF dele fica em `resultado.conta.ir_pendente`/`ir_a_pagar` (RF-24).
  Pendência nova `[prd-backtest #4]` "IR a pagar no fim da Rodada" para a Tarefa 6 (reportar e/ou descontar).
- IR: `_parear` devolve todas as pernas (compras com `livre` = parte comum); `_financeiro_livre` removida.
- Tipos: `Execucao.classe`/`OperacaoIR.classe` = `ClasseIR`; `regras.tributacao.classe_ir(str)` valida na fronteira
  (`execucao` antes de `conta.comprar/vender`; `motor` na fração). `ir.CLASSE_OPCAO` não existe mais: use `"opcao"`.
- `PregaoIR.irrf` e `ApuracaoMensal.categorias` são `Mapping[Categoria, ...]` (`ap.categorias["comum"]`,
  `pregao.irrf["day_trade"]`); `irrf_de`/`categoria()` removidos; iterar com `.values()`/`.items()`.
- Testes novos: `test_irrf_das_opcoes_desconta_so_a_parte_comum_das_compras` (2), `test_darf_do_ultimo_mes_da_rodada_fica_a_pagar_na_conta`,
  `test_motor_roda_uma_rodada_so`. Suíte: 2163 passed, 5 failed (as mesmas do Vault real).

## Correções da review (thermo-nuclear, rodada 2, 2026-10-11)
1. (major) Último pregão do mês × fim da Rodada separados. `Motor._ultimo_pregao_do_mes_no_painel` é só calendário
   (pregão seguinte de outro mês, ou sem pregão seguinte: o painel termina no fim do Split). Em `_passo_ir`:
   `vence = self.ultimo_pregao_do_mes(t)`; apura se `vence or t == self._fim_da_rodada`; `pagar_ir(...,
   ultimo_pregao_do_mes=vence)`. Um `fim` no meio do mês apura sem vencer nada: o DARF do mês anterior e o IRRF retido
   do mês ficam em `conta.ir_pendente`/`ir_a_pagar` (antes o DARF de fev era pago em 07/03, antes do vencimento).
   Splits (fim = 31/12, último pregão do mês) inalterados. Testes novos
   `test_fim_da_rodada_no_meio_do_mes_apura_sem_antecipar_o_darf_que_vence_no_fim_do_mes` (fim=P[45]) e
   `test_fim_da_rodada_no_meio_do_mes_deixa_o_irrf_retido_do_mes_a_pagar` (fim=P[50]). Docstring do motor e PENDENCIAS
   `[prd-backtest #4]` item (d) atualizados.
   - `test_sem_ultimo_pregao_do_mes_nao_ha_apuracao_nem_darf` passou a avançar pregão a pregão
     (`processar_ate_fechamento`/`receber_ordens`, como o Paper trading): com `rodar`, o fim da Rodada agora sempre
     apura, e um critério injetado que nunca fecha mês juntaria vários meses numa apuração (`apurar_mes` recusa).
2. (minor) `pagar_ir`: docstring (e a do módulo) documentam a prioridade — o débito que vence agora vem antes de um
   atrasado que o caixa não cobre inteiro; item (c) das simplificações em PENDENCIAS; teste
   `test_debito_que_vence_agora_tem_prioridade_sobre_atrasado_que_o_caixa_nao_cobre`.
3. (minor) Alias `ir.Tabela` removido; assinaturas com `tabela: TabelaVigencias[RegrasIR] | None = None`.
4. (minor) `AjusteCorporativo.classe: ClasseIR` (último campo, obrigatório), preenchido em `eventos.aplicar_razao`
   (`classe_ir(posicao.classe)`, validado antes de mexer na Conta). `ir.operacao_da_fracao(ajuste)` sem o parâmetro
   `classe`; o motor só faz `fracoes_do_pregao.append` quando há fração (sai o guard de posição e o import de
   `classe_ir` do motor).

## Correções da review (thermo-nuclear, rodada 3, 2026-10-11)
1. (minor) Fim do painel ≠ fim de mês. `PainelPIT.calendario` (novo parâmetro `calendario: Calendario | None`; padrão
   `Calendario(pregoes, carregar_feriados())`, que não projeta anos sem feriados cadastrados, ex.: 2012–2024).
   `painel_da_base(..., calendario=)`; `executar_rodada(..., calendario=None)` → `calendario_da_base(cfg_dados.parquet_dir)`
   (lê a tabela `pregoes` inteira, exceção declarada do calendário). `Motor._ultimo_pregao_do_mes_no_calendario`:
   `painel.calendario.proximo_pregao(t).month != t.month`; `CalendarioIndisponivel` → False + `log.warning` (nada
   vence; débitos ficam em `ir_pendente`). `ultimo_pregao_do_mes` injetável continua (Paper trading).
   - Brinquedo: `b.CALENDARIO = Calendario(PREGOES, Feriados({2012: FERIADOS_2012}))`, com 28–30/03/2012 fictícios sem
     pregão para o 59 (27/03) seguir o último pregão de março (esperado.py inalterado). `b.painel(..., calendario=)`.
     Base em disco não leva o calendário: testes que comparam com o Motor em memória passam `calendario=b.CALENDARIO`
     a `executar_rodada`; CLI/benchmarks sobre o brinquedo caem no aviso (sem IR neles).
   - Testes novos (test_motor): painel truncado em P[45] deixa o DARF de fev pendente; calendário que fecha março no 45
     paga o DARF no 45; painel sem calendário que projete não vence nada no 59 e loga aviso.
   - Suíte: 2169 passed, 5 failed (as mesmas do Vault real).
