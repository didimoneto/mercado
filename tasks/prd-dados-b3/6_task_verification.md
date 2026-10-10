# Verification Report — Task 6

## Pre-Change Signal
- git diff --stat baseline: sem diferenças (`git status --short` vazio no início da tarefa)
- Test baseline: 1159 tests, 1159 passing, 0 failing (`uv run pytest -q`, 12 deselected)
- Etapa 0: nenhum conflito PRD/TechSpec/ADR detectado (ADR 0006 e 0007 coerentes com a techspec); dependências 3.0 e 4.0 `completed`.
- Context7 indisponível (ToolSearch "context7" sem resultado): polars 2.0.0, DuckDB 1.5.6 e defusedxml conferidos por introspecção/experimento.

## Execution Checklist
=== CHECKLIST PRE-IMPLEMENTACAO ===
1. [x] 6.1 Fixtures: recortes DFP 2025 (Energisa reapresentada v1→v3, Bradesco v1→v2), DFP 2010, ITR 2011 e 2025, FCA 2025/2026 (troca ELET→AXIA), IPE 2025, documentos ENET novo (Energisa DFP 2025 v1/v3, ITR 3T2025) e antigo (ITR 3T2011 v1/v2, DFP 2010), pregões — `tests/fixtures/cvm/` + LEIAME + `gerar_recortes.py`
2. [x] 6.2 Cadastro FCA com testes (troca de ticker ELET3/5/6 → AXIA3/7) — `fontes/cvm_cadastro.py`, `test_cvm_cadastro.py`, `test_cvm_pit.py::test_troca_de_ticker_via_base_em`
3. [x] 6.3 Demonstrações CSV com testes — `fontes/cvm_demonstracoes.py`, `test_cvm_demonstracoes.py`
4. [x] 6.4 Parser XML novo e antigo + validação cruzada XML × CSV — `fontes/cvm_versoes.py` (`ler_xml_novo`, `ler_xml_antigo`, `comparar_com_csv`); última versão bate conta a conta nos 4 documentos (2 formatos × DFP/ITR)
5. [x] 6.5 Downloader de versões (fila priorizada, retomada, limite, descarte do PDF via `Armazem.obter(preparar=)`) com testes com mock — `test_cvm_versoes.py`, `test_armazem.py`, `test_extracao.py`
6. [x] 6.6 Capital: o arquivo **existe** nos ZIPs DFP/ITR só de 2020 em diante; carregado do CSV (escala inferida) e dos XMLs das versões; alternativa FRE registrada (PENDENCIAS/MEMORY)
7. [x] 6.7 IPE com testes — `fontes/cvm_ipe.py`, `test_cvm_ipe.py`
8. [x] 6.8 Indicadores SQL com resultado conhecido (empresa sintética com 5 trimestres + banco) — `derivados/indicadores.sql`, `regras/fundamentos.py`, `test_indicadores.py`
9. [x] 6.9 Integração: `BaseEm` antes/depois da reapresentação devolve v1 e v3 (Energisa) / v1 e v2 (Bradesco) — `tests/integracao/test_cvm_pit.py`
10. [x] 6.10 Rodar todos os testes — 1266 passed
11. [x] Critério: para a empresa de fixture com reapresentação, `BaseEm` devolve a versão certa em cada D (12/03 nada; 13/03 v1 original; 16/03 v3)
12. [x] Critério: indicadores da empresa sintética iguais aos calculados à mão (`test_indicadores_da_empresa_sintetica_iguais_aos_calculados_a_mao`, rel 1e-12)
13. [x] Critério: falha de download de versão original vira `qualidade='revisado'` e não interrompe (hoje `test_versao_sem_documento_fica_de_fora_e_a_seguinte_vira_revisado`, após a correção da review; `test_normalizar_le_as_versoes_e_um_documento_ruim_nao_interrompe`)
14. [x] Critério: Eventos liberados no pregão seguinte à entrega (`test_eventos_liberados_no_pregao_seguinte_a_entrega`, `test_evento_liberado_no_pregao_seguinte_a_entrega`)
15. [x] Testes de unidade: FCA, CSVs, XML (novo e antigo), downloader, IPE, indicadores
16. [x] Testes de integração: seleção de versão via `BaseEm`; anti-lookahead cobre `demonstracoes`, `capital`, `eventos` e `empresas` (registro → `test_anti_lookahead.py`, inclusive `indicadores()`, `demonstracoes()`, `eventos()` em `CHAMADAS`)
17. [x] Req: `cvm_cadastro` → `empresas` com ticker, CNPJ e período (início/fim), versionada por FCA
18. [x] Req: `cvm_demonstracoes` com cópia datada (anos recentes) → `demonstracoes` com `versao` = versão do CSV/índice
19. [x] Req: `cvm_versoes` (0,5 req/s, retry do `Http`, retomável pelo manifesto, prioridade, PDF descartado, defusedxml; formato antigo confirmado com fixture: `ValorContaN` = período N)
20. [x] Req: validação cruzada; versão indisponível → `revisado`
21. [x] Req: `capital` (confirmado: só desde 2020 nos ZIPs; FRE registrada como alternativa)
22. [x] Req: `cvm_ipe` → `eventos`; calendário de resultados = Eventos da categoria "Calendário de Eventos Corporativos" (datas no documento)
23. [x] Req: `indicadores.sql` em `BaseEm` (TTM, 4T = DFP − 9M, balanço último liberado, valor de mercado Σ classes, P/L, P/VP, EV/EBITDA, ROE, ROIC, margens, DL/EBITDA, DY 12m com `proventos`)
===================================

