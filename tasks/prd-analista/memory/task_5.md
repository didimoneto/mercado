# Memoria da Tarefa: task_5.md

## Snapshot do Objetivo
Orquestrador da Rodada do analista (`mercado.rodada`): Datas de decisão fixas entre Versões, alternância motor ↔
analista pregão a pregão (ADR 0011) com persistência por pregão, retomada idêntica à execução contínua, pausa por
limite de uso, trava por Rodada e invalidação por vazamento; CLI `mercado rodada rodar|retomar|status`.

## Decisoes Importantes
- **Um `Motor.rodar` por execução, com o analista como decisor** (`backtest.rodada.rodar_decisor_e_gravar(fabrica,
  ...)`, novo, reaproveita `_simular`/`_rodar_e_gravar`: PainelPIT de `BaseEm(fim do Split)`, trades, métricas,
  dashboard, revisor). `fabrica(motor) -> Decisor` porque o decisor precisa do `motor.estado()`. O fechamento da
  Rodada (Ordens pendentes, apuração do IR do `fim`) é o do motor, sem reimplementar nada. Artefatos em
  `runs/<id>/backtest/` (`gravar_rodada(..., destino=)`, parâmetro novo; sem `destino` continua `runs/<nome-hash>/`).
- **Retomada = refazer do início do Split** com as Decisões gravadas (`decisoes/<D>/resultado.json`: `valida` → o
  `ordens.jsonl` dela; `sem_novas_posicoes` → nada; `pausa` → arquiva em `decisoes/<D>/pausa-<n>/` e refaz; sem
  `resultado.json` → arquiva em `interrompida-<n>/` e refaz). O motor sem LLM é rápido e determinístico, então o
  resultado é o da execução contínua (testado byte a byte: artefatos do `backtest/`, Conta, `decisao.json`,
  `ordens.jsonl`, `snapshot.tar.zst`). Até na execução contínua as Ordens que vão ao motor são relidas do
  `ordens.jsonl` gravado (o mesmo caminho da retomada).
- **Persistência por pregão** (no decisor, chamado em todo fechamento): `conta/` = `estado.json` (`EstadoConta` do
  Paper trading: `inicio`, `patrimonio_anterior`, `motor`) + `ordens.jsonl` (as recebidas até t−1), troca atômica
  (`persistencia.gravacao_atomica`), sem os Parquets do histórico (ficam no `backtest/`). É o que `analista decidir
  --rodada <id>` e `snapshot.isolado.visao_da_conta_persistida` leem. Depois, `estado.json` da Rodada.
- **Conferência na retomada**: a mesma Versão congelada (+ `vault_commit` igual ao do `rodada.yaml`), `carga_id`, hash
  dos pregões e das Datas; e a Conta refeita no último fechamento gravado em `conta/` tem de ser o mesmo texto
  (`RodadaDivergente`).
- **Decisão na Rodada** = `analista.isolada.contexto_de_d` (antes `_contexto_de_d`, agora público): Snapshot em
  `ws/<D>/snapshot`, contexto de validação por `painel_da_conta(BaseEm(D), estado do motor, D)` (um painel próprio:
  usar `motor.painel.em(t)` mudaria `acessos_painel`, que entra no `metricas.json`, e a retomada não chamaria nas
  Datas reaproveitadas → artefatos diferentes), datas conhecidas. Scanner com `termos_ocultos(vault, D)`.
- **Desfechos**: `pausa` → Rodada `pausada` (sem artefatos); `violacao` → `invalida`; vazamento no Snapshot (qualquer
  ocorrência) ou `VazamentoNaCopia` → `invalida` (com `vazamento.json` e, no Snapshot, o `snapshot.tar.zst` para
  inspeção) e `retomar` recusa. Avisos de isolamento de leitura continuam aviso (contados em
  `estado.json.decisoes.avisos_isolamento`) — decisão do usuário (PENDENCIAS).
- **Recusas antes de criar a pasta**: modo anonimizado (Tarefa 6), Split Teste sem `incluir_teste`, Versão rascunho
  (`RodadaRecusada`), `conferir_congelada`, `conferir_vault_da_versao`, `checar_vault` crítico
  (`VaultComProblemas`), base não apta (`BaseNaoApta` de `BaseEm(fim do Split)`), Split sem pregões.
