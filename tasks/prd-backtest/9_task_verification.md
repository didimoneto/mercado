# Verification Report — Task 9

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. Reconciliação (não conflito): a techspec trazia `Motor.avancar(ordens_do_dia)`; a 9_task
pede `avancar(t, ordens)` como atalho das duas fases (ADR 0011) — adotada a da task e atualizada a tabela de
interfaces da techspec. Dependência (Tarefa 6) `completed`.

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (HEAD 6b7f749, tarefa 8.0); só `tasks/prd-backtest/9_task.md` (status
  `in_progress`).
- Test baseline (`uv run pytest -q`): 2499 testes, 2492 passed, 7 failed — 5 do Vault real (pré-existentes, iguais às
  tarefas anteriores) e 2 de `test_backtest_referencia.py` (sanidade) causados por edição concorrente de `src/` durante
  a execução (a chave da sanidade inclui o hash do `git diff`, que mudou no meio: "Rodadas da sanidade com bases ou
  códigos diferentes"). Na execução final, com o código parado, esses 2 passam.

## Execution Checklist
=== CHECKLIST PRE-IMPLEMENTACAO ===
1. [x] 9.1 Serialização do estado com testes (ida e volta) — `backtest/estado.py`; `test_estado_motor.py`
   (`test_ida_e_volta_em_todo_pregao`: estado no fechamento e no fim de cada um dos 60 pregões do brinquedo, mesmos
   bytes na volta; `test_estados_cobrem_todos_os_tipos`; Decimal com expoente; 11 casos de JSON inválido).
2. [x] 9.2 `avancar` com testes de idempotência — `test_motor_avancar.py` (`test_avancar_duas_vezes_no_mesmo_pregao_nao_muda_nada`,
   `test_avancar_de_novo_com_outras_ordens_e_recusado`, `test_avancar_recusa_pregao_anterior_ou_pulado`);
   `test_backtest_avanco.py::test_avancar_de_novo_o_mesmo_pregao_nao_muda_nenhum_byte`.
3. [x] 9.3 Equivalência `avancar` pregão a pregão = `rodar` contínuo no brinquedo (artefatos idênticos) —
   `test_motor_avancar.py::test_avancar_pregao_a_pregao_igual_a_rodar[ir-opcoes-eventos|eventos]` (motor novo
   retomado do JSON a cada pregão, painel só até o pregão) e
   `test_backtest_avanco.py::test_conta_grava_os_mesmos_artefatos_que_a_rodada` (Conta em disco, `BaseEm(t)` a cada
   pregão, metade em duas fases: `ordens.jsonl` e os 5 Parquets byte a byte iguais aos da Rodada; Conta final igual).
4. [x] 9.4 Comando CLI — `mercado backtest avancar --conta <dir> [--ordens <jsonl>] [--pregao D] [--criar [--config X]]`;
   `test_cli_avancar`, `test_cli_avancar_base_nao_apta`.
5. [x] 9.5 Rodar todos os testes — ver Verification.
6. [x] Critério: equivalência exata entre `avancar` e `rodar` — itens 3.
7. [x] Critério: avançar duas vezes no mesmo pregão não altera o estado — item 2 (estado JSON e hashes do diretório).
8. [x] Testes de unidade: serialização, idempotência — itens 1 e 2.
9. [x] Testes de integração: equivalência no brinquedo — item 3.
10. [x] Req: estado da Conta serializável (caixa, posições, estruturas, direitos, IR a pagar, prejuízos, Ordens
    pendentes, último pregão processado) em `<conta>/estado.json` + histórico em Parquet — `EstadoMotor`,
    `avanco.EstadoConta`, `ARQUIVOS_CONTA`.
11. [x] Req: `Motor.avancar(ordens_do_dia)` processa o próximo pregão não processado; idempotente — `Motor.avancar(t,
    ordens)`, `PregaoForaDeOrdem`, `OrdensDivergentes`.
12. [x] Req: duas fases públicas `processar_ate_fechamento(t)` / `receber_ordens(t, ordens)`; `avancar` é o atalho —
    `test_avancar_completa_o_pregao_parado_no_fechamento`, `test_retomar_parado_no_fechamento_recebe_as_ordens`; na
    Conta persistida: `avancar_conta(dir, None)` = só o fechamento (`test_conta_nova_e_recusas`).
13. [x] Req: `mercado backtest avancar --conta <dir> --ordens <jsonl>` — item 4.
14. [x] Req: recusa avançar se a base não tem o pregão seguinte ou não está apta —
    `test_pregao_que_a_base_ainda_nao_tem_e_recusado`, `test_base_nao_apta_recusa_o_avanco`, CLI saída 2; e na base
    real (não apta): `uv run mercado backtest avancar --conta <scratch>/conta-real --criar --pregao 2026-07-01` → saída 2,
    "Avanço recusado: base não apta desde a carga 20261011T012826Z".
15. [x] Nota herdada da Tarefa 3: o painel da Conta cobre `min(aberta_em)` e o último negócio das posições —
    `test_painel_da_conta_cobre_a_posicao_mais_antiga` (posição aberta há > 60 dias); `objetos_extras` no
    `painel_da_base` para as cadeias de opções das estruturas.
===================================

### Etapa 4b — Integridade e segurança
- [x] Dados só por `BaseEm(t)` → `painel_da_base` → `PainelPIT` (a Conta abre a base no pregão processado).
- [x] Nada com `liberado_em > t`: `BaseEm(t)` + guarda do painel; `painel.fim == t` conferido.
- [x] Paper trading fora do revisor (ADR 0014): a Conta não grava `revisor/` (testado); configuração congelada no estado.
- [x] Arquivos não confiáveis: `estado.json` lido por decodificador guiado pelos tipos (sem pickle; a classe só é
  escolhida entre os membros declarados da união; campos e tipos conferidos); Ordens pelo contrato pydantic.
- [x] Sem agentes, credenciais, corretora ou envio de ordens.
- [x] Nenhuma regra de mercado nova fora de `mercado.regras`.
- [x] Decimal exato no estado; sem relógio nos artefatos (`estado.json`, Parquets, `motor.log`).

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 9 implementada; suíte sem regressões (só as 5 falhas pré-existentes do Vault real).
Command: uv run pytest -q
Exit code: 1 (só as 5 falhas pré-existentes)
Output summary: 5 failed, 2529 passed, 36 deselected in 548.23s — falhas: test_vault_materializar_temporal::test_vault_real_materializa
e test_vault_nucleo_real::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]
(Vault real, `VazamentoNaCopia`, pré-existentes); os 2 de sanidade do baseline passam.
Verdict: PASS