Etapa 4b (integridade e segurança):
- [x] Leitura por D só via `BaseEm` (indicadores sobre as relações já filtradas; nenhum consumidor lê Parquet)
- [x] Nada com `liberado_em > D` (anti-lookahead de propriedade cobre as 4 tabelas novas e `indicadores()`; `liberado_em` do indicador = maior entre os insumos)
- [x] Arquivos baixados não confiáveis: ZIPs só por `Armazem.ler_do_zip`/`listar_zip`/`regravar_zip_sem` (limites de tamanho, razão, aninhamento, nomes seguros); XML por `defusedxml`
- [x] Sem credenciais, sem corretora; regras de mercado em `mercado.regras` (`liberacao.liberado_entrega_cvm`, `fundamentos`)
- [x] Determinismo: mesma entrada → mesmos Parquets (`test_carga_repetida_gera_parquets_identicos`); sem relógio nos artefatos

## Validação com dados reais (cópia em scratchpad, não em `data/`)
- Carga real 2010–2026 (`data/logs/carga_cvm_task6.py <copia> 2010 2026-10-10 cadastro,ipe,demonstracoes`): FCA 17 anos (4.213 linhas, tickers só a partir do FCA 2018 — o campo vem vazio antes), IPE 17 anos (637.558 eventos, `num_protocolo` único em todos os anos), DFP/ITR 17 anos (24,16 mi linhas em `demonstracoes`, 90 MB de Parquet; 20.946 linhas em `capital`, 10% com escala desconhecida); 7.550 versões anteriores no índice; ~2 min de normalização.
- Surpresas reais tratadas: IPE até 2015 com `numSequencia=0` (chave trocada para `numProtocolo`); 7 versões entregues duas vezes no índice (fica a mais recente); 197 contas repetidas no mesmo documento; 14 tesourarias negativas; FCA com classe errada (MGLU3 "preferencial": classe passa a vir do sufixo do ticker); lucro em 3.09 no plano do Itaú (regra pela descrição).
- Versões pelo ENET (15 documentos priorizados, `versoes 15`): 15 baixados, 15 lidos, 0 ilegíveis, `revisadas` 7.547 → 7.532; ~30 s e ~3,7 MB gravados por documento (PDF descartado).
- (Antes da correção da review; ver a seção abaixo.) `BaseEm` real: Bradesco DFP 2025 em 20/03/2026 = v1 (`revisado`, sem documento baixado) e em 26/03/2026 = v2 (`original`); indicadores em 14/11/2025 para 501 tickers (P/L 413, valor de mercado 451, ROE 499) em ~13 s; ex.: PETR4 P/L 5,65, ITUB4 9,42, VALE3 9,23, WEGE3 28,8; em 30/06/2015, 0 tickers (sem tickers no FCA antes de 2018 — pendência).

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 6.0 implementada (CVM: cadastro, demonstrações com versões originais, Eventos, capital e indicadores), sem regressão.
Command: uv run pytest -q
Exit code: 0
Output summary: 1266 passed, 13 deselected in 195.67s
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: smoke de rede da CVM (ZIP DFP 2025 real + documento original do Bradesco pelo ENET, PDF descartado, XML lido e igual ao CSV).
Command: uv run pytest -q -m rede tests/rede/test_cvm_rede.py
Exit code: 0
Output summary: 1 passed in 26.47s
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: lint e tipos limpos.
Command: uv run ruff check . && uv run ruff format --check src tests data/logs/carga_cvm_task6.py && uv run mypy
Exit code: 0
Output summary: All checks passed!; 156 files already formatted; Success: no issues found in 54 source files
Verdict: PASS

