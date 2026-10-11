# Verification Report — Task 7

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. Dependência 6.0 `completed`. Observação reconciliada: a techspec diz "estratégias → Ordens
JSONL"; as estratégias decidem pregão a pregão (precisam da Conta e da visão de t) e as Ordens decididas são gravadas
como o `ordens.jsonl` da Rodada, que rodado com `rodar` reproduz a Rodada byte a byte (teste
`test_estrategia_reproduz_byte_a_byte_pelo_ordens_jsonl`). ADR 0001 (motor lê Ordens) e ADR 0007/0010 (dados só via
`BaseEm`/`PainelPIT`) mantidos.

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (HEAD 068a71f, tarefa 6.0).
- Test baseline (`uv run pytest -q`): 2372 testes, 2367 passed, 5 failed (Vault real: `VazamentoNaCopia` 'drawdown', pré-existentes, já em PENDENCIAS).

## Execution Checklist
- [x] 7.1 Estratégias com testes no brinquedo (`tests/unit/backtest/test_estrategias.py`, 14 testes)
- [x] 7.2 Comando `referencia` (`mercado backtest referencia <estrategia> --split S [--sementes N]`)
- [x] 7.3 Comando `sanidade` com testes no brinquedo (`test_sanidade.py`, `test_backtest_referencia.py`)
- [x] 7.4 Sanidade na base real executada (exploratória, base não apta; `-m lento` em `tests/sanidade/backtest/`, pula com base não apta) e registrada em `memory/MEMORY.md`
- [x] 7.5 Todos os testes rodados
- [x] Tolerâncias atendidas na base real (exploratória) / desvios explicados (venda coberta no Treino: não aplicável)
- [x] Estratégia aleatória sem lucro sistemático (t = −1,70 Treino; −2,02 Validação)
- [x] Testes de unidade: geração de Ordens de cada estratégia
- [x] Testes de integração: `sanidade` no brinquedo; execução real registrada
- [x] `backtest/estrategias/`: bh_bova11, cdi, momentum (N em config), venda_coberta, aleatoria (sementes)
- [x] Estratégias leem dados só via PainelPIT no pregão em que decidem
- [x] buy & hold ≤ 0,5 p.p./ano; 100% CDI ≤ 0,01%; aleatória ± 2σ; venda coberta coerente; ≤ 5 min/Rodada; custos +50%
- [x] Resultado da sanidade gravado (`runs/backtest/sanidade/<chave>.json`) e usado para marcar Rodadas `suspeita`

## Etapa 4b
- [x] Estratégias: só `VisaoPregao` do PainelPIT próprio (mesma `BaseEm(fim)`); referências da sanidade lidas pela `BaseEm` (porta do ADR 0007).
- [x] Nada com `liberado_em > t` chega às estratégias (guarda do painel; leituras novas `series_negociadas` passam por `_barra`/`_linha_opcao`).
- [x] Teste/revisor: sanidade só em Treino e Validação (config recusa `teste`).
- [x] Sem rede, sem LLM, sem corretora; sem credenciais.
- [x] Custos só em `regras.custos` (multiplicador por ContextVar acionado pela config do motor).
- [x] Determinístico: aleatória com semente; Rodadas byte a byte (replay testado); tempos só no terminal/resultado da sanidade.

## Sanidade na base real (exploratória, `--permitir-nao-apta`, carga 20261011T012826Z, chave 20261011T012826Z-068a71f9f253-4d066e5563bc)
| Checagem | Treino | Validação |
|---|---|---|
| bh_bova11 (p.p./ano, ≤ 0,5) | 0,064 (8,83% x 8,90% a.a.) | 0,462 (−2,05% x −2,52% a.a.) |
| cdi (%, ≤ 0,01) | 0,0000 | 0,0000 |
| aleatoria (|média − (b−k)| ≤ 2σ) | 11,2% ≤ 50,5% | 2,5% ≤ 14,4% |
| aleatoria_sem_lucro (t ≤ 2) | −1,70 | −2,02 |
| venda_coberta | não aplicável (BOVA11 sem opções no Universo até 2020-04) | 31 vencimentos coerentes (13 exercícios, 18 pós) |
| desempenho (≤ 300 s) | 11,7 s | 9,1 s |
| sensibilidade custos +50% | bh 94,14% → 94,10% | bh −5,95% → −5,97% |
Veredito: aprovada (60 Rodadas, 514 s). Não oficial: base não apta (pendência).

