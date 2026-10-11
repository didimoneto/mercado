---
status: completed
title: "Tarefa 4.0: IR mensal completo"
type: backtest
complexity: high
dependencies: [3]
---

# Tarefa 4.0: IR mensal completo

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Apurar o IR mensal da Conta simulada conforme a Lei 11.033/2004 e a IN RFB 1.585/2015 (simplificado para a simulação): categorias comum e day trade, isenção de ações, IRRF, compensação de prejuízos e pagamento do DARF no mês seguinte.

<requirements>
- `backtest/ir.py`:
  - custo médio ponderado por ativo; day trade = compra e venda do mesmo ativo no mesmo pregão (FIFO intradiário)
  - categoria comum a 15%; day trade a 20%
  - isenção quando as vendas de ações à vista no mês ≤ R$ 20 mil (exclui ETF, opções e ações vendidas por exercício)
  - prêmio incorporado ao custo ou ao preço no exercício; opção que vira pó = ganho ou perda no vencimento (com hooks para a tarefa 5)
  - IRRF de 0,005% (venda à vista; soma positiva dos prêmios do dia; não no exercício; dispensa ≤ R$ 1) e de 1% no day trade, abatidos do DARF
  - prejuízo transportado sem prazo, por categoria
  - apuração no último pregão do mês; DARF debitado no último pregão do mês seguinte
- Registro mensal em `ir.parquet` (base, isenção, prejuízo usado/acumulado, IRRF, DARF)
- Regras e alíquotas vêm de `regras/tributacao.py` (tarefa 1); nada hardcoded aqui
</requirements>

## Subtarefas

- [x] 4.1 Casos de teste calculados à mão, derivados da IN 1.585 (documentados no teste)
- [x] 4.2 Custo médio e identificação de day trade
- [x] 4.3 Isenção, alíquotas e IRRF
- [x] 4.4 Compensação de prejuízos por categoria
- [x] 4.5 DARF no mês seguinte e integração ao motor (passo 9)
- [x] 4.6 Integração no brinquedo: meses com isenção, com prejuízo e com day trade
- [x] 4.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Modelos de Dados" (IR) e `docs/custos-e-tributacao.md`.

## Critérios de Sucesso

- Todos os casos à mão batem centavo a centavo
- Venda de ETF de R$ 10 mil com lucro paga IR; venda de ação de R$ 10 mil com lucro não paga
- Prejuízo de day trade não compensa lucro comum

## Testes da Tarefa

- [x] Testes de unidade: custo médio, day trade, isenção, IRRF, compensação, DARF
- [x] Testes de integração: Rodada no brinquedo com `ir.parquet` esperado

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/backtest/ir.py`, `src/mercado/regras/tributacao.py`, `tests/unit/backtest/test_ir.py`
