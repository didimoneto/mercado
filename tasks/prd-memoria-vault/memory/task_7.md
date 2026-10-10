# Memoria da Tarefa: task_7.md

## Snapshot do Objetivo
Núcleo v1 do Vault (~150 notas aprovadas, ≥ 8 por área com MOC, integridade zerada, Banco ≥ 90% e concordância do
juiz ≥ 90%). Execução autônoma: entregues as listas de tópicos em rascunho, o código para validá-las e pedir os
Lotes, a medição do progresso e os testes; **0 Lotes rodados, 0 notas aprovadas** (tudo isso é do usuário).

## Decisoes Importantes
- Listas de tópicos em `knowledge/_config/topicos.yaml` (`_config/` não é nota e nunca vai à cópia; a lista traz
  os nomes de todos os Casos planejados, então fora da cópia é obrigatório). Formato em `vault/topicos.py`:
  `areas.<area>.{aprovada_por_usuario, topicos[{nome, tipo: conceito|regra|setor, escopo}]}` e
  `casos.{aprovada_por_usuario, area_do_lote, topicos[{nome, area, data_conhecimento, escopo}]}`.
- Um tópico = uma nota futura (nome kebab = nome da nota). Regras que mudaram: um tópico por versão.
- Checks críticos: `area-ausente`, `quantidade-de-topicos` (8–20; Casos ≥ 1), `area-sem-regra` (tributacao,
  b3-regras), `topico-duplicado`, `nome-reservado` (`00-mapa`, `mapa-*`), `ano-no-topico` (nome de
  conceito/regra/setor e escopo de conceito/setor), `ticker-no-topico` (conceito/regra/setor), `ponto-e-virgula`
  (quebraria `--topicos`). Alerta: `lista-nao-aprovada`.
- Item do pedido: `"<nome> (<tipo>): <escopo>"`; Caso: `"<nome> (caso de <area>, conhecido em <data> — confirmar):
  <escopo>"`. `comando_do_lote(listas, chave, feitos=)` usa `shlex.quote`; `feitos` = nomes já no Vault (Lotes de
  lacunas pegam só os pendentes).
- Lote de Casos é pedido na área `macro` (`area_do_lote`): `mercado vault lote` só aceita as 12 áreas; o destino
  `casos/` vem do `tipo: caso`.
- RF-07 **não** é imposto no código do `vault lote` (só processo + alerta no `vault topicos`): impor quebraria os
  testes do Lote com Vaults temporários e é decisão do usuário (PENDENCIAS).
- `vault/nucleo.py`: `progresso(vault)` conta conceito/regra/setor aprovados por `area`, Casos, total (aprovadas
  menos moc/licao/diario), notas fora do mapa da área/`mapa-casos`, não aprovadas fora do staging e inválidas;
  `faltas()` vazio = meta. `META_NOTAS = 150` (PRD diz "~150": usado como corte estrito; ajustável).
- Não implementado `mercado vault status` (follow-up da 5.0); o `vault topicos` mostra o progresso do núcleo.
- Novo marcador pytest `nucleo` (fora do `addopts`): `tests/integracao/vault/test_vault_nucleo_metas.py` é o
  portão de aceitação da tarefa sobre o `knowledge/` real e falha de propósito até a meta.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); APIs conferidas pelo código instalado.
- Basename de teste repetido entre `tests/unit` e `tests/integracao` quebra a coleta (sem `__init__.py`):
  `test_vault_nucleo.py` (unit) + `test_vault_nucleo_real.py` / `test_vault_nucleo_metas.py` (integração).
- A cópia materializada não tem `lote`/`status`/`confianca`: `validar_nota` falha nela; ler o frontmatter cru
  (`nota.meta["data_conhecimento"]`).
- `vault lote` exige repo limpo e esta execução não commita: nenhum Lote real (nem smoke) foi possível.

## Arquivos e Superficies Afetadas
- Novos: `knowledge/_config/topicos.yaml`, `src/mercado/vault/{topicos,nucleo}.py`,
  `tests/unit/vault/test_vault_{topicos,nucleo}.py`, `tests/integracao/vault/test_vault_nucleo_{real,metas}.py`.
- Modificados: `src/mercado/cli.py` (`vault topicos`, docstring de saídas), `pyproject.toml` (marcador `nucleo`),
  `tasks/prd-memoria-vault/techspec.md` (módulos, CLI, portão).

## Erros e Correcoes
- Dados de teste com ";" no escopo do Caso caíram no próprio check `ponto-e-virgula` → texto corrigido.
- mypy: `t.tipo` em `Topico | TopicoCaso` → retorno antecipado para `TopicoCaso`.

