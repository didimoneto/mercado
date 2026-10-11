# Mercado de brinquedo (PRD `backtest`)

Base sintética pequena com resultados calculados à mão, usada por todas as tarefas do PRD `backtest`. O gerador é
`__init__.py` (quadros nos schemas canônicos; `gravar_base` grava uma base apta para `BaseEm`, `painel` monta o
`PainelPIT` em memória, `adulterar` troca o futuro por lixo). Os valores esperados estão em `esperado.py`.

## Calendário

60 pregões de 2012-01-02 a 2012-03-27 (dias de semana, menos o carnaval de 2012-02-20 e 2012-02-21), todos no Split
Treino. `i` é o índice do pregão (0 a 59).

O calendário da B3 do brinquedo (`CALENDARIO`, que `painel` usa) são esses pregões e, depois deles, a projeção sem
os dias fictícios 2012-03-28 a 2012-03-30 (`FERIADOS_2012`): o pregão seguinte ao 59 é 2012-04-02, então o 59 é o
último pregão de março (vence o DARF de fevereiro). O último pregão do mês vem só do calendário, nunca do fim do
painel: um painel truncado no 45 (07/03) sabe que o 46 vem em março e não vence nada no 45. A base gravada em disco
não leva esse calendário (`config/feriados.yaml` não tem 2012): a Rodada pela base recebe
`executar_rodada(..., calendario=CALENDARIO)`; sem ele, o último pregão não vence nada (aviso no log).

## Ativos (preços por unidade, lote padrão)

| Ativo | Classe | Fechamento | Abertura | Volume financeiro | Quantidade | Faixa de slippage |
|---|---|---|---|---|---|---|
| BOVA11 | ETF | 60,00 + 0,10·i | fechamento − 0,05 | R$ 120 mi | 2.000.000 | 5 bps |
| PETR4 | ação (objeto de opções) | 20,00 + 0,05·i | fechamento + 0,03 | R$ 30 mi | 1.500.000 | 10 bps |
| VALE3 | ação | 40,00 − 0,04·i | fechamento + 0,02 | R$ 3 mi | 5.000 | 50 bps |
| BBDC4 | ação (eventos) | 30,00 + 0,10·i; desde o pregão 40: 15,00 + 0,05·i | fechamento + 0,02 (+ 0,01 desde o 40) | R$ 50 mi | 1.000.000 | 10 bps |
| OGXP3 | ação (deslistada) | 5,00 − 0,02·i, só até o pregão 25 | fechamento + 0,01 | R$ 10 mi | 2.000.000 | 25 bps |

Máxima = max(abertura, fechamento) + 0,20; mínima = min(abertura, fechamento) − 0,20. A abertura de um pregão nunca é
igual ao fechamento do anterior (BOVA11: abertura_i = fechamento_{i−1} + 0,05), o que prova que a Ordem de D não
executa com preço de D.

- VALE3 não negocia no pregão 10 (2012-01-16): sem negócio → Ordem não executa.
- VALE3 negocia só 5.000 ações por pregão: com participação de 10%, uma Ordem executa no máximo 500.
- OGXP3 negocia só até o pregão 25 (2012-02-06) e depois some (deslistada; a base não diz quando).
- Universo: jan e fev = {BOVA11, PETR4, VALE3, BBDC4, OGXP3}; mar = {BOVA11, PETR4, BBDC4} (VALE3 e OGXP3 saem;
  abrir VALE3 em março é recusado). ITUB4 nunca está no brinquedo (os testes a usam como "fora do Universo").
  Cada mês é liberado no 1º pregão do mês. PETR4 é o objeto de opções.
- Setor (FCA): PETR4 "Petróleo, Gás e Biocombustíveis", VALE3 "Extração Mineral"; BOVA11 sem setor.
- Opções sobre PETR4 (vencimento 2012-03-19 = pregão 53, PETR4 a 22,65; `SERIES_OPCOES`), prêmio = abertura =
  fechamento, máxima/mínima = prêmio ± 0,05, 20 negócios e 10.000 opções por pregão (volume < R$ 100 mil: k = 10%):

  | Série | Tipo | Estilo | Strike | Prêmio | Negocia |
  |---|---|---|---|---|---|
  | PETRO19 | put | europeia | 19 | 0,60 − 0,005·i | todo pregão até o 53 |
  | PETRC21 | call | americana | 21 | 0,80 + 0,01·i | só nos pregões pares (sem negócio no 53) |
  | PETRC22 | call | americana | 22 | 0,40 + 0,008·i | todo pregão até o 53 |
  | PETRO20 | put | europeia | 20 | 0,90 − 0,015·i | todo pregão até o 53 |
  | PETRO23 | put | europeia | 23 | 3,10 − 0,045·i | todo pregão até o 53 |

  A vol implícita de cada negócio (`opcoes_gregas`) sai do cálculo do PRD #1 (`calcular_gregas`) com o fechamento de
  PETR4 e o CDI de i−1 (no pregão 0 não há CDI: `sem_taxa`); a marcação por modelo das séries sem negócio usa ela.
