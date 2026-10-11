---
status: completed
title: "Tarefa 3.0: Gatilhos, eventos corporativos, proventos e deslistagem"
type: backtest
complexity: medium
dependencies: [2]
---

# Tarefa 3.0: Gatilhos, eventos corporativos, proventos e deslistagem

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Completar o ciclo de vida de posições em ações: stops, alvos e prazos verificados a cada pregão; desdobramentos, grupamentos e bonificações; direito a proventos na data-com e crédito no pagamento; liquidação de ativos deslistados.

<requirements>
- `backtest/gatilhos.py`: verificação contra mínima e máxima do pregão; gap além do stop executa na abertura; stop e alvo no mesmo pregão → stop; prazo vencido → saída na abertura seguinte; gatilho pelo objeto ou pelo prêmio conforme a Ordem (o caminho de opções é completado na tarefa 5); posição aberta e fechada no mesmo pregão é marcada como day trade
- `backtest/eventos.py`: na data-ex, ajustar quantidade e preço médio; fração liquidada em dinheiro; direito a proventos para posições no fechamento da data-com; crédito na data de pagamento (JCP líquido do IR vigente da tarefa 1); deslistagem → liquidação pelo último preço negociado
- Todos os eventos registrados com motivo para a trilha de auditoria
- Só usa eventos liberados até t (via PainelPIT)
</requirements>

## Subtarefas

- [x] 3.1 Gatilhos com testes (gap, mesmo pregão, objeto vs prêmio, prazo, day trade)
- [x] 3.2 Eventos corporativos com testes (1:2, 10:1 com fração, bonificação)
- [x] 3.3 Proventos com testes (direito na data-com, crédito no pagamento, JCP 15% e 17,5%)
- [x] 3.4 Deslistagem com teste
- [x] 3.5 Integração no mercado de brinquedo com eventos e gatilhos
- [x] 3.6 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: ordem dos passos (2, 4, 5, 7), "Modelos de Dados" (Trades: motivos de saída) e PRD F2 e F5.

## Critérios de Sucesso

- Patrimônio preservado no desdobramento (exceto a fração em dinheiro)
- Provento creditado só na data de pagamento e só para quem tinha posição na data-com
- Stop prioritário quando stop e alvo são tocados no mesmo pregão

## Testes da Tarefa

- [x] Testes de unidade: gatilhos, eventos, proventos, deslistagem
- [x] Testes de integração: Rodada no brinquedo com resultados esperados

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/backtest/{gatilhos,eventos}.py`, `tests/unit/backtest/`
