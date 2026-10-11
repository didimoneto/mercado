# Verification Report — Task 9

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. Dependência 8.0 `completed`. Ponto interpretado (não é conflito, registrado em PENDENCIAS #9):
"pregão D ainda não publicado" com código 0 — a mensagem sai no fim e o código é o do estado (0 se apta).

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (último commit `1a2f35e` tarefa 8.0); `git status --short` vazio.
- Test baseline: `uv run pytest -q` → 1648 passed, 25 deselected, 0 failing (296 s).

## Execution Checklist
Subtarefas
- [x] 9.1 Orquestrador de `carregar`/`atualizar` com testes (fonte que falha não bloqueia as outras) — `src/mercado/orquestrador.py`, `tests/unit/test_orquestrador.py`, `tests/integracao/test_atualizar.py::test_fonte_que_levanta_nao_bloqueia_as_outras_e_deixa_nao_apta`
- [x] 9.2 Idempotência e retomada com testes (hash dos Parquets, interrupção simulada) — `test_atualizar_duas_vezes_no_mesmo_dia_nao_muda_a_base_nem_baixa_de_novo`, `test_carga_interrompida_e_retomada_da_os_mesmos_parquets_sem_baixar_de_novo`
- [x] 9.3 Caso "pregão ainda não publicado" com teste — `test_pregao_do_dia_ainda_nao_publicado_avisa_e_nao_muda_o_codigo`, `test_pregao_esperado_e_o_ultimo_pregao_ate_hoje_pelo_calendario`
- [x] 9.4 Testes `-m rede` dos pontos a validar — `tests/rede/test_pontos_a_validar_rede.py` (10 testes)
- [ ] 9.5 (desmarcada: base segue NÃO apta, Yahoo 91,9% < 98%; ver o VERIFICATION REPORT da review e PENDENCIAS [prd-dados-b3 #9]; `9_task.md` está `status: blocked`) Carga real completa executada e relatório revisado — cargas `20261010T212447Z` (todas as etapas; a de demonstrações foi encerrada por timeouts do ENET) e `20261011T001229Z` (`--fontes cvm_demonstracoes`); relatório `data/qualidade/20261011T004214Z.md`. Único crítico: divergência Yahoo 90,0%. Diagnóstico feito (eventos em ações ausentes na B3, evento falso ITUB 2011, consulta de dinheiro por nome com "/"); a correção depende de decisão do usuário (fonte complementar / regra de correção / tolerância) → PENDENCIAS #9
- [x] 9.6 Rodar todos os testes (offline e `-m rede`) — offline 1680 passed; `-m rede` 19 passed, 1 failed (Yahoo, pendência)
- [x] 9.7 Fim de `carregar`/`atualizar` igual a `mercado dados qualidade` (0/2/1) com teste de integração dos três códigos — `fechar_com_qualidade`; `test_sem_critico_sai_com_0...`, `test_problema_critico_da_carga_sai_com_2...`, `test_erro_ao_gravar_a_qualidade_sai_com_1_sem_estado_novo`
- [x] Follow-up m8 (review 4.0): filtro do manifesto no DuckDB (`Armazem.ultimos_ok`, QUALIFY) + índice `downloads_caminho`; medido com manifesto sintético de 1 ano (610 mil linhas): `_copias_que_valem("empresas")` 7,7 s → 0,26 s; 1.672 `tem_ok` 15,2 s → 1,1 s. `atualizar` real com o dia já baixado: ~4 min.

Critérios de Sucesso
- [ ] (não atingido: `apta=false`; ver o VERIFICATION REPORT da review e PENDENCIAS [prd-dados-b3 #9]) Base real de 2010 até o último pregão publicado (2010-01-04 a 2026-10-09), todas as tabelas carregadas. `estado.json` com `apta=true` **não** atingido: `apta=false` por um único crítico de dados de fonte (divergência Yahoo 91,9% < 98% na carga `20261011T011922Z`, depois da correção dos proventos; antes 90,0%), registrado como decisão do usuário (PENDENCIAS #9). Entregável de código/testes pronto.
- [x] Pontos a validar do PRD: 7 de 8 passam na base real (pregões sem buracos, consulta em D sem dado posterior, Universo de 2015 com deslistado, Bradesco v1/v2, cadeia PETR4 com IV/gregas, payoff no vencimento, `atualizar` 2× sem mudar a base, relatório com cobertura/buracos/divergências/revisados); a divergência frente ao Yahoo **não** passa (pendência).
- [x] Duas execuções seguidas de `atualizar` não mudam a base: 240 Parquets com sha256 idênticos (carregar → atualizar → atualizar).

Testes da Tarefa
- [x] Unidade: orquestrador (`tests/unit/test_orquestrador.py`, 14), pregão não publicado, gregas incrementais (`test_gregas_pipeline.py`, +2), `ultimos_ok`/índice (`test_armazem.py`, +2), config (+1), CLI (`test_cli.py` atualizado)
- [x] Integração: idempotência e retomada com fontes reais servidas por HTTP falso + derivados reais (`tests/integracao/test_atualizar.py`, 13); suíte `-m rede` contra as fontes reais e a base real

Requirements
- [x] `carregar` e `atualizar` orquestram todas as fontes (`pendentes → baixar → normalizar`, derivados, qualidade); fonte secundária com falha não interrompe as outras
- [x] `atualizar`: COTAHIST do dia não publicado → mensagem "pregão D ainda não publicado" sem mudar o código (0 com base apta); relê janelas recentes (cópias datadas, BCB 60 dias); coleta a ETTJ do dia (etapa macro roda sempre)
- [x] Idempotência: `atualizar` 2× → Parquets idênticos (teste com fixtures e verificação na base real)
- [x] Carga retomável após interrupção sem baixar de novo o que já estava ok (teste + carga real encerrada e retomada: os ZIPs da CVM e os 13 documentos do ENET já baixados não foram pedidos de novo: 0 ZIPs baixados na retomada)
- [x] Progresso visível por fonte (`[i/N] etapa: começando` / resumo com tempo, no stderr e no log)
- [x] Testes `-m rede` dos pontos a validar (6 itens) escritos e executados: 5 passam, divergência Yahoo falha (pendência)
- [x] `memory/MEMORY.md` com tempo da carga, tamanho da base, problemas encontrados; tolerâncias não foram alteradas (decisão do usuário; valor medido registrado)

## Etapa 4b — Integridade e Segurança
- [x] Leitura de dados por `BaseEm` (`cnpjs_do_universo`, testes de rede); o orquestrador só chama as funções `carregar_*` das fontes. `atualizar_gregas` relê só a própria partição de `opcoes_gregas` para juntar (escritor, como `cotahist._ler_lote_padrao`).
- [x] Nada com `liberado_em > D` chega a consumidores (teste de rede em 4 datas sobre todas as tabelas da base real + suíte anti-lookahead offline).
- [x] Sem revisor/Teste/trades neste PRD; sem agentes; sem corretora/ordens.
- [x] Arquivos baixados continuam pelo `Armazem` (extração segura, defusedxml); nada executado de fora.
- [x] Nenhuma credencial; configs versionados sem segredos.
- [x] Regras de mercado continuam em `mercado.regras` + `config/`; `pregao_esperado` usa o `Calendario`.
- [x] Resultados determinísticos: `carga_id` das linhas = carga que baixou o bruto; hashes idênticos entre execuções.

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 9.0 implementada (orquestração de carregar/atualizar com qualidade e códigos 0/2/1, idempotência, retomada, pregão não publicado, gregas incrementais, m8), sem regressão; carga real completa executada em `data/`; pontos a validar testados contra a base real.
Command: `uv run pytest -q -p no:cacheprovider`
Exit code: 0
Output summary: `1680 passed, 35 deselected in 380.68s` (baseline 1648; +32 testes novos/alterados); `uv run ruff check src tests` → All checks passed; `uv run mypy` → Success: no issues found in 81 source files.
Verdict: PASS

Command: `uv run pytest -q -p no:cacheprovider -m rede`
Exit code: 1
Output summary: `1 failed, 19 passed, 1695 deselected in 161.42s` — falha só `test_divergencia_do_ajustado_frente_ao_yahoo_dentro_da_tolerancia` (90,0% < 98%: lacunas da fonte B3, decisão do usuário em PENDENCIAS #9). Bradesco v1/v2, pregões sem buracos, consulta em D, payoff, cadeia PETR4 e Universo 2015 passam.
Verdict: PASS para o entregável de código/testes; ponto a validar "divergência frente ao Yahoo" pendente de decisão do usuário.

Command: idempotência na base real — `scratchpad/hash_parquet.sh` antes/depois de `MERCADO_CONFIG=<dados.yaml com cvm.versoes_por_carga: 0> uv run mercado dados atualizar` (2×)
Exit code: 2 e 2 (base não apta pela divergência Yahoo)
Output summary: 240 Parquets; `diff hash_0 hash_1` vazio e `diff hash_1 hash_2` vazio ("IDENTICOS"); cada `atualizar` ~4 min. (Com `versoes_por_carga > 0` cada carga acrescenta versões da fila do ENET e `demonstracoes` muda de propósito.)
Verdict: PASS

---

VERIFICATION REPORT
-------------------
Escopo: correções da review thermo-nuclear da Tarefa 9.0 (10 itens), 10/10/2026.
Claim: todos os 10 itens aplicados, nenhum recusado. O código e os testes da 9.0 estão completos; o critério de sucesso
"Base real apta" **não** foi atingido, e a tarefa passou para `status: blocked`.

Command: `uv run pytest -q` (suíte inteira, sem `-m rede`/`-m llm`)
Executed: sim, depois da última alteração
Exit code: 0
Output summary: 1698 passed, 35 deselected em 692 s (rodada final, depois do ajuste de `desde_da_base` para 1º/jan; antes da review: 1687)

Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy src`
Executed: sim
Exit code: 0 / 0 / 0
Output summary: All checks passed; 217 files already formatted; mypy sem problemas em 82 arquivos

Command: `uv run mercado dados carregar --fontes b3_proventos` (base real, carga `20261011T011922Z`)
Executed: sim
Exit code: 2 (base não apta)
Output summary: 17 baixados, 0 falhas, 18.273 linhas de 836 emissores. ABEV 41, KLBN 198, OFSA 24, CURY 20, LIGT 21, EPAR 6,
MEAL 3 linhas (antes: 0). `provento_corrigido`: ITUB3/ITUB4 grupamento 31/10/2011 ignorados. Conferência Yahoo
90,0% → 91,9% (mínimo 98%): único crítico. A primeira tentativa (consulta "S.A." com o slug antigo) foi recusada pelo
armazém por reaproveitar o caminho com outra URL. Isso foi corrigido com "SA" no slug (log `data/logs/carga_task9_review_proventos_falha_caminho.out`).

Command: `uv run pytest -q -m rede tests/rede -k yahoo`
Executed: sim (depois da recarga)
Exit code: 1
Output summary: 1 passed, 1 failed. `test_divergencia_do_ajustado_frente_ao_yahoo_dentro_da_tolerancia` continua falhando
(91,9%). O que sobra são eventos em ações que a B3 não traz: PRIO3 2019, SBSP3 2013, WEGE3 2013/2015, UGPA3 2021.

Command: `uv run mercado dados carregar --fontes gregas` (recalcula as gregas com os proventos novos)
Executed: iniciado em background (`data/logs/carga_task9_review_gregas.out`, ~76 min); o fim fica como pendência

Itens da review:
1. major proventos: corrigido (`nome_para_consulta` + teste com as respostas reais "AMBEV S/A"/"AMBEV SA"). Lista
   versionada de correções criada (`config/regras/correcoes_proventos.yaml`, `mercado.regras.correcoes`) com o ITUB 2011.
   b3_proventos recarregado e qualidade rodada de novo. PENDENCIAS e MEMORY atualizados. Status da tarefa → `blocked`.
2. major gregas: `_gravar_gregas` sobre `gravar_por_ano` + `ResumoGregas.somar`. Saíram o `or inicio` e o `type: ignore`.
3. major CLI: `orquestrador.executar_carga` → `FimDaCarga`. O caso 9.3 agora tem teste unitário do orquestrador
   (`test_executar_carga_fecha_com_a_qualidade_e_acusa_o_pregao_nao_publicado`, `test_pregao_nao_publicado_*`).
4. `ResultadoEtapa.desfecho: Relato | Falha`.
5. `Contexto` virou `@dataclass` com `_calendario_ou_none()`.
6. `Callable[[Contexto], Relato]` e `CHECK_VERSAO_CVM_ILEGIVEL`.
7. `TRECHO_MAXIMO`/`RESUMO_MAXIMO` (orquestrador e CLI).
8. `carregar --desde` usa `orquestrador.INICIO`; `atualizar` usa `desde_da_base`, que é 1º/jan do ano do primeiro pregão (testes unitário e de integração). O macro filtra por data exata.
9. "pregão D ainda não publicado" só sai quando o cotahist rodou sem erro (testes unitário e de integração).
10. Techspec: "(a confirmar, PENDENCIAS #9)".

Verdict: PASS para as correções da review (todos os itens aplicados e testados). FAIL para o critério de sucesso da
tarefa "Base real apta": `data/estado.json` continua `apta=false` (Yahoo 91,9% < 98%). Isso depende de uma decisão do
usuário (fonte complementar de eventos em ações e/ou tolerância), registrada em PENDENCIAS [prd-dados-b3 #9]. A tarefa
fica `blocked`, não `completed`.

---

VERIFICATION REPORT
-------------------
Escopo: correções da segunda review thermo-nuclear da Tarefa 9.0 (7 itens menores), 10/10/2026.
Claim: todos os 7 itens aplicados, nenhum recusado. O código e os testes da 9.0 estão completos. A tarefa continua
`status: blocked` porque o critério "Base real apta" depende de decisão do usuário (PENDENCIAS [prd-dados-b3 #9]).

Command: `uv run pytest -q -p no:cacheprovider` (suíte inteira, sem `-m rede`/`-m llm`)
Executed: sim, depois da última alteração
Exit code: 0
Output summary: 1704 passed, 35 deselected em 644 s (antes desta review: 1698)

Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy src`
Executed: sim
Exit code: 0 / 0 / 0
Output summary: All checks passed; 217 files already formatted; mypy sem problemas em 82 arquivos

Itens da review:
1. `Pedido.fontes` removido. A CLI calcula `frozenset(fontes)` uma vez, para `selecionar`.
2. `Contexto.calendario_ou_none()` público. `pregao_ausente(..., cal: Calendario | None)` devolve None com `cal` None e
   com `CalendarioIndisponivel` (registra `log.warning`). O valor é calculado antes de `fechar_com_qualidade`. Saiu o
   fallback `Calendario([], feriados)`. Testes: `hoje=2028` no unitário e `hoje=2099` em `executar_carga`; o estado é
   gravado e nada é levantado.
3. `RelatoCotahist.falhas_sem_resposta`, a partir de `ResultadoDownload.status_http` e `raw.http.resposta_definitiva`.
   `PregaoAusente` distingue "ainda não publicado" (a B3 respondeu 404 ou corpo vazio) de "não baixado" (rede, timeout,
   5xx). A CLI imprime uma mensagem própria para cada caso. Há teste de integração com o COTAHIST real servido por HTTP
   falso, com 404 e com 503, e teste de CLI.
4. `SEM_CORRECOES` removido. `correcoes` agora é obrigatório em `B3ProventosFonte`; `_proventos` passa
   `carregar_correcoes()`. O campo `fonte` foi documentado como metadado.
5. Novo `Armazem._linhas_do_caminho`, usado por `_ultimo_ok` e `_dono_do_caminho`, com o comentário do índice ART.
6. `_OPCAO_FONTES` compartilhada entre `carregar` e `atualizar`; a ajuda lista `orquestrador.NOMES`, com teste.
7. Checklist principal: 9.5 e "Base real apta" desmarcados, com referência a esta seção e a PENDENCIAS #9.

Verdict: PASS para as correções da review (todos os itens aplicados e testados, suíte verde). O critério "Base real
apta" continua não atingido (decisão do usuário, PENDENCIAS #9), por isso a tarefa segue `blocked`.

---

VERIFICATION REPORT
-------------------
Escopo: correções da terceira review thermo-nuclear da Tarefa 9.0 (4 itens menores), 11/10/2026.
Claim: os 4 itens foram aplicados e nenhum foi recusado. A tarefa continua `status: blocked` porque o critério "Base real
apta" depende de decisão do usuário (PENDENCIAS [prd-dados-b3 #9]).

Command: `uv run pytest -q -p no:cacheprovider` (suíte inteira, sem `-m rede`/`-m llm`)
Executed: sim, depois da última alteração
Exit code: 0
Output summary: 1705 passed, 35 deselected em 532 s (antes desta review: 1704)

Command: `uv run ruff check src tests` / `uv run ruff format --check src tests` / `uv run mypy src`
Executed: sim
Exit code: 0 / 0 / 0
Output summary: All checks passed; 217 files already formatted; mypy sem problemas em 82 arquivos

Itens da review:
1. `config/regras/correcoes_proventos.yaml`: `fonte: b3_proventos`. A procedência foi para o comentário do cabeçalho.
   `_ArquivoCorrecoes.fonte` é `Literal["b3_proventos"]`, e qualquer outro valor é recusado
   (`test_lista_de_correcoes_de_outra_fonte_e_recusada`).
2. `desde` com uma fonte só: `Pedido.desde: date | None`. `Contexto.desde` é resolvido na criação por
   `desde_do_calendario(ctx.calendario_ou_none())`. `desde_da_base(cfg)` foi removido, e as etapas usam `ctx.desde`.
   O log de início saiu da CLI e foi para `executar_carga`, com o desde já resolvido. O teste de integração
   `desde=2025-01-01` continua passando, e o teste unitário cobre a base vazia (`INICIO`), o desde explícito e o
   calendário de 2015.
3. `test_fontes_tem_a_mesma_ajuda_nos_dois_comandos` compara o `--help` de `carregar` e `atualizar` via CliRunner e
   confere que a lista de `orquestrador.NOMES` aparece.
4. O critério "Base real" agora cita 91,9% (carga `20261011T011922Z`). PENDENCIAS não foi alterado (append-only).

Verdict: PASS para as correções da review. O critério "Base real apta" continua não atingido (Yahoo 91,9% < 98%,
decisão do usuário), e a tarefa segue `blocked`.