- IBOV: 57.000 + 50·i.
- CDI (% ao dia): jan 0,039270; fev 0,037430; mar 0,036680. O CDI do pregão i é liberado no pregão i+1.
- Proventos (só BBDC4, `PROVENTOS_BBDC4` no gerador); data-ex = pregão
  seguinte à data-com; liberação = pregão seguinte à aprovação:

| Tipo | Aprovação | Data-com | Data-ex | Pagamento | Valor / razão | Liberado |
|---|---|---|---|---|---|---|
| dividendo | 5 | 14 | 15 | 25 | 0,50 | 6 |
| JCP | 5 | 14 | 15 | — (sem data na base) | 0,40 bruto | 6 |
| subscrição | 10 | 20 | 21 | — | 25,00 (razão 0,1) | 11 |
| desdobramento | 30 | 39 | 40 | — | razão 2 | 31 |
| dividendo (tardio) | 44 | 42 | 43 | 50 | 0,20 | 45 (depois do data-ex) |

## Convenções do motor usadas nas contas

- Capital inicial R$ 100.000. O caixa do fechamento do pregão i−1 rende o CDI do pregão i−1 no pregão i, sem
  arredondar (no pregão 0 não há rendimento).
- Ordem de D executa no leilão de abertura de D+1: abertura ± slippage, arredondada ao centavo contra a Ordem;
  custo = taxa de leilão vigente (0,0345% em 2012), ao centavo, meio para cima.

## 100% CDI (nenhuma Ordem)

Patrimônio no fechamento do pregão n = 100.000 × Π_{i=0}^{n−1} (1 + CDI_i/100). No fim (n = 59):
100.000 × 1,00039270^21 × 1,00037430^19 × 1,00036680^19.

## Buy & hold BOVA11 (configuração de benchmark: teto por ativo 100%, sem stop obrigatório)

Ordem `abrir acao BOVA11`, sem stop, convicção 5, Data de decisão 2012-01-02 (pregão 0).

1. Dimensionamento no fechamento do pregão 0: patrimônio 100.000, preço de referência 60,00; tetos (ativo,
   exposição, caixa) = 100.000 → 100.000 / 60,00 = 1.666,67 → **1.666**.
2. Execução no pregão 1 (2012-01-03): abertura 60,05; volume médio 120 mi → 5 bps; 60,05 × 1,0005 = 60,080025 →
   **60,09**.
3. Caixa: 1.666 × 60,09 = 100.109,94 (não cabe). 1.664 × 60,09 = 99.989,76 + custo 34,50 = 100.024,26 (não cabe).
   1.663 × 60,09 = **99.929,67** + custo 99.929,67 × 0,000345 = 34,4757 → **34,48** = 99.964,15. Executa **1.663**.
4. Caixa depois da compra: 100.000 − 99.964,15 = 35,85; no mesmo pregão, o caixa de 100.000 do fechamento do pregão
   0 rende o CDI do pregão 0 (+39,27).
5. Patrimônio no pregão i ≥ 1 = caixa (rendendo CDI dali em diante) + 1.663 × (60,00 + 0,10·i). No fim:
   1.663 × 65,90 = 109.591,70 + caixa 76,79 = 109.668,49 (retorno 9,668%).

O retorno do ETF no período é 65,90/60,00 − 1 = 9,833%; o buy & hold rende 9,668%: a diferença é o custo de
entrada (slippage de 1.663 × (60,09 − 60,00) = 149,67 contra o fechamento de D + emolumentos de 34,48) e os
R$ 35,85 que ficaram em caixa.

## Gatilhos, eventos e proventos (configuração padrão, `ordens_eventos()`)

Cinco Ordens (Regras de risco padrão: stop obrigatório, 1% de risco, teto de 20% por ativo):

