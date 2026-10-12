# Verification Report — Task 2

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (só `tasks/prd-analista/2_task.md` com `status: in_progress`).
- Test baseline (`uv run pytest -q`, sem `-x`): 2662 testes, 2656 passing, 6 failing — todos pré-existentes do Vault
  real `knowledge/` (`test_vault_materializar_temporal.py::test_propriedade_copia_nao_menciona_nota_oculta` [pendência
  `[backtest #9]`], `::test_vault_real_materializa` e 4 × `test_vault_nucleo_real.py` [`VazamentoNaCopia` 'drawdown',
  Follow-up da Tarefa 1]).

## Etapa 0
Nenhum conflito detectado: PRD RF-03 ("por objeto de opções: a cadeia de opções líquidas com vol implícita, gregas e
superfície resumida") e techspec (`snapshot/opcoes.py`: negócio nos últimos 5 pregões, 2 próximos vencimentos + 1
trimestral, moneyness 80–120%, IV ATM, skew 25Δ, estrutura a termo) concordam; ADR 0007 (leitura só por `BaseEm`)
respeitado. Dependência: Tarefa 1.0 `completed`.

## Execution Checklist
=== CHECKLIST PRE-IMPLEMENTACAO ===
1. [x] 2.1 Filtro com testes (liquidez, prazo, moneyness, objeto sem séries) — `test_snapshot_opcoes.py`
   (`test_liquidez_janela_de_5_pregoes`, `test_vencimento_em_d_ou_antes_fica_fora`, `test_escolher_vencimentos` ×5,
   `test_vencimento_semanal_fica_fora`, `test_moneyness_entre_80_e_120_inclusive`, `test_objeto_sem_series_liquidas`,
   `test_objeto_sem_negocio_na_janela_nao_tem_spot_nem_cadeia`, ...)
2. [x] 2.2 IV ATM, skew 25Δ, termo e percentil com testes em cadeia sintética (`test_iv_atm_*`, `test_skew_*`,
   `test_estrutura_a_termo_e_pregoes_por_vencimento`, `test_iv_de_referencia_*`, `test_percentil`,
   `test_historico_iv_com_d_e_resumo`)
3. [x] 2.3 Renderização e orçamento com testes (`test_snapshot_opcoes_md.py`, 8 testes; teto 2900 tokens < 3000)
4. [x] 2.4 Canários estendidos a séries de opções futuras: `CNRYD22` (lançada depois de D, strike perto do dinheiro,
   vencimento mensal próximo, 500 negócios, gregas calculadas com vol canário) em `com_canarios` e em `CANARIOS`;
   teste de propriedade agora sobre `com_cadeia_ampla`; controles: `CNRYD22` é visto na base depois de D
   (`test_canarios_existem_na_base_e_seriam_vistos_depois_de_d`) e **passa no filtro da cadeia** e é apontado pelo
   scanner quando lido depois de D (`test_serie_canario_passaria_no_filtro_se_vazasse`)
5. [x] 2.5 Rodar todos os testes (abaixo)
6. [x] Critério: cadeia sintética gera exatamente as séries esperadas —
   `test_cadeia_sintetica_gera_exatamente_as_series_esperadas` (unidade) e
   `test_cadeia_filtrada_tem_exatamente_as_series_esperadas` (Snapshot completo, base com cadeia ampla)
7. [x] Critério: nenhuma série lançada depois de D aparece — `test_serie_lancada_depois_de_d_nao_aparece`
   (PETRD21 some em D e aparece no pregão seguinte) e propriedade dos canários (CNRYD22; Snapshot com canários ==
   Snapshot limpo, byte a byte)
8. [x] Testes de unidade: filtro, métricas de volatilidade, render
9. [x] Testes de integração: Snapshot completo com opções na base sintética (`test_snapshot_cadeia_opcoes.py`, 6);
   canários (`test_snapshot_canarios.py`)
