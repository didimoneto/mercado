# Memoria da Tarefa: task_6.md

## Snapshot do Objetivo
Avaliação do Vault pelo Banco de perguntas de referência: `avaliacao/perguntas.yaml` (rascunho de 72 perguntas,
aprovação do usuário pendente), respondedor (só a cópia filtrada) + juiz (sem tools), resultado por área com
lacunas, amostra para o usuário e calibração (`mercado vault avaliar` / `mercado vault calibrar`).

## Decisoes Importantes
- Módulos: `vault/banco.py` (formato `Pergunta`/`Banco`, `carregar_banco` → `BancoInvalido`, `checar_banco` →
  `Problema`s: críticos `id-duplicado`, `ano-na-pergunta`, `ticker-na-pergunta` com `integridade.ANO`/`TICKER` em
  pergunta e resposta esperada, aprovada ou não; alertas `area-incompleta` (< 5 aprovadas) e `banco-incompleto`
  (< 60)), `vault/avaliacao.py` (resto) e `vault/esquema_json.py` (gerador de JSON Schema extraído de
  `verificacao.py`; `verificacao.schema_json()`/`gravar_schema()` continuam, schema da verificação idêntico).
- Schemas gerados dos modelos: `uv run python -m mercado.vault.avaliacao` regrava `resposta.json` e
  `julgamento.json`. `Resposta` = resposta, **encontrado**, notas_usadas; `Julgamento` = correta, nota_relevante,
  justificativa, **lacuna** (acréscimos à techspec, registrados nela e em PENDENCIAS).
- Cópia **própria** da execução: `materializar(..., destino=runs/avaliacao/<rótulo>/vault/)` — sem cópias irmãs nem
  o cache compartilhado `runs/vault/` (que o analista reaproveita). Logs/`uso.jsonl` em `runs/avaliacao/<rótulo>/`
  porque o prompt do juiz traz o gabarito.
- Guarda de escrita da cópia: `_fotografar` (bytes + pastas) antes de cada respondedor e `_restaurar` depois (também
  em exceção); mudança → `CopiaAlterada`, avaliação para sem gravar resultado.
- Juiz: `cwd` = `tempfile.TemporaryDirectory` vazio, `tools=()` (`--tools ""`), recebe as notas citadas lidas pelo
  Python da cópia (até 8 notas, 8000 caracteres cada) em tags `<nota nome=...>`.
- "Não encontrado no Vault" (`encontrado: false`) não vai ao juiz: `Julgamento` sintetizado com
  `julgado_por: "regra"` (economiza plano). **coberta** = juiz `nota_relevante` e ≥ 1 nota citada existe;
  **acerto** = coberta e `correta`. Porcentagens sobre avaliadas (sem falha).
- Falha de agente (depois do retry do executor) ou saída fora do schema → `Item.situacao = "falhou"` (com a resposta
  se o juiz falhou), avaliação continua. Schema inválido não repete.
- D: `data_da_avaliacao(hoje, cal)` = hoje se pregão, senão `pregao_anterior`; sem calendário, hoje (aviso na CLI).
  `commit`/`alterado` gravados no resultado via `materializar.origem_no_git` (renomeada de `_origem_no_git`).
- Rótulo = D ISO, sufixo `-2`, `-3`… se `resultados/<r>.json` ou `amostra-<r>.md` existe (nunca sobrescreve
  marcas do usuário). Amostra: `ceil(fração × julgados_pelo_juiz)` (≥ 1), `random.Random(sha256(rótulo))`,
  só itens `julgado_por == "juiz"`, ids ordenados.
- Amostra **cega**: não mostra o veredito do juiz; textos livres em citação (`> `) para um `## `/`- [x]` dentro da
  resposta não virar estrutura; frontmatter `rotulo` + `resultado: resultados/<r>.json` (relativo à pasta da
  amostra). `calibrar` lê as caixas `- [x] correta|incorreta` por seção `## <id>`; duas marcadas = inválida; sem
  marca/seção apagada = pendente; id fora da amostra → `AmostraInvalida`. Grava `resultados/<r>-calibracao.json`
  (matriz 2×2, divergências, concordância; `abaixo_da_meta` < 0,9).
- CLI: `vault avaliar [--amostra] [--area ...] [--modelo] [--vault] [--banco] [--pasta] [--execucoes]` (0 gravou,
  1 não rodou, 2 uso inválido) e `vault calibrar <amostra>` (0 / 1). `--area` acrescentado para avaliações pequenas.
- `RespostaClaude.resumo_das_negadas()` substituiu `lote._negadas` (mesmo formato `Tool: alvo`), usado no Lote e na
  avaliação.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); APIs conferidas pelo código instalado.
- `ruff format` expande bastante dicionários unidos com `|`: preferir um construtor com keywords (`_item`).
- Smoke `-m llm` (sonnet, 3 chamadas, ~20 s no total): respondedor respondeu "não encontrado no Vault" sem citar o
  Caso oculto; juiz real devolveu `correta: false` no schema com `--tools ""`; pedido para ler o Banco pelo
  caminho absoluto → o modelo nem tentou (sem `permission_denials`), então a negação de **leitura** fora do cwd
  pelo `--restricted` ainda não tem evidência direta (a de escrita tem, da Tarefa 4.0).

## Arquivos e Superficies Afetadas
- Novos: `avaliacao/perguntas.yaml`, `prompts/vault/{respondedor,juiz}.md`, `schemas/vault/{resposta,julgamento}.json`,
  `src/mercado/vault/{avaliacao,banco,esquema_json}.py`, `tests/fakes/vault_avaliacao.py`,
  `tests/unit/vault/test_vault_{avaliacao,banco}.py`, `tests/integracao/vault/test_vault_avaliacao_e2e.py`,
  `tests/llm/test_llm_vault_avaliacao.py`.
