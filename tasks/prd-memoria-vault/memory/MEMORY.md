# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída: `knowledge/` (estrutura, mapas, modelos, `.obsidian/`), `mercado.vault.nota` e `mercado.vault.schema`.
- Tarefa 2.0 concluída: `mercado.problemas` (Problema/Severidade/relatórios, compartilhado com `dados-b3`), `mercado.vault.integridade` (`checar`, `checar_vault`, `carregar_permitidos`) e `mercado vault integridade`.
- Tarefa 3.0 concluída: `mercado.vault.temporal` (`visivel_em`, `PoliticaLicoes`, `licoes_ocultas`), `mercado.vault.materializar` (`materializar`, `VazamentoNaCopia`, `CacheInvalido`, `ARQUIVO_ORIGEM`) e `mercado vault materializar --em D`.
- Tarefa 5.0 concluída: `mercado.vault.lote` (`rodar_lote`, `retomar_lote`, `aprovar`, `analisar`), `mercado.vault.guarda` (git + fotografia), `mercado.vault.incorporar` (`planejar`/`simular`/`aplicar`, `definir_campo`), CLI `vault lote [--retomar]` e `vault aprovar`, prompts `prompts/vault/` (rascunho v001) e `schemas/vault/verificacao.json`.
- Tarefa 4.0 concluída: `mercado.llm.claude` (`ExecutorClaude`, `RespostaClaude`, `montar_comando`, `interpretar_saida`), Claude falso `tests/fakes/claude_fake.py` e fixture `claude_falso` em `tests/conftest.py`.
- Tarefa 6.0 concluída (código): `mercado.vault.banco` (Banco de perguntas), `mercado.vault.avaliacao` (`avaliar`, `calibrar`), CLI `vault avaliar`/`vault calibrar`, prompts `respondedor`/`juiz` (rascunho v001) e schemas gerados. `avaliacao/perguntas.yaml` = 72 perguntas em rascunho, **nenhuma aprovada** (decisão do usuário).
- Tarefa 7.0 (núcleo v1) — código pronto, **meta não atingida**: listas de tópicos em rascunho
  (`knowledge/_config/topicos.yaml`, `mercado.vault.topicos`, `mercado vault topicos`), `mercado.vault.nucleo.progresso`
  e o portão `uv run pytest -m nucleo`. 0 Lotes, 0 notas aprovadas: dependem do usuário (PENDENCIAS `[memoria-vault #7]`).

- Avaliação: acerto = coberta (nota citada existente e relevante) e correta; "não encontrado no Vault" não vai ao juiz. Cópia própria em `runs/avaliacao/<D>/vault/` (não o cache `runs/vault/`). Schemas de agentes são gerados de modelos pydantic por `vault.esquema_json.schema_de` (padrão para novos agentes, ex.: PRD 4).

## Núcleo v1 — métricas (RF da Tarefa 7.0; preencher a cada Lote)
| Lote | Notas (aprovadas/rejeitadas) | Tempo de revisão | Divergências do verificador | Observações |
|------|------------------------------|------------------|-----------------------------|-------------|
| (nenhum Lote real até 2026-10-10) | 0 | — | — | listas de tópicos em rascunho |

- Avaliação final: não rodada (Banco com 0 de 72 perguntas aprovadas). Concordância do juiz: não medida.
- Lote de teste da 5.0 (comportamental, 2 notas, não aprovado) não conta.

## Decisoes Compartilhadas
- `Nota.meta` é bruto; validar com `schema.validar_nota` (`FrontmatterInvalido`). Erros de leitura em `Nota.erro`. `listar_notas` mostra duplicados; `carregar_vault` levanta `NomeDuplicado`.
- Resolver links por `Link.nome` (basename, NFC). Só links do corpo estão em `Nota.links`; `inicio/fim` são posições em `Nota.corpo`.
- Áreas: fonte única `schema.AreaNucleo` (Literal); `AREAS = get_args(AreaNucleo)` (pastas) e `Area = AreaNucleo | "geral"`. Mapas estruturais: `status: aprovada`, `lote: estrutura-000` = Lote de bootstrap reservado (Tarefas 2.0/5.0 devem aceitá-lo; nenhum Lote real usa o nome).
- Na Lição, `lote` = Ciclo do revisor (sobrecarga provisória do termo Lote de curadoria; resolve-se com a pendência do formato da Lição).
- Loader ignora `_modelos/`, `_config/`, `_evidencia/`, pastas ocultas, `README.md` e `_lotes/` (salvo `incluir_staging`).
- Diário segue o formato do techspec `modo-ao-vivo`; Lição segue esta techspec (divergência com `revisor` em PENDENCIAS).

