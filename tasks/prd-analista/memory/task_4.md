# Memoria da Tarefa: task_4.md

## Snapshot do Objetivo
Versões do analista (`versoes/vNNN/`), workspace isolado da Decisão (`ws/` = `snapshot/` + `vault/` em hardlinks +
`LEIA-ME.md`) e a chamada do analista pelo executor do PRD 2 (nova tentativa, pausa no limite de uso, guarda de
escrita, registro), mais `mercado analista decidir` e `mercado analista versao nova|congelar|listar`.

## Decisoes Importantes
- **Versão** (`analista/versao.py`): `versao.yaml` com exatamente os campos da techspec (id, prompt, modelo, esforco,
  schema_snapshot, vault_commit, risco, contrato_ordem). `nova_versao` cria o rascunho já autossuficiente (copia
  `prompt.md` e `risco.yaml` da `--de`, dos arquivos dados ou, sem nada, de `config/backtest.yaml`); `risco.yaml` com
  `base:` é recusado (a cópia não pode depender de outro arquivo). `congelar_versao` **não** sobrescreve o risco:
  confere prompt/risco/schema/contrato, `checar_vault` sem crítico, Vault sem alteração sem commit fora de `_lotes/`,
  grava `vault_commit = git rev-parse HEAD`, `commitar` só a pasta da Versão e `git tag analista-vNNN <commit>`; se
  o commit falha, o `versao.yaml` volta ao rascunho. "Congelada" = `vault_commit` não nulo.
  `conferir_congelada` (pasta = tag, sem alteração) e `conferir_vault_da_versao` (árvore `<vault_commit>:knowledge` =
  `HEAD:knowledge` e sem alteração sem commit) protegem Versões congeladas; rascunho não confere nada.
- **Workspace** (`analista/workspace.py`): hardlinks da cópia em cache de `materializar` **sem** o `.origem.json`;
  os arquivos linkados ficam somente leitura (`chmod`, vale no inode do cache — `materializar` nunca reescreve um
  arquivo de nota no lugar, só o `.origem.json` por `os.replace`). Link simbólico na cópia = erro. Hardlink entre
  sistemas de arquivos diferentes = `WorkspaceInvalido` (sem cópia de fallback).
- **Chamada** (`analista/chamar.py`): o executor roda com `tentativas=1` e a nova tentativa é do analista (prompt +
  erros de validação + Decisão recusada; ou aviso de "sem Decisão no formato pedido"). Desfechos: `valida`,
  `sem_novas_posicoes`, `pausa`, `violacao` (nunca exceção). Timeout (20 min) → `sem_novas_posicoes` **sem** nova
  tentativa (o timeout é por Decisão). Falhas classificadas: `processo` (is_error/código ≠ 0), `formato` (saída sem
  `structured_output`, prefixo `llm.claude.ERRO_JSON`), `timeout`, `limite`, `validacao` (schema, regras ou
  `para_ordens` recusando), `guarda`. Fallback de limite = `processo` com a mesma assinatura (erro sem números) nas
  duas tentativas → `pausa` (formato/validação 2× **não** pausam).
- `chamar_analista` recusa (ValueError) `ctx.cfg != versao.cfg()` e logs do executor dentro do `ws/`.
- **Guarda de escrita**: `fotografar_pasta(ws)`/`reverter_pasta` por tentativa (o `ws/` volta byte a byte) e, com
  `repo`, `git status` antes/depois (entrada nova = `repo:<caminho>`, só acusada, não desfeita). Qualquer alteração →
  `violacao`, sem nova tentativa.
- **Executor** (`llm/claude.py`, PRD 2, compatível para trás): `esforco` (`--effort`), `formato="stream-json"`
  (acrescenta `--verbose`), `tentativas`, `RespostaClaude.{ferramentas, limite_de_uso, timeout, info_limite}`,
  `api_error_status` em `CAMPOS_DE_USO`. **Mudança de comportamento para os agentes do Vault**: erro de limite de
  uso não repete mais dentro do executor (repetir antes do reset só gastava a chamada).
