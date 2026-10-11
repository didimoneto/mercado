# Memoria da Tarefa: task_5.md

## Snapshot do Objetivo
Todos os Instrumentos de opções no motor (call/put compradas, travas de alta/baixa, venda coberta, put coberta por
caixa): execução só com negócio, slippage/taxa de opções, marcação por modelo (reuso do PRD #1), vencimento e exercício
pela regra da época, exercício antecipado por dividendo, invariantes de cobertura, IR do lançador.

## Decisoes Importantes
- **Painel**: carrega as séries dos objetos do Universo (`painel_da_base`: `opcoes` LEFT JOIN `opcoes_gregas` pela
  `iv`). A série é identificada por `SerieOpcao.chave` = "TICKER@vencimento" (a B3 reaproveita o ticker por ano);
  `visao.serie_opcao(ticker)` resolve o ticker da Ordem para a série viva em t; `barra/ultima_barra/volume_medio`
  aceitam a chave (Barra com classe "opcao"); `visao.opcao(chave)` = metadados com o strike da linha mais recente (a
  B3 ajusta strikes); `iv_ultimo_negocio`, `proventos_na_data_com`, `proventos_ate_vencimento`, `dias_uteis_ate`.
  Linhas num quadro polars ordenado por chave; `Barra`s montadas na 1ª leitura da série.
- **Estruturas** (`backtest/estruturas.py`): `Estrutura` (id_tese, instrumento, objeto, pernas casadas com
  `quantidade` comum, `Perna(serie, sinal, premio_medio)`, gatilhos, `reserva_unitaria`). Uma por Tese em
  `Conta.estruturas`. Venda coberta **sobre ações já na carteira** (trava as ações: `Conta.vender` recusa as cobertas;
  execução/risco vendem só as livres). Put coberta e trava de crédito reservam caixa (`Conta.caixa_livre` exclui a
  reserva; compras, aberturas e o IR (`ir.pagar_ir`) usam o livre). `verificar_cobertura` no `_registrar_fechamento`
  de todo pregão (CoberturaQuebrada).
- **Execução**: `abrir_estrutura`/`fechar_estrutura` (execucao.py), todas as pernas no leilão ou nada; preço =
  abertura ± max(tick, k × abertura), k por faixa (`config/backtest.yaml` `opcoes.slippage`, versão `padrao-3`); taxa
  `opcao` (`opcao_day_trade` se encerra no pregão da abertura); lote de opções 100. Abertura de perna vendida =
  `Execucao` venda **sem resultado**; encerramento de vendida = compra **com resultado**.
- **Motor**: gatilho/prazo/fechamento sem negócio de estrutura → `_estado.saidas_estruturas` (por Tese, `Saida` com
  `ordem` opcional) executada no leilão seguinte com negócio em todas as pernas; passo 6 = `ev.vencer` (vencimento ≤ t)
  e `ev.exercer_antecipado` (venda coberta, data-com de provento em dinheiro do objeto); deslistagem do objeto liquida
  as estruturas pelo intrínseco antes das ações; razão do objeto multiplica as pernas (`estrutura_ajustada`). Novos
  eventos: `vencimento`, `exercicio_antecipado`, `liquidacao_opcoes`, `estrutura_ajustada`, `marcacao_modelo`.
  `ResultadoRodada.fatos_opcoes` e `.marcacoes_por_modelo`.
- **Vencimento** (`eventos.py`): exercício físico (objeto ao strike, custo `exercicio`, prêmio no custo via
  `Conta.comprar(ajuste_custo=)` ou no resultado da venda) na call/put com caixa/ações, venda coberta e put coberta;
  liquidação pelo intrínseco (taxa de opções) nas travas e quando falta caixa/ações livres; pó = encerramento a zero.
- **Marcação** (`marcacao.py`): negócio do pregão; senão modelo do PRD #1 (`preco_europeia` / `Americana.preco` se
  americana com provento) com a iv do último negócio que tem iv; intrínseco no/após vencimento; sem iv/CDI → último
  negócio (≥ intrínseco).
