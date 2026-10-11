# Review: Task 4 - IR mensal completo (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-11
**Task file**: 4_task.md
**Status**: APPROVED WITH OBSERVATIONS

## Resumo

Esta rodada confere a correção do m1 da rodada 3 e revisa de novo todo o diff da Tarefa 4 no working tree:
`backtest/ir.py` (novo), o passo 9 e `_registrar_fechamento` no motor, `Execucao.classe`, `AjusteCorporativo.classe`,
`regras.tributacao.classe_ir`, o estado de IR na `Conta`, o brinquedo, os testes e, como novidade, a ligação do
calendário da B3: `PainelPIT.calendario`, `painel_da_base(..., calendario=)` e
`executar_rodada(..., calendario=None)`, que usa `calendario_da_base` por padrão.

**O m1 da rodada 3 foi corrigido.** `Motor._ultimo_pregao_do_mes_no_calendario` agora consulta só o calendário:
`painel.calendario.proximo_pregao(t).month != t.month`. O ramo `i == len(pregoes)` saiu. O teste
`test_painel_truncado_no_meio_do_mes_nao_antecipa_o_darf` cobre o painel truncado em P[45], e o DARF de fevereiro fica
em `ir_pendente`. O teste `test_ultimo_pregao_do_painel_vence_quando_o_calendario_diz_que_o_mes_acabou` cobre o caso
contrário, e `test_ultimo_pregao_sem_calendario_que_projete_nao_vence_nada` cobre o aviso. Na produção,
`executar_rodada` passa os pregões gravados da base, inclusive os que vêm depois do Split.

Não achei nenhum problema crítico ou maior. Ficam quatro menores. Três são da ligação nova: (m1) o injetável
`ultimo_pregao_do_mes` virou um segundo mecanismo para o mesmo conceito; (m2) a falta do calendário cai em silêncio
num `warning` e num `False`, com `calendario` opcional e o YAML lido dentro do construtor; (m3) o caminho padrão de
produção nunca é testado chegando a um fim de mês. O quarto (m4) é uma nota sobre o fixture. A Approval Bar
thermo-nuclear é atendida: não há regressão estrutural, os arquivos ficam abaixo de 1k linhas (o motor tem 785) e não
há ramificação espaguete. Os menores são de opcionalidade e de cobertura, não de estrutura.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/backtest/ir.py` (novo, 530 linhas) | ✅ | — |
| `src/mercado/backtest/motor.py` (785 linhas) | ⚠️ | m1, m2 |
| `src/mercado/backtest/painel.py` (`calendario`) | ⚠️ | m2 |
| `src/mercado/backtest/rodada.py` (`calendario_da_base`) | ⚠️ | m3 |
| `src/mercado/backtest/conta.py` | ✅ | — |
| `src/mercado/backtest/eventos.py` (`AjusteCorporativo.classe`) | ✅ | — |
| `src/mercado/backtest/execucao.py` (`Execucao.classe`) | ✅ | — |
| `src/mercado/regras/tributacao.py` (`classe_ir`) | ✅ | — |
| `tests/unit/backtest/test_ir.py` (novo) | ✅ | — |
| `tests/unit/backtest/test_motor.py` (testes de IR e de calendário) | ⚠️ | m1 (teste com `lambda t: False`) |
| `tests/integracao/backtest/test_backtest_ir.py` (novo) | ✅ | — |
| `tests/integracao/backtest/test_backtest_{eventos,anti_lookahead}.py` | ⚠️ | m3 (sempre `calendario=b.CALENDARIO`) |
| `tests/fixtures/mercado_brinquedo/{__init__,esperado}.py`, `LEIAME.md` | ✅ | m4 (nota) |
| `tasks/PENDENCIAS.md`, `tasks.md`, `4_task.md`, `memory/` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**m1. `Motor(..., ultimo_pregao_do_mes=)` virou um segundo mecanismo para o mesmo conceito (`motor.py` ~linhas 211-214
e o docstring do módulo, linhas 40-48).**

A única justificativa documentada do callable injetável era o Paper trading, porque "o calendário do painel não sabe
o futuro" (`memory/task_4.md`). A correção desta rodada tirou essa justificativa: `painel.calendario` agora projeta os
pregões futuros pelos feriados (`config/feriados.yaml` cobre 2025-2027), e `calendario_da_base` é exatamente o que o
Paper trading passaria. Hoje o único uso é `lambda t: False` em `test_sem_ultimo_pregao_do_mes_nao_ha_apuracao_nem_darf`.
Não consigo nomear um critério de fim de mês que um `Calendario` não expresse. São dois botões para um invariante só,
que é a opcionalidade desnecessária que a skill thermo-nuclear aponta.

*Correção:* apagar o parâmetro `ultimo_pregao_do_mes` do `Motor` e chamar `_ultimo_pregao_do_mes_no_calendario`
direto. Reescrever o teste com `lambda` usando um `Calendario` cujos feriados não fecham janeiro, ou apagá-lo. Também
é preciso tirar do docstring do motor, do `MEMORY.md` e do `memory/task_4.md` a frase "o Paper trading passa outro
critério". Se a Tarefa 9 de fato precisar de outro critério, ela reintroduz o parâmetro com o caso concreto.

**m2. A falta do calendário cai em silêncio num aviso e num `False`, com `calendario` opcional e o YAML lido dentro do
construtor (`painel.py` `PainelPIT.__init__` ~linhas 147-157; `motor.py` `_ultimo_pregao_do_mes_no_calendario`
~linhas 626-635).**

```python
self.calendario = calendario if calendario is not None else Calendario(todos, carregar_feriados())
...
except CalendarioIndisponivel as erro:
    log.warning("%s: não dá para saber se é o último pregão do mês (%s); nada vence nele", t, erro)
    return False
