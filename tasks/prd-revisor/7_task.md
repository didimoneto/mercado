---
status: pending
title: "Tarefa 7.0: Execução real do revisor e do Ciclo"
type: agent
complexity: medium
dependencies: [6]
---

# Tarefa 7.0: Execução real do revisor e do Ciclo

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Rodar o revisor e o Ciclo de verdade a partir da linha de base da v001 (PRD 4), com teto baixo, medir custo e tempo e validar com o usuário antes de deixar o Ciclo rodar com os padrões.

<requirements>
- Pré-requisito: v001 com Rodadas amostradas de Treino e Validação (PRD 4, tarefa 8.0)
- Uma iteração real (teto 1): revisar o diagnóstico e o plano com o usuário
- Ciclo real com teto 2: registrar no `memory/MEMORY.md` custo e tempo por iteração e por Rodada completa
- Mostrar ao usuário a estimativa de custo de um Ciclo com os padrões (teto 5) e obter confirmação antes de executá-lo
- Nenhuma alteração dos limites de `config/limites_revisor.yaml` sem pedido explícito do usuário
</requirements>

## Subtarefas

- [ ] 7.1 Iteração real e revisão com o usuário
- [ ] 7.2 Ciclo com teto 2; métricas de custo e tempo no MEMORY
- [ ] 7.3 Estimativa para o Ciclo padrão e confirmação do usuário
- [ ] 7.4 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Sequenciamento de Desenvolvimento" (item 9) e "Testes de Sanidade".

## Critérios de Sucesso

- Plano real ligado a evidências do Treino e aprovado pelo usuário como razoável
- Custo e tempo medidos e registrados

## Testes da Tarefa

- [ ] Testes de unidade: suíte inteira verde
- [ ] Testes de integração: execução real registrada (`-m llm`)

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `ciclos/`, `versoes/`, `tasks/prd-revisor/memory/MEMORY.md`
