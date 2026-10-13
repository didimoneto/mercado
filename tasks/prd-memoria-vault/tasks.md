# Resumo de Tarefas de Implementacao de Vault de conhecimento

## Dependencias

| Tarefa | Depende de | Modo |
|--------|------------|------|
| 1.0 | - | Sequencial |
| 2.0 | 1 | Paralelo (com 3.0 e 4.0) |
| 3.0 | 1 | Paralelo (com 2.0 e 4.0) |
| 4.0 | 1 | Paralelo (com 2.0 e 3.0) |
| 5.0 | 2, 4 | Paralelo (com 6.0) |
| 6.0 | 3, 4 | Paralelo (com 5.0) |
| 7.0 | 5, 6 | Sequencial |
| 8.0 | 7 | Sequencial |
| 8.0 | 7 | Sequencial |

## Tarefas

- [x] 1.0 Estrutura do Vault, leitura de notas e schemas de frontmatter
- [x] 2.0 Verificação de integridade do Vault
- [x] 3.0 Visibilidade em D e cópia filtrada do Vault
- [x] 4.0 Executor headless do Claude Code e Claude falso para testes
- [x] 5.0 Lote de curadoria: curador, verificador, relatório e aprovação
- [x] 6.0 Avaliação pelo Banco de perguntas de referência
- [x] 7.0 Núcleo v1 do Vault (~150 notas aprovadas) — código pronto; meta pendente do usuário (Lotes, Banco e avaliação; portão: `uv run pytest -m nucleo`, ver `tasks/PENDENCIAS.md`)
- [ ] 8.0 Foco do Vault — playbooks e experimento de utilidade (aguarda aprovação de `proposta-foco-do-vault.md`)