- **Regra de mercado nova**: `regras.opcoes.exercicio_antecipado_por_dividendo` (ITM ≥ 0,01 e provento > extrínseco).
- **IR**: `classificar_pregao` aceita venda de opção sem resultado (prêmio entra no IRRF do dia) e compra com
  resultado (realização do lançador, operação comum de venda zero); execuções com `abertura is None` (exercício, pó,
  liquidação, deslistagem) não pareiam em day trade.
- Risco: `_avaliar_estrutura` (abrir/fechar/ajustar); `AberturaEstrutura`/`FechamentoEstrutura` na fila;
  `Comprometido` ganhou `caixa_opcoes`, `premios`, `cobertas`, `estruturas`; `INSTRUMENTOS_SIMULADOS` removido.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); usada a precificação já instalada do PRD #1.
- Brinquedo: novas séries PETRC22/PETRO20/PETRO23 (`SERIES_OPCOES`, `SERIE`, `PREGAO_VENCIMENTO` = 53) e tabela
  `opcoes_gregas` gerada por `calcular_gregas` do PRD #1; `b.opcoes_com_iv(tabelas)`; `adulterar` também estraga a iv.
  `b.ordens_opcoes()` + `esperado.OPCOES_*`/`caixa_opcoes` + LEIAME "Opções".
- Base real: 2012 = 88 mil linhas de opções (painel < 1 s); 2020–2022 = 1,5 mi linhas, painel 3 s, RSS ~2,5 GB.
  A base real atual está não apta (`BaseNaoApta`): smoke só com `permitir_nao_apta`.
