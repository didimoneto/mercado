# Verification Report — Task 6

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. PRD F2 (RF-06 a RF-08), RF-19, RF-26 e a techspec (`snapshot/anonimizar.py`, scanner,
"Integridade da Avaliação": contaminação) concordam; ADR 0002 (contaminação, Teste travado) e 0009 (cópia filtrada
do Vault) respeitados. Dependência 5: `completed`. Interpretação registrada (memória e PENDENCIAS): "preços base 100
por arquivo" = base 100 no fechamento bruto mais recente até D de cada ativo, igual em todos os arquivos (o stop/alvo
da Decisão precisa de uma escala única por ativo).

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (HEAD 3b0383b, tarefa 5.0), `git status --short` vazio.
- Test baseline (`uv run pytest -q`, com `--basetemp` no scratchpad): 2996 testes rodados, 2990 passando, 6 falhando
  (pré-existentes, conferidos no HEAD num `git worktree`: 5 do Vault real com `VazamentoNaCopia` — pendência
  `[prd-analista #4]` — e o hypothesis intermitente `test_propriedade_copia_nao_menciona_nota_oculta`).

## Execution Checklist
- [x] 6.1 Anonimizador com testes (estabilidade, ida e volta, faixas de porte) — `tests/unit/snapshot/test_snapshot_anonimizar.py`
- [x] 6.2 Scanner do anonimizado com testes — `tests/unit/snapshot/test_snapshot_vazamento_anonimizado.py`
- [x] 6.3 Vault sem Casos no anonimizado, com teste — `tests/unit/vault/test_vault_sem_casos.py`
- [x] 6.4 Par completo com o Claude falso e relatório de contaminação — `tests/integracao/rodada/test_rodada_par_completo.py`
  (2 × 60 Decisões, 121 chamadas do falso), CLI em `test_rodada_cli.py::test_rodar_completa_agenda_o_par_e_mede_a_contaminacao`
- [x] 6.5 Propriedade: Snapshot anonimizado de D aleatório sem ticker, nome ou data real —
  `tests/integracao/snapshot/test_snapshot_anonimizado_propriedade.py` (hypothesis sobre D e semente, base com
  canários e cadeia ampla, Conta com ação e estrutura; proibidos levantados da base inteira; controle: o nomeado é acusado)
- [x] 6.6 Rodar todos os testes
- [x] Critério: zero tickers, nomes e datas reais nos Snapshots anonimizados (propriedade + 20 datas da base real, `-m lento`)
- [x] Critério: Ordens geradas da Decisão anonimizada apontam para os ativos reais corretos (par: `ordens.jsonl` com
  PETR4, id real e stop/alvo × referência/100; ida e volta na unidade)
- [x] Testes de unidade: anonimizador, scanner
- [x] Testes de integração: par completo com o Claude falso; propriedade
- [x] Req: ticker → `A01…`, objeto → `O01…`; nomes removidos
- [x] Req: datas → `P-n`/`P+n`; vencimentos em pregões
- [x] Req: preços base 100; strikes em % de moneyness
- [x] Req: fundamentos absolutos → razões + porte; setor e macro mantidos
- [x] Req: cópia do Vault sem Casos
- [x] Req: scanner estendido (nenhuma data absoluta; nenhum ticker ou nome real da tabela `empresas`, palavra inteira)
- [x] Req: `conversao` desfaz o mapeamento antes das Ordens (`conversao.Desanonimizacao` via `regras.validar`)
- [x] Req: `--tipo completa` sem `--anonimizado` agenda as duas Rodadas com as mesmas datas; relatório do par com Δ
  Métrica-alvo e Δ taxa de acerto das Teses (`contaminacao.json`/`.md`)
- [x] Nomeado inalterado: 10 Snapshots (5 datas × Conta com/sem posição) gerados com o HEAD e com o código novo, `diff -r` vazio
- [x] Etapa 4b: leitura só por `BaseEm(D)` (o mapa consulta `precos`/`empresas` da própria base de D; o Universo do
  Split só numera códigos por hash com a semente); mapa fora do `ws/`; cópia do Vault sem Casos e escaneada; Teste
  travado intacto; sem credenciais, sem corretora; porte é parâmetro do anonimizador, não regra de mercado;
  semente gravada (determinístico), artefatos sem relógio.

## Verification
VERIFICATION REPORT
-------------------
Claim: modo anonimizado, Vault sem Casos, desanonimização, par completo e indicador de contaminação implementados,
sem regressões (as 6 falhas são as pré-existentes do baseline).
Command: `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/btf`
Exit code: 1 (só pelas 6 falhas pré-existentes do Vault real / hypothesis intermitente, idênticas ao baseline)
Output summary: `6 failed, 3055 passed, 39 deselected in 798.12s` (baseline: 6 failed, 2990 passed; +65 testes
novos, todos passando). Falhas: `test_vault_real_materializa`, `test_vault_real_em_cada_data_sem_caso_futuro[4 datas]`,
`test_propriedade_copia_nao_menciona_nota_oculta` — as mesmas do baseline.
Extra: `uv run pytest -m lento tests/integracao/snapshot/test_snapshot_base_real.py -k anonimizado` → 1 passed
(20 datas reais anonimizadas, scanner limpo e orçamento ok); `ruff check`, `ruff format --check`, `mypy src` limpos.
Verdict: PASS