- **Datas**: pregões da tabela `pregoes` da base entre início e fim do Split; amostrada `[3::10]`, completa todos;
  `rodada.yaml` guarda quantidade, sha256, primeira/última e o sha256 dos pregões.
- **id** = `<versão>-<split>-<tipo>-<n>` (`mkdir` exclusivo; `-anon` reservado para a Tarefa 6); a regex de
  `diretorio_da_rodada` impede sair de `runs/`.
- **Trava**: `runs/.<id>.lock` (`arquivos.trava_exclusiva`, extraída de `backtest.avanco._trava`, que agora a usa).
  `em_execucao(pasta)` diz se alguém a tem (o `status` mostra "interrompida" para `rodando` sem trava).
- **Snapshot compactado**: `rodada.compactar` (tar ustar ordenado, mtime 0, dono 0, modo 0644, zstd nível 19;
  `extrair` com `filter="data"`). Gerado antes da chamada; o `ws/<D>` é apagado depois.
- **`.gitignore`**: `/runs/` → `/runs/*` com exceção `!/runs/v[0-9][0-9][0-9]-*/` e, dentro delas, ignorados
  `conta/`, `ws/`, `**/snapshot.tar.zst`, `decisoes/**/log/`, `decisoes/**/chamadas.jsonl`, `backtest/dashboard.html`
  (~5 MB). `procedencia_do_codigo` só olha `src/config/schemas`, então nada muda nos nomes das Rodadas do backtest.
- `--tipo completa` roda só a nomeada, com aviso no stderr (o par anonimizado é da Tarefa 6).

## Aprendizados
- Context7 indisponível nesta sessão autônoma: `zstandard` 0.25 (adicionado com `uv add`) e `tarfile` conferidos por
  introspecção/execução (Python 3.12 não tem `compression.zstd`).
- `Motor.rodar` só uma vez por Motor; `resultado()` só cobre os pregões processados pelo motor — por isso a retomada
  refaz o Split em vez de `Motor.retomar` (que não daria os artefatos completos).
- `PainelPIT.acessos` entra em `metricas.json` (`leituras_painel`): nada fora do motor pode ler o painel do motor.
- O `estado.json` da Rodada é regravado a cada pregão (`ultimo_pregao` = último fechamento desta execução; a
  retomada recomeça do início, então ele volta a crescer).
- Na base sintética, Treino = 60 pregões do brinquedo → 6 Datas (`P[3::10]`); Rodada completa de ponta a ponta com
  o Claude falso leva ~5 s.
