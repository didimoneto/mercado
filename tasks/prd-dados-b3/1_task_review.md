# Review: Task 1 - Esqueleto do projeto e armazém de brutos

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-09
**Task file**: 1_task.md
**Status**: APPROVED
**Rodada de review**: 4

## Resumo

Esta rodada confere as três correções menores pedidas na rodada 3 e revê de novo todo o working tree não commitado (código, testes, config, memória e arquivos de controle da task). As três foram aplicadas, e a do m1 foi a estrutural sugerida:

- **m1 (`tem_ok` com noção de "ok" diferente da de `obter`)**: `tem_ok` virou `_ultimo_ok(...)` + `_vale_no_disco(...)`, a mesma conferência de `obter`. O SQL duplicado sumiu. O teste agora afirma `not tem_ok(...)` depois do `unlink` (`test_tem_ok_recebe_os_argumentos_de_obter_e_confere_o_disco`). A docstring e o `MEMORY.md` foram ajustados.
- **m2 (dupla leitura do cache)**: `_conferir_com_disco` devolve `Conferencia` (`DIVERGE`/`CACHE`/`SHA256`) junto com o mtime do único `stat`. O upsert só acontece quando a conferência foi pelo sha256, e a comparação com o cache existe num único lugar. `cache_disco.bytes` saiu, e o tamanho vem de `downloads.bytes`. O teste `test_conferencia_por_cache_nao_regrava_o_cache` prova que o caminho rápido não escreve nada.
- **m3 (`memory/task_1.md` desatualizada)**: o item de idempotência das "Decisoes Importantes" foi reescrito e reflete o estado atual (invariante de caminho com `ValueError`, conferência tamanho+mtime via `cache_disco`, `tem_ok` com a mesma conferência).

Resultado das verificações: 119 testes passam, ruff, format e mypy strict estão limpos, o lock está consistente e a CLI responde. Não existe `data/mercado.duckdb` de desenvolvimento, então a mudança de esquema do `cache_disco` não deixa banco quebrado.

Approval Bar thermo-nuclear: **atendida**.

- O maior arquivo de código tem 347 linhas (`armazem.py`).
- Não há espaguete, wrappers vazios ou lógica fora da camada.
- A rodada 3 apagou conceitos (o SQL próprio de `tem_ok`, a segunda leitura do cache e uma coluna redundante) em vez de só mudá-los de lugar.

Resta só um menor cosmético, que não bloqueia.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `pyproject.toml`, `uv.lock` | ✅ | — |
| `.gitignore`, `.python-version` | ✅ | — |
| `config/dados.yaml` | ✅ | — |
| `src/mercado/config.py` | ✅ | — |
| `src/mercado/regras/__init__.py` | ✅ | — |
| `src/mercado/carga.py` | ✅ | — |
| `src/mercado/cli.py` | ✅ | — |
| `src/mercado/raw/http.py` | ✅ | — |
| `src/mercado/raw/armazem.py` | ⚠️ | 1 menor (m1, enum interno exposto e opcionalidade do mtime) |
| `src/mercado/raw/extracao.py` | ✅ | — |
| `tests/unit/**`, `tests/integracao/**` | ✅ | — |
| `tasks/prd-dados-b3/memory/MEMORY.md`, `memory/task_1.md` | ✅ | — |
| `tasks/prd-dados-b3/1_task.md`, `tasks.md`, `1_task_verification.md` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**m1. `Conferencia` é pública, mas só serve de detalhe interno, e `mtime_ns` é opcional sem necessidade** (`src/mercado/raw/armazem.py:112-122`, `268-297`)

- `Conferencia` não aparece em nenhuma assinatura pública do `Armazem`. Exportada sem prefixo `_`, ela sugere um contrato que não existe. `_ResultadoConferencia`, que a acompanha, já é privada.
- `_ResultadoConferencia.mtime_ns: int | None` obriga `_vale_no_disco` a checar `mtime_ns is not None` no ramo `SHA256`, onde o valor nunca é `None`. O ramo `DIVERGE` com o arquivo presente devolve um mtime que ninguém usa.
- Correção, sem mudar o comportamento:
  - renomear para `_Conferencia`;
  - devolver o mtime só onde ele tem uso, por exemplo:

    ```python
    def _conferir_com_disco(self, linha: LinhaManifesto) -> tuple[_Conferencia, int]:
        ...  # FileNotFoundError -> (_Conferencia.DIVERGE, 0)
    ```

    ou manter `int | None` com `None` sempre que for `DIVERGE`.
- Não bloqueia: o código é legível e está coberto por testes.

## ✅ Pontos positivos

- `tem_ok` e `obter` compartilham as mesmas três peças (`_caminho_relativo`, `_ultimo_ok`, `_vale_no_disco`). A regra "o bruto vale?" existe num único lugar, e `Fonte.pendentes` (Tarefa 2.0) não tem como divergir de `obter`.
- O enum de três estados torna explícita a única transição que escreve no cache (`SHA256`). O `stat` feito antes de ler o conteúdo evita guardar um mtime de um arquivo que mudou durante a leitura, e a docstring explica o porquê.
- O manifesto continua só de inserção (`test_manifesto_so_recebe_insercoes`), e o único estado mutável é um cache descartável e documentado.
- Os testes novos medem efeitos observáveis (número de chamadas a `_sha256`, gravações no cache, pedidos HTTP) em vez de detalhes de implementação.
- A suíte segue determinista e offline, com relógio e transporte injetados, uma propriedade hypothesis contra escrita fora do destino e integração com servidor HTTP local e ZIP aninhado `.itr`.
- `memory/task_1.md` mantém o histórico das rodadas separado das "Decisoes Importantes", que agora refletem o código.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (não há leitura por D nesta task. O bruto é imutável, o manifesto só recebe inserções, a cópia datada usa `FUSO_B3` e o relógio é injetável) |
| Techspec e ADRs | ✅ (`cache_disco` é um acréscimo compatível. `extracao.py` separado foi aceito na rodada 1) |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida. O m1 é cosmético) |
| Qualidade do código Python | ✅ (mypy strict, pydantic `frozen`/`extra=forbid`, sem `except` genérico, constantes nomeadas) |
| Segurança | ✅ (recusa traversal, links, duplicatas, bomba, estouro do limite real de bytes e colisões em qualquer ordem. O download é atômico) |
| Testes | ✅ (119 testes, com hypothesis e integração) |

## Verificações executadas

- `uv run pytest -q`: **119 passed in 4.98s**
- `uv run ruff check .`: All checks passed!
- `uv run ruff format --check src tests`: 15 files already formatted
- `uv run mypy src` (strict): Success: no issues found in 9 source files
- `uv lock --check`: Resolved 69 packages (consistente)
- `uv run mercado --help`: exit 0. `uv run mercado dados --help` lista carregar, atualizar, qualidade e consultar.
- `ls data/`: o diretório não existe, então não há banco de desenvolvimento com o esquema antigo de `cache_disco`.
- `-m llm` e `-m rede`: não executados, porque a task não exige.

## Recomendações

1. m1 (opcional): tornar `Conferencia` privada e tirar a opcionalidade de `mtime_ns`.
2. Tarefa 2.0: conferir a API do polars 2.x antes do primeiro uso. Isso já está registrado em `MEMORY.md`, porque o Context7 estava indisponível nesta task.

## Veredito

**APPROVED.**

- As correções da rodada 3 foram aplicadas e verificadas.
- Todos os critérios de sucesso da task são atendidos.
- Não há problema crítico nem maior.
- A Approval Bar thermo-nuclear está satisfeita.

O único menor restante é cosmético e não bloqueia.