---

# Verification Report — Task 6 (correções da review thermo-nuclear)

## Itens aplicados
- M1: `snapshot/modo.py` (`Nomeado`/`Anonimizado`, `SnapshotNomeado`/`SnapshotAnonimizado`: `escanear`,
  `escanear_vault`, `rotulo_d`, `gravar_mapa`, `com_mapa`); `ContextoDeD(ctx, snapshot, aviso)` +
  `desanonimizador()`; `_Preparo.modo`; `_decidir`, `contexto_de_d`, `snapshot_isolado`, `decidir_isolada` sem if
  de modo (m11 some junto).
- M2: testes de Rodada anonimizada invalidada por `ticker_real` em `vault/derivativos/delta.md` e por `nome_real` em
  `ativos/...`; `anonimizacao.json` ausente do `ws/` de todas as 120 Decisões do par e do `snapshot.tar.zst`.
- M3: um `_preparar` só em `rodar_par`; `_Preparo.anonimizado(semente)`; guarda inalcançável removida.
- M4: cópia sem Casos sem vigência, datas do aviso de revogada e `consultado_em`; scanner da cópia segue sem datas
  (prosa com leis/anos) — pendência `[prd-analista #6]`, `contaminacao.md` e docstring do orquestrador.
- m1–m14: contaminação só na própria pasta na transição (dentro da trava), `retomar` de concluída só lê, par sumido
  → log + None; CLI `--semente` no par; reordenação de eventos/vencimentos; inversos em cache, `_vencimento` sem
  parâmetro morto, IBOV como referência Decimal; zero no centavo → `ErroDecisao`; `Rotulos` com métodos de política;
  validador do `Manifesto`; isenção de ano só em colunas de contagem e no `manifesto.json`; `macro.md` com `M-n` nas
  séries mensais (nomeado inalterado); pendências m13 e m1; desvios de interface na techspec.
- Nomeado conferido byte a byte contra o HEAD (git worktree, 9 Snapshots): idêntico.

## Verification
VERIFICATION REPORT
-------------------
Claim: todas as correções da review aplicadas (o meio "scanner da cópia com datas" do M4 registrado como pendência),
sem regressões.
Command: `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/bt` (suíte inteira) e, depois do ajuste do
caminho do manifesto no teste do par, `uv run pytest -q tests/integracao/rodada/test_rodada_par_completo.py`.
Exit code: 1 na suíte inteira (6 falhas pré-existentes + 1 do teste novo, corrigida e reexecutada: 6 passed).
Output summary: `7 failed, 3064 passed, 39 deselected in 942.20s`; a 7ª falha (`test_par_completo_de_ponta_a_ponta`,
caminho `snapshot/manifesto.json` no helper do teste) foi corrigida → `6 passed in 104.22s`. As 6 restantes são as
do baseline (HEAD): `test_vault_real_materializa`, `test_vault_real_em_cada_data_sem_caso_futuro[4 datas]`
(`VazamentoNaCopia` no `knowledge/` real, pendência `[prd-analista #4]`) e o hypothesis intermitente
`test_propriedade_copia_nao_menciona_nota_oculta` (`.origem.json` com a data de um Diário). Flake corrigido nesta
rodada: `test_snapshot_anonimizado_sem_ticker_nome_ou_data_real` com D = último pregão.
Extra: `ruff check`, `ruff format --check`, `mypy src` limpos.
Verdict: PASS

---

# Verification Report — Task 6 (correções da segunda review thermo-nuclear, 8 itens menores)

## Itens aplicados
- `rodada/contaminacao.py::_lado`: `OSError`/`ValidationError` do `backtest/metricas.json` → `ParIncompativel`; o
  par concluído sem `metricas.json` dá uma linha no `rodada.log` e None (teste novo em
  `test_rodada_par_completo.py::test_anonimizada_agendada_enquanto_a_nomeada_pausa`).
- `snapshot/vazamento.py`: um parâmetro só, `datas: RegraDatas = DatasFuturas(permitidas) | ProibidosAnonimizado`,
  despachado antes do laço (`_LinhasNomeado`/`_LinhasAnonimizado`); sem `datas_permitidas`, `anonimizado` e o
  `ValueError`. `SnapshotNomeado`/`SnapshotAnonimizado.escanear` montam a regra; `conversao.py` e ~25 chamadas de
  teste migradas.
- `vault/materializar.py`: `PoliticaCopia(casos, datas)` (`COM_CASOS`/`SEM_CASOS`), `materializar(copia=)`,
  `termos_ocultos(copia=)`; `Modo.copia` no lugar de `Modo.casos`.
