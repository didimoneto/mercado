---
status: completed
title: "Tarefa 5.0: Opções — compra, marcação por modelo, exercício, estruturas e exercício antecipado"
type: backtest
complexity: high
dependencies: [3]
---

# Tarefa 5.0: Opções — compra, marcação por modelo, exercício, estruturas e exercício antecipado

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Adicionar ao motor todos os Instrumentos permitidos com opções: call e put compradas, trava de alta, trava de baixa, venda coberta e put vendida coberta por caixa. Inclui marcação por modelo de séries sem negócio, vencimento e exercício pela regra da época, exercício antecipado por dividendo e invariantes de cobertura.

<requirements>
- Execução de opções só em pregão com negócio na série (entrada e saída), com slippage de opções (`max(1 tick, k × prêmio)` por faixa) e taxa de opções (tarefa 1)
- `backtest/marcacao.py`: série sem negócio marcada por preço teórico com a IV do último negócio, **reusando** a precificação do PRD #1 (`derivados/opcoes_gregas`: vollib para europeias, QuantLib para americanas)
- Gatilhos de opções pelo prêmio ou pelo objeto (completar a tarefa 3); saída agendada até haver negócio
- `backtest/estruturas.py`: estruturas com pernas; invariantes: venda coberta sempre com ações suficientes; put coberta sempre com caixa reservado para o strike; travas com pernas casadas; fechamento consistente de todas as pernas; recusa se a cobertura não existir
- Vencimento (data do DATVEN): exercício se ≥ R$ 0,01 ITM (regra da época via `regras/opcoes.py`), gerando compra ou venda do objeto ao strike com custo de exercício; pó caso contrário; hooks de IR (tarefa 4) para o prêmio
- Exercício antecipado de calls americanas vendidas na data-com quando o dividendo supera o valor extrínseco
- Caixa insuficiente para exercício de put → liquidação registrada (não deve ocorrer se a invariante for respeitada; teste garante)
</requirements>

## Subtarefas

- [x] 5.1 Compra de call/put com execução, custos e testes
- [x] 5.2 Marcação por modelo com testes (reuso do PRD #1)
- [x] 5.3 Vencimento e exercício (pré e pós 2021) com testes
- [x] 5.4 Estruturas e invariantes com testes (travas, venda coberta, put coberta)
- [x] 5.5 Exercício antecipado por dividendo com testes
- [x] 5.6 Integração no brinquedo: uma estrutura de cada tipo até o vencimento
- [x] 5.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Visão Geral dos Componentes" (`estruturas`, `marcacao`, `eventos`), ordem dos passos (3, 4, 6) e PRD F4.

## Critérios de Sucesso

- Nenhuma opção vendida sem cobertura em nenhum pregão de nenhum teste
- Exercício gera a posição correta no objeto e o caixa correto
- Opção sem negócio nunca é negociada fora do vencimento

## Testes da Tarefa

- [x] Testes de unidade: compra, marcação, vencimento, estruturas, exercício antecipado
- [x] Testes de integração: estruturas completas no brinquedo; invariantes verificadas em todo pregão

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/backtest/{estruturas,marcacao,eventos,gatilhos,execucao}.py`, `src/mercado/regras/opcoes.py`, `src/mercado/derivados/opcoes_gregas.py` (reuso)
