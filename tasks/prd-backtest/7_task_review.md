# Review: Task 7 - Estratégias de referência e sanidade do motor (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-11
**Task file**: 7_task.md
**Status**: APPROVED

## Resumo

Quarta rodada. A rodada 3 aprovou a tarefa (APPROVED) com 5 observações menores. O autor resolveu as cinco. Conferi
cada uma no `git diff` e lendo os módulos inteiros (`persistencia.py`, `exercicio.py`, `sanidade.py`,
`referencia.py`, `estrategias/config.py`, `rodada.py`, `regras/custos.py`, `cli.py`):

- **m1 (resolvido)**: `persistencia.diretorios_de_rodadas(runs, *, ignorar=())` é agora o único jeito de listar as
  Rodadas. Ele usa `iterdir` e ignora nomes iniciados por ".", os nomes de `ignorar` e os diretórios sem `config.json`.
  `sanidade.marcar_rodadas` passou a usá-lo. Há dois testes novos: um unitário do helper e um da marcação com uma sobra
  `.gravando-x`/`.antigo-*` cujo `config.json` está truncado.
- **m2 (resolvido)**: `exercicio.vencer(..., cfg: CfgBacktest)` deriva a tabela com `cfg.custos()`, como
  `exercer_antecipado` e as execuções. Agora há um contrato só. A tabela continua indo explicitamente aos helpers
  privados (`_entregar_objeto`, `_falta_para_o_exercicio`).
- **m3 (resolvido)**: `CfgSanidade._sensibilidade_dentro_das_sementes` (`model_validator`) garante
  `sementes_sensibilidade <= sementes`, e o pareamento usa `zip`. O `dict` e o filtro silencioso sumiram. O validator
  tem teste (`test_estrategias.py:279-282`).
- **m4 (resolvido)**: `rodar_referencia(nome: NomeEstrategia)`. A validação ficou na borda (CLI, `nome_estrategia`).
  `RodadaReferencia.multiplicador_custos` foi mantido, e a docstring justifica o campo (linha de progresso).
- **m5 (resolvido)**: as docstrings dizem `<runs>/sanidade/<chave>.json` (padrão `runs/backtest/sanidade/`).

A suíte está igual ao baseline: as mesmas 5 falhas pré-existentes do Vault real, e 2452 testes passam (3 a mais que na
rodada 2). Ruff, format e mypy estão limpos, e nenhum arquivo passa de 1000 linhas. A integridade ponto-no-tempo e o
isolamento dos Splits continuam preservados. Sobram só duas observações menores, nenhuma estrutural. A Approval Bar
thermo-nuclear está atendida.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| src/mercado/backtest/persistencia.py | modificado | 🟢 m1 (`ignorar` redundante) |
| src/mercado/backtest/exercicio.py | modificado | ✅ (`vencer(..., cfg)`) |
| src/mercado/backtest/sanidade.py | novo | ✅ (`marcar_rodadas` usa o helper) |
| src/mercado/backtest/referencia.py | novo | ✅ (`zip`, `NomeEstrategia`, docstrings) |
| src/mercado/backtest/estrategias/config.py | novo | ✅ (validator da sensibilidade) |
| src/mercado/backtest/estrategias/{__init__,base,bh_bova11,cdi,momentum,venda_coberta,aleatoria}.py | novos | ✅ (sem mudança desde a rodada 3) |
| src/mercado/backtest/{motor,motor_opcoes,painel,rodada,config,execucao,execucao_opcoes,__init__}.py | modificados | ✅ |
| src/mercado/regras/{custos,opcoes}.py | modificados | ✅ |
| src/mercado/cli.py | modificado | ✅ (nome validado na borda) |
| config/estrategias.yaml | novo | ✅ |
| tests/unit/backtest/test_persistencia_diretorios.py | novo | ✅ |
| tests/unit/backtest/test_sanidade.py, test_estrategias.py, test_vencimento_opcoes.py | novos/modificados | ✅ |
| tests/integracao/backtest/test_backtest_referencia.py | novo | 🟢 m2 (`glob` em vez do helper canônico) |
| tasks/PENDENCIAS.md, tasks/prd-backtest/{techspec.md,tasks.md,7_task.md}, memory/{MEMORY.md,task_7.md} | modificados | ✅ |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

1. **Parâmetro `ignorar` redundante em `diretorios_de_rodadas`** (`persistencia.py:410`, uso em
   `sanidade.py:516`). O helper já exige `config.json` no diretório. O diretório da sanidade só guarda
   `<chave>.json` e nunca tem `config.json`, então `ignorar=(DIR_SANIDADE,)` não muda nada na prática. É opcionalidade
   que não compra comportamento, e o leitor fica achando que "sanidade" poderia ser confundido com uma Rodada.
   *Correção*: remover `ignorar` e deixar a regra num lugar só ("Rodada = diretório não oculto com `config.json`").
   Também dá para manter o parâmetro e dizer na docstring que ele é só defesa contra um `config.json` posto lá à mão.
   Não bloqueia.
