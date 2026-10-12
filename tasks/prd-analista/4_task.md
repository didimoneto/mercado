---
status: completed
title: "Tarefa 4.0: Versões, workspace e chamada do analista"
type: agent
complexity: medium
dependencies: [1, 3]
---

# Tarefa 4.0: Versões, workspace e chamada do analista

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Criar a estrutura de Versões (`versoes/vNNN/`), o workspace isolado de cada Decisão (Snapshot + cópia filtrada do Vault) e a chamada do analista via o executor headless do PRD 2, com nova tentativa em caso de erro e pausa quando o plano atingir o limite de uso.

<requirements>
- `analista/versao.py`: `versao.yaml` (id, prompt, modelo, esforço, schema_snapshot, vault_commit, risco, contrato_ordem), `prompt.md`, `risco.yaml` (cópia congelada de `config/backtest.yaml`); `versao nova`, `versao congelar` (integridade do Vault ok → fixa o commit → git commit + tag `analista-vNNN`), `listar`
- `analista/workspace.py`: `ws/` com `snapshot/`, `vault/` (hardlinks do cache de `materializar(D)`) e `LEIA-ME.md`; nada mais
- `analista/chamar.py`: `claude -p --restricted --tools Read,Glob,Grep --model --effort --append-system-prompt-file --output-format json --json-schema` com cwd = `ws/`; timeout de 20 min; validação (tarefa 3); 1 nova tentativa com a lista de erros; depois "sem novas posições"; guarda de escrita (nada alterado fora de `ws/`)
- **Limite de uso**: identificar o sinal com o Claude real (`-m llm`) e registrar no MEMORY; ao detectar → status `pausa` sem gastar a nova tentativa; fallback: 2 falhas iguais seguidas → pausa
- Registro por Decisão: tentativas, uso, notas lidas (autodeclaradas; e via stream-json se viável — verificar formato e registrar no MEMORY)
- `mercado analista decidir --versao vNNN --em D [--rodada id]`
</requirements>

## Subtarefas

- [x] 4.1 Versões com testes (criar, congelar com Vault íntegro, recusar com Vault quebrado)
- [x] 4.2 Workspace com testes (conteúdo exato; hardlinks)
- [x] 4.3 Chamada com o Claude falso: válida, inválida→retry→ok, inválida 2× → sem novas posições, timeout, limite de uso → pausa
- [x] 4.4 `-m llm`: uma Decisão real numa data de 2015 com uma Versão de teste; identificar o sinal de limite e o formato stream-json
- [x] 4.5 Comando `decidir`
- [x] 4.6 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces de Linha de Comando e Agentes" (agente analista), "Pontos de Integração" (Claude Code CLI) e "Modelos de Dados" (Versão).

## Critérios de Sucesso

- Workspace contém só `snapshot/`, `vault/` e `LEIA-ME.md`
- Todos os caminhos de falha terminam em estado registrado, sem exceção não tratada
- Uma Decisão real válida com scanner limpo

## Testes da Tarefa

- [x] Testes de unidade: versões, workspace, chamada (Claude falso)
- [x] Testes de integração: `decidir` de ponta a ponta com o Claude falso; `-m llm` com o real

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/analista/{versao,workspace,chamar}.py`, `versoes/`, `src/mercado/llm/claude.py` (PRD 2)
