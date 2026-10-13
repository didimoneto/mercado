# Review: Task 8 - Prompt v001 e Rodadas da linha de base (rodada de review 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-13
**Task file**: 8_task.md
**Status**: APPROVED

## Resumo

Rodada 4 do review thermo-nuclear sobre o working tree não commitado da Tarefa 8.0, com as correções da rodada 3
aplicadas. Como nas rodadas anteriores, só a parte de código podia ser entregue sem o usuário: o modelo do prompt da
v001 (dado de pacote `src/mercado/analista/prompts/v001.md`), `mercado analista rascunhar-prompt`,
`mercado analista conferir-prompt`, o contrato das seções (`ler_secoes`/`montar`), `conferir_prompt` e a recusa de
prompt fora do contrato em `congelar_versao`. Aprovar o rascunho, congelar a v001, calibrar e rodar a linha de base
são decisões do usuário e estão em `tasks/PENDENCIAS.md` (`[prd-analista #8]`). Não existe `versoes/`, nenhuma tag e
nenhuma Rodada real. A nota no topo de `8_task.md` deixa claro que a meta da tarefa não foi atingida.

Os 5 menores da rodada 3 foram resolvidos:

- **n1 resolvido.** A checagem de temas dos checklists de opções virou a tabela `_TEMAS_DE_OPCOES` (tema → regex),
  com `IV` como palavra inteira (`\bIV\b|vol(atilidade)? implícita`). Um caso de mutação novo
  (`re.sub(r"\bIV\b", "vol", t)` → "não cobre IV") cobre o furo.
- **n2 resolvido.** `sem_checklist` saiu de `conferir_prompt`, e `_SECOES_DE_OPCOES` é derivado de
  `CHECKLIST_DO_INSTRUMENTO`.
- **n3 resolvido.** O Handoff do MEMORY e o Follow-up de `task_8.md` estão corrigidos, e há um item novo em
  `PENDENCIAS.md` que corrige a parte (b) do item anterior (só acréscimo).
- **n4 resolvido.** A asserção tautológica foi removida.
- **n5 resolvido.** `mercado analista conferir-prompt <arquivo>` existe (0/1/2), tem teste, e a PENDÊNCIA aponta para
  ele em vez do `python -c`.

