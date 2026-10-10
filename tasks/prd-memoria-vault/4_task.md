---
status: completed
title: "Tarefa 4.0: Executor headless do Claude Code e Claude falso para testes"
type: agent
complexity: medium
dependencies: [1]
---

# Tarefa 4.0: Executor headless do Claude Code e Claude falso para testes

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Criar o executor que chama `claude -p` de forma controlada (compartilhado com os PRDs 4 e 5) e um binário falso que permite testar todos os fluxos sem gastar o plano. Validar com o Claude real como `--restricted`, `--tools` e `--add-dir` se comportam juntos.

<requirements>
- `mercado/llm/claude.py`: `ExecutorClaude.rodar(prompt, sistema, cwd, tools, add_dirs, schema, restricted, timeout_s)` monta `claude -p [--restricted] --tools ... --append-system-prompt-file ... --output-format json [--json-schema ...] [--add-dir ...]`, executa com `cwd`, aplica timeout (padrão 30 min), faz 1 retry em erro de processo ou JSON inválido e devolve `RespostaClaude(resultado, json, uso, duracao, log_path)`
- Binário configurável por `MERCADO_CLAUDE_BIN`
- Log de stdout/stderr por chamada e linha de uso em um `.jsonl` indicado pelo chamador
- `tests/fakes/claude_fake.py`: lê os argumentos e o prompt, escreve arquivos e/ou devolve JSON a partir de roteiros de teste (inclusive cenários de erro: JSON inválido, timeout, escrita fora do cwd)
- Teste `-m llm` que confirma com o Claude real: (a) `--tools WebFetch` funciona sob `--restricted`; (b) arquivo em `--add-dir` pode ser lido; (c) escrita fora do cwd é bloqueada ou detectável. Registrar o resultado no `memory/MEMORY.md`; se algo divergir da techspec, aplicar o fallback descrito em "Riscos Conhecidos"
</requirements>

## Subtarefas

- [x] 4.1 Testes da montagem da linha de comando e implementação
- [x] 4.2 Timeout, retry e parse do JSON com o binário falso
- [x] 4.3 Logs e registro de uso
- [x] 4.4 Binário falso com roteiros
- [x] 4.5 Teste `-m llm` de comportamento do `--restricted` e registro no MEMORY
- [x] 4.6 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces Principais" (`ExecutorClaude`), "Pontos de Integração" (Claude Code CLI) e "Riscos Conhecidos".

## Critérios de Sucesso

- Todas as chamadas dos testes offline usam o binário falso
- JSON inválido gera 1 retry e depois falha registrada, sem exceção não tratada
- Comportamento real do `--restricted` documentado no MEMORY

## Testes da Tarefa

- [x] Testes de unidade: linha de comando, timeout, retry, parse, logs
- [x] Testes de integração: executor + binário falso escrevendo arquivos no cwd; `-m llm` com o Claude real

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/llm/claude.py`, `tests/fakes/claude_fake.py`
- `tests/unit/llm/`, `tests/llm/`
