---
status: completed
title: "Tarefa 2.0: Raio-X do Treino e amostra estratificada"
type: agent
complexity: medium
dependencies: []
---

# Tarefa 2.0: Raio-X do Treino e amostra estratificada

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Pré-calcular em Python o diagnóstico quantitativo de uma Rodada de Treino (o "raio-X") e escolher uma amostra estratificada de ~30 trades com suas Decisões e Snapshots, para que o revisor interprete sem ler tudo.

<requirements>
- `revisor/raiox.py` → `raiox.json` + `raiox.md`, a partir dos artefatos exportados da Rodada (PRD 3/4):
  - resultado por instrumento, convicção, prazo, motivo de saída, setor
  - resultado por regime: tendência do IBOV, volatilidade, ciclo da Selic (calculados ponto-no-tempo em cada D)
  - MFE/MAE; taxa de "alvo antes do stop"; calibração da convicção (acerto e retorno médio por nível)
  - Teses cuja invalidação ocorreu e a posição não foi fechada
  - overtrading: nº de operações vs resultado; tempo médio em posição
  - comparação com as Estratégias de referência no mesmo Split
- `revisor/amostra.py`: 10 piores, 10 melhores, 10 aleatórios (semente) **somente do Treino**; para cada trade: `decisao.md`, Snapshot extraído da Data de decisão de entrada, notas lidas
- Recusar Rodadas que não sejam do Treino
</requirements>

## Subtarefas

- [x] 2.1 Fixture: Rodada de Treino gravada (brinquedo, via `--reusar-decisoes` do PRD 4)
- [x] 2.2 Cada estatística com teste de valor conhecido
- [x] 2.3 Regimes calculados sem dados futuros, com teste
- [x] 2.4 Amostra determinística e só do Treino, com testes
- [x] 2.5 Render do `raiox.md` com teste de conteúdo
- [x] 2.6 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: `revisor/raiox.py` e `revisor/amostra.py` em "Visão Geral dos Componentes".

## Critérios de Sucesso

- Estatísticas do brinquedo iguais às calculadas à mão
- Rodada de Validação recusada

## Testes da Tarefa

- [x] Testes de unidade: estatísticas, regimes, amostra
- [x] Testes de integração: raio-X e amostra de uma Rodada gravada

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/revisor/{raiox,amostra}.py`
