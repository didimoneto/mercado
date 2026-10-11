# Review: Task 1 - Regras de custos e tributação com vigência

**Reviewer**: AI Code Reviewer (task-reviewer + thermo-nuclear)
**Date**: 2026-10-11
**Task file**: 1_task.md
**Rodada de review**: 4
**Status**: APPROVED

## Resumo

A rodada 4 aplicou o maior e os quatro menores da rodada 3. Conferi cada um no código, nos testes e em runtime:

- **M1 (`Percentual` sem round-trip)**: resolvido. `Percentual` agora tem `PlainSerializer(_percentual_de_fracao)`, e
  `ModeloRegra` usa `serialize_by_alias=True`. Conferi em runtime que `regras_ir(2020-01-01).model_dump(mode="json")`
  dá `jcp_pct: "15"`, `aliquota_pct: {"comum": "15", "day_trade": "20"}` e `irrf.aliquota_pct: {"comum": "0.005", ...}`.
  O dump das taxas de custo dá `{"pct": "0.0325", ...}`. A unidade bate com a chave e com o YAML.
  `format((f*100).normalize(), "f")` evita o "1E+2" que a sugestão da rodada 3 teria produzido, e foi uma boa decisão.
  O round-trip tem teste nos modos python e json, com a tabela de teste e a tabela versionada
  (`test_dump_e_carga_devolvem_as_mesmas_regras`, `test_dump_e_carga_devolvem_as_mesmas_taxas`), mais
  `test_percentual_volta_em_percentual_no_dump` com o caso "100".
- **m1 (`exigir_chaves(Literal)` repetia o tipo da chave)**: resolvido. O marcador `MapaCompleto()` não recebe
  argumento e tira as chaves de `get_args(origem)[0]`. Se a chave não for `Literal`, levanta `TypeError` na montagem
  do schema, e há teste com três formas inválidas.
- **m2 (`_fracao_de_percentual` repassava tipos)**: resolvido. A função recusa `bool`, `None` e listas de forma
  explícita e devolve `Decimal`. Conferi também que `NaN` e `Infinity` são recusados (`finite_number`) e que `sNaN`
  vira "percentual inválido".
- **m3 (`# type: ignore` em `carregar_tabela`)**: resolvido. A função valida item a item com `_validar_item`, que
  guarda o índice `vigencias[i]` na mensagem, e o ignore saiu.
- **m4 (`regra_vencimento`)**: resolvido. `mes` é calculado uma vez, e a condição ficou
  `not (INICIO_SEM_NEGOCIO_NO_VENCIMENTO <= mes < INICIO_VENCIMENTO_SEXTA)`.

Ruff, ruff format e mypy strict passam, e todos os testes da tarefa passam. As regras continuam puras por data, sem
relógio do sistema e sem acesso a dados, então não há risco de lookahead. A suíte inteira tem 5 falhas, todas no
Vault real e causadas por fatores externos a esta tarefa (ver "Verificações executadas").

Nenhum problema crítico ou maior. Restam cinco menores. Quatro são de higiene, e o m5 fecha uma brecha latente de imutabilidade. Nenhum muda o comportamento atual.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/regras/vigencia.py` (novo, 209 l.) | ✅ | m1, m5 |
| `src/mercado/regras/custos.py` (novo, 99 l.) | ✅ | — |
| `src/mercado/regras/tributacao.py` (novo, 120 l.) | ✅ | — |
| `src/mercado/regras/opcoes.py` (+112 l., 221 l.) | ✅ | m2 |
| `src/mercado/regras/__init__.py` (docstring) | ✅ | — |
| `config/regras/custos.yaml` (novo) | ✅ | — (as escolhas "?" estão em PENDENCIAS) |
| `config/regras/tributacao.yaml` (novo) | ✅ | — |
| `docs/custos-e-tributacao.md` | ✅ | — |
| `tests/unit/regras/test_vigencia.py` (novo) | ✅ | — |
| `tests/unit/regras/test_custos.py` (novo) | ✅ | — |
| `tests/unit/regras/test_tributacao.py` (novo) | ✅ | — |
| `tests/unit/regras/test_regras_opcoes.py` | ✅ | — |
| `tests/integracao/backtest/test_regras_configs_reais.py` (novo) | ✅ | — |
| `tasks/prd-backtest/memory/task_1.md`, `1_task.md`, `tasks.md`, `memory/MEMORY.md` | ✅ | m4 |
| `tasks/PENDENCIAS.md` | ✅ | m3 (as linhas `memoria-vault #7` do mesmo diff não são desta tarefa) |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**m1. A mensagem e a docstring de `Percentual` dizem "texto", mas a função aceita `int` e `Decimal`**
(`vigencia.py:78-86`). `_fracao_de_percentual(7)` devolve 0,07, e `_fracao_de_percentual(Decimal("15"))` devolve
0,15. Por isso `pct: 15` sem aspas é aceito no YAML, embora o cabeçalho dos dois YAML e a docstring digam "texto
entre aspas". O resultado é exato, então não há bug, mas o contrato escrito e o executado divergem, e a mensagem
"percentual precisa ser texto" fica enganosa para quem lê a validação. Correção, uma das duas:
(a) aceitar só `str`, com `if not isinstance(valor, str): raise ValueError(...)`. O dump já emite `str`, então o
round-trip continua funcionando.
(b) manter o comportamento e dizer a verdade: mensagem "percentual precisa ser texto ou inteiro" e docstring
"texto (ou inteiro) em %".

