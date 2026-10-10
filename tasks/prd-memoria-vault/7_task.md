---
status: completed
title: "Tarefa 7.0: Núcleo v1 do Vault (~150 notas aprovadas)"
type: knowledge
complexity: high
dependencies: [5, 6]
---

# Tarefa 7.0: Núcleo v1 do Vault (~150 notas aprovadas)

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Usar o fluxo de lotes para construir o núcleo v1: listas de tópicos por área aprovadas pelo usuário, ~12 Lotes de curadoria reais e a avaliação final pelo Banco de perguntas. Ao fim, o Vault tem ~150 notas aprovadas, integridade zerada e ≥ 90% de acerto nas perguntas de referência.

<requirements>
- Para cada uma das 12 áreas, propor ao usuário uma lista de tópicos (8–20) e obter aprovação antes do primeiro lote da área (RF-07). Incluir notas de regra com vigência para tributação e regras da B3 que mudaram entre 2010 e hoje
- Rodar os lotes (~10–20 notas cada), sempre com o usuário revisando e aprovando cada um. Não aprovar nada em nome do usuário
- Casos históricos: só em `casos/` com `data_conhecimento`
- Depois de cada 3 lotes, rodar `mercado vault integridade` e corrigir links/órfãs
- Ao fim: `mercado vault avaliar`; usuário confere a amostra; `mercado vault calibrar`; lotes extras para as áreas com lacunas até atingir a meta ou o usuário decidir parar
- Registrar no `memory/MEMORY.md`: lotes feitos, tempo de revisão por lote, taxa de divergências do verificador, resultado da avaliação e concordância do juiz
</requirements>

## Subtarefas

- [ ] 7.1 Listas de tópicos das 12 áreas aprovadas pelo usuário
- [ ] 7.2 Lotes das áreas núcleo (fundamentalista, técnica, macro, micro, derivativos, risco, b3-regras, tributação)
- [ ] 7.3 Lotes das áreas extras (estratégias com opções, setores, comportamental, acadêmico)
- [ ] 7.4 Casos históricos datados (lote próprio)
- [ ] 7.5 Integridade zerada e MOCs completos
- [ ] 7.6 Avaliação final + calibração do juiz + lotes de lacunas
- [x] 7.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Sequenciamento de Desenvolvimento" (item 7) e PRD: "Objetivos" e "Funcionalidades Principais" (F2, F6, F8).

## Critérios de Sucesso

- ~150 notas aprovadas; cada área com ≥ 8 notas e MOC
- `mercado vault integridade` sem erros
- Banco de perguntas com ≥ 90% de acerto e concordância do juiz ≥ 90% na amostra
- Materializar o Vault em uma D de 2015 não mostra nenhum Caso posterior

## Testes da Tarefa

- [ ] Testes de unidade: suíte existente continua verde após cada lote
- [ ] Testes de integração: integridade sobre o Vault real; materialização em datas de 2012, 2015, 2020 e hoje; avaliação final

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `knowledge/` (todas as áreas), `avaliacao/`
- `tasks/prd-memoria-vault/memory/MEMORY.md`