Claim: testes do backtest (unidade + integração), inclusive os novos.
Command: uv run pytest -q tests/unit/backtest tests/integracao/backtest
Exit code: 0
Output summary: 694 passed in 160.29s (antes dos dois ajustes finais de CLI/docstring; depois deles:
`uv run pytest -q tests/integracao/backtest/test_backtest_avanco.py tests/integracao/backtest/test_backtest_persistencia.py
tests/unit/backtest/test_motor_avancar.py tests/unit/backtest/test_estado_motor.py` → 51 passed).
Verdict: PASS

Claim: lint, formatação e tipos.
Command: uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
Exit code: 0
Output summary: All checks passed!; 309 files already formatted; Success: no issues found in 127 source files
Verdict: PASS

---

## Correções da review thermo-nuclear (Tarefa 9.0) — 2026-10-11

Itens aplicados (todos; nenhum contradiz PRD/techspec/ADRs):

- **M1** (`[]` não idempotente): `estado.plano` trata Ordens sem data (lista vazia, sem `pregao`) como as do último
  fechamento — recebidas se ele espera as Ordens; conferidas pelo hash se completo (`nada` / `OrdensDivergentes`);
  numa Conta nova, recusa ("informe o pregão"). O pregão seguinte inteiro sem Ordens exige `pregao`/`--pregao`.
  Testes: `test_ordens_vazias_sem_pregao_sao_do_ultimo_fechamento` (duas chamadas `[]` num pregão completo → `nada`,
  hashes dos artefatos iguais; e no fechamento à espera), `test_plano*`.
