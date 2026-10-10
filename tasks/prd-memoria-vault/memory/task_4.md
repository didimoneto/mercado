# Memoria da Tarefa: task_4.md

## Snapshot do Objetivo
Executor headless `mercado.llm.claude.ExecutorClaude` (compartilhado com PRDs 4 e 5) e o Claude falso
`tests/fakes/claude_fake.py` para testar fluxos sem gastar o plano; comportamento real do `--restricted` confirmado.

## Decisoes Importantes
- Linha: `claude -p --output-format json [--restricted] --tools A,B --allowedTools A,B --permission-mode dontAsk
  --permission-prompts none --strict-mcp-config --no-session-persistence --append-system-prompt-file <abs>
  [--json-schema '<conteúdo>'] [--model M] [--add-dir <abs>]...`. Prompt pelo **stdin** (`--tools`/`--add-dir` são
  variádicos e engoliriam o posicional). `--tools ""` sem `--allowedTools` quando a lista é vazia (juiz).
- `--json-schema` recebe o conteúdo compacto do arquivo (o CLI quer schema em linha). Saída estruturada em
  `structured_output`; com schema e sem ele (ou não objeto) = JSON inválido → retry.
- `RespostaClaude(resultado, json, uso, duracao, log_path, tentativas, erro=None, permissoes_negadas=[])` + `.ok`.
  Falha final volta em `erro` (nunca exceção); argumentos errados de quem chama (sistema/schema/add_dir/cwd
  inexistente, schema inválido, nome de tool com vírgula/espaço/padrão, timeout ≤ 0) → `ValueError` antes de chamar.
- Retry (1x): código ≠ 0, `is_error: true`, stdout sem objeto `type: result`, schema sem `structured_output`.
  **Timeout não repete** (dobraria 30 min) e binário que não abre não repete. Timeout mata o grupo
  (`start_new_session` + `killpg` TERM → 5 s → KILL).
- Logs: `<dir_log>/<NNN>-<sistema.stem>-t<k>.log` (NNN segue o maior já existente: retomada não sobrescreve);
  `.jsonl`: uma linha por **tentativa** `{chamada, tentativa, sistema, inicio, duracao_s, ok, erro, uso, log}`.
  `uso` = `usage, total_cost_usd, num_turns, duration_ms, duration_api_ms, modelUsage` (`CAMPOS_DE_USO`).
- `ExecutorClaude(dir_log, arquivo_uso, *, binario=None)`; binário de `MERCADO_CLAUDE_BIN` (`shlex.split`), padrão
  `claude` do PATH. `rodar` ganhou `modelo: str | None` opcional (`--model`).
- Ambiente do filho herdado inteiro (ver Follow-up).

## Aprendizados
- Context7 indisponível; CLI conferido por `claude --help` (2.1.296). `--append-system-prompt-file` não aparece
  no help mas existe (erro "Append system prompt file not found" sem gastar chamada).
- Formato real do `--output-format json` fixado em `tests/fixtures/claude/saida_real_restricted.json` (caminhos
  trocados por `/tmp/restricted`); o falso imita os campos usados.
- Sob `--restricted`: WebFetch funciona se listado em `--tools`; `--add-dir` legível; escrita fora de cwd/add-dirs
  negada com `permission_denials` ("is outside <cwd>, <add-dir>; --restricted confines the file tools…").
  Pela mensagem/help, as pastas de `--add-dir` também são graváveis (não exercitado).