- `_Preparo.contagem_inicial` (propriedade) no lugar de `_contagem_inicial`.
- `snapshot.modo.semente_do_pedido` + `SementeSemAnonimizado`, usados por `PedidoRodada.semente_do_modo`
  (→ `RodadaRecusada`) e pela CLI do Snapshot (→ saída 2).
- Docstrings do `rodar_par` e do teste do par: contaminação só na Rodada que conclui por último.
- `detalhes._secao_tecnicos`: `rotulo` na compreensão.
- `rodada/par.py` extraído agora (`DesfechoPar`, `rodar_par`); `contaminacao.registrar_ao_concluir` e
  `modelos.anotar_log` evitam o ciclo de import; `orquestrador.py` 884 → 812 linhas.

## Verification
VERIFICATION REPORT
-------------------
Claim: os 8 itens da segunda review aplicados, sem regressões.
Command: `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/bt` (suíte inteira); antes, os alvos
`tests/unit/snapshot tests/unit/vault tests/unit/analista tests/integracao/snapshot` (948 passed) e
`tests/integracao/rodada/test_rodada_par_completo.py tests/integracao/rodada/test_rodada_cli.py` (16 passed).
Exit code: 1 (só as falhas do baseline).
Output summary: `6 failed, 3064 passed, 39 deselected in 870.53s`. As 6 são as do baseline do relatório anterior:
`test_vault_real_materializa` e `test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15, 2015-06-15, 2020-06-15,
2026-10-12]` (`VazamentoNaCopia` 'drawdown' no `knowledge/` real, pendência `[prd-analista #4]`) e o hypothesis
intermitente `test_propriedade_copia_nao_menciona_nota_oculta` (`.origem.json` com a data de um Diário,
d=2026-09-30). Nenhuma falha nova.
Extra: `ruff check`, `ruff format --check`, `mypy src` limpos.
Verdict: PASS

---

# Verification Report — Task 6 (correções da terceira review thermo-nuclear, 5 itens menores)

## Itens aplicados
- `rodada/par.py::rodar_par`: a `retomar` da anonimizada depois da nomeada concluída fica num `try/except
  orquestrador.RECUSAS`; o motivo vai para o `rodada.log` da anonimizada e para `DesfechoPar.recusa`, e o par volta
  com o desfecho da nomeada e a anonimizada como está em disco (agendada). Teste novo
  `test_rodada_par_completo.py::test_anonimizada_recusada_depois_da_nomeada_concluida_nao_perde_a_nomeada` (segura a
  `trava_da_rodada` da anonimizada durante a nomeada; depois `retomar` conclui o par com contaminação).
- `cli_rodada.py`: `_resumo(desfecho)` (só as linhas) separado de `_informar(*desfechos)` (aviso de simulação uma
  vez, resumo de cada, contaminação da última, saída). Par concluído: nomeada → anonimizada → contaminação.
  `test_rodar_completa_agenda_o_par_e_mede_a_contaminacao` estendido (linhas da nomeada, ordem, aviso único); teste
  novo `test_rodar_completa_com_a_anonimizada_recusada_mostra_a_nomeada_concluida` (saída 1, não 2).
- `rodada/orquestrador.py`: API pública de montagem (`Preparo`, `preparar`, `proximo_diretorio`, `criar`,
  `executar`) documentada no docstring; `RECUSAS` público, usado pelo par e como `_RECUSAS` da CLI.
- `snapshot/vazamento.py`: `ProibidosAnonimizado(tickers, nomes, datas: DatasAbsolutas | SemDatas =
  DATAS_ABSOLUTAS)`; o `if` de datas saiu do laço; `RegraDatas.linhas(d, arquivo)` e `.do_caminho` substituem
  `_linhas` e os dois `isinstance`. `MapaAnonimo.proibidos(datas=SEM_DATAS)` em `SnapshotAnonimizado.escanear_vault`.
- `knowledge/.obsidian/`: não tocado; pendência `[prd-analista #6]` para a etapa de commit deixá-lo de fora e para o
  usuário decidir se versiona.

## Verification
VERIFICATION REPORT
-------------------
Claim: os 5 itens da terceira review aplicados, sem regressões.
Command: `uv run pytest -q` (suíte inteira); antes, `tests/integracao/rodada/test_rodada_cli.py` (11 passed) e o
teste novo do par (1 passed).
Exit code: 1 (só as falhas do baseline).
Output summary: `6 failed, 3066 passed, 39 deselected in 743.21s`. As 6 são as mesmas do baseline dos relatórios
anteriores, do conteúdo do `knowledge/` real (pendência `[prd-analista #4]`, curadoria do usuário):
`test_vault_real_materializa` e `test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15, 2015-06-15, 2020-06-15,
2026-10-12]` (`VazamentoNaCopia` 'drawdown' em `00-mapa.md`/`risco/mapa-risco.md`) e o hypothesis intermitente
`test_propriedade_copia_nao_menciona_nota_oculta` (`.origem.json` com 2026-09-30). Nenhuma falha nova (+2 testes
passando).
Extra: `ruff check src tests`, `ruff format --check src tests`, `mypy src` limpos.
Verdict: PASS
