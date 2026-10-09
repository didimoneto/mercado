# mercado — agente expert em B3

Sistema pessoal/educacional: base de conhecimento (vault Obsidian em `knowledge/`), dados ponto-no-tempo da B3,
backtest local, agente analista e agente revisor rodando no próprio Claude Code. Nada aqui executa ordens reais
nem constitui recomendação de investimento.

## Fluxo de documentação (obrigatório antes de implementar)
1. `/grill-with-docs` — entrevista que fecha requisitos; atualiza `CONTEXT.md` (glossário) e `docs/adr/` (decisões).
2. `/criar-prd` → `tasks/prd-[slug]/prd.md` (O QUÊ / POR QUÊ) — template `templates/prd-template.md`.
3. `/criar-techspec` → `tasks/prd-[slug]/techspec.md` (COMO) — template `templates/techspec-template.md`.
4. `/criar-tasks` → `tasks/prd-[slug]/tasks.md` + `[num]_task.md` + `memory/MEMORY.md`.
5. `/executar-task <slug> <num>` → implementa com TDD, verification report e review do agente `task-reviewer` (padrão thermo-nuclear).
A ordem dos PRDs está em `tasks/ROADMAP.md`. Plano inicial de referência: `docs/plano-inicial.md`.

## Regras invariáveis
- Toda leitura de dados para uma data D é ponto-no-tempo: nada publicado depois de D.
- Teste (split final) é travado: o revisor nunca vê os resultados dele por trade.
- Use os termos canônicos de `CONTEXT.md`.