1. **BBDC4**, Data de decisão no pregão 2, stop 25,00, convicção 5. Patrimônio no fechamento do pregão 2:
   100.000 × 1,00039270² = 100.078,55; risco 1.000,79 / (30,20 − 25,00) = 192,46 → **192** (teto por ativo 662).
   Execução no pregão 3: abertura 30,32 × 1,001 = 30,35032 → **30,36**; 192 × 30,36 = 5.829,12; custo 0,0345% =
   **2,01**.
   - Pregão 15 (data-ex do dividendo e do JCP; a data-com, 14, tinha 192 ações): dois direitos. O JCP não tem data
     de pagamento na base → crédito no próprio data-ex: 192 × 0,40 = **76,80** bruto, IR retido de 15% (2012) =
     **11,52**, líquido **65,28**. O dividendo é creditado no pagamento informado (pregão 25): 192 × 0,50 = **96,00**.
   - Pregão 21: subscrição só registrada (o motor não exerce o direito).
   - Pregão 40 (data-ex do desdobramento 1:2): 192 → **384** ações; custo total igual (custo médio ÷ 2); stop 25,00
     → **12,50** (sem o ajuste, a abertura de 17,01 dispararia o stop em gap). Valor no fechamento da data-com:
     192 × 33,90 = 384 × 16,95 = 6.508,80 (sem fração).
   - Pregão 45: o dividendo de 0,20 (data-com 42, data-ex 43) só é liberado agora; a posição da data-com (384) tem
     direito, registrado como tardio; crédito no pagamento (pregão 50): 384 × 0,20 = **76,80**.
2. **VALE3**, pregão 2, stop 39,00, prazo 7. Risco 1.000,79 / (39,92 − 39,00) = 1.087; teto por ativo
   20.015,71 / 39,92 = 501,4 → **501**; no pregão 3 a participação (10% de 5.000) deixa **500**. O prazo conta o
   pregão da entrada: pregões 3 a 9 = 7 → vence no fechamento do 9; saída agendada para o 10, em que VALE3 não
   negocia (adiada); executa no 11: abertura 39,58 × 0,995 = 39,3821 → **39,38**, taxa de leilão.
3. **OGXP3**, pregão 3, stop 4,00. Último negócio no pregão 25 (fechamento 5,00 − 0,50 = **4,50**). Pregões 26 a 46
   sem negócio = 21 = limite da configuração → liquidada no passo 2 do pregão **47** a 4,50, sem custo.
4. **PETR4**, pregão 5, stop 19,00, alvo 21,00. Entra no pregão 6; no 16 a abertura (20,83) fica abaixo do alvo e a
   máxima (21,03) o alcança → venda a **21,00** (ordem limitada, sem slippage), taxa à vista.
5. **PETR4**, pregão 20, stop 20,90 (fechamento 21,00). Entra no pregão 21: abertura 21,08 × 1,001 = 21,10108 →
   **21,11**; a mínima do mesmo pregão (21,05 − 0,20 = 20,85) toca o stop → venda a 20,90 × 0,999 = 20,8791 →
   **20,87**, **day trade**, taxa de day trade (0,025% em 2012).

Variação (`test_compra_decidida_na_data_com_do_desdobramento_e_cancelada`): a compra de BBDC4 decidida no pregão 39
(data-com do 1:2), com stop 30,00, em vez do pregão 2. No data-ex (40) a oferta é cancelada (`NaoExecutada`,
"evento corporativo no pregão de execução"), como a B3 faz com as ofertas em aberto: sem o cancelamento, ela compraria
260 a 17,03 (quantidade e stop na escala de antes) e sairia no stop no mesmo pregão, como day trade.

## IR mensal (configuração padrão, `ordens_ir()`)

Seis Ordens (Regras de risco padrão). Taxas de 2012: leilão = à vista = 0,0345%, day trade 0,025%. IR
(`config/regras/tributacao.yaml`): 15% comum, 20% day trade, isenção do ganho de ações à vista se as vendas
dessas operações no mês ficam até R$ 20.000,00, IRRF de 0,005% sobre as vendas comuns e de 1% sobre o resultado
positivo do day trade do pregão, dispensado se o total do mês (por categoria) for ≤ R$ 1,00. Apuração no último
pregão do mês (31/01 = pregão 21, 29/02 = 40 e, por ser o último da Rodada, 27/03 = 59); o IRRF retido sai do caixa
na apuração e o DARF no último pregão do mês seguinte. Resultado de venda = financeiro − custo − quantidade × custo
médio (com o custo de compra).

**Janeiro: prejuízo comum, sem isenção.** Decididas no pregão 0 (patrimônio 100.000; caixa folgado):

