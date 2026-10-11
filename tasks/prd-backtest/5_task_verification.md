# Verification Report — Task 5

## Pre-Change Signal
- git diff --stat baseline: sem git neste ambiente (`/home/didimo/mercado` não é repositório git aqui); baseline
  registrado pela lista de arquivos: `src/mercado/backtest/{estruturas,marcacao}.py` não existiam; nenhum trabalho
  parcial da Tarefa 5 no repositório (tarefas 1–4 `completed`).
- Test baseline (`uv run pytest -q`, antes de qualquer mudança): 2174 testes, 2169 passed, 5 failed (Vault real,
  `VazamentoNaCopia`, pré-existentes: `tests/integracao/vault/test_vault_materializar_temporal.py::test_vault_real_materializa`
  e 4× `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro`).

## Etapa 0
Nenhum conflito detectado entre PRD (F4: RF-13 a RF-16, RF-11; correção contábil "nenhuma opção vendida sem
cobertura"), techspec (componentes `estruturas`, `marcacao`, `eventos`; passos 3, 4, 6, 8; reuso da precificação do
PRD #1) e ADRs (0007/0010: dados só pelo `PainelPIT`). Dependência (Tarefa 3) `completed` e `[x]` em tasks.md. Pontos
que PRD/techspec não fecham (faixas de liquidez do slippage de opções, exercício sem caixa/ações e travas, desenho da
venda coberta, gatilhos de estrutura no leilão seguinte, IR do lançador, memória do painel) foram decididos,
documentados nos módulos e registrados em `tasks/PENDENCIAS.md` (`[prd-backtest #5]`, 6 itens).

## Execution Checklist
Subtarefas
- [x] 5.1 Compra de call/put com execução, custos e testes — `execucao_opcoes.abrir_estrutura/fechar_estrutura`,
  `preco_opcao`, `k_slippage_opcao`; `test_execucao_opcoes.py` (15), `test_risco_opcoes.py` (18).
- [x] 5.2 Marcação por modelo com testes (reuso do PRD #1) — `backtest/marcacao.py` usa `derivados.precificacao`
  (`preco_europeia`, `Americana.preco`) e a `iv` de `opcoes_gregas`; `test_marcacao.py` (8: negócio, Black-Scholes,
  QuantLib com provento, intrínseco no vencimento, sem iv, sem calendário, anti-futuro, ticker repetido em outro ano).
- [x] 5.3 Vencimento e exercício (pré e pós 2021) com testes — `exercicio.vencer`; `test_vencimento_opcoes.py` (18,
  inclusive 3ª segunda abr/2021 manual × 3ª sexta mai/2021 automático e o limiar de R$ 0,01).
- [x] 5.4 Estruturas e invariantes com testes — `backtest/estruturas.py`, `Conta.{abrir,reduzir,substituir}_estrutura`,
  `caixa_livre`, `acoes_livres`; `test_estruturas.py` (24).
- [x] 5.5 Exercício antecipado por dividendo com testes — `regras.opcoes.exercicio_antecipado_por_dividendo` (6 casos em
  `test_regras_opcoes.py`), `exercicio.exercer_antecipado`, motor na data-com (`test_motor_opcoes.py`).
- [x] 5.6 Integração no brinquedo — `b.ordens_opcoes()` (put coberta, venda coberta, call, put, trava de alta, trava de
  baixa até o vencimento), `esperado.OPCOES_EXECUCOES`/`caixa_opcoes`, LEIAME "Opções";
  `tests/integracao/backtest/test_backtest_opcoes.py` (11).
- [x] 5.7 Rodar todos os testes — ver Verification.

Critérios de Sucesso
- [x] Nenhuma opção vendida sem cobertura em nenhum pregão de nenhum teste — `verificar_cobertura` roda no fechamento
  de todo pregão de toda Rodada (motor; `test_invariante_de_cobertura_conferida_em_todo_pregao` conta 60 chamadas) e
  `CoberturaQuebrada` derrubaria qualquer teste; `Conta.vender` recusa ações cobertas; `test_invariantes_em_todo_pregao`.
- [x] Exercício gera a posição correta no objeto e o caixa correto — `test_vencimento_opcoes.py` (custo médio com o
  prêmio, caixa, resultado) e `test_caixa_em_todo_pregao_fecha_com_as_execucoes_o_cdi_e_o_ir` (caixa de todos os 60
  pregões contra o cálculo à mão); PETR4 final 1.807.
- [x] Opção sem negócio nunca é negociada fora do vencimento — `test_opcao_sem_negocio_nao_executa`,
  `test_trava_so_executa_com_negocio_nas_duas_pernas`, gatilho/fechamento adiados até haver negócio
  (`test_motor_opcoes.py`), e na integração toda execução de opção com abertura tem negócio na série no pregão e as
  sem abertura são só do vencimento.

Testes da Tarefa
- [x] Unidade: compra, marcação, vencimento, estruturas, exercício antecipado (arquivos acima + `test_ir.py` (+7),
  `test_painel.py` (+2), `test_cfg_backtest.py` (+2)).
- [x] Integração: estruturas completas no brinquedo; invariantes verificadas em todo pregão; Rodada pela base em disco
  (`BaseEm` → `painel_da_base` com `opcoes`/`opcoes_gregas`) idêntica; reprodutível; futuro adulterado (cortes 12, 40,
  53) não muda o passado.

Requirements
- [x] Execução de opções só em pregão com negócio na série, slippage `max(1 tick, k × prêmio)` por faixa, taxa de
  opções.
- [x] `marcacao.py` com IV do último negócio, reusando a precificação do PRD #1 (vollib/Black-Scholes e QuantLib).
- [x] Gatilhos de opções pelo prêmio ou pelo objeto; saída agendada até haver negócio.
- [x] `estruturas.py`: invariantes (venda coberta com ações, put coberta com caixa reservado, travas casadas,
  fechamento de todas as pernas, recusa sem cobertura).
- [x] Vencimento no DATVEN: exercício ≥ R$ 0,01 ITM pela regra da época (`regras/opcoes.py`), objeto ao strike com custo
  de exercício, pó caso contrário; ganchos de IR do prêmio (`valor_com_premio` no custo/preço; lançador realiza no
  encerramento).
- [x] Exercício antecipado de calls americanas vendidas na data-com quando o dividendo supera o extrínseco.
- [x] Caixa insuficiente para exercício de put → liquidação registrada (testada forçando a quebra; com a invariante
  respeitada não ocorre: o IR e as compras não usam o caixa reservado).

Etapa 4b (integridade)
- [x] Dados só pelo `PainelPIT` (opções carregadas por `painel_da_base` via `BaseEm(fim)`); toda leitura de série/iv/
  provento passa por `_exigir_ate`/`_entregue`; teste de adulteração com opções e iv.
- [x] Nada de relógio do sistema; Decimal em dinheiro (preço do modelo quantizado ao centavo); Rodada reprodutível.
- [x] Regras de mercado novas em `mercado.regras.opcoes` (exercício antecipado); custos em `regras.custos`.
- [x] Sem corretora/ordem real, sem credenciais, sem rede na simulação; nenhum LLM chamado.

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 5.0 implementada; testes novos passam e não há regressão (as 5 falhas são as pré-existentes do Vault
real).
Command: `uv run pytest -q -p no:cacheprovider` (e `uv run ruff check src tests`, `uv run ruff format --check src tests`,
`uv run mypy`)
Exit code: 1 (pytest, só pelas 5 falhas pré-existentes); 0 (ruff check, ruff format --check, mypy)
Output summary: `5 failed, 2291 passed, 35 deselected in 451.50s`; falhas = as mesmas 5 do baseline
(`test_vault_real_materializa`, `test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]`,
`VazamentoNaCopia`); ruff "All checks passed!" e "264 files already formatted"; mypy "Success: no issues found in 100
source files". Testes da tarefa: `tests/unit/backtest/{test_estruturas,test_marcacao,test_execucao_opcoes,
test_vencimento_opcoes,test_risco_opcoes,test_motor_opcoes}.py` + `tests/integracao/backtest/test_backtest_opcoes.py`
todos verdes. Smoke na base real (não apta, `permitir_nao_apta`): 2012 (88 mil linhas de opções, call PETRA22
exercida) e 2020–2022 (1,5 mi linhas, painel 3 s, ~2,5 GB RSS — pendência).
Verdict: PASS

## Correções depois da 1ª verificação (consulta ao advisor)
- `fechar` de estrutura com encerramento já agendado (gatilho/prazo) era descartado sem registro → vira `NaoExecutada`
  com o motivo (`test_fechar_com_encerramento_ja_agendado_fica_registrado_como_nao_executado`).
- Trava com prêmio líquido zero derrubava o risco (`min` de limites vazio) → recusada com motivo; a perda máxima da
  trava passou a seguir o desenho (débito: o que pagou; crédito: largura − crédito), não o sinal do prêmio líquido
  (`test_trava_com_premio_liquido_zero_e_recusada_sem_quebrar`).
- Marcação de série com vencimento além do calendário conhecido cai no último negócio em vez de quebrar
  (`test_vencimento_alem_do_calendario_usa_o_ultimo_negocio`).
- Re-verificação do zero: `uv run pytest -q -p no:cacheprovider` → `5 failed, 2291 passed` (as 5 do Vault real);
  ruff/format/mypy limpos. Verdict: PASS.

## Correções da review thermo-nuclear (2026-10-11)
- motor.py 1087 → 864 linhas: orquestração das estruturas em `backtest/motor_opcoes.py` (`OrquestradorOpcoes`, um
  método por passo; fila do leilão em `match`); `_passo_marcacao` registra pela trilha (`_fato`).
- Vencimento/exercício/liquidação em `backtest/exercicio.py` (eventos.py 598 → 320); `execucao.vender_posicao`
  público; `execucao_de_perna` única fábrica de perna; `Execucao.valor_liquido`/`fluxo` (prêmio médio e `ir._Perna`);
  `_PernaNoLeilao.lado`; `FatoOpcao.tipo` = `TipoEvento` (`liquidacao_opcoes`, sem dict).
- Trava de crédito pelo prêmio suportada (custo de recompra, ganha com a queda) com testes de abertura, recusa,
  ajuste e disparo; pendência registrada.
- Decisão de exercício uma vez (strike HALF_UP) com teste do strike de 10 casas no limiar; `_entregar_objeto` atômico.
- `risco._dimensionar` e `arredondar_ao_lote_de_opcoes` em risco.py; IR sem condição redundante e flags documentadas
  em `Execucao`; painel `_entregue_anuncio`; `barra_de_referencia` com `list[Barra]` tipada.

VERIFICATION REPORT
-------------------
Claim: Correções da review da Tarefa 5.0 aplicadas sem regressão (as 5 falhas são as pré-existentes do Vault real).
Command: `uv run pytest -q -p no:cacheprovider -rf`; `uv run ruff check src tests`; `uv run ruff format --check src
tests`; `uv run mypy`
Exit code: pytest 1 só pelas 5 falhas pré-existentes; 0 (ruff check, ruff format --check, mypy)
Output summary: `5 failed, 2300 passed, 35 deselected in 566.00s` (2291 anteriores + 9 novos); falhas = as mesmas 5 do
baseline (`test_vault_real_materializa`, `test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|
2020-06-15|2026-10-11]`, `VazamentoNaCopia` em dado real do Vault, fora do backtest); ruff "All checks passed!",
"266 files already formatted"; mypy "Success: no issues found in 102 source files". `esperado.py` do brinquedo não
mudou (números da Rodada de opções idênticos).
Verdict: PASS

## Correções da 2ª review thermo-nuclear (2026-10-11)
- `AjusteEstrutura` (risco) tratada no `match` do motor via `OrquestradorOpcoes.ajustar_gatilhos`: motor sem guarda
  por instrumento.
- `execucao.comprar_posicao` (fábrica de compra de ação) usada pelo leilão e pela entrega do objeto no exercício.
- Uma fórmula de caixa: `fluxo_de_perna` removido, `_fluxo` soma `Execucao.fluxo` das execuções hipotéticas;
  parâmetro morto `resultado` de `execucao_de_perna` removido.
- painel: `CLASSE_OPCAO: ClasseIR` único (ir/execucao_opcoes importam de painel), `SEPARADOR_CHAVE` comum a
  `chave_opcao` e ao quadro polars, `_proventos_em_dinheiro` comum aos dois filtros de proventos.
- Ações cobertas: a saída agendada não é mais descartada calada; fica agendada (adiada com o motivo verdadeiro) até a
  cobertura acabar ou o exercício levar as ações; gatilho e prazo com ações cobertas registram o fato e agendam a
  saída (variante "uma saída não se perde"; `Conta.posicoes_livres()` dispensada, nenhum laço filtra mais por ações
  livres). 2 testes novos no motor.
- Teto de prêmios pelo débito líquido marcado (`estruturas.premio_investido`), com teste de trava de débito aberta.
- `execucao.py` 709 → 474 linhas; opções em `backtest/execucao_opcoes.py` (305). Techspec, PENDENCIAS e este relatório
  apontam para `backtest.exercicio`/`execucao_opcoes`/`motor_opcoes`.

VERIFICATION REPORT
-------------------
Claim: Todas as correções da 2ª review da Tarefa 5.0 aplicadas sem regressão (as 5 falhas são as pré-existentes do
Vault real, fora do backtest).
Command: `uv run pytest -q`; `uv run ruff check src tests`; `uv run ruff format --check src tests`; `uv run mypy`
Exit code: pytest 1 só pelas 5 falhas pré-existentes; 0 (ruff check, ruff format --check, mypy)
Output summary: `5 failed, 2303 passed, 35 deselected in 566.93s` (2300 anteriores + 3 novos); falhas = as mesmas 5 do
baseline (`test_vault_real_materializa`, `test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|
2020-06-15|2026-10-11]`, `VazamentoNaCopia` em dado real do Vault); ruff "All checks passed!", "267 files already
formatted"; mypy "Success: no issues found in 103 source files". Todos os testes de `tests/unit/backtest` e
`tests/integracao/backtest` verdes; `esperado.py` do brinquedo inalterado.
Verdict: PASS

## Correções da 3ª review thermo-nuclear (2026-10-11)
- **major — saída das ações cobertas no gatilho de posição em parte coberta**: `executar_gatilho` devolve
  `ResultadoGatilho(None, posicao.quantidade)` quando nada vende e `resta = posicao.quantidade − vendida`; o motor
  agenda qualquer `resta > 0` (o ramo `if cobertas: ... continue` sumiu; o detalhe cita as ações cobertas). Só fica a
  guarda que evita redisparar com a saída já esperando. Teste novo
  `test_gatilho_de_posicao_parcialmente_coberta_vende_as_livres_e_agenda_as_cobertas` (1800 ações, 900 cobertas,
  stop 19,87: 900 vendidas no 1, `saida_agendada` no 1, adiada em 2–5).
- `exercicio._falta_para_o_exercicio` (put coberta): mensagem com o caixa livre + reserva que a condição usa.
- `execucao_opcoes._maximo_pelo_caixa(quantidade, lote, cabe)` comum a `abrir_estrutura` e `fechar_estrutura`; o
  arredondamento morto depois da participação removido.
- Sem `assert` em produção: `painel.ProventoEmDinheiro(provento, valor)` (valor não nulo) devolvido pelos filtros de
  proventos; `_linha_opcao`/`_iv_ultimo_negocio` sobre `_linhas_liberadas` (a vol implícita sai como `float`);
  `_entregar_objeto` e `config._ler_com_base` com `RuntimeError` explícito.
- `backtest/risco_opcoes.py` (246 linhas) com a validação e o dimensionamento das estruturas; `risco.py` 540 → 356;
  `_limites_do_instrumento` (match por instrumento) e `_comprometer` (contabilidade do `Comprometido` num lugar);
  `Comprometido.caixa_livre(conta)` comum a ação e opções; `dimensionar`/`gatilhos_fora_da_referencia` públicos.
  `avaliar_ordem` continua o ponto de entrada único (import tardio de `risco_opcoes` comentado). Techspec atualizada.
- `motor_opcoes.EncerramentoAgendado` (com `ordem`); `execucao.Saida` volta a ser só de ação.
- `Estrutura.com_quantidade` removido (`replace` direto na Conta); `motor.TipoEvento` composto com
  `exercicio.TipoFatoOpcao`.

VERIFICATION REPORT
-------------------
Claim: Todas as correções da 3ª review da Tarefa 5.0 aplicadas sem regressão (as 5 falhas são as pré-existentes do
Vault real, fora do backtest; pendência `[backtest #1]`).
Command: `uv run pytest -q`; `uv run ruff check src tests`; `uv run ruff format --check src tests`; `uv run mypy`
Exit code: pytest 1 só pelas 5 falhas pré-existentes; 0 (ruff check, ruff format --check, mypy)
Output summary: `5 failed, 2304 passed, 35 deselected in 541.85s` (2303 anteriores + 1 novo); falhas = as mesmas 5 do
baseline (`test_vault_real_materializa`, `test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|
2020-06-15|2026-10-11]`, `VazamentoNaCopia: 00-mapa.md/risco/mapa-risco.md: 'drawdown'`); ruff "All checks passed!",
"268 files already formatted"; mypy "Success: no issues found in 104 source files"; `tests/unit/backtest` +
`tests/integracao/backtest`: 478 passed (re-rodados depois do último ajuste de docstring).
Verdict: PASS
