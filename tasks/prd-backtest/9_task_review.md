# Review: Task 9 - Avanço pregão a pregão para o Paper trading

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-11
**Task file**: 9_task.md
**Rodada de review**: 4
**Status**: APPROVED WITH OBSERVATIONS

## Resumo

A rodada 4 corrigiu os três menores da rodada 3:

- **m1 (dois construtores no parâmetro `cfg`)**: resolvido. `Motor.__init__(painel, estado: EstadoMotor, *,
  ultimo_pregao_do_mes=None)` (`motor.py:164-197`) recebe só o estado. A criação a partir das Regras foi para
  `@classmethod Motor.novo(painel, cfg, conta=None, *, capital_inicial=None, ...)` (`motor.py:368-382`), que monta
  `EstadoMotor.inicial(...)` e valida o capital com `_capital_inicial`. `retomar` faz `cls(painel, deepcopy(estado))`.
  O despacho por `isinstance` e o `ValueError` de combinação saíram. Os chamadores foram trocados (`rodada.py:245` e
  os testes); o único `Motor(...)` direto que sobrou (`test_motor_avancar.py:169`) usa a entrada canônica. A techspec
  ("Interfaces Principais") acompanha a mudança.
- **m2 (`ler_conta` fazia `rename` sem a trava)**: resolvido. `ler_conta` (`avanco.py:158-171`) só lê. Sem `<conta>`,
  lê a `.antigo-<conta>` e depois relê `<conta>`, caso a troca termine entre as leituras. `recuperar_troca` só roda em
  `_conta_nova` e `avancar_conta`, dentro da trava. Os testes `test_ler_conta_no_meio_da_troca_so_le` (trava tomada,
  a afastada continua no lugar) e `test_troca_interrompida_e_desfeita_no_proximo_avanco` fixam isso.
- **m3 (convenção `.antigo-<nome>` em dois módulos)**: resolvido. `persistencia.diretorio_afastado` e
  `persistencia.recuperar_troca` ficam ao lado de `trocar_diretorio`, que também usa `diretorio_afastado`.
  `avanco._antigo` e `_recuperar_troca` saíram. Um teste unitário confere que `trocar_diretorio` afasta para o mesmo
  caminho que `recuperar_troca` traz de volta, e que a recuperação é idempotente.

O desenho continua atendendo à Approval Bar thermo-nuclear:

- um estado só (`EstadoMotor`), agora também como único construtor do `Motor`;
- as fases numa máquina pura (`estado.plano`);
- o codec estrito por `TypeAdapter`;
- a gravação atômica e a recuperação da troca num lugar só (`persistencia`);
- nenhum arquivo acima de 1k linhas: `motor.py` 913, `cli.py` 884, `avanco.py` 338.

Sobram dois menores de documentação e legibilidade, nenhum bloqueante.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/backtest/avanco.py` (novo, 338 l.) | ✅ | m2 |
| `src/mercado/backtest/estado.py` (novo, 268 l.) | ✅ | — |
| `src/mercado/backtest/motor.py` (913 l.) | ✅ | — |
| `src/mercado/backtest/persistencia.py` (475 l.) | ⚠️ | m1 |
| `src/mercado/backtest/rodada.py`, `motor_opcoes.py`, `risco.py`, `conta.py`, `painel.py`, `__init__.py` | ✅ | — |
| `src/mercado/cli.py` (884 l.) | ✅ | — |
| `tests/unit/backtest/{test_estado_motor,test_motor_avancar,test_persistencia_diretorios,...}.py` | ✅ | — |
| `tests/integracao/backtest/{test_backtest_avanco,test_backtest_persistencia,...}.py` | ✅ | — |
| `tasks/prd-backtest/techspec.md` | ✅ | — |
| `tasks/PENDENCIAS.md`, `memory/task_9.md`, `memory/MEMORY.md` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**m1. A docstring do módulo `persistencia` ainda descreve o desenho antigo da recuperação** (`persistencia.py:25-27`).

O texto diz que a Conta do Paper trading, "na leitura seguinte, põe de volta no lugar uma `.antigo-<conta>`". Depois
do m2 da rodada 3, isso inverte o contrato: a leitura (`ler_conta`) nunca renomeia. A recuperação só acontece no
próximo avanço ou criação, dentro da trava. Quem ler só o módulo de persistência entende o contrário e pode
reintroduzir a corrida.

Correção:

```text
A mesma gravação grava a Conta do Paper trading (`backtest.avanco`); uma `.antigo-<conta>` deixada por uma troca
interrompida volta para o lugar no próximo avanço ou criação, dentro da trava (`recuperar_troca`).
```

**m2. O laço de `ler_conta` esconde a regra de leitura numa guarda condicional** (`avanco.py:163-170`).

```python
for caminho in (diretorio, diretorio_afastado(diretorio), diretorio):
    if caminho != diretorio and diretorio.exists():
        continue
