---
status: pending
title: "Tarefa 6.0: Relatório do Paper trading e isolamento do Paper"
type: agent
complexity: medium
dependencies: [3, 5]
---

# Tarefa 6.0: Relatório do Paper trading e isolamento do Paper

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Gerar o relatório do Paper trading (markdown + dashboard do motor), atualizado a cada pregão, e garantir por teste que os resultados do Paper e o Diário nunca chegam ao revisor nem ao analista (ADR 0014).

<requirements>
- `aovivo/relatorio.py` → `aovivo/relatorio.md` + dashboard (PRD 3):
  - métricas por série (principal, sombra) e por segmento de Versão
  - curvas vs IBOV e CDI
  - principal vs sombra (valor das Notícias)
  - Paper vs expectativa da Validação da mesma Versão
  - período retroativo marcado
  - operações reais do usuário (`aovivo/real.jsonl`) vs agente
  - uso diário do plano e falhas do mês
- Link no mapa raiz do Vault para o relatório (arquivo fora do Vault, link relativo)
- **Isolamento**: estender o teste de isolamento do PRD 5 com marcadores em `aovivo/` e em `knowledge/diario/`; nenhum marcador no workspace do revisor nem na cópia do Vault do analista; `aovivo/` fora da lista de permissões do revisor
</requirements>

## Subtarefas

- [ ] 6.1 Métricas por série e segmento com testes
- [ ] 6.2 Comparações (Notícias, Validação, operações reais) com testes
- [ ] 6.3 Relatório markdown + dashboard
- [ ] 6.4 Teste de isolamento estendido
- [ ] 6.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: `aovivo/relatorio.py`, "Integridade da Avaliação" (isolamento do Paper) e PRD F6/F7.

## Critérios de Sucesso

- Relatório correto sobre dados sintéticos com dois segmentos e retroativo
- Zero marcadores do Paper em workspaces de agentes

## Testes da Tarefa

- [ ] Testes de unidade: métricas e comparações
- [ ] Testes de integração: relatório após vários pregões; isolamento

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/aovivo/relatorio.py`, `src/mercado/revisor/workspace.py` (PRD 5), `tests/integracao/revisor/test_isolamento.py`
