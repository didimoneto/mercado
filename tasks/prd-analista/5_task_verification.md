# Verification Report — Task 5

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. PRD F6 (RF-17..RF-23, RF-26) e a techspec ("Fluxo por pregão", "Modelos de Dados",
"Interfaces de Linha de Comando") e o ADR 0011 concordam. Dependências 2 e 4: `completed`. Pré-requisito do PRD 3
(`Motor.processar_ate_fechamento`/`receber_ordens`) já existia (tarefa 9.0 do backtest).

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (HEAD b941362, tarefa 4.0), `git status --short` vazio.
- Test baseline (`uv run pytest -q`): 2941 testes, 2935 passando, 6 falhando (as falhas pré-existentes do Vault real:
  `VazamentoNaCopia` por "drawdown" do Lote `risco-001`, pendência `[prd-analista #4]`).

## Execution Checklist
- [x] 5.1 Datas de decisão com testes (iguais entre Versões) — `rodada/datas.py`, `test_rodada_datas.py` (inclui
  propriedade), `test_duas_versoes_decidem_nas_mesmas_datas`
- [x] 5.2 Laço com o Claude falso na base sintética — `test_rodada_amostrada_de_ponta_a_ponta`
- [x] 5.3 Persistência e retomada após processo morto = execução contínua — `test_processo_morto_no_meio_retoma_igual_a_continua`
  (SIGKILL real no meio da 5ª Decisão; comparação byte a byte de `backtest/`, Conta, Decisões e Snapshots)
- [x] 5.4 Pausa por limite de uso e retomada — `test_pausa_por_limite_de_uso_e_retomada_igual_a_continua`, CLI
- [x] 5.5 Lock e paralelismo — `test_trava_por_rodada`, `test_trava_impede_duas_execucoes_e_rodadas_diferentes_rodam_em_paralelo`
- [x] 5.6 Vazamento → Rodada inválida (canário forçado) — `test_vazamento_no_snapshot_invalida_a_rodada` (data
  2031-07-15 injetada no resumo), `test_vazamento_na_copia_do_vault_invalida_a_rodada`
- [x] 5.7 Comandos e status — `mercado rodada rodar|retomar|status` (`test_rodada_cli.py`)
- [x] 5.8 Rodar todos os testes
- [x] Critério: retomada produz o mesmo resultado que a execução contínua
- [x] Critério: duas Versões com as mesmas datas na Rodada amostrada
- [x] Critério: base não apta ou Vault inválido → Rodada recusada (`test_recusas_antes_de_criar_a_rodada`, CLI saída 2)
- [x] Testes de unidade: datas, persistência, lock (+ compactação, `trava_exclusiva`)
- [x] Testes de integração: Rodada amostrada completa, retomada, pausa, vazamento (+ divergência de Conta/base)
- [x] Req: `rodada/datas.py` amostrada `[3::10]`, completa todos, hash em `rodada.yaml`
- [x] Req: laço por pregão (fechamento → Snapshot → scanner → materializar → scanner → workspace → decidir →
  conversão → `receber_ordens` → `estado.json` + Conta)
- [x] Req: recusa com base não apta / integridade do Vault; Teste só com `--incluir-teste`
- [x] Req: vazamento → `invalida` e parada
- [x] Req: lock por Rodada; Rodadas diferentes em paralelo
- [x] Req: `decisoes/<D>/snapshot.tar.zst` (zstandard), `.gitignore` atualizado
- [x] Req: CLI com progresso, uso acumulado e tempo estimado
- [x] Etapa 4b: leitura só por BaseEm/PainelPIT; scanner em toda Decisão; Teste travado; tar extraído com
  `filter="data"`; agente restrito (chamar da tarefa 4); sem credenciais; sem corretora; regras de mercado intocadas;
  artefatos sem relógio.

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 5.0 implementada; testes novos passam e não há regressão (as 6 falhas são as mesmas do baseline).
Command: `uv run pytest -q -p no:cacheprovider` (+ `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy src`)
Exit code: 1 (só pelas 6 falhas pré-existentes do Vault real); ruff/mypy 0
Output summary: `6 failed, 2973 passed, 38 deselected in 676.30s`; falhas = `test_vault_materializar_temporal.py` (2) e
`test_vault_nucleo_real.py` (4), idênticas ao baseline; testes da tarefa: `42 passed` (tests/unit/rodada,
tests/integracao/rodada, tests/unit/test_arquivos.py); ruff "All checks passed!", mypy "no issues found in 160 source files".
Verdict: PASS

---