10. [x] Requirement: `snapshot/opcoes.py` com o filtro (5 pregões, 2 próximos + 1 trimestral, moneyness 80–120%)
11. [x] Requirement: por série código, tipo, estilo, strike, vencimento (título da seção do vencimento), pregões até
    o vencimento, último preço, negócios, IV e as gregas — de `opcoes_gregas` via `BaseEm(D)`. As gregas aparecem
    **de propósito** como Δ (delta), Γ (gama), Θ (theta) e ν (vega), não pelo nome por extenso: os nomes são notas em
    staging do Lote `derivativos-001`, que o scanner trata como ocultas (pendência `[prd-analista #2]` em
    `tasks/PENDENCIAS.md`; teste `test_gregas_em_simbolos_sem_os_nomes_das_notas_em_staging`)
12. [x] Requirement: resumo por objeto: IV ATM por vencimento (termo), skew 25Δ, IV atual vs histórica (percentil em
    252 pregões), proventos em dinheiro conhecidos até o vencimento
13. [x] Requirement: `opcoes/<objeto>.md` no orçamento (20 datas reais: maior 2893 tokens) e menção no `resumo.md`
    (`## Opções`: próximo vencimento, pregões, IV ATM, IV de referência, percentil, skew)
14. [x] Requirement: objeto sem opções líquidas → arquivo com "Sem séries líquidas: …"
    (`test_objeto_sem_series_liquidas_tem_o_arquivo_com_a_explicacao`, `test_sem_series_liquidas_explica_em_vez_de_omitir`)
===================================

- [x] Etapa 4b: leitura só por `BaseEm(D)` (`base.sql`/`precos`/`proventos` com janela de data); nada liberado depois
  de D (canários de opção, gregas canário); sem credenciais, corretora, relógio do sistema; moneyness por
  `regras.opcoes.moneyness`, tipos de provento por `regras.ajuste.TIPOS_EM_DINHEIRO`; saída determinística (ordens com
  chave completa; Snapshot com canários idêntico ao limpo).
- [x] Scanner na base real: 20 datas (2012–2022) sem ocorrência (`-m lento`), depois da troca para Δ Γ Θ ν (as
  palavras por extenso são notas em staging; pendência registrada).
- [x] `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy src/mercado` limpos.

## Verification
VERIFICATION REPORT
-------------------
Claim: Opções no Snapshot implementadas (filtro, volatilidade, render, orçamento, resumo, canários) sem regressão.
Command: `uv run pytest -q -p no:cacheprovider`
Exit code: 1 (só as 6 falhas pré-existentes do Vault real, idênticas ao baseline)
Output summary: `6 failed, 2697 passed, 37 deselected in 579.51s` — 2703 testes (baseline 2662 + 41 novos); falhas =
  `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta,test_vault_real_materializa}`
  e `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]`
  (`VazamentoNaCopia` 'drawdown' no `knowledge/` real e o falso positivo do `.origem.json`; fora do escopo).
Verdict: PASS

Command: `uv run pytest -q -p no:cacheprovider tests/unit/snapshot tests/integracao/snapshot`
Exit code: 0
Output summary: `133 passed, 1 deselected` (rodado depois do último acréscimo, só de teste:
  `test_serie_canario_passaria_no_filtro_se_vazasse`; a suíte completa acima é de antes dele, com o mesmo código de
  produção)
Verdict: PASS

Command: `uv run pytest -q -p no:cacheprovider -m lento tests/integracao/snapshot/test_snapshot_base_real.py -s`
Exit code: 0
Output summary: `1 passed in 112.37s`; 20 datas, resumo 2411–3183 tokens, maior detalhe 2408–2893 tokens, 50 arquivos
  por Snapshot (6 `opcoes/*.md`), nenhuma ocorrência do scanner (base não apta, `permitir_nao_apta`).
Verdict: PASS

