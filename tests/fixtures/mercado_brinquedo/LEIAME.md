# Mercado de brinquedo (PRD `backtest`)

Base sintética pequena com resultados calculados à mão, usada por todas as tarefas do PRD `backtest`. O gerador é
`__init__.py` (quadros nos schemas canônicos; `gravar_base` grava uma base apta para `BaseEm`, `painel` monta o
`PainelPIT` em memória, `adulterar` troca o futuro por lixo). Os valores esperados estão em `esperado.py`.

## Calendário

60 pregões de 2012-01-02 a 2012-03-27 (dias de semana, menos o carnaval de 2012-02-20 e 2012-02-21), todos no Split
Treino. `i` é o índice do pregão (0 a 59).

## Ativos (preços por unidade, lote padrão)

| Ativo | Classe | Fechamento | Abertura | Volume financeiro | Quantidade | Faixa de slippage |
|---|---|---|---|---|---|---|
| BOVA11 | ETF | 60,00 + 0,10·i | fechamento − 0,05 | R$ 120 mi | 2.000.000 | 5 bps |
| PETR4 | ação (objeto de opções) | 20,00 + 0,05·i | fechamento + 0,03 | R$ 30 mi | 1.500.000 | 10 bps |
| VALE3 | ação | 40,00 − 0,04·i | fechamento + 0,02 | R$ 3 mi | 5.000 | 50 bps |

Máxima = max(abertura, fechamento) + 0,20; mínima = min(abertura, fechamento) − 0,20. A abertura de um pregão nunca é
igual ao fechamento do anterior (BOVA11: abertura_i = fechamento_{i−1} + 0,05), o que prova que a Ordem de D não
executa com preço de D.

- VALE3 não negocia no pregão 10 (2012-01-16): sem negócio → Ordem não executa.
- VALE3 negocia só 5.000 ações por pregão: com participação de 10%, uma Ordem executa no máximo 500.
- Universo: jan e fev = {BOVA11, PETR4, VALE3}; mar = {BOVA11, PETR4} (VALE3 sai; abrir VALE3 em março é recusado).
  Cada mês é liberado no 1º pregão do mês. PETR4 é o objeto de opções.
- Setor (FCA): PETR4 "Petróleo, Gás e Biocombustíveis", VALE3 "Extração Mineral"; BOVA11 sem setor.
- Opções sobre PETR4 (vencimento 2012-03-19): call americana PETRC21 (strike 21, prêmio 0,80 + 0,01·i, só nos pregões
  pares) e put europeia PETRO19 (strike 19, prêmio 0,60 − 0,005·i, todos os pregões até o vencimento).
- IBOV: 57.000 + 50·i.
- CDI (% ao dia): jan 0,039270; fev 0,037430; mar 0,036680. O CDI do pregão i é liberado no pregão i+1.
- Proventos: nenhum (as tarefas de eventos acrescentam os seus).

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
