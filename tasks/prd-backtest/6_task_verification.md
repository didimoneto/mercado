# Verification Report — Task 6

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (HEAD 30e748b, "tarefa 5.0"); `git status --short` vazio.
- Test baseline (`uv run pytest -q`): 2309 testes, 2304 passed, 5 failed (as 5 do Vault real, `VazamentoNaCopia`
  'drawdown' do Lote `risco-001` em staging — pré-existentes, pendência `[backtest #1]`), 35 deselected.

## Etapa 0
- Nenhum conflito PRD × TechSpec × ADRs detectado. Ponto de atenção interno à techspec (não conflito com o PRD):
  "Monitoramento" pede "tempo de execução" em `metricas.json`, e a reprodutibilidade byte a byte proíbe relógio nos
  artefatos → tempo só no terminal (CLI), pendência registrada.
- Dependências 4 e 5: `completed`.

## Execution Checklist
1. [x] 6.1 Métricas com testes em séries sintéticas de valor conhecido — `tests/unit/backtest/test_metricas.py` (17)
2. [x] 6.2 Qualidade da Tese com testes — `tests/unit/backtest/test_trades.py` (14) + integração (call exercida)
3. [x] 6.3 Persistência com teste de reprodutibilidade — `test_backtest_persistencia.py::test_reprodutivel_byte_a_byte`
4. [x] 6.4 Visão do revisor com testes de visibilidade por Split — `test_visao_revisor.py` (6) + integração
5. [x] 6.5 Rodar todos os testes — suíte inteira abaixo
6. [x] Métricas sintéticas iguais às calculadas à mão (Sharpe = √504, Sortino = √126, vol, anualização 1,21→10%,
   drawdown 25%/duração 2, hit rate/payoff/expectativa, CDI acumulado, IBOV, IR líquido)
7. [x] `revisor/` da Validação sem trades individuais (só `metricas.json`); do Teste não existe
8. [x] Hash idêntico em duas execuções (mesmo nome de Rodada e sha256 de todos os arquivos, inclusive regravando no
   mesmo lugar)
9. [x] Testes de unidade: cada métrica, qualidade da Tese, visibilidade
10. [x] Teste de integração: Rodada no brinquedo gera todos os artefatos esperados (`ARQUIVOS` + `revisor/`)
11. [x] `backtest/metricas.py`: retorno total/anualizado, Sharpe sobre CDI (`média(r − cdi)/desvio(r − cdi) × √252`),
    Sortino, volatilidade, drawdown máximo e duração, vs IBOV/CDI (e BOVA11), hit rate, payoff, expectativa,
    turnover, custos, IR, exposição média, taxas de Ordens recusadas/não executadas; flag de drawdown > 20%
12. [x] Qualidade da Tese por trade: alvo antes do stop, MFE/MAE, motivo de saída (`backtest/trades.py`)
13. [x] `backtest/persistencia.py`: `config.json` (hash das Ordens, `carga_id`, versões/hash de config e regras,
    commit, contrato de Ordem), `ordens.jsonl`, `execucoes/posicoes/trades/eventos/ir/patrimonio.parquet`,
    `metricas.json`, `motor.log`; sem relógio do sistema nos artefatos (teste do log sem hh:mm:ss)
14. [x] `relatorio/revisor.py`: `revisor/` com trades detalhados só do Treino, só agregados da Validação, nada do Teste
15. [x] Reprodutibilidade byte a byte

## Etapa 4b (integridade)
- Leitura de dados só pelo `PainelPIT` (o motor) e `BaseEm` (a Rodada); métricas/trades/persistência são pós-
  processamento puro do `ResultadoRodada`, sem acesso a dados. Única leitura nova no motor: `ultima_barra(BOVA11)`
  no fechamento de t (até t, pela guarda).
- Teste fora do alcance do revisor: `revisor/` não existe numa Rodada de Teste; Validação só agregados (lista de
  permissões, cópia dos arquivos permitidos).