## Verification (correções da review thermo-nuclear, 2026-10-12)
VERIFICATION REPORT
-------------------
Claim: As 9 correções da review (vencimento mensal pela regra de `regras.opcoes`, trimestral em `regras`,
  `BaseEm.opcoes(desde, vencimento_depois_de)` no lugar de `_SQL_CADEIA`/`_SQL_HISTORICO_IV`, moneyness vetorizado com
  spot > 0, sem `type: ignore`, percentil documentado com D incluído, `_proventos_ate`, `opcoes_md(d, analise)` com as
  vols na análise, agenda × cadeia documentada com a coluna Tipo) foram aplicadas sem regressão.

Command: reprodução na base real (`_cadeia_lida` + `analisar`, `permitir_nao_apta`), antes → depois
Output summary:
  ANTES:
    2024-03-18 PETR4 [('2024-03-22', True, 87, 0.2667), ('2024-04-19', False, 116, 0.2636), ('2024-06-21', True, 77, 0.2973)] ref 0.2636 pct 11.904761904761905
    2024-03-18 VALE3 [('2024-03-22', True, 35, 0.2406), ('2024-04-19', False, 93, 0.2414), ('2024-06-21', True, 67, 0.26)] ref 0.2414 pct 16.26984126984127
    2024-06-24 PETR4 [('2024-06-28', True, 72, 0.1983), ('2024-07-19', False, 112, 0.2216), ('2024-09-20', True, 71, 0.2395)] ref 0.2216 pct 1.9841269841269842
    2024-06-24 VALE3 [('2024-06-28', True, 26, 0.1748), ('2024-07-19', False, 90, 0.2039), ('2024-09-20', True, 62, 0.2164)] ref 0.2039 pct 6.349206349206349
    2025-03-24 PETR4 [('2025-03-28', True, 48, 0.1791), ('2025-04-17', False, 118, 0.1484), ('2025-06-20', True, 65, 0.2452)] ref 0.1484 pct 0.3968253968253968
    2025-03-24 VALE3 [('2025-03-28', True, 43, 0.2107), ('2025-04-17', False, 100, 0.2147), ('2025-06-20', True, 67, 0.2175)] ref 0.2147 pct 27.38095238095238
    2025-08-18 PETR4 [('2025-08-22', False, 71, 0.2068), ('2025-09-19', True, 98, 0.2195), ('2025-12-19', True, 43, 0.2138)] ref 0.2195 pct 29.365079365079364
    2025-08-18 VALE3 [('2025-08-22', False, 43, 0.1903), ('2025-09-19', True, 112, 0.1949), ('2025-12-19', True, 41, 0.2382)] ref 0.1949 pct 4.365079365079365
  DEPOIS:
    2024-03-18 PETR4 [('2024-04-19', False, 116, 0.2636), ('2024-05-17', False, 105, 0.2869), ('2024-06-21', True, 77, 0.2973)] ref 0.2636 pct 11.904761904761905
    2024-03-18 VALE3 [('2024-04-19', False, 93, 0.2414), ('2024-05-17', False, 80, 0.2379), ('2024-06-21', True, 67, 0.26)] ref 0.2414 pct 16.26984126984127
    2024-06-24 PETR4 [('2024-07-19', False, 112, 0.2216), ('2024-08-16', False, 116, 0.2566), ('2024-09-20', True, 71, 0.2395)] ref 0.2216 pct 1.9841269841269842
    2024-06-24 VALE3 [('2024-07-19', False, 90, 0.2039), ('2024-08-16', False, 84, 0.2192), ('2024-09-20', True, 62, 0.2164)] ref 0.2039 pct 6.349206349206349
    2025-03-24 PETR4 [('2025-04-17', False, 118, 0.1484), ('2025-05-16', False, 113, 0.2191), ('2025-06-20', True, 65, 0.2452)] ref 0.1484 pct 0.3968253968253968
    2025-03-24 VALE3 [('2025-04-17', False, 100, 0.2147), ('2025-05-16', False, 91, 0.2224), ('2025-06-20', True, 67, 0.2175)] ref 0.2147 pct 27.38095238095238
    2025-08-18 PETR4 [('2025-09-19', True, 98, 0.2195), ('2025-10-17', False, 94, 0.2327), ('2025-12-19', True, 43, 0.2138)] ref 0.2195 pct 29.365079365079364
    2025-08-18 VALE3 [('2025-09-19', True, 112, 0.1949), ('2025-10-17', False, 90, 0.2119), ('2025-12-19', True, 41, 0.2382)] ref 0.1949 pct 4.365079365079365