**m2. `_epoca` normaliza o mês de novo** (`opcoes.py:154-156` e `:166`). `regra_vencimento` já passa
`mes = vencimento.replace(day=1)`, e `_epoca` faz `mes.replace(day=1)` outra vez. O resíduo é inofensivo: a
docstring diz que qualquer dia serve, e `vencimento_padrao` chama `_epoca(nominal)` com um dia que não é o
primeiro. Correção: chamar `_epoca(vencimento)` em `regra_vencimento` e manter `mes` só para a comparação de
`negocia_no_vencimento`. Também vale renomear o parâmetro de `_epoca` para `d`, porque ele não precisa ser o
primeiro dia do mês.

**m3. A pendência das falhas do Vault usa a etiqueta `[backtest #1]`** (`tasks/PENDENCIAS.md`, última linha). O
formato combinado é `[prd-backtest #1]`, como no item anterior da mesma tarefa. Correção: trocar a etiqueta, para
que filtros por `prd-backtest` encontrem o item.

**m4. A memória ainda chama de "API final" a API da rodada 2** (`memory/task_1.md`, seção "Correções da review
thermo-nuclear (2026-10-11)", linhas 72-76). Ela cita `TypeAdapter(list[modelo])` e `exigir_chaves(Literal)`, que a
rodada 4 removeu. A seção da rodada 4 corrige isso no fim, mas quem lê de cima para baixo encontra primeiro a
versão velha marcada como "final". Correção: trocar "API final (substitui as funções de módulo citadas acima)" por
"API da rodada 2 (ver correções das rodadas 3 e 4 abaixo)", ou consolidar a API atual em "Decisoes Importantes".

**m5. `TabelaVigencias` é mutável, e a tabela em `@cache` ainda pode ser corrompida por outra porta**
(`vigencia.py:170-183`). A rodada 3 fechou a mutação dos mapas porque `tabela_custos_padrao()` e
`tabela_tributacao_padrao()` ficam em `@cache` para o processo inteiro. Mas a classe que guarda as vigências tem
atributos públicos graváveis. Conferi em runtime que `tabela_custos_padrao().vigencias = ()` funciona, e a partir
daí `custo(...)` passa a levantar `LookupError` para qualquer data. Também dá para trocar `vigencias` por uma tupla
que nunca passou por `validar_vigencias`. Hoje nada faz isso, por isso o problema é menor, mas é o mesmo invariante
("tabela carregada uma vez e imutável") com uma brecha a mais. Correção: transformar a classe em
`@dataclass(frozen=True, slots=True)` com `vigencias: tuple[V, ...]` e `arquivo: Path | None = None`, rodando
`validar_vigencias(self.vigencias)` em `__post_init__`. Quem passa uma lista converte com `tuple(...)` antes, e só
`carregar_tabela` e os testes fazem isso. Teste: atribuir `tabela.vigencias` precisa levantar
`FrozenInstanceError`.

Limitação conhecida, registrada e sem ação: `hash()` dos modelos frozen levanta `TypeError` (mapas
`MappingProxyType`/`dict` internos). Nada faz hash das regras.

## ✅ Pontos positivos

- O round-trip agora é uma propriedade testada com as tabelas reais, e não só com modelos de brinquedo. A chave
  `*_pct` e a unidade andam juntas nos dois sentidos.
- `MapaCompleto()` deixou impossível ter um tipo de chave desencontrado do `Literal`, e a fiação de pydantic ficou
  contida num único metadado, em vez de espalhada pelos modelos.
- `vigencia.py` continua dono do conceito "tabela com vigência". `custos.py` e `tributacao.py` são declarativos,
  cada um com o modelo da vigência e uma consulta. Os arquivos ficam entre 99 e 221 linhas, longe de 1k.
- O índice `vigencias[i]` nos erros de carga foi uma melhoria que a review não pediu e que ajuda quem edita o YAML.
- A regra de opções foi conferida contra o DATVEN e o COTAHIST reais, e as inferências "?" estão documentadas no
  YAML, no doc e em `PENDENCIAS.md`.
- Os três critérios de sucesso estão cobertos na unidade e na integração com as configs reais.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (regras puras por data; sem relógio; "até hoje" = vigência aberta) |
| Techspec e ADRs | ✅ (regras em `mercado.regras` + `config/regras/`; exercício antecipado fica para a 5.5, registrado) |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida; sem wrapper, cast ou ramificação ad hoc; arquivos pequenos) |
| Qualidade do código Python | ✅ (menores m1 e m2) |
| Segurança | ✅ (`yaml.safe_load`; `extra="forbid"`; sem credenciais) |
| Testes | ✅ (tarefa verde; 5 falhas externas no Vault real, ver abaixo) |

