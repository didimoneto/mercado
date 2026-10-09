# Review: Task 2 - Calendário de pregões e COTAHIST (preços e opções)

**Reviewer**: AI Code Reviewer (rodada 4)
**Date**: 2026-10-09
**Task file**: 2_task.md
**Status**: APPROVED WITH OBSERVATIONS

## Resumo

Esta é a rodada 4. Ela vem depois das correções da rodada 3 (M1, m1 e m2), e as três foram aplicadas como pedido:

- **M1**: `ler_cotahist` agora decide a codificação antes de ler, com `_eh_ascii(caminho)` em blocos de 16 MB. Um arquivo ASCII vai direto para `_ler`. Qualquer outro é transcodificado de latin-1 para `caminho.parent/.utf8-*/`, e `_ler` lê a cópia. `_ForaDoAscii`, `so_ascii` e `nao_ascii` saíram do código. O `except PolarsError` da contagem tem agora um destino só (`ErroLayout`). O teste novo `test_arquivo_ascii_e_lido_direto_sem_pasta_utf8` prova que um arquivo ASCII não cria o temporário. Os três testes de codificação continuam verdes: corpo, multibyte e cabeçalho.
- **m1**: o item de codificação de `docs/fontes-de-dados.md` agora diz latin-1 e cita A2012/A2014 com 0xC7.
- **m2**: `carregar_cotahist` faz `if not por_ano: return resumo`, e `ultimo = max(por_ano)` deixou de ser opcional. O laço tem uma condição de parada só.

Também revisei todo o diff da task de novo, lendo cada arquivo inteiro: `fontes/`, `regras/`, `tabelas/escrita.py`, o diff de `armazem.py` e o de `config.py`, os docs e os testes. Não há regressão estrutural, nenhum caminho de simplificação visível ficou para trás e nenhum arquivo passa de 500 linhas (o maior é `cotahist.py`, com 489). As regras de mercado estão inteiras em `mercado.regras`, e os vínculos por ISIN são ponto-no-tempo (`join_asof` backward, com o mapa vindo só de anos anteriores). Ficaram só duas observações menores, nenhuma bloqueante.

