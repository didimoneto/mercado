# Resumo de Tarefas de Implementacao de Modo ao vivo e Paper trading

## Dependencias

| Tarefa | Depende de | Modo |
|--------|------------|------|
| 1.0 | - | Sequencial |
| 2.0 | 1 | Paralelo (com 4.0) |
| 3.0 | 2 | Paralelo (com 4.0 e 5.0) |
| 4.0 | 1 | Paralelo (com 2.0, 3.0 e 5.0) |
| 5.0 | 2 | Paralelo (com 3.0 e 4.0) |
| 6.0 | 3, 5 | Paralelo (com 7.0) |
| 7.0 | 3, 4 | Paralelo (com 6.0) |
| 8.0 | 6, 7 | Sequencial |

## Tarefas

- [ ] 1.0 Estado por pregão, pregões pendentes e etapas idempotentes
- [ ] 2.0 Contas principal e sombra com o motor em duas fases
- [ ] 3.0 Analista nas duas séries, Diário e registro de operações reais
- [ ] 4.0 Coletor de Notícias
- [ ] 5.0 Preenchimento retroativo da Série sombra
- [ ] 6.0 Relatório do Paper trading e isolamento do Paper
- [ ] 7.0 Commit local, agendador systemd e recuperação de pregões
- [ ] 8.0 Execução real e ativação do job diário
