---
status: completed
title: "Tarefa 7.0: Relatório da Rodada, exportação ao revisor e reuso de Decisões"
type: agent
complexity: medium
dependencies: [5]
---

# Tarefa 7.0: Relatório da Rodada, exportação ao revisor e reuso de Decisões

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Fechar a Rodada com um relatório legível, exportar ao revisor só o que cada Split permite e permitir refazer o backtest a partir das Decisões gravadas, sem chamar o LLM.

<requirements>
- `rodada/relatorio.py` → `relatorio.md`:
  - Métrica-alvo e métricas do motor
  - comparação com as Estratégias de referência no mesmo Split
  - taxa de validade (válidas na 1ª, na 2ª, sem novas posições)
  - uso e tempo
  - métricas por convicção
  - top erros de validação
  - contaminação (se par completo)
- Estender `backtest/relatorio/revisor.py`: no Treino, incluir `decisao.json`, `decisao.md`, notas lidas e referência ao Snapshot; na Validação, só agregados; no Teste, nada
- `mercado rodada rodar --reusar-decisoes <id>`: reexecuta o motor com as Decisões gravadas (mesmas Ordens) e produz backtest idêntico
</requirements>

## Subtarefas

- [ ] 7.1 Relatório com teste de conteúdo
- [ ] 7.2 Exportação ao revisor com testes de visibilidade por Split
- [ ] 7.3 `--reusar-decisoes` com teste de igualdade byte a byte do backtest
- [ ] 7.4 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Monitoramento e Observabilidade", "Integridade da Avaliação" (reprodutibilidade, Splits).

## Critérios de Sucesso

- Exportação da Validação sem nenhuma Decisão individual
- Reuso reproduz exatamente o backtest original

## Testes da Tarefa

- [ ] Testes de unidade: relatório, visibilidade
- [ ] Testes de integração: Rodada → relatório → exportação → reuso

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/rodada/relatorio.py`, `src/mercado/backtest/relatorio/revisor.py`, `src/mercado/cli.py`
