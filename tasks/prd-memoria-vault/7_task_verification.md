# Verification Report — Task 7

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado. PRD ("Objetivos", F2/RF-06–07, F6/RF-17–19, F8/RF-22–23) e techspec ("Sequenciamento",
item 7; "Abordagem de Testes", sanidade depois do núcleo v1) concordam; ADR 0008/0009 respeitados (Casos só em
`casos/` com `data_conhecimento`; cópia filtrada por D). Dependências 5.0 e 6.0: `completed` (`[x]` no tasks.md).
A 6.0 deixou o Banco de perguntas com 0 perguntas aprovadas: é pendência do usuário, não conflito.

## Escopo desta execução (autônoma)
A tarefa é, em essência, trabalho com o usuário: listas de tópicos aprovadas por ele, ~13 Lotes reais revisados e
aprovados por ele, Banco aprovado por ele, avaliação real e calibração com a marcação dele. Nada disso pode ser
decidido nesta execução (regras de autonomia) e nenhum Lote real pode rodar: `mercado vault lote` exige o
repositório limpo fora de `_lotes/` e esta execução não pode commitar; além disso o RF-07 proíbe Lote antes da
aprovação da lista. Entregue: o rascunho das listas, o código para validá-las e para pedir cada Lote, a medição do
progresso do núcleo, os testes de integração pedidos (com Casos sintéticos nas datas planejadas) e o portão de
aceitação `-m nucleo`.

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (HEAD `68269b5`, Tarefa 6.0); só a troca `pending → in_progress` do
  frontmatter de `7_task.md` depois do baseline.
- Test baseline: `uv run pytest -q` → 1515 passed, 17 deselected, 0 failed (274 s).

## Execution Checklist
1. [~] 7.1 Listas de tópicos das 12 áreas aprovadas pelo usuário — **rascunho** em `knowledge/_config/topicos.yaml`
   (156 tópicos nas 12 áreas, 11–16 cada, mais 14 Casos de 2010 a 2025), validado por `checar_topicos` (sem
   problema crítico; 13 alertas `lista-nao-aprovada`). Aprovação = usuário (PENDENCIAS `[memoria-vault #7]`).
2. [ ] 7.2 Lotes das áreas núcleo — não rodados (dependem de 7.1 aprovada, prompts v001 aprovados e de commits
   entre Lotes). Comandos prontos em `uv run mercado vault topicos`.
3. [ ] 7.3 Lotes das áreas extras — idem.
4. [~] 7.4 Casos históricos datados (lote próprio) — lista de 14 Casos (área ilustrada + data candidata, pedidos
   na área `macro`); Lote não rodado.
5. [~] 7.5 Integridade zerada e MOCs completos — `mercado vault integridade` no Vault real: "nenhum problema"
   (exit 0); `nucleo.progresso` mede MOCs completos (nota aprovada fora do mapa = falta). Com 0 notas, trivial.
6. [ ] 7.6 Avaliação final + calibração do juiz + lotes de lacunas — depende do Vault e do Banco aprovados;
   portão automatizado em `tests/integracao/vault/test_vault_nucleo_metas.py` (`-m nucleo`).
7. [x] 7.7 Rodar todos os testes — 1575 passed, 24 deselected.
8. [ ] Critério: ~150 notas aprovadas; cada área com ≥ 8 notas e MOC — **0 de 150** (depende do usuário).
9. [x] Critério: `mercado vault integridade` sem erros — exit 0, "nenhum problema" (Vault atual, só mapas).
10. [ ] Critério: Banco ≥ 90% de acerto e concordância do juiz ≥ 90% — não medido (0 perguntas aprovadas).
11. [x] Critério: materializar em uma D de 2015 não mostra Caso posterior — `test_materializar_em_2015_nao_mostra_caso_posterior`
    (Vault real + os 14 Casos planejados, sintéticos, nas datas candidatas) e, no Vault real, parametrizado em 4 Ds.