- **M2** (máquina das fases duplicada): `EstadoMotor.fase` (`nova`/`no_fechamento`/`completa`, derivada dos dois
  marcos) e `plano(estado, ordens, pregao, seguinte) -> Plano(pregao, feito)` puro em `backtest/estado.py`, usado por
  `Motor.avancar` e `avanco.avancar_conta` via `Motor.executar(plano, ordens)`; as guardas de
  `processar_ate_fechamento`/`receber_ordens` ficam como invariantes; o resolvedor de `avanco.py` saiu.
- **M3** (estado em três modelos): o `Motor` guarda o `EstadoMotor` (mutável) direto e o divide com o
  `OrquestradorOpcoes` (propriedades `conta`, `cfg`, `saidas`, `marcacoes_por_modelo` sobre ele); o transitório do
  pregão vai para `motor._Pregao`; `estado()` = `deepcopy`, `retomar` = assume uma cópia. Guarda:
  `test_estado_do_motor_e_um_objeto_so` (atributos do motor, campos de `_Pregao` e do orquestrador declarados).
- **M4** (codec reflexivo): trocado por `pydantic.TypeAdapter` estrito (`CONFIG_ESTADO = strict + extra="forbid"`,
  via `__pydantic_config__` em `EstadoMotor`/`EstadoConta`, propagado aos aninhados); fila discriminada por um campo
  `tipo: Literal[...]` (kw_only, repr=False) em `Abertura`/`Fechamento`/`AberturaEstrutura`/`FechamentoEstrutura`;
  envelope `{versao, estado}` mantido; número com casas decimais recusado (`parse_float`); `ValidationError` →
  `EstadoInvalido`. `VERSAO_ESTADO` 1 → 2 (nenhuma Conta real gravada; uma v1 é recusada com saída 1, conferido).
  `conta.py` importa `Estrutura` em tempo de execução (sem ciclo) para o pydantic resolver a anotação.
- **m1**: `persistencia.gravacao_atomica(destino, copiar_atual=)` (`@contextmanager`), usado pela Conta e por
  `gravar_rodada` (que agora calcula o hash das Ordens e o nome da Rodada antes de gravar; temporário
  `.<destino>.gravando-*`).
- **m2**: custo O(tamanho da Conta) por pregão documentado no módulo `avanco` (particionar quebraria os bytes iguais
  aos da Rodada); `_anexar` não regrava Parquet sem linhas novas.
- **m3**: `fcntl.flock` exclusivo e não bloqueante em `.<conta>.lock` em `criar_conta`/`avancar_conta` →
  `ContaEmUso` (CLI saída 2). Teste `test_conta_em_uso_por_outro_avanco_e_recusada`.
- **m4**: `backtest avancar` recusa (saída 2) um JSONL com linhas inválidas, sem gravar nada (teste no `test_cli_avancar`).
- **m5**: `motor.py` 958 → 911 linhas.
- **m6**: calendário resolvido uma vez em `avancar_conta` (lido só quando o plano precisa do pregão seguinte);
  checagem redundante do CLI removida; `--criar` = `avancar_conta(..., criar=cfg)`: cria e processa o primeiro pregão
  numa gravação só (avanço recusado não deixa Conta; `test_criar_e_avancar_numa_gravacao`, CLI base não apta).
- **m7**: `de_json[T](tipo: type[T], texto) -> T` / `para_json[T]`, sem `assert isinstance`.

