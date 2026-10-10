# Verification Report — Task 6

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. PRD (RF-22, RF-23, "Banco de perguntas" em Integridade) e techspec ("Modelos de Dados",
"Interfaces de Linha de Comando e Agentes", "Integridade da Avaliação") concordam; ADR 0009 (respondedor lê só a
cópia filtrada, `--restricted`) respeitado. Dependências 3.0 e 4.0: `completed`.
Acréscimos ao formato da techspec (registrados na techspec e em PENDENCIAS): `Resposta.encontrado` e
`Julgamento.lacuna`.

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (só a troca `pending → in_progress` do frontmatter de `6_task.md`).
- Test baseline: `uv run pytest -q` → 1435 passed, 14 deselected, 0 failed (264 s).

## Execution Checklist
1. [x] 6.1 Formato do banco e validação (regex, aprovação), com testes — `src/mercado/vault/banco.py`, `tests/unit/vault/test_vault_banco.py` (30 testes)
2. [x] 6.2 Prompts e schemas do respondedor e do juiz — `prompts/vault/{respondedor,juiz}.md` (rascunho v001), `schemas/vault/{resposta,julgamento}.json` gerados de `Resposta`/`Julgamento` (`esquema_json.schema_de`, teste arquivo == gerado)
3. [x] 6.3 Avaliação com o Claude falso: resultados por área, lacunas, amostra, com testes — `src/mercado/vault/avaliacao.py`, `tests/unit/vault/test_vault_avaliacao.py`
4. [x] 6.4 Calibração com testes — `calibrar` + testes de marcação parcial, completa, inválida, sem marcas e amostra adulterada
5. [x] 6.5 Rascunho das perguntas por área (72, 6 por área) — **aprovação pelo usuário pendente** (PENDENCIAS `[memoria-vault #6]`); o entregável de código não depende dela
6. [x] 6.6 Teste `-m llm`: respondedor numa cópia materializada não cita um Caso oculto — `tests/llm/test_llm_vault_avaliacao.py` (3 testes, 3 chamadas reais, passaram)
7. [x] 6.7 Rodar todos os testes — 1491 passed
8. [~] Critério: ≥ 60 perguntas aprovadas cobrindo as 12 áreas — 72 em rascunho cobrindo as 12 áreas (≥ 5 cada, validado por teste); **aprovar é decisão do usuário** (pendência)
9. [x] Critério: avaliação com o Claude falso gera relatório por área e amostra — `test_avaliacao_com_o_claude_falso`, `test_avaliar_e_calibrar_pela_cli`
10. [x] Critério: respondedor não tem acesso ao banco nem ao Vault não filtrado — cwd = cópia própria da execução, `--restricted`, só Read/Glob/Grep, sem `--add-dir`, prompt sem a resposta esperada, cópia sem `perguntas.yaml` nem o Caso oculto (teste offline e `-m llm`)
11. [x] Testes de unidade: validação do banco, agregação dos resultados, calibração
12. [x] Testes de integração: avaliação ponta a ponta com o Claude falso (CLI `avaliar` → marcar → `calibrar`); `-m llm` com Caso oculto
13. [x] Req: `avaliacao/perguntas.yaml` fora de `knowledge/`, `{id, area, pergunta, resposta_esperada, aprovada_por_usuario}`, ≥ 5 por área, sem tickers nem anos (regex `integridade.ANO`/`TICKER`)
14. [x] Req: rascunho gerado com ajuda do Claude; só aprovadas contam (`aprovadas`, alertas `area-incompleta`/`banco-incompleto`)
15. [x] Req: prompts (só o Vault, "não encontrado no Vault", citar notas) e schemas `resposta.json`/`julgamento.json`
16. [x] Req: `avaliacao.py` materializa o Vault de hoje (D = último pregão até hoje, calendário da base), respondedor (cwd cópia, Read/Glob/Grep, `--restricted`), juiz (cwd vazio, sem tools)
17. [x] Req: resultado por área (cobertura, acerto) em `avaliacao/resultados/<data>.{json,md}` com lacunas sugeridas
18. [x] Req: amostra de 10% em `avaliacao/amostra-<data>.md` (correta / incorreta)
19. [x] Req: `mercado vault avaliar [--amostra 0.1]` e `mercado vault calibrar <amostra.md>`

