# Memoria da Tarefa: task_5.md

## Snapshot do Objetivo
Lote de curadoria completo: `mercado vault lote <area> --topicos` (curador → guarda → verificador → correção ≤1× →
reverificação → relatório no staging) e `mercado vault aprovar <lote> [--rejeitar]` (incorpora com um commit).

## Decisoes Importantes
- Módulos: `vault/guarda.py` (git + fotografia do Vault), `vault/incorporar.py` (destino, `definir_campo`, mapa,
  `simular`/`aplicar`), `vault/lote.py` (estado, etapas, relatório, `aprovar`). `config.PROMPTS_VAULT`, `SCHEMAS_VAULT`.
- RF-10 × guarda: o curador **não** edita mapas; propõe em `notas-do-curador.md`; `aprovar` acrescenta `- [[nome|Título]]`
  na seção `## Notas` do mapa da pasta (Casos sem alias: título costuma ter ano e o mapa é atemporal) e tira o aviso
  "_Nenhuma nota aprovada ainda…_".
- Staging `knowledge/_lotes/*` agora é **ignorado pelo git** (`.gitignore`, `.gitkeep` fica): logs têm prompts e texto da
  web; só as notas aprovadas entram no commit. Depois do `aprovar` a pasta do Lote fica (pedido, relatório, logs, estado
  `aprovado`); as notas saem.
- `nota.ARQUIVOS_DO_LOTE` (pedido.md, relatorio.md, notas-do-curador.md na raiz de `_lotes/<lote>/`) não são notas: sem
  isso a integridade com staging e a guarda do `materializar` proibiriam as palavras "pedido"/"relatorio".
- Guarda: precondição = `git status` do repositório inteiro limpo fora de `knowledge/_lotes/`. Depois de cada chamada de
  agente: fotografia byte a byte do Vault fora do staging (inclui ignorados: `.obsidian/plugins/`, outros Lotes; exceto
  `.obsidian/workspace*`) é restaurada; fora do Vault, entradas novas do `git status` voltam ao HEAD/são apagadas.
  Violação → `GuardaViolada`, `situacao: abortado` (definitivo), relatório parcial.
- Integridade no Lote = **simulação pós-movimento** (`incorporar.simular`: cópia do Vault sem `_lotes/` nem ocultas +
  plano aplicado + `checar_vault`), não `--incluir-staging` (que acusaria órfãs/duplicados). O `aprovar` usa a mesma.
- Etapas em `estado.json`: curador, verificacao, correcao, reverificacao, relatorio (`ok|pulada|falhou`). Falha de agente
  para o Lote (relatório parcial, saída 1); `--retomar` refaz da primeira etapa não-ok (apaga as seguintes).
- Correção dispara por pendência do verificador (não confirmada, trecho copiado, recomendação ≠ aprovar, nota ausente)
  **ou** da integridade simulada/destino. Reverificação só das notas pendentes na 1ª, alteradas (sha256) ou novas.
  `ConfigLote.max_correcoes` ∈ {0,1}.
- Status: sem pendência → `verificada`, senão `rascunho` (substituição da linha, `definir_campo`); aprovar → `aprovada` + `lote`.
- `aprovar`: rejeitada linkada por aprovada → bloqueia listando `links_pendentes` (a simulação também acusa `link-quebrado`);
  nada muda em bloqueio; commit `git add` + `git commit -- <caminhos>`; erro no commit desfaz notas/mapas.
- Numeração NNN = max(pastas de `_lotes/`, `lote:` das notas do Vault) + 1.
- Destino: caso→`casos/`, fonte→`fontes/`, conceito/regra/setor→`<area>/` (12 áreas); moc/licao/diario/`geral` recusados;
  nome que já existe no Vault recusado.
- Schema de verificação acrescenta `nota` e `trechos_copiados` (mitigação de cópia da techspec); validação local por
  pydantic (`Verificacao`), teste confere que espelha o JSON.
- `_modelos/regra.md`: Vigência em itens separados; fim + versão seguinte só no item que linka a versão seguinte.
- Prompts são rascunho v001 (aprovação do usuário pendente).

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); git 2.25 (sem `GIT_CONFIG_GLOBAL`): repositórios de
  teste usam config local (`tests/fakes/repo_git.py`).
- `ClaudeFalso.passos` agora zera o `.estado` do roteiro (necessário para retomada com roteiro novo).
- Lote real (sonnet, comportamental, 2 notas): 2 chamadas, ~2 min, US$ 0,37; curador seguiu o padrão sem anos/tickers;
  verificador marcou afirmações de "Aplicação na B3" sem fonte (Wikipedia não cobre finanças) → "corrigir".
