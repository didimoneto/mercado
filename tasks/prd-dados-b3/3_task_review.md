# Review: Task 3 - Regras de liberação, tabelas Parquet e API BaseEm(D) com teste anti-lookahead

**Reviewer**: AI Code Reviewer (rodada 4)
**Date**: 2026-10-09
**Task file**: 3_task.md
**Status**: APPROVED

## Resumo

Quarta rodada. Revisei de novo todo o working tree da task, lendo os arquivos inteiros e não só o delta: fontes novas, diffs, testes e documentação.

As duas observações menores da rodada 3 foram aplicadas:

- **m1 (motivo da base não apta)**: `_estado_e_motivo(cfg)` só lê o estado e devolve `(estado, motivo)`. O construtor decide uma vez só: levanta `BaseNaoApta(motivo)` ou, com `permitir_nao_apta=True`, registra `log.warning(motivo)`. O motivo também fica exposto em `BaseEm.motivo_nao_apta`. O CLI `consultar` imprime esse motivo no lugar do aviso genérico. Um `estado.json` inválido já não se perde, e há testes para os três casos (apta=false, ausente, inválido) e para o CLI.
- **m2 (atributos mutáveis)**: `d`, `estado` e `motivo_nao_apta` viraram `@property` somente leitura. Há teste parametrizado provando que cada um levanta `AttributeError` ao ser reatribuído. O `NAO_LEITURA` do teste anti-lookahead inclui os três.

O contrato central não mudou e continua sólido:

- **Liberação**: `liberado_em` só existe em `mercado.regras.liberacao`.
- **Filtro antes do DuckDB**: cada relação é um `pyarrow.dataset` filtrado por `liberado_em <= D`.
- **Conexão travada**: sem acesso externo, sem varredura de variáveis Python e com a configuração bloqueada.
- **Versão vigente**: é escolhida por documento.
- **Registro**: é a única fonte de verdade para a escrita, a leitura e o teste de propriedade.

