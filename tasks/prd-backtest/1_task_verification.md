# Verification Report — Task 1

Tarefa 1.0 do PRD `backtest`: regras de custos e tributação com vigência (+ vencimento e exercício por época).

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. PRD (RF-14, RF-18, RF-21, RF-22, RF-25), techspec ("Modelos de Dados" Custos/IR,
`regras/`) e ADRs concordam. Diferença menor resolvida na tarefa, não conflito: a tarefa pede vigências "de 2010
até hoje" e `docs/custos-e-tributacao.md` começa em 2012-01-01 → a primeira vigência começa em 2010-01-01
repetindo a tabela de 2012 com marca "?" (registrado em `memory/task_1.md`). Dependências: nenhuma.

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (`git status --short` vazio; HEAD 8bd8e9c).
- Test baseline: `uv run pytest -q` → 1705 passed, 0 failed, 35 deselected (364 s).

## Execution Checklist
=== CHECKLIST PRE-IMPLEMENTACAO ===
1. [x] 1.1 Testes e implementação de `regras/custos.py` + YAML (fronteiras de vigência, cada tipo) — `tests/unit/regras/test_custos.py` (23 testes)
2. [x] 1.2 Testes e implementação de `regras/tributacao.py` + YAML (JCP 15% vs 17,5%, isenção por tipo de ativo) — `tests/unit/regras/test_tributacao.py` (23 testes)
3. [x] 1.3 Validação do YAML (lacuna ou sobreposição gera erro) — `regras/vigencia.py` + `tests/unit/regras/test_vigencia.py` (12 testes) e casos nos dois arquivos acima
4. [x] 1.4 Regra de vencimento e exercício por época em `regras/opcoes.py`, com testes — 25 testes novos em `test_regras_opcoes.py`; conferida contra o DATVEN real (216 meses, 0 divergências) e o último pregão com negócio (335 vencimentos, 0 divergências)
5. [x] 1.5 Rodar todos os testes — 1790 passed
6. [x] Critério: `custo(2013-03-31, ...)` e `custo(2013-04-01, ...)` usam tabelas diferentes — `test_fronteira_de_vigencia_usa_tabelas_diferentes` e integração com a config real (3,45 vs 3,25 em R$ 10 mil)
7. [x] Critério: JCP em 2025-12-31 = 15%; em 2026-01-02 = 17,5% — `test_jcp_15_ate_2025_e_17_5_desde_2026` e integração real
8. [x] Critério: YAML com sobreposição é rejeitado — `test_sobreposicao_e_rejeitada` (custos e tributação) e `test_coberturas_invalidas`
9. [x] Testes de unidade: custos, tributação, validação do YAML, vencimento e exercício
10. [x] Testes de integração: carga das configs reais do repositório sem erros — `tests/integracao/backtest/test_regras_configs_reais.py` (2 testes)
11. [x] Req: `config/regras/custos.yaml` com vigências e taxas por tipo (vista, leilão, vista DT, opção, opção DT; exercício = taxa à vista sobre strike × qtd), cada valor com confiança V/?
12. [x] Req: `config/regras/tributacao.yaml` com alíquotas 15/20, isenção R$ 20 mil (só ações; exclui ETF, opções, exercício, DT), IRRF 0,005%/1% e dispensa ≤ R$ 1, JCP por vigência, categorias de compensação
13. [x] Req: `regras/custos.py`: `custo(data, tipo, valor_financeiro) -> Decimal`
14. [x] Req: `regras/tributacao.py`: consultas por data, sem apuração
15. [x] Req: `regras/opcoes.py` estendido: até abr/2021 3ª segunda e exercício manual modelado "exerce se ITM"; depois 3ª sexta e automático ≥ R$ 0,01
16. [x] Req: validação na carga: contíguas, sem sobreposição, de 2010 até hoje (última aberta; sem relógio do sistema)
17. [x] Req: Decimal para dinheiro (taxas como texto no YAML; float do YAML recusado; custo ao centavo ROUND_HALF_UP)
===================================

