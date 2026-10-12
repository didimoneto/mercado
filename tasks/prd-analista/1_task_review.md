# Review: Task 1 - Snapshot nomeado com indicadores técnicos, scanner de vazamento e canários

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-11
**Task file**: 1_task.md
**Rodada de review**: 4. As rodadas anteriores foram:
- rodada 1: CHANGES REQUESTED (M1 a M5);
- rodada 2: APPROVED WITH OBSERVATIONS (m1 a m10);
- rodada 3: APPROVED WITH OBSERVATIONS (n1 a n9).

**Status**: APPROVED WITH OBSERVATIONS

## Resumo

Esta rodada conferiu os nove menores da rodada 3 (n1 a n9) no working tree. Todos foram aplicados no código, e de forma
estrutural:

- **n1**: `ler_ordens_da_conta` foi apagada. Agora `ler_conta_e_ordens` é a única leitura das Ordens.
- **n2**: sobrou uma só `DataNaoEPregao`, que fica em `mercado.regras.calendario`. `vault.materializar` e
  `snapshot.leitura` importam essa classe, e nenhum outro lugar define outra.
- **n3**: o alias saiu. `FORMATO_DATA` fica em `cli_comum.py`, que não cria ciclo.
- **n4**: os testes não usam mais `manifesto.json` como local permitido. Há um teste novo que confere que nenhuma
  data conhecida tem o manifesto como local.
- **n5**: a seção do resumo virou `## Agenda`. `test_snapshot_secoes` garante que nenhum título é começo de outro.
- **n6**: `Local` e `DataFutura` viraram `@dataclass(frozen=True, order=True)`, e `_ordenados` sumiu.
- **n7**: o import de `cli.py` voltou a uma linha.
- **n8**: `evento` e `acrescentar` são API pública da fixture.
- **n9**: uma Ordem inválida no `ordens.jsonl` levanta `EstadoInvalido`, e a CLI não grava nada.

Na verificação:
- ruff e mypy estrito estão limpos (144 arquivos).
- A suíte só tem as 6 falhas antigas do Vault real.

A parte de memória do n4 ficou pela metade. O `task_1.md` foi corrigido, mas a memória **compartilhada**
(`memory/MEMORY.md`) ainda manda as tarefas 2, 4/5 e 6 usarem `Manifesto.datas_futuras`, e esse campo não existe
mais. Sobram também duas pequenas inconsistências de texto e um nit na fixture. Não há nada crítico nem maior.

Approval Bar thermo-nuclear: **atendida**.
- Nenhum arquivo passa de 1k linhas. O maior do pacote é `detalhes.py`, com 389, e `cli.py` caiu para 888.
- A extração de `_visiveis` e `_proibidos` em `materializar` deixou `materializar()` mais curta. Ela também tornou
  `termos_ocultos` uma composição dos mesmos auxiliares, sem duplicar a regra.
