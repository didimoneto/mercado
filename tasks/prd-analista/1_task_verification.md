# Verification Report — Task 1

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (só `tasks/prd-analista/1_task.md` com `status: in_progress`); HEAD e042c69.
- Test baseline (`uv run pytest -q`): 2566 testes, 2559 passing, 7 failing (pré-existentes: 6 do Vault real
  `knowledge/` — `VazamentoNaCopia` 'drawdown', registrado em PENDENCIAS `[backtest #1]` — e
  `test_backtest_referencia.py::test_cli_sanidade_reprovada_e_aprovada`, sensível ao hash do `git diff`).

## Etapa 0
Nenhum conflito detectado entre PRD, TechSpec e ADRs. Dependências: nenhuma.

## Execution Checklist
- [x] 1.1 Base sintética com canários (`tests/fixtures/base_sintetica/`, `com_canarios`, `CANARIOS`)
- [x] 1.2 Indicadores técnicos com testes de valor conhecido e de janela (`test_snapshot_tecnicos.py`, 16 testes)
- [x] 1.3 Gerador: estrutura, seções, determinismo, orçamento (`test_snapshot_gerar.py`, 18 testes)
- [x] 1.4 Scanner com testes positivos e negativos (`test_snapshot_vazamento.py`, 9 testes; `test_vault_termos_ocultos.py`)
- [x] 1.5 Propriedade dos canários com hypothesis (12 exemplos × D aleatório × com/sem posição; também por sementes avulsas)
- [x] 1.6 CLI `mercado analista snapshot` (`test_snapshot_cli.py`, 6 testes) e 20 datas da base real (2012–2022) com
  scanner e orçamento — base não apta, rodado com `permitir_nao_apta` (pendência registrada)
- [x] 1.7 Todos os testes rodados
- [x] Critério: nenhum canário em nenhum Snapshot do teste de propriedade (e Snapshot com canários == Snapshot limpo, byte a byte)
- [x] Critério: mesmo D + mesma base + mesma Conta → mesmo hash (`test_mesma_entrada_mesmos_bytes_e_hash`)
- [x] Critério: orçamento (resumo ≤ 8000, detalhe ≤ 3000 tokens aprox.) na base sintética e em 20 datas reais
- [x] Testes de unidade: técnicos, ContaView, formato, gerador, scanner
- [x] Testes de integração: canários (propriedade), CLI, base real (`-m lento`)
- [x] Requirements: técnicos completos; resumo/macro/carteira/eventos/ativos/manifesto com aviso de simulação;
  ContaView somente leitura; formatação determinística; vazamento (3 formatos de data, notas ocultas, canários); CLI
- [x] Etapa 4b: leitura só por `BaseEm(D)`; nada liberado depois de D (canários); sem credenciais, sem corretora,
  sem relógio do sistema; dinheiro da Conta em `Decimal`; nada da carga no Snapshot (testado)
- [x] `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy` (strict) limpos

## Verification
VERIFICATION REPORT
-------------------
Claim: Snapshot nomeado, técnicos, scanner, canários e CLI implementados; sem regressões.
Command: uv run pytest -q -p no:cacheprovider
Exit code: 1 (apenas falhas pré-existentes do Vault real)
Output summary: 6 failed, 2633 passed, 37 deselected in 570.93s — as 6 falhas são o subconjunto já falhando no
baseline (Vault real `knowledge/`, 'drawdown'); o teste de sanidade do baseline agora passa. 73 testes novos passam.
Command: uv run pytest -q -p no:cacheprovider tests/unit/snapshot tests/integracao/snapshot tests/unit/vault
Exit code: 0 — 659 passed, 1 deselected
Command: uv run pytest -q -m lento tests/integracao/snapshot/test_snapshot_base_real.py
Exit code: 0 — 1 passed (20 datas; resumo 2,2k–3,0k tokens; scanner limpo)
Verdict: PASS

---

# Verification Report — Task 1 (correções da review thermo-nuclear, 2026-10-11)

