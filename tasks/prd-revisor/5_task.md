---
status: pending
title: "Tarefa 5.0: Prompt e chamada do revisor"
type: agent
complexity: medium
dependencies: [3, 4]
---

# Tarefa 5.0: Prompt e chamada do revisor

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Escrever o prompt de sistema do revisor e implementar a chamada headless (Opus, esforço alto) que produz um Plano de mudanças válido a partir do workspace.

<requirements>
- `prompts/revisor/revisor.md`:
  - papel: diagnosticar o Treino e propor poucas mudanças com hipótese
  - categorias de erro (PRD RF-02)
  - como ler o raio-X e a amostra
  - regras das mudanças (≤ 3; ligadas a evidências; "nenhuma mudança" válida; consultar a Linhagem e não repetir hipóteses refutadas)
  - formato das Lições (atemporais, sem tickers nem datas, acionáveis, linkando conceitos)
  - limites inegociáveis; quando abrir Proposta vs mudar direto; quando registrar Pedido de curadoria
- Chamada via `ExecutorClaude` (PRD 2): `--restricted --tools Read,Glob,Grep --model opus --effort high --json-schema schemas/plano_mudancas.v1.json`, cwd = `ws/`; timeout de 40 min; 1 nova tentativa com erros de validação; limite de uso → `pausado`; guarda de escrita
- Uso registrado em `iter-<n>/uso.json`; `plano.md` legível gerado do JSON
</requirements>

## Subtarefas

- [ ] 5.1 Prompt do revisor
- [ ] 5.2 Chamada com o Claude falso: válido, inválido→retry, inválido 2× → iteração sem mudanças registrada, limite de uso → pausa
- [ ] 5.3 `plano.md` com teste de conteúdo
- [ ] 5.4 `-m llm`: uma chamada real sobre a Rodada de Treino da v001 (PRD 4); plano válido; evidências reais; Lições passam na integridade
- [ ] 5.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces de Linha de Comando e Agentes" (agente revisor) e "Riscos Conhecidos".

## Critérios de Sucesso

- Todos os caminhos de falha terminam em estado registrado
- Plano real válido na primeira ou na segunda tentativa

## Testes da Tarefa

- [ ] Testes de unidade: montagem da chamada, tratamento de erros
- [ ] Testes de integração: workspace → chamada (falso) → plano validado; `-m llm` com o real

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `prompts/revisor/revisor.md`, `src/mercado/revisor/ciclo.py` (chamada), `src/mercado/llm/claude.py`
