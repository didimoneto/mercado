# Resumo de Tarefas de Implementacao de Motor de backtest

## Dependencias

| Tarefa | Depende de | Modo |
|--------|------------|------|
| 1.0 | - | Sequencial |
| 2.0 | 1 | Sequencial |
| 3.0 | 2 | Sequencial |
| 4.0 | 3 | Paralelo (com 5.0) |
| 5.0 | 3 | Paralelo (com 4.0) |
| 6.0 | 4, 5 | Sequencial |
| 7.0 | 6 | Paralelo (com 8.0 e 9.0) |
| 8.0 | 6 | Paralelo (com 7.0 e 9.0) |
| 9.0 | 6 | Paralelo (com 7.0 e 8.0) |

## Tarefas

- [x] 1.0 Regras de custos e tributação com vigência
- [x] 2.0 Motor mínimo: PainelPIT, Conta, Ordens, risco, execução de ações e benchmarks
- [x] 3.0 Gatilhos, eventos corporativos, proventos e deslistagem
- [ ] 4.0 IR mensal completo
- [ ] 5.0 Opções: compra, marcação por modelo, exercício, estruturas e exercício antecipado
- [ ] 6.0 Métricas por Split, persistência e visão do revisor
- [ ] 7.0 Estratégias de referência e sanidade do motor
- [ ] 8.0 Dashboard HTML por Rodada e comparativo
- [ ] 9.0 Avanço pregão a pregão para o Paper trading