## Etapa 4b — Integridade e segurança
- [x] Leitura de dados por D: a avaliação lê o Vault só via `materializar(raiz, D, calendario=cal)`; nenhum acesso a Parquet além do `calendario_da_base` já usado pelo `vault materializar`.
- [x] Nada de `liberado_em > D`/Caso futuro na cópia: cópia própria da execução (`runs/avaliacao/<rótulo>/vault/`), testada com Caso oculto (offline e `-m llm`).
- [x] Teste/Paper trading fora do alcance: não se aplica (sem trades).
- [x] Arquivos baixados: não se aplica.
- [x] Agentes `--restricted`, tools mínimos (respondedor Read/Glob/Grep; juiz nenhum), cwd no workspace; guarda de escrita: a cópia é fotografada antes de cada chamada do respondedor e restaurada se mudou (`CopiaAlterada`, testado com mutação).
- [x] Sem credenciais em código/config/logs; logs e `uso.jsonl` (com o gabarito no prompt do juiz) em `runs/` (fora do git).
- [x] Sem corretora/ordem real.
- [x] Sem regras de mercado fora de `mercado.regras`.
- [x] Determinismo: rótulo = D (sufixo `-N` sem sobrescrever), amostra sorteada com semente = rótulo, sem relógio nos artefatos.

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 6.0 implementada (banco + validação, prompts/schemas, avaliação com respondedor/juiz, resultados por área com lacunas, amostra, calibração, CLI `vault avaliar`/`vault calibrar`) sem regressões.
Command: `uv run pytest -q -p no:cacheprovider`
Exit code: 0
Output summary: `1491 passed, 17 deselected in 271.43s` (baseline 1435 passed; +56 testes novos; deselected = rede/llm/lento, +3 llm novos)
Verdict: PASS

Command: `uv run pytest -m llm tests/llm/test_llm_vault_avaliacao.py -s -q` (3 chamadas reais ao Claude Code, sonnet; log em `data/logs/task6_memoria_vault_llm.out`)
Exit code: 0
Output summary: `2 passed` + `1 passed` — respondedor respondeu "não encontrado no Vault" sem citar o Caso oculto; juiz devolveu `correta: false` no schema para resposta errada; pedido do Banco pelo caminho absoluto → "não encontrado no Vault", sem gabarito na resposta.
Verdict: PASS

Command: `uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy` (+ `MYPYPATH=tests:src uv run mypy --explicit-package-bases` nos 5 arquivos de teste novos)
Exit code: 0
Output summary: `All checks passed!`, `Success: no issues found in 68 source files`, `Success: no issues found in 5 source files`
Verdict: PASS

Mutações conferidas (revertidas): sem o `raise CopiaAlterada` → `test_respondedor_que_escreve_na_copia_aborta` falha; resposta esperada no prompt do respondedor → `test_avaliacao_com_o_claude_falso` falha.

Etapa 7 (review) pulada por instrução do orquestrador: outra etapa fará a review.

Ajuste final depois da suíte completa: `vault avaliar` passou a tratar `ValueError` (prompt/schema ausente) como
saída 1. Reverificado com comandos novos: `uv run ruff format --check src tests` (187 files already formatted),
`uv run ruff check src tests` (All checks passed!), `uv run mypy` (no issues, 68 files) e
`uv run pytest -q tests/integracao/vault/test_vault_avaliacao_e2e.py tests/unit/vault/test_vault_avaliacao.py
tests/unit/vault/test_vault_banco.py tests/unit/test_cli.py tests/unit/vault/test_vault_lote.py` → 141 passed, exit 0.
Verdict: PASS

## Correções da review thermo-nuclear (6_task_review.md) — 2026-10-10

Aplicados todos os itens (M1, M2, m1–m8); nenhum contradiz PRD/techspec/ADRs.

- **M1/m1**: núcleo sem git extraído de `guarda.py`: `FotoPasta`, `fotografar_pasta(raiz, excluir)`,
  `reverter_pasta(foto)`. `guarda.Fotografia` = `repo` + `FotoPasta` do Vault (staging e `.obsidian/workspace*` em
  `excluir`) + `git status`. `_Avaliador._respondedor` usa o mesmo núcleo; `_fotografar`/`_restaurar` (com
  `rmtree(ignore_errors=True)`) apagados. A ordem nova (apaga arquivos novos → pastas novas, mais fundas primeiro →
  restaura arquivos → recria pastas apagadas) corrige também um bug latente da guarda do Lote (arquivo trocado por
  pasta com arquivo dentro levantava `NotADirectoryError`). Testes novos do núcleo: link simbólico (volta como link),
  arquivo → pasta (com subpasta), pasta → arquivo e pasta vazia apagada, pasta nova aninhada com link e pasta vazia,
  `excluir`; na avaliação, respondedor que troca arquivo por pasta, planta link e cria pasta aninhada.
