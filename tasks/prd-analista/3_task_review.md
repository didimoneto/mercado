# Review: Task 3 - Decisão — schema, validação, conversão em Ordens e markdown (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-12
**Task file**: 3_task.md
**Status**: APPROVED

## Resumo

A rodada 4 confere as correções dos 3 menores da rodada 3. Os três foram resolvidos:

- **m1 (fonte única do quadro das Regras)**: `snapshot/conta.py` ganhou `_numeros_das_regras(patrimonio, exposicao,
  investido, cfg) -> _NumerosDasRegras`, um TypedDict com os 9 campos de `RiscoView` que vêm das Regras.
  `conta_view` monta `RiscoView(..., **_numeros_das_regras(...))`, e o mypy confere esse `**` contra os campos.
  `RiscoView.das_regras` compara campo a campo com a mesma função. Para acrescentar um campo das Regras, basta
  mexer num lugar só, e a guarda acompanha. O teste novo `test_das_regras_confere_cada_campo_que_vem_das_regras`
  adultera cada campo derivado e confirma que a conferência falha.
- **m2 (memória)**: a seção "Arquivos e Superficies Afetadas" de `memory/task_3.md` passou a listar `regras.py` e os
  3 arquivos existentes modificados, cada um com o que mudou.
- **m3 (`_Carteira.acoes`)**: o campo saiu. `_regras_nova_acao` e `_regra_venda_coberta` agora usam
  `ctx.conta.acao(op.ativo)`, e `_Carteira` ficou só com `fechando` e `repetidas`.