- O falso ganhou `matar_pai` (SIGKILL no processo que chamou): teste de processo morto determinístico, sem timing.

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/rodada/{__init__,datas,compactar,orquestrador}.py`, `src/mercado/cli_rodada.py`;
  `tests/unit/rodada/test_rodada_{datas,compactar,persistencia}.py`,
  `tests/integracao/rodada/test_rodada_{orquestrador,cli}.py`, `tests/fixtures/rodada_analista.py`.
- Modificados: `src/mercado/backtest/rodada.py` (`rodar_decisor_e_gravar`, `FabricaDecisor`),
  `src/mercado/backtest/persistencia.py` (`gravar_rodada(destino=)`), `src/mercado/backtest/avanco.py` (trava via
  `arquivos.trava_exclusiva`), `src/mercado/arquivos.py` (`trava_exclusiva`), `src/mercado/analista/isolada.py`
  (`contexto_de_d`/`ContextoDeD` públicos), `src/mercado/cli.py` (grupo `rodada`), `tests/fakes/claude_fake.py`
  (`matar_pai`), `tests/unit/test_arquivos.py`, `.gitignore`, `pyproject.toml`/`uv.lock` (`zstandard`).

## Erros e Correcoes
- Expectativa errada no teste do processo morto (`ultimo_pregao` = última Data): o `estado.json` é regravado a cada
  pregão, então é o pregão anterior à Data em andamento (P[42]).
- Teste do Vault crítico: uma nota nova cai antes em `VaultDivergente` (Vault ≠ `vault_commit`); o `checar_vault`
  da Rodada é testado com `monkeypatch` (é a guarda redundante do RF-23 caso os checks mudem depois do
  congelamento).

## Pronto para Proxima Execucao
- Tarefa 6 (anonimizado/pares): `rodar` recusa `anonimizado=True` hoje; o id já aceita `-anon`; `ConfigRodada` tem
  `anonimizado` e `semente`. O Snapshot/scanner da Rodada passam por `isolada.contexto_de_d` (a Tarefa 6 precisa do
  `anon` lá e no `decidir(..., anon=)`); `--tipo completa` precisa agendar o par (hoje só aviso no CLI).
- Tarefa 7 (relatório/reuso): `decisoes/<D>/{resultado.json,decisao.json,ordens.jsonl,decisao.md,uso.json,
  notas_lidas.json,tentativas/,vazamento.json,snapshot.tar.zst}` + `pausa-<n>/`/`interrompida-<n>/` arquivados;
  `backtest/` tem os artefatos do motor (Split com a visão do revisor). `--reusar-decisoes` = `_Execucao` com todas
  as Datas já decididas (o mesmo caminho da retomada; nenhum LLM). `estado.json` tem contagens/uso/`metrica_alvo`.
- Uso acumulado e ETA: `orquestrador.contar(pasta, total)` (lê os `uso.json`, inclusive arquivados).

## Follow-up Notes
- `ws/` vazio fica na pasta da Rodada ao concluir (ignorado pelo git).
- Cópias invalidadas do cache do Vault (`runs/vault/.invalida-*`) não são apagadas pela Rodada (pendência).
- Custo da retomada: refaz o motor do início do Split (rápido), mas abre um `BaseEm(D)` + `painel_da_conta` em cada
  Data de decisão (só nas não reaproveitadas).
- Uma exceção de infraestrutura no meio (ex.: `OrcamentoExcedido` no Snapshot) sai da Rodada com `estado.json`
  `rodando` (interrompida), sem status próprio; `retomar` refaz a Data.
- `ao_decidir`/`rodada.log` só registram as Decisões tomadas na execução corrente (as reaproveitadas na retomada
  ficam em silêncio); `contar()` relê `decisoes/` a cada Decisão (O(n²) leituras numa Rodada completa, desprezível
  diante do LLM); `backtest/config.json` leva a procedência (commit) da execução que concluiu, o `rodada.yaml` a da
  criação.

## Correções da review thermo-nuclear (5_task_review.md)
- **C1**: na retomada, `conta/` não é regravada antes de o motor chegar ao último fechamento gravado X
  (`_Execucao._gravar_fechamento` retorna sem gravar para t < X; em X compara e só então volta a gravar). Divergência
  (Conta refeita ≠ gravada, Decisão a refazer antes de X, X fora dos pregões, painel com outros pregões) →
  `RodadaDivergente` + `estado.json` `invalida` ("retomada divergente: ..."); a 2ª `retomar` recusa
  (`RodadaRecusada`). Testes: `test_retomada_recusa_conta_alterada_por_fora_e_a_segunda_retomada_tambem`,
  `test_retomada_recusa_decisao_a_refazer_antes_da_conta_gravada`.
- **M1**: `conferir_vault_da_versao` antes de cada `materializar` (em `_decidir`, antes de criar o registro);
  divergência → `pausada` (pendência). Teste: `test_vault_alterado_no_meio_da_rodada_pausa` (commit em `00-mapa.md`
  no `ao_decidir`; `retomar` recusa com `VaultDivergente` até o Vault voltar; depois conclui).
- **M2**: `backtest.rodada` com uma só fábrica: `FabricaDecisor = Callable[[AberturaDaRodada], Decisor]`
  (`AberturaDaRodada`: `BaseEm` aberta, Split, calendário, motor; `.painel(historico_dias, opcoes_de)` abre um painel
  próprio). `fabrica_da_estrategia(e)`; `rodar_estrategia_e_gravar` = `rodar_decisor_e_gravar(fabrica_da_estrategia)`.
  `_simular` cria o motor dentro do `with BaseEm`, chama a fábrica uma vez e embrulha o decisor uma vez.
- **M3**: formato tipado do registro em `analista.chamar`: `ResumoDecisao` (`resultado.json`), `UsoDecisao`
  (`UsoTentativa`, `UsoTotal`; `uso.json`), `IsolamentoDecisao`; `gravar_registro` escreve por eles e
  `ler_registro(pasta)` (None = incompleto; `RegistroInvalido` = fora do formato ou `resultado.json` sem `uso.json`) e
  `ler_uso` leem. `ResultadoDecisao.uso()` → `UsoTotal`, `.isolamento()` → `IsolamentoDecisao`. **Tarefa 7 deve ler
  os registros por `ler_registro`.**
- **M4/m2/m4**: `_preparar(pedido, amb) -> _Preparo` (Versão + `vault_commit: str`, Split, `carga_id`, pregões, Datas,
  código) com `.config(id)`; `rodar` grava, `retomar` refaz com `PedidoRodada.da_config(config)` e compara o
  `model_dump` inteiro menos `codigo` (`_conferir_config`; "a base mudou" quando é o `carga_id`). Código diferente é
  aceito e logado (pendência). Sem `assert`; `rodada.datas.validar_tipo`.
- **m1**: `rodada/modelos.py` (constantes, exceções, `ConfigRodada`/`EstadoRodada`/`ContagemDecisoes`/`UsoRodada`,
  `ler_config`/`ler_estado`/`gravar_estado`/`listar_rodadas`/`diretorio_da_rodada`, `trava_da_rodada`/`em_execucao`),
  `rodada/registro.py` (`contar`, `arquivar`, `tem_registro_parcial`), `orquestrador.py` (pedido, ambiente,
  preparação, `rodar`/`retomar`/`_Execucao`). CLI e testes importam de `modelos` (`m.`) e `registro`.
- **m3**: `ler_estado` mapeia `ValidationError` para `RodadaDivergente`; `rodada status` (todas) mostra "ilegível"
  por Rodada sem abortar. **m5**: `em_execucao` = `arquivos.trava_ocupada` (sem criar o arquivo; sonda `LOCK_SH`).
  **m6**: `arquivos.texto_json` canônico (Decimal fixo, data ISO, sem NaN), usado por `chamar`, `isolada`,
  `orquestrador`, `persistencia`/`sanidade` (bytes iguais aos de antes para os artefatos do backtest). **m7**:
  `arquivos.gravar_atomico_bytes` no `compactar`. **m8**: `.gitignore` deixa fora `runs/vNNN-teste-*/` e
  `runs/vNNN-validacao-*/backtest/` (pendência). **m9**: `EstadoRodada.fase` (`motor`/`decisao`) e `decisao_em`;
  `estado.json` regravado ao começar cada Decisão (o teste do processo morto agora vê `ultimo_pregao == DATAS[4]`,
  fase `decisao`).
- **M5**: `test_violacao_da_guarda_invalida_a_rodada` (escrita em `repo/intruso.txt` pelo falso; `invalida`,
  `violacoes == 1`, `retomar` recusa; com o `estado.json` refeito como `rodando`, a Decisão gravada como violação
  invalida de novo sem chamar o analista), `test_retomada_recusa_configuracao_diferente`,
  `test_status_de_todas_mostra_ilegivel_sem_abortar`, testes unitários de `texto_json`, `gravar_atomico_bytes`,
  `trava_ocupada`, `validar_tipo` e registro fora do formato.

## Correções da review 2 (thermo-nuclear) da Tarefa 5.0

- **Conta na retomada**: `_ContaGravada(fechamento, estado, ordens)` guarda o texto dos **dois** arquivos de `conta/`
  (`ordens` None se o `ordens.jsonl` sumiu); em X a Conta refeita compara `(estado.json, ordens.jsonl)`
  (`_texto_ordens(self.recebidas)`). Teste `test_retomada_recusa_ordens_da_conta_alteradas_por_fora` (tese editada).
- **Conta corrompida**: `_conta_gravada(pasta, pregoes)` é chamada **dentro** do `try` de `_executar` e mapeia
  `EstadoInvalido` (e fechamento fora do Split) para `RodadaDivergente` → `invalida` como a Conta editada
  (`test_retomada_com_conta_corrompida_deixa_a_rodada_invalida`). `_Execucao.conta_gravada` tem padrão None e é
  atribuída lá.
- **Origem da divergência**: `RodadaDivergente(motivo, *, em_decisao=False)`; `_decisao` ("não está concluída") e
  `_ler_ordens` levantam com `em_decisao=True`; o prefixo "retomada divergente: " só nas origens que são retomada
  (`_conta_gravada`, `_gravar_fechamento`, `_decisao`). `_executar` chama `parar("invalida", str(erro),
  causa="divergencia", em_decisao=erro.em_decisao)`. Em `parar`, a local virou `decisao_em`.
- **`_Execucao`**: `contagem`/`uso` não opcionais (`field(init=False)`, contados em `__post_init__`; `recontar()` só
  atualiza); construída com argumentos nomeados; campo novo `codigo: CodigoDecisao`.
- **Pregões**: `backtest.painel.pregoes_entre(base, inicio, fim)` é a única consulta dos pregões, usada por
  `painel_da_base` e por `orquestrador._pregoes_do_split` (a guarda do painel do motor compara a mesma consulta).
- **`causa`** em `EstadoRodada` (`modelos.CausaParada`: `limite_de_uso`, `vault_divergente`, `vazamento`,
  `violacao`, `divergencia`), carregada por `_Parada(status, motivo, causa)`/`_invalida(motivo, causa)`/`parar`; CLI
  mostra `pausada (<causa>)`/`INVÁLIDA (<causa>)`/`status (<causa>: <motivo>)`. Status novo não foi criado (techspec
  fixa os quatro); pendência para o usuário.
- **Código por Decisão**: `analista.chamar.CodigoDecisao(commit, diff_sha256)` e `ResumoDecisao.codigo` (padrão None:
  registros antigos continuam legíveis); `decidir(..., codigo=)`/`gravar_registro(..., codigo=)`; a Rodada passa o
  código da execução (`preparo.codigo`), a Decisão isolada `procedencia_do_codigo()`. **Tarefa 7: marcar Rodadas com
  códigos diferentes entre Decisões.** (`rodada.yaml` não ganhou lista de execuções: `ConfigRodada` não muda depois
  de criada.)
- **`backtest.rodada`**: `_registrando(decide, decididas) -> Decisor` no lugar do alias para o mypy;
  `AberturaDaRodada._base` privado (só `painel()` lê a base; ela fecha quando a fábrica volta).

## Correções da review 3 (thermo-nuclear)

- **M1 — um só modelo do código**: `backtest.persistencia.Codigo(commit, diff_sha256)` (pydantic, frozen,
  extra=forbid) com `Codigo.atual(raiz)` (envolve `procedencia_do_codigo`). Substitui `rodada.modelos.CodigoGravado`
  e `analista.chamar.CodigoDecisao` (apagados); é o tipo de `ConfigRodada.codigo`, `ResumoDecisao.codigo`,
  `_Preparo.codigo` e `_Execucao.codigo` (`codigo=preparo.codigo`, sem conversão). `_preparar` e `decidir_isolada`
  chamam `Codigo.atual()`. Formato em disco igual. Agora `ConfigRodada.codigo == ResumoDecisao.codigo` compara por
  valor (Tarefa 7 pode comparar direto). `persistencia.Procedencia` (config.json do backtest) continua com a tupla.
- **m1 + m3 — `_Execucao.abrir(diretorio, preparo, amb, ao_decidir)`**: carrega a Conta gravada (`_conta_gravada`) e
  a contagem (`_contar`) e devolve a execução; `conta_gravada`, `contagem` e `uso` são campos obrigatórios (sem
  `__post_init__`); a única mutação de `conta_gravada` é a da conferência (zera). `_contar`/`_ler_registro`
  traduzem `RegistroInvalido` em `RodadaDivergente("retomada divergente: ...")` (`_ler_registro` com
  `em_decisao=True`). Em `_executar`, uma divergência em `abrir` vai para `_invalidar_na_abertura`: grava `invalida`
  (`causa: divergencia`) **mantendo a posição do `estado.json` anterior** (fase/`decisao_em` da pausa) — mudança de
  semântica também para a Conta corrompida (antes ficava `fase: motor`, `ultimo_pregao: None`).
- **m4**: `AvisoDecisao.status: chamar.Status`; docstring de `rodada rodar`: "1 = pausada (limite de uso ou Vault
  alterado), inválida ou erro".
- **m2 / testes**: `test_retomada_recusa_configuracao_diferente` só confere a recusa por `esforco`;
  `test_retomada_com_outro_codigo_grava_o_codigo_de_cada_decisao` pausa em `DATAS[2]`, retoma com
  `Codigo.atual` → `f*40` e afirma `DATAS[:2]` com o código da criação e `DATAS[2:]` com o novo;
  `test_retomada_com_registro_de_decisao_corrompido_deixa_a_rodada_invalida[resultado.json|uso.json]`.