## Etapa 4b — Integridade e segurança
- Módulos puros: nenhuma leitura de dados de mercado (nem Parquet/DuckDB), nenhum relógio do sistema ("até hoje" = vigência aberta).
- Regras de mercado só em `mercado.regras` + `config/regras/`. Dinheiro em `Decimal`. Sem credenciais, sem rede, sem corretora.
- YAML lido com `yaml.safe_load` e validado por pydantic (`extra="forbid"`).
- (A conferência do vencimento contra a base real foi um script exploratório fora do código de produção.)

## Qualidade estática
- `uv run ruff check src tests` → All checks passed!
- `uv run ruff format --check src tests` → 224 files already formatted
- `uv run mypy` (strict, src) → Success: no issues found in 85 source files

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 1.0 implementada (custos, tributação, validação de vigências, vencimento/exercício por época) sem regressão.
Command: `uv run pytest -q -p no:cacheprovider`
Exit code: 0
Output summary: 1790 passed, 35 deselected in 366.31s (baseline 1705 → +85 testes novos, 0 falhas)
Verdict: PASS

---

# Verification Report — Task 1 (pós-review thermo-nuclear, 2026-10-11)

Correções da review `1_task_review.md` aplicadas por completo; nenhum item contradiz PRD/techspec/ADRs.

## Itens da review → onde está coberto
1. [x] (major) Camada "tabela com vigência" única: `regras/vigencia.py` ganhou `TabelaVigencias[V]` (valida uma vez) e
   `carregar_tabela(arquivo, modelo, nome)` (`TypeAdapter(list[modelo])`, erros de YAML/pydantic/cobertura com o
   caminho). Saíram `_ArquivoCustos`, `_ArquivoTributacao`, `TabelaCustos`, `TabelaTributacao` e a 2ª validação —
   `test_vigencia.py::test_carregar_tabela_*`, `test_coberturas_invalidas` (agora também via `TabelaVigencias`).
2. [x] (major) Unidades: `Percentual` (% texto no YAML → fração `Decimal`, float recusado, 0..1) e `exigir_chaves`;
   `aliquota`/`irrf.aliquota` como `Mapping[Categoria, Percentual]`, `jcp: Percentual`, `compensacao:
   Mapping[Categoria, frozenset[Categoria]]` completos; `Taxa.fracao` guardada em fração; `taxas: Mapping[TipoTaxa,
   Taxa]`. Saíram `_fracao`, os dois `_CEM`, a property `Taxa.fracao`, `_exigir_categoria`, `getattr`/`get_args`,
   `irrf_de` e os 7 wrappers de módulo; fica `regras_ir(d)` + `RegrasIR.isencao_aplica`/`pode_compensar`.
   Formato do YAML: `irrf.comum_pct/day_trade_pct` → `irrf.aliquota_pct: {comum, day_trade}` (aliases mantêm `*_pct`
   no YAML) — `test_percentual_*`, `test_exigir_chaves_de_um_literal`, `test_aliquota_sem_categoria_ou_com_categoria_
   estranha_e_rejeitada`, `test_compensacao_sem_todas_as_categorias_e_rejeitada`, `test_percentual_acima_de_100_e_rejeitado`.
3. [x] (minor) `isencao_aplica` valida com `TypeAdapter(ClasseIR)` (sem `_CLASSES_IR`) — `test_isencao_classe_desconhecida`.
4. [x] (minor) `em(d)` com `next(...)` + `LookupError`; `validar_vigencias` num laço só — `test_vigencia.py`.
5. [x] (minor) Comentário corrigido + assert `2021-05-03 → "sexta"`; docstring de `regra_vencimento` explica a época pelo
   mês-calendário — `test_regra_por_epoca_do_vencimento`.
6. [x] (minor) `LIMIAR_EXERCICIO` em `test_limiar_de_exercicio_e_um_centavo`; 2012-02-20/21 em `_SEM_PREGAO` e caso
   `(2012, 2, 2012-02-13)` em `test_vencimento_padrao_com_feriado`.
7. [x] (minor) Fixtures `-> TabelaVigencias[VigenciaCustos]` / `-> TabelaVigencias[RegrasIR]`; `classe: ClasseIR`.