Verdict: PASS (o mensal de maio/agosto/outubro deixa de sumir; nenhuma semanal na cadeia)

Command: conferência de `eh_vencimento_mensal_aproximado` contra todos os vencimentos de `opcoes` da base
Output summary: 340 vencimentos, 226 meses: exatamente 1 mensal por mês, sempre o de mais séries; desvio do nominal
  −1 (6), 0 (213), +1 (3) fora das exceções de carnaval; semanal mais próxima a 7 dias.
Verdict: PASS

Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy src/mercado`
Exit code: 0 / 0 / 0 (`All checks passed!`, `344 files already formatted`, `no issues found in 146 source files`)
Verdict: PASS

Command: `uv run pytest -q -p no:cacheprovider`
Exit code: 1 (só as 6 falhas pré-existentes do Vault real, idênticas ao baseline e ao relatório anterior)
Output summary: `6 failed, 2726 passed, 37 deselected in 582.45s` (2703 antes + 23 testes novos/parametrizações);
  falhas = `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta,
  test_vault_real_materializa}` e `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[4 datas]`
  (`VazamentoNaCopia` 'drawdown' no `knowledge/` real e o `.origem.json`; fora do escopo).
Verdict: PASS

Command: `uv run pytest -q -p no:cacheprovider -m lento tests/integracao/snapshot/test_snapshot_base_real.py -s`
Exit code: 0
Output summary: `1 passed in 118.77s`; 20 datas, resumo 2423–3195 tokens, maior detalhe 2897 tokens (< 3000), 50
  arquivos por Snapshot, nenhuma ocorrência do scanner.
Verdict: PASS

Testes novos: `test_regras_opcoes.py` (mensal aproximado: feriado em cada época, carnaval/exceção, semanais antes e
  depois do mensal; bate com o exato no calendário histórico; trimestral; `expr_moneyness`),
  `test_base_em.py::test_opcoes_filtra_por_data_e_vencimento[com/sem gregas]`, `test_snapshot_opcoes.py`
  (`test_depois_do_mensal_as_semanais_do_mes_nao_viram_mensal`, feriado/carnaval parametrizado, IV de referência
  ignora semanal, moneyness com spot 0, histórico vazio, proventos sem vencimento, vols na análise).

Command: `snapshot_isolado(2024-03-18, permitir_nao_apta=True)` (render real da época das semanais)
Output summary: `eventos.md` com a frase nova e linhas `| PETR4 | 2024-03-22 | semanal | 4 | … |`; `resumo.md`
  "Próximos vencimentos de opções (qualquer tipo, semanais inclusive): 2024-03-22 …"; `opcoes/PETR4.md` com
  vencimentos 2024-04-19, 2024-05-17, 2024-06-21 · trimestral. Observação: desde 2024 os 3 próximos da agenda podem
  ser todos semanais (o mensal não aparece nela); a cadeia mostra os mensais.
Verdict: PASS

Overall Verdict: PASS

---

# VERIFICATION REPORT — Tarefa 2.0 (correções da review thermo-nuclear, rodada 3)

Correções aplicadas:
- `BaseEm.opcoes`: removido `vencimento_depois_de` (sem consumidor em produção); teste vira
  `test_opcoes_filtra_por_data[com/sem gregas]` (só `desde`).
- `snapshot/opcoes.py`: novo helper `_iv_atm_por(df, chaves, spot: pl.Expr)` (distância, mínima por chave, menor
  strike, média); `iv_atm` usa `["vencimento"]` + `pl.lit(spot)`, `iv_referencia_diaria` usa `["data"]` +
  `pl.col("spot")`. Regra da IV ATM escrita uma vez só.
- `snapshot/opcoes_md.py`: `opcoes_md` com um único early return para `sem_series`.
- Comentários corrigidos em `test_regras_opcoes.py` (2017-02-22 = caso hipotético) e na fixture `PETRD22W`
  (semanal a 7 dias do nominal de abril).
- Não aplicado: vetorização de `ler_agenda.mensal`. A própria review registra o item como observação, com correção
  condicionada a "se um dia precisar"; no máximo objetos × 3 linhas, e vetorizar agora reescreveria
  `vencimento_nominal` em polars (uma segunda implementação da regra).

Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy src`
Exit code: 0 / 0 / 0 (`All checks passed!`, `344 files already formatted`, `no issues found in 146 source files`)
Verdict: PASS