2. **Teste de integração lista Rodadas com `glob("*/config.json")`** (`tests/integracao/backtest/test_backtest_referencia.py:283`).
   É exatamente o padrão que a `MEMORY.md` manda a Tarefa 8 evitar, porque casa diretórios ocultos no Python 3.12. No
   `tmp_path` do teste não há sobras, então ele funciona, mas dá o exemplo errado. *Correção*: trocar por
   `for diretorio in diretorios_de_rodadas(tmp_path / "runs"): ... diretorio / "metricas.json"`. Assim o teste também
   exercita o helper canônico.

## ✅ Pontos positivos

- `diretorios_de_rodadas` é o tipo certo de correção: uma regra canônica em `persistencia`, a camada dona do formato
  de `runs/backtest/`, e não um filtro local em `sanidade`. A Tarefa 8 herda o helper pronto, e os dois testes cobrem
  justamente a sobra truncada que derrubaria a marcação.
- O contrato de custos ficou uniforme. Todo caminho do motor (execução de ações e opções, vencimento e exercício
  antecipado) deriva a tabela da configuração da Rodada (`cfg.custos()`). Só os helpers privados recebem a
  `TabelaCustos`/`Cobranca` explícita, e não há estado ambiente.
- O invariante "sementes da sensibilidade são um prefixo das vigentes" saiu de um comentário com filtro silencioso e
  virou validação da config com teste. O pareamento por `zip` ficou trivial.
- A borda está clara. `NomeEstrategia` é validado só na CLI, e o núcleo recebe o tipo já estreito.
- A integridade continua preservada. As estratégias leem só pela `VisaoPregao` de um `PainelPIT` próprio na mesma
  `BaseEm`. `CfgSanidade` recusa o Teste (ADR 0002). As referências da sanidade vêm da `BaseEm` como oráculo
  independente, e o `ordens.jsonl` reproduz a Rodada byte a byte.
- Os documentos de handoff (`memory/task_7.md` "Rodada 3", `MEMORY.md`, `PENDENCIAS.md`) estão coerentes com o código.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ (só o menor 1) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ✅ (menor 2) |

## Verificações executadas

- `uv run pytest -q` → **5 failed, 2452 passed, 36 deselected em 604,06 s**. As 5 falhas são as pré-existentes do
  Vault real (`VazamentoNaCopia` 'drawdown' em
  `tests/integracao/vault/test_vault_materializar_temporal.py::test_vault_real_materializa` e
  `tests/integracao/vault/test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15,
  2015-06-15, 2020-06-15, 2026-10-11]`). São idênticas ao baseline da tarefa e já estão em PENDENCIAS. Não há
  regressão (rodada 3: 2449 passed; agora 2452, com 3 testes novos).
- `uv run ruff check .` → All checks passed. `uv run ruff format --check src tests` → 297 files already formatted.
- `uv run mypy src` → Success: no issues found in 120 source files.
- Tamanho dos arquivos: nenhum passa de 1000 linhas. Os maiores são `motor.py` (846), `painel.py` (826), `cli.py`
  (730) e `sanidade.py` (534).
- Os testes `-m llm` não foram executados. A sanidade real (`-m lento`) não foi reexecutada, porque a base não está
  apta. A pendência já está registrada em PENDENCIAS.
- Inspeção manual: `git diff` de `persistencia.py`, `exercicio.py`, `config.py` e `rodada.py`, e leitura completa de
  `referencia.py`, `sanidade.py`, `estrategias/config.py` e `regras/custos.py`. Também conferi os testes novos
  (`test_persistencia_diretorios.py`, `test_sanidade.py:235-262`, `test_estrategias.py:275-282`) e os chamadores de
  `vencer`/`cfg.custos()`.

## Recomendações

1. Menor 2: usar `diretorios_de_rodadas` no teste de integração. A troca é trivial e mantém o exemplo canônico para a
   Tarefa 8.
2. Menor 1: remover `ignorar` ou documentar que ele é só defesa. Pode ficar para quando a Tarefa 8 tocar o helper.

## Veredito

**APPROVED.** Não há problemas críticos nem maiores. As cinco observações da rodada 3 foram resolvidas na forma
proposta, com testes onde cabia. Pela Approval Bar thermo-nuclear, não resta regressão estrutural, simplificação
dramática visível e não feita, explosão de tamanho de arquivo, ramificação ad hoc, opcionalidade correlacionada nem
vazamento de camada. Suíte, ruff, format e mypy estão iguais ou melhores que o baseline. As duas observações acima são
menores e não bloqueiam.
