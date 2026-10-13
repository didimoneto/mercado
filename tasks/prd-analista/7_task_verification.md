# Verification Report — Task 7

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado (PRD RF-24/RF-25/"Reprodutibilidade" × techspec "Monitoramento e Observabilidade",
"Integridade da Avaliação" × ADR 0002/0003). Dependência: Tarefa 5.0 `completed`.

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (`git status --short` vazio; HEAD 903b56f, Tarefa 6.0).
- Test baseline (`uv run pytest -q --basetemp=<scratchpad>`; coletado antes das primeiras edições, então mede o código
  pré-mudança): 3072 testes, 3066 passando, 6 falhando (pré-existentes:
  5 do Vault real com `VazamentoNaCopia` — pendência `[prd-analista #4]` — e o hypothesis intermitente
  `test_propriedade_copia_nao_menciona_nota_oculta`, que no ambiente atual também cai no Vault real). 746 s.

## Execution Checklist
=== CHECKLIST PRE-IMPLEMENTACAO ===
1. [x] 7.1 Relatório com teste de conteúdo — `rodada/relatorio.py`; `test_relatorio_da_rodada_concluida`, `test_rodada_relatorio_partes.py`
2. [x] 7.2 Exportação ao revisor com testes de visibilidade por Split — `revisor.gravar_decisoes_revisor`, `rodada/decisoes.exportar_ao_revisor`; `test_visao_revisor_decisoes.py`, `test_exportacao_ao_revisor_por_split`
3. [x] 7.3 `--reusar-decisoes` com teste de igualdade byte a byte — `rodada/reuso.py`, CLI; `test_reusar_decisoes_reproduz_o_backtest_byte_a_byte`, `test_resumo_com_referencias_relatorio_e_reuso`
4. [x] 7.4 Rodar todos os testes — suíte completa abaixo
5. [x] Exportação da Validação sem nenhuma Decisão individual — só `metricas.json` + `decisoes.json` (sem Datas), conferido por `rglob`
6. [x] Reuso reproduz exatamente o backtest original — `hashes_dos_artefatos(reuso) == hashes_dos_artefatos(backtest)`, zero chamadas ao LLM
7. [x] Testes de unidade: relatório, visibilidade
8. [x] Testes de integração: Rodada → relatório → exportação → reuso
9. [x] `relatorio.md`: Métrica-alvo e métricas do motor
10. [x] comparação com as Estratégias de referência no mesmo Split (`rodada/referencias.py`, `referencias.json`)
11. [x] taxa de validade (1ª, 2ª, sem novas posições)
12. [x] uso e tempo
13. [x] métricas por convicção
14. [x] top erros de validação
15. [x] contaminação (se par completo) — próprio ou do par; nomeada refeita por `rodar_par`; `mercado rodada relatorio`
16. [x] revisor: Treino com `decisao.json`, `decisao.md`, notas lidas e referência ao Snapshot; Validação só agregados; Teste nada
17. [x] `mercado rodada rodar --reusar-decisoes <id>`: mesmas Ordens, backtest idêntico
===================================

Etapa 4b: leitura de dados só via `BaseEm`/motor (referências e reuso pelo `backtest.rodada`); nenhum dado novo chega
a Snapshot/workspace; revisor sem nada do Teste e só agregados da Validação; sem credenciais, sem ordens reais;
artefatos sem relógio (relatório determinístico, testado).

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 7.0 implementada sem regressões; testes novos cobrem relatório, visibilidade por Split e reuso byte a byte.
Command: `uv run pytest -q --basetemp=<scratchpad>/bt7 -p no:cacheprovider` (suíte completa, execução nova depois de
  todas as correções) + `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy`
Exit code: pytest 1 (só falhas pré-existentes); ruff 0; mypy 0
Output summary: 6 failed, 3092 passed, 39 deselected in 870 s. As 6 falhas são exatamente as do baseline (Vault real
  com `VazamentoNaCopia`, pendência `[prd-analista #4]`, fora do escopo). 26 testes novos passando. Execução anterior
  (antes da correção) tinha 2 falhas novas na igualdade continua × retomada, causadas pelo `revisor/decisoes.json`
  (agregados com o uso das chamadas pausadas): o helper `_comparaveis` passou a excluí-lo e o docstring do
  orquestrador registra a exceção. ruff: "All checks passed!", "394 files already formatted"; mypy: "Success: no
  issues found in 171 source files".
Verdict: PASS

---

# Verification Report — Task 7 (correções da review thermo-nuclear)