## Verification
VERIFICATION REPORT
-------------------
Claim: correções da review aplicadas; suíte sem regressões (só as 5 falhas pré-existentes do Vault real, já em
PENDENCIAS `[backtest #1]`: Lote `risco-001` em staging, decisão do usuário).
Command: uv run pytest -q
Exit code: 1 (só as 5 falhas pré-existentes)
Output summary: 5 failed, 2555 passed, 36 deselected in 548.45s — falhas: test_vault_materializar_temporal::test_vault_real_materializa
e test_vault_nucleo_real::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]
(`VazamentoNaCopia: 00-mapa.md/risco/mapa-risco.md: 'drawdown'`, as mesmas do relatório anterior).
Verdict: PASS

Claim: testes do backtest (unidade + integração), inclusive os novos (plano, objeto único do estado, `[]`
idempotente, criar+avançar atômico, trava, linhas inválidas) e a equivalência byte a byte com a Rodada.
Command: uv run pytest -q tests/unit/backtest/test_motor_avancar.py tests/unit/backtest/test_estado_motor.py tests/integracao/backtest/test_backtest_avanco.py (e dentro da suíte inteira)
Exit code: 0
Output summary: 30 + 18 + 13 passed; na suíte inteira, todos os de tests/unit/backtest e tests/integracao/backtest passam.
Verdict: PASS

Claim: CLI na base real (não apta) não deixa Conta criada; Conta no formato v1 é recusada.
Command: uv run mercado backtest avancar --conta <scratch>/conta-real2 --criar --pregao 2026-07-01; uv run mercado backtest avancar --conta <scratch>/conta-real
Exit code: 2; 1
Output summary: "Avanço recusado: base não apta desde a carga 20261011T012826Z" e nenhum `conta-real2/` (só a trava
`.conta-real2.lock`); "erro: estado na versão 1; esta é a 2".
Verdict: PASS

Claim: lint, formatação e tipos.
Command: uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
Exit code: 0
Output summary: All checks passed!; 309 files already formatted; Success: no issues found in 127 source files
Verdict: PASS

Ajuste final após a suíte (só `avanco.py`: `ler_conta` antes da trava, para não criar `.<conta>.lock` ao lado de um
diretório sem Conta; quebra de linha de docstring) e techspec (`executar(self, feito: Plano, ...)`):
Command: uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy && uv run pytest -q tests/unit/backtest/test_motor_avancar.py tests/unit/backtest/test_estado_motor.py tests/integracao/backtest/test_backtest_avanco.py tests/integracao/backtest/test_backtest_persistencia.py
Exit code: 0
Output summary: All checks passed!; 309 files already formatted; Success: no issues found in 127 source files; 77 passed (+ `test_backtest_avanco.py` 13 passed com a asserção nova de que nada fica ao lado de uma Conta inexistente).
Verdict: PASS

---

## Review thermo-nuclear, rodada 3 (2026-10-11)

Correções: (crítico) criar Conta em diretório não vazio é recusado (`ContaJaExiste`) sem apagar nada — `criar_conta`,
`avancar_conta(criar=)` e CLI `--criar`; `avancar_conta` só confere a existência fora da trava (`_tem_conta`),
recuperação + leitura só dentro; `OrquestradorOpcoes.saidas` removido (usa `estado.encerramentos_opcoes`);
`Motor.__init__` aceita `EstadoMotor` (entrada canônica) e `retomar` = `cls(painel, deepcopy(estado))`, sem
`__new__`/`_ligar`; memória da task reescrita para o desenho atual; techspec (assinatura do `Motor`).

## Verification
VERIFICATION REPORT
-------------------
Claim: correções aplicadas sem regressão no backtest; novos testes (diretório não vazio nos 3 caminhos, sem recuperar
troca fora da trava, estado como entrada canônica do Motor) passam.
Command: uv run pytest -q tests/unit/backtest/ tests/integracao/backtest
Exit code: 0
Output summary: 724 passed in 171.29s
Verdict: PASS

