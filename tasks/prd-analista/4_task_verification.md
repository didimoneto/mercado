# Verification Report — Task 4

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. PRD RF-09/10/14/21/24 e techspec ("Versão", "Agente analista", "Pontos de Integração",
"Isolamento do agente") coincidem; ADRs 0001/0009/0011 respeitados. Lacunas da techspec resolvidas e registradas
(memória + `tasks/PENDENCIAS.md` `[prd-analista #4]`): `nova` já copia o risco e `congelar` não sobrescreve; timeout
sem nova tentativa; o executor do PRD 2 ganhou `--effort`/stream-json/`tentativas` (compatível para trás).
Dependências: tarefas 1 e 3 `completed`.

## Pre-Change Signal
- `git status --short` / `git diff --stat` baseline: árvore limpa (HEAD `4b7f8e7`).
- Test baseline: rodado por engano com `-x` — parou em **304 passando, 1 falhando**
  (`test_vault_materializar_temporal.py::test_propriedade_copia_nao_menciona_nota_oculta`, pré-existente). Referência
  completa: o baseline da Tarefa 3 (2733 testes, 6 falhando, todos do Vault real — `VazamentoNaCopia` por 'drawdown'
  e o falso positivo do Diário 2026-09-30, `[backtest #9]`/`[prd-analista #4]` em PENDENCIAS).

## Execution Checklist
- [x] 4.1 Versões: `test_analista_versao.py` (19) — criar sem/com `--de`, sobreposições, recusas, listar, carregar
      inválida, congelar com Vault íntegro (commit só da pasta + tag `analista-v001`, `vault_commit` = HEAD), recusar
      Vault com problema crítico, Vault sem commit (staging não conta), commit recusado devolve o rascunho, Versão
      congelada editada / Vault mudado recusados. CLI: `test_analista_versao_cli.py` (4).
- [x] 4.2 Workspace: `test_analista_workspace.py` (10) — conteúdo exato `{snapshot, vault, LEIA-ME.md}`, hardlinks
      (mesmo inode, `st_nlink ≥ 2`), somente leitura, sem `.origem.json`, LEIA-ME sem data/ticker, recusas.
- [x] 4.3 Chamada com o Claude falso: `test_analista_chamar.py` (24) — válida; inválida → nova tentativa com os erros
      e a Decisão recusada → válida; inválida 2× (regras, schema, sem `structured_output`, processo) → sem novas
      posições; timeout → sem novas posições sem 2ª chamada; limite (texto, 429, `rate_limit_event` rejected) →
      pausa sem 2ª chamada; limite na 2ª → pausa; mesmo erro de processo 2× → pausa; conversão recusada; guarda
      (ws desfeito; repo acusado); cfg diferente e logs no ws recusados; registro completo.
- [x] 4.4 `-m llm` (`tests/llm/test_llm_analista_decisao.py`, **1 chamada real**): Decisão real em 2015-06-10 (base
      real não apta com `permitir_nao_apta`, Vault `tests/fixtures/vault/limpo` porque o real não materializa —
      pendência), Versão rascunho em tmp, sonnet/low: **válida na 1ª tentativa**, scanner limpo, sem permissões
      negadas nem alterações, ~7,5 s, US$ 0,055. Formato stream-json e sinal de limite (`rate_limit_event`, visto
      `allowed_warning`; bloqueio inferido) registrados no MEMORY; fixture `saida_real_stream_analista.jsonl`.
- [x] 4.5 `decidir`: `test_analista_decidir.py` (13) — ponta a ponta com o falso na base sintética (ws, chamada, Ordens,
      registro), inválida 2×, Conta persistida exige revisão da posição, Conta com outras Regras (2), vazamento
      não chama o analista, limite → pausa (1), usos inválidos (2), não apta com permissão.
- [x] 4.6 Suite inteira (abaixo).
- [x] Critério: workspace só com `snapshot/`, `vault/`, `LEIA-ME.md` (`conferir_workspace` antes de cada chamada).
- [x] Critério: todos os caminhos de falha terminam em estado registrado (`valida|sem_novas_posicoes|pausa|violacao`,
      `resultado.json`), sem exceção não tratada (cada cenário do falso afirma um status).
- [x] Critério: Decisão real válida com scanner limpo (4.4).
- [x] Testes de unidade: versões, workspace, chamada, executor (+16 em `tests/unit/llm`).
- [x] Testes de integração: `decidir` ponta a ponta com o falso; `-m llm` com o real.
- [x] requirements: `versao.py`, `workspace.py`, `chamar.py` (comando, cwd, 20 min, validação, 1 nova tentativa,
      sem novas posições, guarda), limite de uso (sinal + fallback), registro por Decisão (tentativas, uso, notas
      declaradas e lidas via stream-json), `mercado analista decidir --versao --em [--rodada]`.
