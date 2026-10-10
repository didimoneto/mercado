# Verification Report — Task 8

## Pre-Change Signal
- git diff --stat baseline: limpo (só a troca `status: pending` -> `in_progress` em `8_task.md`); `git status --short` = ` M tasks/prd-dados-b3/8_task.md`.
- Test baseline: `uv run pytest -q` = 1578 tests, 1578 passing, 0 failing (24 deselected: rede/llm/lento/nucleo).

## Etapa 0
- Nenhum conflito PRD x TechSpec x ADRs. Divergência só entre o texto da task (`Problema(severidade, fonte, tabela, descricao, contagem, exemplos)`) e o handoff da memória (reusar `mercado.problemas.Problema`): resolvida reusando a estrutura, com `onde = fonte/tabela`, exemplos no `trecho` e o campo novo opcional `contagem`.
- Dependências 4, 5, 6, 7: `completed`.

## Execution Checklist
- [x] 8.1 `Problema` (reusado + `contagem`) e registro de checks `checks.CHECKS` (`@_check(nome, *tabelas)`, nomes únicos, tabelas do registro) com testes
- [x] 8.2 cada check com fixture defeituosa que dispara e a mini-base limpa que não dispara (`tests/unit/qualidade/test_checks.py`, 35 testes; `test_base_limpa_nao_tem_nenhum_problema`)
- [x] 8.3 conferência Yahoo com mock (`tests/unit/fontes/test_yahoo_conferencia.py`) e `-m rede` real (`tests/rede/test_yahoo_rede.py`, 1 passed)
- [x] 8.4 relatório markdown com snapshot (`tests/fixtures/qualidade/relatorio_esperado.md`, revisado à mão) e teste de seções/contagens
- [x] 8.5 `estado.json` (`estado_da_qualidade`, `codigo_de_saida`) + `BaseEm` recusa (`BaseNaoApta`) depois de um crítico e volta a abrir após carga limpa
- [x] 8.6 CLI `mercado dados qualidade [--no-conferir-yahoo]`: 0 apta, 2 não apta, 1 erro (testes de integração)
- [x] 8.7 todos os testes
- [x] Critério: fixture com pregão faltando -> crítico, `apta=false`, `BaseEm` recusa (`test_pregao_faltando_deixa_nao_apta_e_base_em_recusa`)
- [x] Critério: fixture limpa -> `apta=true` (`test_base_limpa_fica_apta_e_base_em_abre`)
- [x] Critério: relatório com seções e contagens corretas (snapshot + `test_relatorio_tem_as_secoes_e_as_contagens`; real em `data/qualidade/20261010T193213Z.md`)
- [x] Testes de unidade: checks, relatório, estado, conferência, manifesto
- [x] Testes de integração: mini-base -> `mercado dados qualidade` -> estado e relatório; `BaseEm` respeitando o estado
- [x] Requirements: checks de cobertura por fonte/ano, pregões faltantes (245–252 e dias de semana), ativos sem preço, opções sem objeto, cotas CODBDI 14 `fundo` com volume alto, proventos (liberado > data-com, sem preço de referência, emissores sem proventos/deslistados), versões CVM recuperadas vs ausentes, revisado/aproximado, falhas de download do manifesto, schema por tabela (crítico só da tabela), divergência Yahoo; conferência 20×50, 0,5%, 98% em `config/dados.yaml` (rate limit = alerta); relatório com resumo, severidades, sha256 dos brutos, tamanho e tempos; `estado.json` (`apta`, `ultima_carga`, `ultimo_pregao`, `carga_id`); `carregar` segue casca da 9.0 (sai 1 = erro, coerente com a techspec) e o fim padrão (`executar_qualidade` + `gravar_qualidade` + `codigo_de_saida`) está pronto para ela.
- [x] Etapa 4b: leitura só por `BaseEm(último pregão)` (subconjunto do registro com schema válido); schema conferido por `pit.base_em.particoes_conferidas` (só metadados); manifesto por `raw.armazem.ler_manifesto` (só leitura); Yahoo nunca gravado em tabela; sem credenciais; sem ordens; regras de mercado usadas de `mercado.regras` (`TPMERC_LOTE`, `TIPOS_EM_DINHEIRO`, `Feriados`); relatório determinístico dado `agora`/`relogio`.

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 8.0 implementada; suíte completa sem regressão, testes novos passando, lint/format/tipos limpos, conferência Yahoo real e `mercado dados qualidade` real funcionando.
Command: `uv run pytest -q`
Exit code: 0
Output summary: `1635 passed, 25 deselected in 293.06s` (baseline 1578; +57 novos)
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: testes da tarefa (unidade + integração) passam.
Command: `uv run pytest -q tests/unit/qualidade tests/unit/fontes/test_yahoo_conferencia.py tests/integracao/test_qualidade_cli.py tests/unit/raw/test_armazem.py tests/unit/test_problemas.py tests/unit/test_config.py tests/unit/test_cli.py`
Exit code: 0
Output summary: `151 passed in 24.66s`
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: conferência com o Yahoo real.
Command: `uv run pytest -q -m rede tests/rede/test_yahoo_rede.py`
Exit code: 0
Output summary: `1 passed in 2.32s`
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: lint, formatação e tipos.
Command: `uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy`
Exit code: 0
Output summary: `All checks passed!`; `208 files already formatted`; `Success: no issues found in 78 source files`
Verdict: PASS