1. **VALE3**, stop 39,00, prazo 5: risco 1.000 / (40,00 − 39,00) = 1.000; teto por ativo 20.000 / 40,00 = **500**
   (a participação também deixa 500). Pregão 1: 39,98 × 1,005 = 40,1799 → **40,18**; 20.090,00 + custo **6,93**.
   O prazo conta os pregões 1 a 5; sai no leilão do 6: 39,78 × 0,995 = 39,5811 → **39,58**; 19.790,00 − **6,83**.
   Resultado: 19.783,17 − 20.096,93 = **−313,76**.
2. **OGXP3**, stop 4,00, prazo 5: risco 1.000 / 1,00 = **1.000** (teto 4.000). Pregão 1: 4,99 × 1,0025 = 5,002475 →
   **5,01**; 5.010,00 + **1,73**. Sai no 6: 4,89 × 0,9975 = 4,877775 → **4,87**; 4.870,00 − **1,68**. Resultado:
   4.868,32 − 5.011,73 = **−143,41**.
3. **BOVA11**, stop 59,00, prazo 30: teto 20.000 / 60,00 = **333**. Pregão 1: **60,09**; 20.009,97 + **6,90**.

Vendas de ações no mês: 19.790,00 + 4.870,00 = **24.660,00** > 20.000 → sem isenção. Comum: −313,76 − 143,41 =
**−457,17** → prejuízo comum de 457,17. IRRF: 24.660,00 × 0,005% = 1,233 → **1,23** (> R$ 1: retido), debitado no
pregão 21 sem IR a abater → crédito de IRRF de 1,23. DARF zero.

**Fevereiro: ETF tributado depois do prejuízo; day trade com perda.**

4. BOVA11 sai no leilão do pregão 31 (prazo 30: pregões 1 a 30): 63,05 × 0,9995 = 63,018475 → **63,01**;
   20.982,33 − **7,24**. Resultado: 20.975,09 − 20.016,87 = **958,22** (ETF: sem isenção; IRRF 1,049 → **1,05**).
5. **PETR4**, decidida no pregão 25, stop 21,24 (fechamento 21,25). Patrimônio no fechamento do 25 =
   **101.076,55** (caixa rendendo CDI + 333 × 62,50; `esperado.patrimonio_ir`): teto 20.215,31 / 21,25 = 951,3 →
   **951** (o risco daria 101 mil ações). Pregão 26: 21,33 × 1,001 = 21,35133 → **21,36**; 20.313,36 + **7,01**. A
   mínima (21,10) toca o stop no mesmo pregão: 21,24 × 0,999 = 21,21876 → **21,21**, taxa de day trade:
   20.170,71 − **5,04**. Day trade: 20.165,67 − 20.320,37 = **−154,70**.

Comum: 958,22 − prejuízo 457,17 = **501,05** × 15% = 75,1575 → **75,16**. O prejuízo de day trade (154,70) não abate o
ganho comum: fica para o day trade. IRRF: 1,05 (> R$ 1, retido no pregão 40) + crédito 1,23 = 2,28 abatidos → DARF
**72,88**, pago no último pregão de março (27/03, pregão 59).

**Março: ações isentas; day trade com ganho compensado.**

6. **BBDC4** (depois do desdobramento), decidida no pregão 42, stop 16,00, prazo 10. Patrimônio no 42 =
   **101.680,48** (só caixa): risco 1.016,80 / (17,10 − 16,00) = 924,4 → **924** (teto 1.189). Pregão 43:
   17,16 × 1,001 = 17,17716 → **17,18**; 15.874,32 + **5,48**. Sai no 53: 17,66 × 0,999 = 17,64234 → **17,64**;
   16.299,36 − **5,62**. Resultado **413,94**. O dividendo tardio (data-com 42) não é dela (aberta no 43).
7. **PETR4**, decidida no pregão 45, stop 22,05, alvo 22,50. Patrimônio no 45 = **101.839,96**: teto
   20.367,99 / 22,25 = 915,4 → **915**. Pregão 46: 22,33 × 1,001 = 22,35233 → **22,36**; 20.459,40 + **7,06**; a
   máxima (22,53) alcança o alvo: **22,50** (ordem limitada), taxa de day trade: 20.587,50 − **5,15**. Day trade:
   20.582,35 − 20.466,46 = **115,89**.

Vendas de ações no mês (BBDC4): **16.299,36** ≤ 20.000 → ganho de **413,94 isento** (IRRF 0,81 dispensado). Day trade:
115,89 abate o prejuízo de day trade de fevereiro (154,70 → **38,81**), base zero. IRRF de day trade:
115,89 × 1% = 1,1589 → **1,16** (> R$ 1: retido no pregão 59) sem IR a abater → crédito 1,16. No pregão 59 saem o
DARF de fevereiro (72,88) e o IRRF de março (1,16).

