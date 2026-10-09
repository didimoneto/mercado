# Verification Report — Task 1

## Pre-Change Signal
- Etapa 0: nenhum conflito detectado entre PRD, TechSpec e ADRs (o "Python ≥ 3.10" do PRD é satisfeito pelo 3.12 da TechSpec). Sem dependências.
- git diff --stat baseline: `tasks/prd-dados-b3/1_task.md | 2 +-` (status pending -> in_progress). Não rastreados (trabalho parcial anterior): `.gitignore`, `.python-version`, `config/`, `pyproject.toml`, `tests/` (só `tests/unit/test_config.py`), `uv.lock`.
- Test baseline: 0 testes coletados, 0 passando, 1 erro de coleta (`ModuleNotFoundError: No module named 'mercado'`, porque `src/mercado/` não existia).

## Execution Checklist
1. [x] 1.1 `pyproject.toml` (uv, 3.12, dependências, marcadores `rede`/`lento`/`llm`, ruff), `.gitignore` com `/data/`, `config/dados.yaml` (+ `max_total_descompactado_bytes`)
2. [x] 1.2 `mercado/config.py` com testes (`tests/unit/test_config.py`, 7 testes)
3. [x] 1.3 `mercado/raw/http.py` (retry, backoff com jitter, limite por host) com testes por `httpx.MockTransport` e relógio falso (13 testes)
4. [x] 1.4 `mercado/raw/armazem.py` (gravar, sha256, manifesto `downloads`, idempotência, cópia datada) com testes (24 testes, inclusive URL diferente com o mesmo nome)
5. [x] 1.5 Extração segura de ZIP, inclusive aninhado (`mercado/raw/extracao.py`), com testes de ataque e teste de propriedade (19 testes)
6. [x] 1.6 `mercado/cli.py` com o grupo `dados` e logging por carga (`mercado/carga.py`) (12 testes)
7. [x] 1.7 Todos os testes rodados: 78 passed
8. [x] `uv run mercado --help` e `uv run mercado dados --help` funcionam (exit 0)
9. [x] Mesma URL duas vezes faz uma única requisição; manifesto com uma linha `ok` (`test_mesma_url_duas_vezes_faz_uma_unica_requisicao`, integração `test_baixa_zip_aninhado_extrai_e_registra`)
10. [x] Falha transitória (500/reset/timeout/429) recuperada pelo retry; falha permanente (404) registrada no manifesto como `falha` sem levantar (`test_falha_transitoria_e_recuperada`, `test_falha_permanente_e_registrada_sem_levantar`, integração `test_falha_permanente_registrada_e_carga_continua`)
11. [x] ZIP malicioso recusado com `ZipRecusado` e mensagem clara (path traversal, absoluto, unidade, barra invertida, link simbólico, duplicata, colisão, bomb por razão, limite por arquivo, limite total, aninhamento, não-ZIP)
12. [x] Testes de unidade: config, backoff/retry, limite de taxa, sha256, idempotência, cópia datada, extração segura
13. [x] Teste de integração: servidor HTTP local real (ThreadingHTTPServer) servindo ZIP aninhado, com 500 inicial → download, idempotência, extração e manifesto
14. [x] Projeto uv com Python 3.12 (`.python-version`, `requires-python >=3.12,<3.13`); pacote em `src/mercado/`
15. [x] Dependências da techspec; `yfinance` só no extra opcional `conferencia`
16. [x] polars 2.x via Context7: Context7 indisponível nesta sessão (ToolSearch sem resultado); nenhum código polars escrito nesta task, requisito transferido para a Tarefa 2.0 (registrado na memória)
17. [x] `.gitignore` com `/data/`; dados em `MERCADO_DATA` (padrão `<raiz>/data`)
18. [x] `config/dados.yaml` com limites por host, timeouts, tentativas, backoff e limites de ZIP
19. [x] Cliente HTTP: timeout 60 s, 6 tentativas, backoff exponencial + jitter (tenacity), intervalo mínimo por host, User-Agent identificável
20. [x] Armazém: `data/raw/<fonte>/...`, sha256, manifesto `downloads` (DuckDB `data/mercado.duckdb`), não baixa de novo o que está ok e confere no disco
21. [x] Cópia datada (`datado=True`: `nome_AAAA-MM-DD.ext`, data local de São Paulo)
22. [x] Extração de ZIP segura: sem `..` nem absolutos, limite descompactado por arquivo e total (bytes reais), razão de compressão, níveis de aninhamento
23. [x] CLI typer `mercado dados carregar|atualizar|qualidade|consultar` (cascas que saem com código 1 e "ainda não implementado (Tarefa N)")
24. [x] Logging em `data/logs/<carga_id>.log`

Etapa 4b: sem leitura de dados por D nesta task (BaseEm vem na 3.0); arquivos baixados tratados como não confiáveis; sem credenciais; sem corretora; relógio do armazém injetável (sem relógio do sistema em testes). Item de regras de mercado: o fuso `America/Sao_Paulo` da cópia datada ficou local ao armazém (ver Follow-up na memória).

