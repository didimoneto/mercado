---
status: completed
title: "Tarefa 6.0: Avaliação pelo Banco de perguntas de referência"
type: agent
complexity: medium
dependencies: [3, 4]
---

# Tarefa 6.0: Avaliação pelo Banco de perguntas de referência

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Criar o Banco de perguntas de referência (≥ 60 perguntas aprovadas pelo usuário) e a avaliação que mede se o Vault responde o que o analista precisa saber: um respondedor lê só a cópia filtrada do Vault, um juiz sem ferramentas compara com a resposta esperada, e o usuário confere uma amostra para calibrar o juiz.

<requirements>
- `avaliacao/perguntas.yaml` (**fora** de `knowledge/`): `{id, area, pergunta, resposta_esperada, aprovada_por_usuario}`; ≥ 5 perguntas por área (12 áreas); perguntas conceituais, sem tickers nem anos (validar com a mesma regex da tarefa 2)
- O rascunho das perguntas pode ser gerado com ajuda do Claude, mas **cada pergunta precisa ser aprovada pelo usuário** antes de contar
- Prompts `prompts/vault/respondedor.md` (responder só com base no Vault; dizer "não encontrado no Vault" quando for o caso; citar notas usadas) e `prompts/vault/juiz.md`; schemas `resposta.json` e `julgamento.json`
- `mercado/vault/avaliacao.py`:
  - materializa o Vault de hoje (tarefa 3)
  - respondedor: cwd = cópia; tools Read, Glob, Grep; `--restricted`
  - juiz: cwd vazio; sem tools
  - resultado por área (cobertura = nota relevante encontrada; acerto) em `avaliacao/resultados/<data>.{json,md}`, com lacunas sugeridas para próximos lotes
  - amostra de 10% em `avaliacao/amostra-<data>.md` para o usuário marcar (correta / incorreta)
- `mercado vault avaliar [--amostra 0.1]` e `mercado vault calibrar <amostra.md>` (concordância usuário × juiz)
</requirements>

## Subtarefas

- [x] 6.1 Formato do banco e validação (regex, aprovação), com testes
- [x] 6.2 Prompts e schemas do respondedor e do juiz
- [x] 6.3 Avaliação com o Claude falso: resultados por área, lacunas, amostra, com testes
- [x] 6.4 Calibração com testes
- [ ] 6.5 Rascunho das perguntas por área e aprovação pelo usuário (≥ 60) — rascunho de 72 pronto; aprovação pendente do usuário (PENDENCIAS)
- [x] 6.6 Teste `-m llm`: respondedor numa cópia materializada não cita um Caso oculto
- [x] 6.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Modelos de Dados" (banco de perguntas), "Interfaces de Linha de Comando e Agentes" (respondedor, juiz) e "Integridade da Avaliação".

## Critérios de Sucesso

- ≥ 60 perguntas aprovadas cobrindo as 12 áreas
- Avaliação com o Claude falso gera relatório por área e amostra
- Respondedor não tem acesso ao banco de perguntas nem ao Vault não filtrado

## Testes da Tarefa

- [x] Testes de unidade: validação do banco, agregação dos resultados, calibração
- [x] Testes de integração: avaliação ponta a ponta com o Claude falso; `-m llm` com Caso oculto

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `avaliacao/perguntas.yaml`, `src/mercado/vault/avaliacao.py`, `prompts/vault/{respondedor,juiz}.md`, `schemas/vault/{resposta,julgamento}.json`
- `src/mercado/vault/{banco,esquema_json}.py`, `tests/unit/vault/test_vault_{avaliacao,banco}.py`, `tests/integracao/vault/test_vault_avaliacao_e2e.py`, `tests/llm/test_llm_vault_avaliacao.py`