- Etapa 4b: leitura só via `BaseEm(D)`/PainelPIT; scanner antes da chamada; agente `--restricted` com Read/Glob/Grep e
  cwd no ws; guarda de escrita; nenhuma credencial; nada de corretora; regras de mercado intocadas.
- Lint/tipos: `uv run ruff check src tests` ok, `ruff format --check` ok, `uv run mypy src` sem erros.

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 4 implementada; nenhuma regressão (as únicas falhas são as 6 pré-existentes do Vault real)
Command: uv run pytest -q -p no:cacheprovider
Exit code: 1 (só pelas 6 falhas pré-existentes)
Output summary: 6 failed, 2908 passed, 38 deselected in 606.79s — falhas: test_vault_materializar_temporal.py::
  {test_propriedade_copia_nao_menciona_nota_oculta, test_vault_real_materializa} e test_vault_nucleo_real.py::
  test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-12] (idênticas ao baseline
  da Tarefa 3; nenhuma importa código desta tarefa). Testes da tarefa: 113 offline passando + 1 `-m llm` passando
  (`uv run pytest -m llm tests/llm/test_llm_analista_decisao.py -s`: 1 passed in 14.31s).
Verdict: PASS

## Verification — correções da review thermo-nuclear (2026-10-12)
Aplicados os 11 itens de `4_task_review.md`:
1. (major) `llm.claude`: `categoria` (`processo|formato|timeout|limite|binario`) no lugar de `limite_de_uso`/`timeout`/
   prefixo `ERRO_JSON`; saída interpretada uma vez com `dataclasses.replace`; limite decidido num lugar só
   (`interpretar_execucao`/`_e_limite`) — código 0 + sem `result` + `rejected` agora é `limite`/`pausa`; código ≠ 0 é
   `processo` explicitamente; `chamar` usa `falha = resposta.categoria`; o executor não repete
   `timeout|binario|limite`.
2. `_Chamada` → funções puras `_rodar`/`_tentar`/`_avaliar`; `validacao`/`ordens` por `Tentativa`; `ResultadoDecisao`
   derivado das tentativas.
3. Acessos fora do `ws/` e permissões negadas em `resultado.json` (`isolamento`), `tentativas/<k>.json` e
   `decisao.md`; só aviso (pendência para a Tarefa 5).
4. Guarda: `git status` sem `dir_log`/`arquivo_uso` do executor; limitação ` M` documentada.
5. Escrita sob `ws/vault/` invalida (renomeia) a cópia em cache; teste com reescrita no mesmo inode.
6. `alteracoes_no_vault` sem o filtro morto de `_lotes/`; documentado que o Vault da Versão é a árvore versionada.
7. `congelar_versao`: tag no mesmo `try`; se falha, o commit é desfeito (`reset --soft`) e o rascunho volta.
8. `RegrasDivergentes(ValueError)` em `ContextoDecisao.__post_init__`; `isolada` só captura essa; a Conta é lida uma vez.
9. CLI `--esforco` tipado com o `Literal` (typer 0.27 valida); `_esforco` apagado.
10. `painel_da_conta` (e `PregaoAusente`) movidos para `backtest/painel.py`.
11. Escolha conservadora do `rate[ _-]limit` documentada no módulo, na memória e em PENDENCIAS.

VERIFICATION REPORT
-------------------
Claim: correções da review da Tarefa 4 aplicadas sem regressão (as únicas falhas são as 6 do Vault real, de antes)
Command: uv run pytest -q -p no:cacheprovider (log em data/logs/task4_review_fix_pytest.log); uv run ruff check src
  tests; uv run ruff format --check src tests; uv run mypy src
Exit code: pytest 1 (só pelas 6 falhas de antes); ruff 0; ruff format 0; mypy 0
Output summary: 6 failed, 2927 passed, 38 deselected in 616.31s (antes: 2908 passed, então +19 testes novos). As
  falhas são as mesmas 6 da referência: test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_
  nota_oculta, test_vault_real_materializa} e test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_
  futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-12] — VazamentoNaCopia 'drawdown' do Lote `_lotes/risco-001`
  no Vault real, que é pendência do usuário (`[prd-analista #4]`) e não toca código desta tarefa. Testes
  direcionados (tests/unit/llm, tests/unit/analista, tests/integracao/analista, test_backtest_avanco, snapshot):
  todos passando. ruff: All checks passed; mypy: Success, no issues found in 155 source files.
Verdict: PASS