# Verification Report — Task 5 (correções da review thermo-nuclear, `5_task_review.md`)

## Itens da review
- [x] C1 — retomada não regrava `conta/` antes do último fechamento gravado; divergência → `invalida` no `estado.json`;
  2ª `retomar` recusa (`test_retomada_recusa_conta_alterada_por_fora_e_a_segunda_retomada_tambem`,
  `test_retomada_recusa_decisao_a_refazer_antes_da_conta_gravada`)
- [x] M1 — Vault reconferido antes de cada `materializar` → `pausada` (`test_vault_alterado_no_meio_da_rodada_pausa`;
  escolha pausada × inválida em PENDENCIAS)
- [x] M2 — `backtest.rodada`: uma `FabricaDecisor(AberturaDaRodada)`, `fabrica_da_estrategia`; backtest/referência
  sem regressão (artefatos com os mesmos hashes)
- [x] M3 — `ResumoDecisao`/`UsoDecisao` + `ler_registro`/`ler_uso` em `analista.chamar`; `contar` tipado;
  `_status_da_decisao` removido; registro fora do formato = `RegistroInvalido` (`test_registro_fora_do_formato_e_erro_nao_zero`)
- [x] M4 — `_preparar` único + `_Preparo.config(id)`; retomada compara o `ConfigRodada` inteiro menos `codigo`
  (código diferente aceito e logado; `test_retomada_recusa_configuracao_diferente`)
- [x] M5 — `test_violacao_da_guarda_invalida_a_rodada` (Decisão nova e reaproveitada) + C1/M1
- [x] m1 — `rodada/modelos.py`, `rodada/registro.py`, `orquestrador.py`
- [x] m2 — sem `assert` (`_versao_da_rodada` devolve o `vault_commit` ou `VersaoInvalida`)
- [x] m3 — `ler_estado` → `RodadaDivergente`; listagem mostra "ilegível" (`test_status_de_todas_mostra_ilegivel_sem_abortar`)
- [x] m4 — `rodada.datas.validar_tipo`
- [x] m5 — `arquivos.trava_ocupada` (não cria a trava; `test_trava_por_rodada`, `test_trava_ocupada_sonda_sem_criar_nem_segurar`)
- [x] m6 — `arquivos.texto_json` canônico (chamar, isolada, orquestrador, persistencia, sanidade)
- [x] m7 — `arquivos.gravar_atomico_bytes` no `compactar`
- [x] m8 — `.gitignore` sem o Teste e sem o `backtest/` da Validação por padrão (conferido com `git check-ignore`;
  pendência para o usuário confirmar)
- [x] m9 — `EstadoRodada.fase`/`decisao_em`

## Verification
VERIFICATION REPORT
-------------------
Claim: todas as correções da review thermo-nuclear da Tarefa 5.0 aplicadas; testes novos passam e não há regressão
(as 6 falhas são as mesmas do baseline: Vault real com "drawdown" do Lote `risco-001`, pendência `[prd-analista #4]`).
Command: `uv run pytest -q -p no:cacheprovider` (log em `data/logs/task5_review_fix_pytest.out`) + `uv run ruff check src tests`,
`uv run ruff format --check src tests`, `uv run mypy src`
Exit code: 1 (só pelas 6 falhas pré-existentes); ruff/mypy 0
Output summary: `6 failed, 2985 passed, 38 deselected in 712.13s`; falhas = `test_vault_materializar_temporal.py` (2) e
`test_vault_nucleo_real.py` (4), idênticas ao baseline (`VazamentoNaCopia: ... 00-mapa.md: 'drawdown'; risco/mapa-risco.md:
'drawdown'`); `tests/unit/rodada` + `tests/integracao/rodada` + `tests/unit/test_arquivos.py`: todos passando; ruff
"All checks passed!", mypy "no issues found in 162 source files".
Verdict: PASS

---

# Verification Report — Task 5 (correções da review 2 thermo-nuclear)

## Itens da review
- [x] Conta na retomada compara `estado.json` **e** `ordens.jsonl` (`_ContaGravada`; `test_retomada_recusa_ordens_da_conta_alteradas_por_fora`)
- [x] Divergência com origem: `RodadaDivergente(em_decisao=)`, sem prefixo fixo em `_executar`; `parar` com `decisao_em`
  (asserts de `fase`/`decisao_em` nos testes de Conta alterada e de Decisão a refazer)
