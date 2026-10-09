---
status: pending
title: "Tarefa 2.0: Contas principal e sombra com o motor em duas fases"
type: backtest
complexity: medium
dependencies: [1]
---

# Tarefa 2.0: Contas principal e sombra com o motor em duas fases

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Manter as duas Contas simuladas do Paper trading (principal e Série sombra), avançadas pelo mesmo motor do backtest em duas fases, com troca de Versão no pregão seguinte à Promoção e segmentos por Versão. Garantir que a Série sombra é equivalente ao backtest.

<requirements>
- `aovivo/contas.py`: `aovivo/contas/{principal,sombra}/` com o estado do motor (PRD 3, tarefa 9.0) + `segmentos.json` (`[{versao, desde, ate, retroativo}]`)
- Etapas reais: `processar_ate_fechamento(D)` nas duas Contas antes dos Snapshots; `receber_ordens(D, ordens)` depois das Decisões
- Versão vigente lida no início de cada pregão; mudou → novo segmento a partir de D
- Etapa `snapshots`: Snapshot da sombra gerado com as funções do PRD 4 (sem Notícias); da principal, com espaço para `noticias.md` (tarefa 4)
- **Teste de equivalência**: o Snapshot da sombra em D é byte-idêntico ao Snapshot que uma Rodada do PRD 4 geraria em D com a mesma Conta
</requirements>

## Subtarefas

- [ ] 2.1 Contas e segmentos com testes
- [ ] 2.2 Integração com o motor em duas fases, com testes
- [ ] 2.3 Troca de Versão com teste
- [ ] 2.4 Snapshots das duas séries + teste de equivalência
- [ ] 2.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Ordem com o motor em duas fases", "Modelos de Dados" (contas) e "Integridade da Avaliação" (Série sombra = backtest).

## Critérios de Sucesso

- Equivalência byte a byte do Snapshot da sombra
- Promoção entre pregões cria um segmento novo no pregão seguinte

## Testes da Tarefa

- [ ] Testes de unidade: contas, segmentos, troca de Versão
- [ ] Testes de integração: dois pregões com as duas Contas avançando; equivalência

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/aovivo/contas.py`, `src/mercado/aovivo/etapas.py`, `src/mercado/backtest/motor.py` (PRD 3)
