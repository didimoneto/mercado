---
status: completed
title: "Tarefa 7.0: Estratégias de referência e sanidade do motor"
type: backtest
complexity: medium
dependencies: [6]
---

# Tarefa 7.0: Estratégias de referência e sanidade do motor

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Implementar as cinco Estratégias de referência (geram Ordens no contrato v1) e o comando `mercado backtest sanidade`, que roda benchmarks e a estratégia aleatória na base real e verifica as tolerâncias do PRD. Rodadas fora da tolerância ficam marcadas como suspeitas.

<requirements>
- `backtest/estrategias/`: `bh_bova11`, `cdi`, `momentum` (top-N do Universo por retorno 6–12 meses, rebalanceamento mensal, N em config), `venda_coberta` (BOVA11 + call fora do dinheiro do vencimento seguinte, mensal), `aleatoria` (Ordens válidas sorteadas com semente; várias sementes)
- As estratégias leem dados só via PainelPIT, no mesmo pregão em que decidem
- `mercado backtest referencia <estrategia> --split S [--sementes N]`
- `mercado backtest sanidade`, na base real, para Treino e Validação:
  - buy & hold BOVA11 com erro ≤ 0,5 p.p./ano frente ao retorno ajustado do ETF
  - 100% CDI com erro ≤ 0,01%
  - aleatória (≥ 20 sementes) dentro de benchmark − custos ± 2 desvios
  - venda coberta com exercícios e pós coerentes com o fechamento do objeto em cada vencimento
  - desempenho ≤ 5 min por Rodada
  - sensibilidade: custos +50%
- Resultado da sanidade gravado e usado para marcar Rodadas `suspeita`
</requirements>

## Subtarefas

- [ ] 7.1 Estratégias com testes no brinquedo (Ordens geradas esperadas)
- [ ] 7.2 Comando `referencia`
- [ ] 7.3 Comando `sanidade` com testes no brinquedo
- [ ] 7.4 Execução da sanidade na base real (marcador `lento`/`rede` conforme o caso) e registro no `memory/MEMORY.md`
- [ ] 7.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Testes de Sanidade / Regressão de Resultados" e PRD F7 e Objetivos.

## Critérios de Sucesso

- Todas as tolerâncias atendidas na base real (ou desvios explicados e registrados)
- Estratégia aleatória sem lucro sistemático

## Testes da Tarefa

- [ ] Testes de unidade: geração de Ordens de cada estratégia
- [ ] Testes de integração: `sanidade` no brinquedo; execução real registrada

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/backtest/estrategias/*.py`, `src/mercado/cli.py`, `tasks/prd-backtest/memory/MEMORY.md`