Claim: suíte inteira sem regressões causadas por esta tarefa.
Command: uv run pytest -q
Exit code: 1
Output summary: 6 failed, 2558 passed, 36 deselected in 557.36s. As 5 do Vault real são as pré-existentes
(`VazamentoNaCopia ... 'drawdown'`, PENDENCIAS `[backtest #1]`). A 6ª,
`test_vault_materializar_temporal.py::test_propriedade_copia_nao_menciona_nota_oculta`, é do Vault (sem relação com
o backtest; nenhum arquivo de `src/mercado/vault` ou da fixture mudou): o Hypothesis sorteou d=2026-09-30 e a nota
oculta `diario/2026-09-30.md` (fixture de 2026-10-09) tem o mesmo nome que a data gravada no `.origem.json` da cópia —
falso positivo da asserção; reproduzível isolado. Registrada em PENDENCIAS.
Verdict: PASS (nenhuma falha atribuível à Tarefa 9.0)

Claim: CLI real recusa `--criar` num diretório não vazio e não apaga nada.
Command: uv run mercado backtest avancar --conta <scratch>/naovazio --criar --pregao 2026-07-01 (com importante.txt e sub/x)
Exit code: 2
Output summary: "Avanço recusado: ... não está vazio: a Conta é criada num diretório vazio ou inexistente"; os dois arquivos continuam lá.
Verdict: PASS

Claim: lint, formatação e tipos.
Command: uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
Exit code: 0
Output summary: All checks passed!; 309 files already formatted; Success: no issues found in 127 source files
Verdict: PASS

## Review thermo-nuclear, rodada 4 (2026-10-11)

Correções: `Motor.__init__(painel, estado: EstadoMotor, *, ultimo_pregao_do_mes=None)` com `Motor.novo(painel, cfg,
conta=None, *, capital_inicial=None)` (sem despacho por `isinstance` no parâmetro `cfg`; chamadas migradas; techspec
atualizada); `ler_conta` só lê (sem `<conta>`, lê `.antigo-<conta>`, sem `rename`), recuperação só dentro da trava
(`_conta_nova`, `avancar_conta`); `persistencia.diretorio_afastado` + `persistencia.recuperar_troca` ao lado de
`trocar_diretorio` (a regra `.antigo-<nome>` num lugar só; `avanco._antigo`/`_recuperar_troca` removidos).

## Verification
VERIFICATION REPORT
-------------------
Claim: correções aplicadas sem regressão no backtest; novos testes (ler_conta com a trava tomada e `.antigo-*` no
lugar lê o estado e não restaura o diretório; troca interrompida desfeita no próximo avanço; `trocar_diretorio`
afasta para `diretorio_afastado` e `recuperar_troca` traz de volta) passam.
Command: uv run pytest -q tests/unit/backtest tests/integracao/backtest
Exit code: 0
Output summary: 726 passed in 171.36s
Verdict: PASS

Claim: suíte inteira sem regressões causadas por esta tarefa.
Command: uv run pytest -q
Exit code: 1
Output summary: 6 failed, 2560 passed, 36 deselected in 554.38s. As 6 falhas são as mesmas da rodada 3, todas no
Vault real (`tests/integracao/vault/test_vault_materializar_temporal.py::test_propriedade_copia_nao_menciona_nota_oculta`,
`::test_vault_real_materializa`, `test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15,
2015-06-15, 2020-06-15, 2026-10-11]`, `VazamentoNaCopia ... 'drawdown'`), já em PENDENCIAS (`[backtest #1]`,
`[backtest #9]`); nenhum arquivo de `src/mercado/vault` mudou nesta rodada.
Verdict: PASS (nenhuma falha atribuível à Tarefa 9.0)

Claim: lint, formatação e tipos.
Command: uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
Exit code: 0
Output summary: All checks passed!; 309 files already formatted; Success: no issues found in 127 source files
Verdict: PASS