- `decidir` isolado (`analista/isolada.py`): contexto de validação pela visão do motor em D (`painel_da_base(base, D,
  fim=D, extras=[BOVA11])` + `contexto_do_pregao(painel.em(D), conta, cfg)`; com Conta persistida,
  `backtest.avanco.painel_da_conta`, que deixou de ser privada). Pasta padrão `runs/decisoes/<v>/<D>-<nn>/`
  (nunca sobrescreve), com `ws/`, `vazamento.json`, `contexto.json` e o registro. `--rodada <id>` = Conta em
  `runs/<id>/conta` (formato da Conta do Paper trading; a tarefa 5 confirma o layout). Vazamento → analista não
  chamado (saída 1). Versão rascunho é aceita com aviso (só Rodadas exigem congelada).

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado): CLI do Claude Code conferido por `claude --help`
  (2.1.296: `--effort low|medium|high|xhigh|max`; stream-json exige `--verbose` no `-p`) e pela chamada real.
- **Formato stream-json real** (2.1.296, `tests/fixtures/claude/saida_real_stream_analista.jsonl`): uma linha JSON por
  evento — `system/init` (com `tools`, `model`, `cwd`, `per_turn_effort_active`), `assistant` com
  `message.content[]` (`tool_use` com `name`/`input`, `file_path` **absoluto**; `thinking`), `user` com `tool_result`,
  `system/thinking_tokens`, `rate_limit_event` e o `result` final (o mesmo objeto do `--output-format json`, com
  `structured_output`). Com `--json-schema` o CLI acrescenta a ferramenta `StructuredOutput` (aparece em `tools` e
  como um `tool_use` com a Decisão no `input`).
- **Sinal de limite de uso**: o stream traz `rate_limit_event.rate_limit_info` = `{status, resetsAt, rateLimitType,
  utilization, unifiedWindows{five_hour, seven_day}, overageStatus, ...}`; observado só `status: "allowed_warning"`
  (plano semanal a 82% no smoke de 2026-10-12). O bloqueio (`rejected`, ou qualquer status fora de
  `allowed`/`allowed_warning`) é **inferido**: nenhum limite real foi provocado. Também contam `api_error_status ==
  429` e o texto do CLI ("usage limit", "You've hit your limit", "resets at ..."), e o fallback das 2 falhas iguais.
- Decisão real (sonnet, esforço low, 2015-06-10, base real não apta, Vault `tests/fixtures/vault/limpo`): válida na
  1ª tentativa, ~7,5 s, US$ 0,055, 3 turnos, 1 Read (`snapshot/resumo.md`), nenhuma permissão negada, guarda limpa,
  scanner limpo; comprou EQTL3 com stop/alvo coerentes.
- O Vault real (`knowledge/`) **não materializa** hoje: `VazamentoNaCopia` por "drawdown" (nota em staging
  `_lotes/risco-001`) citado em `00-mapa.md` e `risco/mapa-risco.md` — por isso o smoke usou o Vault das fixtures.