- Suíte: 2291 passed, 5 failed (as do Vault real, pré-existentes).

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/backtest/{estruturas,marcacao}.py`; testes `tests/unit/backtest/{test_estruturas,
  test_marcacao,test_execucao_opcoes,test_vencimento_opcoes,test_risco_opcoes,test_motor_opcoes}.py`,
  `tests/integracao/backtest/test_backtest_opcoes.py`.
- Modificados: `src/mercado/backtest/{painel,conta,config,execucao,risco,eventos,ir,motor}.py`,
  `src/mercado/regras/opcoes.py`, `config/backtest.yaml` (`opcoes`, `padrao-3`), fixture do brinquedo
  (`__init__.py`, `esperado.py`, `LEIAME.md`), testes `test_cfg_backtest.py`, `test_risco.py` (caso "ainda não é
  simulado" virou "sem stop"), `test_ir.py`, `test_painel.py`, `test_regras_opcoes.py`, `test_backtest_cli.py`
  (`padrao-3`), `tasks/PENDENCIAS.md`.

## Erros e Correcoes
- Entregas do exercício no mesmo dia (compra pela call e venda pela venda coberta de PETR4) pareavam como day trade
  → `_parear` ignora execuções sem abertura.
- Strike da base com 10 casas aparecia nos preços → strike e intrínseco quantizados ao centavo nos encerramentos.
- (advisor) `fechar` com encerramento já agendado era descartado em silêncio → `NaoExecutada`; trava de prêmio líquido
  zero quebrava o `min` dos limites → recusada, e a perda máxima da trava segue o desenho (débito/crédito); marcação
  sem calendário até o vencimento → último negócio.

## Pronto para Proxima Execucao
- Tarefa 6: persistir `fatos_opcoes`, `marcacoes_por_modelo` (contador de saúde "opções marcadas por modelo") e os
  novos eventos; trades de opções: as pernas são `Execucao`s classe "opcao" com `ativo` = ticker da série e
  `id_tese`; `motivo_saida` exercicio/po/exercicio_antecipado/deslistagem; posições diárias precisam das pernas
  (chave da série) — `_estado.precos_fechamento` já tem o preço de cada chave.
- Tarefa 7 (venda coberta mensal): Ordem `acao` BOVA11 + `venda_coberta` (ativo BOVA11, `series=[call]`) **sobre as
  ações já compradas**; uma estrutura por Tese → use um `id_tese` por mês (ou espere o vencimento liberar a Tese).
  `regras.opcoes.vencimento_padrao` dá o vencimento seguinte; `visao.serie_opcao` resolve o ticker.
- Tarefa 9: `Conta.estruturas` e `_estado.saidas_estruturas` entram no estado persistido do Paper trading.

## Follow-up Notes
- Gatilho de estrutura sempre sai no leilão seguinte (sem execução intradiária ao preço do stop pelo prêmio).
- Exercício antecipado não cobre pernas vendidas de travas americanas.
- Ajuste da quantidade das pernas por razão do objeto arredonda para baixo sem liquidar a fração; o strike vem da base.
- Memória do painel com opções em Splits recentes (pendência registrada).
- Opção de day trade só existe se uma estrutura abrir e encerrar no mesmo pregão (hoje impossível: saídas agendadas).

## Correções da review thermo-nuclear (2026-10-11)
- **`backtest/motor_opcoes.py`** (novo): `OrquestradorOpcoes` com um método por passo (`ajustar`, `deslistar`,
  `executar_saidas`/`abrir`/`fechar` no leilão, `gatilhos`, `vencimentos`, `prazos`, `marcar`, `pendentes_no_fim`) e o
  estado das opções: `saidas` (encerramento agendado por Tese — era `_estado.saidas_estruturas`), `fatos`,
  `marcacoes_por_modelo`. O Motor (`Motor.opcoes`) faz uma chamada por passo e registra pela trilha (callbacks
  `_fato`, `_registrar_execucao`, `_nao_executar`, `_contar_pregoes_carregados`); a fila do leilão é um `match`.
  motor.py: 1087 → 864 linhas. **Tarefa 9**: persistir `motor.opcoes.saidas` (não mais `_estado.saidas_estruturas`).
- **`backtest/exercicio.py`** (novo): vencimento, exercício, exercício antecipado, liquidação e `FatoOpcao` saíram de
  `eventos.py` (598 → 320 linhas, só eventos corporativos). `FatoOpcao.tipo` = nome do `TipoEvento`
  (`liquidacao_opcoes`; o dict de tradução do motor sumiu). `liquidar_estrutura` devolve o `FatoOpcao`.
  `_entregar_objeto` tira a estrutura da Conta ele mesmo (operação atômica). Decisão de cada perna tomada uma vez,
  com o strike no centavo HALF_UP (`_strike`), e passada a `_liquidar_pernas` (desfecho, motivo e preço concordam).
- **execucao.py**: `_vender` → `vender_posicao` (público, usado pelo exercício); `execucao_de_perna` é a única fábrica
  de `Execucao` de perna (leilão, exercício, pó, liquidação); `lado_da_perna`, `fluxo_de_perna`;
  `Execucao.valor_liquido`/`Execucao.fluxo` (usados em `abrir_estrutura` para o prêmio médio e por `ir._Perna.valor`);
  `_PernaNoLeilao.lado: Lado` (não mais `sinal` com duplo sentido). Docstring de `Execucao.resultado`/`abertura`
  documenta as flags do IR.
- **risco.py**: `arredondar_ao_lote_de_opcoes(quantidade, lote: int)` mudou para cá; `_dimensionar(limites,
  arredondar)` comum a ação e estrutura (`RISCO_DA_OPERACAO`).
- **Trava de crédito pelo prêmio** (opção (a) da review): referência = custo de recompra (vendidas − compradas,
  positivo), ganha com a queda (`estruturas.premio_de_referencia`, `sinal_do_premio`, `alta_do_gatilho`;
  `ordens.ganha_com_alta(..., credito=)`); `risco.referencia_do_gatilho` devolve (referência, alta);
  `_perda_ate_o_stop` pelo sentido; `motor_opcoes.barra_de_referencia` usa o mesmo sentido. A leitura da Ordem não
  confere stop × alvo em trava pelo prêmio (o risco confere). Pendência registrada.
- ir: `if x.resultado is None and x.classe != CLASSE_OPCAO: raise`. painel: `_entregue_anuncio(t, liberado)` (anúncio
  com datas futuras) em `_proventos_ate_vencimento` e `_proventos_visiveis`.
- Testes novos: `test_strike_com_10_casas_no_limiar_decide_uma_vez_desfecho_motivo_e_preco`,
  `test_exercicio_tira_a_estrutura_da_conta_na_mesma_operacao`, 3 de trava de crédito/débito pelo prêmio no risco,
  2 no motor (disparo do alvo pela queda da recompra; ajuste aceito/recusado), 1 em `test_ordens.py`. Testes de
  vencimento importam `backtest.exercicio`.
- Não aplicado: protocolo comum de "posição gatilhável" (a review o marca como longo prazo; ação executa o gatilho
  no pregão e a estrutura agenda, o ganho só viria com mais reestruturação). Memória do painel: segue pendência.

## Correções da 2ª review thermo-nuclear (2026-10-11)
- **`backtest/execucao_opcoes.py`** (novo, 305 linhas): a execução das estruturas no leilão saiu de `execucao.py`
  (709 → 474 linhas): `k_slippage_opcao`, `preco_opcao`, `lado_da_perna`, `execucao_de_perna`, `_PernaNoLeilao`,
  `abrir_estrutura`, `resultado_do_encerramento`, `fechar_estrutura`. `execucao.py` fica com `Execucao`, taxas
  (`TIPO_CUSTO_*`), `BPS` (era `_BPS`), as fábricas comuns e as ações. Importadores: `motor_opcoes`, `exercicio`,
  `test_execucao_opcoes`, `test_risco_opcoes`.
- **Uma fórmula de caixa**: `fluxo_de_perna` apagado; `_fluxo` (teste do caixa) monta as execuções hipotéticas com
  `_PernaNoLeilao.executar` e soma `Execucao.fluxo` (recebe o `id_tese`). `execucao_de_perna` sem o parâmetro morto
  `resultado` (quem encerra faz `replace(x, resultado=...)`).
- **`execucao.comprar_posicao`**: única fábrica de compra de ação (par de `vender_posicao`), com `abertura` opcional
  (None no exercício), `tipo_custo`, `ajuste_custo` (prêmio no custo médio) e a classe validada antes de mexer na
  Conta. Usada por `_comprar_no_leilao` e por `exercicio._entregar_objeto` (que faz `replace(id_tese=estrutura)`
  porque a posição pode continuar da Tese que já a tinha, como na venda).
- **`risco.AjusteEstrutura`** (paralela a `AberturaEstrutura`/`FechamentoEstrutura`): `_avaliar_ajuste_estrutura`
  devolve ela; o motor trata no `match` com `self.opcoes.ajustar_gatilhos(id_tese, gatilhos)` (novo método do
  `OrquestradorOpcoes`) e `_registrar_ajuste` comum. O motor não tem mais guarda por instrumento nem `replace`.
- **painel**: `CLASSE_OPCAO: ClasseIR` só em `painel.py` (execucao_opcoes e ir importam de lá); `SEPARADOR_CHAVE`
  usado por `chave_opcao` e pela coluna `chave` de `_quadro_de_opcoes`; `_proventos_em_dinheiro(t, ticker, condicao)`
  comum a `_proventos_na_data_com` e `_proventos_ate_vencimento` (a contagem da entrega continua em cada um).
- **Teto de prêmios** (`risco._avaliar_abertura_estrutura`): `investido` = Σ `estruturas.premio_investido(e, precos)`
  = max(prêmio líquido marcado, 0) × quantidade — a mesma métrica do débito da Ordem nova e de
  `comprometido.premios` (antes somava o bruto da comprada, inclusive a das travas de crédito). Teste
  `test_teto_de_premios_conta_o_debito_liquido_das_travas_ja_abertas`.
- **Ações cobertas não somem da trilha** (motor): a variante aplicada é a de "uma saída não se perde". A saída
  agendada fica na fila enquanto a posição existir (o filtro `acoes_livres > 0` do passo 3 sumiu), então o
  `saida_adiada` "as N ações ... cobrem venda coberta" é verdadeiro a cada pregão até a cobertura acabar (pó,
  encerramento) ou o exercício levar as ações. Gatilho com todas as ações cobertas registra o `gatilho` e agenda a
  saída com o motivo (se já há saída agendada, não repete). O prazo não é mais calado por ações cobertas e agenda a
  saída. `Conta.posicoes_livres()` não foi criada: nenhum dos três laços filtra mais por ações livres. Testes
  `test_gatilho_de_acoes_cobertas_agenda_a_saida_que_espera_a_cobertura_acabar` e
  `test_prazo_de_acoes_cobertas_agenda_a_saida_em_vez_de_se_calar`.
- Docs: techspec ("Visão Geral dos Componentes") com `execucao_opcoes`, `exercicio`, `motor_opcoes` (e `eventos` sem
  vencimento/exercício); PENDENCIAS e `5_task_verification.md` apontam para `backtest.exercicio` /
  `execucao_opcoes`; docstrings de `backtest/__init__`, `motor`, `execucao`, `motor_opcoes` atualizadas.

## 3ª review thermo-nuclear (2026-10-11)
- **Gatilho com ações cobertas, um caminho só**: `executar_gatilho` devolve em `resta` a posição inteira menos o
  vendido (livres cortadas pela participação + cobertas); nada vendido → `(None, posicao.quantidade)`. O motor agenda
  qualquer `resta > 0` (sem ramo especial para "todas cobertas"); a única guarda é não redisparar se as livres
  acabaram e a saída já espera. Antes, posição em parte coberta perdia a saída das cobertas.
- **`backtest/risco_opcoes.py`**: `avaliar_estrutura` (abrir/fechar/ajustar), `referencia_do_gatilho`,
  `_limites_do_instrumento` (put coberta: teto por ativo; venda coberta: ações livres), `_comprometer`. Tipos
  (`AberturaEstrutura` etc.), `Comprometido`, `dimensionar`, `gatilhos_fora_da_referencia`, `risco_da_operacao` e
  `arredondar_ao_lote_de_opcoes` ficam em `risco.py`; `risco.avaliar_ordem` importa `risco_opcoes` dentro da função
  (ciclo). Testes que fazem monkeypatch de `marcar` para opções miram `risco_opcoes`.
- **painel**: `ProventoEmDinheiro(provento, valor: Decimal)` é o retorno de `proventos_na_data_com` /
  `proventos_ate_vencimento` (consumidores: `marcacao.marcar`, `exercicio.provento_na_data_com`);
  `_linhas_liberadas(t, chave)` (gerador, checagens antes) sustenta `_linha_opcao(t, chave) -> _LinhaOpcao | None` e
  `_iv_ultimo_negocio(t, chave) -> (date, float) | None`.
- **`execucao_opcoes._maximo_pelo_caixa`**: desce com `arredondar_ao_lote_de_opcoes(q − 1, lote)` (aceita a quantidade
  fora do lote de uma estrutura depois de grupamento).
- `motor_opcoes.EncerramentoAgendado(objeto, id_tese, motivo, agendada_em, ordem)`; `Saida` sem `ordem`.
- `TipoEvento = Literal[TipoFatoOpcao, ...]`; `Estrutura.com_quantidade` removido.
- Mensagem da put coberta sem caixa: "caixa livre com a reserva X não paga o exercício (T)" (teste ajustado).