## Verification

Etapa 5b: na primeira verificação (77 passed) a revisão final achou que a idempotência olhava só o `caminho`; outra URL com o mesmo nome receberia o arquivo errado. Correção mínima: `_ultimo_ok` filtra também por `url`, com teste RED -> GREEN `test_url_diferente_com_mesmo_nome_nao_reusa_o_bruto`. Re-verificação do zero abaixo.

VERIFICATION REPORT
-------------------
Claim: Tarefa 1.0 implementada; suíte offline completa passa sem regressão e a CLI responde a --help.
Command: `uv run pytest -q` ; `uv run mercado --help` ; `uv run mercado dados --help` ; `uvx ruff check src tests` ; `uvx ruff format --check src tests` ; `uv lock --check`
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 0
Output summary: `78 passed in 4.03s` (7 config, 13 http, 24 armazém, 19 extração, 12 CLI, 3 integração); help lista `dados` e os 4 subcomandos; "All checks passed!"; "14 files already formatted"; lock consistente.
Verdict: PASS

## Re-verificação após a review thermo-nuclear (2026-10-09)

Aplicadas as 12 correções de `1_task_review.md`: ZIP aninhado por extensão configurável (`.zip`/`.itr`/`.dfp`), invariante "um caminho pertence a uma URL" (ValueError antes de requisitar), erros de descompactação viram `ZipRecusado`, classificação transitória estreita (Timeout/Network/RemoteProtocol), `_com_retry` via `retentador(passo)`, limitador que dorme fora da trava, `_registrar(resultado, momento)` com `Status` Literal e `baixado_agora=False` em falha, `LinhaManifesto` + `tem_ok` + `conferir_integridade`, conferência rápida por tamanho+mtime (`mtime_ns` no manifesto, com migração), `mercado.regras.FUSO_B3`, `MERCADO_CONFIG` + recusa de `data_dir` no YAML, ruff/mypy no grupo dev com `mypy --strict`.

VERIFICATION REPORT
-------------------
Claim: Tarefa 1.0 com as correções da review; suíte offline completa passa, lint/format/tipos limpos, lock consistente e a CLI responde a --help.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy` ; `uv lock --check` ; `uv run mercado --help` ; `uv run mercado dados --help`
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 0 ; 0
Output summary: `112 passed` (13 config, 20 http, 33 armazém, 31 extração, 12 CLI, 3 integração); "All checks passed!"; "15 files already formatted"; "Success: no issues found in 9 source files" (strict); lock resolvido; help lista `dados` e os 4 subcomandos.
Verdict: PASS

## Re-verificação após a review thermo-nuclear, rodada 2 (2026-10-09)

Aplicadas as 5 correções: ZIP interno expandido só depois de gravar todas as entradas do nível (colisão `x.zip` × `x/` recusada nas duas ordens), tabela `cache_disco` no lugar de `downloads.mtime_ns` (manifesto só com inserções, predicado `_confere_com_disco` sem efeito colateral), remoção do `ALTER` de migração e do teste dele, `tem_ok(fonte, url, nome=None)` com a mesma regra de caminho de `obter` (`_caminho_relativo` + `_datar` separados), `MEMORY.md` atualizada.

VERIFICATION REPORT
-------------------
Claim: Tarefa 1.0 com as correções da rodada 2 da review; suíte offline completa passa, lint/format/tipos limpos, lock consistente e a CLI responde a --help.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy` ; `uv lock --check` ; `uv run mercado --help` ; `uv run mercado dados --help`
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 0 ; 0
Output summary: `117 passed` (13 config, 20 http, 36 armazém, 33 extração, 12 CLI, 3 integração); "All checks passed!"; "15 files already formatted"; "Success: no issues found in 9 source files" (strict); lock consistente; help lista `dados` e os 4 subcomandos.
Verdict: PASS

## Re-verificação após a review thermo-nuclear, rodada 3 (2026-10-09)

Aplicadas as 3 correções: `tem_ok` confere o disco pela mesma rotina de `obter` (bruto apagado/alterado volta a ser pendente; teste invertido para `not tem_ok` após o unlink), conferência em três estados (`Conferencia.DIVERGE/CACHE/SHA256`) com upsert do cache só quando conferiu pelo sha256 e sem stat/SELECT repetidos, remoção de `cache_disco.bytes`, item de idempotência de `memory/task_1.md` reescrito e `MEMORY.md` alinhada.

VERIFICATION REPORT
-------------------
Claim: Tarefa 1.0 com as correções da rodada 3 da review; suíte offline completa passa, lint/format/tipos limpos, lock consistente e a CLI responde a --help.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy` ; `uv lock --check` ; `uv run mercado --help` ; `uv run mercado dados --help`
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 0 ; 0
Output summary: `119 passed` (38 no test_armazem.py, +2 testes novos); "All checks passed!"; "15 files already formatted"; "Success: no issues found in 9 source files" (strict); lock consistente; help lista `dados` e os 4 subcomandos.
Verdict: PASS