- TDD: os testes da guarda/lote foram escritos logo depois do esqueleto do código, não estritamente antes (registrado).

## Arquivos e Superficies Afetadas
- Novos: `prompts/vault/{curador,verificador}.md`, `schemas/vault/verificacao.json`, `src/mercado/vault/{guarda,incorporar,lote}.py`,
  `tests/fakes/{repo_git,vault_lote}.py`, `tests/unit/vault/test_vault_{guarda,incorporar,lote}.py`,
  `tests/integracao/vault/test_vault_lote_e2e.py`, `tests/llm/test_llm_vault_lote.py`.
- Modificados: `src/mercado/{cli,config}.py`, `src/mercado/vault/{__init__,nota}.py`, `.gitignore`, `knowledge/_modelos/regra.md`,
  `tests/conftest.py`, `tests/unit/vault/test_vault_nota.py`, `techspec.md` (linha `--retomar`).

## Erros e Correcoes
- Roteiro do falso não recomeçava ao trocar passos → `passos()` apaga o `.estado`.
- Teste de nome duplicado precisava `max_correcoes=0` (destino inválido dispara correção).

## Pronto para Proxima Execucao
- Tarefa 7.0 (núcleo v1): `mercado vault lote <area> --topicos ...` e `mercado vault aprovar`; o relatório soma custo pelo
  `uso.jsonl`. A árvore do repositório inteiro precisa estar limpa (commitar antes de cada Lote/aprovação).
- Tarefa 6.0 pode reaproveitar `guarda.fotografar/conferir_e_reverter` para o respondedor (cwd na cópia).

## Follow-up Notes
- Recomendação do verificador não é aplicada automaticamente (o usuário rejeita com `--rejeitar`).
- `aprovar` não reexecuta o verificador sobre edições do usuário (só a integridade simulada).
- Pastas vazias criadas fora do Vault (fora do git) não são apagadas pela guarda (só os arquivos).
- `mercado vault status` (techspec, Monitoramento) não implementado (fora desta tarefa).
- A guarda desfaz edições do usuário em **outros** Lotes do staging (e aborta o Lote em andamento) se feitas durante uma chamada de agente; dois Lotes em paralelo também se abortam. Avisado em PENDENCIAS; uma alternativa futura seria travar `_lotes/` (flock) e permitir só um Lote por vez.

## Review thermo-nuclear da 5.0 aplicada (rodada 1)
- **Adulteração dos arquivos de controle** (major): a saída validada do verificador vive em `Estado.verificacoes:
  dict[int, Verificacao]` (rodada → verificação), em memória durante o Lote; `reverificacao` e a análise leem dali,
  nunca do disco. `verificacao-N.json` virou só cópia para o usuário: `gravar_estado` regrava `estado.json` e as
  cópias a partir da memória depois de cada etapa (e apaga cópias de rodadas que não existem mais), então uma
  reescrita feita pelo curador na correção é desfeita e ignorada. Testes: curador falso reescreve
  `verificacao-1.json` e `estado.json` na correção → delta continua `rascunho`, reverificada, cópia restaurada;
  cópia editada no disco antes do `--retomar` é ignorada. Mutação (ler a 1ª verificação do disco) faz o teste falhar.
- **Pendências calculadas uma vez** (code judo): `verificacao.Pendencia` (frozen: tipo, texto, fonte_url,
  comentario, check) com `linha()` única para o prompt de correção e o relatório; `VerificacaoNota.pendencias()`
  (fonte de `pendente`); `estado_lote.SituacaoNota` frozen (nome, caminho, verificacao, pendencias; `pendente =
  bool(pendencias)`); `analisar` monta tudo numa passada. `Analise` ganhou `problemas` (todos) e `sem_pendencias`.
  Sumiram `nao_verificada`, `problemas`, `erro_de_destino` e a cadeia de OR. O formato de problema com trecho é
  `verificacao.linha_de_problema`/`trecho_de`.
- **Divisão de `lote.py`**: `verificacao.py` (modelos do verificador, `Pendencia`, gerador do schema),
  `estado_lote.py` (constantes, exceções, `Estado`, staging, `analisar`), `relatorio_lote.py` (`custo`,
  `texto_relatorio`, `escrever_relatorio`), `aprovar.py` (`aprovar`, `ResultadoAprovacao`), `lote.py` só orquestra
  (`ConfigLote`, prompts, `_Execucao`, `ETAPAS`, `rodar_lote`/`retomar_lote`). Sem reexportação: `cli.py` e os
  testes importam de cada módulo.
