# Verification Report — Task 3

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. PRD (Integridade, RF-31/32/34), techspec ("Interfaces Principais", "Modelos de Dados",
"Integridade da Avaliação") e ADRs 0002/0006/0007 são coerentes. Dependência: Tarefa 2.0 `completed`.
Refinamento (não conflito): a techspec dizia `PARTITION BY chave` para a versão vigente; a implementação usa
`PARTITION BY documento` (versão inteira por documento), que é o que RF-11/12 e ADR 0006 pedem. Techspec atualizada.
Refinamento (não conflito): o requisito fala em "views DuckDB filtradas por `liberado_em <= D`"; a implementação registra
no DuckDB `pyarrow.dataset`s já filtrados (o DuckDB nunca recebe o caminho dos Parquets) e só cria VIEW SQL para a
versão vigente das tabelas versionadas. Isso permite travar a conexão (`enable_external_access=false`), de modo que
`sql()` não alcança arquivo sem filtro. Techspec atualizada.

## Pre-Change Signal
- git diff --stat baseline: diretório não é repositório git (`git status` falha); baseline registrado pela suíte.
- Test baseline: 257 testes, 257 passando, 0 falhando (1 deselecionado `-m rede`); `mypy` (18 arquivos) e `ruff` limpos.

## Execution Checklist
- [x] 3.1 Testes de `liberacao` caso a caso (cada linha da tabela, sexta→segunda, véspera de feriado, Focus com segunda de Carnaval, Selic futura, antes do 1º pregão) e implementação — `tests/unit/regras/test_liberacao.py` (30)
- [x] 3.2 Schemas e registro com testes de validação — `tests/unit/tabelas/test_registro.py`, `test_escrita.py` (schema inválido não grava nada)
- [x] 3.3 Escritor particionado idempotente com teste de hash — `test_mesma_entrada_gera_arquivo_identico`, `test_segunda_carga_nao_baixa_de_novo_e_gera_os_mesmos_parquets` (agora com `carga_id` diferente na 2ª carga); na base real, 2 cargas (20261009T232737Z e 20261009T232915Z) → 51 Parquets idênticos por sha256
- [x] 3.4 `BaseEm` (relações filtradas, versão vigente v1/v2, `BaseNaoApta`) com tabelas sintéticas — `tests/unit/pit/test_base_em.py` (34)
- [x] 3.5 Teste de propriedade (hypothesis) por Split varrendo todo o registro, gerando dados a partir do schema — `tests/integracao/test_anti_lookahead.py` (4 Splits × 25 exemplos + testes do teste: sem filtro e menor versão são acusados)
- [x] 3.6 COTAHIST nos schemas canônicos (`publicado_em = liberado_em = pregão`, `qualidade=original`, `fonte=cotahist`, `carga_id` do bruto) e base real regravada
- [x] 3.7 Subcomando `mercado dados consultar --em D [--permitir-nao-apta] [--csv] [--linhas N] "<sql>"` — `tests/unit/test_cli.py`
- [x] 3.8 Todos os testes
- [x] Critério: nenhum caminho público de leitura devolve `liberado_em > D` (relações, `sql()`, métodos; catálogo exato; `read_parquet`/`ATTACH`/`COPY`/`SET` bloqueados)
- [x] Critério: o teste de propriedade cobre toda tabela registrada sem edição (dados sintéticos derivados do schema de cada `Tabela` de `REGISTRO`)
- [x] Critério: tabela versionada `BaseEm(antes_v2)` → v1, `BaseEm(depois_v2)` → v2 inteira
- [x] Critério: `BaseEm` recusa base não apta (e sem/inválido `estado.json`)
- [x] Testes de unidade: liberação, schemas, escrita idempotente, seleção de versão, BaseNaoApta
- [x] Testes de integração: COTAHIST de fixture → Parquet canônico → `BaseEm(D).precos()`/`opcoes()`; propriedade anti-lookahead (sintética e na base de fixture)
- [x] Req. 1 `regras/liberacao.py` = tabela da techspec (17h; sem hora -> próximo pregão após) — `src/mercado/regras/liberacao.py`, `tests/unit/regras/test_liberacao.py`
- [x] Req. 2 `tabelas/schemas.py` com schemas canônicos e colunas comuns — `test_registro.py::test_colunas_comuns_da_techspec`, `test_schemas_do_cotahist_terminam_com_as_colunas_comuns`
- [x] Req. 3 `tabelas/registro.py` com chave, versionada e coluna de versão (+ partição e documento) — `test_registro.py`
- [x] Req. 4 escrita idempotente por partição `ano=AAAA` — `test_escrita.py::test_mesma_entrada_gera_arquivo_identico`, `test_reescreve_a_particao_inteira...`, integração com 2ª carga de outro `carga_id`, base real 51/51 sha256 iguais
- [x] Req. 5 `BaseEm(D)` com os métodos da techspec; relações filtradas; versão vigente; `sql()` só vê filtradas — `tests/unit/pit/test_base_em.py` (`test_so_as_relacoes_do_registro_sao_visiveis`, `test_sql_nao_alcanca_arquivos...`, v1/v2), `test_anti_lookahead.py`
- [x] Req. 6 `estado.json` + `BaseNaoApta` (+ `permitir_nao_apta`) — `test_base_nao_apta_e_recusada`, `test_base_sem_estado_e_recusada`, `test_estado_invalido_e_recusado`, `tests/unit/qualidade/test_estado.py`
- [x] Req. 7 `pregoes`/`precos`/`opcoes` migrados (liberados no próprio pregão) — `test_cotahist.py::test_tabelas_no_schema_canonico_liberadas_no_proprio_pregao`, `test_carga_id_de_cada_linha_e_o_do_bruto_de_origem`; base real regravada (17 anos, `erros {}`)
- [x] Req. 8 `mercado dados consultar --em D "<sql>"` — `tests/unit/test_cli.py::test_consultar_*`; smoke na base real
- [x] Etapa 4b: leitura só por `BaseEm`; nada com `liberado_em > D`; sem credenciais; regras só em `mercado.regras`; `Decimal`; artefatos determinísticos (sem relógio: `carga_id` vem do manifesto)

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 3.0 implementada; suíte offline inteira passa, sem regressão; lint, formato e tipos limpos.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy` ; `uv run pytest -m rede -q`
Exit code: 0 (todos)
Output summary: `383 passed, 1 deselected in 107.94s`; ruff "All checks passed!", "46 files already formatted"; mypy "Success: no issues found in 25 source files"; rede "1 passed".
Smoke na base real (`data/`, sem estado.json → `permitir_nao_apta`): `BaseEm(2015-06-01).precos(["PETR4"])` 1340 linhas até 2015-06-01 em 0,23 s; `opcoes("PETR4")` 122551 linhas em 0,18 s; `mercado dados consultar --em 2020-03-16` sem a flag sai com 2.
Verdict: PASS

## Correções da review thermo-nuclear (rodada seguinte)
- `regras/liberacao.expr_liberado_no_pregao`: mantida; docstring diz que é a identidade por definição e existe para a regra ter um único dono (índices, Tarefa 5, devem chamá-la).
- `tabelas/registro.Tabela.versionada` removida; `relacoes` e `tests/unit/tabelas/test_registro.py` usam `versionamento is not None`.
- `tabelas/escrita.validar_particoes` (público) + `validar_schema` no laço viraram `_validar(df, tabela, anos)` privado.
- `fontes/cotahist.carregar_cotahist`: `SchemaInvalido` vai para `ResumoCotahist.erros` (docstring: `KeyError` de tabela fora do registro é bug e interrompe); novo teste `test_schema_fora_do_canonico_vai_para_erros_e_a_carga_segue`.
- `fontes/cotahist._sem_registros_repetidos`: `carga_id` saiu de `identificacao` (volta a ser checado como valor).
- `cli.consultar`: docstring do módulo, do comando e help de `--permitir-nao-apta` dizem que a saída é 0 mesmo com base não apta.

VERIFICATION REPORT
-------------------
Claim: Correções da review aplicadas; suíte offline inteira passa; lint, formato e tipos limpos.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy`
Exit code: 0 (todos)
Output summary: `384 passed, 1 deselected in 71.41s`; ruff "All checks passed!", "46 files already formatted"; mypy "Success: no issues found in 25 source files".
Verdict: PASS

