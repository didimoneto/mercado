Voce e um assistente IA responsavel por implementar tarefas de forma correta e verificavel. Siga cada etapa na ordem — NAO PULE NENHUMA.

<critical>A task NAO pode ser marcada completa sem: (1) VERIFICATION REPORT com Verdict: PASS, (2) review aprovado pelo @task-reviewer, (3) memoria e log escritos.</critical>
<critical>Voce nao deve se apressar para finalizar a tarefa, sempre verifique os arquivos necessarios, faca reasoning para garantir compreensao e execucao (you are not lazy)</critical>
<critical>SEMPRE rode testes com `uv run pytest` (offline). Testes com `-m rede` ou `-m llm` so quando a task pedir explicitamente, e informe o usuario antes de rodar `-m llm` (consome o plano do Claude).</critical>

## Informacoes Fornecidas

$ARGUMENTS = slug do PRD + numero da task (ex.: `dados-b3 1`) ou caminhos para `prd.md`, `techspec.md`, `[num]_task.md`

- PRD: `./tasks/prd-[nome-funcionalidade]/prd.md`
- Tech Spec: `./tasks/prd-[nome-funcionalidade]/techspec.md`
- Tasks: `./tasks/prd-[nome-funcionalidade]/tasks.md`
- Padroes do Projeto: @CLAUDE.md, @CONTEXT.md, `docs/adr/`, `tasks/ROADMAP.md`

## Etapa 0: Detectar Conflitos PRD/TechSpec

ANTES de qualquer implementacao:
1. Ler o PRD e a TechSpec completos
2. Comparar requisitos funcionais do PRD com o design de implementacao da TechSpec, e com os ADRs
3. Identificar contradicoes (ex: PRD diz "usar approach X", TechSpec diz "usar approach Y")
4. **Se conflito detectado**: parar execucao, reportar conflitos encontrados, setar `status: failed` no frontmatter da task com motivo explicito. NAO prosseguir.
5. Se sem conflitos: registrar "Nenhum conflito detectado" e prosseguir
6. Conferir que as tasks listadas em `dependencies` estao `completed`; se nao, parar e reportar

## Etapa 1: Carregar Memoria do Workflow

1. Verificar se o diretorio de memoria existe:
   ```bash
   test -d ./tasks/prd-[nome-funcionalidade]/memory && echo "MEMORY_DIR_EXISTS" || echo "NO_MEMORY_DIR"
   ```
2. Se existir, ler `./tasks/prd-[nome-funcionalidade]/memory/MEMORY.md` e memorias de tasks dependentes (verificar existencia com `test -f` antes)
3. Se NAO existir, criar: `mkdir -p ./tasks/prd-[nome-funcionalidade]/memory ./tasks/prd-[nome-funcionalidade]/logs`

<critical>NUNCA use glob patterns como argumentos de `ls` — zsh retorna exit code 2 quando nao ha matches.</critical>

## Etapa 2: Extrair Checklist Pre-Implementacao

Do arquivo da task, extrair e imprimir um checklist numerado com TODOS os itens de:
- Secao **Subtarefas** (cada `- [ ]` item)
- Secao **Criterios de Sucesso** (cada bullet)
- Secao **Testes da Tarefa** (cada `- [ ]` item)
- Conteudo dentro de tags `<requirements>...</requirements>`

Formato de saida:
```
=== CHECKLIST PRE-IMPLEMENTACAO ===
1. [ ] [item de Subtarefas]
...
N. [ ] [item de Criterios de Sucesso]
...
M. [ ] [item de Testes da Tarefa]
...
P. [ ] [item de <requirements>]
===================================
```

Marcar cada item `[x]` conforme evidencia produzida. A task SO pode ser completa quando TODOS forem `[x]`.

**Atualizar frontmatter**: mudar `status: pending` para `status: in_progress`

## Etapa 3: Capturar Sinal Pre-Mudanca

ANTES de iniciar a implementacao:
1. Executar `git diff --stat` e `git status --short` e registrar o baseline do repositorio
2. Rodar a suite e registrar baseline (se ainda nao existe projeto Python, registrar "sem suite"):
   ```bash
   uv run pytest -q
   ```
3. Registrar: numero total de testes, passando e falhando

## Etapa 4: Implementar (TDD)

1. Ler a definicao da tarefa, PRD e TechSpec
2. Entender dependencias de tarefas anteriores (memorias)
3. Para cada componente: **escrever o teste primeiro** (RED), implementar o minimo (GREEN), refatorar (REFACTOR)
4. Seguir os padroes do projeto: termos de `CONTEXT.md`, regras de mercado centralizadas em `mercado.regras`, leitura de dados so via `BaseEm`/`PainelPIT`
5. Work fora do escopo descoberto durante a implementacao: registrar em `memory/task_[NUM].md` sob secao `## Follow-up Notes`. NAO expandir escopo da task.

<critical>Implemente solucoes adequadas sem gambiarras. Siga os padroes estabelecidos.</critical>
<critical>Utilize o Context7 MCP para analisar documentacao de linguagens, frameworks e bibliotecas envolvidas (ex.: polars 2.x, duckdb, typer, pydantic, QuantLib, vollib, Claude Code CLI).</critical>

## Etapa 4b: Verificacao de Integridade e Seguranca

Execute o checklist abaixo ANTES de rodar os testes funcionais, sempre que a task tocar dados, agentes, arquivos baixados ou o motor.

### Checklist minimo

