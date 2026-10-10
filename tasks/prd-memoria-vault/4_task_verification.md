# Verification Report — Task 4

## Etapa 0: Conflitos PRD/TechSpec
Nenhum conflito detectado. PRD (Restrições Técnicas: Claude Code headless, ADR 0001) e techspec ("Interfaces Principais",
"Pontos de Integração", "Riscos Conhecidos") concordam. Dependência `1` está `completed`. Diferença de detalhe (não
conflito), resolvida e documentada na techspec: `--json-schema` do CLI recebe o schema em linha, não um caminho; o
executor lê o arquivo `schema` e passa o conteúdo.

## Pre-Change Signal
- git diff --stat baseline: vazio (árvore limpa em `00dfe55`, Tarefa 3.0)
- Test baseline: `uv run pytest -q` → 834 passed, 1 deselected, 0 failing

## Execution Checklist
=== CHECKLIST PRE-IMPLEMENTACAO ===
1. [x] 4.1 Testes da montagem da linha de comando e implementação (`montar_comando`, 15 testes)
2. [x] 4.2 Timeout, retry e parse do JSON com o binário falso
3. [x] 4.3 Logs e registro de uso (`<NNN>-<sistema>-t<k>.log` + linha por tentativa no `.jsonl`)
4. [x] 4.4 Binário falso com roteiros (`tests/fakes/claude_fake.py`, fixture `claude_falso`)
5. [x] 4.5 Teste `-m llm` de comportamento do `--restricted` e registro no MEMORY (4 passed, 1 chamada real)
6. [x] 4.6 Rodar todos os testes (885 passed)
7. [x] Critério: todas as chamadas dos testes offline usam o binário falso (autouse em `tests/conftest.py`; teste `test_testes_offline_usam_o_falso`; sem roteiro o falso sai com 3)
8. [x] Critério: JSON inválido gera 1 retry e depois falha registrada, sem exceção não tratada (`test_json_invalido_repete_uma_vez_e_falha_registrada`: `RespostaClaude.erro`, 2 linhas `ok: false` no `.jsonl`)
9. [x] Critério: comportamento real do `--restricted` documentado no MEMORY (e na techspec, item [?] fechado)
10. [x] Testes de unidade: linha de comando, timeout, retry, parse, logs (`tests/unit/llm/test_llm_claude.py`, 47)
11. [x] Testes de integração: executor + falso escrevendo no cwd (`tests/integracao/llm/test_llm_claude_fake.py`, 4); `-m llm` com o Claude real (`tests/llm/test_llm_claude_restricted.py`, 4)
12. [x] Req: `ExecutorClaude.rodar(prompt, sistema, cwd, tools, add_dirs, schema, restricted, timeout_s)` monta a linha, roda com `cwd`, timeout padrão 30 min, 1 retry em erro de processo/JSON inválido, devolve `RespostaClaude(resultado, json, uso, duracao, log_path)` (+ `tentativas`, `erro`, `permissoes_negadas`)
13. [x] Req: binário por `MERCADO_CLAUDE_BIN` (`shlex`; constante `VARIAVEL_CLAUDE_BIN` em `mercado.config`)
14. [x] Req: log de stdout/stderr por chamada e linha de uso no `.jsonl` do chamador
15. [x] Req: falso lê argumentos e prompt, escreve arquivos e/ou devolve JSON por roteiro, com cenários de erro (JSON inválido, timeout, escrita fora do cwd, código ≠ 0, `is_error`)
16. [x] Req: teste `-m llm` (a) WebFetch sob `--restricted` (b) leitura em `--add-dir` (c) escrita fora do cwd bloqueada — os três confirmados; sem divergência, fallback não necessário
===================================

### Etapa 4b (integridade e segurança)
- [x] Leitura de dados por D: não se aplica (executor não lê base nem Vault).
- [x] Nada de D futuro chega a workspace: não se aplica; o executor só repassa `cwd`/`add_dirs` de quem chama.
- [x] Teste/Paper trading fora do revisor: não tocado.
- [x] Arquivos baixados: não há; saída do CLI tratada como dado (parse defensivo, nada executado).
- [x] Agentes com `--restricted` (padrão `True`), tools mínimos (`--tools` = `--allowedTools`, `dontAsk`, `--strict-mcp-config`), cwd no workspace; guarda via git fica para a Tarefa 5.0 (techspec).
- [x] Sem credenciais em código/config/logs (o log grava argv, cwd, prompt, stdout, stderr; não grava ambiente).
- [x] Sem corretora/ordens.
- [x] Regras de mercado: não tocadas.
- [x] Determinismo: logs/uso têm horário (observabilidade, não artefato de backtest).