## Correções da review thermo-nuclear (3ª rodada)
- `tests/integracao/test_anti_lookahead.py::test_a_propriedade_detecta_versao_errada`: o monkeypatch de `DuckDBPyConnection.execute` agora só troca `max(` por `min(` em consultas `CREATE VIEW` (a view versionada de `BaseEm`); as checagens `max(liberado_em)` de `violacoes()` e as leituras de `_linhas` ficam intactas. O teste também afirma que exatamente uma view foi adulterada, para não passar pelo motivo errado se a view mudar de caminho.

VERIFICATION REPORT
-------------------
Claim: Correção da review (3ª rodada) aplicada; suíte offline inteira passa; lint, formato e tipos limpos.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy`
Exit code: 0 (todos)
Output summary: `384 passed, 1 deselected in 71.73s`; ruff "All checks passed!", "46 files already formatted"; mypy "Success: no issues found in 25 source files".
Verdict: PASS

## Correções da review thermo-nuclear (4ª rodada)
- `pit/base_em`: `_estado_exigido` virou `_estado_e_motivo(cfg) -> (Estado | None, motivo | None)` (só lê e diagnostica: ausente, inválido ou apta=false); o construtor decide uma vez: sem `permitir_nao_apta` levanta `BaseNaoApta(motivo)`, com a opção faz `log.warning(motivo)`. O motivo fica em `BaseEm.motivo_nao_apta`.
- `cli.consultar`: o aviso no stderr imprime `base.motivo_nao_apta` (ex.: "estado.json não existe", "inválido") em vez do texto genérico.
- `BaseEm.d` e `BaseEm.estado` viraram `@property` somente leitura sobre `_d`/`_estado` (mais `motivo_nao_apta`); `NAO_LEITURA` em `test_anti_lookahead.py` ganhou `d`, `estado`, `motivo_nao_apta`.
- Testes novos: `test_permitir_nao_apta_expoe_e_loga_o_motivo` (3 casos), `test_d_e_estado_sao_somente_leitura` (3), `test_estado_invalido_e_recusado` checa o log, `test_consultar_com_estado_invalido_mostra_o_motivo`.

VERIFICATION REPORT
-------------------
Claim: Correções da review (4ª rodada) aplicadas; suíte offline inteira passa; lint, formato e tipos limpos.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy`
Exit code: 0 (todos)
Output summary: `391 passed, 1 deselected in 71.99s`; ruff "All checks passed!", "46 files already formatted"; mypy "Success: no issues found in 25 source files".
Verdict: PASS
