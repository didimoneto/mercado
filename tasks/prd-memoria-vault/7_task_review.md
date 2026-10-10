# Review: Task 7 - Núcleo v1 do Vault (~150 notas aprovadas)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-10
**Task file**: 7_task.md
**Status**: APPROVED WITH OBSERVATIONS
**Rodada**: 4

## Resumo

A rodada 4 trata os dois menores da rodada 3:
- **m1 da rodada 3 (`ordem_do_rotulo`)**: a função agora barra `²` e `٣` com `isascii()`/`isdecimal()` antes do
  `int`. Também confirma o resultado pela volta em `rotulo_da_avaliacao`, que rejeita `-1`, `-02`, `-0`, `-`, `x3` e
  datas diferentes, sempre com a mensagem "não é de uma avaliação". O teste de ida e volta cobre esses casos
  (`test_vault_avaliacao.py:132-151`).
- **m2 da rodada 3 (asserção do total)**: `test_cli_topicos_no_vault_real` calcula o esperado com
  `progresso(...).total < META_NOTAS` e exige `== 1` enquanto falta e `== 0` quando a meta foi atingida
  (`test_vault_nucleo_real.py:179-181`).

Reli todo o diff da task com o contexto completo: `topicos.py`, `nucleo.py`, `avaliacao.py`, `cli.py`, os testes,
`pyproject.toml` e os documentos. Rodei a suíte, o ruff, o format, o mypy e `mercado vault topicos`, e todos
passaram. A Approval Bar thermo-nuclear está atendida:
- nenhuma regressão estrutural;
- nenhuma simplificação drástica visível que tenha ficado de fora;
- nenhum arquivo passou de 1k linhas (`topicos.py` 218, `nucleo.py` 130, `cli.py` 424, `avaliacao.py` 515);
- nenhum ramo ad hoc novo em fluxo existente;
- nenhum helper duplicado (`rotulo_da_avaliacao` é a única fonte do formato).

Sobram dois menores, sem bloqueio. Os critérios de sucesso de fundo dependem do usuário: 150 notas aprovadas, o
Banco de perguntas aprovado, a avaliação final e a concordância do juiz. Eles estão registrados no `PENDENCIAS.md`
e no portão `-m nucleo`.

## Arquivos revisados
| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/vault/topicos.py` (novo, 218 l.) | ✅ | — |
| `src/mercado/vault/nucleo.py` (novo, 130 l.) | ✅ | — |
| `src/mercado/vault/avaliacao.py` (`rotulo_da_avaliacao`, `ordem_do_rotulo`) | ✅ | m1 |
| `src/mercado/cli.py` (`vault topicos`, 424 l.) | ✅ | — |
| `src/mercado/vault/__init__.py` | ✅ | — |
| `knowledge/_config/topicos.yaml` (rascunho, nenhuma lista aprovada) | ✅ | pendência do usuário |
| `pyproject.toml` (marcador `nucleo` fora da suíte padrão) | ✅ | — |
| `tests/unit/vault/test_vault_topicos.py` | ✅ | — |
| `tests/unit/vault/test_vault_nucleo.py` | ✅ | — |
| `tests/unit/vault/test_vault_avaliacao.py` (ida e volta do rótulo) | ✅ | — |
| `tests/integracao/vault/test_vault_nucleo_real.py` | ✅ | — |
| `tests/integracao/vault/test_vault_nucleo_metas.py` | ✅ | — |
| `techspec.md`, `tasks.md`, `7_task.md`, `MEMORY.md`, `PENDENCIAS.md` | ✅ | m2 |

## Problemas encontrados

### 🔴 Críticos
Nenhum.

### 🟡 Maiores
Nenhum.

### 🟢 Menores

**m1. A condição de `ordem_do_rotulo` cabe numa linha só, mas fica densa (`avaliacao.py:211-212`).** A linha
junta quatro testes, um walrus e um comentário no fim. O `>= 1` só existe para que `-0` não caia no `ValueError`
de `rotulo_da_avaliacao`, que tem outra mensagem, e isso não fica claro na leitura. O comportamento está certo e
testado; o problema é só de legibilidade. Correção opcional: um `fullmatch` deixa o formato explícito e tira os
quatro testes.
```python
_SUFIXO = re.compile(r"-([2-9]|[1-9]\d+)")

