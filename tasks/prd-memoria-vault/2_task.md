---
status: completed
title: "Tarefa 2.0: Verificação de integridade do Vault"
type: knowledge
complexity: medium
dependencies: [1]
---

# Tarefa 2.0: Verificação de integridade do Vault

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Implementar os checks automáticos que garantem a qualidade estrutural e temporal do Vault (RF-20, RF-21) e o comando `mercado vault integridade`. Esta verificação vai bloquear a aprovação de lotes e o congelamento de Versões.

<requirements>
- `mercado/vault/integridade.py`: cada check devolve `Problema(severidade, nota, descricao, trecho)` (mesma estrutura de `prd-dados-b3`; criar aqui se ainda não existir, num módulo compartilhado)
- Checks: links quebrados; frontmatter ausente ou inválido; notas órfãs (sem link de entrada, exceto mapas); nomes duplicados; notas sem fonte (exceto moc, diario, licao); aprovada linkando nota não aprovada; caso sem `data_conhecimento`
- Checks temporais: notas de conceito, setor **e lição** (regra exigida pelo PRD `revisor`) sem anos (`\b(19|20)\d{2}\b`) nem tickers (`\b[A-Z]{4}(3|4|5|6|11)\b`); notas de regra sem tickers (anos permitidos); ignorar blocos de código e frontmatter; exceções em `knowledge/_config/permitidos.yaml`
- Relatório no terminal (e opcionalmente em markdown) com o trecho exato de cada problema
- `mercado vault integridade [--incluir-staging]`: código 0 sem erros, 1 com erros
</requirements>

## Subtarefas

- [x] 2.1 Estrutura `Problema` compartilhada
- [x] 2.2 Um teste por check com Vault mínimo defeituoso e limpo; implementação de cada check
- [x] 2.3 Lista de permitidos com testes (exceção respeitada; fora da lista continua erro)
- [x] 2.4 Comando CLI e relatório com testes
- [x] 2.5 Teste de integração: Vault real da tarefa 1 passa sem erros
- [x] 2.6 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Integridade da Avaliação" (detecção de datas e tickers) e "Interfaces de Linha de Comando".

## Critérios de Sucesso

- Cada problema do RF-20 é detectado com o trecho correto
- Nota de conceito com "em 2015" é erro; nota de regra com "Lei 11.033/2004" não é
- Vault real limpo retorna código 0

## Testes da Tarefa

- [x] Testes de unidade: cada check e a lista de permitidos
- [x] Testes de integração: comando `mercado vault integridade` sobre fixture defeituosa e sobre o Vault real

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/vault/integridade.py`, `knowledge/_config/permitidos.yaml`, `src/mercado/cli.py`
- `tests/unit/vault/test_integridade.py`, `tests/fixtures/vault/`