## Itens da review aplicados
- [x] M1 `gerar.py` (1027 linhas) decomposto: `leitura.py` (254), `resumo.py` (290), `detalhes.py` (438),
  `manifesto.py` (111), `conhecidas.py` (112); `gerar.py` com 96 linhas (orquestração + orçamento).
- [x] M2 `DataFutura` com `locais` (arquivo + seção) e `so_mes`; o scanner só aceita a data nos locais dela; consulta
  independente `conhecidas.datas_conhecidas_em_d(base, d)` usada por `isolado` (e pelos testes), nunca o manifesto;
  testes negativos (data permitida em `macro.md`, histórico de preços, outra seção, mês por extenso não citado;
  provento de outro ticker).
- [x] M3 `backtest.risco.limites_da_conta` usada por `_avaliar_abertura`, `risco_opcoes` e `conta_view`;
  `risco_por_operacao` = `risco_da_operacao(p, 5, cfg)`; testes com `fator_conviccao[4]` != 1.
- [x] M4 Teses de `ordens.jsonl` na Conta persistida (`teses_de_abertura`); teste de CLI confere a Tese em
  `carteira.md` e `resumo.md`.
- [x] M5 Vault inexistente/ilegível → saída 1; `--sem-vault` → "scanner sem notas ocultas"; 3 testes de CLI novos.
- [x] m1–m6 (técnicos do IBOV por série de fechamentos, constantes nomeadas, constantes de saída,
  `renderizar_snapshot` removido, frase da amplitude, `pregoes_ate`).

## Verification
VERIFICATION REPORT
-------------------
Claim: todas as correções da review aplicadas; sem regressões.
Command: uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
Exit code: 0 (All checks passed; 332 files already formatted; mypy strict: no issues in 139 source files)
Command: uv run pytest -q tests/unit/snapshot tests/integracao/snapshot
Exit code: 0 — 81 passed, 1 deselected
Command: uv run pytest -q tests/unit/backtest
Exit code: 0 — 618 passed (com test_snapshot_conta), inclusive os testes de bytes idênticos da persistência
Command: uv run pytest -q -m lento tests/integracao/snapshot/test_snapshot_base_real.py
Exit code: 0 — 1 passed (20 datas reais com o scanner por local; resumo 2,2k–3,0k tokens, detalhe máx. 2,65k)
Command: uv run pytest -q -p no:cacheprovider (suíte inteira)
Exit code: 1 — 6 failed, 2645 passed, 37 deselected in 575s. As 6 falhas são as mesmas que já falhavam antes
(Vault real `knowledge/`, `VazamentoNaCopia` 'drawdown' do Lote risco-001 em staging; PENDENCIAS `[backtest #1]`,
decisão reservada ao usuário); nenhuma falha em código tocado por esta tarefa.
Verdict: PASS (com as 6 falhas antigas do Vault real fora do escopo)
Ressalva: o `gerar.py` anterior não estava no git (pasta `snapshot/` não versionada), então a equivalência do conteúdo
renderizado foi conferida pelas asserções de texto dos testes e pela leitura de `resumo.md`/`eventos.md` gerados, não
por comparação byte a byte; a única mudança de texto intencional é a frase da amplitude (m5) e o rótulo da convicção.

---

# Verification Report — Task 1 (2ª review thermo-nuclear: 10 itens menores, 2026-10-11)

## Itens da review aplicados
- [x] `Manifesto.datas_futuras`, `conhecidas.mostradas` e `_MANIFESTO` removidos; `gerar.py` não importa mais
  `conhecidas` (uma consulta a menos por Snapshot); nenhuma data é permitida em `manifesto.json`. Teste
  `test_manifesto_lista_as_datas_da_consulta_independente` removido; `test_manifesto_e_hash` confere que o manifesto
  não tem `datas_futuras` nem o vencimento 2012-03-19.
- [x] `snapshot/secoes.py` (EVENTOS, EVENTOS_IPE, PROVENTOS, VENCIMENTOS_OPCOES, POSICOES, como prefixos) usado por
  `resumo.py`, `detalhes.py` e `conhecidas.py`.