Delta de testes: 1790 → 1809 (+19): +15 em `test_vigencia.py` (Percentual, exigir_chaves, carregar_tabela), +3 e −1
(`test_categoria_desconhecida`, coberto pela tipagem `Literal`/mypy; chave estranha vira `KeyError`) em
`test_tributacao.py`, +2 em `test_regras_opcoes.py`.

## Qualidade estática
- `uv run ruff check src tests` → All checks passed!
- `uv run ruff format --check src tests` → 224 files already formatted
- `uv run mypy` (strict, src) → Success: no issues found in 85 source files

## Verification
VERIFICATION REPORT
-------------------
Claim: Todas as correções da review thermo-nuclear da Tarefa 1.0 aplicadas sem regressão.
Command: `uv run pytest -q -p no:cacheprovider`
Exit code: 0
Output summary: 1809 passed, 35 deselected in 372.70s (antes 1790; +19 testes novos, 0 falhas)
Verdict: PASS

---

# Verification Report — Task 1 (pós-review thermo-nuclear, rodada 3, 2026-10-11)

Todos os 6 itens da review aplicados; nenhum contradiz PRD/techspec/ADRs.

## Itens da review → onde está coberto
1. [x] (minor) Mapas só leitura: `exigir_chaves` devolve o metadado `ChavesExigidas` (valida chaves → `MappingProxyType`,
   serializa como `dict`; `AfterValidator(MappingProxyType)` puro quebrava `model_dump`). `aliquota`, `irrf.aliquota`,
   `compensacao` e `taxas` não vazam mais alteração para as tabelas em `@cache` —
   `test_tributacao.py::test_mapas_das_regras_sao_so_leitura`, `test_vigencia.py::test_exigir_chaves_devolve_mapa_so_leitura`.
   `hash(RegrasIR)` segue sem suporte (mappingproxy não é hashable; nada faz hash das regras).
2. [x] (minor) `ModeloRegra` público em `vigencia.py`; `Vigencia`, `Taxa`, `Isencao`, `Irrf` herdam; `_Modelo` removido.
3. [x] (minor) `exigir_chaves(chaves: object)` + `TypeError("exigir_chaves espera um Literal")` —
   `test_exigir_chaves_recusa_o_que_nao_e_literal`.
4. [x] (minor) `vencimento_padrao` usa a exceção de carnaval só se `cal.eh_pregao(excecao)` —
   `test_excecao_de_carnaval_sem_pregao_segue_a_regra_geral`.
5. [x] (minor) `memory/task_1.md` "Decisoes Importantes": `TabelaVigencias.em` e
   `RegrasIR.isencao_aplica(classe, *, day_trade, venda_por_exercicio)`.
6. [x] (minor) Removidos `test_limiar_de_exercicio_e_um_centavo`, `test_inicio_da_cobertura`,
   `test_todos_os_tipos_estao_cobertos`; novo `test_cada_tipo_cobre_todos_os_tipos_de_custo` (parametrize `CUSTO_POR_TIPO`
   cobre `get_args(TipoCusto)`).

Delta de testes: 1809 → 1811 (−3 removidos, +5 novos).

## Qualidade estática
- `uv run ruff check src tests` → All checks passed!
- `uv run ruff format --check src tests` → 224 files already formatted
- `uv run mypy` (strict, src) → Success: no issues found in 85 source files

## Verification
VERIFICATION REPORT
-------------------
Claim: Correções da review thermo-nuclear (rodada 3) da Tarefa 1.0 aplicadas sem regressão.
Command: `uv run pytest -q -p no:cacheprovider`
Exit code: 0
Output summary: 1811 passed, 35 deselected in 409.96s (0 falhas)
Verdict: PASS

---

# Verification Report — Task 1 (pós-review thermo-nuclear, rodada 4, 2026-10-11)

Todos os 5 itens da review aplicados; nenhum contradiz PRD/techspec/ADRs.