## Correções da review thermo-nuclear (2026-10-10)
Aplicados os 9 itens de `6_task_review.md`: (1) `preencher_versoes` removida → `versoes_sem_original` + `marcar_revisado` (nada antecipado; techspec "Versionamento" restaurada; decisão do usuário em PENDENCIAS); (2) índice explícito em `CvmVersoesFonte.pendentes/normalizar`, `fontes_demonstracoes` removida, `disponiveis()`/índice lidos uma vez por carga; (3) `finalizar_cvm`, `juntar`, `FonteZipsCvm`/`FonteAnualCvm` e schemas parciais derivados em `cvm_comum`; `_FonteAnualCvm` → `Fonte[ArquivoAnual]`; (4) `CvmDemonstracoesFonte.normalizar` removido; (5) qualidade do indicador inclui capital e FCA; (6) escala pela mesma expressão (`$multiplicadores[list_position($escalas, …)]`); (7) `tabelas.schemas.cnpj_sem_pontuacao` única; (8) `SALDOS`/`COM_TRIMESTRE`/`uma_linha_por_conta` em `cvm_comum`; (9) `id_doc` determinístico e docstring 05/03/2025.

Dados reais (cópia em scratchpad `cvm_real`, recarregada só com CSVs: `data/logs/carga_cvm_task6.py <copia> 2010 2026-10-10 demonstracoes`, log `data/logs/carga_cvm_review6_demonstracoes.out`): 17 anos regravados, 0 erros, 20.332.689 linhas em `demonstracoes` (eram 24,16 mi com as cópias sintéticas), 6.116 versões marcadas `revisado`, 15 versões do ENET lidas, 123 s. `BaseEm`: Bradesco DFP 2025 ausente em 06/02 e 20/03/2026 (v1 não baixada; nada antecipado), v2 `revisado` em 26/03/2026; 0 linhas com `liberado_em <= publicado_em`; única linha do CSV que não é a maior versão do documento = INTER DFP 2021 (o próprio CSV traz v1 e v2, cada uma com o ID_DOC e a data dela; caso já documentado). Indicadores em 14/11/2025: 501 tickers, P/L 407, qualidade 338 original / 163 revisado, ~6 s; PETR4 P/L 5,65, ITUB4 9,42, VALE3 9,23, WEGE3 28,8 (iguais aos de antes). Diferenças esperadas do padrão sem vazamento: P/L em 407 tickers (eram 413) e 163 de 501 indicadores `revisado` — documentos cuja versão original ainda não foi baixada do ENET somem até a reapresentação ser liberada, e o documento disponível depois de uma versão faltante marca o indicador; voltam ao serem baixadas as versões (pendência das ~63 h).

VERIFICATION REPORT
-------------------
Claim: correções da review da Tarefa 6.0 aplicadas (padrão sem vazamento, índice explícito, helpers canônicos da CVM, SQL de qualidade/escala, CNPJ único, testes determinísticos), sem regressão.
Command: uv run pytest -q
Exit code: 0
Output summary: 1272 passed, 13 deselected in 192.66s
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: smoke de rede da CVM com a API nova de `CvmVersoesFonte` (sem callback).
Command: uv run pytest -q -m rede tests/rede/test_cvm_rede.py
Exit code: 0
Output summary: 1 passed in 36.32s
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: lint, formatação e tipos limpos.
Command: uv run ruff check . && uv run ruff format --check src tests data/logs/carga_cvm_task6.py && uv run mypy src
Exit code: 0
Output summary: All checks passed!; 156 files already formatted; Success: no issues found in 54 source files
Verdict: PASS