- [x] `tests/unit/snapshot/test_snapshot_conhecidas.py` (4 testes): provento anunciado só em `ativos/BBDC4.md`
  (o dividendo/JCP do brinquedo aprovado no pregão 5 e com data-com no 14 é de **BBDC4**, não PETR4 como dizia a
  review), nada em `ativos/VALE3.md`; o scanner aponta a data-com injetada em `ativos/VALE3.md`; provento ainda não
  liberado não é conhecido; Evento com "abril de 2012" → `so_mes=True`.
  O teste achou um bug real no scanner: um `so_mes` permitido liberava também o dia 1 do mês em ISO/BR
  (`2012-04-01`). Corrigido em `vazamento._permitida` (um formato não libera o outro) com teste de regressão em
  `test_snapshot_vazamento.py`.
- [x] `snapshot/celulas.py` (`como_float`, `relativo`, `por_ticker`, `cdi_anual`, `DIAS_UTEIS_ANO`) e
  `snapshot/tabelas.py` (`focus_tabela`, `prazo_anos`, `proventos_linhas`, `FOCUS_INDICADORES`,
  `CABECALHO_PROVENTOS`, `DIAS_POR_ANO`); `resumo` não depende mais de `detalhes`.
- [x] `vazamento._na_secao` só confere a seção (o filtro por arquivo é feito uma vez, guardando os locais do arquivo).
- [x] `LimitesConta` sem `patrimonio`/`cfg`: `riscos_por_conviccao: tuple[Decimal, ...]` (= `risco_da_operacao(p, c,
  cfg)` para c em 1..5); `risco_da_operacao(conv)` indexa com guarda (`ValueError` fora de 1..5, sem índice negativo).
- [x] Docstring de `conhecidas` corrigida (compartilha janelas com `leitura`, não dados);
  `PREGOES_HISTORICO_OPCOES = 263` própria e documentada (mesmo valor de antes, sem import de `tecnicos`).
- [x] `backtest.avanco.ler_conta_e_ordens` lê estado e Ordens da mesma cópia (`_ler_da_conta(diretorio, *nomes)`);
  `isolado.conta_persistida` usa; teste de integração simula a troca terminando entre as duas leituras.
- [x] Grupo `analista` em `src/mercado/cli_analista.py` (94 linhas), registrado com `app.add_typer`; `cli.py` 962 → 894.
- [x] PENDENCIAS: linha de correção acrescentada ao item `[prd-analista #1]` de formato.
- [ ] Não aplicado: `Tecnicos` dataclass tipada — a própria review diz "Later"; mexe em `SCHEMA_TECNICOS` e nos testes
  de técnicos; fica para antes da Tarefa 2 (registrado na memória).

## Verification
VERIFICATION REPORT
-------------------
Claim: os 10 itens da 2ª review aplicados (exceto a dataclass `Tecnicos`, adiada pela própria review); sem regressões.
Command: uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
Exit code: 0 (All checks passed; formatado; mypy strict: no issues in 143 source files)
Command: uv run pytest -q tests/unit/snapshot tests/integracao/snapshot
Exit code: 0 — 84 passed, 1 deselected (após o último ajuste de lint)
Command: uv run pytest -q tests/unit/backtest/test_risco.py tests/integracao/backtest/test_backtest_avanco.py
Exit code: 0 — 61 passed
Command: uv run pytest -q -m lento tests/integracao/snapshot/test_snapshot_base_real.py
Exit code: 0 — 1 passed (20 datas reais; scanner limpo com a política de locais)
Command: uv run pytest -q (suíte inteira)
Exit code: 1 — 6 failed, 2649 passed, 37 deselected in 568s. As 6 falhas são as mesmas de antes (Vault real
`knowledge/`, `VazamentoNaCopia` 'drawdown' do Lote risco-001 em staging; PENDENCIAS `[backtest #1]`, decisão do
usuário); nenhuma em código tocado por esta tarefa.
Verdict: PASS (com as 6 falhas antigas do Vault real fora do escopo)

---

# Verification Report — Task 1 (3ª review thermo-nuclear, itens n1–n9)

