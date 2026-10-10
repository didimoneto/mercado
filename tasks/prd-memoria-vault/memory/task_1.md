# Memoria da Tarefa: task_1.md

## Snapshot do Objetivo
Criar `knowledge/` como vault Obsidian (pastas, mapas, modelos, `.obsidian/`) e o leitor Python
(`mercado.vault.nota`) + schemas de frontmatter por tipo (`mercado.vault.schema`).

## Decisoes Importantes
- `Nota.meta` é o frontmatter **bruto** (MappingProxy); validação separada em `schema.validar_nota/validar_frontmatter`
  (levanta `FrontmatterInvalido` com `.erros=[(campo, msg)]` e `.caminho`). Assim a integridade (Tarefa 2.0) reporta
  frontmatter inválido sem o loader cair. Problemas de leitura (não UTF-8, YAML ilegível, não-mapeamento, sem `---`
  de fechamento) vão para `Nota.erro` com `meta` vazia.
- `listar_notas(raiz)` devolve todas (inclusive nomes repetidos); `carregar_vault` levanta `NomeDuplicado` — a Tarefa 2.0
  deve usar `listar_notas` para o check de duplicados.
- Ignorados pelo loader: `_modelos/`, `_config/`, qualquer `_evidencia/`, pastas ocultas (`.obsidian`, `.trash`), `README.md`
  (case-insensitive) e `_lotes/` salvo `incluir_staging=True`.
- `Link`: `alvo` (sem `.md`, NFC, pode ter `pasta/`), `.nome` (basename = como o Obsidian resolve), `secao`, `alias`, `embed`,
  `inicio/fim/texto` (posições em `Nota.corpo`, para a reescrita do `materializar`). Links em código e `[[#seção]]` ignorados.
  Só links do **corpo**; links no frontmatter (ex.: `conceitos` de Lição) não entram em `Nota.links`.
- Áreas: `schema.AREAS` (12, = nomes das pastas) + `AreaGeral` (Literal "geral"; a antiga constante `AREA_GERAL` saiu na rodada 2) (mapa raiz, mapa-casos, mapa-fontes).
- Mapas estruturais com `status: aprovada`, `lote: estrutura-000`, `confianca: alta`.
- Schema: `extra="forbid"` (exceto `aliases`, `cssclasses` do Obsidian); datas estritas (`2015` não vira timestamp; datetime rejeitado);
  URL como string `^https?://\S+$` (sem normalização do pydantic); `lote`/`rodada` em kebab-case; `fontes` ≥ 1 em conceito/caso/regra/setor/fonte,
  opcional em moc/licao. `Regra.vigencia.fim` opcional (nulo = vigente). Uma nota por versão da regra.
- Lição: formato desta techspec (`rodada`, `split: treino` apenas, `periodo_evidencia`, `conceitos` como `"[[x]]"`, `lote` = Ciclo do revisor).
  Divergência com a techspec do `revisor` (`_evidencia/<id>.json` + `versao_origem`) registrada em PENDENCIAS.
- Diário: formato do techspec `modo-ao-vivo` (`tipo, data, versao vNNN, status completo|parcial|falha|atrasado`, `tags` opcional), sem campos de curadoria.
- Frontmatter só YAML: uso direto de `frontmatter.default_handlers.YAMLHandler` (o `frontmatter.parse` autodetecta JSON/TOML e descarta
  silenciosamente frontmatter que não é dict).

## Aprendizados
- Context7 não está disponível nesta sessão (nenhuma ferramenta no ToolSearch); API do python-frontmatter 1.3.0 conferida por introspecção do código instalado.
  O pacote tem `py.typed`, mas `frontmatter.YAMLHandler` não é reexportado para o mypy strict: importar de `frontmatter.default_handlers`.
- `tests/` não tem `__init__.py`: nomes de arquivo de teste precisam ser únicos no repo (já existe `tests/unit/regras/test_lote.py`); usei prefixo `test_vault_`.
- `mypy` do projeto só cobre `src/`.

## Arquivos e Superficies Afetadas
- `knowledge/` (novo: `00-mapa.md`, 12 `*/mapa-<area>.md`, `casos/mapa-casos.md`, `fontes/mapa-fontes.md`, `licoes/README.md`,
  `diario/README.md`, `_modelos/*.md` (8), `_lotes/.gitkeep`, `_config/.gitkeep`, `.obsidian/{app,core-plugins,community-plugins,templates,graph}.json`)
- `src/mercado/vault/{__init__,nota,schema}.py`
- `tests/unit/vault/test_vault_{nota,schema}.py`, `tests/integracao/vault/test_vault_knowledge_real.py`
- `pyproject.toml`/`uv.lock` (`python-frontmatter>=1.3.0`), `.gitignore` (`knowledge/.obsidian/plugins/`, `knowledge/.trash/`)

