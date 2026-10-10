# Verification Report — Task 3

## Pre-Change Signal
- git diff --stat baseline: vazio (árvore limpa em `2f299f0`, Tarefa 2.0 commitada)
- Test baseline: 689 tests, 689 passing, 0 failing (1 deselected: marcador `rede`/`llm`)

## Etapa 0
- Nenhum conflito bloqueante. Observação: ADR 0012/CONTEXT.md dizem que Lições são visíveis em todos os
  Splits, enquanto a techspec/3_task pedem política injetável com padrão "oculta". Não é contradição: a
  política concreta é do PRD `revisor`; aqui fica o padrão seguro (oculta) e o ponto de injeção.
- Dependência 1.0: `completed`.

## Execution Checklist
- [x] 3.1 Tabela de visibilidade caso a caso (inclusive `data_conhecimento == D` oculto, `vigencia.inicio == D` visível) — `tests/unit/vault/test_vault_temporal.py` (30 testes) + `src/mercado/vault/temporal.py`
- [x] 3.2 Reescrita: link simples, alias, seção, embed, link com pasta, item de lista/tarefa/citação/título vazio, linha mista, enumeração, tabela, linhas em branco, link quebrado — `tests/unit/vault/test_vault_materializar.py`
- [x] 3.3 Regras: `fim` futuro/nulo removido; `fim <= D` → `revogada: true` + aviso no corpo; limpeza de `lote`/`status`/`confianca` e de `rodada`/`split`/`periodo_evidencia` nas Lições; links ocultos no frontmatter (`conceitos`)
- [x] 3.4 `.origem.json` (`hash`, `commit` = `git rev-parse HEAD:./` em `knowledge/`, `alterado`, `d`, `notas`, `anexos`) e cache por hash do conteúdo (reaproveita, `d` = menor D, cache corrompido → `CacheInvalido`), testado fora e dentro de um repositório git temporário
- [x] 3.5 Propriedade hypothesis (60 exemplos, D ∈ [2012-01-01, 2026-10-09]) sobre `tests/fixtures/vault_temporal/`: nenhum arquivo, link, alias nem nome de nota oculta (inclusive staging e modelos) na cópia; cópia = exatamente as notas visíveis
- [x] 3.6 `mercado vault materializar --em D [--destino X] [--vault R]` (0 = ok e imprime o caminho; 1 = erro; 2 = uso inválido)
- [x] 3.7 Suíte completa verde
- [x] Critério: busca textual por nota oculta = zero (propriedade + guarda `VazamentoNaCopia` em tempo de execução)
- [x] Critério: duas materializações do mesmo commit e D idênticas byte a byte (unit e integração)
- [x] Critério: regra com fim futuro aparece sem `fim`
- [x] Testes de unidade: visibilidade, reescrita, regras, cache
- [x] Testes de integração: fixture temporal, Vault real (`knowledge/`), propriedade anti-lookahead, CLI
- [x] Requirements: diário e staging nunca; política de Lições injetável (padrão oculta); `licoes/_evidencia/` nunca copiada; `.origem.json`; cache
- [x] Etapa 4b: sem dados de mercado (BaseEm N/A); nada com data > D na cópia (guarda + propriedade); Diário nunca (ADR 0014); YAML só `safe_dump`; sem credenciais; sem relógio do sistema nos artefatos (`.origem.json` sem timestamp)

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 3.0 implementada (temporal, materializar, CLI) com testes novos verdes e sem regressão
Command: uv run pytest -q ; uv run ruff check src tests ; uv run mypy src
Exit code: 0 ; 0 ; 0
Output summary: "785 passed, 1 deselected in 87.69s" (rodada final, após os ajustes do advisor: fonte única de pastas ignoradas em `temporal`, limpeza da pasta temporária em qualquer exceção, `.origem.json` sem `d` → `CacheInvalido`) (baseline 689 → +96 testes novos); ruff "All checks passed!"; mypy "Success: no issues found in 32 source files". Smoke: `uv run mercado vault materializar --em 2015-06-15 --destino <scratch>` → cópia com os 15 mapas aprovados e `.origem.json` com `commit` = `git rev-parse HEAD:knowledge` (611b54a…); reexecução em 2014-01-02 reaproveitou a cópia e baixou `d` para 2014-01-02; `mercado vault integridade` → "nenhum problema".
Verdict: PASS

---

# Verification Report — Task 3 (correções da review thermo-nuclear)