12. [x] Testes de unidade: suíte existente continua verde — 1515 → 1575 passed, 0 failed (nenhum Lote foi feito,
    então "depois de cada lote" vale para esta execução única).
13. [x] Testes de integração: integridade sobre o Vault real (`test_vault_integridade_cli.py::test_vault_real_esta_integro`
    e o portão `-m nucleo`); materialização em 2012, 2015, 2020 e hoje (`test_vault_nucleo_real.py`, Vault real
    com e sem os Casos planejados); avaliação final: portão `-m nucleo` (a avaliação com o Claude falso já é
    coberta pelo e2e da 6.0).
14. [~] Req: lista de 8–20 tópicos por área aprovada antes do primeiro Lote, com notas de regra com vigência para
    tributação e B3 — rascunho com 16 tópicos de regra em tributação e 10 em b3-regras (uma nota por versão onde a
    regra mudou: D+3/D+2, vencimento segunda/sexta, isenção de FII com requisitos anteriores/atuais, dividendos
    isentos/retenção); `area-sem-regra` é crítico. Aprovação pendente.
15. [ ] Req: rodar os Lotes sempre com o usuário aprovando — não aprovado nada em nome do usuário (0 Lotes).
16. [x] Req: Casos só em `casos/` com `data_conhecimento` — a lista de Casos exige `data_conhecimento` e área do
    núcleo; o destino `casos/` já é garantido por `incorporar` (5.0).
17. [ ] Req: integridade a cada 3 Lotes — instrução em PENDENCIAS (0 Lotes).
18. [ ] Req: `avaliar`, amostra, `calibrar`, lotes de lacunas — instrução em PENDENCIAS; `vault topicos` lista os
    tópicos que ainda não viraram nota (Lotes de lacunas).
19. [x] Req: registrar no `memory/MEMORY.md` lotes, tempo de revisão, divergências, avaliação e concordância —
    seção "Núcleo v1 — métricas" com os valores atuais (0 Lotes, não medidos) e o que preencher a cada Lote.

## Etapa 4b — Integridade e segurança
- [x] Leitura de dados por D: nada novo lê Parquet/DuckDB; o Vault em D só via `materializar`.
- [x] Nenhum Caso futuro na cópia: a lista de tópicos (com os nomes de todos os Casos planejados) fica em
  `_config/`, que o leitor ignora e a cópia nunca leva (teste: `_config` ausente da cópia e nenhum nome de Caso
  oculto no texto da cópia em 2012, 2015, 2020 e hoje).
- [x] Teste/Paper trading fora do alcance: não se aplica.
- [x] Arquivos baixados: não se aplica (`yaml.safe_load` no arquivo local).
- [x] Agentes: nenhum agente novo nem chamada real nesta tarefa.
- [x] Sem credenciais em código, config ou log.
- [x] Sem corretora/ordens.
- [x] Regras de mercado: as listas só nomeiam tópicos de regra; nenhuma regra codificada fora de `mercado.regras`.
- [x] Determinismo: `vault topicos` não grava nada; testes não dependem do relógio, salvo a D "hoje" (último dia
  útil, `calendario=None`).

## Verification
VERIFICATION REPORT
-------------------
Claim: o entregável de código e testes desta execução está pronto e sem regressão — `mercado.vault.topicos`
(listas de tópicos, validação, comando do Lote), `mercado.vault.nucleo` (progresso do núcleo v1), CLI
`mercado vault topicos`, rascunho `knowledge/_config/topicos.yaml` válido, testes de integração de
materialização em 2012/2015/2020/hoje e portão `-m nucleo`; o Vault real passa na integridade.
NÃO reivindicado: as metas do núcleo v1 (0 de ~150 notas aprovadas, 0 Lotes, Banco e avaliação não aprovados).
Command: `uv run pytest -q` ; `uv run mercado vault integridade` ; `uv run ruff check src tests` ;
`uv run ruff format --check src tests` ; `uv run mypy` ; `uv run pytest -q -m nucleo` (esperado falhar)
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 1 (esperado)
Output summary: `1575 passed, 24 deselected in 269.83s`; integridade "nenhum problema"; ruff/mypy limpos
("Success: no issues found in 74 source files"); `-m nucleo`: 1 passed (integridade), 6 failed com as mensagens
esperadas (listas não aprovadas, 0 de 150 notas, nenhum Caso em 2015, Banco sem aprovadas, sem resultado de
avaliação nem calibração).
Verdict: PASS (para o entregável de código/testes; as metas do núcleo v1 ficam com o usuário)