## Escopo
Os 10 itens da review (3 major, 7 minor) aplicados; nenhum contradiz PRD/techspec/ADRs. Resumo: regra única
`registro.ordens_da_decisao` (Rodada, retomada, reuso) e `orquestrador.pregoes_do_split` público no reuso;
`ReferenciaSnapshot` e agregados tipados (`BaseModel`) no revisor; exportação dentro do `try` de `executar` com
`RegistroInvalido` → `RodadaDivergente` (Rodada `invalida`) e gravação atômica do `revisor/` (helpers de troca de
diretório movidos para `mercado.arquivos` por causa do ciclo persistencia ↔ revisor); `VisaoSplit` + Data repetida
recusada; `Referencias.por_estrategia`/`metrica_alvo_por_estrategia` na CLI e no relatório; sementes da aleatória da
config (`sementes_sensibilidade`), exceções de domínio restritas e uma leitura de `referencias.json`;
`rodada/fechamento.py` (`_gerar`, `gravar_relatorio`, `relatorio`); `--tipo` com padrão na assinatura e
`SUBPASTA_BACKTEST`; `decisoes.json` função só das Decisões (sem id, uso, durações, pausas) e o `del` do
`_comparaveis` removido; relatório fora do Treino sem exemplos de erro nem Datas no Código. Pendências novas em
`tasks/PENDENCIAS.md` (três itens `[prd-analista #7]` "Review thermo-nuclear da Tarefa 7.0").

## Testes novos/alterados
- `tests/unit/backtest/test_visao_revisor_decisoes.py`: `VisaoSplit`, modelos pydantic no lugar de dicts, Data repetida
  recusada sem mexer na visão, erro no meio da cópia deixa o `revisor/` como estava (troca atômica).
- `tests/unit/rodada/test_rodada_relatorio_partes.py`: `Validade` sem pausas, agregados iguais com uma Decisão
  arquivada (`pausa-<n>/`), relatório da Validação sem exemplos/Datas, `metrica_alvo_por_estrategia`,
  `ordens_da_decisao` (válida, sem novas posições, outra Data, Ordem ilegível).
- `tests/integracao/rodada/test_rodada_relatorio_reuso.py`: agregados sem id/uso;
  `test_registro_fora_do_formato_na_exportacao_deixa_a_rodada_invalida` (estado `invalida`/`divergencia`, `retomar`
  recusa).
- `tests/integracao/rodada/test_rodada_orquestrador.py`: `_comparaveis` sem a exceção de `revisor/decisoes.json`
  (contínua × retomada idênticas, inclusive a visão do revisor).

VERIFICATION REPORT
-------------------
Claim: Correções da review da Tarefa 7.0 aplicadas sem regressão; a suíte está verde fora das 6 falhas pré-existentes
  do Vault real.
Command: `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/bt/full` (suíte completa, depois de todas as
  mudanças) + `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy`; antes, os
  subconjuntos `tests/integracao/rodada tests/unit/rodada tests/unit/backtest
  tests/integracao/backtest/test_backtest_avanco.py tests/unit/test_cli*.py` (740 passed, 364 s).
Exit code: pytest 1 (só falhas pré-existentes); ruff 0; ruff format 0; mypy 0
Output summary: 6 failed, 3099 passed, 39 deselected in 890 s. As 6 falhas são as mesmas do baseline e do relatório
  anterior, todas no Vault real (`knowledge/`, fora do escopo, pendência `[prd-analista #4]`):
  `test_vault_real_materializa`, `test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|
  2026-10-12]` (`VazamentoNaCopia` em `00-mapa.md`/`risco/mapa-risco.md`: 'drawdown') e
  `test_propriedade_copia_nao_menciona_nota_oculta` (hypothesis sobre o Vault real). 3099 = 3092 + 7 testes novos.
  ruff: "All checks passed!"; mypy: "Success: no issues found in 172 source files". `mercado rodada rodar --help`
  mostra `--tipo ... [default: amostrada]` e o efeito de `--runs` em `<runs>/backtest/`.
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: As 5 correções da 2ª review thermo-nuclear da Tarefa 7.0 (ModeloRodada única, Ambiente em `modelos` sem
  ciclo com `fechamento`, `divergencia_da_base` única para retomada e reuso, `Counter` + `if` explícito no revisor,
  `Referencias.rotulo`/`semeada` no CLI e no relatório) aplicadas sem regressão.