- `escanear(..., datas_permitidas=...)` recebe `DataFutura` (`datas_conhecidas_em_d(base, d)`), não datas.
- Vault `tests/fixtures/vault/limpo` não tem problema de integridade (bom para `congelar`); `vault_temporal` tem 3
  críticos (não serve para congelar).

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/analista/{versao,workspace,chamar,isolada}.py`; testes
  `tests/unit/analista/test_analista_{versao,workspace,chamar}.py`,
  `tests/integracao/analista/test_analista_{decidir,versao_cli}.py`, `tests/llm/test_llm_analista_decisao.py`;
  fixture `tests/fixtures/claude/saida_real_stream_analista.jsonl`.
- Modificados: `src/mercado/llm/claude.py` (esforço, stream-json, tentativas, limite, timeout, ferramentas),
  `tests/fakes/claude_fake.py` (`--effort`, `--verbose`, stream-json com `ferramentas` e `rate_limit_info`,
  `api_error_status`), `tests/unit/llm/test_llm_claude.py` (+16 testes), `src/mercado/cli_analista.py`
  (`decidir`, grupo `versao`), `src/mercado/config.py` (`RUNS_PADRAO`, `DECISOES_PADRAO`, `VERSOES_PADRAO`),
  `src/mercado/backtest/avanco.py` (`painel_da_conta` público; teste renomeado em
  `tests/integracao/backtest/test_backtest_avanco.py`).

## Erros e Correcoes
- `datas_permitidas` passado como datas (handoff da tarefa 1 no MEMORY) — corrigido para `DataFutura`.
- Teste de "Vault sujo" do CLI criava uma nota nova inválida (caía na integridade antes): agora altera uma nota
  existente.
- Baseline: rodado por engano com `-x` (parou em 304 passando, 1 falhando, a falha pré-existente do Vault).

## Pronto para Proxima Execucao
- Tarefa 5 (Rodada): por Data de decisão, `copia = materializar(vault, D, destino=COPIAS_VAULT_PADRAO, calendario=)`,
  `ws = criar_workspace(<rodada>/ws/<D>, copia)` (mesmo sistema de arquivos que `runs/vault`), `gerar_snapshot(...,
  ws.snapshot)`, `escanear(ws.snapshot, D, notas_ocultas=termos_ocultos(vault, D), datas_permitidas=
  datas_conhecidas_em_d(base, D))`, `ctx = contexto_do_pregao(motor.painel.em(t), conta_view(...), versao.cfg())`,
  `r = decidir(versao, ws, ctx, registro=<rodada>/decisoes/<D>, rotulo_data=D.isoformat(), repo=...)`, e
  `motor.receber_ordens(t, list(r.ordens))`. `r.status == "pausa"` → Rodada `pausada` (apagar/renomear
  `decisoes/<D>` antes de refazer: `decidir` recusa registro com `resultado.json`); `violacao` → Rodada `invalida`.
  Uso acumulado: `r.uso()`; utilização do plano: `Tentativa.info_limite`.
- Rodadas devem exigir Versão congelada: `conferir_congelada(v)` + `conferir_vault_da_versao(v, vault)`.

## Follow-up Notes
- **Guarda × `runs/` versionado (tarefa 5)**: hoje `/runs/` inteiro é ignorado pelo git, então o `git status` da
  guarda só vê o repositório. A techspec quer `runs/<id>/decisoes/` no git: quando a tarefa 5 tirar isso do
  `.gitignore`, o próprio `log/` e `chamadas.jsonl` do executor (escritos **durante** a chamada no registro) vão
  aparecer no `git status` e toda Decisão viraria `violacao`. A tarefa 5 precisa excluir a pasta da Rodada da
  comparação (ou passar `repo=None` e confiar em `--restricted` + `permission_denials`). Também: edição do usuário no
  repositório durante uma chamada de 20 min é acusada como violação (falso positivo; nada é desfeito).
- Vault da Versão congelada: `materializar` lê a árvore de trabalho; com `knowledge/` mudado depois de congelar,
  `conferir_vault_da_versao` recusa. Para reproduzir uma Versão antiga com o Vault já evoluído seria preciso
  materializar a partir de `git archive <vault_commit> knowledge` (não feito).
- Notas lidas só contam `Read`; `Grep`/`Glob` sob `vault/` ficam nas `ferramentas` da tentativa, não em
  `notas_lidas.json`.

## Correções da review thermo-nuclear (2026-10-12)
Todas as 11 aplicadas (detalhes no `4_task_verification.md`, 2º relatório). Substitui o que está acima onde conflita:
- **`llm.claude`**: `SaidaInterpretada`/`RespostaClaude` têm `categoria: Categoria | None`
  (`processo|formato|timeout|limite|binario`; nula = ok) no lugar de `limite_de_uso`/`timeout`/prefixo `ERRO_JSON`
  (agora privado `_ERRO_JSON`, só texto). `interpretar_saida` monta uma base e as falhas com `dataclasses.replace`
  (`SaidaInterpretada.falha(erro, categoria)`), só conhece `processo`/`formato`; `interpretar_execucao` decide
  `timeout`/`binario`, o código ≠ 0 (sempre `processo`, não por ordem de string) e, num lugar só (`_e_limite`), o
  `limite` para **qualquer** falha (rate_limit bloqueado, 429, texto no erro do stdout ou no stderr) — fecha o buraco
  "código 0 + sem `result` + `rejected`" (antes `formato`). O laço do executor não repete `SEM_NOVA_TENTATIVA`
  (`timeout`, `binario`, `limite`). A linha do `.jsonl` ganhou `categoria`. `Esforco` virou alias simples
  (`Esforco = Literal[...]`, `ESFORCOS = get_args(Esforco)`) para o typer validar a opção direto.
- **`analista.chamar`**: `_Chamada` virou funções puras (`_rodar`, `_tentar`, `_avaliar`); `Tentativa` leva
  `validacao` (fora do `para_json`), `ordens` (só com falha nula) e `acessos_fora`; `ResultadoDecisao` só guarda
  status, motivo, tentativas e notas lidas — `validacao` (a última feita), `ordens` (da última, se `valida`),
  `decisao` e `notas_declaradas` são propriedades; `isolamento()` agrega avisos. `Falha = Categoria |
  "validacao"|"guarda"`; `binario` → `pausa` direto (antes caía no fallback "mesmo erro 2×" e gastava a 2ª chamada).
  `chamar_analista` levanta `regras.RegrasDivergentes` (ValueError) com `ctx.cfg != versao.cfg()`.
- **Guarda**: `git status` sem `executor.dir_log`/`arquivo_uso` (`_status_sem_logs`, relativo à raiz do repo) —
  resolve o follow-up da tarefa 5 sobre `runs/` versionado para os logs (o resto do registro é gravado depois da
  chamada). Limitação documentada: ` M` → ` M` não é acusado. Alteração sob `ws/vault/` renomeia a cópia em cache
  (`Workspace.copia_vault`, novo campo gravado por `criar_workspace`) para `.invalida-<hash>-<n>` e acrescenta
  `cache:<pasta>` às alterações; o próximo `materializar` regera (o `_reaproveitar` só confere o hash do
  `.origem.json`, nunca os arquivos). Falso: `sobrescrever_no_lugar` (chmod + reescrita no mesmo inode).
- **Isolamento de leitura**: `tool_use` com `file_path`/`path`/`notebook_path` (ou `pattern` absoluto do Glob) fora
  do `ws/` → `Tentativa.acessos_fora`; com as negadas, em `resultado.json["isolamento"]` e na seção "Avisos de
  isolamento" do `decisao.md`. Só aviso (pendência para a tarefa 5).
- **`analista.versao`**: sem o filtro morto de `_lotes/` (o staging some do `git status` pelo `.gitignore`;
  documentado que o Vault da Versão é a árvore versionada de `knowledge/`). `congelar_versao` cria a tag dentro do
  mesmo `try`; se falha, `_desfazer_commit` (confere `HEAD == sha`, `reset --soft sha~1`, `reset -- <pasta>`) e o
  rascunho volta — dá para congelar de novo.
- **`analista.isolada`**: `ContaIncompativel(RegrasDivergentes)`; só `RegrasDivergentes` (de
  `ContextoDecisao.__post_init__`, a conferência canônica ContaView × cfg) vira `ContaIncompativel` — o erro de data
  do `contexto_do_pregao` sobe como `ValueError`. A Conta é lida uma vez (`ler_conta_e_ordens` +
  `snapshot.isolado.visao_da_conta_persistida`, extraída de `conta_persistida`).
- **`backtest.painel`**: `painel_da_conta` e `PregaoAusente` mudaram para lá (ao lado de `painel_da_base`;
  `EstadoMotor` só em `TYPE_CHECKING` por causa do ciclo estado → execução → painel); `avanco`, `cli.py`, `isolada`
  e o teste importam de `painel`.
- **CLI**: `--esforco` tipado como `Esforco | None` (o typer 0.27 valida o `Literal`); `_esforco` apagado.
- Testes novos: categorias (`test_categoria_de_cada_falha`, rejected com código 0 sem result / código ≠ 0), chamar
  (rejected sem result → pausa, binário → pausa, resultado derivado das tentativas, Ordens por tentativa, leitura
  fora do ws, logs no repo não são violação, escrita fora dos logs continua acusada, escrita no vault invalida o
  cache), versão (tag recusada desfaz o commit e permite congelar de novo).

## Correções da review 2 (thermo-nuclear, 2026-10-12)
- `ResultadoDecisao.notas_declaradas`: a última tentativa cuja validação tem `decisao` não nula (RF-24); uma 2ª
  tentativa fora do schema não apaga mais as notas da 1ª. Teste `test_notas_declaradas_sobrevivem_a_tentativa_fora_do_schema`.
- Erros de validação: `Tentativa.erros_validacao` guarda os erros crus (`local: mensagem`); formatação num ponto só,
  `decisao.lista_de_erros` (`Validacao.mensagem()` delega a ela), usada no prompt da nova tentativa e no `decisao.md`.
  Docstring do módulo corrigido.
- Helpers de caminho: `vault.guarda.dentro_de(caminho, prefixo)` e `vault.guarda.relativo_ao_repo(repo, caminho)`
  (públicos; antes `_dentro`/`_relativo`); `versao` e `chamar` reusam (sem cópias). `chamar._dentro(Path)` virou
  `Path.is_relative_to`.
- `Tentativa(numero, prompt, resposta: RespostaClaude, falha, erro, erros_validacao, alteracoes, acessos_fora,
  validacao, ordens)`: `bruto`, `uso`, `duracao_s`, `log`, `permissoes_negadas`, `ferramentas`, `info_limite` são
  propriedades lidas da resposta; `para_json` com as mesmas chaves. `acessos_fora` ficou campo (depende do `ws/`,
  que a resposta não carrega). `ordens=ordens` direto (já vazias com falha).
- `Workspace.copia_vault: Path` obrigatório. `_invalidar_cache` devolve a alteração: `cache:<invalidada>` (com
  `logger.warning`) ou `cache:ausente:<cópia>` se a cópia sumiu (antes: pulava em silêncio). Laço `while` com
  contador no lugar de `itertools.count` + `AssertionError`. Limpeza das `.invalida-*` = decisão da Tarefa 5
  (PENDENCIAS).
- CLI `analista decidir --rodada`: recusa (saída 2, "id de Rodada inválido") id cuja `runs/<id>/conta` resolvida
  sai de `runs/` ou que é absoluto, antes de olhar se a pasta existe. Escolhido o `resolve().is_relative_to` em vez
  de regex porque o formato do id da Rodada só é definido na Tarefa 5. Casos `rodada_fora` e `rodada_absoluta` no
  teste de uso inválido.
- Testes novos: notas declaradas × fora do schema, cópia em cache ausente, erros crus formatados num lugar só, aviso
  no log da invalidação, `--rodada` fora de `runs/` (2 casos).

## Review 3 thermo-nuclear (2026-10-12)
- CLI `analista decidir`: `CalendarioIndisponivel` (D fora do calendário da base), `PregaoAusente` e `SemPregoes`
  (painel sem o pregão D) → saída 2 com mensagem; caso `depois_da_base` no teste de uso inválido.
- `config`: `RUNS_PADRAO` primeiro; `COPIAS_VAULT_PADRAO`, `RUNS_AVALIACAO`, `SNAPSHOTS_PADRAO` e
  `backtest.persistencia.RUNS_BACKTEST` = `RUNS_PADRAO / ...`.
- `isolada._contexto_de_d` devolve `_ContextoDeD(ctx, conhecidas, aviso)`; sem lista mutável de avisos.
- `chamar._rodar`: closure `guardar()` (reverter `ws/`, invalidar cache, status do repo) depois do executor; com
  exceção do executor, `guardar()` é tentado e uma falha dele vai para `logger.exception`, relançando a original.
  `decidir` documenta que erro de infraestrutura do executor sobe sem registro. Testes novos no unit de `chamar`.
- Suite: 2935 passed, 6 failed (as mesmas do Vault real, pendência do usuário).