## Verificações executadas

- `uv run pytest -q -p no:cacheprovider`: **1822 passed, 5 failed, 35 deselected** em 365,33 s (exit 1). As 5
  falhas são `tests/integracao/vault/test_vault_materializar_temporal.py::test_vault_real_materializa` e
  `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]`,
  todas com `VazamentoNaCopia: 00-mapa.md: 'drawdown'; risco/mapa-risco.md: 'drawdown'`. Conferi que vêm de fora
  da tarefa:
  - o Lote `knowledge/_lotes/risco-001` está em staging, foi gravado às 01:37 por um run de curadoria e é ignorado
    pelo git (`.gitignore:17: knowledge/_lotes/*`);
  - nem `src/mercado/vault` nem `tests/integracao/vault` importam `regras.custos`, `regras.tributacao`,
    `regras.vigencia` ou `regras.opcoes` (conferido com grep);
  - `knowledge/_lotes/risco-001/drawdown.md` existe no staging, conferido;
  - como `knowledge/_lotes/*` é ignorado pelo git, um checkout limpo da árvore que vai para o commit não tem o
    Lote. As falhas só aparecem neste ambiente local;
  - a pendência está registrada em `tasks/PENDENCIAS.md`, e aprovar ou rejeitar o Lote é decisão do usuário.
- `uv run ruff check src tests`: All checks passed!
- `uv run ruff format --check src tests`: 224 files already formatted.
- `uv run mypy src`: Success: no issues found in 85 source files.
- Conferências em runtime:
  - `Percentual`: "NaN" e "Infinity" são recusados; "sNaN" dá "percentual inválido"; 7 e `Decimal("15")` são
    aceitos como % (base do m1); "1e-3" vira 0,00001 e volta como "0.001".
  - O dump JSON de `regras_ir(2020-01-01)` e da taxa à vista volta em % sob as chaves do YAML.
  - `hash(regras)` levanta `TypeError` (limitação conhecida).
  - `tabela_custos_padrao().vigencias = ()` é aceito (base do m5).
- Leitura completa de `vigencia.py`, `custos.py`, `tributacao.py`, do diff de `opcoes.py`, dos dois YAML, de todos os
  testes novos e alterados, da memória, da verificação (rodadas 1-4), da techspec (componentes, custos e IR) e dos
  diffs de `docs/`, `PENDENCIAS.md`, `tasks.md` e `memory/MEMORY.md`.

## Recomendações

1. m1: decidir o contrato de entrada de `Percentual` (só texto, ou texto ou inteiro) e alinhar mensagem e docstring.
2. m5: congelar `TabelaVigencias` (dataclass frozen), de preferência antes da Tarefa 2, que passa a consumir as
   tabelas em `@cache`.
3. m2–m4: aplicar quando a próxima tarefa tocar `mercado.regras` ou a memória. Nenhum bloqueia as Tarefas 2–5.
4. Fora do escopo: o usuário precisa revisar o Lote `risco-001` para a suíte inteira voltar a ficar verde
   (pendência já registrada).

## Veredito

**APPROVED.** O maior da rodada 3 (round-trip de `Percentual`) foi corrigido com testes nas tabelas reais, e os
quatro menores também entraram. Não há problema crítico nem maior. A Approval Bar thermo-nuclear está atendida: não
há regressão estrutural, simplificação evidente perdida, arquivo grande, ramificação ad hoc, abstração mágica ou
vazamento de camada. Os cinco menores restantes são de higiene ou fecham uma brecha latente (m5). As 5 falhas da suíte vêm do Lote de curadoria em
staging, fora desta tarefa, e já estão em pendência.