def ordem_do_rotulo(rotulo: str, d: date) -> int:
    base = d.isoformat()
    sufixo = rotulo.removeprefix(base) if rotulo.startswith(base) else None
    if sufixo == "":
        return 1
    if sufixo is not None and (m := _SUFIXO.fullmatch(sufixo)):
        return int(m.group(1))
    raise ValueError(f"rótulo {rotulo!r} não é de uma avaliação com D = {base}")
```

**m2. `status: completed` e `[x] 7.0` com a meta da task não atingida (`7_task.md:3`, `tasks.md:23`).** As
subtarefas 7.1 a 7.6 estão em aberto, e todos os critérios de sucesso estão pendentes: 0 de 150 notas, 0 Lotes e a
avaliação não rodada. O `tasks.md` explica isso na própria linha, mas o frontmatter do `7_task.md` diz só
`completed`, e quem filtra por status (outra etapa do workflow, por exemplo) vê a task como encerrada. Correção:
acrescentar ao `7_task.md` uma linha como `> Código pronto; meta do núcleo v1 pendente do usuário (portão
`uv run pytest -m nucleo`, `tasks/PENDENCIAS.md`)`, ou usar um status intermediário, se o workflow aceitar.

## ✅ Pontos positivos
- `ordem_do_rotulo` agora é o inverso exato de `rotulo_da_avaliacao`. O portão ordena as avaliações pelo rótulo
  gravado, sem depender do mtime, e o teste cobre sufixos Unicode, zeros à esquerda e datas diferentes.
- A asserção da CLI ficou exata nos dois estados: falta a meta ou a meta foi atingida.
- Continuam valendo os pontos das rodadas anteriores:
  - `PedidoDeLote` é um tipo único para as 13 listas, e `pedidos()` dá uma tupla em ordem fixa;
  - `ProgressoArea` é um modelo único para as áreas e os Casos, e `Progresso.faltas()` é a única fonte da saída;
  - `campos_atemporais()` é polimórfico, sem `isinstance` no checador;
  - a lista de tópicos fica em `_config/`, e um teste confirma que ela nunca chega à cópia materializada. A
    materialização foi testada em 2012, 2015, 2020 e hoje, com os 14 Casos planejados sintéticos (ADR 0008 e
    0009);
  - nada foi aprovado em nome do usuário: as 13 listas estão `aprovada_por_usuario: false`, e o Banco tem 0
    perguntas aprovadas;
  - `yaml.safe_load` e nenhum agente novo.

## Conformidade
| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ |
| Qualidade do código Python | ✅ (m1 menor) |
| Segurança | ✅ |
| Testes | ✅ |
| Critérios de sucesso da task | ⚠️ dependem do usuário: 0 de 150 notas; Banco e avaliação pendentes; portão `-m nucleo` (m2) |

## Verificações executadas
- `uv run pytest -q`: 1578 passed, 24 deselected em 273,95 s (exit 0).
- `uv run ruff check src tests`: All checks passed.
- `uv run ruff format --check src tests`: 197 files already formatted.
- `uv run mypy`: Success, no issues found in 74 source files.
- `uv run mercado vault topicos`: exit 0.
  - Mostra as 13 listas como "NÃO aprovada", cada uma com o comando do Lote.
  - O Lote de Casos é pedido em `macro`, com a área e a data candidata de cada Caso.
  - O bloco `Núcleo v1:` mostra o total uma vez (`0 de 150 notas aprovadas`) e as 12 faltas de área. Não acusa
    mapa ausente.
- `rotulo_da_avaliacao` e `ordem_do_rotulo` são usados só em `reservar_rotulo` e no portão `-m nucleo`. Não
  encontrei nenhuma cópia do formato do rótulo em outro lugar.
- `-m llm` e `-m nucleo` não foram rodados. O portão falha de propósito até a meta ser atingida.

## Recomendações
1. Opcional: deixar `ordem_do_rotulo` mais legível (m1) e explicitar no `7_task.md` que a meta está pendente (m2).
2. Usuário: seguir as pendências `[memoria-vault #7]` do `tasks/PENDENCIAS.md`. No fim, `uv run pytest -m nucleo`
   passando é a confirmação de que a meta foi atingida.

## Veredito
**APPROVED WITH OBSERVATIONS.** Não há problema crítico nem maior, e a Approval Bar thermo-nuclear está atendida.
Os dois menores da rodada 3 foram resolvidos sem acrescentar complexidade. Os dois menores que sobram são de
legibilidade e de clareza de status. A meta de fundo do núcleo v1 continua como pendência do usuário.