Patrimônio de todos os pregões: `esperado.patrimonio_ir()` (as execuções no caixa, depois o CDI do pregão anterior
sobre o caixa do fechamento anterior, depois a marcação; os débitos de IR saem depois da marcação, e o caixa do
fechamento já sem eles rende o CDI do dia seguinte).

## Opções (configuração padrão, `ordens_opcoes()`)

Uma estrutura de cada tipo sobre PETR4, todas até o vencimento (pregão 53, PETR4 a 22,65). Taxas de 2012: opções
0,134% sobre o prêmio; exercício = à vista comum, 0,0345% sobre strike × quantidade. Slippage de opções: abertura ±
max(0,01; 10% × abertura) (todas as séries na faixa abaixo de R$ 100 mil), no tick contra a Ordem. Participação: 10% de
10.000 = 1.000 opções por série e pregão. Execuções e custos em `esperado.OPCOES_EXECUCOES`.

| Tese | Decisão | Instrumento | Execução | Dimensionamento |
|---|---|---|---|---|
| pc | 1 | put coberta PETRO23, stop pelo prêmio 3,20 | pregão 2: vende 800 a 3,01 − 0,301 = 2,709 → **2,70**; custo 2,89; reserva 800 × 23 = 18.400 | risco 1.000 / (3,20 − 3,055) = 6.896; teto por ativo 20.000 / 23 = 869 → **800** |
| acoes-vc | 2 | ação PETR4, stop 19,00 | pregão 3: **907** a 20,21 | patrimônio do 2 já com a put vendida (−2.408) |
| vc | 4 | venda coberta PETRC22 | pregão 5: vende **900** a 0,44 − 0,044 = 0,396 → **0,39** | as 907 ações livres → 900 |
| call | 5 | call PETRC21, stop pelo objeto 19,50 | pregão 6 (par): 0,86 + 0,086 → **0,95**; 1.000 (participação) | 1.100 pedidas |
| put | 6 | put PETRO19, stop 23,50 | pregão 7: 0,565 + 0,0565 → **0,63**; 1.000 | 1.700 pedidas |
| ta | 7 | trava de alta: compra PETRC21, vende PETRC22 | pregão 8: **0,97** e **0,41**; 1.000 cada | 2.400 pedidas |
| tb | 8 | trava de baixa: compra PETRO23, vende PETRO20 | pregão 9: **2,97** e **0,68**; 500 cada | débito 2,74 − 0,78 = 1,96: 1.000 / 1,96 → 500 |

Vencimento (pregão 53, regra de 2012: exercício manual, modelado se ≥ R$ 0,01 dentro do dinheiro), na ordem das Teses:

- **call**: PETRC21 (strike 21) 1,65 dentro → exercida: a perna sai a zero (resultado zero) e compra 1.000 PETR4 a
  21,00 (21.000,00 + 7,25 de exercício); o custo médio leva o prêmio pago. PETRC21 não negocia no 53: o exercício
  não precisa de negócio.
- **pc**: PETRO23 (strike 23) 0,35 dentro → exercida: compra 800 PETR4 a 23,00 (18.400,00 + 6,35) com o caixa
  reservado; o custo médio abate o prêmio recebido.
- **put**: PETRO19 fora → pó (venda a zero, perde 630,84).
- **ta**: as duas pernas liquidadas pelo intrínseco: vende PETRC21 a 1,65 (custo 2,21) e recompra PETRC22 a 0,65
  (custo 0,87).
- **tb**: PETRO23 liquidada a 0,35 (custo 0,23); PETRO20 vira pó (recompra a zero, o lançador fica com o prêmio).
- **vc**: PETRC22 (strike 22) 0,65 dentro → exercida: a perna sai a zero e as 900 ações cobertas são vendidas a 22,00
  (19.800,00 − 6,83), com o prêmio recebido (350,53) no preço de venda para o IR.

PETR4 no fim: 907 + 1.000 + 800 − 900 = **1.807**. As entregas do exercício (compra e venda de PETR4 no 53) não são
day trade. O caixa de cada pregão (execuções no passo 3, CDI no passo 5, vencimento no passo 6, IR no passo 9) é
`esperado.caixa_opcoes`; as séries sem negócio são marcadas pelo modelo (o patrimônio não é calculado à mão).
