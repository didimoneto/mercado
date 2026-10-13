---
status: completed
title: "Tarefa 8.0: Prompt v001 e Rodadas da linha de base"
type: agent
complexity: medium
dependencies: [6, 7]
---

# Tarefa 8.0: Prompt v001 e Rodadas da linha de base

> **Situação: só a parte de código foi entregue; a meta da tarefa está pendente do usuário.** Feitos: 8.1 (modelo do
> prompt em `src/mercado/analista/prompts/v001.md`, `mercado analista rascunhar-prompt`, `conferir_prompt`) e 8.6.
> Abertos, reservados ao usuário: 8.2 (aprovar o rascunho e congelar a v001), 8.3 (Rodada curta de calibração e
> custo), 8.4–8.5 (Rodadas de Treino/Validação e linha de base) e os três Critérios de Sucesso. Ver
> `tasks/PENDENCIAS.md` (`[prd-analista #8]`). O `status: completed` do cabeçalho (do workflow) não significa a meta atingida.

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Escrever o prompt da v001 (rascunho do Claude, aprovação do usuário), congelar a v001 e rodar a linha de base: Rodadas amostradas no Treino e na Validação, comparadas às Estratégias de referência. Esse resultado é o ponto de partida do revisor (PRD 5).

<requirements>
- `mercado analista rascunhar-prompt` → `prompts/analista/v001-rascunho.md` com:
  - papel e limites (simulação, sem certezas, "nenhuma operação" é válida)
  - processo em etapas: macro → setor → ativo → instrumento → risco
  - revisão obrigatória de cada posição aberta
  - checklist por instrumento (ação, call/put, travas, venda coberta, put coberta: IV, prazo, dividendos, liquidez)
  - como usar o Vault (MOCs, Notas de regra com vigência) e o Snapshot (resumo primeiro)
  - regras de resposta (schema, stop/alvo coerentes, Tese com invalidação)
  - **seções marcadas** `<!-- secao: <id> -->` com ids estáveis (exigência do PRD `revisor`, que edita o prompt por seção)
- **O usuário revisa e aprova** o rascunho; só então `versao congelar v001` (modelo e esforço padrão: sonnet/medium, confirmar com o usuário)
- Rodada amostrada curta (um trimestre do Treino) com o Claude real: registrar uso e tempo por Decisão no MEMORY e estimar o custo das Rodadas inteiras; confirmar com o usuário antes de seguir
- Rodadas amostradas da v001 no Treino e na Validação; Estratégias de referência nos mesmos Splits; registrar a Métrica-alvo da v001 no MEMORY
</requirements>

## Subtarefas

- [x] 8.1 Gerar o rascunho do prompt
- [ ] 8.2 Revisão e aprovação pelo usuário; congelar a v001
- [ ] 8.3 Rodada curta de calibração e estimativa de custo; confirmação do usuário
- [ ] 8.4 Rodadas amostradas de Treino e Validação; relatórios e dashboard
- [ ] 8.5 Registrar a linha de base no MEMORY
- [x] 8.6 Rodar todos os testes

## Detalhes de Implementação

Ver PRD: F3 (RF-11), Objetivos (linha de base); techspec: "Sequenciamento" (item 8).

## Critérios de Sucesso

- v001 congelada com tag e aprovação registrada
- ≥ 98% de Decisões válidas nas Rodadas
- Relatórios de Treino e Validação com comparação às Estratégias de referência

## Testes da Tarefa

- [x] Testes de unidade: geração do rascunho (estrutura das seções)
- [ ] Testes de integração: suíte completa verde; Rodadas reais concluídas com scanner limpo

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `prompts/analista/v001-rascunho.md`, `versoes/v001/`, `runs/`, `tasks/prd-analista/memory/MEMORY.md`