- Integridade: `checar_vault(raiz, incluir_staging=)` → `list[Problema]` (todos `CRITICO`); bloquear com `problemas.tem_critico`. Temporais ignoram frontmatter, código, URLs, `consultado em AAAA-MM-DD`, links para Casos e `_config/permitidos.yaml`. Órfãs dispensam `moc`/`diario`. `VAULT_PADRAO` fica em `mercado.vault.nota`.

- Cópia em D: `materializar(raiz, d, politica_licoes=licoes_ocultas, destino=COPIAS_VAULT_PADRAO)` devolve `destino/<hash16>/` (pasta por hash do conteúdo, reaproveitada entre Ds; `.origem.json.d` = menor D). Lição só aparece se aprovada **e** a política deixar. Menção a nota oculta fora de link → `VazamentoNaCopia` (nada gravado). Anexos: `nota.caminhos_de_anexos` é a listagem única.

- Executor: `ExecutorClaude(dir_log, arquivo_uso).rodar(...)` nunca levanta por falha do agente: `resposta.ok`/`erro` (1 retry em código ≠ 0, `is_error`, JSON inválido; timeout não repete). Prompt vai pelo stdin; `--json-schema` recebe o conteúdo do arquivo e a saída vem em `resposta.json` (`structured_output`). `resposta.permissoes_negadas` = `permission_denials` do CLI.
- Testes offline: `tests/conftest.py` (autouse) aponta `MERCADO_CLAUDE_BIN` para o falso em todo teste sem `@pytest.mark.llm`; roteiros pela fixture `claude_falso.passos({...})` (casar por `quando: {sistema: <stem do prompt>}`).

## Aprendizados Compartilhados
- Context7 indisponível nas sessões autônomas: conferir APIs por introspecção do pacote instalado.
- Arquivos de teste precisam de basename único (sem `__init__.py` em `tests/`): usar prefixo `test_vault_`.

- `--restricted` real (Claude Code 2.1.296, teste `-m llm` da Tarefa 4.0): `--tools WebFetch` funciona; `--add-dir` é legível; escrita fora de cwd/add-dirs é negada e aparece em `permission_denials`. Sem divergência da techspec: fallback (`--allowedTools` sem `--restricted`) não aplicado. As pastas de `--add-dir` também são graváveis (help + mensagem de negação): o `knowledge/` "somente leitura" do curador depende da guarda via git.

- Staging `knowledge/_lotes/*` é ignorado pelo git; pedido/relatório/notas-do-curador na raiz do Lote não são notas (`nota.ARQUIVOS_DO_LOTE`). Integridade de Lote = simulação pós-movimento (`incorporar.simular`). Lote/aprovar exigem o repositório inteiro limpo fora de `_lotes/`.
- Testes com git: `tests/fakes/repo_git.py` (`iniciar_repo`) e `tests/fakes/vault_lote.py` (Vault mínimo, `conceito`, `caso`, `verificacao`); `ClaudeFalso.passos` recomeça o roteiro.
- Listas de tópicos: `_config/topicos.yaml` (fora da cópia: tem os nomes dos Casos futuros); tópico = nome da nota
  futura; Lote de Casos pedido na `area_do_lote` (macro). `vault topicos` conta como feito o tópico cujo nome já é
  nota no Vault. Marcador `nucleo` = portão de aceitação sobre o `knowledge/` real (fora da suíte padrão).

## Riscos Abertos
- Formato da Lição (frontmatter vs `_evidencia/`) a decidir pelo usuário antes das Tarefas 3.0/5.0 do revisor.

## Handoffs
- Para a Tarefa 5.0 (prompt do curador): notas de regra não podem citar no corpo o fim da vigência nem a versão sucessora (a cópia remove o link, mas a prosa "Sucedida por" fica).
- Para PRD 4/6.0: o agente roda com cwd na cópia; cópias irmãs em `runs/vault/` podem ter Casos futuros — o workspace não deve permitir lê-las.
- Para a Tarefa 5.0: com `--incluir-staging`, notas novas do lote são órfãs até um MOC linkar para elas e uma cópia do MOC no staging com o nome do aprovado vira `nome-duplicado`; o `aprovar` deve checar o estado pós-movimento (ex.: em diretório temporário).
- Para a Tarefa 3.0 (já nos requirements de `3_task.md`): na cópia materializada, retirar também `rodada`, `split` e `periodo_evidencia` do frontmatter das Lições (prometido em `knowledge/licoes/README.md`), além de `lote`, `status`, `confianca`.
