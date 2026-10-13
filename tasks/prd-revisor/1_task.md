---
status: completed
title: "Tarefa 1.0: Seleção estatística de Versões"
type: agent
complexity: medium
dependencies: []
---

# Tarefa 1.0: Seleção estatística de Versões

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Implementar, como módulo puro e testável, todas as regras numéricas que decidem automaticamente sobre Versões: critério de candidata, critério de Promoção, Sharpe deflacionado, bootstrap pareado, contador de tentativas na Validação e regra de alerta do Teste.

<requirements>
- `revisor/selecao.py` sem I/O de LLM:
  - `criterio_candidata`: ΔSharpe sobre CDI ≥ 0,10 e DD ≤ 20% na Validação amostrada
  - `criterio_promocao`: o mesmo na Rodada completa nomeada; o par anonimizado entra só como informação de contaminação
  - `sharpe_deflacionado` (Bailey & López de Prado), validado contra exemplo publicado
  - `bootstrap_pareado` dos retornos diários (mesmas datas), IC de 90% do ΔSharpe, semente fixa
  - `validacao/contador.json` por `(validacao, carga_id)`; alerta > 30
  - `alerta_teste`: Sharpe_teste < 0,5 × Sharpe_validação ou DD > 20%
- Parâmetros (0,10; 20%; 30; 0,5; 5 Promoções) em `config/ciclo.yaml`
</requirements>

## Subtarefas

- [x] 1.1 Critérios com testes de fronteira (+0,09/+0,10; DD 20,0%/20,1%)
- [x] 1.2 Sharpe deflacionado com teste contra exemplo publicado
- [x] 1.3 Bootstrap pareado com testes (semente, sinal do IC em casos claros)
- [x] 1.4 Contador e alerta do Teste com testes
- [x] 1.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces Principais" (funções de seleção) e "Integridade da Avaliação" (Seleção, Contador, Teste).

## Critérios de Sucesso

- Todos os casos de fronteira corretos
- Sharpe deflacionado reproduz o exemplo de referência

## Testes da Tarefa

- [x] Testes de unidade: todas as funções
- [x] Testes de integração: aplicar critérios a métricas de Rodadas gravadas do brinquedo

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/revisor/selecao.py`, `config/ciclo.yaml`, `tests/unit/revisor/test_selecao.py`