- [x] `_Execucao` com `contagem`/`uso` não opcionais (`__post_init__`) e construída com argumentos nomeados
- [x] `backtest.painel.pregoes_entre` usado por `painel_da_base` e `_pregoes_do_split`
- [x] Conta corrompida → `RodadaDivergente` dentro do `try` → `invalida` (`test_retomada_com_conta_corrompida_deixa_a_rodada_invalida`)
- [x] Código por Decisão: `ResumoDecisao.codigo` (`CodigoDecisao`) gravado pela Rodada e pela Decisão isolada
  (`test_retomada_recusa_configuracao_diferente`, `test_decidir_grava_o_registro_completo`); não foi para o `rodada.yaml`
  (`ConfigRodada` não muda depois de criada)
- [x] `EstadoRodada.causa` (`limite_de_uso`/`vault_divergente`/`vazamento`/`violacao`/`divergencia`) no lugar de um
  status novo (a techspec fixa os 4 status); CLI mostra a causa; pendência para o usuário
- [x] `backtest.rodada._registrando`; `AberturaDaRodada._base` privado

## Verification
VERIFICATION REPORT
-------------------
Claim: todas as correções da review 2 da Tarefa 5.0 aplicadas; testes novos passam e não há regressão (as 6 falhas são
as mesmas do baseline: Vault real com "drawdown" do Lote `risco-001`, pendência `[prd-analista #4]`).
Command: `uv run pytest -q -p no:cacheprovider` (log em `data/logs/task5_review2_fix_pytest.out`) + `uv run ruff check src tests`,
`uv run ruff format --check src tests`, `uv run mypy src`
Exit code: 1 (só pelas 6 falhas pré-existentes); ruff/mypy 0
Output summary: `6 failed, 2987 passed, 38 deselected in 683.41s`; falhas = `test_vault_materializar_temporal.py` (2) e
`test_vault_nucleo_real.py` (4), idênticas ao baseline; `tests/unit/rodada` + `tests/integracao/rodada` +
`test_analista_chamar.py`: `86 passed`; ruff "All checks passed!", mypy "no issues found in 162 source files".
Verdict: PASS

---

# Verification Report — Task 5 (correções da review 3 thermo-nuclear)

## Itens da review
- [x] M1: um só modelo do código, `backtest.persistencia.Codigo` + `Codigo.atual()`; `CodigoGravado` e `CodigoDecisao`
  apagados; `ConfigRodada.codigo`, `ResumoDecisao.codigo`, `_Preparo.codigo`, `_Execucao.codigo` com o mesmo tipo;
  sem conversão (`codigo=preparo.codigo`); `_preparar` e `decidir_isolada` chamam `Codigo.atual()`; formato em disco igual
- [x] m1: `RegistroInvalido` vira `RodadaDivergente` (`_contar`, `_ler_registro`), e a abertura da execução fica
  protegida (`_invalidar_na_abertura`): Rodada `invalida`/`divergencia`, e a 2ª retomada recusa
  (`test_retomada_com_registro_de_decisao_corrompido_deixa_a_rodada_invalida[resultado.json|uso.json]`)
- [x] m2: código misto provado (`test_retomada_com_outro_codigo_grava_o_codigo_de_cada_decisao`: pausa em `DATAS[2]`,
  `DATAS[:2]` com o código da criação, `DATAS[2:]` com o da retomada)
- [x] m3: `_Execucao.abrir(...)` carrega a Conta gravada e a contagem; a única mutação de `conta_gravada` é a conferência
- [x] m4: `AvisoDecisao.status: Status`; docstring de `rodada rodar` corrigido

## Verification
VERIFICATION REPORT
-------------------
Claim: todas as correções da review 3 da Tarefa 5.0 (M1, m1–m4) aplicadas; testes novos passam; nenhuma regressão (as 6
falhas são as do baseline: o Vault real tem "drawdown" vindo do Lote `risco-001`, pendência `[prd-analista #4]`).
Command: `uv run pytest -q -p no:cacheprovider` (log em `data/logs/pytest_task5_r3.log`) + `uv run ruff check src tests`,
`uv run ruff format --check src tests`, `uv run mypy src`
Exit code: 1 (só por causa das 6 falhas pré-existentes); ruff/mypy 0
Output summary: `6 failed, 2990 passed, 38 deselected in 715.38s`; falhas = `test_vault_materializar_temporal.py` (2) e
`test_vault_nucleo_real.py` (4), iguais às do baseline; `tests/unit/rodada` + `tests/integracao/rodada` +
`tests/unit/analista`: `202 passed`; ruff "All checks passed!", "377 files already formatted"; mypy "no issues found
in 162 source files".
Verdict: PASS
