# Memoria da Tarefa: task_2.md

## Snapshot do Objetivo
Checks de integridade do Vault (RF-20/RF-21) em `mercado.vault.integridade` e o comando
`mercado vault integridade [--incluir-staging]` (0 = sem problemas, 1 = com problemas).

## Decisoes Importantes
- `Problema` compartilhado em `src/mercado/problemas.py`: `Problema(severidade, check, onde, descricao, trecho=None)`,
  `Severidade` = crítico/alerta/informativo (níveis do `dados-b3` 8.0), `tem_critico`, `formatar_texto`, `formatar_markdown(titulo=)`.
  No Vault todo problema é `CRITICO`; `onde` = caminho relativo à raiz do Vault. O `dados-b3` 8.0 deve mapear `fonte/tabela` → `onde`
  e exemplos → `trecho` (ou estender a dataclass), sem criar outra estrutura.
- API: `checar(notas, *, raiz, permitidos=())` recebe `listar_notas(...)` (não `dict`, como na techspec, porque duplicados são um check);
  `checar_vault(raiz, *, incluir_staging=False)` lê o Vault + `_config/permitidos.yaml`. Sem `CfgIntegridade`.
- Um dono por causa: `sem-fonte` e `caso-sem-data` absorvem o erro de schema do mesmo campo (não sai `frontmatter` em dobro).
- Órfãs: dispensados `moc` e `diario`. Link de entrada vale do corpo e de **qualquer** texto do frontmatter (`conceitos` da Lição).
- `aprovada-linka-nao-aprovada` só dispara para alvo com status `rascunho`/`verificada` (alvo sem status já sai como `frontmatter`).
- Anexos (`![[x.png]]`): resolvem contra qualquer arquivo não-`.md` do Vault fora de pastas ocultas.
- Temporais ignoram: frontmatter, código, URLs, `consultado em AAAA-MM-DD` (o modelo de nota põe a data de consulta no corpo),
  links para notas `caso` (nome de Caso pode ter ano; o materializar remove o link) e trechos de `permitidos.yaml`.
  Comentários HTML **contam** (o analista lê o arquivo). Um problema por ocorrência; `trecho` = linha inteira do corpo.
- `permitidos.yaml`: `permitidos: [{trecho, motivo, notas: [..] opcional}]` (pydantic `extra=forbid`); inválido → `PermitidosInvalido` (CLI sai 1).
  Começa vazio (só exemplo comentado).
- `VAULT_PADRAO = RAIZ_PROJETO / "knowledge"` em `mercado.vault.nota` (para as próximas tarefas reaproveitarem). **[Superado: movido para `mercado.config.VAULT_PADRAO`.]**
- Schema: `fontes`/`conceitos` não vazios agora via `AfterValidator(_nao_vazia)`; com `Field(min_length=1)` numa tupla, um item
  inválido gerava também um falso `too_short`. Novo `schema.TIPOS_COM_FONTES` (derivado das subclasses de `_ComFontes`). **[Superado: removido; ver correções da review.]**
- `nota.py`: `mascarar_codigo` agora é público (usado pelos temporais); aplicadas as duas observações menores da review da Tarefa 1.0
  (cerca de fechamento mais longa fecha o bloco; `[[.md]]` não vira link), com testes — afetavam diretamente links/órfãs/temporais.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); pydantic 2.14 conferido por experimento local.
