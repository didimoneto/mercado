# Memoria da Tarefa: task_3.md

## Snapshot do Objetivo
"O Vault como visto em D": `mercado.vault.temporal.visivel_em` (tabela da techspec) e
`mercado.vault.materializar.materializar` (cópia filtrada com reescrita de links, limpeza de frontmatter,
`.origem.json` e cache), mais `mercado vault materializar --em D`.

## Decisoes Importantes
- `visivel_em(nota, d, politica_licoes=licoes_ocultas)`: valida o frontmatter (inválido → oculta); exige `aprovada`
  para todo tipo, **inclusive Lição** (a política decide só entre as aprovadas); diário nunca; staging/`_modelos`
  detectados por `nota.caminho.parts` (o loader já os exclui). Caso: `data_conhecimento < D` estrito.
  Regra: `vigencia.inicio <= D`, o `fim` não esconde. `PoliticaLicoes = Callable[[Nota, date], bool]`.
- Reescrita: remove todo link cujo nome não é nota visível **nem anexo copiado** (oculta, staging, inexistente),
  no corpo e em qualquer string do frontmatter. Heurísticas de prosa em `_cortar` (separador órfão de
  enumeração, espaço dobrado, espaço antes de pontuação); linha que fica só com marcador/pontuação sai
  (`_LINHA_VAZIA`, sem `|` para não quebrar tabela); sem linha em branco dobrada. Resíduos aceitos: "- e". [SUPERADO: ver 'Correções da review']
- Regra revogada (`fim <= D`): mantém `vigencia.fim`, ganha `revogada: true` e o aviso
  `> **Revogada**: esta versão da regra vigorou de A a B e não vale mais.` no topo do corpo.
- **Guarda `VazamentoNaCopia`**: antes de gravar, procura o nome de toda nota oculta (exceto Diários, cujo nome é
  data e colidiria com `consultado_em`) como palavra inteira entre hifens, sem caixa, no caminho e no texto da
  cópia. Pega menção em texto puro e link em bloco de código. Nada é gravado se disparar.
- Anexos: só os linkados por notas visíveis (nome → primeiro caminho em ordem); `nota.caminhos_de_anexos` virou
  a listagem única (a `integridade.listar_anexos` usa ela).
- Cache: pasta = `destino/<hash[:16]>`, hash sha256 do conteúdo renderizado (caminho + bytes); `.origem.json`
  fora do hash. Hit → devolve sem regravar; `d` guarda a **menor** D (D posterior revelaria que nada novo ficou
  visível até ela); `commit`/`alterado` ficam os da primeira geração. Escrita atômica (mkdtemp + rename).
  `.origem.json` ausente/divergente → `CacheInvalido` (nunca apaga pasta sozinho).
- `commit` = `git rev-parse HEAD:./` com cwd na raiz do Vault (árvore de `knowledge/`); `alterado` =
  `git status --porcelain -- . ':(exclude)_lotes'` não vazio; ambos `null` fora do git.
- `COPIAS_VAULT_PADRAO = runs/vault/` em `mercado.config`; `/runs/` no `.gitignore`. `--destino` é a pasta-base.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); PyYAML 6.0.3, hypothesis 6.168.5 e typer 0.27.3
  conferidos por uso local. `yaml.safe_dump(sort_keys=False, allow_unicode=True)` preserva a ordem e emite datas ISO.