## Critérios de Sucesso da task não atingidos — dependem do usuário
- 0 de ~150 notas aprovadas; nenhuma área com ≥ 8 notas.
- Banco de perguntas: 0 de 72 aprovadas; avaliação final e concordância do juiz não medidas.
- Portão: `uv run pytest -m nucleo` passa por inteiro quando a meta estiver atingida.

## Verification — Rodada 2 (correções da review thermo-nuclear)
VERIFICATION REPORT
-------------------
Claim: todas as correções da `7_task_review.md` (M1, M2, m1–m7) aplicadas sem regressão.
- M1: `topicos.Lote` (dataclass frozen: `chave`, `area_do_lote`, `aprovada`, `topicos`, `pendentes(feitos)`,
  `comando(feitos)`) e `ListasDeTopicos.lotes()` (12 áreas + Casos). `checar_topicos` e a CLI `vault topicos`
  percorrem `lotes().values()`. Removidos `topicos_do_lote`, `lista_aprovada`, `area_do_lote`, `pendentes`,
  `comando_do_lote`, `texto_do_topico`, `_todos` e os dois `cast`. `Topico.texto()` / `TopicoCaso.texto()` e
  `campos_atemporais()` tiram os `isinstance`.
- M2: `tasks.md` marca "código pronto; meta pendente do usuário (portão `uv run pytest -m nucleo`)".
- m1: `ProgressoArea.faltas()` é o predicado único (`completa = not faltas()`); `Progresso.faltas()` agrega.
- m2: `ARQUIVO_TOPICOS = Path("_config") / "topicos.yaml"` (relativo); `carregar_topicos(arquivo=None, *, raiz=)`;
  a CLI usa a constante.
- m3: mais de `MAX_TOPICOS` vira alerta `topicos-demais`; menos de 8 continua crítico. O portão passa a exigir
  "sem crítico + todas as listas aprovadas" (não "nenhum problema"), para o alerta não quebrá-lo.
- m5: `Progresso.casos` é um `ProgressoArea` (sem mínimo): sem `mapa-casos` vira a falta "casos: sem mapa-casos",
  haja Casos ou não.
- m4/m6: saiu o teste de 2015 avulso (subconjunto do parametrizado); no portão ficou só "há Casos visíveis em
  2015". Saiu `_ultimo_dia_util`; `calendario=None` justificado em comentário (o teste é de visibilidade em D, não
  de calendário); `--topicos` localizado por `partes.index`.
- m7: o portão escolhe a última avaliação pelo rótulo gravado (`d` e sufixo `-N`), não pelo mtime.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ;
`uv run mypy` ; `uv run mercado vault integridade` ; `uv run pytest -q -m nucleo` (esperado falhar)
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 1 (esperado)
Output summary: `1577 passed, 24 deselected in 272.95s`; ruff "All checks passed!", "197 files already
formatted"; mypy "Success: no issues found in 74 source files"; integridade "nenhum problema"; `-m nucleo`:
1 passed (integridade), 6 failed com as mensagens esperadas (listas não aprovadas, 0 de 150 notas, nenhum Caso
em 2015, Banco sem aprovadas, sem resultado de avaliação nem calibração).
Verdict: PASS (para o entregável de código/testes; as metas do núcleo v1 continuam com o usuário)