- Não entrou nenhum ramo ad hoc, wrapper novo nem cast.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/regras/calendario.py` | ⚠️ | r3 |
| `src/mercado/vault/materializar.py` | ✅ | — |
| `src/mercado/backtest/avanco.py`, `ordens.py`, `risco.py`, `risco_opcoes.py` | ✅ | — |
| `src/mercado/cli.py` (888), `cli_analista.py` (94), `cli_comum.py` (9) | ✅ | — |
| `src/mercado/config.py` | ✅ | — |
| `src/mercado/snapshot/vazamento.py` (218), `conhecidas.py` (93), `secoes.py` (21) | ✅ | — |
| `src/mercado/snapshot/isolado.py` (105), `leitura.py` (227), `gerar.py` (94), `manifesto.py` (105) | ✅ | — |
| `src/mercado/snapshot/resumo.py`, `detalhes.py`, `tabelas.py`, `celulas.py`, `formato.py`, `conta.py`, `tecnicos.py` | ✅ | — |
| `tests/fixtures/base_sintetica/` | ⚠️ | r4 |
| `tests/unit/snapshot/*` (incl. o novo `test_snapshot_secoes.py`), `tests/integracao/snapshot/*` | ✅ | — |
| `tests/unit/backtest/test_risco.py`, `tests/integracao/backtest/test_backtest_avanco.py`, `tests/unit/vault/*` | ✅ | — |
| `tasks/prd-analista/memory/MEMORY.md` | ⚠️ | r1 |
| `tasks/PENDENCIAS.md` | ⚠️ | r2 |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**r1. A memória compartilhada ainda manda usar `Manifesto.datas_futuras` (`tasks/prd-analista/memory/MEMORY.md:11-13, 26-33`).**
O n4 foi aplicado só em `memory/task_1.md`. A `MEMORY.md` é justamente a memória que as próximas tarefas leem, e nela
há quatro trechos antigos:
- "Decisões Compartilhadas" diz que as datas maiores que D ficam "listadas em `Manifesto.datas_futuras`".
- O handoff 1 → 2 cita `_datas_futuras`, que também não existe mais.
- O handoff 1 → 4/5 prescreve `datas_permitidas=[x.data for x in manifesto.datas_futuras]`.
- O handoff 1 → 6 fala em `datas_futuras`.

Seguir o handoff da 4/5 quebra com `AttributeError`, e é por isso que este problema é menor e não maior. Mesmo assim,
é o caminho errado: o certo é a consulta independente. O risco que o n4 queria eliminar continua.

Correção: reescrever essas linhas.
- Decisões: as datas maiores que D conhecidas em D vêm de
  `snapshot.conhecidas.datas_conhecidas_em_d(base, d)`, consulta independente do gerador. Cada data vale só nos seus
  locais (arquivo e seção de `snapshot/secoes.py`). O manifesto só tem D e o conteúdo.
- Handoff 4/5: `escanear(ws/snapshot, d, notas_ocultas=termos_ocultos(vault, d), datas_permitidas=datas_conhecidas_em_d(base, d))`.
  Também pode usar `snapshot.isolado` como modelo.
- Handoff 2: os vencimentos de `opcoes/<OBJ>.md` entram pelos locais de `conhecidas._LOCAIS_VENCIMENTO`.
- Handoff 6: o modo anonimizado não usa `datas_permitidas`.

**r2. A correção em `PENDENCIAS.md` ficou desatualizada pelo n5 (`tasks/PENDENCIAS.md`, último item `[prd-analista #1]`).**
A política de locais descrita lá ainda diz "resumo/Eventos". A seção agora é `## Agenda` (`secoes.AGENDA`), e o usuário
vai revisar essa política sem ela bater com o código. Correção: acrescentar uma linha, porque o arquivo só aceita
acréscimos. A linha diz que, na política de locais do item anterior, "resumo/Eventos" passou a ser
"resumo/Agenda" (`## Agenda`).

**r3. O docstring de `regras.calendario.DataNaoEPregao` cita quem consome a exceção (`calendario.py:35-38`).**
`mercado.regras` é a camada de base. O texto nomeia o Snapshot, a cópia do Vault, `vault.materializar` e
`snapshot.leitura`. Isso faz a camada de baixo documentar as de cima, e o texto fica errado sempre que surgir um novo
consumidor (a Rodada, na tarefa 5). Correção: deixar só o conceito, por exemplo
`"""A data não é pregão do calendário B3 (a Data de decisão D é sempre o fechamento de um pregão)."""`. O motivo
específico de cada camada fica nas mensagens de `materializar` e `leitura`, que já têm esse texto.

**r4. `acrescentar` ficou sob o cabeçalho "canários" em `tests/fixtures/base_sintetica/__init__.py:398-407`.**
A função é genérica, e os testes a usam para acrescentar Eventos e linhas comuns. Ela não tem relação com canários.
Correção: movê-la para junto de `quadros()` e `evento()`, antes do separador `# --- canários ---`.

### Observações (não são problemas)

- **`cli_comum.py` tem uma constante só.** A justificativa está registrada: em `mercado.config`, o import de `cli.py`
  passaria de 120 colunas e contrariaria o n7. Além disso, `config` é para caminhos e configuração, não para formato de
  CLI. Também é o lugar natural para as próximas peças comuns entre os grupos da CLI. Aceito.
- **Técnicos tipados (`Tecnicos` em vez de `dict[str, object]`).** O adiamento para a tarefa 2 continua registrado. O
  revisor da tarefa 2 deve cobrar.
- **Continuam valendo as observações da rodada 3:** a Tese com data futura legítima vira falso positivo, e há o caso
  do `|` virando `/`. Os dois são erros seguros.

## ✅ Pontos positivos

- **A unificação de `DataNaoEPregao` foi bem feita.** A classe ficou no dono do conceito. `cli.py` importa a de
  `regras.calendario` sem reexportação desnecessária, e os testes também importam de lá.
- **`_visiveis` e `_proibidos` em `materializar` são uma boa jogada de "code judo".** Antes, a guarda da cópia e a
  lista do scanner eram dois lugares candidatos a divergir. Agora são a mesma função, e o docstring de `_proibidos`
  absorveu o comentário que antes ficava no meio do fluxo.
- **O n5 foi resolvido pela causa.** Renomear para `## Agenda`, e não comparar até a fronteira de palavra, foi a
  escolha certa. A verificação mostrou que `"## Eventos (IPE)"` começa com `"## Eventos "`, então a fronteira de
  palavra não resolveria. O teste por introspecção de `secoes` também protege as tarefas 2 e 6.
- **O n9 passou a ser barulhento.** Uma Conta corrompida não gera Snapshot. O teste de CLI confere a saída 1 e que
  nada foi gravado.
- **O n6 tirou código.** `order=True` eliminou `_ordenados`, e `Local.secao = ""`, com a semântica "o arquivo todo",
  evitou um `Optional` que quebraria a ordenação.
- **O teste de pasta do scanner ficou mais forte.** Agora ele afirma que uma data permitida em outro arquivo continua
  sendo vazamento no `manifesto.json`.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (o oráculo é independente; nenhuma data é permitida no manifesto; os canários conferem byte a byte; o Vault é obrigatório; a Conta corrompida é erro) |
| Techspec e ADRs | ✅ (o desvio `gerar_snapshot -> Manifesto` segue justificado) |
| Qualidade estrutural (thermo-nuclear) | ✅ (nenhum arquivo passa de 1k linhas; a exceção está na camada canônica; os auxiliares de `materializar` são compartilhados, não duplicados) |
| Qualidade do código Python | ✅ (mypy estrito e ruff limpos; não sobrou código morto; r3 e r4 são cosméticos) |
| Segurança | ✅ |
| Testes | ✅ (os testes novos cobrem n4, n5 e n9; a memória de handoff está desatualizada: r1) |

## Verificações executadas

- `uv run pytest -q`: **6 failed, 2656 passed, 37 deselected em 570s**. As 6 falhas são o conjunto antigo do Vault real
  `knowledge/`:
  - `test_vault_materializar_temporal.py` (2): `VazamentoNaCopia` por 'drawdown' em `00-mapa.md` e
    `risco/mapa-risco.md`. É o Lote `risco-001` em staging, registrado nas pendências `[backtest #1]` e `[backtest #9]`.
  - `test_vault_nucleo_real.py` (4).

  Nenhuma das 6 está em código desta tarefa. São 7 testes passando a mais que na rodada 3 (2649 → 2656).
- `uv run ruff check .`: All checks passed.
- `uv run mypy src`: Success, sem problemas em 144 arquivos.
- `wc -l`: o maior arquivo do pacote `snapshot/` tem 389 linhas. `cli.py` tem 888 e `cli_analista.py` tem 94.
- `grep`:
  - Não sobrou `ler_ordens_da_conta`, `SnapshotSemPregao`, `_FORMATO_DATA` nem `secoes.EVENTOS` em `src/` e `tests/`.
  - `DataNaoEPregao` só é definida em `regras/calendario.py`.
  - `datas_futuras` só aparece em `memory/MEMORY.md` (r1) e em linhas históricas de `memory/task_1.md`, onde está
    marcado que o campo saiu.
- Não rodei `-m llm` nem `-m rede`.

## Recomendações

1. **r1 antes de começar a tarefa 2.** A `MEMORY.md` é a primeira coisa que a próxima execução lê.
2. **r2 junto com r1.** É uma linha de acréscimo em `PENDENCIAS.md`.
3. **r3 e r4** quando alguém mexer nesses arquivos.

## Veredito

**APPROVED WITH OBSERVATIONS.** Não há problemas críticos nem maiores, e a Approval Bar thermo-nuclear está atendida.
Os nove menores da rodada 3 foram aplicados no código, e em vários casos com simplificação de verdade:
- a exceção ficou na camada canônica;
- os auxiliares de `materializar` são compartilhados com o scanner;
- `_ordenados` sumiu;
- os títulos de seção estão protegidos por um teste.

Sobram quatro menores (r1 a r4), todos de documentação, memória ou organização de fixture. O mais relevante é o r1: a
memória compartilhada ainda manda as próximas tarefas usarem um campo que já foi removido.
