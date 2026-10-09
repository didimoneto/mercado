---
status: pending
title: "Tarefa 8.0: Execução real e ativação do job diário"
type: chore
complexity: medium
dependencies: [6, 7]
---

# Tarefa 8.0: Execução real e ativação do job diário

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Colocar o modo ao vivo em produção na máquina do usuário: rodar o retroativo real da Série sombra, processar um pregão real manualmente e revisá-lo com o usuário, e então ligar o timer.

<requirements>
- Pré-requisitos: base real apta (PRD 1), Vault com núcleo v1 (PRD 2), Versão vigente (v001 ou promovida)
- Estimar e informar ao usuário o uso do plano do retroativo (~70 pregões × 1 Decisão) e do job diário (~3 chamadas/pregão); obter confirmação
- `mercado aovivo retroativo` real; registrar resultado e custo no MEMORY
- `mercado aovivo rodar --ate <último pregão>` real; o usuário revisa o Diário e as Notícias
- `mercado aovivo agendar ligar` (com confirmação do usuário); conferir o primeiro disparo no journal e o Diário do dia seguinte
- Registrar no MEMORY: horários reais de publicação da B3 observados, tempo do job, falhas, e se a restrição de domínio da CLI funcionou
</requirements>

## Subtarefas

- [ ] 8.1 Estimativa de uso e confirmação do usuário
- [ ] 8.2 Retroativo real
- [ ] 8.3 Pregão manual real e revisão com o usuário
- [ ] 8.4 Ligar o timer e acompanhar o primeiro disparo automático
- [ ] 8.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Sequenciamento de Desenvolvimento" (item 8) e "Testes de Sanidade".

## Critérios de Sucesso

- Série sombra preenchida desde 01/07/2026
- Primeiro Diário automático gerado sem intervenção

## Testes da Tarefa

- [ ] Testes de unidade: suíte inteira verde
- [ ] Testes de integração: `-m llm` do coletor e de um pregão real; primeiro disparo do timer conferido

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `aovivo/`, `knowledge/diario/`, `tasks/prd-modo-ao-vivo/memory/MEMORY.md`