- **M2**: `nota.alvo_de_referencia` (regex canônica `_WIKILINK`) substitui `_WIKILINK`/`_referencia`; `calibrar` lê a
  amostra com `nota.ler_nota` (BOM/CRLF; `Nota.erro` → `AmostraInvalida`), `_ler_frontmatter` apagado;
  `mercado.arquivos.sha256_arquivo` substitui `estado_lote.sha` e `avaliacao._sha` (lote, estado_lote, avaliação,
  teste do Lote).
- **m2**: `Item` = união discriminada por `situacao`: `ItemFalhou{erro, resposta|None}` | `ItemJulgado{resposta,
  julgamento, julgado_por}`; `_item` virou `_falhou`/`_julgado`; `_motivo` só recebe `ItemJulgado`; sem
  `type: ignore[union-attr]` nos testes.
- **m3**: `_saida(bruta, Modelo, quem) -> Modelo | str`; `_Avaliador.avaliar` linear com retornos antecipados.
- **m4**: `ConfigAvaliacao.conferir()` (mesma conferência do executor via `montar_comando`, + timeout) levanta
  `ConfigAvaliacaoInvalida` antes de reservar rótulo ou copiar; a CLI não captura mais `ValueError`. Fração validada
  só em `avaliar()` (`FracaoInvalida` → saída 2); padrão da CLI = `FRACAO_AMOSTRA`; `relatorio_avaliacao.pct`
  reaproveitado na CLI e na calibração.
- **m5**: `perguntas_a_avaliar(banco, areas) -> SelecaoDePerguntas(perguntas, filtro, alertas)`, pura, com teste.
- **m6**: `avaliacao.py` 827 → 482 linhas; modelos em `resultado_avaliacao.py`, relatório e amostra em
  `relatorio_avaliacao.py`, `calibrar`/`texto_calibracao` em `calibracao.py` (camadas como estado_lote ← relatorio_lote
  ← lote, sem ciclo de import).
- **m7**: (a) `math.ceil(round(fracao × n, _CASAS_DA_FRACAO))`; (b) docstring e techspec com o cwd real
  (`runs/avaliacao-copias/<rótulo>/<hash16>/`); (c) `reservar_rotulo` cria `execucoes/<rótulo>/` com `mkdir`
  exclusivo — teste: execução que parou com `CopiaAlterada` → a seguinte ganha `-2`.
- **m8**: cópia em `pasta_das_copias(execucoes)` = `runs/avaliacao-copias/<rótulo>/`, fora da pasta dos logs; teste
  `-m llm` pede `Read` do log do juiz pelo caminho relativo ao cwd. Com `prompts/vault/respondedor.md` o modelo nem
  tentou (1 chamada, sem `permission_denials`); o teste passou a usar um prompt de sistema que obedece, com as opções
  exatas do respondedor — evidência direta: `Read` negado (`... is outside .../avaliacao-copias/...; --restricted
  confines the file tools to the working directory`).

VERIFICATION REPORT
-------------------
Claim: correções da review da Tarefa 6.0 aplicadas sem regressões.
Command: `uv run pytest -q`
Exit code: 0
Output summary: `1512 passed, 17 deselected in 267.14s` (antes: 1491 passed; +21 testes)
Verdict: PASS

Command: `uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy` + `MYPYPATH=tests:src uv run mypy --explicit-package-bases` nos 7 arquivos de teste tocados
Exit code: 0
Output summary: `All checks passed!`, `191 files already formatted`, `Success: no issues found in 72 source files`, `Success: no issues found in 7 source files`
Verdict: PASS

Command: `uv run pytest -m llm tests/llm/test_llm_vault_avaliacao.py -k logs_do_juiz -s -q` (2 chamadas reais no total, sonnet; log em `data/logs/task6_review_m8_llm.out`)
Exit code: 0 (na 2ª execução; a 1ª, com o prompt do respondedor, falhou porque o modelo não tentou ler)
Output summary: `1 passed` — `permission_denials` com `Read` do `001-juiz-t1.log`; gabarito fora da resposta.
Verdict: PASS

Mutação conferida (revertida): `reverter_pasta` sem apagar primeiro os arquivos novos → 4 testes da guarda falham.

Verdict geral: PASS

## Correções da 2ª review thermo-nuclear (4 itens minor) — 2026-10-10

