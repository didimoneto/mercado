# Review: Task 4 - Executor headless do Claude Code e Claude falso para testes

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-10
**Task file**: 4_task.md
**Status**: APPROVED
**Rodada**: 4. Histórico:
- rodada 1: APPROVED WITH OBSERVATIONS, com 1 problema maior e 8 menores;
- rodada 2: APPROVED, com 5 menores e nits;
- rodada 3: APPROVED, com 5 menores.

## Resumo

Nesta rodada li de novo, por inteiro, todos os arquivos da tarefa no working tree:
- `src/mercado/llm/`;
- `src/mercado/config.py`;
- `tests/conftest.py`, `tests/fakes/`, `tests/unit/llm/`, `tests/integracao/llm/`, `tests/llm/` e
  `tests/fixtures/claude/`;
- os artefatos em `tasks/`: techspec, MEMORY, PENDENCIAS, `tasks.md`, `4_task.md` e verification.

Também conferi como ficaram as observações da rodada 3:

1. **O laço morto sob o `flock` saiu.** `reservar_numero` agora é uma função pública de módulo
   (`claude.py:322-339`). Ela faz um único `open("x")`, com um comentário que afirma a invariante.
2. **`Execucao` usa `kw_only=True`.** Todas as construções agora usam nomes, tanto em `claude.py:251,258,262` quanto
   em `_execucao` no teste.
3. **O campo `RespostaClaude.uso` está documentado.** O docstring diz que o uso é só da última tentativa e que o total
   de uma chamada é a soma das linhas no `.jsonl` (`claude.py:78-80`). `duracao` e `log_path` também ganharam
   docstring.
4. **O teste de concorrência não usa mais membro privado.** Ele chama `reservar_numero` (`test_llm_claude.py:498`),
   e um teste novo cobre a numeração entre sistemas diferentes (`007-juiz` → `008-curador`).
5. **`_matar_grupo` documenta o caso teórico de reuso do PGID** (`claude.py:268-269`).

Suíte, ruff, format e mypy (de `src` e dos arquivos de teste da tarefa) estão verdes.

A Approval Bar thermo-nuclear está atendida:
- nenhuma regressão estrutural;
- nenhum arquivo perto de 1k linhas (o de produção tem 445, o maior de teste tem 610);
- nenhum ramo ad-hoc;
- nenhum wrapper ou cast sem motivo;
- o laço de `rodar` é linear e a decisão de repetir fica num lugar só;
- as fronteiras estão explícitas: `Execucao` → `SaidaInterpretada` → `RespostaClaude`, falha como dado e `ValueError`
  para erro de quem chama.

Não encontrei nenhum "code judo" que deixasse o desenho muito mais simples. A cópia por reflexão em
`RespostaClaude.de_saida` foi a única coisa que examinei de novo. Herança ou composição não removeriam o passo de
conversão e mudariam a API que a Tarefa 5.0 vai usar, então o desenho atual continua sendo o mais direto.