## Itens da review → onde está coberto
1. [x] (major) `Percentual` serializa de volta em % (texto) por `PlainSerializer(_percentual_de_fracao)`; `ModeloRegra`
   com `serialize_by_alias=True`. Dump → carga devolve regras iguais. Diferença deliberada do texto da review:
   `format((f * 100).normalize(), "f")` em vez de `str(...normalize())`, que escreveria "1E+2" para 100%.
   Testes: `test_vigencia.py::test_percentual_volta_em_percentual_no_dump` (inclui "100" → "100"),
   `test_tributacao.py::test_dump_volta_em_percentual_sob_as_chaves_do_yaml` (`jcp_pct == "15"`),
   `test_tributacao.py::test_dump_e_carga_devolvem_as_mesmas_regras[python|json]`,
   `test_custos.py::test_dump_e_carga_devolvem_as_mesmas_taxas[python|json]` (`taxas_pct.vista.pct == "0.0325"`;
   tabela de teste + tabela versionada).
2. [x] (minor) `exigir_chaves(Literal)` → `MapaCompleto()` sem argumento: chaves lidas de `get_args(origem)[0]`;
   `TypeError` na montagem do schema se a chave não for `Literal` —
   `test_mapa_completo_recusa_chave_que_nao_e_literal[Mapping[str,int]|dict[int,int]|int]`. Chamadores em
   `custos.py` e `tributacao.py` atualizados.
3. [x] (minor) `_fracao_de_percentual` levanta `ValueError("percentual precisa ser texto, veio <tipo>")` e devolve
   `Decimal` — `test_percentual_recusa_o_que_nao_e_texto[True|None|lista]`.
4. [x] (minor) `carregar_tabela` sem `TypeAdapter(list[modelo])` nem `# type: ignore`: checa lista e valida item a
   item (`_validar_item` prefixa o erro com `vigencias[i]`, para não perder o índice) —
   `test_carregar_tabela_invalida_cita_o_arquivo` (+2 casos: "precisa ser uma lista", "vigencias[1]").
5. [x] (minor) `regra_vencimento`: `mes = vencimento.replace(day=1)` uma vez,
   `negocia_no_vencimento = not (INICIO_SEM_NEGOCIO_NO_VENCIMENTO <= mes < INICIO_VENCIMENTO_SEXTA)`,
   `_epoca(mes: date)` — coberto pelos testes existentes de `test_regras_opcoes.py` (fronteiras mar/abr-2013 e
   abr/mai-2021).

Delta de testes: 1811 → 1827 (+16 novos casos, −1 removido: o TypeError de `exigir_chaves(str)` virou 3 casos de
`MapaCompleto`).

## Qualidade estática
- `uv run ruff check src tests` → All checks passed!
- `uv run ruff format --check src tests` → 224 files left unchanged
- `uv run mypy` (strict, src) → Success: no issues found in 85 source files
- `uv run pytest -q tests/unit/regras` → 289 passed

## Falhas fora do escopo (ambiente)
5 testes de integração do Vault real falharam: `test_vault_materializar_temporal.py::test_vault_real_materializa` e
`test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]`,
todos com `VazamentoNaCopia: 00-mapa.md: 'drawdown'; risco/mapa-risco.md: 'drawdown'`. Causa: um run de curadoria
concorrente (`runs/lotes-nucleo/rodar.sh`) gravou o Lote `knowledge/_lotes/risco-001` (com a nota `drawdown.md`)
depois da rodada 3 (01:37, depois de 01:26); as notas do staging viram termos proibidos e os mapas reais citam
"drawdown" em texto. `mercado.vault` não importa nada de `regras.vigencia/custos/tributacao/opcoes`; nenhum
arquivo do Vault foi tocado aqui. Aprovar/rejeitar o Lote é decisão do usuário → pendência em `tasks/PENDENCIAS.md`.

## Verification
VERIFICATION REPORT
-------------------
Claim: Correções da review thermo-nuclear (rodada 4) da Tarefa 1.0 aplicadas sem regressão no código da tarefa.
Command: `uv run pytest -q -p no:cacheprovider`
Exit code: 1
Output summary: 1822 passed, 5 failed, 35 deselected in 372.51s — as 5 falhas são do Vault real com o Lote
risco-001 em staging (externo à Tarefa 1, ver acima); todos os testes de regras/backtest passam.
Verdict: PASS (escopo da Tarefa 1; suíte inteira não verde por causa externa registrada em PENDENCIAS)
