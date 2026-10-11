# Review: Task 5 - Opções — compra, marcação por modelo, exercício, estruturas e exercício antecipado

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-11
**Task file**: 5_task.md
**Status**: APPROVED
**Rodada de review**: 4 (rodada 1: mudanças pedidas, M1–M3 e m1–m10; rodada 2: aprovada com observações, n1–n9;
rodada 3: aprovada com observações, M1 e m1–m6)

## Resumo

A rodada 4 confere as correções da rodada 3. O único 🟡 MAIOR (M1) foi corrigido do jeito que a review pediu:

- `execucao.executar_gatilho` agora calcula `resta = posicao.quantidade - quantidade`. Quando nada é vendido, devolve
  `ResultadoGatilho(None, posicao.quantidade)`.
- O motor (`motor.py:552-578`) agenda qualquer `resta > 0`. O segundo `if cobertas: ... continue` foi apagado. Só
  ficou a guarda `acoes_livres <= 0 and ativo in saidas`, que evita disparar o gatilho de novo enquanto a saída espera.
- O teste novo `test_gatilho_de_posicao_parcialmente_coberta_vende_as_livres_e_agenda_as_cobertas` reproduz o cenário
  da rodada 3: 1800/900 ações, stop 19,87, venda de 900 e `saida_agendada` no pregão 1, `saida_adiada` do 2 ao 5.

Todos os menores m1–m6 também foram tratados com reestruturação, e não só com remendo local:

- `risco_opcoes.py` foi extraído e `risco.py` caiu de 540 para 356 linhas. O teste por instrumento ficou num único
  `match` (`_limites_do_instrumento`) e a contabilidade num único ponto (`_comprometer`).
- `motor_opcoes.EncerramentoAgendado` foi criado.
- `ProventoEmDinheiro` está tipado.
- `_maximo_pelo_caixa` é comum aos dois usos.
- `TipoEvento` é composto com `TipoFatoOpcao`.
- `Estrutura.com_quantidade` foi removido.
- Não há mais nenhum `assert` em `src/mercado/backtest`.

A integridade da avaliação continua preservada. Toda leitura de opções, iv e proventos passa por `_exigir_ate`,
`_entregue` e `_entregue_anuncio` no `PainelPIT`. Dinheiro é tratado em `Decimal`, nada usa o relógio do sistema e a
cobertura é conferida no fechamento de todo pregão. A suíte não regrediu: as únicas falhas são as 5 pré-existentes
do Vault real, já registradas como pendência `[backtest #1]`. ruff, format e mypy estão limpos, e nenhum arquivo
passa de 1000 linhas.

Ficam três menores sem efeito em comportamento (n1–n3 abaixo). Nenhum deles é regressão estrutural nem uma
simplificação dramática que tenha ficado de fora. A Approval Bar thermo-nuclear está atendida.

## Rastreamento da rodada 3

| Item | Situação | Evidência |
|---|---|---|
| M1 gatilho com cobertura parcial | ✅ resolvido | `execucao.py:421-433` (`resta` sobre a posição inteira); `motor.py:569-578` (o ramo `if cobertas: continue` sumiu; o detalhe cita as cobertas); teste novo em `test_motor_opcoes.py:243` |
| m1 mensagem da put coberta | ✅ resolvido | `exercicio._falta_para_o_exercicio` mostra o caixa livre + reserva |
| m2 duas buscas pelo caixa e arredondamento morto | ✅ resolvido | `execucao_opcoes._maximo_pelo_caixa(quantidade, lote, cabe)` usada em `abrir_estrutura` e `fechar_estrutura` |
| m3 `assert` em produção | ✅ resolvido | `grep "assert " src/mercado/backtest` vazio; `painel.ProventoEmDinheiro`, `_linhas_liberadas`; `RuntimeError` com contexto em `exercicio.py:202` e `config.py:192` |
| m4 `risco.py` com casos por instrumento | ✅ resolvido | `risco_opcoes.py` (246); `risco.py` 540 → 356; `_limites_do_instrumento` (match) e `_comprometer`; `Comprometido.caixa_livre(conta)` comum |
| m5 campo só de opções em `Saida` | ✅ resolvido | `motor_opcoes.EncerramentoAgendado`; `execucao.Saida` só de ação |
| m6 wrapper e Literal duplicado | ✅ resolvido | `replace` direto em `Conta.reduzir_estrutura`; `TipoEvento = Literal[TipoFatoOpcao, ...]` |