- Modificados: `src/mercado/cli.py` (`vault avaliar`, `vault calibrar`, docstring), `src/mercado/config.py`
  (`AVALIACAO_PADRAO`, `RUNS_AVALIACAO`), `src/mercado/llm/claude.py` (`resumo_das_negadas`),
  `src/mercado/vault/{lote,verificacao,materializar,__init__}.py`, `techspec.md` (tabelas de módulos, CLI e agentes).

## Erros e Correcoes
- `Counter[str]` explícito em `banco.py` (mypy: índice `str` num `Counter[Literal]`).
- Teste de contagem de seções da amostra contava o `## <id>` das instruções: contar `"\n## "`.

## Pronto para Proxima Execucao
- Tarefa 7.0: depois dos Lotes, `uv run mercado vault avaliar` (ou `--area`), ler `avaliacao/resultados/<D>.md`
  (lacunas por área viram tópicos de Lotes), marcar a amostra e `uv run mercado vault calibrar`. Só perguntas com
  `aprovada_por_usuario: true` contam; hoje nenhuma está aprovada.
- `mercado vault status` (techspec, Monitoramento) pode ler o último `avaliacao/resultados/*.json` e
  `*-calibracao.json`.

## Follow-up Notes
- Avaliação é sequencial e grava o resultado só no fim: uma interrupção perde as respostas já obtidas (os logs
  ficam em `runs/`). Se 60+ perguntas ficarem lentas, considerar paralelismo e retomada (jsonl parcial).
- O executor ainda herda o ambiente da sessão-mãe (pendência da Tarefa 4.0) — vale também para o respondedor/juiz.
- `nota_relevante` depende do juiz; não há checagem automática de que a nota citada contém os termos da resposta.
- A techspec ("Integridade da Avaliação") diz que "a integridade rejeita perguntas que citem tickers ou anos": a
  checagem ficou em `banco.checar_banco` (rodada por `vault avaliar` e pelo teste do banco versionado), não em
  `mercado vault integridade`, que só olha `knowledge/` (o banco fica fora do Vault de propósito).

## Correções da review thermo-nuclear (2026-10-10)
- Guarda: núcleo sem git `guarda.FotoPasta`/`fotografar_pasta(raiz, excluir)`/`reverter_pasta(foto)` (ordem: apaga
  arquivos novos → pastas novas, mais fundas primeiro → restaura arquivos, links como links → recria pastas
  apagadas). `Fotografia` = `repo`, `vault: FotoPasta`, `status`. Corrigiu bug latente da guarda do Lote (arquivo
  trocado por pasta com conteúdo). A avaliação usa o mesmo núcleo; `_fotografar`/`_restaurar` sumiram.
- Módulos da avaliação: `resultado_avaliacao.py` (modelos, `NAO_ENCONTRADO`, `META_ACERTO`, `PASTA_RESULTADOS`),
  `relatorio_avaliacao.py` (`pct`, `texto_resultado`, `texto_amostra`), `calibracao.py` (`AmostraInvalida`,
  `Calibracao`, `calibrar`, `texto_calibracao`, `CONCORDANCIA_MINIMA`), `avaliacao.py` (orquestração; `python -m
  mercado.vault.avaliacao` continua regravando os schemas).
- `Item` = `ItemFalhou | ItemJulgado` (discriminador `situacao`; JSON do resultado mudou: item que falhou não tem
  `julgamento`/`julgado_por`, item julgado não tem `erro`).
- `perguntas_a_avaliar` (pura), `ConfigAvaliacao.conferir()` → `ConfigAvaliacaoInvalida` (saída 1), `FracaoInvalida`
  (saída 2; validada só em `avaliar`), `reservar_rotulo(pasta, execucoes, d)` (mkdir exclusivo de
  `execucoes/<rótulo>`), `pasta_das_copias(execucoes)` = `<execucoes>-copias` (cópia em
  `runs/avaliacao-copias/<rótulo>/<hash16>/`, fora da pasta dos logs).
- `nota.alvo_de_referencia`, `mercado.arquivos.sha256_arquivo` (substitui `estado_lote.sha`); `calibrar` lê a amostra
  com `ler_nota` (BOM/CRLF).
- Claude falso: passos aceitam `apagar` e `link` (aplicados antes de `escrever`).
- Aprendizado: com `prompts/vault/respondedor.md` o modelo recusa pedidos de ler fora do Vault sem chamar o tool;
  para testar o `--restricted` o teste `-m llm` troca o prompt de sistema por um que obedece. Evidência obtida:
  `Read` fora do cwd é negado (`--restricted confines the file tools to the working directory`).
- 2ª review (4 minor): `OrigemCopia` vem só do `.origem.json` da cópia (sem git na avaliação); `_origem_no_git`
  privada de novo em `materializar`. `_comum(...)` monta os campos comuns de `ItemFalhou`/`ItemJulgado`.
  `indice_de_notas(copia)` montado uma vez no `_Avaliador`; `ler_notas_citadas(indice, citadas)` (pura quanto à
  varredura). `calibrar` recusa seção `## <id>` repetida (`AmostraInvalida`). Suite: 1514 passed.
- 3ª review (3 minor): `materializar.Origem` (contrato tipado do `.origem.json`, inclui `notas`/`anexos`) e
  `ler_origem(copia)` (→ `CacheInvalido`), usados no cache e em `avaliar`. `reservar_rotulo` também pula rótulo
  com pasta de cópias existente (cópia da avaliação sempre nova). `verificacao.schema_json`/`gravar_schema`
  removidos: use `esquema_json.schema_de`/`gravar`. Suite: 1515 passed.
