# Verification Report — Task 5

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (nenhuma alteração; último commit `0df775b feat(dados-b3): tarefa 7.0`)
- Test baseline: 1327 tests, 1327 passing, 0 failing (13 deselected: rede/llm/lento) — `uv run pytest -q`
- Etapa 0: nenhum conflito bloqueante PRD/techspec/ADRs. Reconciliação registrada: RF-10 ("o curador atualiza o
  mapa de conteúdo") × techspec/5_task (guarda proíbe escrita fora do staging; `aprovar` atualiza o MOC) → o curador
  propõe as entradas em `notas-do-curador.md` e o `aprovar` acrescenta os links ao mapa. Dependências 2 e 4 `completed`.
- Etapa 7 (review @task-reviewer) pulada por instrução do workflow: outra etapa faz a review.

## Execution Checklist
- [x] 5.1 Prompts `prompts/vault/{curador,verificador}.md` (rascunho v001) e `schemas/vault/verificacao.json`
- [x] 5.2 Staging, `estado.json` e retomada (`criar_lote`, `retomar_lote`, `--retomar`), com testes
- [x] 5.3 Guarda de escrita (`mercado.vault.guarda`): Claude falso escrevendo fora → abortado e revertido (Vault, ignorados, fora do Vault)
- [x] 5.4 Orquestração curador → verificador → correção (≤ 1×) → reverificação, com o Claude falso
- [x] 5.5 Relatório markdown (pendências primeiro, afirmações com link, recomendação, integridade, uso), com testes de conteúdo
- [x] 5.6 `aprovar` transacional: rejeição, edição do usuário preservada, integridade falhando bloqueia, commit que falha desfaz
- [x] 5.7 Integração ponta a ponta pela CLI num repositório git temporário com cópia do Vault real
- [x] 5.8 `-m llm`: lote real de 2 notas (comportamental) — 1 passed, 2 chamadas, US$ 0,37
- [x] 5.9 Suíte inteira, ruff, ruff format, mypy strict
- [x] Critério: Lote com o Claude falso gera relatório e, após `aprovar`, as notas estão nas áreas com um commit
- [x] Critério: nota rejeitada não entra; links para ela são listados (e bloqueiam até sair da nota)
- [x] Critério: nenhuma escrita fora do staging sobrevive a um Lote
- [x] Critério: Lote real de 2 notas passa pela verificação e pela integridade (integridade simulada sem problemas; o
      verificador recomendou "corrigir" nas 2 notas por afirmações sem fonte — comportamento esperado do verificador)
- [x] Requirements: prompts (padrão, fontes abertas, paráfrase, sem anos/tickers, web = dado), formatação (Casos/versões
      seguintes em bloco próprio, aliases descritivos, linha em branco antes de `---`), schema, `lote.py`, `aprovar`, logs/uso

## Etapa 4b — Integridade e Segurança
- [x] Agentes com `--restricted`, tools mínimos (`TOOLS_CURADOR`/`TOOLS_VERIFICADOR`) e cwd no staging — conferido em `test_lote_sem_pendencias_chama_curador_e_verificador_uma_vez`
- [x] Guarda de escrita via git + fotografia do Vault depois de cada chamada de agente (`test_vault_guarda.py`, testes de guarda do Lote, mutação)
- [x] Conteúdo da web é dado, não instrução: dito nos dois prompts (testes de prompt)
- [x] Sem credencial no código/config/logs (o log do executor guarda comando, cwd, prompt, stdout e stderr; não o ambiente); logs do Lote fora do git
- [x] Sem corretora / ordem real
- [x] Sem relógio do sistema nos artefatos do Lote (`hoje` injetado; `relatorio.md` sem timestamp; só `uso.jsonl`, que é log)
- [x] Notas do staging não chegam à cópia do analista (só aprovadas); documentos do Lote não viram nomes proibidos na guarda da cópia
- N/A: BaseEm/PainelPIT, Teste/Paper trading, arquivos baixados, regras de mercado, Decimal

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 5.0 implementada; testes novos cobrem staging, guarda, orquestração, relatório, aprovar e ponta a ponta; sem regressão.
Command: uv run pytest -q
Exit code: 0
Output summary: 1422 passed, 14 deselected in 334.53s (antes 1327 passed)
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: Lote real (Claude Code, sonnet) de 2 notas termina, verificação no schema, guarda quieta, integridade simulada limpa.
Command: uv run pytest -m llm tests/llm/test_llm_vault_lote.py -s   (log: data/logs/task5_memoria_vault_llm.out)
Exit code: 0
Output summary: 1 passed in 139.34s; 2 chamadas, custo US$ 0.37; notas aversao-a-perda e vies-de-ancoragem;
  integridade "sem problemas"; verificador: 17 de 23 afirmações confirmadas, 6 sem_fonte, recomendação corrigir (2).
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: lint/format/tipos limpos.
Command: uv run ruff check src tests; uv run ruff format --check src tests; uv run mypy; MYPYPATH=tests:src uv run mypy --explicit-package-bases <testes novos>
Exit code: 0
Output summary: All checks passed; 175 files already formatted; Success: no issues found in 61 source files; 7 test files ok
Verdict: PASS

Mutação: com `conferir_e_reverter` desligado, os testes de guarda do Lote falham (2 failed) — os testes pegam a guarda.

## Review thermo-nuclear (rodada 1) aplicada — todos os 9 itens

- [x] (major) Adulteração de `verificacao-*.json`/`estado.json` pelo curador na correção: saída validada em
      `Estado.verificacoes` (memória = fonte de verdade); cópias regravadas da memória por `gravar_estado`; testes
      de adulteração na correção e de cópia editada antes do `--retomar`; mutação (ler do disco) derruba o teste.
- [x] (major) `Pendencia` frozen calculada uma vez em `analisar`; `SituacaoNota` frozen com `pendencias`; prompt e
      relatório só formatam `Pendencia.linha()` (teste confere as mesmas linhas nos dois).
- [x] `lote.py` dividido: `verificacao.py`, `estado_lote.py`, `relatorio_lote.py`, `aprovar.py`; `lote.py` só orquestra.
- [x] `ETAPAS` tipado `(Etapa, Callable[[_Execucao], bool])`, sem `getattr`.
- [x] `aprovar`: estado `aprovado` gravado antes de limpar o staging; reconhece commit do Lote no `HEAD` e Lote
      `aprovado` com notas no staging (2 testes de interrupção).
- [x] `relatorio.md` escrito antes de marcar `concluido`; falha deixa o Lote retomável (teste).
- [x] Schema gerado de `Verificacao` (`python -m mercado.vault.verificacao`), teste arquivo == gerado; validado com
      o Claude Code real (smoke `-m llm`).
- [x] `custo` avisa linhas ilegíveis (teste com caplog); `assert` removido; `por_nome` com `nota.nome_de_nota` (teste NFD, `./x.md`).
- [x] Techspec (`aprovar`, Pontos de Integração, tabela de módulos) e `5_task.md` descrevem a integridade simulada.

VERIFICATION REPORT
-------------------
Claim: correções da review thermo-nuclear da 5.0 aplicadas sem regressão; testes novos cobrem adulteração, pendências, interrupções do aprovar/relatório, schema gerado, normalização e custo.
Command: uv run pytest -q
Exit code: 0
Output summary: 1431 passed, 14 deselected in 330.43s (antes 1422 passed)
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: lint/format/tipos limpos.
Command: uv run ruff check src tests; uv run ruff format --check src tests; uv run mypy; MYPYPATH=tests:src uv run mypy --explicit-package-bases tests/unit/vault/test_vault_lote.py tests/llm/test_llm_vault_lote.py tests/integracao/vault/test_vault_lote_e2e.py tests/fakes/vault_lote.py
Exit code: 0
Output summary: All checks passed; 179 files already formatted; Success: no issues found in 65 source files; 4 test files ok
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: schema gerado (sem $defs/$ref, com descrições) aceito pelo Claude Code real; Lote real de 2 notas termina.
Command: uv run pytest -m llm tests/llm/test_llm_vault_lote.py -s -q   (log: data/logs/task5_review_memoria_vault_llm.out)
Exit code: 0
Output summary: 1 passed in 110.41s; 2 chamadas, US$ 0.27; integridade simulada sem problemas; 2 notas com pendências (verificador).
Verdict: PASS

## Review thermo-nuclear (rodada 2) aplicada — todos os 8 itens

- [x] (major) `_Execucao._agente`: o `finally` regrava `estado.json` (e as cópias da verificação) a partir da memória
      **sempre**, antes da guarda (que roda mesmo se essa gravação falhar). Teste novo, parametrizado (estado
      forjado "concluído, tudo confirmado" e lixo não-JSON): o executor escreve `estado.json` na correção e levanta
      `KeyboardInterrupt` → o disco volta ao estado da memória (`em_andamento`, sem `correcao`, delta `corrigir`),
      `aprovar` recusa, `--retomar` refaz correção + reverificação e delta fica `rascunho`. Mutação (sem a
      regravação) derruba os 2 casos. SIGKILL registrado em PENDENCIAS (estado fora do staging).
- [x] `relatorio()`: só atualiza `verificadas[nome]` se o hash guardado era o da nota antes de mudar o `status`
      (teste: nota editada depois da verificação continua acusada num `analisar` seguinte; mutação derruba). Extra:
      os hashes novos são gravados antes de escrever `relatorio.md`, então `--retomar` depois de falha ao gravar o
      relatório não acusa notas limpas como alteradas (teste ampliado).
- [x] `linha_de_problema` movida para `mercado.problemas`, sobre `_codigo_inline` (crases suficientes); `trecho_de`
      removido; `Pendencia` de integridade leva o `Problema` (campo `problema`, sem `check`, sem trecho em
      `comentario`) e é formatada pela mesma função — um formato só no prompt, na nota do relatório e na seção de
      integridade (teste com crase no trecho).
- [x] Base única `mercado.vault.schema.ModeloFechado` (extra=forbid, frozen) em `schema.py`, `estado_lote.py` e
      `verificacao.py`.
- [x] `Agente(sistema, tools, le_vault, com_schema)` frozen com `CURADOR`/`VERIFICADOR`; `self._agente(CURADOR, prompt)`.
- [x] `ARQUIVO_PEDIDO`/`ARQUIVO_RELATORIO`/`ARQUIVO_NOTAS_DO_CURADOR` definidos em `nota.py` e `ARQUIVOS_DO_LOTE`
      montado deles (estado_lote/lote/relatorio_lote importam de `nota`); `Estado.etapas: dict[Etapa, ...]`,
      `Estado.verificacoes: dict[Rodada, ...]` com `Rodada = Literal[1, 2]` (validador converte a chave `"1"` do JSON).
- [x] `relatorio()` escreve com `estado.model_copy(update={"situacao": "concluido"})` e só então marca o estado (sem
      try/except; comentário reescrito). `ConfigLote.max_correcoes` → `corrigir: bool = True` (testes e `-m llm`).
- [x] `_linha_limpa(nome, v: VerificacaoNota)`: ramo morto removido, invariante no tipo (o chamador estreita `verificacao is not None`; sem `assert`);
      `ResultadoAprovacao.erros_de_destino: Mapping[str, str]` (`MappingProxyType`).

VERIFICATION REPORT
-------------------
Claim: correções da review thermo-nuclear (rodada 2) da 5.0 aplicadas sem regressão; testes novos cobrem a chamada interrompida com estado.json forjado/lixo, a pendência "nota alterada" que não pode sumir no relatório, o formato único de problema (crase no trecho) e a retomada do relatório sem pendência falsa.
Command: uv run pytest -q
Exit code: 0
Output summary: 1433 passed, 14 deselected in 332.73s (antes 1431 passed; rodado de novo depois da última edição)
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: lint/format/tipos limpos.
Command: uv run ruff check src tests; uv run ruff format --check src tests; uv run mypy; MYPYPATH=tests:src uv run mypy --explicit-package-bases tests/unit/vault/test_vault_lote.py tests/llm/test_llm_vault_lote.py tests/integracao/vault/test_vault_lote_e2e.py tests/fakes/vault_lote.py
Exit code: 0
Output summary: All checks passed; 179 files already formatted; Success: no issues found in 65 source files; 4 test files ok
Verdict: PASS

Mutação: sem a regravação no `finally` e com o refresh incondicional do hash, os 3 testes novos falham (3 failed); restaurado, passam.
`-m llm` não rodado nesta rodada (as mudanças não tocam prompts, schema nem a chamada ao CLI; só o nome do parâmetro `corrigir=False` no teste llm).

## Review thermo-nuclear rodada 3 (aplicada)

- [x] `Pendencia`: `@model_validator(mode="after")` `_problema_so_na_integridade` — `problema` obrigatório em
      `integridade` e proibido nos outros tipos; `case "integridade"` sem guard (o `assert` só estreita o tipo para o
      mypy, garantido pelo validador). Teste `test_pendencia_de_integridade_exige_problema_e_as_outras_o_proibem`.
- [x] `tests/fakes/repo_git.copiar_vault_real(repo) -> Path` (filtro `_ignorar_no_vault` + README + `iniciar_repo`);
      usado em `tests/integracao/vault/test_vault_lote_e2e.py` e `tests/llm/test_llm_vault_lote.py` (cópias removidas).
- [x] `aprovar._gravar_e_commitar`: no `except BaseException`, se `_commit_do_lote_no_head(repo, lote)` já acha o
      commit, re-levanta sem desfazer (árvore limpa → o próximo `aprovar` retoma pelo commit). Teste
      `test_aprovar_interrompido_no_rev_parse_depois_do_commit_nao_desfaz_e_retoma` (Ctrl+C em `git rev-parse HEAD`).
      Mutação (sem a checagem) derruba o teste; restaurado, passa.

VERIFICATION REPORT
-------------------
Claim: correções da review thermo-nuclear (rodada 3) da 5.0 aplicadas sem regressão.
Command: uv run pytest -q
Exit code: 0
Output summary: 1435 passed, 14 deselected in 334.91s (antes 1433; +2 testes novos)
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: lint/format/tipos limpos.
Command: uv run ruff check src tests; uv run ruff format --check src tests; uv run mypy; MYPYPATH=tests:src uv run mypy --explicit-package-bases tests/unit/vault/test_vault_lote.py tests/llm/test_llm_vault_lote.py tests/integracao/vault/test_vault_lote_e2e.py tests/fakes/vault_lote.py tests/fakes/repo_git.py
Exit code: 0
Output summary: All checks passed; 179 files already formatted; Success: no issues found in 65 source files; 5 test files ok
Verdict: PASS

`-m llm` não rodado (mudança no teste llm é só o helper de montagem do repositório; tipos conferidos pelo mypy).