## Pronto para Proxima Execucao
- Fluxo do usuário: revisar `knowledge/_config/topicos.yaml` → `aprovada_por_usuario: true` → commit →
  `uv run mercado vault topicos` (imprime o comando do Lote) → rodar → revisar `relatorio.md` → `aprovar` →
  integridade a cada 3 Lotes → no fim `vault avaliar`, marcar amostra, `vault calibrar`, `uv run pytest -m nucleo`.
- Ao registrar cada Lote, preencher a tabela "Núcleo v1 — métricas" do `MEMORY.md`.

## Follow-up Notes
- Impor RF-07 no `mercado vault lote` (recusar área com lista não aprovada quando `_config/topicos.yaml` existe).
- `mercado vault status` (techspec, Monitoramento) continua sem implementação.
- Tempo de revisão por Lote não é medido pelo código (o `estado.json` tem o fim do relatório e o commit do
  `aprovar` tem a hora: daria para calcular a diferença automaticamente).
- O prompt do curador v001 não diz explicitamente para usar o `nome` do tópico como nome da nota; vale conferir
  no primeiro Lote (o `vault topicos` conta como feito só o que tem o mesmo nome).
- `CONTEXT.md` não ganhou o termo "Lista de tópicos" (glossário de domínio: decisão do usuário).

## Rodada 2 — correções da review (7_task_review.md)
- `topicos.py`: modelo único `Lote` + `ListasDeTopicos.lotes()` (dict ordenado: 12 áreas, depois `casos`). API
  pública agora: `lotes()[chave].pendentes(feitos)` / `.comando(feitos)`, `Topico.texto()` / `TopicoCaso.texto()`.
  Saíram `topicos_do_lote`, `lista_aprovada`, `area_do_lote`, `pendentes`, `comando_do_lote`, `texto_do_topico`.
- `ARQUIVO_TOPICOS` é relativo à raiz do Vault; `carregar_topicos(arquivo=None, *, raiz=VAULT_PADRAO)`.
- Acima de 20 tópicos numa área = alerta `topicos-demais` (Lotes de lacunas); abaixo de 8 segue crítico. O portão
  `test_listas_de_topicos_aprovadas` exige sem crítico + todas as listas aprovadas.
- `nucleo.py`: `ProgressoArea` tem `rotulo`, `minimo` e `faltas()` (fonte única; `completa = not faltas()`);
  `Progresso.casos` é um `ProgressoArea` (`mapa-casos` ausente vira falta própria). `casos_fora_do_mapa` saiu.
  Com mapa ausente, a falta é só "sem mapa-X" (não repete "fora do mapa").
- Testes: um por comportamento (saiu o 2015 avulso); "hoje" = `date.today()` com `calendario=None` justificado;
  `--topicos` via `partes.index`; última avaliação do portão escolhida pelo rótulo (`d`, sufixo `-N`).
- `tasks.md`: 7.0 marcado "código pronto; meta pendente do usuário".
- Suíte: 1577 passed; ruff/mypy limpos.

## Rodada 3 — correções da segunda review
- `topicos.py`: `Lote` virou `PedidoDeLote` e `ListasDeTopicos.lotes()` (dict) virou `ListasDeTopicos.pedidos()`
  (tupla, 12 áreas na ordem do arquivo e depois `casos`). Para achar uma lista pela chave:
  `next(p for p in listas.pedidos() if p.chave == chave)`. "Lote" fica reservado ao Lote de curadoria (`lote.py`).
- CLI `vault topicos`: o bloco final é `Núcleo v1:` + faltas (ou `Núcleo v1: meta atingida`); o total sai uma vez
  só, como a primeira falta de `Progresso.faltas()`. `META_NOTAS` não é mais importado na CLI.
- `avaliacao.py`: `rotulo_da_avaliacao(d, n)` é a fonte única do formato `<D>` / `<D>-N` (o `reservar_rotulo` usa)
  e `ordem_do_rotulo(rotulo, d)` é o inverso (ValueError fora do formato); o portão `-m nucleo` ordena as
  avaliações por `(d, ordem_do_rotulo)`.
- `7_task.md` com `status: completed` e subtarefas abertas: mantido (convenção do orquestrador); a meta segue nas
  pendências `[memoria-vault #7]`.
- Suíte: 1578 passed; ruff/mypy limpos.

## Rodada 4 — correções da terceira review
- `avaliacao.ordem_do_rotulo`: só a ida e volta por `rotulo_da_avaliacao` valida o rótulo; os dígitos do sufixo
  passam por `isascii() and isdecimal()` antes do `int` (sem "²"/"٣" escapando com outra mensagem). Um único
  ValueError "não é de uma avaliação com D = ...".
- `test_vault_nucleo_real.test_cli_topicos_no_vault_real`: conta exata do total (1 se `progresso(...).total <
  META_NOTAS`, senão 0).
- Suíte: 1578 passed; ruff/mypy limpos.
