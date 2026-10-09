---
status: pending
title: "Tarefa 4.0: Workspace do revisor por lista de permissões e isolamento de Splits"
type: agent
complexity: medium
dependencies: [2]
---

# Tarefa 4.0: Workspace do revisor por lista de permissões e isolamento de Splits

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Montar o workspace do revisor copiando apenas o que é permitido (raio-X e amostra do Treino, métricas agregadas da Validação, Linhagem, Versão vigente, Vault atual sem Casos, limites) e provar por teste que nada do Teste nem trade individual da Validação chega a ele.

<requirements>
- `revisor/workspace.py`: `ws/` com exatamente `raiox/`, `amostra/`, `validacao/metricas.json`, `linhagem.md`, `versao/` (prompt, versao.yaml, risco.yaml), `vault/` (materialização atual sem Casos e sem `_evidencia/`), `limites.yaml`, `LEIA-ME.md`
- Montagem por lista de permissões explícita (nunca copiar diretórios inteiros de `runs/`)
- **Teste de isolamento com marcadores**: injetar marcadores únicos em Rodadas de Validação (trades) e Teste (tudo) do brinquedo; montar o workspace; nenhum marcador, id de Rodada de Validação/Teste ou data desses períodos aparece em nenhum arquivo do workspace (exceto o agregado permitido)
- Workspace efêmero (`ciclos/<id>/iter-<n>/ws/`, fora do git)
</requirements>

## Subtarefas

- [ ] 4.1 Montagem com testes do conteúdo exato
- [ ] 4.2 Teste de isolamento com marcadores
- [ ] 4.3 `.gitignore` e limpeza
- [ ] 4.4 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: `revisor/workspace.py` e "Integridade da Avaliação" (isolamento por construção).

## Critérios de Sucesso

- Zero marcadores da Validação (trades) e do Teste no workspace

## Testes da Tarefa

- [ ] Testes de unidade: lista de permissões
- [ ] Testes de integração: isolamento com marcadores

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/revisor/workspace.py`, `tests/integracao/revisor/test_isolamento.py`
