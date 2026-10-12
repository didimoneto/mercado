---
status: completed
title: "Tarefa 6.0: Modo anonimizado, pares completos e indicador de contaminação"
type: agent
complexity: high
dependencies: [5]
---

# Tarefa 6.0: Modo anonimizado, pares completos e indicador de contaminação

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Implementar o Modo anonimizado do Snapshot e do Vault, a tradução reversa das Decisões e as Rodadas completas em par (nomeada + anonimizada) que medem o quanto o desempenho pode vir de o modelo "lembrar" a história.

<requirements>
- `snapshot/anonimizar.py` (semente por Rodada):
  - ticker → `A01…`, objeto → `O01…`; nomes de empresa removidos
  - datas → `P-n`/`P+n` (pregões em relação a D); vencimentos em pregões
  - preços base 100 por arquivo; strikes em % de moneyness
  - valores absolutos de fundamentos → razões + faixa de porte (micro/pequena/média/grande); setor mantido; macro mantido
- Cópia do Vault sem Casos (política de visibilidade do PRD 2)
- Scanner estendido: nenhuma data absoluta; nenhum ticker ou nome real (tabela `empresas`, palavra inteira)
- `conversao` desfaz o mapeamento antes de gerar Ordens
- `--tipo completa` sem `--anonimizado` agenda as duas Rodadas com as mesmas datas; relatório do par: Δ Métrica-alvo e Δ taxa de acerto das Teses
</requirements>

## Subtarefas

- [x] 6.1 Anonimizador com testes (estabilidade, ida e volta, faixas de porte)
- [x] 6.2 Scanner do anonimizado com testes
- [x] 6.3 Vault sem Casos no anonimizado, com teste
- [x] 6.4 Par completo com o Claude falso e relatório de contaminação
- [x] 6.5 Teste de propriedade: Snapshot anonimizado de D aleatório não contém nenhum ticker, nome ou data real
- [x] 6.6 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: `snapshot/anonimizar.py`, "Integridade da Avaliação" (scanner, contaminação) e PRD F2.

## Critérios de Sucesso

- Zero tickers, nomes e datas reais nos Snapshots anonimizados
- Ordens geradas a partir da Decisão anonimizada apontam para os ativos reais corretos

## Testes da Tarefa

- [x] Testes de unidade: anonimizador, scanner
- [x] Testes de integração: par completo com o Claude falso; propriedade

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/snapshot/{anonimizar,vazamento}.py`, `src/mercado/analista/conversao.py`, `src/mercado/rodada/orquestrador.py`