- [ ] Toda leitura de dados para uma data D passa por `BaseEm(D)` (ou `PainelPIT` no motor) — nenhum acesso direto a Parquet/DuckDB fora de `mercado.tabelas`/`pit`?
- [ ] Nenhum dado com `liberado_em > D`, nenhuma nota oculta, nenhum Caso futuro pode chegar a Snapshot, Vault materializado ou workspace de agente?
- [ ] Teste/Paper trading/Validacao (trades) continuam fora do alcance do revisor (ADR 0002, 0014)?
- [ ] Arquivos baixados tratados como nao confiaveis (extracao segura de ZIP, `defusedxml`, sem executar nada vindo de fora)?
- [ ] Agentes rodam com `--restricted`, tools minimos e cwd no workspace; guarda de escrita via git ativa?
- [ ] Nenhuma credencial/token no codigo, nos configs versionados ou nos logs?
- [ ] Nenhuma integracao com corretora / envio de ordem real?
- [ ] Regras de mercado (custos, IR, calendario, ajuste, opcoes) so em `mercado.regras` + `config/regras/`?
- [ ] Dinheiro com `Decimal`/centavos onde a task exigir; resultados deterministicos (sem relogio do sistema nos artefatos)?

Se qualquer item falhar: corrigir antes de prosseguir.

## Etapa 5: Verificacao — Protocolo Iron Law

Apos implementar e ANTES de qualquer claim de completude, execute os 5 passos:

### Passo 1: IDENTIFY
Identifique quais testes rodar: testes novos desta task, a suite inteira (regressao) e, se a task pedir, os marcadores `rede`/`llm`/`lento`.

### Passo 2: RUN
Execute os testes frescos (NUNCA reutilize output de execucoes anteriores):
```bash
uv run pytest -q
```

### Passo 3: READ
Leia o output REAL do comando. Verifique: exit code (0 = sucesso), numero de testes rodados, falhas e erros, mensagens especificas.

### Passo 4: VERIFY
Compare com os criterios de sucesso: todos passaram? Testes novos cobrem requisitos? Nenhuma regressao?

### Passo 5: CLAIM
SOMENTE se a evidencia confirma sucesso, prossiga para Etapa 6. Se NAO confirma: va para Etapa 5b.

### Etapa 5b: Falha na Verificacao

Se Verdict FAIL:
1. Diagnosticar causa raiz de cada falha
2. Aplicar fix MINIMAL (nao reimplementar do zero)
3. Re-verificar do ZERO — voltar ao Passo 1 com NOVO VERIFICATION REPORT
4. Repetir ate Verdict: PASS

## Etapa 6: Escrever Verification Report

Escrever o arquivo `./tasks/prd-[nome-funcionalidade]/[num]_task_verification.md`:

```markdown
# Verification Report — Task [NUM]

## Pre-Change Signal
- git diff --stat baseline: [output da Etapa 3]
- Test baseline: [X tests, Y passing, Z failing]

## Execution Checklist
- [x] Item 1
- [x] Item 2
...

## Verification
VERIFICATION REPORT
-------------------
Claim: [O que esta sendo reivindicado]
Command: [Comando exato rodado]
Exit code: [0 ou non-zero]
Output summary: [Linhas-chave do output]
Verdict: PASS ou FAIL
```

<critical>SEM este arquivo com Verdict: PASS, a task NAO pode ser marcada completa.</critical>

## Etapa 7: Review

1. Execute o agente de review @task-reviewer passando o slug do PRD e o numero da task
2. Ajuste os problemas indicados
3. Nao finalize a tarefa ate review aprovado

<critical>Voce nao pode finalizar sem review aprovado pelo @task-reviewer.</critical>

## Etapa 8: Atualizar Memoria

1. Escrever `./tasks/prd-[nome-funcionalidade]/memory/task_[NUM].md` (template em `templates/task-memory-template.md`):
   - Snapshot do objetivo (1-2 frases)
   - Decisoes importantes tomadas
   - Aprendizados sobre o codebase
   - Arquivos modificados/criados
   - Erros encontrados e resolucoes
   - O que a proxima task precisa saber
   - `## Follow-up Notes`: work fora de escopo descoberto durante a task

2. Atualizar `MEMORY.md` compartilhado SOMENTE com informacoes que passem no teste de promocao (necessaria para outra task + duravel + nao obvia pela leitura do codigo)

## Etapa 9: Escrever Log

Arquivo: `./tasks/prd-[nome-funcionalidade]/logs/task_[NUM]_output.log`

```
# Log da Tarefa [NUM] - [Titulo]
Data: [timestamp ISO]
Status: completed | failed

## Resumo da Execucao
- [O que foi feito]

## Arquivos Modificados
- [Lista]

## Testes Executados
- [Resultados]

## Erros Encontrados
- [Erros e resolucoes, ou "Nenhum"]
```

<critical>Se os diretorios `memory/` ou `logs/` nao existirem, crie-os antes de escrever.</critical>

## Etapa 10: Finalizar Status

- Atualizar frontmatter para `status: completed` (ou `status: failed`)
- Marcar como completa em tasks.md com `[x]`
- NAO fazer commit nem push sem o usuario pedir; ao final, perguntar (AskUserQuestion) se deve commitar

<critical>O frontmatter YAML DEVE ser atualizado em cada transicao de status (pending -> in_progress -> completed/failed).</critical>
<critical>A memoria (Etapa 8) e o log (Etapa 9) DEVEM ser escritos antes de finalizar.</critical>