A suíte offline está verde (257 passed), e ruff, format, mypy e lock estão limpos.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/fontes/cotahist_layout.py` (203) | ✅ | — (M1 corrigido) |
| `src/mercado/fontes/cotahist.py` (489) | ✅ | — (m2 corrigido) |
| `src/mercado/fontes/__init__.py` (74) | ✅ | — |
| `src/mercado/tabelas/escrita.py` (109) | ✅ | — |
| `src/mercado/regras/{calendario,classes,lote,opcoes}.py` | ✅ | — |
| `src/mercado/regras/__init__.py` (diff) | ✅ | — |
| `src/mercado/raw/armazem.py` (diff: `ok_conferido`, `descartar_extracao`) | ✅ | — |
| `src/mercado/config.py` (diff: `parquet_dir`) | ✅ | m2 (follow-up fora do diff) |
| `config/feriados.yaml`, `config/regras/etfs_b3.yaml` | ✅ | pendências já registradas |
| `docs/fontes-de-dados.md` (diff) | ⚠️ | m1 |
| `techspec.md` (diff) | ✅ | — |
| `tests/unit/{fontes,regras,tabelas}/*`, `tests/unit/raw/test_armazem.py` | ✅ | — |
| `tests/integracao/test_cotahist_zip_para_parquet.py`, `tests/rede/*`, `tests/fixtures/cotahist/*` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**m1: `docs/fontes-de-dados.md`, item "[V] FATCOT observados", omite o lote de 1.000.000 que o código aceita por causa de um caso real.**

O item lista "1, 100 (opções de índice) e 1000 (FINAM/FINOR…)". Mas `regras/lote.py` documenta e aceita 1.000.000 (AZUL53 em 2026), e foi esse caso real que levou a escala para 10 casas e a `FATCOT_VALIDOS = 10**0..10**8`. O doc "verificado" fica, então, menos completo que o código.

Correção: acrescentar ao item "e 1.000.000 (AZUL53 em 2026; por isso preço em `Decimal(20, 10)` e lotes aceitos até 10^8)".

**m2: o bug de `data_dir` relativo, descoberto nesta task, só está registrado na memória da task (`memory/task_2.md`).**

O bug: com `carregar_config(data_dir=Path("data"))`, `raw/extracao.py` quebra em `relative_to`. Ele não está em `memory/MEMORY.md`, em nenhuma task (a 9.0, a CLI, vai receber `MERCADO_DATA` do ambiente) nem em `PENDENCIAS.md`, e pode se perder.

O bug é da Tarefa 1.0 e está fora do diff desta task, por isso não bloqueia. Mas a correção é de uma linha.

Correção: em `carregar_config`, normalizar com `data_dir.expanduser().resolve()` antes de montar o `Config`, com um teste que extrai um ZIP com `data_dir` relativo. No mínimo, registrar o follow-up em `memory/MEMORY.md` e em `9_task.md`.

## ✅ Pontos positivos

- M1 ficou exatamente no formato pedido. `_ler` tem um modo só, a codificação é decidida pelos bytes antes de qualquer passada do polars, e o arquivo ASCII (quase todos) é lido uma vez só. O temporário latin-1 fica dentro da pasta de extração, que `descartar_extracao` apaga.
- Há um teste com espião em `TemporaryDirectory` que prova o caminho rápido, sem depender de detalhe de implementação no disco.
- `carregar_cotahist` está linear e legível. Ele tem um laço, um caminho de acumulação do mapa ISIN pelo disco e um retorno antecipado sem brutos. Já serve para a carga incremental da 9.0.
- `escrever_tabelas` valida tudo antes de gravar e só troca os arquivos depois de gravar todos os temporários. A atomicidade e o limite dela estão documentados com honestidade.
- As regras estão centralizadas em `mercado.regras`, como expressões polars: `expr_classe`, `expr_codbdi_referencia`, `expr_estilo`, `expr_tipo`, `expr_eh_opcao_de_acao` e `expr_preco_por_unidade`. O `Calendario` recusa calendário inventado (`CalendarioIndisponivel`).
- A entrada é tratada como não confiável de ponta a ponta: tamanho de linha, tipos de registro, numéricos e datas estritos, trailer, período do nome do arquivo, FATCOT e registros repetidos ambíguos.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (vínculos asof backward testados; mapa ISIN só de anos anteriores) |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida: sem modo booleano, wrapper, arquivo > 1k ou ramo ad hoc) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q` → `257 passed, 1 deselected in 53.52s` (exit 0; o deselected é o teste `rede`).
- `uv run ruff check src tests` → `All checks passed!`
- `uv run ruff format --check src tests` → `34 files already formatted`
- `uv run mypy` → `Success: no issues found in 18 source files`
- `uv lock --check` → `Resolved 69 packages`
- `git status --short` / `git diff`: revisei todas as mudanças da task, lendo cada arquivo inteiro.
- `grep` em `docs/`, `techspec.md`, `PENDENCIAS.md` e `MEMORY.md`, que achou m1 e m2.
- `-m rede` não foi reexecutado (a verificação registrou `1 passed`), e `-m llm` não se aplica.

## Recomendações

1. m1: completar o item de FATCOT em `docs/fontes-de-dados.md` com o lote de 1.000.000.
2. m2: fazer `resolve()` no `data_dir` em `carregar_config`, com um teste, ou ao menos registrar o follow-up em `MEMORY.md` e `9_task.md`.

## Veredito

**APPROVED WITH OBSERVATIONS.** As correções da rodada 3 estão completas e testadas. Não há problemas críticos nem maiores, e a Approval Bar thermo-nuclear está atendida. As duas observações menores (completar o doc e registrar ou corrigir o bug de caminho relativo herdado da 1.0) não bloqueiam a task.