Não encontrei nenhum problema crítico nem maior. Sobram duas observações cosméticas, que não bloqueiam. A Approval
Bar thermo-nuclear está atendida.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/analista/decisao.py` (191, novo) | ✅ | — |
| `src/mercado/analista/regras.py` (485, novo) | ✅ | n1 (checagem redundante em `_regra_fechamento`) |
| `src/mercado/analista/conversao.py` (103, novo) | ✅ | — |
| `src/mercado/analista/render.py` (95, novo) | ✅ | — |
| `src/mercado/analista/__init__.py` (2, novo) | ✅ | — |
| `src/mercado/backtest/risco.py` (modificado) | ✅ | `stop_afrouxado_demais` extraída, sem mudança de comportamento |
| `src/mercado/backtest/risco_opcoes.py` (modificado) | ✅ | `resolver_series` extraída, sem mudança de comportamento |
| `src/mercado/snapshot/conta.py` (modificado, 284) | ✅ | n1 (`ContaView.acoes_cobertas` só é usado nos testes) |
| `schemas/decisao.v1.json` (novo) | ✅ | gerado do modelo, com teste de atualização |
| `tests/fixtures/decisoes_analista.py` (185, novo) | ✅ | — |
| `tests/unit/analista/*` (3 arquivos, novos) | ✅ | n2 (o teste importa o `_numeros_das_regras` privado) |
| `tests/integracao/analista/test_analista_decisao_motor.py` (178, novo) | ✅ | — |
| `tasks/prd-analista/memory/{MEMORY.md,task_3.md}`, `3_task_verification.md` | ✅ | — |
| `tasks/PENDENCIAS.md` | ✅ | só acréscimo (`[prd-analista #3]`) |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**n1. Dois caminhos para "ações travadas" e um `if` redundante** (`src/mercado/analista/regras.py:233-236` ×
`src/mercado/snapshot/conta.py:164-167`).
`_regra_fechamento` lê `p.acoes_cobertas` direto. O método `ContaView.acoes_cobertas(ativo)` não tem nenhum
chamador em `src`, só nos testes. Além disso, o `if p.instrumento != "acao": return []` é redundante, porque
`conta_view` grava `acoes_cobertas=0` em toda estrutura, e o `if cobertas <= 0` já cobre esse caso.
**Correção:** apagar o `if` de instrumento em `_regra_fechamento` e deixar `if p.acoes_cobertas <= 0: return []`.
Para o método `ContaView.acoes_cobertas` sem uso, há dois caminhos: removê-lo e trocar os testes por
`view.acao("PETR4").acoes_cobertas`, ou mantê-lo como par simétrico de `acoes_livres` e anotar no docstring que ele
existe para o Snapshot e os testes. É cosmético.

**n2. O teste importa o helper privado `_numeros_das_regras`** (`tests/unit/analista/test_analista_decisao.py:25`).
O teste fica preso ao nome interno. Ele precisa de alguma forma de enumerar os campos derivados, então a escolha é
aceitável. Se esse contrato for estável, uma alternativa é expor `CAMPOS_DAS_REGRAS =
tuple(_NumerosDasRegras.__annotations__)` e iterar só por ele, com
`getattr(conta.risco, campo)` como valor. Não bloqueia.

## ✅ Pontos positivos

- O quadro das Regras ganhou uma fonte única tipada. O TypedDict mais o `**` fazem o mypy pegar a divergência
  entre a montagem e a guarda, e o teste de adulteração cobre o comportamento. É o desenho certo e não muda o acesso
  `conta.risco.<campo>` usado pelo render e pelo Snapshot.
- A validação continua usando as funções do motor por construção: `referencia_do_gatilho`, `resolver_series`,
  `stop_afrouxado_demais`, `gatilhos_fora_da_referencia`, `montar_pernas`, `marcar` e `Conta.acoes_cobertas`.
  Quando uma regra do motor muda, a validação muda junto.
- `Validacao` carrega o próprio `ctx`, e `para_ordens(v)` não tem como converter contra outra Conta ou outro D.
- A propriedade contra `risco.avaliar_ordem` sobre a `Conta` real (300 exemplos, com venda coberta) prova o critério
  de sucesso "toda Decisão válida gera Ordens aceitas pelo motor".
- `_Carteira` ficou mínima, e todos os arquivos estão bem abaixo de 1k linhas (o maior é `regras.py`, com 485).
- Integridade: tudo vem de `VisaoPregao`/`ContaView` de D. Não há relógio, o `id_tese` é determinístico e nada de
  D+1 entra. A pendência do anonimizado (o `id_tese` leva data e ticker) está registrada para a tarefa 6.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ (desvio de assinatura justificado e registrado na memória e na verificação) |
| Qualidade estrutural (thermo-nuclear) | ✅ |
| Qualidade do código Python | ✅ |
| Segurança | ✅ (sem rede, sem credenciais, sem LLM) |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q`: **6 failed, 2816 passed, 37 deselected** (581s). As 6 falhas são as mesmas do baseline e
  vêm de antes desta task: Vault real, `VazamentoNaCopia` por 'drawdown', pendência `[backtest #1]`. São
  `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta, test_vault_real_materializa}`
  e `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[4 datas]`. Nenhuma falha em
  `analista`, `backtest` ou `snapshot`. A contagem tem +1 teste em relação à rodada 3 (o teste novo de
  `das_regras`).
- `uv run ruff check .`: `All checks passed!`. `ruff format --check` nos 13 arquivos da task: ok.
- `uv run mypy src`: `Success: no issues found in 151 source files`.
- Leitura completa de `analista/{decisao,regras,conversao,render}.py` e de `snapshot/conta.py`, além do diff de
  `backtest/risco.py` e `backtest/risco_opcoes.py`, dos testes novos da rodada e da memória e da verificação.
  Também conferi por grep os usos de `acoes_cobertas`, `acoes_livres`, `vendas_cobertas` e `das_regras`.
- Nenhum teste `-m llm` nem `-m rede` foi rodado (a task não usa).

## Recomendações

1. n1 e n2 são opcionais. Dá para tratá-los na próxima vez que alguém mexer em `regras.py` ou `snapshot/conta.py`.

## Veredito

**APPROVED.** Não há problema crítico nem maior. As correções da rodada 3 estão completas e têm teste. A Approval
Bar thermo-nuclear está atendida: não há regressão estrutural, nenhum arquivo passa de 1k linhas, não há ramificação
ad hoc e não há lógica fora da camada canônica. A duplicação das Regras virou uma fonte única tipada. As duas
observações restantes são cosméticas.