Não há nenhum problema crítico nem maior. Ficam 2 menores de documentação.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/analista/prompt.py` (novo, 228 linhas) | ✅ | p2 |
| `src/mercado/analista/prompts/v001.md` (novo, dado do pacote) | ✅ | — |
| `src/mercado/analista/versao.py` (+8/−2, 384 linhas) | ✅ | — |
| `src/mercado/cli_analista.py` (+66, 370 linhas) | ✅ | — |
| `src/mercado/config.py` (+3) | ✅ | — |
| `prompts/analista/v001-rascunho.md` (novo, idêntico ao modelo) | ✅ | — |
| `tests/unit/analista/test_analista_prompt.py` (novo) | ✅ | — |
| `tests/integracao/analista/test_analista_prompt_cli.py` (novo) | ✅ | — |
| `tests/fixtures/prompt_analista.py` (novo) e testes de Versão/Rodada ajustados | ✅ | — |
| `tests/llm/test_llm_analista_prompt_v001.py` (novo, `-m llm`, não rodado) | ✅ | — |
| `tasks/prd-analista/memory/MEMORY.md`, `tasks/PENDENCIAS.md` | ✅ | — |
| `tasks/prd-analista/memory/task_8.md` | ⚠️ | p1 |
| `tasks/prd-analista/8_task.md`, `tasks.md` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

**p1. As seções de cima de `memory/task_8.md` ainda descrevem o primeiro desenho como se fosse o atual.**
- A linha 10 cita "`_SECOES_V001`: id, título, corpo" e `rascunho_v001()`.
- A linha 25 cita "`PROMPTS_ANALISTA` em `mercado.config`".
- As linhas 46-47, em "Arquivos e Superficies Afetadas", citam "`config.py` (`PROMPTS_ANALISTA`)" e só o comando
  `rascunhar-prompt`.

As três coisas foram apagadas nas rodadas 1 e 2, e a seção de arquivos não lista `src/mercado/analista/prompts/v001.md`,
`tests/fixtures/prompt_analista.py`, nem o comando `conferir-prompt`. As seções de correção, mais abaixo, contam a
história certa, mas quem lê só o começo (o handoff para o PRD `revisor`) recebe o desenho antigo.
Correção: reescrever as linhas 10, 25 e 46-47 para o estado atual: `MODELO_V001` como dado de pacote,
`RASCUNHO_V001_PADRAO`, os comandos `rascunhar-prompt` e `conferir-prompt`, e a fixture `prompt_secionado`.

**p2. Quebra de linha estranha no docstring do módulo (`prompt.py:24-31`).** O parágrafo de `conferir_prompt` foi
editado sem refazer a quebra de linha: há "ausência de\ndados); os\ntestes a rodam ..." e uma linha de 125
caracteres. Correção: refazer a quebra do parágrafo (até 120 colunas).

## ✅ Pontos positivos

- A fronteira entre os invariantes do código (`conferir_prompt`, que vale para toda Versão) e a redação da v001
  (teste só sobre o modelo e os rascunhos) está limpa e é provada por
  `test_conferir_prompt_aceita_redacao_reescrita_pelo_revisor`.
- `_TEMAS_DE_OPCOES` é uma tabela declarativa, sem ramos. `_SECOES_DE_OPCOES` é derivado, então um instrumento de
  opção novo entra na conferência mexendo em um lugar só.
- O texto do prompt tem uma só fonte, o dado de pacote. O rascunho é idêntico ao modelo (conferido com `diff`), e não
  há prosa em Python.
- `congelar_versao` recusa prompt fora do contrato antes de qualquer efeito colateral (sem commit nem tag), e há um
  teste para isso.
- A CLI é fina e direta. `rascunhar-prompt` grava de forma atômica e nunca sobrescreve. `conferir-prompt` separa
  stdout de stderr e tem os códigos de saída documentados e testados.
- O código novo não lê a base. O prompt não pode trazer ticker, ano, `%` nem canário, o que é conferido. Por isso não
  há risco de lookahead.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (o código novo não lê a base; o prompt não tem dados, o que é conferido) |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ✅ |

## Verificações executadas

`uv run pytest -q` (suíte inteira): **3153 passed, 6 failed, 40 deselected** em 907 s. As 6 falhas são as mesmas das
rodadas 1 a 3 e existiam antes desta task. São elas `test_vault_materializar_temporal` (2) e
`test_vault_nucleo_real::test_vault_real_em_cada_data_sem_caso_futuro` (4 datas). Reproduzi a causa: é
`VazamentoNaCopia` ('drawdown' em `00-mapa.md` e `risco/mapa-risco.md`) no Vault real, pendência
`[prd-analista #4]`. O diff não toca em `knowledge/` nem em `mercado.vault`.

- `uv run ruff check .`: All checks passed.
- `uv run mypy src`: Success, no issues found in 174 source files.
- Testes da task (prompt, CLI do prompt, Versão e CLI de Versão): 68 passed.
- `uv run mercado analista conferir-prompt prompts/analista/v001-rascunho.md`: `ok (~3897 tokens)`, saída 0.
- `diff src/mercado/analista/prompts/v001.md prompts/analista/v001-rascunho.md`: idênticos.
- Não rodei nenhum teste `-m llm` nem `-m rede`.

## Recomendações

1. p1: atualizar o topo de `memory/task_8.md`.
2. p2: refazer a quebra de linha do docstring de `prompt.py`.
3. Observação para o usuário, sem defeito: o rascunho usa ~3897 dos 4000 tokens de `ORCAMENTO_PROMPT`. Uma edição
   que acrescente texto vai bater no limite logo, e `conferir-prompt` vai acusar. Antes de aprovar, decidir se
   enxuga o texto ou se o orçamento sobe.

## Veredito

**APPROVED.** Não há nenhum problema crítico nem maior, e os 5 menores da rodada 3 foram corrigidos. A Approval Bar
thermo-nuclear está atendida:

- nenhuma regressão estrutural;
- nenhum arquivo passou de 1k linhas (o maior tocado tem 384);
- nenhum ramo ad hoc;
- a lógica está na camada certa (`analista.prompt`, `analista.versao`, CLI fina);
- não há wrapper nem duplicação de helper canônico.

Os 2 menores que restam são de documentação. A meta da tarefa (v001 aprovada e congelada, calibração e linha de
base) continua com o usuário, em `tasks/PENDENCIAS.md`.