- `typer` 0.15+: `Annotated[Path, typer.Option("--vault")]` com default `Path` funciona; `CliRunner` mistura stderr no `output`.
- Ruff format é aplicado no repo (rodar `uv run ruff format` só nos arquivos tocados).

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/problemas.py`, `src/mercado/vault/integridade.py`, `knowledge/_config/permitidos.yaml`,
  `tests/unit/test_problemas.py`, `tests/unit/vault/test_vault_integridade.py`, `tests/integracao/vault/test_vault_integridade_cli.py`,
  `tests/fixtures/vault/{limpo,defeituoso}/`.
- Modificados: `src/mercado/cli.py` (grupo `vault`), `src/mercado/vault/{__init__,nota,schema}.py`,
  `tests/unit/vault/test_vault_{nota,schema}.py`, `knowledge/00-mapa.md`, `knowledge/_modelos/{conceito,setor,regra,licao}.md`
  (comentário com o que a integridade ignora).

## Erros e Correcoes
- Teste de campo aninhado (`fontes.0.url`) achou o falso `too_short` do pydantic → corrigido no schema (ver acima).

## Pronto para Proxima Execucao
- Tarefa 5.0 (`aprovar`/lote): rodar `checar_vault(raiz, incluir_staging=True)` e bloquear com `tem_critico`. Atenção: notas
  novas do staging são órfãs até o MOC (do staging) linkar para elas, e uma cópia do MOC no staging com o mesmo nome do aprovado
  vira `nome-duplicado`. O `aprovar` deve rodar a integridade sobre o estado **pós-movimento** (ex.: num diretório temporário)
  ou filtrar por notas do lote.
- PRD `revisor`: Lições já passam pelos temporais (anos e tickers) e pelo check de link no frontmatter.
- `dados-b3` 8.0: reutilizar `mercado.problemas`.

## Follow-up Notes
- Kebab-case dos nomes de nota (RF-04) e coerência pasta ↔ `area` não são checados (fora do RF-20).
- Links para seção inexistente (`[[x#secao]]`) não são checados.
- O Banco de perguntas (Tarefa 6.0) também deve rejeitar anos/tickers (techspec): reaproveitar `_ANO`/`_TICKER` tornando-os públicos. **[Feito: `integridade.ANO`, `TICKER`, `REGRAS_TEMPORAIS`.]**
- A cópia materializada (Tarefa 3.0) pode querer retirar a data de consulta (`consultado em`, posterior a D) das notas — hoje
  ela é ignorada pela integridade por ser metadado, mas continua visível ao analista.
- `_anexos` inclui qualquer arquivo não-`.md` (ex.: `.gitkeep`, arquivos em `_lotes/` mesmo sem `--incluir-staging`) como alvo válido de link; inofensivo hoje. **[Corrigido: `_anexos` usa `nota.no_vault`.]**
- Campos `tipo`/`status` que não são texto no YAML são lidos como ausentes pelos demais checks (`_texto_do_campo`); o erro sai só como `frontmatter`.

## Correções da review thermo-nuclear (2026-10-09)
- **Anti-lookahead (major):** link para Caso agora isenta só o alvo (`[[nome-do-caso#seção`), calculado com `link.texto.find("|")`;
  o alias conta (`[[crise-2008|PETR4 caiu em 2008]]` em conceito/setor/lição/regra vira erro). Fixtures `raiz` (unit) e
  `tests/fixtures/vault/limpo/derivativos/delta.md` trocaram o alias `a crise de 2008` por `a crise financeira`.
  Comentários de `knowledge/_modelos/{conceito,setor,regra,licao}.md` atualizados.
- **Isenções implícitas:** `_URL` e `_DATA_DE_CONSULTA` só valem dentro de `## Fontes` (do cabeçalho até o próximo cabeçalho
  `#..######` ou o fim), localizada sobre o texto já com código mascarado. Fora dela, URL e "consultado em" contam.
- **Schema → checks por tabela:** `FrontmatterInvalido.erros` é lista de `schema.ErroDeCampo(campo, tipo, mensagem)` (tipo do
  pydantic). Convenções: campo nulo no YAML vira `missing` (exceto `extra_forbidden` e erros do discriminador); `_nao_vazia` levanta
  `PydanticCustomError("too_short")`; erro de leitura tem tipo `leitura`. `integridade._CHECK_DO_ERRO` mapeia
  `(fontes, missing|too_short) → sem-fonte` e `(data_conhecimento, missing) → caso-sem-data`; o resto é `frontmatter`.
  Sumiram o pré-check, `campos_com_dono` e `TIPOS_COM_FONTES`. Mudança de comportamento: `fontes: ""` ou `fontes: {}` agora sai
  como `frontmatter` (antes `sem-fonte`); `data_conhecimento: 2008` continua `frontmatter`.
- **Anexos:** `nota.no_vault(relativo, *, incluir_staging)` é o filtro de pastas único (notas e anexos); `checar(...,
  incluir_staging=)` repassa para `_anexos`. Arquivos em `_config/`, `_modelos/`, `_evidencia/`, pastas ocultas e (sem staging)
  `_lotes/` não são alvo de link.
- `VAULT_PADRAO` em `mercado.config` (nota.py não importa mais `mercado.config`).
- `RegraTemporal` (dataclass frozen) + `REGRAS_TEMPORAIS`, `ANO`, `TICKER` públicos em `mercado.vault.integridade` (para a Tarefa 6.0).
- Novo check `permitido-sem-nota` (onde `_config/permitidos.yaml`, trecho = nome). Nota: um permitido restrito a nota que só existe
  no staging é reportado quando se roda sem `--incluir-staging` (teste documenta).
- CLI `vault integridade` captura `OSError` (nota sem permissão de leitura → `erro: ...`, saída 1), com teste `chmod 0`.
- `fontes` opcional (moc, licao) usa `schema.FontesOpcionais` (`BeforeValidator`: None → `()`), senão `fontes:` em branco viraria `missing` → falso `sem-fonte` num tipo dispensado.
- Suíte: 682 passed (antes 653); ruff/mypy limpos; Vault real íntegro.

## Correções da 2ª review thermo-nuclear (2026-10-09)
- CLI `vault integridade`: gravação do `--relatorio` (mkdir + write_text) entrou no mesmo `try` de `checar_vault`;
  falha de escrita sai como `erro: ...` no stderr com código 1 (antes traceback). Teste com arquivo comum como pasta-pai.
- Links para Casos: `_fim_do_alvo` virou `_fim_do_nome` (para no primeiro `#` ou `|`): só `[[nome-do-caso` é isento nos
  temporais; seção e alias contam (o Obsidian mostra a seção quando não há alias). Docstring do módulo e comentários de
  `knowledge/_modelos/{conceito,setor,licao,regra}.md` atualizados ("a seção e o alias contam").
- API: `checar(notas, *, raiz, anexos=frozenset(), permitidos=())` — recebe os anexos prontos; `_anexos` virou público
  `listar_anexos(raiz, *, incluir_staging=False)`. A decisão de staging fica só em quem lista (`checar_vault`). A Tarefa 5.0
  (aprovar) deve chamar `listar_notas` e `listar_anexos` com o mesmo `incluir_staging` (ou usar `checar_vault`).
- Suíte: 689 passed (antes 682); ruff/mypy limpos; Vault real íntegro.

## Correções da 3ª review thermo-nuclear (2026-10-09)
- API: `checar(notas, *, raiz, anexos: frozenset[str], permitidos=())` — `anexos` agora é keyword OBRIGATÓRIO (sem
  default `frozenset()`): esquecer o argumento é erro de tipo/TypeError, não `link-quebrado` falso em todo embed.
  A Tarefa 5.0 deve passar `listar_anexos(raiz, incluir_staging=...)` com o mesmo staging das notas (ou usar `checar_vault`).
- Docstring do módulo: `permitido-sem-nota` voltou para a mesma lista dos demais checks (linha em branco removida).
- Suíte: 689 passed; ruff/mypy limpos; Vault real íntegro.