## Verification — correções da review 2 thermo-nuclear (2026-10-12)
Aplicados os 7 itens (todos minor):
1. `notas_declaradas` = `notas_vault` da última tentativa com Decisão lida no schema (RF-24); teste com a 2ª fora do schema.
2. Erros de validação crus em `Tentativa.erros_validacao`; formatação única em `decisao.lista_de_erros`
   (`Validacao.mensagem()` delega), usada no prompt da nova tentativa e no `decisao.md`; docstring corrigido.
3. `vault.guarda.dentro_de` / `relativo_ao_repo` públicos e reusados por `analista.versao` e `analista.chamar`;
   `chamar._dentro(Path)` → `Path.is_relative_to`.
4. `Tentativa` guarda a `RespostaClaude` (`resposta`); os campos copiados viraram propriedades; `para_json` igual.
   `acessos_fora` continua campo (depende do `ws/`, que a resposta não tem).
5. `Workspace.copia_vault: Path` obrigatório; cópia ausente vira `cache:ausente:<pasta>` nas alterações.
6. `logger.warning` ao invalidar a cópia em cache; laço `while`; `ordens=ordens` direto; limpeza das `.invalida-*`
   registrada em PENDENCIAS como decisão da Tarefa 5.
7. `--rodada` com id que sai de `runs/` (`../../x`, caminho absoluto) → saída 2 antes de olhar a pasta.

VERIFICATION REPORT
-------------------
Claim: correções da review 2 da Tarefa 4 aplicadas sem regressão (as únicas falhas são as 6 do Vault real, de antes)
Command: uv run pytest -q -p no:cacheprovider (log em data/logs/task4_review2_fix_pytest.log); uv run ruff check src
  tests; uv run ruff format --check src tests; uv run mypy src
Exit code: pytest 1 (só pelas 6 falhas de antes); ruff 0; ruff format 0; mypy 0
Output summary: 6 failed, 2932 passed, 38 deselected in 609.57s (antes: 2927 passed; +5 testes novos). As 6 falhas
  são as mesmas da referência (test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta,
  test_vault_real_materializa}, test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[4 datas]):
  VazamentoNaCopia 'drawdown' do Lote `_lotes/risco-001` no Vault real, pendência do usuário (`[prd-analista #4]`),
  sem relação com o código desta tarefa. Direcionados (tests/unit/analista, tests/integracao/analista,
  tests/unit/vault): 764 passed. ruff: All checks passed; mypy: Success, no issues found in 155 source files.
Verdict: PASS

## Verification — correções da review 3 thermo-nuclear (2026-10-12)
Aplicados os 4 itens (todos minor):
1. `analista decidir`: `CalendarioIndisponivel`, `PregaoAusente` e `SemPregoes` viram uso inválido (saída 2) em vez de
   traceback; caso `depois_da_base` (D = 2012-03-28, depois do fim da base sintética) em `test_uso_invalido`.
2. `config.RUNS_PADRAO` declarado primeiro; `COPIAS_VAULT_PADRAO`, `RUNS_AVALIACAO`, `SNAPSHOTS_PADRAO` e
   `backtest.persistencia.RUNS_BACKTEST` derivados dele.
3. `isolada._contexto_de_d` sem parâmetro de saída: devolve `_ContextoDeD(ctx, conhecidas, aviso)` (NamedTuple) e
   `decidir_isolada` monta a lista de avisos.
4. `chamar._rodar`: a reversão (`guardar()`) roda depois do executor; se o executor levanta, a reversão é tentada
   num `try/except` que registra a falha com `logger.exception` e relança a exceção original. `decidir` documenta
   que erro de infraestrutura do executor sobe sem registro. Dois testes novos (exceção original preservada com
   reversão quebrada; `ws/` revertido mesmo com o executor caindo).

VERIFICATION REPORT
-------------------
Claim: correções da review 3 da Tarefa 4 aplicadas sem regressão (as únicas falhas são as 6 do Vault real, de antes)
Command: uv run pytest -q; uv run ruff check src tests; uv run ruff format --check src tests; uv run mypy src
Exit code: pytest 1 (só pelas 6 falhas de antes); ruff 0; ruff format 0; mypy 0
Output summary: 6 failed, 2935 passed, 38 deselected in 605.50s (antes: 2932 passed; +3 testes novos). As 6 falhas
  são as mesmas da referência (test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta,
  test_vault_real_materializa}, test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[4 datas]):
  VazamentoNaCopia 'drawdown' (00-mapa.md, risco/mapa-risco.md) do Lote `_lotes/risco-001` no Vault real,
  pendência do usuário (`[prd-analista #4]`), sem relação com o código desta tarefa. Direcionados
  (tests/unit/analista/test_analista_chamar.py 38 passed; tests/integracao/analista/test_analista_decidir.py 16
  passed). ruff: All checks passed; format: 364 files already formatted; mypy: no issues found in 155 source files.
Verdict: PASS
