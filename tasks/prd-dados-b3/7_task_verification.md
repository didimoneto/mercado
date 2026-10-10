# Verification Report — Task 7

## Pre-Change Signal
- git diff --stat baseline: sem diferenças (`git status --short` só com `7_task.md`, a troca de status desta tarefa)
- Test baseline: 1274 tests, 1274 passing, 0 failing (`uv run pytest -q`, 13 deselected)
- Etapa 0: nenhum conflito PRD/TechSpec/ADR detectado. Dependências 4.0 e 5.0 `completed`. Desvios de implementação (não de requisito) documentados na techspec: QuantLib por diferença finita (não binomial), vollib escalar com gregas vetorizadas em numpy, schema de `universo` com dois booleanos.
- Context7 indisponível (ToolSearch "context7" sem resultado): vollib 1.0.11, QuantLib 1.43, numpy 2.5.3 e scipy 1.18.1 conferidos por introspecção/experimento.

## Execution Checklist
=== CHECKLIST PRE-IMPLEMENTACAO ===
1. [x] 7.1 Universo com testes (janela, elegibilidade, deslistado, sem dado do próprio mês) — `derivados/universo.py`, `tests/unit/derivados/test_universo.py`
2. [x] 7.2 Europeia: round-trip preço → IV → preço (hypothesis, 200 casos, erro < 1e-4) — `test_precificacao_europeia.py`
3. [x] 7.3 Americana com QuantLib: round-trip (4 casos, < 1e-4) e "sem dividendo = europeia" (Americana recusa série sem provento; pipeline usa Black-Scholes) — `test_precificacao_americana.py`, `test_gregas_pipeline.py`
4. [x] 7.4 Pipeline por pregão com liquidez mínima e IV nula — `derivados/opcoes_gregas.py`, `test_gregas_pipeline.py`
5. [x] 7.5 Desempenho: um ano de gregas da fixture < 60 s (`LIMITE_UM_ANO_S`, ~12 s medidos); real 2025 = 543 s com 8 processos; histórico 2010–2026 = 4.383 s (MEMORY)
6. [x] 7.6 Integração via `BaseEm` — `tests/integracao/test_universo_gregas_pit.py`
7. [x] 7.7 Rodar todos os testes — 1317 passed
8. [x] Critério: Universo de fixture igual ao calculado à mão (`test_universo_calculado_a_mao`)
9. [x] Critério: IV recupera a vol de entrada com erro < 1e-4 em europeias e americanas
10. [x] Critério: IV para ≥ 95% das séries líquidas da fixture (100%: 5/5 calculáveis). Nos dados reais: 89,1% em 2025 e 92,9% em 2010–2026 → PENDENCIAS (decisão do usuário)
11. [x] Critério: nenhuma IV para série sem negócio (`test_serie_sem_negocio_no_pregao_nao_herda_iv_de_outro_dia`, `test_nenhuma_iv_em_serie_sem_negocio_nem_em_pregao_sem_a_serie`; ilíquidas com `iv` nulo)
12. [x] Testes de unidade: universo, europeia, americana, seleção de liquidez
13. [x] Testes de integração: `BaseEm(D).universo()` e `opcoes(com_gregas=True)`; anti-lookahead cobre `universo` e `opcoes_gregas` (registro → `test_anti_lookahead.py`, `universo()` e `opcoes()` em `CHAMADAS`) + testes PIT específicos (CDI de D e dividendo liberado depois de D não usados; dado do próprio mês fora do Universo)
14. [x] Req: `universo.py` (63 pregões anteriores, presença ≥ 90%, top 40, top ~6 objetos, deslistados, parâmetros em `config/dados.yaml`)
15. [x] Req: `opcoes_gregas.py` por série com liquidez mínima (≥ 10 negócios; insumos: fechamentos brutos, PREEXE, du/252, CDI anualizado, proventos liberados até D com data-ex em (D, vencimento])
16. [x] Req: europeias Black-Scholes sobre `S − VP` (vollib para IV; numpy vetorizado para preço/gregas)
17. [x] Req: americanas QuantLib com dividendos discretos só com provento antes do vencimento (diferença finita; o binomial do QuantLib 1.43 não aceita dividendos)
18. [x] Req: série sem negócio ou sem solução → `iv` nulo (`situacao` diz o motivo)
19. [x] Req: multiprocessamento por pregão (spawn; `test_processos_filhos_dao_o_mesmo_resultado`)
20. [x] Req: ambas as tabelas com `liberado_em` = pregão de referência
===================================

Etapa 4b (integridade e segurança):
- [x] Leitura por D via `BaseEm` (Universo: `BaseEm(pregão anterior ao 1º do mês)`; gregas: `BaseEm(D)`); exceção documentada: `calendario_da_base` para contar dias úteis
- [x] Nada com `liberado_em > D`: testes PIT + propriedade anti-lookahead nas tabelas novas
- [x] Sem arquivos baixados novos, sem credenciais, sem corretora
- [x] Regras de mercado em `mercado.regras.opcoes` (base 252, taxa do CDI, janela de proventos, moneyness)
- [x] Determinismo: `carga_id` dos insumos, sem relógio; recalcular gera os mesmos bytes (`test_recalcular_gera_os_mesmos_parquets`)