## Arquivos revisados

| Arquivo (HEAD → working tree) | Status | Problemas |
|---|---|---|
| `src/mercado/backtest/motor.py` (785 → 860) | ✅ | n2 |
| `src/mercado/backtest/execucao.py` (391 → 475) | ✅ | — |
| `src/mercado/backtest/risco.py` (269 → 356) | ⚠️ | n1, n3 |
| `src/mercado/backtest/risco_opcoes.py` (novo, 246) | ⚠️ | n1, n3 |
| `src/mercado/backtest/execucao_opcoes.py` (novo, 313) | ✅ | — |
| `src/mercado/backtest/motor_opcoes.py` (novo, 343) | ⚠️ | n2 |
| `src/mercado/backtest/exercicio.py` (novo, 282), `estruturas.py` (novo, 241), `marcacao.py` (novo, 86) | ✅ | — |
| `src/mercado/backtest/painel.py` (522 → 784), `conta.py` (266 → 352), `ir.py` (530 → 565) | ✅ | — |
| `eventos.py`, `ordens.py`, `config.py`, `__init__.py`, `config/backtest.yaml`, `regras/opcoes.py` | ✅ | — |
| Testes novos/alterados, fixture do brinquedo, techspec, PENDENCIAS, verificação | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **n1 — Ciclo de import entre `risco` e `risco_opcoes`, resolvido com um import dentro da função.**
  `risco.avaliar_ordem` (`risco.py:247-251`) faz `from mercado.backtest.risco_opcoes import avaliar_estrutura` dentro
  do corpo. Isso acontece porque `risco_opcoes` importa de `risco` os tipos, o `Comprometido`, `dimensionar`,
  `gatilhos_fora_da_referencia` e `risco_da_operacao`. O comentário documenta o ciclo, mas o ciclo continua lá: quem
  lê `risco` não vê pelo topo do arquivo a dependência de opções.
  *Correção*: tirar o despacho do módulo que é base. Uma opção é deixar `risco.py` só com os tipos, o `Comprometido`
  e o dimensionamento, e criar um ponto de entrada fino (por exemplo `backtest/avaliacao.py`, ou o próprio
  `risco_opcoes` importado no topo de um módulo de despacho) com
  `avaliar_ordem = acao if ordem.instrumento == "acao" else avaliar_estrutura`, que o motor passa a chamar. Outra
  opção é mover os tipos e o `Comprometido` para `risco_base.py`, que os dois importam no topo.
- **n2 — `_num` duplicado.** `motor_opcoes.py:47` é uma cópia literal de `motor.py:805` (Decimal normalizado, "—"
  para ausente). Não dá para importar de `motor` por causa do ciclo.
  *Correção*: definir a função uma vez num módulo folha que os dois já importam, por exemplo
  `backtest.ordens.formatar_preco` ou um `backtest/trilha.py` pequeno, e importar nos dois lugares.
- **n3 — A mesclagem de gatilhos no ajuste está copiada.** `risco._avaliar_ajuste` (`risco.py:293-298`) e
  `risco_opcoes._avaliar_ajuste_estrutura` (`risco_opcoes.py:107-112`) têm o mesmo
  `replace(atual, stop=atual.stop if ordem.stop is None else ordem.stop, alvo=..., prazo_pregoes=...)`, e a mesma
  checagem de `exigir_stop` vem logo depois. A regra "nulo mantém" fica com duas definições.
  *Correção*: `def gatilhos_ajustados(atual: Gatilhos, ordem: Ordem) -> Gatilhos` em `risco.py`, ou
  `Gatilhos.com_ajuste(ordem)` em `ordens.py`, usada pelos dois.

## ✅ Pontos positivos