- `ETAPAS` = tupla tipada `(Etapa, Callable[[_Execucao], bool])` (sem `getattr`).
- `aprovar`: commit → `estado.json` `aprovado` (com commit e listas) → só então apaga as notas do staging. Um novo
  `aprovar` termina o serviço interrompido: commit `vault: lote <lote>` no `HEAD` com o Lote `concluido` →
  registra (aprovadas = notas do staging que já estão no Vault; o `--rejeitar` da nova chamada não vale) e limpa;
  Lote `aprovado` com notas no staging → só apaga. Testes com `gravar_estado`/`Path.unlink` interrompidos.
- `relatorio`: `relatorio.md` é escrito antes de `_marcar("relatorio", "ok")` (a situação `concluido` só vai ao
  disco depois); falha na escrita deixa `em_andamento` e o `--retomar` refaz só o relatório (teste).
- Schema: `schemas/vault/verificacao.json` é **gerado** de `Verificacao` (`verificacao.schema_json()`: `$defs`
  em linha, sem os `title` do pydantic; descrições em `Field`). Regenerar: `uv run python -m mercado.vault.verificacao`.
  Teste: arquivo == gerado. Semântica igual à versão à mão (só ganhou descrições nos objetos aninhados).
- Menores: `relatorio_lote.custo` avisa (logger) linha ilegível/não objeto do `uso.jsonl`; sem `assert` em
  produção; `Verificacao.por_nome` normaliza com `nota.nome_de_nota` (NFC, `./x.md`, `pasta/x.md`, sem `.md`).
- Techspec (linha do `aprovar`, Pontos de Integração e tabela de módulos) e `5_task.md` descrevem a integridade
  simulada pós-movimento e os novos módulos.
- O prompt de correção continua citando `verificacao-1.json` (o prompt do curador v001, pendente de aprovação, diz
  isso; ler a cópia é inofensivo porque nada a relê).

## Review thermo-nuclear rodada 2 (aplicada)

- `lote._Execucao._agente(agente, prompt)`: `finally` faz `gravar_estado` sempre (desfaz `estado.json`/cópias que o
  curador escreveu, inclusive em Ctrl+C) e depois `_conferir_guarda` (num `finally` próprio). SIGKILL continua
  aberto → PENDENCIAS (mover `estado.json` para fora do staging).
- `Agente` frozen + `CURADOR`/`VERIFICADOR` (sumiram `TOOLS_CURADOR`/`TOOLS_VERIFICADOR`).
- `ConfigLote.corrigir: bool = True` (era `max_correcoes` ∈ {0,1}); testes usam `corrigir=False`.
- `relatorio()`: refresh do hash só se o guardado == hash antes de mudar o `status`; grava o estado logo depois da
  troca de `status` (retomada do relatório sem pendência falsa); relatório escrito com `model_copy(situacao=concluido)`.
- `mercado.problemas.linha_de_problema` (sobre `_codigo_inline`) é o formato único de problema; `Pendencia` ganhou
  `problema: Problema | None` (perdeu `check`); linha de integridade = `**integridade**: <linha_de_problema>`.
- `schema.ModeloFechado` é a base comum (schema, estado_lote, verificacao).
- Constantes `ARQUIVO_PEDIDO/RELATORIO/NOTAS_DO_CURADOR` moradas em `nota.py` (`ARQUIVOS_DO_LOTE` montado delas).
- `Estado.etapas: dict[Etapa, ...]`; `verificacoes: dict[Rodada, ...]`, `Rodada = Annotated[Literal[1, 2],
  BeforeValidator]` (chave JSON é string; `Literal` sozinho recusa `"1"`).
- `ResultadoAprovacao.erros_de_destino: Mapping` (MappingProxyType); `_linha_limpa(nome, v: VerificacaoNota)` (invariante no tipo, sem `assert`).
- Suite: 1433 passed.

## Review thermo-nuclear rodada 3 (aplicada)

- `Pendencia._problema_so_na_integridade` (model_validator): `problema` ⇔ `tipo == "integridade"`; `linha()` sem guard.
- `fakes.repo_git.copiar_vault_real(repo)` substitui o `_ignorar` + copytree duplicados (e2e e llm).
- `aprovar._gravar_e_commitar` só desfaz se o commit `vault: lote <lote>` ainda não está no `HEAD` (Ctrl+C no
  `rev-parse` final de `guarda.commitar` não apaga mais notas commitadas); teste com `rev-parse HEAD` interrompido.
- Suite: 1435 passed.