Validação real (cópia no scratchpad, não em `data/`): COTAHIST real + proventos/macro das cópias das tarefas 4.0/5.0. Universo 2010–2026: 198 meses (fev–abr/2010 sem janela), 40 linhas/mês, 38 s; o Universo de junho/2015 tem deslistados (CTIP3, SMLE3, SUZB5, VALE5...). Gregas 2010–2026: 4.160 pregões, 4.566.121 linhas (calculada 1.911.849; sem_solucao 145.703; iliquida 2.482.877; no_vencimento 25.281; sem_calendario 411), 73 min com 8 processos, 98 MB.

## Verification
VERIFICATION REPORT
-------------------
Claim: Universo mensal e gregas implementados com testes; suíte inteira sem regressão; lint e tipos limpos
Command: uv run pytest -q -p no:cacheprovider && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
Exit code: 0
Output summary: 1317 passed, 13 deselected in 248.85s; All checks passed!; 164 files already formatted; Success: no issues found in 57 source files
Verdict: PASS

## Verification (após a review thermo-nuclear da 7.0, 2026-10-10)
Itens da review aplicados (ver `memory/task_7.md`, "Review thermo-nuclear da 7.0 aplicada"): `calcular_gregas` com
`_preparar -> _Precificavel | Situacao` e join por ticker; `qualidade_gregas` em `OPCOES_COM_GREGAS`/`BaseEm.opcoes`;
`situacao`/`modelo` como `pl.Enum` com `Situacao`/`Modelo` `Literal` únicos; `Taxa.data_ref` usado
(`gregas.cdi_defasagem_maxima`); CDI lido com `LIMIT 1`; docstring de `InsumosDoPregao`; `vol_abaixo` único;
`derivados/gravacao.gravar_por_ano`; `pregoes_de_referencia` via `pairwise`; SELECT explícito em `opcoes`, `universo()`
sem `mes` no ORDER BY e aviso de Universo de outro mês em `ler_insumos`; `len(COLUNAS_COMUNS)` no teste.
Não aplicados (justificados em `PENDENCIAS.md`): put americana sem provento -> QuantLib (contradiz a techspec, escolha
do usuário "americana sem dividendo = europeia"); vetorização opcional em polars das colunas sem precificação.

VERIFICATION REPORT
-------------------
Claim: correções da review da 7.0 aplicadas; suíte inteira verde; lint, formatação e tipos limpos
Command: uv run pytest -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src
Exit code: 0
Output summary: 1325 passed, 13 deselected in 256.33s; All checks passed!; 165 files already formatted; Success: no issues found in 58 source files
Verdict: PASS

## Verification (após a 2ª review thermo-nuclear da 7.0, 2026-10-10)
Itens aplicados: `qualidade` do Universo = a pior entre as linhas de preço e de opções da janela usadas para o ticker
(`ler_janela` lê `qualidade`; `max` no `TIPO_QUALIDADE` por ticker, `max_horizontal` entre preços e opções; caso novo
em `test_universo_calculado_a_mao`); regra única `tabelas.schemas.pior_qualidade` (o `_pior` de `opcoes_gregas` saiu);
`_LinhaDoCalculo` (`TypedDict`) como retorno de `_colunas_do_calculo` e elemento de `do_calculo`, sem as anotações
locais de `Situacao`; qualidade montada numa expressão só; `modelo` também em `sem_solucao` (o modelo tentado),
comentário do schema "nulo se não houve tentativa de precificação" e teste novo de `sem_solucao` no QuantLib.
Nenhum item deixado de fora.

VERIFICATION REPORT
-------------------
Claim: correções da 2ª review da 7.0 aplicadas; suíte inteira verde; lint, formatação e tipos limpos
Command: uv run pytest -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
Exit code: 0
Output summary: 1326 passed, 13 deselected in 250.11s; All checks passed!; 165 files already formatted; Success: no issues found in 58 source files
Verdict: PASS

## Verification (após a 3ª review thermo-nuclear da 7.0, 2026-10-10)
Item aplicado (minor): `_LinhaDosInsumos` (`TypedDict`, todas as chaves obrigatórias) com as colunas de
`_SCHEMA_DOS_INSUMOS` tipa `dos_insumos` em `calcular_gregas` (antes `dict[str, Any]`); nome de coluna errado agora é
pego pelo mypy, não só em `_quadro`. Teste novo `test_linhas_tipadas_tem_as_colunas_dos_schemas` confere que
`_LinhaDosInsumos`/`_LinhaDoCalculo` têm exatamente as colunas de `_SCHEMA_DOS_INSUMOS`/`_SCHEMA_DO_CALCULO` e que
juntas cobrem `OPCOES_GREGAS`. `opcao` em `_preparar` segue `dict[str, Any]` (é a linha de `iter_rows(named=True)` do
polars; a review pedia só o lado de `dos_insumos`). Nenhum item deixado de fora.

VERIFICATION REPORT
-------------------
Claim: correção da 3ª review da 7.0 aplicada; suíte inteira verde; lint, formatação e tipos limpos
Command: uv run pytest -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
Exit code: 0
Output summary: 1327 passed, 13 deselected in 263.16s; All checks passed!; 165 files already formatted; Success: no issues found in 58 source files
Verdict: PASS
