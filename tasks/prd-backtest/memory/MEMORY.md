# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída (2026-10-11): `regras/{custos,tributacao,vigencia}.py`, `config/regras/{custos,tributacao}.yaml`, vencimento/exercício por época em `regras/opcoes.py`.

## Decisoes Compartilhadas
- Dinheiro das regras em `Decimal`; números dos YAML de regras como texto (float recusado). `custo(...)` arredonda ao centavo (ROUND_HALF_UP) por operação.
- Consultas de `regras.tributacao` devolvem **fração** (0,15), não %. Tabelas carregadas uma vez (`tabela_*_padrao`, `functools.cache`); testes passam `tabela=` explícita.
- Toda tabela com vigência cobre 2010-01-01 em diante e termina aberta (`regras.vigencia`); nada de relógio do sistema.
- Exercício no vencimento: ≥ R$ 0,01 ITM nas duas épocas; `DecisaoExercicio.automatico=False` antes de mai/2021 (modelado, marcar nos eventos).

## Aprendizados Compartilhados

## Riscos Abertos
- Emolumentos antes de 2025-08-01 têm confiança "?" (inclui 2010–2011 repetindo 2012 e leilão = comum até 2013-12-01); pendência do usuário registrada.

## Handoffs