## Verification — Rodada 3 (correções da segunda review thermo-nuclear: m1–m4)
VERIFICATION REPORT
-------------------
Claim: as quatro correções da segunda review aplicadas sem regressão.
- m1: `topicos.Lote` → `PedidoDeLote` (não colide com "Lote de curadoria": uma lista gera o primeiro Lote e os de
  lacunas); `ListasDeTopicos.lotes() -> dict` → `ListasDeTopicos.pedidos() -> tuple[PedidoDeLote, ...]` (a chave
  do dict repetia `chave` e só `.values()` era usado). `checar_topicos`, a CLI `vault topicos`, o portão, os testes
  e a techspec atualizados.
- m2: `vault topicos` não repete o total: imprime `Núcleo v1:` seguido das faltas (a primeira é "N de 150 notas
  aprovadas"), ou `Núcleo v1: meta atingida`. Teste de integração confere que o total aparece uma vez só.
- m3: o formato do rótulo da avaliação está num lugar só, `avaliacao.rotulo_da_avaliacao(d, n)` (usado por
  `reservar_rotulo`), com o inverso `avaliacao.ordem_do_rotulo(rotulo, d)` (ValueError para rótulo fora do
  formato, em vez do `int(sufixo)` frágil); o portão usa `ordem_do_rotulo`. Teste unitário de ida e volta e de
  rótulos inválidos (`-1`, `-02`, `-x`, sem hífen, outra data).
- m4: sem mudança de código (como a própria review pede): `tasks.md` e os itens `[memoria-vault #7]` de
  `tasks/PENDENCIAS.md` já dizem que a meta fica com o usuário e é atingida quando `uv run pytest -m nucleo` passa.
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ;
`uv run mypy` ; `uv run mercado vault topicos` ; `uv run pytest -q -m nucleo` (esperado falhar)
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 1 (esperado)
Output summary: `1578 passed, 24 deselected in 274.87s`; ruff "All checks passed!", "197 files already
formatted"; mypy "Success: no issues found in 74 source files"; `vault topicos` termina com "Núcleo v1:" e
"- 0 de 150 notas aprovadas" uma vez só; `-m nucleo`: 1 passed (integridade), 6 failed com as mensagens esperadas
(listas não aprovadas, 0 de 150 notas, nenhum Caso em 2015, Banco sem aprovadas, sem resultado de avaliação nem
calibração).
Verdict: PASS (para o entregável de código/testes; as metas do núcleo v1 continuam com o usuário)

## Verification — Rodada 4 (correções da terceira review thermo-nuclear: 2 minor)
VERIFICATION REPORT
-------------------
Claim: as duas correções da terceira review aplicadas sem regressão.
- `avaliacao.ordem_do_rotulo`: sem a checagem dupla do sufixo. Sufixo vazio → 1; senão os dígitos após o hífen só
  viram `n` se `isascii()` e `isdecimal()` (barra "²", "٣", que antes faziam `int` lançar ValueError com outra
  mensagem) e a ida e volta `rotulo_da_avaliacao(d, n) == rotulo` decide sozinha; qualquer outro caso levanta o
  único ValueError "não é de uma avaliação". Teste unitário ampliado com `-`, `-0`, `-²`, `-٣`, `x3`.
- `test_cli_topicos_no_vault_real`: a contagem de "de 150 notas aprovadas" é exata: `== 1` enquanto
  `progresso(carregar_vault(VAULT_PADRAO)).total < META_NOTAS`, `== 0` com a meta atingida (antes `<= 1` passava
  também com 0).
Command: `uv run pytest -q` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy src`
Exit code: 0 ; 0 ; 0 ; 0
Output summary: `1578 passed, 24 deselected in 272.39s`; ruff "All checks passed!", "197 files already formatted";
mypy "Success: no issues found in 74 source files".
Verdict: PASS (para o entregável de código/testes; as metas do núcleo v1 continuam com o usuário)
