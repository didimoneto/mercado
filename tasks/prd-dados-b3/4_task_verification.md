# Verification Report — Task 4

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (só `tasks/prd-dados-b3/4_task.md`, 1 linha, a troca de status para in_progress); HEAD 1504890.
- Test baseline: `uv run pytest -q` -> 898 passed, 5 deselected, 0 failing (85 s).
- Etapa 0: nenhum conflito PRD/TechSpec. RF-08 (data de entrega do comunicado na CVM, "quando houver") fica para a 6.0 (IPE); a techspec define `publicado_em` = data de aprovação para proventos, o que a task segue. Dependência 3.0: completed.
- Context7 indisponível (ToolSearch "context7" sem resultado); APIs do DuckDB 1.5.6/polars 2.0 conferidas por experimento.

## Execution Checklist
=== CHECKLIST PRE-IMPLEMENTACAO ===
1. [x] 4.1 Fixtures JSON reais pequenas (PETR dinheiro/JCP/desdobramento 2008; LLXL deslistado vazio; IBOV 2024) — `tests/fixtures/b3/` + LEIAME
2. [x] 4.2 Normalização de proventos com testes (tipos, datas, valores pt-BR) — `tests/unit/fontes/test_b3_proventos.py`
3. [x] 4.3 `regras/ajuste.py` com testes sintéticos de resultado conhecido (dividendo, 1:2, 10:1) — `tests/unit/regras/test_ajuste.py`
4. [x] 4.4 SQL de ajuste em `BaseEm` com teste de evento não liberado — `tests/unit/pit/test_precos_ajustados.py`
5. [x] 4.5 Fonte de índices com testes de parse da matriz dia × mês — `tests/unit/fontes/test_b3_indices.py`
6. [x] 4.6 Integração COTAHIST + proventos de fixture -> `BaseEm(D).precos(ajustado=True)` antes/depois da data-ex e da aprovação — `tests/integracao/test_proventos_precos_ajustados.py`
7. [x] 4.7 Todos os testes (anti-lookahead cobre `proventos` e `indices` pelo registro; teste de propriedade próprio do ajuste)
8. [x] Série ajustada da fixture igual ao resultado calculado à mão (PETR3/PETR4 abril–maio 2024; série sintética 40/38/19/190)
9. [x] `BaseEm(D)` entre aprovação e data-ex não aplica o dividendo; após a data-ex aplica (02/05 vs 03/05/2024)
10. [x] Lacuna de proventos de deslistados registrada (`DiagnosticoProventos.sem_proventos`/`deslistados_sem_proventos`, Problema `proventos_deslistados`; LLXL)
11. [x] IBOV de fixture carregado com o número correto de pregões (251 = pregões de 2024 do COTAHIST)
12. [x] Testes de unidade: normalização de proventos, fatores de ajuste, parse de índices
13. [x] Testes de integração: preço ajustado ponto-no-tempo via `BaseEm`; anti-lookahead cobrindo `proventos` e `indices`
14. [x] req: `b3_proventos` com GetListedCashDividends e GetListedSupplementCompany (base64), emissores do COTAHIST + lista de empresas da B3, cópia datada a cada carga
15. [x] req: tabela `proventos` com data_aprovacao, data_com, data_pagamento, tipo, valor ou fator; `liberado_em` = próximo pregão após a aprovação
16. [x] req: alerta para `liberado_em > data_com` (coluna `liberado_apos_data_com` + Problema `provento_liberado_apos_data_com`)
17. [x] req: emissores sem nenhum provento registrados (RF-10)
18. [x] req: `regras/ajuste.py` com fator de dinheiro `1 − valor/fechamento_data_com` (somado por data-ex) e fator de evento pela razão
19. [x] req: `precos_ajustados.sql` usado por `BaseEm`, eventos com `data_ex <= D` e `liberado_em <= D` sobre os preços anteriores à data-ex
20. [x] req: `b3_indices` GetPortfolioDay um ano por chamada; tabela `indices`; liberado no próprio pregão
===================================

### Etapa 4b (integridade)
- [x] Leitura para D só via `BaseEm` (o SQL do ajuste roda sobre as relações já filtradas por `liberado_em <= D`); `ativos_do_cotahist` lê `precos` na carga (mesmo padrão do COTAHIST), nunca para consumidores.
- [x] Nenhum dado com `liberado_em > D`: propriedade `test_preco_ajustado_em_d_so_usa_eventos_conhecidos_em_d` + teste do teste (sem filtro, acusa).
- [x] Brutos não confiáveis: JSON validado (formato, totais, datas, números pt-BR), nada executado.
- [x] Sem credenciais, sem integração com corretora.
- [x] Regras de mercado em `mercado.regras` (ajuste, liberação, sufixo por espécie); o SQL recebe fórmulas e listas prontas.
- [x] Dinheiro em Decimal (`valor`/`fator` Decimal(24,12), índices Decimal(18,2)); resultados determinísticos (parcela ordenada; sem relógio nos artefatos além do dia da cópia datada do armazém).

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 4.0 implementada; suíte offline completa passa, testes de rede (smoke, ~8 requisições) passam, lint/format/mypy limpos.
Command: uv run pytest -q   (e: uv run pytest -q -m rede tests/rede/test_b3_json_rede.py; uv run ruff check src tests; uv run ruff format --check src tests; uv run mypy src)
Exit code: 0 (todos)
Output summary: 995 passed, 7 deselected in 112.47s; rede: 2 passed in 6.49s; ruff "All checks passed!"; mypy "Success: no issues found in 39 source files"
Verdict: PASS

