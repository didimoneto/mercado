# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída: `knowledge/` (estrutura, mapas, modelos, `.obsidian/`), `mercado.vault.nota` e `mercado.vault.schema`.

## Decisoes Compartilhadas
- `Nota.meta` é bruto; validar com `schema.validar_nota` (`FrontmatterInvalido`). Erros de leitura em `Nota.erro`. `listar_notas` mostra duplicados; `carregar_vault` levanta `NomeDuplicado`.
- Resolver links por `Link.nome` (basename, NFC). Só links do corpo estão em `Nota.links`; `inicio/fim` são posições em `Nota.corpo`.
- Áreas: fonte única `schema.AreaNucleo` (Literal); `AREAS = get_args(AreaNucleo)` (pastas) e `Area = AreaNucleo | "geral"`. Mapas estruturais: `status: aprovada`, `lote: estrutura-000` = Lote de bootstrap reservado (Tarefas 2.0/5.0 devem aceitá-lo; nenhum Lote real usa o nome).
- Na Lição, `lote` = Ciclo do revisor (sobrecarga provisória do termo Lote de curadoria; resolve-se com a pendência do formato da Lição).
- Loader ignora `_modelos/`, `_config/`, `_evidencia/`, pastas ocultas, `README.md` e `_lotes/` (salvo `incluir_staging`).
- Diário segue o formato do techspec `modo-ao-vivo`; Lição segue esta techspec (divergência com `revisor` em PENDENCIAS).

## Aprendizados Compartilhados
- Context7 indisponível nas sessões autônomas: conferir APIs por introspecção do pacote instalado.
- Arquivos de teste precisam de basename único (sem `__init__.py` em `tests/`): usar prefixo `test_vault_`.

## Riscos Abertos
- Formato da Lição (frontmatter vs `_evidencia/`) a decidir pelo usuário antes das Tarefas 3.0/5.0 do revisor.

## Handoffs
- Para a Tarefa 3.0 (já nos requirements de `3_task.md`): na cópia materializada, retirar também `rodada`, `split` e `periodo_evidencia` do frontmatter das Lições (prometido em `knowledge/licoes/README.md`), além de `lote`, `status`, `confianca`.