- hypothesis + `tmp_path` dispara o health check de fixture: usar `tempfile.TemporaryDirectory()` no teste.
- Typer: comando com nome diferente da função (`@vault.command("materializar") def vault_materializar`) evita
  sombra do import `materializar`.

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/vault/{temporal,materializar}.py`, `tests/unit/vault/test_vault_{temporal,materializar}.py`,
  `tests/integracao/vault/test_vault_materializar_temporal.py`, `tests/fixtures/vault_temporal/`.
- Modificados: `src/mercado/cli.py` (`vault materializar`), `src/mercado/config.py` (`COPIAS_VAULT_PADRAO`),
  `src/mercado/vault/nota.py` (`caminhos_de_anexos`), `src/mercado/vault/integridade.py` (usa `caminhos_de_anexos`),
  `src/mercado/vault/__init__.py` (docstring), `.gitignore` (`/runs/`).

## Erros e Correcoes
- Expectativas de prosa ajustadas durante o TDD ("Notas em revisão:,." → regra de separador órfão em `_cortar`).

## Pronto para Proxima Execucao
- Tarefa 6.0 (avaliar): `materializar(VAULT_PADRAO, hoje, destino=...)` e cwd do respondedor = caminho devolvido.
- PRD 4 (analista): idem por D. A cópia é por hash e as irmãs ficam em `runs/vault/`: o workspace do analista
  não pode conseguir ler cópias irmãs (que podem ter Casos futuros); a guarda de escrita via git não cobre leitura.
- PRD 5 (revisor): fornecer a `PoliticaLicoes` (ADR 0012: visíveis em todos os Splits) e passá-la a `materializar`;
  a CLI ainda não tem opção para escolher a política.

## Follow-up Notes
- [SUPERADO pela 2ª execução: a unidade inteira sai] Prosa residual: o texto em volta de um link removido continua ("Sucedida por.", "- e"). Uma regra cujo corpo cita
  a versão seguinte revela que a regra vai mudar. O prompt do curador (Tarefa 5.0) deve proibir, em notas de regra,
  mencionar o fim da vigência ou a versão sucessora no corpo (o `fim` do frontmatter já é tratado aqui).
- Datas de consulta (`consultado_em`, "consultado em AAAA-MM-DD" em `## Fontes`) continuam na cópia e revelam o
  presente (2026) ao analista — registrado em PENDENCIAS para o usuário decidir.
- [SUPERADO pela 2ª execução: a guarda procura os `aliases`] A guarda não procura os `aliases` (Properties do Obsidian) das notas ocultas, só o nome; aliases são frases livres
  e gerariam falsos positivos. A integridade poderia checar menção em texto puro a Casos em notas atemporais.
- Nome de nota oculta de uma palavra só (ex.: um Caso chamado `enron`) faz a guarda disparar em qualquer menção
  em texto: é o comportamento desejado, mas exige nomes de Caso descritivos.

## Correções da review thermo-nuclear (2ª execução)
- Reescrita por **unidade**: item de lista + subitens recuados, linha de tabela, callout (`> [!x]` com título) ou linha
  de prosa saem inteiros quando citam nota oculta/link quebrado. Heurísticas de prosa (`_cortar` e constantes) apagadas.
  Frontmatter: texto que cita oculta sai inteiro (`_REMOVIDO`; item de lista ou campo). Regra v1 em D anterior à v2
  fica com corpo vazio (sem "Sucedida por.") — o follow-up de prosa residual deixou de existir.
- Guarda: termos = nome ∪ `aliases` do frontmatter de toda oculta (exceto Diário); anexos de texto lidos (UTF-8).
- `integridade`: `moc` em `TIPOS_SEM_ANOS` (MOC é visível em qualquer D). `links_do_frontmatter` mudou para `nota.py`.
- `temporal`: `_fora_do_vault` apagado; `visivel_em(..., *, raiz=None)` usa `no_vault` no relativo;
  `modelo_visivel_em` evita validar duas vezes (usado por `materializar`).
- D pregão: `materializar(..., *, calendario=None)` → `DataNaoEPregao` / `CalendarioIndisponivel`; a CLI monta o
  calendário com `data/parquet/pregoes` + feriados (aviso se a base não tem pregões; saída 2 para D não pregão).
  Testes da CLI isolam a base com `MERCADO_DATA` em tmp (fixture autouse).
- Anexos: `nota.anexos_por_nome` (duplicado → `NomeDuplicado(..., oque="anexo")`); ocultos (`.gitkeep`) não são anexos;
  anexos copiados = links do texto renderizado (corpo + frontmatter).
- `.origem.json`: semântica (commit da primeira Versão, menor D) documentada na techspec "Versões"; `CopiaVault`
  não aplicado (contradiz a techspec `-> Path` e o requirement do `.origem.json`).
- Fixture: `casos/caso-quimera-epsilon.md` (aliases, conhecido em 2021-04-12), MOC com item+subitem e tabela,
  `opcao-zeta` com item+subitem. Propriedade confere trechos (≥ 12 caracteres) de linhas que citam ocultas.