## Verification
VERIFICATION REPORT
-------------------
Claim: Executor headless (`mercado.llm.claude`) e Claude falso implementados com TDD; suíte inteira sem regressão; lint e tipos ok; comportamento real de `--restricted` confirmado.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run mypy` ; `uv run pytest -m llm tests/llm/test_llm_claude_restricted.py -s -q`
Exit code: 0 ; 0 ; 0 ; 0
Output summary: `885 passed, 5 deselected in 84.30s` (834 baseline + 51 novos) ; `All checks passed!` ; `Success: no issues found in 34 source files` ; `4 passed in 9.90s` (1 chamada real, sonnet, US$ 0,029; `permission_denials` = Write em `fora/escrito.txt`)
Verdict: PASS

## Verification (pós-review thermo-nuclear, rodada 2)
VERIFICATION REPORT
-------------------
Claim: Todas as correções da review da Tarefa 4.0 aplicadas (remoção de `SaidaInterpretada.repetir`, `interpretar_execucao` única, laço sem `AssertionError`, dataclasses `kw_only` + `SaidaInterpretada.falha`, `json: dict[str, Any] | None`, erro interpretado preservado com código ≠ 0, retry no mesmo cwd documentado, `_falhar -> NoReturn`, `VARIAVEL_ROTEIRO` em fonte única + fixture `claude_fake_argv`, teste de timeout encurtado, fixture tipada `ClaudeFalso`); comportamento preservado; suíte inteira verde.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check <arquivos tocados>` ; `uv run mypy` ; `MYPYPATH=tests:src uv run mypy --explicit-package-bases tests/unit/llm/test_llm_claude.py tests/integracao/llm/test_llm_claude_fake.py tests/conftest.py tests/fakes/claude_fake.py`
Exit code: 0 ; 0 ; 0 ; 0 ; 0
Output summary: `886 passed, 5 deselected in 83.20s` (885 + 1 novo: `test_codigo_nao_zero_com_is_error_mantem_o_erro_interpretado`) ; `All checks passed!` ; `5 files already formatted` ; `Success: no issues found in 34 source files` ; `Success: no issues found in 4 source files`. `test_timeout_nao_repete_e_mata_o_grupo` caiu de ~3-4 s para ~1,3 s. Teste `-m llm` não reexecutado (só consome `RespostaClaude`, cujos campos não mudaram de nome).
Verdict: PASS

## Verification (pós-review thermo-nuclear, rodada 3)
VERIFICATION REPORT
-------------------
Claim: Todas as 6 correções da rodada 3 da review da Tarefa 4.0 aplicadas: `Execucao` pública + `interpretar_execucao` testada direto sem subprocesso; `RespostaClaude.de_saida` como único ponto de conversão (copia `fields(SaidaInterpretada)`); `_drenar` com `communicate(timeout=_GRACA_KILL_S)` depois do kill do grupo (fecha os pipes e segue com o que já foi lido se um neto em sessão própria segurar os pipes); número da chamada reservado de forma atômica (`flock` em `dir_log/.numeracao.lock` + `open(..., "x")` no log da 1ª tentativa); `logger.warning` em retry e falha final (sem prompt nem ambiente); nits (`dict(vars(opcoes))`, retorno antecipado quando `not com_schema`, `assert resposta.json is not None` em cada teste llm). API pública da techspec igual; suíte inteira verde.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy src` ; `MYPYPATH=tests:src uv run mypy --explicit-package-bases src/mercado/llm/claude.py tests/unit/llm/test_llm_claude.py tests/fakes/claude_fake.py tests/llm/test_llm_claude_restricted.py tests/integracao/llm/test_llm_claude_fake.py` ; `uv run pytest -m llm tests/llm/test_llm_claude_restricted.py -q`
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 0
Output summary: `898 passed, 5 deselected in 86.87s` (886 + 12 novos: 5 de `interpretar_execucao`, `de_saida`, neto em outra sessão, reserva concorrente com 8 threads × 5, reserva que pula número de outro sistema, 3 de logging) ; `All checks passed!` ; `103 files already formatted` ; `Success: no issues found in 34 source files` ; `Success: no issues found in 5 source files` ; `4 passed in 8.97s` (1 chamada real). Nenhum neto `sleep(30)` sobrou depois da suíte.
Verdict: PASS

## Verification (pós-review thermo-nuclear, rodada 4)
VERIFICATION REPORT
-------------------
Claim: Todas as 5 correções da rodada 4 da review da Tarefa 4.0 aplicadas: reserva extraída para a função pública `reservar_numero(dir_log, sistema) -> int` (executor chama; testes de concorrência e de número ocupado usam só ela, sem membro privado), laço `while True`/`FileExistsError` morto removido (um único `open("x")` sob o `flock`, com comentário de invariante; `flock` mantido e docstring explica por quê); `Execucao` com `kw_only=True` e construção nomeada em `_executar` e no helper `_execucao` dos testes; `RespostaClaude.uso` documentado como uso só da última tentativa (total no `.jsonl`); docstring de `_matar_grupo` cita o reuso teórico de PGID. Comportamento igual; suíte inteira verde.
Command: `uv run pytest -q` ; `uv run ruff check .` ; `uv run ruff format --check src tests` ; `uv run mypy src` ; `MYPYPATH=tests:src uv run mypy --explicit-package-bases src/mercado/llm/claude.py tests/unit/llm/test_llm_claude.py`
Exit code: 0 ; 0 ; 0 ; 0 ; 0
Output summary: `898 passed, 5 deselected in 84.58s` ; `All checks passed!` ; `103 files already formatted` ; `Success: no issues found in 34 source files` ; `Success: no issues found in 2 source files`. Teste `-m llm` não reexecutado (nenhuma mudança na linha de comando nem no parse).
Verdict: PASS