```

O comportamento está certo e testado. O problema é que um laço de três iterações, com uma guarda que só vale para a
do meio, obriga o leitor a simular as iterações para entender a regra: "o lugar, senão a afastada (só se o lugar não
existe), senão o lugar de novo". Uma sequência direta diz o mesmo sem o truque:

```python
def ler_conta(diretorio: Path) -> EstadoConta:
    texto = _ler_estado(diretorio)
    if texto is None and not diretorio.exists():
        # entre os dois `rename` da troca: a cópia afastada; ou a troca terminou entre as leituras
        texto = _ler_estado(diretorio_afastado(diretorio)) or _ler_estado(diretorio)
    if texto is None:
        raise ContaInexistente(...)
    return de_json(EstadoConta, texto)
```

Aqui `_ler_estado(d)` devolve o texto do `estado.json` ou `None` em `FileNotFoundError`/`NotADirectoryError`.

## ✅ Pontos positivos

- `Motor.novo` / `Motor.retomar` / `__init__(estado)` dão três entradas com nomes honestos e um caminho canônico. O
  leitor de `Motor.novo(painel, cfg)` sabe que está criando, e o de `Motor.retomar(...)` sabe que está continuando.
- A recuperação da troca virou o par natural de `trocar_diretorio` no mesmo módulo. A regra do nome afastado existe
  num lugar só, e o teste unitário espiona os `rename` reais em vez de reimplementar o nome.
- `ler_conta` sem efeito colateral fecha a corrida com o loop do PRD `modo-ao-vivo`. `_tem_conta` continua separando
  "existe?" (sem trava) de "recuperar e ler" (com trava).
- Ponto-no-tempo intacto: cada pregão abre `BaseEm(t)`, o painel termina em `t`, `painel.fim != t` leva a
  `PregaoAusente` e o painel cobre a abertura mais antiga e o último negócio, a nota herdada da Tarefa 3. Nada grava
  `revisor/` (ADR 0014).
- A equivalência byte a byte entre Conta e Rodada e a idempotência continuam cobertas.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida; m2 é legibilidade local) |
| Qualidade do código Python | ✅ (m1 é uma docstring desatualizada) |
| Segurança | ✅ |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q` → `6 failed, 2560 passed, 36 deselected in 549.89s`. As 6 falhas são as mesmas do Vault das
  rodadas 1 a 3, fora do diff desta task (nenhum arquivo de `src/mercado/vault` ou dos testes do Vault no
  `git status`):
  - `test_vault_materializar_temporal::test_vault_real_materializa`;
  - `test_vault_nucleo_real::test_vault_real_em_cada_data_sem_caso_futuro`, nos 4 parâmetros (`VazamentoNaCopia`
    por 'drawdown');
  - `test_vault_materializar_temporal::test_propriedade_copia_nao_menciona_nota_oculta`, já em PENDENCIAS como
    `[backtest #9]`.

  Todos os testes do backtest passaram, inclusive os novos da rodada 4.
- `uv run ruff check .` → All checks passed.
- `uv run ruff format --check src tests` → 309 files already formatted.
- `uv run mypy src` → Success: no issues found in 127 source files.
- Lidos na íntegra: `avanco.py`, o diff de `persistencia.py`, o construtor e os métodos `novo` e `retomar` de
  `motor.py`, o diff de `rodada.py`, a techspec (interfaces do `Motor`), `memory/task_9.md`, os testes novos de
  integração e o unitário de `test_persistencia_diretorios.py`.
- Busca por `Motor(` em `src` e `tests`: nenhum chamador do construtor antigo.
- Conferido por leitura que `ler_conta` não renomeia em nenhum caminho. Também conferido o caso de um `<conta>` que é
  um arquivo comum: `NotADirectoryError` vira `ContaInexistente`.

## Recomendações

1. m1: atualizar a docstring do módulo `persistencia` para o contrato atual (recuperação só dentro da trava).
2. m2: reescrever `ler_conta` como uma sequência direta, sem o laço com a guarda.

## Veredito

**APPROVED WITH OBSERVATIONS.** Os três menores da rodada 3 foram corrigidos no lugar certo:

- o `Motor` tem construtores com nomes honestos;
- a leitura da Conta não tem efeito colateral;
- a convenção do diretório afastado existe num lugar só.

Todos têm testes. Não há problemas críticos nem maiores, e a Approval Bar thermo-nuclear está atendida. Os dois
menores restantes (uma docstring desatualizada e a legibilidade do laço de `ler_conta`) não bloqueiam.
