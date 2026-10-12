---
status: completed
title: "Tarefa 3.0: Decisão — schema, validação, conversão em Ordens e markdown"
type: agent
complexity: medium
dependencies: []
---

# Tarefa 3.0: Decisão — schema, validação, conversão em Ordens e markdown

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Definir a Decisão (o que o analista responde), validá-la em duas camadas (schema e regras), convertê-la em Ordens v1 do motor e renderizá-la em markdown legível. Não depende do LLM.

<requirements>
- `schemas/decisao.v1.json` + modelos pydantic (`Decisao`, `RevisaoPosicao`, `OperacaoNova`) conforme a techspec
- Validação semântica (`analista/decisao.py`), com mensagens de erro claras para devolver ao analista:
  - toda posição aberta tem exatamente uma revisão
  - no máximo 3 novas
  - stop e alvo do lado certo para a direção e a referência (objeto/prêmio)
  - ativo e séries no Universo em D
  - instrumento permitido
  - séries coerentes com o instrumento (ex.: trava com duas pernas do mesmo objeto e vencimento)
  - convicção 1–5 e prazo > 0
- `analista/conversao.py`: manter → nada; ajustar → Ordem `ajustar`; fechar → Ordem `fechar`; nova → Ordem `abrir`; Tese e `id_tese` propagados; hook para desfazer o anonimizado (tarefa 6)
- `analista/render.py`: `decisao.md` com aviso de simulação, cenário, revisão por posição, novas operações com Tese e invalidação, notas do Vault citadas
</requirements>

## Subtarefas

- [x] 3.1 Schema e modelos com testes (válidos e inválidos)
- [x] 3.2 Validação semântica: um teste por regra
- [x] 3.3 Conversão em Ordens com testes por tipo, validadas contra `schemas/ordem.v1.json` (PRD 3)
- [x] 3.4 Render com teste de conteúdo
- [x] 3.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces Principais" (Decisao) e "Decisões Principais" (validação em duas camadas).

## Critérios de Sucesso

- Cada violação gera mensagem específica
- Toda Decisão válida gera Ordens aceitas pelo validador do motor

## Testes da Tarefa

- [x] Testes de unidade: schema, regras, conversão, render
- [x] Testes de integração: Decisão → Ordens → motor no mercado de brinquedo (quando o PRD 3 estiver disponível)

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `schemas/decisao.v1.json`, `src/mercado/analista/{decisao,conversao,render}.py`