VERIFICATION REPORT
-------------------
Claim: qualidade sobre a base real (`data/`, COTAHIST 2010–2026).
Command: `uv run mercado dados qualidade`
Exit code: 2 (base não apta, esperado)
Output summary: carga `20261010T193213Z`, ~24 s (Yahoo ~17 s); 1 crítico `divergencia_yahoo` (59,0% dos 1.000 pontos até 0,5%: `data/` ainda não tem `proventos`, ex.: CPLE3 10:1 não ajustado), 18 alertas (13 tabelas vazias, 308 preços zerados, 7.363 opções sem objeto, 37 cotas CODBDI 14, 1 falha de download do diário 09/10), 1 informativo; `data/estado.json` com `apta: false`, `ultimo_pregao: 2026-10-08`; relatório em `data/qualidade/20261010T193213Z.md`.
Verdict: PASS (o comando faz o que deve; a base real não estar apta é o resultado correto e está em PENDENCIAS)

## Verification — correções da review thermo-nuclear (2026-10-10)
VERIFICATION REPORT
-------------------
Claim: todas as correções da review da 8.0 aplicadas (M1 CheckPorConsulta + tupla CHECKS; M2 adaptador Yahoo em fontes, comparação em qualidade/conferencia_yahoo.py, formatadores em qualidade/formato.py; m3 gravação atômica com estado por último; m4 plural; m5 ResultadoConferencia com cfg; m6 islice; m7 raw.armazem.por_fonte; m8 premissa de versoes_cvm documentada; m9 docstrings do sorteio; m10 subtarefa 9.7), sem regressão. Exceção justificada: o split opcional de checks.py em pacote não foi feito (a techspec nomeia `checks.py`).
Command: `uv run pytest -q`; `uv run ruff check src tests`; `uv run ruff format --check src tests`; `uv run mypy`; `uv run pytest -q -m rede tests/rede/test_yahoo_rede.py`; `uv run mercado dados qualidade` (base real)
Exit code: 0; 0; 0; 0; 0; 2 (base não apta: resultado esperado, PENDENCIAS #8)
Output summary: `1642 passed, 25 deselected in 292.46s` (antes 1635; +7 novos: falha real dentro de gravar_qualidade mantém o estado anterior sem .tmp, plural de críticos, islice preguiçoso, por_fonte, 3 de gravar_atomico; testes da conferência divididos entre tests/unit/fontes (adaptador) e tests/unit/qualidade/test_conferencia_yahoo.py); ruff/format/mypy limpos (80 arquivos); rede Yahoo 1 passed; relatório real `data/qualidade/20261010T195839Z.md` com os mesmos problemas e contagens da carga 20261010T193213Z (só ordem de exemplos empatados mudou -> desempate (ticker, t1) adicionado); snapshot do relatório inalterado.
Verdict: PASS

## Verification — segunda review thermo-nuclear (2026-10-10)
VERIFICATION REPORT
-------------------
Claim: as 5 correções da segunda review da 8.0 foram aplicadas: (1) `ResultadoConferencia.piores()` como único lugar da ordenação, usado por checks e relatorio; (2) as propriedades `tolerancia`/`fracao_minima` saíram (`cfg.*`); (3) `Contexto.manifesto: Sequence[LinhaManifesto] | ManifestoIndisponivel`, sem `motivo_sem_manifesto` e sem o fallback "?"; (4) `gravar_atomico` com temporário `<nome>.<pid>.tmp` e a cópia de `vault/estado_lote.py` trocada por ele; (5) conferência sem uma das tabelas que lê (`conferencia_yahoo.TABELAS`) vira alerta `conferencia_yahoo_indisponivel` com a causa. Foi usada a alternativa "registrar o motivo" da review, e não a de declarar as tabelas no check: `rodar_checks` também pula checks de tabela SEM LINHAS, e com isso a base real (proventos vazio) saiu "apta" com a conferência reprovada.
Command: `uv run pytest -q`; `uv run ruff check src tests`; `uv run ruff format --check src tests`; `uv run mypy`; `uv run mercado dados qualidade` (base real)
Exit code: 0; 0; 0; 0; 2 (base não apta: resultado esperado, PENDENCIAS #8)
Output summary: `1646 passed, 25 deselected in 297.07s` (antes 1642; +4 testes novos: ordenação de `piores()`, pid no temporário, conferência sem proventos (schema quebrado) diz a causa, conferência com proventos vazio continua reprovando). ruff, format e mypy sem problemas (80 arquivos). Relatório real `data/qualidade/20261010T203135Z.md` com 1 crítico `divergencia_yahoo` (59,0%) e 18 alertas, como na carga 20261010T195839Z; `data/estado.json` com `apta: false`. Uma rodada intermediária (20261010T203015Z), feita com a variante descartada, saiu "apta" por engano; o relatório e o CSV dela foram apagados e o estado foi regravado pela rodada seguinte.
Verdict: PASS

## Verification — terceira review thermo-nuclear (2026-10-10)
VERIFICATION REPORT
-------------------
Claim: as 8 correções da terceira review da 8.0 foram aplicadas. (1) MAJOR: `emissores_sem_proventos` tira o emissor de `regras.classes.PADRAO_EMISSOR_DO_TICKER`, agora público e o mesmo regex de `expr_emissor_do_ticker`. O regex vai como parâmetro `$padrao` para `regexp_extract`/`regexp_matches`, e `left(ticker, 4)` saiu. Um teste novo cobre o ticker fora do padrão (XPTO3B) e falha com a regra antiga (mutação conferida). (2) `versoes_cvm` compara com `fontes.cvm_versoes.FONTE`. (3) `executar_qualidade` usa `_manifesto(cfg, manifesto)` e `_conferencia(base, cfg, obter_yahoo, expostas, tempos, relogio)`, que retorna None logo no início. (4) O comentário de `ResultadoConferencia.erro` agora cobre os dois casos: Yahoo indisponível e tabelas fora da base. (5) `vigentes` passou a se chamar `linhas`. `brutos_vigentes` é calculado uma vez só e vai para `downloads_por_fonte(manifesto, brutos, raw_dir)` e para `brutos=`; `brutos_ausentes` recebe os vigentes. (6) `carregar_feriados` converte `yaml.YAMLError` em ValueError e tem teste. (7) `vault/materializar._reaproveitar` usa `arquivos.gravar_atomico`. (8) Em `8_task.md`, as subtarefas e os testes estão marcados, com 8.6 indicando que `carregar`/`atualizar` ficaram para a 9.7.
Command: `uv run pytest -q`; `uv run ruff check src tests`; `uv run ruff format --check src tests`; `uv run mypy`; `uv run mercado dados qualidade` (base real)
Exit code: 0; 0; 0; 0; 2 (base não apta: resultado esperado, PENDENCIAS #8)
Output summary: `1648 passed, 25 deselected in 296.17s`. Antes eram 1646; os 2 testes novos são o ticker fora do lote padrão e o YAML inválido. ruff, format e mypy sem problemas (80 arquivos). O relatório real `data/qualidade/20261010T205323Z.md` tem 1 crítico `divergencia_yahoo` (59,0%, 410 pontos), 18 alertas e 0 informativos, as mesmas contagens da carga 20261010T203135Z. Só mudou a ordem de dois exemplos que aparecem empatados em 900,00% (os valores do Yahoo variam entre buscas). `data/estado.json` com `apta: false`.
Verdict: PASS