Command: `uv run ruff check src tests`, `uv run ruff format --check src`, `uv run mypy`; suíte completa
  `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/bt <chunk>` em 22 blocos (cada diretório de
  `tests/unit/`, de `tests/integracao/`, os arquivos soltos de cada um e `tests/llm tests/rede tests/sanidade`),
  apagando o basetemp entre blocos. Uma primeira execução de uma vez só (`uv run pytest -q`) terminou com 175 erros
  de `OSError: [Errno 28] No space left on device` (disco em 100%, 4,4 MB livres; o basetemp dela tinha 3,9 GB) — não
  são falhas de código; daí a execução em blocos.
Exit code: ruff 0; ruff format 0; mypy 0 ("Success: no issues found in 172 source files"); pytest 0 em 20 blocos,
  1 em `tests/integracao/vault/` (só as falhas pré-existentes), 5 em `tests/llm tests/rede tests/sanidade` (tudo
  deselecionado pelos marcadores, como na suíte completa).
Output summary: 3101 passed, 6 failed, 9 deselected nos blocos (+30 deselecionados no bloco llm/rede/sanidade = os 39
  da suíte completa). 3101 = 3099 do relatório anterior + 2 testes novos
  (`test_rotulo_da_semeada_diz_as_sementes_mesmo_com_uma_so`, `test_divergencia_da_base_confere_carga_pregoes_e_datas`).
  As 6 falhas são exatamente as do baseline, no Vault real (`knowledge/`, pendência `[prd-analista #4]`):
  `test_vault_real_materializa`, `test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|
  2026-10-12]` e `test_propriedade_copia_nao_menciona_nota_oculta`. `tests/integracao/rodada/` 50 passed (inclui a
  CLI com "aleatoria (média de 5 sementes)" e a retomada com "a base mudou").
Verdict: PASS

---

# Verification Report — Task 7 (correções da 3ª review thermo-nuclear)

## Escopo
Os 5 itens minor aplicados, inclusive o opcional; nenhum contradiz PRD/techspec/ADRs:
1. `relatorio.montar(pasta, config, estado, *, runs, referencias)`: `gerar_relatorio` lê `rodada.yaml`/`estado.json`
   uma vez só e os repassa.
2. Sem reexport de `Ambiente` pelo orquestrador; testes (`tests/fixtures/rodada_analista.py`, script de subprocesso
   de `test_rodada_orquestrador.py`) importam do módulo próprio.
3. `Ambiente` em `src/mercado/rodada/ambiente.py` (importado por `orquestrador`, `fechamento`, `par`, `cli_rodada`);
   `rodada/modelos.py` só com os modelos de disco (sem `analista.chamar`, `RUNS_BACKTEST`, padrões de config além de
   `RUNS_PADRAO`).
4. `DesfechoReuso.so_procedencia` (+ `ARQUIVO_CONFIG_BACKTEST`) em `rodada/reuso.py`, testado em
   `tests/unit/rodada/test_rodada_reuso.py`; a CLI só imprime a mensagem.
5. Docstring de `decisoes.exportar_ao_revisor` sem `orquestrador._ler_registro`.

VERIFICATION REPORT
-------------------
Claim: As 5 correções da 3ª review thermo-nuclear da Tarefa 7.0 aplicadas sem regressão.
Command: `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy`; suíte completa
  `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/bt <bloco>` em 25 blocos (cada diretório de
  `tests/unit/` e `tests/integracao/`, os arquivos soltos de cada um, `tests/llm`, `tests/rede`, `tests/sanidade`),
  apagando o basetemp entre blocos (disco com 3-4 GB livres; a suíte de uma vez só já estourou o disco antes).
Exit code: ruff 0 ("All checks passed!"); ruff format 0 ("397 files already formatted"); mypy 0 ("Success: no issues
  found in 173 source files"); pytest 0 em 21 blocos, 1 em `tests/integracao/vault/` (só falhas pré-existentes),
  5 em `tests/llm`, `tests/rede`, `tests/sanidade` (tudo deselecionado pelos marcadores, como na suíte completa).
Output summary: 3109 passed, 6 failed, 9 deselected nos blocos. 3109 = 3101 do relatório anterior + 8 testes novos
  (`test_rodada_reuso.py`). As 6 falhas são exatamente as do baseline, no Vault real (`knowledge/`, pendência
  `[prd-analista #4]`): `test_vault_real_materializa`, `test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|
  2015-06-15|2020-06-15|2026-10-12]` e `test_propriedade_copia_nao_menciona_nota_oculta`. `tests/integracao/rodada/`
  50 passed; `tests/unit/rodada/` 45 passed.
Verdict: PASS