## Erros e Correcoes
- Teste de acento desempacotava 1 link de um texto com 2 → corrigido o teste.
- mypy: `frontmatter.YAMLHandler` não exportado e `Literal.__args__` → import de `default_handlers` e `typing.get_args`.

## Pronto para Proxima Execucao
- Tarefa 2.0 (integridade): usar `listar_notas` + `validar_nota`; `Link.nome` para resolver; ignorar regex em código/frontmatter
  (`Nota.corpo` já vem sem frontmatter). `_config/` está vazio (só `.gitkeep`): criar `permitidos.yaml` lá.
- Tarefa 3.0 (materializar): `Link.inicio/fim/texto` permitem reescrever o corpo; `Nota.corpo` é o texto **stripado** e com `\n` (CRLF normalizado).

## Follow-up Notes
- Kebab-case dos nomes de nota (RF-04) e coerência pasta ↔ `area` não são checados aqui: candidatos à integridade (Tarefa 2.0).
- Links do frontmatter (`conceitos` das Lições) precisam entrar no check de links quebrados (Tarefa 2.0).
- Links para anexos (`![[img.png]]`) viram `Link` com nome `img.png`: a integridade deve decidir como tratá-los.
- Com `incluir_staging=True`, uma nota do lote com o mesmo nome de uma aprovada faz `carregar_vault` levantar `NomeDuplicado`: a Tarefa 5.0 deve decidir o fluxo de edição de nota existente.
- `core-plugins.json` foi escrito no formato de lista (ids habilitados); versões novas do Obsidian também usam um objeto `{id: bool}` — conferir ao abrir.
- `licoes/README.md` promete que `rodada`, `split` e `periodo_evidencia` nunca chegam ao analista: a Tarefa 3.0 (`materializar`) precisa retirar esses campos do frontmatter das Lições na cópia (a techspec só cita `lote`, `status`, `confianca`).

## Correções da review thermo-nuclear (2026-10-09)
- `schema.py`: áreas com fonte única `AreaNucleo` (Literal); `Area = AreaNucleo | Literal["geral"]`, `AREAS = get_args(AreaNucleo)`
  (`test_areas_estaveis` continua fixando a lista literal de propósito).
- `_campo(err)` agora é estrutural: tira `loc[0]` (a tag) de todo erro de membro da união; mantém o loc nos erros
  `union_tag_invalid`/`union_tag_not_found` (sem loc → fallback `"tipo"`).
- `Nota` importado direto em `schema.py` (sem `TYPE_CHECKING`; `nota.py` não importa `schema`).
- BOM: constante `_BOM = "﻿"` em `nota.py`; teste usa o escape `"﻿"` (nada de caractere invisível literal).
- Teste de integração: `TIPOS = get_args(TipoNota)` e fixture/parâmetros tipados `dict[str, Nota]`.
- `estrutura-000` documentado como Lote de bootstrap reservado (docstring do `schema.py` e "Como o Vault é organizado" no `00-mapa.md`).
- Sobrecarga de `lote` na Lição explicitada (docstring de `Licao`, `_modelos/licao.md`, `licoes/README.md`) e ligada à pendência do formato da Lição.
- Retirada de `rodada`/`split`/`periodo_evidencia` na cópia: requisito acrescentado em `3_task.md`, MEMORY.md e na pendência do formato da Lição.
- `core-plugins.json`: sem ação (coberto pela pendência de abrir o Vault no Obsidian).

## Correções da review thermo-nuclear — rodada 2 (2026-10-09)
- `schema.py`: `AreaGeral = Literal["geral"]` e `Area = AreaNucleo | AreaGeral`; a constante `AREA_GERAL` foi removida (não tinha uso). Quem precisar do valor usa `get_args(AreaGeral)[0]`.
- `test_mapas_sem_anos_nem_tickers` agora filtra só os MOCs (antes varria o Vault inteiro e quebraria no primeiro Caso aprovado na Tarefa 5.0). Atemporalidade de conceito/regra/setor: responsabilidade da integridade (Tarefa 2.0).
- Novo teste de integração: o comentário `area:  # ...` de cada `_modelos/*.md` (exceto `diario`) precisa listar exatamente `AREAS + get_args(AreaGeral)`, na ordem — ao adicionar uma área, atualizar os 7 modelos.

## Correções da review thermo-nuclear — rodada 3 (2026-10-09)
- `nota.py`: `_BOM` movido para junto das demais constantes do topo (após `_YAML`); `Nota` ganhou docstring de uma linha. Sem mudança de comportamento; suite: 563 passed.
