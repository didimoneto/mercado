# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída: `knowledge/` (estrutura, mapas, modelos, `.obsidian/`), `mercado.vault.nota` e `mercado.vault.schema`.
- Tarefa 2.0 concluída: `mercado.problemas` (Problema/Severidade/relatórios, compartilhado com `dados-b3`), `mercado.vault.integridade` (`checar`, `checar_vault`, `carregar_permitidos`) e `mercado vault integridade`.
- Tarefa 3.0 concluída: `mercado.vault.temporal` (`visivel_em`, `PoliticaLicoes`, `licoes_ocultas`), `mercado.vault.materializar` (`materializar`, `VazamentoNaCopia`, `CacheInvalido`, `ARQUIVO_ORIGEM`) e `mercado vault materializar --em D`.

## Decisoes Compartilhadas
- `Nota.meta` é bruto; validar com `schema.validar_nota` (`FrontmatterInvalido`). Erros de leitura em `Nota.erro`. `listar_notas` mostra duplicados; `carregar_vault` levanta `NomeDuplicado`.
- Resolver links por `Link.nome` (basename, NFC). Só links do corpo estão em `Nota.links`; `inicio/fim` são posições em `Nota.corpo`.
- Áreas: fonte única `schema.AreaNucleo` (Literal); `AREAS = get_args(AreaNucleo)` (pastas) e `Area = AreaNucleo | "geral"`. Mapas estruturais: `status: aprovada`, `lote: estrutura-000` = Lote de bootstrap reservado (Tarefas 2.0/5.0 devem aceitá-lo; nenhum Lote real usa o nome).
- Na Lição, `lote` = Ciclo do revisor (sobrecarga provisória do termo Lote de curadoria; resolve-se com a pendência do formato da Lição).
- Loader ignora `_modelos/`, `_config/`, `_evidencia/`, pastas ocultas, `README.md` e `_lotes/` (salvo `incluir_staging`).
- Diário segue o formato do techspec `modo-ao-vivo`; Lição segue esta techspec (divergência com `revisor` em PENDENCIAS).

- Integridade: `checar_vault(raiz, incluir_staging=)` → `list[Problema]` (todos `CRITICO`); bloquear com `problemas.tem_critico`. Temporais ignoram frontmatter, código, URLs, `consultado em AAAA-MM-DD`, links para Casos e `_config/permitidos.yaml`. Órfãs dispensam `moc`/`diario`. `VAULT_PADRAO` fica em `mercado.vault.nota`.

- Cópia em D: `materializar(raiz, d, politica_licoes=licoes_ocultas, destino=COPIAS_VAULT_PADRAO)` devolve `destino/<hash16>/` (pasta por hash do conteúdo, reaproveitada entre Ds; `.origem.json.d` = menor D). Lição só aparece se aprovada **e** a política deixar. Menção a nota oculta fora de link → `VazamentoNaCopia` (nada gravado). Anexos: `nota.caminhos_de_anexos` é a listagem única.

## Aprendizados Compartilhados
- Context7 indisponível nas sessões autônomas: conferir APIs por introspecção do pacote instalado.
- Arquivos de teste precisam de basename único (sem `__init__.py` em `tests/`): usar prefixo `test_vault_`.

## Riscos Abertos
- Formato da Lição (frontmatter vs `_evidencia/`) a decidir pelo usuário antes das Tarefas 3.0/5.0 do revisor.

## Handoffs
- Para a Tarefa 5.0 (prompt do curador): notas de regra não podem citar no corpo o fim da vigência nem a versão sucessora (a cópia remove o link, mas a prosa "Sucedida por" fica).
- Para PRD 4/6.0: o agente roda com cwd na cópia; cópias irmãs em `runs/vault/` podem ter Casos futuros — o workspace não deve permitir lê-las.
- Para a Tarefa 5.0: com `--incluir-staging`, notas novas do lote são órfãs até um MOC linkar para elas e uma cópia do MOC no staging com o nome do aprovado vira `nome-duplicado`; o `aprovar` deve checar o estado pós-movimento (ex.: em diretório temporário).
- Para a Tarefa 3.0 (já nos requirements de `3_task.md`): na cópia materializada, retirar também `rodada`, `split` e `periodo_evidencia` do frontmatter das Lições (prometido em `knowledge/licoes/README.md`), além de `lote`, `status`, `confianca`.
