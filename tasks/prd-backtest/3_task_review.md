# Review: Task 3 - Gatilhos, eventos corporativos, proventos e deslistagem

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-11
**Task file**: 3_task.md
**Rodada de review**: 4
**Status**: APPROVED

## Resumo

A rodada 3 aprovou a tarefa com um único menor, que pedia só documentação: registrar uma pendência para o usuário
sobre o evento de razão liberado depois do data-ex. Nesta rodada 4:

- **O menor da rodada 3 foi resolvido.** `tasks/PENDENCIAS.md` tem o item `[prd-backtest #3] Evento de razão liberado
  depois do data-ex` (linha 103). Ele descreve os três efeitos:
  1. a Abertura da data-com executa no data-ex na escala antiga;
  2. o stop e o alvo continuam na escala antiga depois da liberação;
  3. entre o data-ex e a liberação, a posição fica com a quantidade antiga marcada ao preço já ajustado.

  O item também traz as opções para o usuário decidir: (a) aceitar; (b) tratar o evento como conhecido no data-ex,
  o que vai contra o PIT; (c) excluir esses ativos do Universo. A memória (`memory/task_3.md`) registra a mudança.
- **O código não mudou desde a rodada 3.** Os horários de modificação de `src/mercado/backtest/*.py` e dos testes são
  todos anteriores ao artefato da rodada 3. Mesmo assim, reli por inteiro, sem ficar só no diff:
  - `eventos.py` (314 linhas), `gatilhos.py` (75), `motor.py` (682) e `execucao.py` (384);
  - os diffs de `conta.py`, `painel.py`, `config.py`, `__init__.py` e `config/backtest*.yaml`;
  - os nomes e a cobertura dos testes novos.

  Não achei nenhum problema novo.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/backtest/eventos.py` (novo) | ✅ | — |
| `src/mercado/backtest/gatilhos.py` (novo) | ✅ | — |
| `src/mercado/backtest/motor.py` | ✅ | — |
| `src/mercado/backtest/execucao.py` | ✅ | — |
| `src/mercado/backtest/conta.py`, `painel.py`, `config.py`, `__init__.py` | ✅ | — |
| `config/backtest.yaml`, `config/backtest_benchmark.yaml` | ✅ | — |
| `tests/fixtures/mercado_brinquedo/*` | ✅ | — |
| `tests/unit/backtest/test_{gatilhos,eventos,execucao,motor,painel,cfg_backtest}.py` | ✅ | — |
| `tests/integracao/backtest/test_backtest_{eventos,anti_lookahead,cli}.py` | ✅ | — |
| `tasks/PENDENCIAS.md`, `9_task.md`, `tasks.md`, memória, verificação | ✅ | — (menor da rodada 3 resolvido) |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

Nenhum.

## ✅ Pontos positivos

- **A integridade ponto-no-tempo se sustenta.**
  - Os proventos chegam só por `VisaoPregao.proventos_efetivos`, com a guarda `_entregue` e `efetivo_em` =
    max(data-ex, liberação), e cada evento é entregue uma vez.
  - O preço da fração vem de `ultima_barra(ate=data_com)`, que respeita `liberado_em <= t`.
  - `adulterar` também estraga os proventos liberados depois de t.
- **Cada decisão tem um único dono.**
  - `eventos.aplicar_grupo` decide a política e devolve fatos tipados (`FatoEvento`); o motor só faz o `match` para
    formatar a trilha.
  - Os conceitos ficam separados: `na_data_com` decide o direito em dinheiro, `aberta_em` decide a razão e
    `cancela_abertura` decide a fila.
- **A venda tem um caminho só.** Há uma única fábrica de venda (`_vender`) e uma única decisão de quanto vender
  (`_quantidade_da_saida`). Fechamento, gatilho, saída agendada e deslistagem passam pelo mesmo caminho.
- **O estado é explícito, com um ponto de limpeza.**
  - `_Estado.saidas: dict[str, Saida]` é limpo num ponto só, antes das compras, o que impede que uma saída velha
    venda uma reentrada.
  - No fim da Rodada, a fila e as saídas viram fatos.
- **Os erros são altos.** Uma contagem de pregões que começaria antes do histórico carregado lança `RuntimeError` em
  vez de subcontar. A razão inválida e o tipo de provento desconhecido também são erros explícitos.
- **O dinheiro é tratado com cuidado.**
  - Tudo é `Decimal`; o JCP usa a alíquota de `regras.tributacao` na data do crédito.
  - O custo total é preservado no desdobramento, e a fração tem `resultado_fracao` para o IR da Tarefa 4.
- **As simplificações estão registradas como pendências do usuário**: crédito sem data de pagamento, limite de
  deslistagem, bonificação, cancelamento no data-ex, resto fora do lote e evento tardio.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ (RF-18 a RF-20 e passos 2, 4, 5 e 7; desvios justificados e registrados) |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ (sem rede, sem LLM, sem corretora) |
| Testes | ✅ |

Approval Bar thermo-nuclear, item por item:

- **Regressão estrutural**: nenhuma.
- **Tamanho dos arquivos**: nenhum passa de 1k linhas; o maior é `motor.py`, com 682.
- **Ramificação ad hoc**: nenhuma.
- **Wrappers e casts sem necessidade**: nenhum.
- **Fronteiras de camada**: a política de eventos está em `eventos`, a execução em `execucao`, as alíquotas e taxas
  em `mercado.regras` e o limite de deslistagem em `config/backtest.yaml` versionado.
- **Code judo**: não vejo nenhum óbvio pendente; os das rodadas 1 e 2 já foram aplicados.

## Verificações executadas

- `uv run pytest -q`: `5 failed, 2111 passed, 35 deselected in 383.91s`.
  - As 5 falhas são de `tests/integracao/vault/` (`VazamentoNaCopia` 'drawdown', Lote risco-001). Já existiam,
    estão em `PENDENCIAS.md` como `[backtest #1]` e nenhuma é do backtest.
  - O número de testes é o mesmo da rodada 3.
- `uv run ruff check .`: All checks passed.
- `uv run ruff format --check src tests`: 252 files already formatted.
- `uv run mypy src`: Success, no issues found in 97 source files.
- Contagem de linhas: `motor.py` 682, `painel.py` 505, `execucao.py` 384, `eventos.py` 314, `gatilhos.py` 75.
- `PENDENCIAS.md`: confirmado o item da linha 103, que fecha o menor da rodada 3.
- Horários de modificação: o código e os testes não mudaram depois da rodada 3.

## Recomendações

1. Tarefa 4 (IR):
   - consumir `Execucao.day_trade`, `tipo_custo` e `motivo_saida`, e `Fracionamento.resultado_fracao`, que é uma
     alienação;
   - decidir a taxa da perna de entrada do day trade, que é uma pendência já registrada.
2. Tarefa 5 (opções):
   - `executar_gatilho` e `_quantidade_da_saida` são específicos de ação;
   - falta o ajuste de strike nos eventos do objeto;
   - `_passo_gatilhos` assume `alta=True`.

   As três coisas já estão anotadas na memória.
3. Tarefa 9 (Paper trading): persistir `_Estado.saidas`, `ultimo_negocio`, `fechamentos`/`quantidades` e
   `Conta.direitos`. A nota já está em `9_task.md`.

## Veredito

**APPROVED.** Não há problema crítico, maior nem menor. O menor da rodada 3 foi resolvido com a pendência registrada,
o código não regrediu, a suíte do backtest passa por inteiro e a Approval Bar thermo-nuclear está atendida.