Sobram só observações menores, e nenhuma delas bloqueia.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/llm/claude.py` (445 linhas, novo) | ✅ | 2 menores |
| `src/mercado/llm/__init__.py` (novo) | ✅ | — |
| `src/mercado/config.py` (`VARIAVEL_CLAUDE_BIN`) | ✅ | — |
| `tests/fakes/claude_fake.py` (161 linhas, novo) | ✅ | 1 menor (só observação) |
| `tests/conftest.py` (novo) | ✅ | — |
| `tests/unit/llm/test_llm_claude.py` (610 linhas, novo) | ✅ | — |
| `tests/integracao/llm/test_llm_claude_fake.py` (novo) | ✅ | — |
| `tests/llm/test_llm_claude_restricted.py` (novo, `-m llm`) | ✅ | — |
| `tests/fixtures/claude/saida_real_restricted.json` (novo) | ✅ | caminhos anonimizados, sem chaves |
| `tasks/prd-memoria-vault/techspec.md` | ✅ | 1 menor (esboço da interface) |
| `tasks/prd-memoria-vault/memory/*`, `tasks.md`, `4_task.md`, `4_task_verification.md`, `tasks/PENDENCIAS.md` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

1. **O número mágico 500 está duplicado e há um corte de cauda que não usa `_cauda`** (`claude.py:207` e
   `claude.py:305`). O detalhe de `is_error` usa `str(objeto.get("result", ""))[-500:]`, e `_cauda(texto, n=500)` faz
   a mesma coisa para stderr e stdout. São dois lugares que precisam mudar juntos.
   **Correção:** criar a constante `_CAUDA_ERRO = 500`, fazer `_cauda(texto: str) -> str` usá-la e trocar a linha
   207 por `detalhe = _cauda(str(objeto.get("result", "")))`.

2. **A numeração conta qualquer arquivo de `dir_log` que comece com dígitos e hífen** (`claude.py:67`,
   `_LOG_NUMERADO = re.compile(r"(\d+)-")`). Exemplo: um chamador da Tarefa 5.0 põe em `dir_log` o `arquivo_uso`, ou
   um relatório com nome datado como `2026-10-10-relatorio.md`. A próxima chamada passa a ser a 2027, e os logs
   deixam de ser sequenciais. O nome que o próprio executor grava é bem definido.
   **Correção:** usar `_LOG_NUMERADO = re.compile(r"(\d{3,})-.+-t\d+\.log")`, com `fullmatch` em
   `reservar_numero`, e acrescentar um teste em que um `2026-x.md` no `dir_log` não mexe na numeração.

3. **O esboço Python da techspec ficou atrás da implementação** (`techspec.md:72-75`). A prosa da linha 78 já cita
   `[--model M]`. O bloco de código, porém, não mostra:
   - o construtor `ExecutorClaude(dir_log, arquivo_uso, *, binario=None)`;
   - o parâmetro `modelo`;
   - os campos de `RespostaClaude` (`tentativas`, `erro`, `permissoes_negadas`, `ok`).

   A Tarefa 5.0 vai ler esse bloco como contrato.
   **Correção:** atualizar o esboço com a assinatura real e uma linha com os campos de `RespostaClaude`.

4. **O estado do roteiro do falso não tem trava** (`claude_fake.py:72-80`). Hoje nenhum teste roda o falso em
   paralelo, então isto é só uma observação. Se a Tarefa 5.0 paralelizar curador e verificador sobre um mesmo
   roteiro, duas chamadas podem ler o mesmo `.estado` e consumir o mesmo passo.
   **Correção (quando for preciso):** pôr `fcntl.flock` num `<roteiro>.lock` em volta de ler `.estado`, escolher o
   passo e gravar.

### Observação de segurança (não conta contra a tarefa)

- O filho herda o ambiente inteiro (`CLAUDECODE`, `CLAUDE_CODE_*`). Isso continua registrado em
  `tasks/PENDENCIAS.md` (`[memoria-vault #4]`) para o usuário decidir. A correção é mecânica:
  - passar `env=` ao `Popen` sem as variáveis retiradas;
  - acrescentar um teste em que o falso registra `os.environ`.

## ✅ Pontos positivos

- **As cinco observações da rodada 3 foram tratadas sem mudar comportamento.**
- **`reservar_numero` ficou pública, pura e pequena.** O `flock` é o mecanismo real, o `open("x")` só afirma a
  invariante e o docstring explica por que só o O_EXCL não basta.
- **A ordem de `rodar` está certa.** Toda validação acontece antes de qualquer efeito colateral: cwd, timeout, a
  `montar_comando` com os arquivos, o schema e os add-dirs. Só depois o executor cria diretórios e reserva o número.
  Um `ValueError` não deixa log órfão.
- **Timeout robusto.** O executor mata o grupo de processos e limita a espera pelos pipes. Os dois casos têm testes
  com netos reais, um no mesmo grupo e outro em sessão própria.
- **O falso é estrito.** Ele rejeita opções desconhecidas, imita o formato real (fixado por fixture capturada do CLI
  2.1.296) e cobre todos os cenários de erro que a tarefa pede.
- **O `logging` não vaza o prompt**, e um teste prova isso.
- **Arquivos coesos e bem abaixo de 1k linhas.**

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (não se aplica; o executor só repassa `cwd` e `add_dirs`) |
| Techspec e ADRs | ✅ (desvios documentados: schema em linha, stdin, timeout sem retry; esboço da interface desatualizado é menor) |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida) |
| Qualidade do código Python | ✅ (só o 500 duplicado e a regex permissiva, ambos menores) |
| Segurança | ✅ (`--restricted` por padrão, tools mínimos, `--strict-mcp-config`; a herança de ambiente está nas pendências) |
| Testes | ✅ (unidade, integração e `-m llm`; concorrência, `setsid`, logging e numeração entre sistemas cobertos) |

## Verificações executadas

| Comando | Resultado |
|---|---|
| `uv run pytest -q` | `898 passed, 5 deselected in 86.78s` (exit 0) |
| `uv run ruff check .` | `All checks passed!` |
| `uv run ruff format --check src tests` | `103 files already formatted` |
| `uv run mypy` | `Success: no issues found in 34 source files` |
| `MYPYPATH=tests:src uv run mypy --explicit-package-bases` nos 5 arquivos de teste da tarefa | `Success: no issues found in 5 source files` |

Também conferi com `git status`, `git diff` e `git check-ignore`:
- as mudanças são as da tarefa;
- `__pycache__/` está ignorado.

O `-m llm` não foi executado nesta revisão. Os campos de `RespostaClaude` que o teste real usa não mudaram desde a
última execução, que deu `4 passed` com 1 chamada real.

## Recomendações

1. Juntar o corte de cauda em `_cauda` com a constante `_CAUDA_ERRO`.
2. Deixar `_LOG_NUMERADO` mais estrita (só logs `NNN-<sistema>-tK.log`) e criar o teste correspondente.
3. Atualizar o esboço de `ExecutorClaude` e de `RespostaClaude` na techspec antes da Tarefa 5.0.
4. Quando a Tarefa 5.0 tiver chamadas em paralelo, pôr trava no estado do roteiro do falso.

## Veredito

**APPROVED.**
- Requisitos, critérios de sucesso e testes estão completos.
- A suíte, o lint e os tipos estão verdes.
- Não há problema crítico nem maior, e a Approval Bar thermo-nuclear está atendida.
- As quatro observações menores não bloqueiam e podem ser feitas junto com a Tarefa 5.0.