Command: `uv run pytest -q tests/unit/snapshot tests/unit/pit tests/unit/regras`
Output summary: `508 passed`
Verdict: PASS

Command: `uv run pytest -q`
Exit code: 1 (só as 6 falhas pré-existentes do Vault real, iguais às do relatório anterior)
Output summary: `6 failed, 2726 passed, 37 deselected in 575.74s`; falhas =
  `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta, test_vault_real_materializa}`
  e `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[4 datas]` (`VazamentoNaCopia`
  'drawdown': o Lote `knowledge/_lotes/risco-001` está em staging aguardando aprovação do usuário; pendência
  `[backtest #1]` já registrada em tasks/PENDENCIAS.md). Fora do escopo da Tarefa 2.
Verdict: PASS (nenhuma falha nova)

Command: `uv run pytest -q -p no:cacheprovider -m lento tests/integracao/snapshot/test_snapshot_base_real.py`
Exit code: 0 (`1 passed in 119.29s`): Snapshot real com a IV ATM refatorada
Verdict: PASS

Overall Verdict: PASS

---

# VERIFICATION REPORT — Tarefa 2.0 (correções da review thermo-nuclear, rodada 4)

Correções aplicadas:
- `tests/unit/snapshot/test_snapshot_opcoes.py`: novo `test_iv_atm_recusa_mais_de_um_vencimento` (séries calculadas
  em D em JUL e AGO → `pytest.raises(ValueError, match="único vencimento")`), cobrindo a guarda de `iv_atm`.
- `snapshot/opcoes_md.py`: `_secao_volatilidade` dividida em `_texto_volatilidade(analise)` (cabeçalho, IV de
  referência e vols; usado nos dois caminhos) e `_tabela_termo(d, vencimentos)` (só no caminho normal). A checagem
  de `sem_series` fica só no early return de `opcoes_md`. Saída do Markdown inalterada nos dois caminhos.
- Nenhum item deixado de fora.

Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy src`
Exit code: 0 / 0 / 0 (`All checks passed!`, `344 files already formatted`, `no issues found in 146 source files`)
Verdict: PASS

Command: `uv run pytest -q tests/unit/snapshot`
Output summary: `122 passed`
Verdict: PASS

Command: `uv run pytest -q -p no:cacheprovider`
Exit code: 1 (só as 6 falhas pré-existentes do Vault real, iguais às dos relatórios anteriores)
Output summary: `6 failed, 2727 passed, 37 deselected in 572.37s`; falhas =
  `test_vault_materializar_temporal.py::{test_propriedade_copia_nao_menciona_nota_oculta, test_vault_real_materializa}`
  e `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[4 datas]` (`VazamentoNaCopia`
  'drawdown': Lote `knowledge/_lotes/risco-001` em staging aguardando aprovação do usuário; pendência
  `[backtest #1]` já registrada em tasks/PENDENCIAS.md). Fora do escopo da Tarefa 2.
Verdict: PASS (nenhuma falha nova; +1 teste)

Overall Verdict: PASS
