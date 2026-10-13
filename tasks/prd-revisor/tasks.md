# Resumo de Tarefas de Implementacao de Revisor e Ciclo de melhoria

## Dependencias

| Tarefa | Depende de | Modo |
|--------|------------|------|
| 1.0 | - | Paralelo (com 2.0 e 3.0) |
| 2.0 | - | Paralelo (com 1.0 e 3.0) |
| 3.0 | - | Paralelo (com 1.0 e 2.0) |
| 4.0 | 2 | Sequencial |
| 5.0 | 3, 4 | Sequencial |
| 6.0 | 1, 5 | Sequencial |
| 7.0 | 6 | Sequencial |

## Tarefas

- [x] 1.0 Seleção estatística de Versões
- [x] 2.0 Raio-X do Treino e amostra estratificada
- [ ] 3.0 Plano de mudanças e aplicação na Versão nova
- [ ] 4.0 Workspace do revisor por lista de permissões e isolamento de Splits
- [ ] 5.0 Prompt e chamada do revisor
- [ ] 6.0 Ciclo de melhoria, Linhagem, relatório, Propostas e Teste periódico
- [ ] 7.0 Execução real do revisor e do Ciclo