```

Há dois problemas.

1. O `PainelPIT` "recebe os quadros já lidos", mas agora lê `config/feriados.yaml` dentro do construtor quando o
   calendário não vem. Essa é uma dependência de E/S escondida num contêiner de dados.
2. Quando o calendário não sabe o pregão seguinte, o resultado financeiro da Rodada muda. Nada vence, o caixa fica e
   rende CDI, e o patrimônio diverge de uma Rodada sobre uma base mais nova. O único sinal é uma linha de log.

Conferi a alcançabilidade em produção. `executar_rodada` sempre passa `calendario_da_base`, e o aviso só dispara quando
`proximo_pregao(t)` precisa projetar além do último pregão gravado, num ano sem feriados cadastrados. Isso acontece
numa base apta que termina antes do fim do Split, ou num ano fora de 2025-2027. É improvável, mas possível. Classifiquei
como menor porque o débito continua registrado em `ir_pendente` e não há lookahead nem perda de dado.

*Correção (code judo):* tornar `calendario` obrigatório em `PainelPIT` e em `painel_da_base` (o brinquedo já tem
`b.CALENDARIO`, e a produção já passa o da base). Assim saem o `| None`, o `carregar_feriados()` dentro do construtor
e o teste do "painel sem calendário". No motor, deixar o `CalendarioIndisponivel` propagar, ou trocá-lo por um erro
com contexto: uma Rodada cujo vencimento não pode ser resolvido deve falhar, não pagar depois em silêncio. Se o
`False` com aviso for mantido de propósito, registrar a escolha no docstring do `PainelPIT` e na pendência
`[prd-backtest #4]` (d).

**m3. O caminho padrão de produção (`executar_rodada` sem `calendario=`) nunca é testado chegando a um fim de mês
(`rodada.py` ~linhas 41-48; `test_backtest_eventos.py`, `test_backtest_anti_lookahead.py`).**

Os testes que comparam a base em disco com o Motor em memória passam `calendario=b.CALENDARIO`. Os únicos chamadores
que usam o padrão são os benchmarks, e eles caem no aviso. Reproduzi isso no scratchpad: em
`calendario_da_base(b.gravar_base(tmp).parquet_dir)`, `proximo_pregao(P[40]) == P[41]` dá `True`, mas
`proximo_pregao(P[59])` levanta `CalendarioIndisponivel`. Portanto nenhum teste prova que a ligação
`cfg_dados → calendario_da_base(parquet_dir) → painel.calendario` faz o último pregão do Split vencer o DARF. Um erro
nessa ligação (por exemplo, passar `None` ou ler outro diretório) só apareceria como DARF não pago, com uma linha de
log.

*Correção:* um teste de integração que use o padrão e chegue a um fim de mês. Uma opção é gravar a base do brinquedo
com a tabela `pregoes` estendida até abril, só o calendário, sem preços. Outra é deixar `calendario_da_base` receber
`feriados=` por `executar_rodada` e passar `Feriados({2012: b.FERIADOS_2012})`. Em qualquer dos dois, verificar que o
DARF de fevereiro é pago no P[59] sem `calendario=` explícito. No mínimo, um teste com `monkeypatch` que confira que
`executar_rodada` chama `calendario_da_base(cfg_dados.parquet_dir)` e passa o resultado ao painel.

**m4. Nota sobre o fixture: `FERIADOS_2012` marca 28 a 30/03/2012 como dias sem pregão (`mercado_brinquedo/__init__.py`
~linha 63).**

Esses dias foram pregões reais. A ficção serve para que o P[59] (27/03) seja o último pregão de março e para manter
`esperado.py` inalterado, e está documentada no LEIAME ("Calendário"). Não é preciso mudar nada. Fica o aviso para as
Tarefas 5 e 6: quem estender o brinquedo além de 27/03, ou comparar com o calendário real de 2012, precisa saber disso.

## ✅ Pontos positivos

- A correção do m1 da rodada 3 usa a camada canônica (`regras.calendario.Calendario.proximo_pregao`), não uma
  heurística. O predicado agora é de fato "só calendário", e o fim do painel deixou de significar fim de mês.
- Os três testes novos de calendário cobrem o painel truncado (não vence), o calendário que fecha o mês no fim do
  painel (vence) e o calendário que não projeta (aviso, nada vence).
- O `PainelPIT` valida que `inicio` e `fim` são pregões do calendário, e a exceção declarada (o calendário pode
  olhar além do `fim`) está documentada no módulo `painel`, no `rodada` e numa pendência para o ADR 0010.
- A separação entre apurar e vencer da rodada 2 continua simples (`vence` × `t == self._fim_da_rodada`), e o
  fechamento é escrito uma vez em `_registrar_fechamento`, depois dos passos 1–9.
- `ir.py` é puro e não tem números: tudo vem de `regras_ir(t)`. A classe é validada na fronteira (`classe_ir`) antes
  de mexer na Conta. Os casos à mão batem centavo a centavo, e `ir.parquet` sai em `Decimal(18,2)`.
- As interpretações, as simplificações, o IR a pagar no fim e a exceção do calendário estão em `PENDENCIAS.md`, cada
  uma com o que o usuário precisa decidir.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (`calendario_da_base` lê a tabela `pregoes` além de D, fora da `BaseEm`, mas está na camada canônica `regras.calendario`, já usada pelo orquestrador e pela CLI. É chamada pela camada de E/S (`rodada`), e o único consumidor é `proximo_pregao(t).month != t.month`, que não chega a nenhuma Ordem nem a nenhum agente. A pendência para o ADR está registrada.) |
| Techspec e ADRs | ✅ (RF-22 a RF-25; ADR 0010 com pendência de registro da exceção do calendário) |
| Qualidade estrutural (thermo-nuclear) | ✅ (m1 e m2 são opcionalidade residual, não regressão estrutural; nenhum arquivo passa de 1k linhas) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ⚠️ (m3: o caminho padrão de produção não é testado num fim de mês) |

## Verificações executadas

- `uv run pytest -q`: **5 failed, 2169 passed, 35 deselected** (376,8 s). As 5 falhas são as pré-existentes do Vault
  real (`test_vault_materializar_temporal::test_vault_real_materializa` e 4 ×
  `test_vault_nucleo_real::test_vault_real_em_cada_data_sem_caso_futuro`, `VazamentoNaCopia` 'drawdown'). Já estão
  registradas em `[prd-backtest #1]` e não têm relação com esta tarefa. Todos os testes de backtest passam.
- `uv run ruff check .`: All checks passed. `uv run ruff format --check src tests`: 255 files already formatted.
- `uv run mypy src`: Success, no issues found in 98 source files.
- Reprodução no scratchpad: `calendario_da_base(b.gravar_base(tmp).parquet_dir)`. `proximo_pregao(P[40]) == P[41]` dá
  `True`, e `proximo_pregao(P[59])` levanta `CalendarioIndisponivel` (é a base do m3: os benchmarks pela base em
  disco nunca vencem nada no 59).

## Recomendações

1. m1: apagar o `ultimo_pregao_do_mes` injetável do `Motor`, porque o calendário do painel já resolve o Paper
   trading.
2. m2: tornar `calendario` obrigatório no `PainelPIT` e no `painel_da_base`, e fazer o motor falhar, em vez de avisar
   e não vencer, quando o calendário não sabe o pregão seguinte. A alternativa é documentar a escolha.
3. m3: escrever um teste de integração de `executar_rodada` sem `calendario=` que chegue ao vencimento do DARF no
   último pregão do Split.

## Veredito

APPROVED WITH OBSERVATIONS. O m1 da rodada 3 foi corrigido na camada canônica (o calendário da B3) e está testado nos
dois sentidos. Não há problema crítico nem maior, e a Approval Bar thermo-nuclear é atendida. Ficam três menores da
ligação do calendário (um mecanismo redundante, um fallback silencioso e uma lacuna de teste no caminho de produção) e
uma nota sobre o fixture. Nenhum deles muda o resultado nos Splits reais com a base atual.
