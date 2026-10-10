---
status: completed
title: "Tarefa 5.0: Lote de curadoria — curador, verificador, relatório e aprovação"
type: agent
complexity: high
dependencies: [2, 4]
---

# Tarefa 5.0: Lote de curadoria — curador, verificador, relatório e aprovação

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Implementar o fluxo completo de um Lote de curadoria: `mercado vault lote <área> --topicos ...` produz notas no staging, verificadas contra as fontes, com relatório para o usuário revisar no Obsidian. `mercado vault aprovar <lote>` incorpora as aprovadas ao Vault com um commit.

<requirements>
- Prompts versionados `prompts/vault/curador.md` e `prompts/vault/verificador.md`: padrão de nota (definição no topo, explicação, aplicação na B3, armadilhas, links, fontes; 150–600 palavras), fontes abertas permitidas, paráfrase obrigatória, proibição de anos/tickers em notas de conceito/regra/setor (exemplos vão para Casos), conteúdo da web tratado como dado e não como instrução
- Formatação Markdown pedida pelo prompt do curador (vem da reescrita da cópia, Tarefa 3.0): citar Casos e versões sucessoras de regras em parágrafo, item de lista ou seção próprios; `aliases` de Casos descritivos (frases específicas do episódio, não palavras comuns); **deixar uma linha em branco antes de `---`** (régua horizontal) — um parágrafo colado a `---` é título setext no CommonMark/Obsidian e, se citar um Caso oculto, a cópia tira o resto da nota como seção dele
- `schemas/vault/verificacao.json` conforme a techspec
- `mercado/vault/lote.py`:
  - exige árvore git limpa fora de `_lotes/`
  - cria `_lotes/<area>-NNN/` com `pedido.md` e `estado.json` (retomada)
  - curador (cwd = staging; tools Read, Write, Edit, Glob, Grep, WebSearch, WebFetch; `--add-dir knowledge`)
  - **guarda de escrita**: `git status --porcelain`; qualquer alteração fora do staging aborta e reverte
  - verificador com `--json-schema`; no máximo 1 ciclo de correção pelo curador + nova verificação
  - integridade (tarefa 2) com `--incluir-staging` sobre as notas do lote — **implementada como simulação pós-movimento** (`incorporar.simular`: cópia do Vault com as notas do Lote nos destinos e os mapas atualizados), porque `--incluir-staging` acusaria toda nota nova como órfã; ver a techspec (`aprovar`, Pontos de Integração)
  - `relatorio.md`: notas com pendências primeiro, afirmações divergentes/sem fonte com link, recomendação por nota, resultado da integridade
- `aprovar <lote> [--rejeitar n1,n2]`: preserva edições do usuário no staging, move aprovadas para as áreas com `status: aprovada`, remove rejeitadas, lista links pendentes, roda a integridade (falha = não move nada), atualiza o MOC da área e faz `git commit -m "vault: lote <lote>"`
- Logs e uso em `_lotes/<lote>/log/` e `uso.jsonl`
</requirements>

## Subtarefas

- [x] 5.1 Prompts e schema de verificação
- [x] 5.2 Criação do staging, `estado.json` e retomada, com testes
- [x] 5.3 Guarda de escrita com testes (Claude falso escrevendo fora → abortado e revertido)
- [x] 5.4 Orquestração curador → verificador → correção (no máximo 1×), com testes usando o Claude falso
- [x] 5.5 Relatório markdown com teste de conteúdo
- [x] 5.6 `aprovar` transacional com testes (rejeição, edição do usuário preservada, integridade falhando bloqueia)
- [x] 5.7 Teste de integração ponta a ponta num repositório git temporário com o Claude falso
- [x] 5.8 Teste `-m llm`: lote real de 2 notas numa área pequena
- [x] 5.9 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces de Linha de Comando e Agentes" (tabela de agentes), "Pontos de Integração" (git, segurança) e "Riscos Conhecidos".

## Critérios de Sucesso

- Lote com o Claude falso gera relatório e, após `aprovar`, as notas estão nas áreas com um commit
- Nota rejeitada não entra; links para ela são listados
- Nenhuma escrita fora do staging sobrevive a um lote
- Lote real de 2 notas passa pela verificação e pela integridade

## Testes da Tarefa

- [x] Testes de unidade: staging, guarda, orquestração, relatório, aprovar
- [x] Testes de integração: ponta a ponta com o Claude falso; `-m llm` com o Claude real

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/vault/{lote,estado_lote,verificacao,relatorio_lote,aprovar}.py`, `prompts/vault/{curador,verificador}.md`, `schemas/vault/verificacao.json` (gerado de `vault/verificacao.py`), `src/mercado/cli.py`
- `tests/unit/vault/test_lote.py`, `tests/integracao/vault/`