## Verification
VERIFICATION REPORT
-------------------
Claim: Estratégias de referência, `referencia`, `sanidade` e a marca `suspeita` implementadas e testadas, sem regressão.
Command: uv run pytest -q (+ uv run ruff check src tests, uv run mypy src)
Exit code: 1 (só as 5 falhas pré-existentes do Vault real); ruff 0; mypy 0
Output summary: 5 failed, 2430 passed, 36 deselected in 593.91s — as mesmas 5 falhas do baseline (vault real), 63 testes novos passando; `-m lento tests/sanidade`: 1 skipped (base não apta)
Verdict: PASS

---

# Verification Report — Task 7 (correções da review thermo-nuclear, 2026-10-11)

## Itens aplicados (13 de 13)
- [major] venda coberta: `regras.opcoes.eh_vencimento_mensal(vencimento, cal)` (= `vencimento_padrao` do mês, com
  feriado e `_VENCIMENTOS_EXCEPCIONAIS`), testado em `tests/unit/regras/test_regras_opcoes.py`; a estratégia usa
  `visao.calendario`; `_mensal`/`_FOLGA_MENSAL`/`LOTE_OPCOES` removidos.
- [major] `RodadaGravada.chave` (`ChaveSanidade`) e `.base_apta`, preenchidos em `_rodar_e_gravar`;
  `_chave_das_rodadas` sem I/O nem busca em texto.
- `sanidade.texto_suspeita(base_apta, carga_id, sanidade)` puro, usado por `suspeita_da_rodada` e `marcar_rodadas`;
  gravações por `mercado.arquivos.gravar_atomico` (temporário + `os.replace`) em `gravar_sanidade` e `marcar_rodadas`.
- `rodar_sanidade` dividido em `_rodadas_do_split` (`_RodadasDoSplit`) e `_checagens_do_split`; closure com parâmetros
  explícitos (sem `type: ignore`); `r.semente or 0` → `_semente(r)` que falha alto.
- CLI `referencia`: `ValueError`/`OSError` só na carga da configuração; `SementesInvalidas(ValueError)` e
  `EstrategiaDesconhecida` = recusa (2); outros `ValueError` = erro (1, teste novo). Nome validado só em
  `estrategias.nome_estrategia` (usado por `criar_estrategia` e `rodar_referencia`).
- Custos: ContextVar removido; `regras.custos.TabelaCustos` (vigências + fator, `escalada`), `custos_vigentes()`,
  `CfgBacktest.custos()`; a tabela é passada explicitamente por `execucao`, `execucao_opcoes`, `exercicio`
  (`vencer(..., custos)`) e `motor_opcoes`; fábrica com `tipo_custo` e sem tabela levanta `ValueError`.
- `VisaoPregao.calendario` agora usado (venda coberta). `VencimentoConferido.esperado` usa `LIMIAR_EXERCICIO`.
- Estratégias: `criar_estrategia` sem fallback de semente; `lote_opcoes` obrigatório; `config` resolvido num
  `field_validator` com o contexto da carga (sem `_SECOES_COM_CONFIG`); `Cdi()` sem `cfg`.
- `_simular`: painel da estratégia e `decisor` num único `if estrategia is not None:`.
- Momentum: último fechamento até o início da janela só vale até `FOLGA_INICIO_PREGOES` (5) pregões antes (teste).
- Canário PIT: linha de opção liberada em t+1 não aparece em `series_negociadas(t)`.
- Techspec e docstring de `rodada`: reprodução byte a byte vale com o mesmo estado da sanidade.

## Itens não aplicados
Nenhum.

