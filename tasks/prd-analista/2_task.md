---
status: completed
title: "Tarefa 2.0: Opções no Snapshot"
type: agent
complexity: medium
dependencies: [1]
---

# Tarefa 2.0: Opções no Snapshot

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Adicionar ao Snapshot as cadeias de opções dos objetos do Universo, filtradas por liquidez e prazo, com resumo de volatilidade, para que o analista proponha calls, puts, travas, vendas cobertas e puts cobertas.

<requirements>
- `snapshot/opcoes.py`: filtro = negócio nos últimos 5 pregões, 2 próximos vencimentos + 1 trimestral, moneyness 80–120%
- Por série: código, tipo, estilo, strike, vencimento, pregões até o vencimento, último preço, negócios, IV, delta, gama, theta, vega (vindos de `opcoes_gregas` do PRD 1 via `BaseEm(D)`)
- Resumo por objeto: IV ATM por vencimento (estrutura a termo), skew 25Δ, IV atual vs histórica (percentil em 252 pregões), dividendos conhecidos até o vencimento
- `opcoes/<objeto>.md` dentro do orçamento de tamanho; menção no `resumo.md` com a IV ATM e o próximo vencimento
- Caso sem opções líquidas para um objeto: arquivo explica "sem séries líquidas" (não omite em silêncio)
</requirements>

## Subtarefas

- [x] 2.1 Filtro com testes (liquidez, prazo, moneyness, objeto sem séries)
- [x] 2.2 IV ATM, skew 25Δ, termo e percentil com testes em cadeia sintética
- [x] 2.3 Renderização e orçamento com testes
- [x] 2.4 Canários estendidos a séries de opções futuras
- [x] 2.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: `snapshot/opcoes.py` em "Visão Geral dos Componentes"; gregas do PRD 1.

## Critérios de Sucesso

- Cadeia sintética gera exatamente as séries esperadas
- Nenhuma série lançada depois de D aparece

## Testes da Tarefa

- [x] Testes de unidade: filtro, métricas de volatilidade, render
- [x] Testes de integração: Snapshot completo com opções na base sintética; canários

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/snapshot/opcoes.py`, `src/mercado/snapshot/gerar.py`
