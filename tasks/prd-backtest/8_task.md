---
status: pending
title: "Tarefa 8.0: Dashboard HTML por Rodada e comparativo"
type: backtest
complexity: medium
dependencies: [6]
---

# Tarefa 8.0: Dashboard HTML por Rodada e comparativo

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Gerar um dashboard HTML interativo autocontido (abre offline) para cada Rodada e um dashboard comparativo entre Rodadas/Versões.

<requirements>
- `relatorio/dashboard.py` (Plotly, `include_plotlyjs=True`):
  - cabeçalho com aviso (simulação, não é recomendação)
  - status `suspeita` em destaque
  - métricas por Split
  - curva de patrimônio vs IBOV e CDI; drawdown; exposição
  - IR e custos por mês
  - tabela de trades filtrável (JS simples embutido, paginada)
- `relatorio/comparativo.py` + `mercado backtest comparar <rodada>…`: métricas lado a lado e curvas sobrepostas
- Nenhuma requisição externa no HTML; tamanho ≤ ~20 MB (curva amostrada no zoom-out se preciso)
</requirements>

## Subtarefas

- [ ] 8.1 Dashboard por Rodada com testes (HTML válido; seções presentes; sem `<script src=http…>`)
- [ ] 8.2 Tabela de trades com filtro e paginação
- [ ] 8.3 Comparativo com testes
- [ ] 8.4 Verificação manual no navegador de uma Rodada real (registrar no MEMORY)
- [ ] 8.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Pontos de Integração" (Plotly) e PRD F9 e Experiência do Usuário.

## Critérios de Sucesso

- Dashboard abre offline com todos os gráficos
- Comparativo de 3 Rodadas legível

## Testes da Tarefa

- [ ] Testes de unidade: geração de cada seção
- [ ] Testes de integração: dashboard e comparativo a partir de Rodadas do brinquedo

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/backtest/relatorio/{dashboard,comparativo}.py`, `src/mercado/cli.py`