## Checklist
- [x] n1: `backtest.avanco.ler_ordens_da_conta` apagada; docstring de `ler_conta_e_ordens` sem a menção (é a única
  leitura das Ordens).
- [x] n2: uma só `DataNaoEPregao(ValueError)` em `mercado.regras.calendario`; `vault.materializar` e `snapshot.leitura`
  a importam e levantam (o nome segue acessível em `vault.materializar`). Testes importam de `regras.calendario`.
- [x] n3: `cli_analista.py` importa `DataNaoEPregao` sem alias; `_FORMATO_DATA` duplicado virou
  `mercado.cli_comum.FORMATO_DATA` (módulo novo, sem ciclo), usado por `cli.py` e `cli_analista.py`. Não foi para
  `mercado.config` porque o import de `config` em `cli.py` passaria de 120 colunas (contra n7).
- [x] n4: `test_snapshot_vazamento.py` sem `Local(arquivo="manifesto.json")` (agora `opcoes/PETR4.md`; o teste da pasta
  confere que a data permitida em outro arquivo é vazamento no `manifesto.json`);
  `test_nenhuma_data_conhecida_e_permitida_no_manifesto` (3 datas) em `test_snapshot_conhecidas.py`; linhas velhas da
  memória (`manifesto.datas_futuras`) reescritas.
- [x] n5: seção do resumo renomeada para `secoes.AGENDA = "## Agenda"` (fronteira de palavra não resolveria:
  `"## Eventos (IPE)"` começa com `"## Eventos "`); `tests/unit/snapshot/test_snapshot_secoes.py` confere que nenhuma
  constante é começo de outra e que o local da Agenda não libera a seção Eventos (IPE).
- [x] n6: `Local` e `DataFutura` são `@dataclass(frozen=True, order=True)` (docstring: só em memória; se a tarefa 5
  gravar, a serialização fica com quem grava). `Local.secao: str = ""` (vazia = arquivo todo; `None` quebraria
  `order=True`); `_na_secao` = `secao.startswith(x.secao)`; `conhecidas._ordenados` removido (`sorted(locais)`).
- [x] n7: import de `mercado.config` em `cli.py` de volta a uma linha.
- [x] n8: `base_sintetica.evento(...)` e `acrescentar(tabelas, tabela, linhas)` públicos (docstring do módulo e
  `LEIAME.md`); testes sem `s._evento`/`s._quadro`.
- [x] n9: `isolado.conta_persistida` levanta `EstadoInvalido` com linha inválida no `ordens.jsonl` (CLI: saída 1, nada
  gerado); teste `test_conta_com_ordem_invalida_e_erro_sem_gerar_nada`.

## Verification
VERIFICATION REPORT
-------------------
Claim: os 9 itens (n1–n9) da 3ª review aplicados; nenhum contradiz PRD/techspec/ADRs; sem regressões.
Command: uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
Exit code: 0 (All checks passed; 339 files already formatted; mypy strict: no issues in 144 source files)
Command: uv run pytest -q tests/unit/snapshot tests/integracao/snapshot tests/unit/vault/test_vault_materializar.py
Exit code: 0 — 174 passed, 1 deselected
Command: uv run pytest -q -m lento tests/integracao/snapshot/test_snapshot_base_real.py
Exit code: 0 — 1 passed (20 datas reais; scanner limpo com a seção `## Agenda`)
Command: uv run pytest -q (suíte inteira)
Exit code: 1 — 6 failed, 2656 passed, 37 deselected in 600s. As 6 falhas são as mesmas da rodada anterior, todas do
Vault real `knowledge/` (`VAULT_PADRAO`): 5 × `VazamentoNaCopia` 'drawdown' (`00-mapa.md`, `risco/mapa-risco.md`) e
`test_propriedade_copia_nao_menciona_nota_oculta` (nota real `2026-09-30` citada no `.origem.json`); PENDENCIAS
`[backtest #1]`, decisão do usuário; nenhuma em código tocado por esta tarefa.
Verdict: PASS (com as 6 falhas antigas do Vault real fora do escopo)