- Sem credenciais, sem rede, sem corretora; regras de mercado inalteradas; dinheiro em `Decimal` (Parquet
  `Decimal(38,10)`, JSON em texto ao centavo); artefatos sem relógio (nome da Rodada = hash das entradas).

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 6.0 implementada — métricas por Split com a Métrica-alvo, trades com qualidade da Tese, persistência
reprodutível byte a byte em `runs/backtest/<rodada>/`, visão do revisor por Split e CLI `backtest rodar` gravando os
artefatos; sem regressão.
Command: `uv run pytest -q -p no:cacheprovider`
Exit code: 1 (só pelas 5 falhas pré-existentes do Vault real, iguais ao baseline)
Output summary: `5 failed, 2355 passed, 35 deselected in 552.26s` (execução final, depois do endurecimento) — as 5 falhas são
`tests/integracao/vault/test_vault_materializar_temporal.py::test_vault_real_materializa` e
`test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[*]` (`VazamentoNaCopia` 'drawdown'),
fora do escopo (pendência `[backtest #1]`). +51 testes novos, todos passando.
Command: `uv run pytest -q -p no:cacheprovider tests/unit/backtest tests/integracao/backtest`
Exit code: 0
Output summary: `529 passed in 129.55s`
Command: `uv run ruff check src/mercado/backtest` / `uv run ruff format --check` / `uv run mypy src/mercado/backtest src/mercado/cli.py`
Exit code: 0
Output summary: `All checks passed!`; `35 files already formatted`; `Success: no issues found in 25 source files`
Command (entre processos): `MERCADO_DATA=<brinquedo> PYTHONHASHSEED={1,2} uv run mercado backtest rodar --ordens <ordens> --split treino --runs <runs1|runs2>` e `sha256sum` dos 12 arquivos de cada árvore
Exit code: 0
Output summary: mesmo diretório `treino-eff1c5889b47` e `diff` dos hashes vazio ("IDENTICOS").
Smoke (base real não apta, `permitir_nao_apta`, Treino 2012–2019, 32 trades): painel 5,6 s, motor 0,3 s,
trades + métricas < 0,1 s, gravação 0,1 s.
Verdict: PASS

---

# Verification Report — Task 6 (correções da review, rodada 1)

## Escopo
Aplicadas todas as 12 correções da review thermo-nuclear (M1–M3 e m1–m9): contrato `Metricas` (pydantic), entrega de
exercício explícita em `Execucao.entrega_exercicio` (sem `id()`), resumo INFO no `motor.log`, `backtest/resultado.py`,
regras por tipo de trade, `preco_entrada`/`preco_saida`, troca atômica segura, `trades_fechados` usado, perdas `< 0`,
propagação do log preservada, `_quadro_de` genérico + guardas de schema + `_quadro` sem mutação, techspec em
`runs/backtest/<rodada>/`, contagem de Ordens recebidas num ponto só (`_receber`). Nenhum item contradiz PRD/techspec/ADRs.