## Itens da review
- [x] critical — vazamento por resíduo de item/linha: `reescrever_corpo` remove a **unidade** inteira (item de lista + subitens recuados, linha de tabela, callout com título, linha de prosa); `moc` entrou em `TIPOS_SEM_ANOS` (e, pela união, nos tickers); fixture ganhou `caso-quimera-epsilon` com item `- [[caso-quimera-epsilon]] — descrição` + subitem no MOC e em `opcao-zeta`, e uma tabela no MOC; a propriedade confere que nenhum trecho (≥ 12 caracteres) de linha que cita nota oculta, nem dos subitens do item, aparece na cópia.
- [x] major — guarda com `aliases`: termos proibidos = nome ∪ `meta["aliases"]` (lista ou texto) de toda nota oculta exceto Diário; fixture com Caso com aliases; propriedade inclui os aliases do frontmatter; testes unitários de alias em texto puro (oculta → `VazamentoNaCopia`; visível → ok).
- [x] major — code judo: `_cortar`, `_ESPACO`, `_PONTUACAO_COLADA`, `_SEPARADOR`, `_ABRE_ENUMERACAO` e `_LINHA_VAZIA` apagados; regra única de linha/unidade; testes de integração (`test_conceito_reescrito_em_d`, `test_vigencia_das_regras_em_cada_d`) não esperam mais resíduo (regra v1 em 2015 fica com corpo vazio em vez de "Sucedida por."). Frontmatter: texto que cita oculta sai inteiro (campo ou item).
- [x] minor — `.origem.json`: aplicada a alternativa da review (documentar na techspec, "Versões", que `commit`/`alterado` = primeira Versão que gerou o conteúdo e `d` = menor D; quem precisa do commit da Rodada registra no próprio manifesto). `CopiaVault` não aplicado: contradiz a techspec (`materializar(...) -> Path`; ".origem.json guarda esse hash e a data D") e o requirement de `3_task.md`.
- [x] minor — `_fora_do_vault` apagado; `visivel_em(..., *, raiz=None)` usa `nota.no_vault` no caminho relativo à raiz (pasta ancestral `_lotes` não esconde mais o Vault; pastas ocultas e `_evidencia` cobertas).
- [x] minor — validação única: `temporal.modelo_visivel_em(nota, modelo, d, politica)`; `materializar` valida cada nota uma vez e reaproveita o modelo no `_renderizar`.
- [x] minor — D pregão: `materializar(..., calendario=cal)` levanta `DataNaoEPregao` se D não é pregão (CLI: saída 2) e `CalendarioIndisponivel` fora do calendário (CLI: saída 1); a CLI lê os pregões da base + `config/feriados.yaml` e avisa quando a base não tem pregões. A regra do Caso continua `data_conhecimento < D` (equivale a `liberado_em(dc, None, cal) <= D` com D pregão e não exige calendário para Casos anteriores ao COTAHIST); documentado em `temporal` e na techspec.
- [x] minor — anexos: anexos de texto são lidos pela guarda (binário conta pelo caminho); anexos linkados só no frontmatter são copiados (os anexos copiados vêm dos links do texto já renderizado, corpo + frontmatter, então anexo numa linha removida não entra).
- [x] minor — anexos com o mesmo nome: `nota.anexos_por_nome` levanta `NomeDuplicado` ("nome de anexo duplicado"); arquivos ocultos (`.gitkeep`) deixaram de ser anexos (o Vault real tem vários `.gitkeep`).

## Verification
VERIFICATION REPORT
-------------------
Claim: Todas as correções da review da Tarefa 3.0 aplicadas (exceto `CopiaVault`, justificado), sem regressão
Command: uv run pytest -q ; uv run ruff check src tests ; uv run ruff format --check src tests ; uv run mypy src
Exit code: 0 ; 0 ; 0 ; 0
Output summary: "811 passed, 1 deselected in 76.81s"; ruff "All checks passed!"; "96 files already formatted"; mypy "Success: no issues found in 32 source files". Smoke: `uv run mercado vault materializar --em 2015-06-15 --destino <scratch>` → 0 e caminho da cópia (calendário lido da base real); `--em 2015-06-13` (sábado) → "erro: 2015-06-13 não é pregão…", saída 2; `uv run mercado vault integridade` → "nenhum problema" (o Vault real passa com `moc` nos checks temporais).
Verdict: PASS

---

# Verification Report — Task 3 (correções da 3ª review thermo-nuclear)