Nenhum arquivo passa de 1k linhas (o maior é `cotahist.py`, com 509). Não encontrei ramificação ad hoc, regra de mercado fora de `mercado.regras` nem *code judo* evidente deixado para trás. A Approval Bar thermo-nuclear está atendida. Restam dois pontos menores, que não bloqueiam.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/regras/liberacao.py` (novo, 80) | ✅ | — |
| `src/mercado/tabelas/schemas.py` (novo, 122) | ✅ | — |
| `src/mercado/tabelas/registro.py` (novo, 87) | ✅ | — |
| `src/mercado/tabelas/escrita.py` (diff, 118) | ✅ | — |
| `src/mercado/tabelas/__init__.py` (diff, docstring) | ✅ | — |
| `src/mercado/pit/base_em.py` (novo, 231) | ✅ | m1 |
| `src/mercado/qualidade/estado.py` (novo, 52) | ✅ | — |
| `src/mercado/fontes/cotahist.py` (diff, 509) | ✅ | — |
| `src/mercado/raw/armazem.py` (diff: `ResultadoDownload.carga_id`) | ✅ | — |
| `src/mercado/cli.py` (diff: `consultar`, 116) | ✅ | m1 |
| `src/mercado/config.py` (diff: `estado_path`) | ✅ | — |
| `src/mercado/regras/__init__.py` (diff, docstring) | ✅ | — |
| `pyproject.toml` (override mypy de pyarrow) | ✅ | — |
| `techspec.md`, `MEMORY.md`, `tasks.md`, `3_task.md`, `memory/task_3.md` | ✅ | — |
| `tests/unit/pit/test_base_em.py` (319) | ✅ | m2 |
| `tests/integracao/test_anti_lookahead.py`, `tests/integracao/test_cotahist_zip_para_parquet.py`, `tests/unit/{regras,tabelas,qualidade}/*`, `tests/unit/test_cli.py`, `tests/unit/raw/test_armazem.py`, `tests/unit/fontes/test_cotahist.py` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**m1: `src/mercado/cli.py` (`consultar`, linhas 103-104) com `src/mercado/pit/base_em.py` (linha 79): com `--permitir-nao-apta`, o motivo aparece duas vezes no stderr.**

O CLI não configura `logging`, então o `log.warning` do construtor de `BaseEm` cai no handler `logging.lastResort` e vai para o stderr. Logo depois, o CLI imprime o mesmo motivo com `typer.echo`. Reproduzido na base real:

```
$ uv run mercado dados consultar --em 2020-01-03 --permitir-nao-apta "select count(*) from precos"
base não apta: .../data/estado.json não existe (...) (permitir_nao_apta: resultado só para exploração)
aviso: base não apta: .../data/estado.json não existe (...); resultado só para exploração
```

Isso não é comportamento planejado: só acontece porque nenhum handler foi configurado (fora de uma carga, que instala um `FileHandler` pelo `log_da_carga`).

Correção: escolher um único canal. O mais direto é manter o `typer.echo` do CLI, que é a saída pensada para o usuário, e evitar o `lastResort`. Por exemplo, num callback do `app`:

```python
logging.getLogger("mercado").addHandler(logging.NullHandler())
```

Outra opção é configurar o logging do CLI (`logging.basicConfig(level=logging.WARNING, format="%(message)s")`) e remover o `typer.echo` de aviso.

Em qualquer das duas, vale um teste do CLI que afirme que o motivo aparece uma vez só, com `r.output.count("não existe") == 1`.

**m2: `tests/unit/pit/test_base_em.py` (`test_estado_invalido_e_recusado`, linhas ~198-207): a segunda metade repete o caso `"inválido"` de `test_permitir_nao_apta_expoe_e_loga_o_motivo`.**

As duas checam que, com `permitir_nao_apta=True`, `motivo_nao_apta` contém "inválido" e que o log registra o motivo. Isso é duplicação pequena e sem risco.

Correção: deixar `test_estado_invalido_e_recusado` só com a recusa (`pytest.raises(BaseNaoApta, match="inválido")`) e acrescentar `b.estado is None` ao caso parametrizado, como já fazem `test_base_sem_estado_e_recusada` e `test_base_nao_apta_e_recusada`.

## ✅ Pontos positivos

- **A correção de m1 separa "ler" de "decidir" de verdade.** `_estado_e_motivo` é pura em relação à flag, e o construtor testa `permitir_nao_apta` num único ponto. O motivo vira dado (`motivo_nao_apta`), e o CLI não precisa mais adivinhar o que aconteceu.
- **O invariante "D é fixo" está agora no tipo.** As propriedades somente leitura têm teste parametrizado.
- **O isolamento é estrutural.** O filtro de `pyarrow.dataset` vem antes do DuckDB, e a conexão é travada. Testes provam que `read_parquet`, `ATTACH`, `COPY`, `INSTALL`, `SET` e a varredura de variáveis Python falham.
- **O teste de propriedade é robusto.** Ele varre todo o `REGISTRO` nos 4 Splits, compara com uma referência em polars e tem "testes do teste" amarrados ao mecanismo: sem filtro e com versão errada, este afirmando exatamente 1 view adulterada.
- **O registro valida a si mesmo ao importar.** `Tabela.__post_init__` e `montar_registro` falham cedo. Escrita e leitura derivam tudo dele.
- **A escrita em lote é validada antes de gravar.** Ela usa temporários e `os.replace`, e o docstring diz com honestidade qual janela parcial ainda resta.
- **O `carga_id` vem do bruto.** Isso deixa a normalização determinística entre cargas.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ |
| Qualidade do código Python | ✅ (menor m1) |
| Segurança | ✅ |
| Testes | ✅ (menor m2) |

## Verificações executadas

| Comando | Resultado |
|---|---|
| `uv run pytest -q` | **391 passed, 1 deselected** em 73,4 s, exit 0 |
| `uv run ruff check src tests` | All checks passed! |
| `uv run ruff format --check src tests` | 46 files already formatted |
| `uv run mypy` | Success: no issues found in 25 source files |
| `uv run mercado dados consultar --em 2020-01-03 --permitir-nao-apta "select count(*) from precos"` | exit 0, 1.769.038 linhas; o motivo aparece 2x no stderr (m1) |

## Recomendações

1. m1: usar um único canal para o aviso de base não apta no CLI.
2. m2: remover a asserção duplicada em `test_estado_invalido_e_recusado`.
3. Os follow-ups de `memory/task_3.md` continuam válidos para tarefas futuras:
   - `_ler_lote_padrao` lê o Parquet direto;
   - definir a semântica de `opcoes(objeto)`: histórico até D ou cadeia em D;
   - reaproveitar uma instância de `BaseEm` por D no motor.

## Veredito

**APPROVED.** Não há problema crítico nem maior. As duas observações da rodada 3 foram resolvidas com testes, e a suíte, o ruff e o mypy passam. A Approval Bar thermo-nuclear está atendida. Restam dois pontos menores, que não bloqueiam.
