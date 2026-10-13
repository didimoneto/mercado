# Resumo de Tarefas de Implementacao de Agente analista e Rodadas

## Dependencias

| Tarefa | Depende de | Modo |
|--------|------------|------|
| 1.0 | - | Paralelo (com 3.0) |
| 2.0 | 1 | Paralelo (com 3.0) |
| 3.0 | - | Paralelo (com 1.0 e 2.0) |
| 4.0 | 1, 3 | Sequencial |
| 5.0 | 2, 4 | Sequencial |
| 6.0 | 5 | Paralelo (com 7.0) |
| 7.0 | 5 | Paralelo (com 6.0) |
| 8.0 | 6, 7 | Sequencial |

## Tarefas

- [x] 1.0 Snapshot nomeado com indicadores técnicos, scanner de vazamento e canários
- [x] 2.0 Opções no Snapshot
- [x] 3.0 Decisão: schema, validação, conversão em Ordens e markdown
- [x] 4.0 Versões, workspace e chamada do analista
- [x] 5.0 Orquestrador da Rodada amostrada com retomada
- [x] 6.0 Modo anonimizado, pares completos e indicador de contaminação
- [x] 7.0 Relatório da Rodada, exportação ao revisor e reuso de Decisões
- [x] 8.0 Prompt v001 e Rodadas da linha de base — código pronto; meta pendente do usuário (aprovar e congelar a v001, Rodadas de calibração, Treino e Validação; ver `tasks/PENDENCIAS.md` `[prd-analista #8]`)