## Itens da review
- [x] critical — unidade de remoção pelos blocos CommonMark (`markdown-it-py`, dependência direta): parágrafo inteiro (multilinha e continuação preguiçosa), item de lista, `tr` (ou a tabela se no `thead`), callout externo, título de 1º nível → seção. Regex/funções de linha apagadas. Testes de unidade novos: parágrafo multilinha, `## [[caso]]` (seção com subtítulo), subtítulo, continuação preguiçosa de item e de citação, cabeçalho de tabela, callout aninhado. Fixture com as três formas; a propriedade deriva os fragmentos dos tokens do markdown-it (não do regex `_ITEM`) e reprova a mutação "unidade = linha".
- [x] major — `mercado.regras.calendario.calendario_da_base(parquet_dir, feriados=None)` com 3 testes; CLI só chama; `materializar(..., *, calendario)` sem padrão (teste de `TypeError` quando omitido).
- [x] minor — guarda inclui staging (`listar_notas(..., incluir_staging=True)`, filtro por nome visível; testes para nome do staging em texto puro e staging homônimo de visível). `_modelos/` aplicado pela alternativa da própria review (estreitar a promessa): os nomes são os `tipo` (`conceito`, `caso`…) e incluí-los faria o Vault real falhar em todo frontmatter; docstring, techspec e `_ocultas` da propriedade atualizados.
- [x] minor — título cuja seção esvaziou sai (`_titulos_esvaziados`); `## Regras` vazio não aparece mais na integração.
- [x] minor — link no cabeçalho remove a tabela inteira.
- [x] minor — `_reaproveitar` com `fcntl.flock` no fd da pasta da cópia (teste com thread esperando a trava e `d` baixando depois).

## Verification
VERIFICATION REPORT
-------------------
Claim: Todas as correções da 3ª review da Tarefa 3.0 aplicadas (`_modelos/` pela alternativa de estreitar a promessa), sem regressão
Command: uv run pytest -q ; uv run ruff check src tests ; uv run ruff format --check src tests ; uv run mypy src
Exit code: 0 ; 0 ; 0 ; 0
Output summary: "831 passed, 1 deselected in 78.95s"; ruff "All checks passed!"; "96 files already formatted"; mypy "Success: no issues found in 32 source files". Smoke: `uv run mercado vault materializar --em 2015-06-15 --destino <scratch>` → 0 e caminho da cópia (calendário via `calendario_da_base`); `--em 2015-06-13` → "não é pregão", saída 2; `uv run mercado vault integridade` → "nenhum problema".
Verdict: PASS

---

# Verification Report — Task 3 (correções da 4ª review thermo-nuclear)

## Itens da review
- [x] minor — título dentro de citação comum (não callout) leva a seção: `_fim_da_secao(titulo, blocos, n_linhas)` procura o próximo título de nível ≤ com o **mesmo `pai`**, limitado ao `fim` do pai (o fim do texto na raiz). `_e_titulo_da_raiz` apagado; `_unidade` e `_titulos_esvaziados` usam `bloco.tipo == "heading"`. Testes: `> ## [[x]]\n>\n> descricao do evento\n\nfim` → `fim`; segunda seção na mesma citação fica; seção em citação não passa do fim da citação. Oráculo da propriedade (`_contexto`) atualizado para a seção dentro do bloco pai (fecha no token mais raso).
- [x] minor — seção esvaziada sai inteira (`titulo.inicio.._fim_da_secao`), com os subtítulos já vazios no original; linhas `>` vazias contam como brancas (`_vazia`). Teste: `## A\n### B\nfoo [[x]]\n### C\n` → A, B e C saem.
- [x] minor (sem código, como pedido) — "linha em branco antes de `---`" acrescentada aos requirements da Tarefa 5.0 (`5_task.md`, formatação pedida pelo prompt do curador, junto de citar Casos em bloco próprio e aliases descritivos), no docstring de `materializar.py` e em `tasks/PENDENCIAS.md`.

## Verification
VERIFICATION REPORT
-------------------
Claim: Todas as correções da 4ª review da Tarefa 3.0 aplicadas, sem regressão
Command: uv run pytest -q ; uv run ruff check src tests ; uv run ruff format --check src tests ; uv run mypy src
Exit code: 0 ; 0 ; 0 ; 0
Output summary: "834 passed, 1 deselected in 79.15s"; ruff "All checks passed!"; "96 files already formatted"; mypy "Success: no issues found in 32 source files". Smoke: `uv run mercado vault materializar --em 2015-06-15 --destino <scratch>` → 0 e caminho da cópia; `uv run mercado vault integridade` → "nenhum problema".
Verdict: PASS