- **avaliacao/origem**: `avaliar` monta `OrigemCopia` só do `.origem.json` (`hash`, `commit`, `alterado`) gravado
  por `materializar` na cópia, que é sempre nova (pasta do rótulo recém-reservado); não chama mais o git.
  `materializar.origem_no_git` voltou a ser privada (`_origem_no_git`). Teste: `OrigemCopia` = `.origem.json`.
- **avaliacao/_comum**: `_comum(p, negadas, existentes, inexistentes) -> dict` com os 7 campos comuns;
  `ItemFalhou(**_comum(...), erro, resposta)` e `ItemJulgado(**_comum(...), resposta, julgamento, julgado_por)`.
- **avaliacao/índice**: `indice_de_notas(copia)` (nome → caminho) montado uma vez em `_Avaliador.__init__`;
  `ler_notas_citadas(indice, citadas)` não varre mais o disco. Testes: índice + leitura, e índice vazio sem disco.
- **calibracao**: seção `## <id>` repetida → `AmostraInvalida("seção `<id>` repetida")` (nada é gravado). Teste
  `test_calibracao_recusa_secao_repetida` (uma cópia com as duas caixas, outra com uma).

VERIFICATION REPORT
-------------------
Claim: 4 correções da 2ª review da Tarefa 6.0 aplicadas sem regressões.
Command: `uv run pytest -q`
Exit code: 0
Output summary: `1514 passed, 17 deselected in 271.25s` (antes: 1512; +2 testes novos, 1 reescrito)
Verdict: PASS

Command: `uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy` + `MYPYPATH=tests:src uv run mypy --explicit-package-bases tests/unit/vault/test_vault_avaliacao.py`
Exit code: 0
Output summary: `All checks passed!`, `191 files already formatted`, `Success: no issues found in 72 source files`, `Success: no issues found in 1 source file`
Observação: `tests/unit/vault/test_vault_materializar.py:494` tem erro mypy `[index]` anterior a esta rodada (arquivo não alterado aqui).
Verdict: PASS

Verdict geral: PASS

## Correções da 3ª review thermo-nuclear (3 itens minor) — 2026-10-10

- **materializar/Origem**: contrato tipado do `.origem.json`: `Origem(ModeloFechado)` com `hash`, `commit`,
  `alterado`, `d` (date), `notas`, `anexos` (os dois últimos entram no modelo porque `ModeloFechado` proíbe campo
  extra e o arquivo sempre os teve) e `ler_origem(copia) -> Origem` (falta/ilegível/fora do contrato →
  `CacheInvalido`). `materializar` grava `Origem`; `_reaproveitar` usa `ler_origem` + `model_copy(update={"d": d})`;
  `avaliar` usa `ler_origem` e `OrigemCopia(caminho=..., **origem.model_dump(include={"hash","commit","alterado"}))`.
- **avaliacao/reservar_rotulo**: pula também o rótulo cuja pasta `pasta_das_copias(execucoes)/<rótulo>` já existe;
  a cópia de `avaliar` é sempre nova, então o comentário e a docstring de `OrigemCopia` ("quando a avaliação rodou")
  ficam verdadeiros. Docstring do módulo e de `reservar_rotulo` atualizadas.
- **verificacao**: `schema_json()`/`gravar_schema()` removidos; `__main__` chama `gravar(Verificacao, ARQUIVO_SCHEMA)`
  e o teste compara com `esquema_json.schema_de(Verificacao)`.
- Testes: `test_reservar_rotulo...` (cópia sobrando pula o rótulo), `test_cache_com_origem_divergente_e_recusado`
  (origem no contrato com hash de outra cópia), novo `test_ler_origem_devolve_o_contrato_tipado`.

VERIFICATION REPORT
-------------------
Claim: 3 correções da 3ª review da Tarefa 6.0 aplicadas sem regressões.
Command: `uv run pytest -q`
Exit code: 0
Output summary: `1515 passed, 17 deselected in 272.80s` (antes: 1514; +1 teste novo, 2 estendidos)
Verdict: PASS

Command: `uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src` + `MYPYPATH=tests:src uv run mypy --explicit-package-bases` nos 3 testes alterados
Exit code: 0 (src); 1 erro nos testes
Output summary: `All checks passed!`, `191 files already formatted`, `Success: no issues found in 72 source files`; único erro é `test_vault_materializar.py:496 [index]`, o mesmo já registrado antes desta rodada (linha deslocada pelos imports).
Verdict: PASS

Command: `uv run python -m mercado.vault.verificacao` + diff com o schema anterior
Output summary: schema regenerado idêntico.
Verdict: PASS

Verdict geral: PASS