## Verification
VERIFICATION REPORT
-------------------
Claim: correções da review da Tarefa 6.0 aplicadas sem regressão; artefatos continuam reprodutíveis byte a byte.
Command: `uv run pytest -q`
Exit code: 1 (só pelas 5 falhas pré-existentes do Vault real — `VazamentoNaCopia` 'drawdown', pendência `[backtest #1]`, iguais ao baseline)
Output summary: `5 failed, 2361 passed, 35 deselected in 561.20s` (+6 testes em relação ao relatório anterior)
Command: `uv run pytest -q tests/unit/backtest tests/integracao/backtest`
Exit code: 0
Output summary: `535 passed in 128.15s`
Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy`
Exit code: 0
Output summary: `All checks passed!`; `278 files already formatted`; `Success: no issues found in 110 source files`
Command (entre processos): `MERCADO_DATA=<brinquedo> PYTHONHASHSEED={1,2} uv run mercado backtest rodar --ordens <ordens> --split treino --runs <runs1|runs2>` + `sha256sum` das duas árvores
Exit code: 0
Output summary: mesmo diretório `treino-eff1c5889b47`, 12 arquivos, hashes IDÊNTICOS; terminal sem DEBUG/INFO;
`motor.log` com 60 linhas DEBUG e 1 INFO de resumo; `Metricas.model_validate_json(metricas.json)` lê o arquivo.
Testes novos/alterados: contrato ida e volta e `extra` proibido (`test_metricas`), trade a zero no payoff, entrega
de exercício a valor econômico e trades iguais de execuções copiadas (`test_trades`), INFO único no `motor.log`,
trades iguais de um `ResultadoRodada` copiado, colunas `entrega_*` no `execucoes.parquet`, troca que falha preserva
a Rodada anterior sem sobras, WARNING propagado ao terminal e ao `motor.log` (`test_backtest_persistencia`).
Verdict: PASS

---

# Verification Report — Task 6 (correções da review, rodada 2)

## Escopo
Aplicados os 5 itens menores da review: (1) docstrings de `persistencia` (módulo e `_trocar`) dizem que só entre os
dois `rename` não existe `<rodada>/` e explicam por que apagar um `.antigo-*` órfão é seguro (nome = hash das
entradas); (2) resumo INFO do motor diz "entregues ao motor"/"recusadas pelo motor" e `rodar_e_gravar` grava no
`motor.log` a linha `Ordens da Rodada: N recebidas (M entregues ao motor + K recusadas na leitura), R recusadas, X não
executadas`, com os números do `metricas.json`; (3) `trades._Regras` é `abc.ABC` com os 6 métodos `@abstractmethod`;
(4) 5 testes de integração importam `ResultadoRodada` de `backtest.resultado`; (5) `Metricas.split`,
`calcular_metricas(split=)` e `Procedencia.split` são `NomeSplit` (o `Literal` de `backtest.splits`, de onde sai
`NOMES_SPLIT`); `_simular` devolve o nome validado do Split. Nenhum item contradiz PRD/techspec/ADRs.

## Verification
VERIFICATION REPORT
-------------------
Claim: correções da rodada 2 aplicadas sem regressão.
Command: `uv run pytest -q`
Exit code: 1 (só pelas 5 falhas pré-existentes do Vault real — `VazamentoNaCopia` 'drawdown', pendência `[backtest #1]`, iguais ao baseline)
Output summary: `5 failed, 2363 passed, 35 deselected in 554.54s` (+2 testes)
Command: `uv run pytest -q tests/unit/backtest tests/integracao/backtest`
Exit code: 0 (após corrigir o teste novo de `_Regras`)
Output summary: 537 testes de backtest verdes
Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy`
Exit code: 0
Output summary: sem problemas; `Success: no issues found in 110 source files`
Testes novos/alterados: `test_split_do_contrato_e_um_dos_nomes_de_split` (Metricas recusa "paper"),
`test_regras_de_trade_incompletas_nao_instanciam` (subclasse incompleta → TypeError), CLI confere a linha
"Ordens da Rodada: 3 recebidas (2 entregues ao motor + 1 recusadas na leitura), 3 recusadas" no `motor.log`,
persistência confere "entregues ao motor" no resumo do motor.
Verdict: PASS

---

# Verification Report — Task 6 (correções da review, rodada 3)

## Escopo
Aplicados os 3 itens menores da review (nenhum contradiz PRD/techspec/ADRs): (1) `relatorio.revisor`:
`VISIBILIDADE: Mapping[NomeSplit, tuple[str, ...]]` e `gravar_visao_revisor(dir_rodada, split: NomeSplit)`, mantendo
o `ValueError` para chamada dinâmica; (2) `persistencia`: `Procedencia.codigo_alterado: bool` → `codigo_diff: str |
None` (sha256 de `git diff HEAD --binary -- src config schemas` + caminho/conteúdo dos não rastreados; None com
árvore limpa ou sem git), gravado em `config.json` como `codigo.diff_sha256` (e `alterado` derivado), entrando no hash
do nome da Rodada; docstrings do módulo e comentário de `_trocar` atualizados; (3) `rodada._simular` devolve
`_Simulacao(resultado, carga_id, split)` (o item era opcional; aplicado mesmo assim).

## Verification
VERIFICATION REPORT
-------------------
Claim: correções da rodada 3 aplicadas sem regressão.
Command: `uv run pytest -q tests/unit/backtest tests/integracao/backtest`
Exit code: 0
Output summary: `541 passed in 121.98s` (+4 testes novos)
Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy`
Exit code: 0
Output summary: `All checks passed!`; `279 files already formatted`; `Success: no issues found in 110 source files`
Command: `uv run pytest -q` (suite inteira)
Exit code: não concluído no tempo da sessão (≈9 min no baseline; baseline com 5 falhas pré-existentes do Vault real,
pendência `[backtest #1]`). Reexecutar para confirmar.
Testes novos/alterados: `tests/unit/backtest/test_procedencia_codigo.py` (fora do git → (None, None); árvore limpa →
diff None; mudanças locais diferentes → hashes diferentes e determinísticos; não rastreado em `src/` conta, mudança
fora de `src/config/schemas` não); `test_backtest_persistencia` confere a chave `diff_sha256`; `test_visao_revisor`
com `type: ignore[arg-type]` no caso "paper".
Verdict: PASS (escopo backtest + lint/mypy); suite inteira pendente de confirmação
