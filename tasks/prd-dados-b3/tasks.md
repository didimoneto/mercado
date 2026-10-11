# Resumo de Tarefas de Implementacao de Dados B3 ponto-no-tempo

## Dependencias

| Tarefa | Depende de | Modo |
|--------|------------|------|
| 1.0 | - | Sequencial |
| 2.0 | 1 | Sequencial |
| 3.0 | 2 | Sequencial |
| 4.0 | 3 | Paralelo (com 5.0) |
| 5.0 | 3 | Paralelo (com 4.0) |
| 6.0 | 3, 4 | Sequencial |
| 7.0 | 4, 5 | Paralelo (com 6.0) |
| 8.0 | 4, 5, 6, 7 | Sequencial |
| 9.0 | 8 | Sequencial |

## Tarefas

- [x] 1.0 Esqueleto do projeto e armazém de brutos
- [x] 2.0 Calendário de pregões e COTAHIST (preços e opções)
- [x] 3.0 Regras de liberação, tabelas Parquet e API BaseEm(D) com teste anti-lookahead
- [x] 4.0 Proventos, preço ajustado sob demanda e índices
- [x] 5.0 Macro: BCB (SGS e Focus), IBGE, Tesouro Direto e ANBIMA
- [x] 6.0 CVM: cadastro, demonstrações com versões originais, Eventos, capital e indicadores
- [x] 7.0 Universo mensal e gregas das opções
- [x] 8.0 Qualidade: checks, relatório, Base apta e conferência com Yahoo
- [ ] 9.0 Atualização incremental, carga real e testes de rede (bloqueada: base real não apta, decisão do usuário em PENDENCIAS #9)