- A correção do M1 apagou complexidade. O motor tem um único caminho de agendamento para "resto sem execução",
  qualquer que seja a causa (participação ou cobertura). A guarda que sobrou é uma linha com comentário.
- `risco_opcoes.py` tem um formato claro: os limites comuns são calculados por fórmula, os específicos ficam num
  `match` por instrumento e a contabilidade num ponto só (`_comprometer`). `dimensionar` é o mesmo da ação.
- Nenhum `assert` em produção. As invariantes de tipo agora são do tipo (`ProventoEmDinheiro`, `_linhas_liberadas`
  devolvendo o `float`), e as que não dá para garantir assim levantam `RuntimeError` com contexto.
- Operações atômicas na Conta: `reduzir_estrutura` desfaz em `CaixaInsuficiente`, `comprar` recusa passar do caixa
  livre e `vender` recusa vender ações cobertas.
- A regra nova (`exercicio_antecipado_por_dividendo`) está na camada canônica `mercado.regras.opcoes`. A marcação
  reaproveita `derivados.precificacao`.
- Os testes de integração conferem as invariantes em todo pregão, o caixa calculado à mão nos 60 pregões, a
  reprodutibilidade, a base em disco e o futuro adulterado.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ (n1–n3 menores, sem bloqueio) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q` → `5 failed, 2304 passed, 35 deselected in 550.81s`. As 5 falhas são as pré-existentes do
  Vault real (`VazamentoNaCopia: 00-mapa.md: 'drawdown'; risco/mapa-risco.md: 'drawdown'`, Lote `risco-001` em
  staging; pendência `[backtest #1]`):
  `tests/integracao/vault/test_vault_materializar_temporal.py::test_vault_real_materializa` e
  `tests/integracao/vault/test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]`.
  Nenhuma falha em `tests/*/backtest`. São 2303 → 2304 testes (+1, o teste de M1). `src/mercado/vault` não foi
  alterado.
- `uv run ruff check .` → All checks passed!; `uv run ruff format --check src tests` → 268 files already formatted;
  `uv run mypy src` → Success: no issues found in 104 source files.
- `grep -rn "assert " src/mercado/backtest` → nenhum resultado.
- Tamanho dos arquivos: motor 860, painel 784, ir 565, execucao 475, risco 356, conta 352, motor_opcoes 343,
  eventos 320, execucao_opcoes 313, exercicio 282, risco_opcoes 246, estruturas 241. Nenhum passa de 1000.
- Leitura completa de `risco.py`, `risco_opcoes.py`, `executar_gatilho` e `_passo_gatilhos`, do cabeçalho e de
  `EncerramentoAgendado` em `motor_opcoes.py`, de `_maximo_pelo_caixa` e seus dois usos, dos filtros de opções e
  proventos do `painel.py`, de `exercicio._entregar_objeto`, e dos diffs de `conta`, `config`, `ordens`, `eventos`,
  `regras/opcoes` e `config/backtest.yaml`. Também conferi o teste novo de M1 e o relatório de verificação.

## Recomendações

1. n1–n3 num passe de limpeza curto, de preferência antes das Tarefas 6/7, que vão mexer de novo em `risco`/`motor`.
2. Nada mais bloqueia a tarefa. As pendências do usuário (faixas de slippage de opções, desenho da venda coberta,
   memória do painel na base real, Lote `risco-001`) já estão em `tasks/PENDENCIAS.md`.

## Veredito

**APPROVED.** Não há problema crítico nem maior. O M1 da rodada 3 foi corrigido com o "code judo" proposto: o ramo
ad hoc do motor foi apagado e há um teste de regressão. Os menores m1–m6 foram resolvidos com reestruturação de
verdade. A Approval Bar thermo-nuclear está atendida: não há regressão estrutural, nenhum arquivo passa de 1k linhas,
nenhuma ramificação ad hoc foi acrescentada, e não sobrou nenhuma simplificação evidente para fazer. Os três menores
(n1 ciclo de import, n2 `_num` duplicado, n3 mesclagem de gatilhos copiada) ficam registrados para um passe de limpeza
e não bloqueiam.