- Pendências novas em `tasks/PENDENCIAS.md`: confirmar a regra por unidade (e instruir o curador); PRD 4/Tarefa 6
  passarem o calendário e registrarem o commit da Versão no próprio manifesto.

## Correções da review thermo-nuclear (3ª execução)
- critical: `reescrever_corpo` escolhe a unidade pelos blocos CommonMark (`markdown-it-py`, agora dependência direta
  em `pyproject.toml`): parágrafo inteiro (linhas quebradas e continuações preguiçosas), item de lista (o parágrafo
  dentro de `list_item` leva o item), linha de tabela (`tr`; no `thead`, a tabela), callout (citação externa que abre
  com `[!x]`), título de primeiro nível → seção até o próximo título de nível ≤. `_ITEM_DE_LISTA`,
  `_PREFIXO_DE_CITACAO`, `_INICIO_DE_CALLOUT`, `_sem_citacao`, `_recuo`, `_callout` e o laço antigo de `_unidade`
  apagados. Linhas em branco no fim da unidade ficam (separam o bloco seguinte). `_juntar` trata linha `>` solta.
- minor (título vazio): `_titulos_esvaziados` tira o título cuja seção perdeu linhas e ficou só com títulos/brancos;
  título vazio no original fica.
- major: `mercado.regras.calendario.calendario_da_base(parquet_dir, feriados=None)` (testes próprios); CLI só chama.
  `materializar(..., *, calendario)` sem padrão; todos os testes passam `calendario=None` explicitamente.
- minor (guarda): termos proibidos vêm de `listar_notas(raiz, incluir_staging=True)` filtrando pelo nome visível.
  `_modelos/` NÃO entra: os nomes são os `tipo` (`conceito`, `caso`...) e quebrariam o Vault real; promessa
  estreitada no docstring, na techspec e na propriedade (`_ocultas` sem modelos).
- minor (flock): `_reaproveitar` trava a pasta da cópia (`fcntl.flock` no fd do diretório) durante ler/regravar o
  `.origem.json` (o arquivo é substituído por rename, então travar o arquivo não compõe; sem arquivo de trava extra).
- Fixture: `opcao-zeta` com parágrafo de 2 linhas citando beta; `mapa-casos` com item gama de continuação
  preguiçosa e seção `## [[caso-quimera-delta]]` seguida de `## Leituras`. `## Regras` de `opcao-zeta` (parágrafo de
  2 linhas) agora some inteiro e o título sai quando a seção esvazia.
- Propriedade: fragmentos proibidos derivados dos tokens do markdown-it por aninhamento (callout/item/tabela/linha/
  seção/parágrafo), independente das linhas do código de produção; checagem de mutação (unidade = linha) a reprova.
- Testes de unidade reescritos com `\n\n` onde a intenção era parágrafos separados (`> a\n> b` e `A\nB` são um
  parágrafo só no CommonMark).

## Correções da review thermo-nuclear (4ª execução)
- Seção de título = blocos com o mesmo `pai`: `_fim_da_secao(titulo, blocos, n_linhas)` vai até o próximo título de
  nível ≤ com o mesmo pai (identidade, `is`), limitado a `pai.fim` (ou `n_linhas` na raiz). `_e_titulo_da_raiz`
  apagado; `> ## [[caso]]` em citação comum leva o resto da citação sob ele (callout continua saindo inteiro;
  título em item de lista continua levando o item, ramo que vem antes).
- `_titulos_esvaziados`: considera todo título (não só os da raiz); seção esvaziada sai inteira (título + subtítulos
  já vazios no original); linhas `>` vazias contam como brancas (`_vazia`).
- Setext (`parágrafo\n---`): sem código; requirement na Tarefa 5.0 (prompt do curador pede linha em branco antes de
  `---`), docstring do módulo e pendência nova em `tasks/PENDENCIAS.md`.
- Oráculo da propriedade (`_contexto` na integração): seção dentro do bloco pai (para no token de nível mais raso).
- Testes novos: título em citação (2), seção em citação limitada à citação, seção esvaziada com subtítulo vazio.