## Validação com dados reais (cópia da base em diretório temporário, não em `data/`)
- Índices 2010–2026, 25 índices: 425 brutos, 0 falhas, 99.222 linhas, 0 erros (427 s). IBOV tem valor em todos os 4.161 pregões da base e nenhum fora deles (o único "extra", 09/10/2026, é pregão cujo COTAHIST ainda não está na base).
- Proventos: 1.673 brutos, 0 falhas, 17.930 linhas, 836 emissores (3.046 s). Desdobramento+grupamento simultâneos (VIVT3 04/2025: ×80 e ×0,025 = 1:2) e splits (MGLU3 2020, 2024) dão série ajustada contínua. 271 emissores sem provento (75 deslistados); 1.292 eventos sem ativo (espécies que nunca negociaram no lote padrão, ex.: ODER ON, ou PNE/PNF sem sufixo conhecido); 184 linhas inválidas (todas de 1997–1999, sem data); rótulos ignorados: RESG TOTAL RV, INCORPORACAO, CIS RED CAP, REST CAP DIN, etc.
- `BaseEm(2026-10-08).precos(4 tickers, ajustado=True)` ~1 s; base inteira ajustada ~26 s.

## Correções da review thermo-nuclear (2026-10-10)

VERIFICATION REPORT
-------------------
Claim: Todas as 8 correções da review da Tarefa 4.0 aplicadas (Armazem.conferir; disponiveis de proventos só confere a cópia que vale de cada consulta; split b3_proventos_brutos + _Dinheiro/_EventoSocietario + diagnóstico montado num lugar só; docstring/simplificação de fator_data_ex; listas de tipos como parâmetros; pagina obrigatória; expr_emissor_do_ticker em regras.classes; dedupe determinístico do lote no SQL), com testes novos; suíte completa verde.
Command: uv run pytest -q   (e: uv run pytest -q -m rede tests/rede/test_b3_json_rede.py; uv run ruff check src tests; uv run ruff format --check src tests; uv run mypy src)
Exit code: 0 (todos)
Output summary: 1001 passed, 7 deselected in 113.35s; rede: 2 passed in 6.52s; ruff "All checks passed!"; format "118 files already formatted"; mypy "Success: no issues found in 40 source files"
Testes novos: test_conferir_usa_a_ultima_linha_ok_do_caminho_e_o_disco; test_disponiveis_confere_so_a_copia_mais_nova_de_cada_consulta (3 dias de cópias -> só as 10 páginas do dia mais novo conferidas; emissores() confere só empresas/p001); test_copia_invalida_sem_anterior_valida_vai_para_o_diagnostico; test_ativos_sem_coluna_emissor_sao_recusados; test_ativos_do_cotahist_tem_o_emissor_de_cada_acao; test_emissor_do_ticker_usa_os_sufixos_das_especies; test_dois_tickers_do_mesmo_isin_no_pregao_da_data_com_usa_o_de_maior_quantidade (falha 3/3 sem o QUALIFY).
Removidos: test_sql_lista_de_tipos (sql_lista apagada); asserções de nome_no_armazem.
Verdict: PASS

## Correções da review thermo-nuclear, rodada 2 (2026-10-10)

VERIFICATION REPORT
-------------------
Claim: As 4 correções da rodada 2 aplicadas: M4 (b3_indices.disponiveis agrupa por (índice, ano) e confere só até a primeira cópia válida na ordem de prioridade), m6 (Armazem._resultado_conferido usado por obter/ok_conferido/conferir), m7 (Consulta como NamedTuple, sem acesso posicional), m8 (follow-up registrado na 9_task.md). Suíte completa verde.
Command: uv run pytest -q   (e: uv run ruff check src tests; uv run ruff format --check src tests; uv run mypy src)
Exit code: 0 (todos)
Output summary: 1003 passed, 7 deselected in 112.42s; ruff "All checks passed!"; format "118 files already formatted"; mypy "Success: no issues found in 40 source files"
Testes novos: test_disponiveis_confere_so_a_copia_que_vale_de_cada_ano (2 índices, 3 dias de cópias de 2025 corrente + 3 dias de 2026 -> exatamente 4 conferências, em 2025.json e 2026_2026-01-04.json); test_disponiveis_cai_para_a_copia_anterior_se_a_que_vale_sumiu_do_disco.
Verdict: PASS

## Correções da review thermo-nuclear, rodada 3 (2026-10-10)

VERIFICATION REPORT
-------------------
Claim: Os 3 menores da rodada 3 aplicados: m9 (`normalizar` consome os brutos direto e levanta `ValueError` com mais de uma cópia por (índice, ano); `selecionar_copias` apagada), m10 (`Armazem._momento()` valida o fuso do relógio e é usado por `obter` e `ok_conferido`), m11 (`B3IndicesFonte.disponiveis` valida cada cópia com `ler_matriz` via `_copia_que_vale`, pula as que estão fora do formato e, sem nenhuma válida, devolve a primeira no disco para `carregar_indices` registrar o erro, como `B3ProventosFonte._copia_que_vale`). Suíte completa verde.
Command: uv run pytest -q   (e: uv run ruff check src tests; uv run ruff format --check src tests; uv run mypy src)
Exit code: 0 (todos)
Output summary: 1006 passed, 7 deselected in 112.49s; ruff "All checks passed!"; format "118 files already formatted"; mypy "Success: no issues found in 40 source files"
Testes novos: test_disponiveis_pula_copia_fora_do_formato (cópia de hoje é HTML -> vale a de ontem e normaliza); test_disponiveis_sem_copia_valida_devolve_a_que_vale_no_disco; test_normalizar_recusa_mais_de_uma_copia_por_ano; test_ok_conferido_datado_recusa_relogio_sem_fuso.
Removido: test_vale_o_ano_fechado_e_sem_ele_a_copia_datada_mais_recente (testava `selecionar_copias`; a prioridade continua coberta pelos testes de `disponiveis`).
Verdict: PASS