## Correções da 2ª review thermo-nuclear (2026-10-10)
Aplicados os 5 itens: (1, crítico) vazamento ponto-no-tempo da escala do capital — `completar_escala_qtd` e o dict `escalas` entre anos REMOVIDOS de `fontes/cvm.py`; `capital.escala_qtd` guarda só a escala do próprio documento (ou nula) e a herança passou para `derivados/indicadores.sql` (CTEs `ultimo_capital` + `escalas_herdadas`: escala do capital da companhia liberado mais recentemente até D, com as datas desse documento entrando em `publicado_em`/`liberado_em` do indicador); (2) docstring cita `versoes_sem_original` + `marcar_revisado`; (3) techspec "Versionamento": "a primeira versão disponível depois da versão faltante recebe `revisado`"; (4) PENDENCIAS: item das ~63 h marcado "superado" na frase da regra antiga, e nota no item do capital sobre a herança na consulta; (5) `_baixar(fonte: FonteZipsCvm, ...)`, `carregar_anual(fonte: FonteAnualCvm, ...)` e helper `_regravar_ano` comum às duas cargas.

Regressões novas (`tests/unit/pit/test_indicadores.py`): `test_escala_desconhecida_deixa_o_valor_de_mercado_nulo` (nenhum capital com escala → nulo), `test_escala_desconhecida_herda_a_do_capital_liberado_da_companhia`, `test_escala_herdada_so_depois_da_liberacao_do_documento_que_a_informa` (DFP 2024 v2 entregue depois do ITR 3T25: nulo em 12/11/2025, valor em 13/11 com as datas da DFP v2). Removido `test_escala_desconhecida_vem_do_documento_anterior_da_companhia` (testava a ordem por dt_refer).

Dados reais (cópia `cvm_real` no scratchpad, recarregada: log `data/logs/carga_cvm_review6b_demonstracoes.out`): 17 anos, 0 erros, 20.332.689 linhas, 6.116 revisadas, 119 s; `capital` 18.463 linhas, 13.540 com escala própria (o resto herda na consulta). Indicadores em 14/11/2025: 501 tickers, valor de mercado em 451, P/L em 407 (igual ao anterior), PETR4 5,65 / ITUB4 9,42 / VALE3 9,23 / WEGE3 28,76; 0 linhas com `liberado_em` > D ou `publicado_em` > `liberado_em`; ~8 s.

VERIFICATION REPORT
-------------------
Claim: correções da 2ª review da Tarefa 6.0 aplicadas (escala do capital sem vazamento, herança na consulta em D, docstrings/techspec/pendências, `_regravar_ano`), sem regressão.
Command: uv run pytest -q
Exit code: 0
Output summary: 1273 passed, 13 deselected in 194.71s
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: lint, formatação e tipos limpos.
Command: uv run ruff check . && uv run ruff format --check src tests data/logs/carga_cvm_task6.py && uv run mypy src
Exit code: 0
Output summary: All checks passed!; 156 files already formatted; Success: no issues found in 54 source files
Verdict: PASS

## Correções da 3ª review thermo-nuclear (2026-10-10)
Aplicados os 4 itens: (1) `indicadores.sql` decide herdar ou não uma vez só, no join (`LEFT JOIN escalas_herdadas h ON h.cnpj = u.cnpj AND u.escala_qtd IS NULL`), num CTE novo `capital_escalado` (`coalesce` da escala uma vez; `greatest` das datas sem CASE); `acoes` só multiplica; (2) escala herdada deixa o indicador `aproximado` (RF-32: pior qualidade entre os insumos), com assert em `test_escala_desconhecida_herda_a_do_capital_liberado_da_companhia` e em `test_escala_herdada_so_depois_da_liberacao_do_documento_que_a_informa`; (3) techspec "Indicadores" reescrito ("escala ausente no documento = a do capital da companhia liberado mais recentemente até D ... sem nenhuma, nulo"); (4) `fontes/cvm.py`: `_ano_demonstracoes` escreve num `DiagnosticoDemonstracoes` do ano, somado ao `ResumoDemonstracoes` (`somar`) só se `_regravar_ano` (agora devolve `bool`) gravou a partição; regressão `test_cvm_pit.py::test_ano_que_falha_na_escrita_nao_entra_nos_contadores`.

VERIFICATION REPORT
-------------------
Claim: correções da 3ª review da Tarefa 6.0 aplicadas (herança da escala no join + qualidade `aproximado`, techspec, resumo atômico por ano), sem regressão.
Command: uv run pytest -q
Exit code: 0
Output summary: 1274 passed, 13 deselected in 197.44s
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: lint, formatação e tipos limpos.
Command: uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src
Exit code: 0
Output summary: All checks passed!; 155 files already formatted; Success: no issues found in 54 source files
Verdict: PASS