## Verification
VERIFICATION REPORT
-------------------
Claim: As 13 correções da review da Tarefa 7 foram aplicadas, sem regressão.
Command: uv run pytest -q (+ uv run ruff check src tests, uv run ruff format --check src tests, uv run mypy;
`uv run pytest -q -m lento tests/sanidade/backtest`; smoke real `mercado backtest referencia venda_coberta --split
validacao --permitir-nao-apta --runs <scratch>`)
Exit code: pytest 1 (só as 5 falhas pré-existentes do Vault real: `VazamentoNaCopia` 'drawdown' do Lote em staging
`knowledge/_lotes/risco-001`, já em PENDENCIAS [backtest #1]); ruff 0; format 0; mypy 0 (120 arquivos)
Output summary: 5 failed, 2447 passed, 36 deselected in 590.62s; os testes de backtest/regras passam todos (novos:
`eh_vencimento_mensal` ×9, `texto_suspeita`, gravação sem temporários, CLI erro interno = 1, CLI sementes 0 = 2,
folga do momentum, canário de `series_negociadas`, exercício pela tabela escalada, fábrica sem tabela = erro).
`-m lento`: 1 skipped (base não apta). Smoke real: venda coberta na Validação em 8,2 s, 33 vencimentos escolhidos,
todos mensais (inclusive 2021-02-22, exceção de carnaval, e 2022-04-14, feriado).
Verdict: PASS

# Verification Report — Task 7 (correções da review thermo-nuclear, rodada 2, 2026-10-11)

## Itens aplicados (8 de 8)
- [major M1] `regras.custos.Cobranca(tipo, tabela)` (frozen, `.custo(t, bruto)`; `TabelaCustos.cobranca(tipo)`): um
  único `cobranca: Cobranca | None` (None = sem custo) em `comprar_posicao`, `vender_posicao`, `execucao_de_perna`,
  `_PernaNoLeilao.executar`, `_fluxo`, `exercicio._encerrar_perna` e `_liquidar_pernas`. `execucao._taxa` e a guarda
  de `execucao_de_perna` removidas. `custo(data, tipo, valor, *, tabela: TabelaCustos)` com tabela obrigatória, sem
  `isinstance` nem fallback; testes de `regras` usam `TabelaCustos(tabela_teste)` e os demais `custos_vigentes()`.
  O nome do método ficou `Cobranca.custo` (a review sugeria `.taxa`; `taxa` já é a fração em `TabelaCustos.taxa`).
  Desvio documental: `1_task.md`/`1_task_verification.md` citam `custo(data, tipo, valor_financeiro)`; a assinatura
  agora exige `tabela=` (doc de task, não PRD/techspec/ADR).
  O teste `test_custo_sem_a_tabela_da_rodada_e_erro` (da guarda removida) foi trocado por `test_custo_sem_tabela_e_erro`
  (`TypeError`) e `test_perna_sem_cobranca_ou_sem_financeiro_nao_tem_custo`.
- [minor 1] `memory/MEMORY.md`: handoff de custos reescrito (tabela `cfg.custos()` explícita em toda fábrica; o
  `avancar` passa a mesma tabela, sem estado ambiente).
- [minor 2] `PENDENCIAS.md` (venda coberta): vencimento mensal = `regras.opcoes.eh_vencimento_mensal`; em
  `memory/task_7.md` as linhas antigas (± 4 dias, ContextVar, handoff da Tarefa 9) marcadas como substituídas.
- [minor 3] Docstring de `Estrategia.nome` aponta `NomeEstrategia`/`criar_estrategia`.
- [minor 4/5] `referencia`: `_Contexto` + `_rodar(contexto, nome, split, *, sementes, multiplicador_custos)` de módulo
  (sem closure, default-arg nem Protocol `_Rodar`); `_RodadasDoSplit(cdi, vigentes: _Conjunto, sensivel: _Conjunto)`
  com `_Conjunto(bh, vc, aleatorias)`; pareamento por semente via dicionário. Mudança visível: o CDI roda primeiro em
  cada Split, e `ResultadoSanidade.rodadas`/o progresso seguem a ordem cdi, bh, vc, aleatórias, sensíveis.
- [minor 6] `ChaveSanidade.do_config` via modelo pydantic `_ChaveNoConfig` (`base.carga_id`, `codigo.commit`,
  `codigo.diff_sha256`, obrigatórios `str | None`) com `model_validate` (opção oferecida pela review; em `sanidade.py`).
  Trade-off mantido de propósito (falhar alto): um `config.json` sem as chaves da procedência em `runs/backtest/*/`
  agora faz `marcar_rodadas` levantar `ValidationError` em vez de ignorá-lo; todas as Rodadas atuais têm as chaves
  (conferido). Teste novo: `test_chave_do_config_sem_a_procedencia_e_erro`.
- [minor 7] `criar_estrategia(nome: NomeEstrategia, ...)`: um `match` com os cinco casos (semente no
  `case "aleatoria"` e no `case _ if semente is not None`; `assert_never`), sem dict de lambdas nem revalidação; o
  teste de nome desconhecido passou para `nome_estrategia`.
- [minor 8] `RodadaGravada.ordens` obrigatório.

## Itens não aplicados
Nenhum.

## Verification
VERIFICATION REPORT
-------------------
Claim: As 8 correções da rodada 2 da review da Tarefa 7 foram aplicadas, sem regressão.
Command: uv run pytest -q (+ uv run ruff check src tests, uv run ruff format --check src tests, uv run mypy src)
Exit code: pytest 1 (só as 5 falhas pré-existentes do Vault real, idênticas ao baseline: `VazamentoNaCopia`
'drawdown' em `test_vault_materializar_temporal.py::test_vault_real_materializa` e
`test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[2012-06-15|2015-06-15|2020-06-15|2026-10-11]`,
já em PENDENCIAS); ruff 0; format 0; mypy 0 (120 arquivos)
Output summary: 5 failed, 2449 passed, 36 deselected in 601.28s (baseline 2447 passed: +3 testes novos, −1 removido);
0 regressões; todos os testes de backtest/regras passam.
Verdict: PASS

---

# Rodada 3: correções da review (thermo-nuclear) da Tarefa 7.0

## Itens aplicados
- [minor 1] `persistencia.diretorios_de_rodadas(runs, *, ignorar=())`: o helper único com os diretórios de Rodada
  (só os que têm `config.json`, em ordem de nome), sem os nomes iniciados por "." (sobras `.gravando-*`/`.antigo-*`
  de `gravar_rodada`/`_trocar`) nem os de `ignorar`. `sanidade.marcar_rodadas` o usa com `ignorar=(DIR_SANIDADE,)` em
  vez de `runs.glob("*/config.json")`. Uso previsto também na Tarefa 8. Testes novos:
  `test_marcar_rodadas_ignora_sobras_de_gravacao_e_o_diretorio_da_sanidade` (`.gravando-x`, `.antigo-*` e
  `sanidade/` com `config.json` truncado) e `tests/unit/backtest/test_persistencia_diretorios.py`.
- [minor 2] `exercicio.vencer(estrutura, visao, conta, cfg: CfgBacktest)`: chama `cfg.custos()`, como
  `exercer_antecipado` e as execuções. `motor_opcoes` passa `self.cfg`. Nos testes, a tabela "cara" agora vem de uma
  configuração com `execucao.multiplicador_custos = 1.5` (`test_exercicio_cobra_pela_tabela_de_custos_da_configuracao`).
- [minor 3] `CfgSanidade` ganhou um `model_validator`: `sementes_sensibilidade <= sementes`. Em
  `referencia._checagens_do_split` o pareamento virou `zip(vigentes.aleatorias, sensivel.aleatorias, strict=False)`.
  As sementes da sensibilidade são um prefixo das vigentes (mesma semente inicial). Saíram o dicionário e o filtro
  que descartavam sementes em silêncio. Teste novo:
  `test_sanidade_recusa_mais_sementes_na_sensibilidade_que_nas_vigentes`.
- [minor 4] `rodar_referencia(nome: NomeEstrategia, ...)` não revalida o nome. A CLI (`backtest referencia`) valida na
  borda com `nome_estrategia(estrategia)`, dentro do mesmo `try`: `EstrategiaDesconhecida` continua saindo com 2.
  `RodadaReferencia.multiplicador_custos` foi mantido porque a linha de progresso da sanidade precisa dele para
  distinguir as Rodadas da sensibilidade. A docstring registra isso.
- [minor 5] As docstrings de `gravar_sanidade` e `rodar_sanidade` passaram a dizer
  `<runs>/sanidade/<chave>.json (padrão runs/backtest/sanidade/)`.

## Itens não aplicados
Nenhum.

## Verification
VERIFICATION REPORT
-------------------
Claim: As 5 correções da rodada 3 da review da Tarefa 7 foram aplicadas, sem regressão.
Command: uv run pytest -q (+ uv run ruff check src tests, uv run ruff format --check src tests, uv run mypy src)
Exit code: pytest 1. As únicas falhas são as 5 pré-existentes do Vault real, iguais ao baseline e já registradas em
PENDENCIAS: `VazamentoNaCopia` em `test_vault_materializar_temporal.py::test_vault_real_materializa` e
`test_vault_nucleo_real.py::test_vault_real_em_cada_data_sem_caso_futuro[4 datas]`. ruff 0; format 0; mypy 0
(120 arquivos).
Output summary: 5 failed, 2452 passed, 36 deselected em 601.96s. O baseline era 2449 passed; entraram +3 testes novos.
0 regressões; todos os testes de backtest/regras passam.
Verdict: PASS