- WebFetch usa haiku por baixo (aparece em `modelUsage`).
- Uma chamada direta ao `claude` no Bash (com `env -u` das variáveis da sessão) foi negada pelo classificador do
  auto mode; a mesma checagem pelo teste `-m llm` do projeto rodou normalmente.

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/llm/{__init__,claude}.py`, `tests/fakes/claude_fake.py`, `tests/conftest.py`,
  `tests/unit/llm/test_llm_claude.py`, `tests/integracao/llm/test_llm_claude_fake.py`,
  `tests/llm/test_llm_claude_restricted.py`, `tests/fixtures/claude/saida_real_restricted.json`.
- Modificados: `src/mercado/config.py` (`VARIAVEL_CLAUDE_BIN`), `techspec.md` (linha do executor; item [?] fechado).

## Erros e Correcoes
- `ruff` SIM105 no kill do grupo → `contextlib.suppress`. Arquivos novos formatados com `ruff format` (padrão do repo).

## Pronto para Proxima Execucao
- Tarefas 5.0/6.0: `ExecutorClaude(staging/"log", staging/"uso.jsonl")`; testar com a fixture `claude_falso`
  (`claude_falso.passos({...}, ...)`, `claude_falso.chamadas()`), passos com `quando: {sistema: <stem do prompt>}`.
  `resposta.ok` falso → marcar o item como "falhou" no relatório. `permissoes_negadas` serve para o relatório.
- A guarda de escrita via git continua obrigatória: `--add-dir knowledge` deixa o curador gravar no Vault aprovado.

## Follow-up Notes
- O filho herda as variáveis da sessão do Claude Code que chamou (`CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`,
  `CLAUDE_CODE_MESSAGING_SOCKET/TOKEN`...) quando `mercado` roda dentro de uma sessão. Funcionou no teste real; avaliar
  se o executor deve limpar uma lista explícita dessas variáveis (isolamento do agente da sessão-mãe).
- Validação local do `structured_output` contra o schema (sem `jsonschema` nas dependências): hoje só se confere
  que é objeto; o CLI valida. Se as Tarefas 5/6 precisarem, acrescentar `jsonschema`.
- `--disable-slash-commands` / skills do usuário não foram desligados (só os tools via `--tools`).

## Correções da review thermo-nuclear (rodada 2)
- `SaidaInterpretada.repetir` removido (era derivado de `_Execucao.erro`). `ExecutorClaude._interpretar` virou a
  função `interpretar_execucao(execucao, *, com_schema)`; o laço de `rodar` sai com
  `saida.erro is None or execucao.erro is not None` e monta a `RespostaClaude` depois do laço (sem `AssertionError`).
  Timeout e binário que não abre continuam sem retry; o resto (código ≠ 0, `is_error`, JSON inválido) repete 1 vez.
- `RespostaClaude` e `SaidaInterpretada` são `kw_only`; construtor `SaidaInterpretada.falha(erro, uso=, negadas=)`;
  `json: dict[str, Any] | None` nas duas.
- Código ≠ 0: o erro agora é `processo saiu com código N: <saida.erro> | <cauda do stderr>` (cai na cauda do stdout
  se ambos vazios). Desvio consciente da sugestão literal (`saida.erro or stderr`): com stdout vazio o `saida.erro`
  seria só "JSON inválido…" e esconderia o stderr (quebrava `test_sem_roteiro_o_falso_falha_e_o_executor_registra`);
  juntar os dois preserva o `subtype`/`result` do `is_error` sem perder o stderr.
- Docstring do módulo e de `rodar`: a tentativa repetida roda no mesmo cwd deixado pela anterior (nada desfeito);
  **Tarefa 5.0 deve tratar o staging inteiro (das duas tentativas) na guarda de escrita e no relatório.**
- Testes: `_falhar -> NoReturn` no falso (sem `raise` inalcançável); `VARIAVEL_ROTEIRO` só em
  `tests/fakes/claude_fake.py` (o `conftest` importa `from fakes.claude_fake import ...`, `tests/` está no sys.path
  pelo modo `prepend`); `CLAUDE_FAKE_ARGV` + fixture `claude_fake_argv` no conftest (sem recomputar o caminho nem
  `shlex` de ida e volta); timeout do teste de grupo 0,3 s / neto 0,6 s / espera 1,0 s; `claude_falso: ClaudeFalso`
  (import sob `TYPE_CHECKING`) nos testes unitários e de integração; novo teste de código ≠ 0 com `is_error`.
- Suíte: 886 passed. Tipagem dos testes do executor conferida com
  `MYPYPATH=tests:src uv run mypy --explicit-package-bases <4 arquivos>` (pegou `saida.json` opcional no teste da
  saída real → `assert saida.json is not None`).

## Correções da review thermo-nuclear (rodada 3)
- `_Execucao` → `Execucao` (pública, documentada); `interpretar_execucao` continua pública e agora tem testes diretos
  sem subprocesso (erro pré-parse, código ≠ 0 com `is_error`, código ≠ 0 com saída válida, cauda do stdout).
- `RespostaClaude.de_saida(saida, *, duracao, log_path, tentativas)`: copia todos os `fields(SaidaInterpretada)`;
  campo novo no parse só precisa existir com o mesmo nome em `RespostaClaude`. `rodar` usa só isso.
- Depois do `_matar_grupo`, `_drenar` faz `communicate(timeout=_GRACA_KILL_S)`; se estourar (neto com `setsid`
  segurando os pipes), fecha stdout/stderr e usa os bytes do `TimeoutExpired` (decodificados com `replace`).
  Falso ganhou o passo `neto_outra_sessao: {pid_em, dormir_s}` (o teste mata o neto pelo pid).
- `_proximo_numero` → `_reservar_chamada(sistema)`: `flock` em `dir_log/.numeracao.lock` + cria vazio
  `NNN-<sistema>-t1.log` com `open("x")` (FileExistsError → próximo). Atenção: `dir_log` agora tem o arquivo oculto
  `.numeracao.lock`; testes que listam logs usam `glob("*.log")` (unit e integração ajustados).
- `logger = logging.getLogger("mercado.llm.claude")`: `WARNING` "chamada NNN (sistema) tentativa k/2 falhou; repetindo|
  (falha final): <erro>" quando a tentativa falha. Sem prompt, sem ambiente. Chamada ok não loga.
- Nits: `dict(vars(opcoes))` no falso; `interpretar_saida` com retorno antecipado quando `not com_schema`;
  `assert cenario.resposta.json is not None` em cada teste `-m llm`.
- Suíte: 898 passed; `-m llm` 4 passed (1 chamada real).

## Correções da review thermo-nuclear (rodada 4)
- `ExecutorClaude._reservar_chamada` → função pública `reservar_numero(dir_log, sistema) -> int` (dir_log precisa
  existir). Sem laço: sob o `flock`, `max + 1` já viu todo o `dir_log`, então um único `open("x")` só afirma a
  invariante. O `flock` continua necessário (número único entre sistemas diferentes).
- `Execucao` agora `@dataclass(frozen=True, kw_only=True)`; construção sempre nomeada (`_executar`, helper de teste).
- `RespostaClaude.uso` documentado: uso/custo só da última tentativa; total de chamada repetida = soma das linhas da
  chamada no `.jsonl`. **Tarefa 5.0 (relatório do Lote) deve somar custo pelo `.jsonl`, não por `RespostaClaude.uso`.**
- `_matar_grupo`: docstring cita reuso teórico de PGID (sem mudança de código).
- Suíte: 898 passed.
