# Verification Report — Task 8

## Etapa 0
Nenhum conflito detectado entre PRD, TechSpec e ADRs para a Tarefa 8. Dependências 6 e 7 estão `completed`.

## Pre-Change Signal
- git diff --stat baseline: árvore limpa no HEAD `5b07a3c` (commit da Tarefa 7.0), sem nada modificado ou novo.
- Test baseline: a suíte inteira de uma vez foi interrompida em 6% (todos passando até ali) porque o basetemp passou
  de 1,6 GB com o disco a 98%. Referência: a última execução completa (review da Tarefa 7.0, mesmo HEAD) deu
  6 failed, 3109 passed, 39 deselected. As 6 falhas são as conhecidas do Vault real (`VazamentoNaCopia`, pendência
  `[prd-analista #4]`).

## Execution Checklist
- [x] 8.1 Gerar o rascunho do prompt (`mercado analista rascunhar-prompt` → `prompts/analista/v001-rascunho.md`)
- [ ] 8.2 Aprovação pelo usuário e congelamento da v001 — reservado ao usuário (pendência `[prd-analista #8]`)
- [ ] 8.3 Rodada curta de calibração e confirmação do custo — reservado ao usuário e bloqueado (base não apta, Vault
      real, sem opção de sub-período). Estimativa provisória feita com 2 Decisões reais (pendência `[prd-analista #8]`)
- [ ] 8.4 Rodadas amostradas de Treino e Validação — reservado ao usuário e bloqueado (pendência `[prd-analista #8]`)
- [ ] 8.5 Linha de base no MEMORY — a Métrica-alvo ainda não existe; o MEMORY registra "ainda não medida"
- [x] 8.6 Rodar todos os testes
- [ ] v001 congelada com tag e aprovação registrada — usuário
- [ ] ≥ 98% de Decisões válidas nas Rodadas — sem Rodadas reais (o smoke deu 2/2 válidas na 1ª tentativa)
- [ ] Relatórios de Treino/Validação com referências — sem Rodadas reais
- [x] Testes de unidade: geração do rascunho (estrutura das seções), em `tests/unit/analista/test_analista_prompt.py`
- [x] Testes de integração: suíte completa verde fora das falhas conhecidas (ver abaixo). [ ] Rodadas reais — pendência
- [x] req: rascunho com papel e limites, processo macro → setor → ativo → instrumento → risco, revisão obrigatória,
      checklist por instrumento (IV, prazo, dividendos, liquidez), uso do Vault (MOCs, Regras com vigência) e do
      Snapshot (resumo primeiro), regras de resposta, seções `<!-- secao: <id> -->` com ids estáveis
- [ ] req: aprovação e `versao congelar v001` (sonnet/medium a confirmar) — usuário
- [~] req: Rodada curta com o Claude real — feito só o smoke (2 Decisões) com a estimativa registrada no MEMORY;
      a Rodada e a confirmação são do usuário
- [ ] req: Rodadas de Treino/Validação + Métrica-alvo — usuário

### Etapa 4b (integridade)
- O prompt não traz dados: nenhum ticker, data, ano nem número das Regras de risco (testado). Ele vale nos dois modos.
- Smoke real: scanner limpo, sem escrita nem permissão negada, Versão de rascunho em diretório temporário (nada em
  `versoes/`), sem ordem real nem credencial. Nenhuma leitura de dados nova (o código novo não lê base).

## Verification
VERIFICATION REPORT
-------------------
Claim: o código e os testes da Tarefa 8 (módulo do prompt, CLI e rascunho) funcionam sem regressão. A suíte
inteira passa, menos as 6 falhas que já existiam.
Command: `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/btc -o tmp_path_retention_policy=failed <bloco>`
para cada bloco: tests/unit, tests/integracao/{analista,backtest,rodada,snapshot,vault,llm}, tests/integracao/*.py,
tests/sanidade, tests/llm, tests/rede. Também `uv run ruff check .`, `uv run mypy src`, e
`uv run pytest -m llm tests/llm/test_llm_analista_prompt_v001.py -s`.
Exit code: 0 em todos os blocos, menos tests/integracao/vault (1, só as 6 falhas já existentes). Os blocos só de
marcadores (sanidade, llm, rede) saem com 5 porque nenhum teste é selecionado. ruff 0, mypy 0, smoke llm 0.
Output summary: 3137 passed, 6 failed, 40 deselected (2739 + 29 + 116 + 50 + 23 + 93 + 4 + 83). São 28 testes novos
em relação ao baseline (3109). As 6 falhas são test_vault_materializar_temporal::{test_propriedade_copia_nao_menciona_nota_oculta,
test_vault_real_materializa} e test_vault_nucleo_real::test_vault_real_em_cada_data_sem_caso_futuro[4 datas], com o
mesmo `VazamentoNaCopia` do baseline. Testes novos: 25 unitários e 3 de CLI. O smoke real passou: 1 Decisão válida
na 1ª tentativa, 8,9 s, US$ 0,0755. Uma 2ª Decisão manual em 2016-04-06 foi válida, com 1 Ordem, 13,5 s e US$ 0,0606.
Verdict: PASS (entregável de código e testes). As aprovações e Rodadas reais são pendências do usuário.

## Verification (correções da review thermo-nuclear da Tarefa 8.0)
VERIFICATION REPORT
-------------------
Claim: as 8 correções da review (M1, M2, m1–m6) foram aplicadas sem regressão. O texto do prompt tem uma só fonte, o
modelo `src/mercado/analista/prompts/v001.md`, que `rascunhar-prompt` copia sem sobrescrever. `conferir_prompt`
confere o conteúdo com os números do contrato vindos do código e roda sobre o modelo, `prompts/analista/*.md` e
`versoes/*/prompt.md`. O orçamento é `ORCAMENTO_PROMPT = ORCAMENTO_RESUMO // 2`, contado com `tokens_aprox`. Há um só
`RASCUNHO_V001_PADRAO`, e `congelar_versao` recusa prompt fora do contrato das seções.
Command: `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/bt -o tmp_path_retention_policy=failed <bloco>`
por bloco (o disco está a 98%): tests/unit; tests/integracao/{analista,rodada}; tests/integracao/backtest;
tests/integracao/snapshot; tests/integracao/llm; tests/integracao/vault; tests/integracao/test_*.py + tests/sanidade
+ tests/llm + tests/rede. Também `uv run ruff check .`, `uv run ruff format --check src tests`, `uv run mypy src`,
`uv build --wheel` (o wheel leva `mercado/analista/prompts/v001.md`) e
`uv run mercado analista rascunhar-prompt --help`.
Exit code: 0 em todos os blocos, menos tests/integracao/vault (1, só as 6 falhas já existentes). ruff 0, format 0,
mypy 0 (174 arquivos), build 0.
Output summary: 3146 passed, 6 failed, 40 deselected (2748 + 79 + 116 + 23 + 4 + 93 + 83). As 6 falhas são as mesmas
do baseline e não têm relação com esta mudança: `VazamentoNaCopia` ('drawdown', do Lote `risco-001` em revisão) em
test_vault_materializar_temporal::{test_propriedade_copia_nao_menciona_nota_oculta, test_vault_real_materializa} e
test_vault_nucleo_real::test_vault_real_em_cada_data_sem_caso_futuro[4 datas], pendência `[prd-analista #4]`, que
depende de o usuário aprovar o Lote. O rascunho `prompts/analista/v001-rascunho.md` é idêntico ao modelo e passa em
`conferir_prompt`. Nenhuma chamada `-m llm` nesta rodada: o smoke só passou a ler o modelo direto.
Verdict: PASS (código e testes). A aprovação do prompt, o congelamento e as Rodadas continuam pendências do usuário.

## Verification (correções da review thermo-nuclear da Tarefa 8.0, rodada 2)
VERIFICATION REPORT
-------------------
Claim: os 5 menores da rodada 2 (m1–m5) foram aplicados sem regressão. m4: `conferir_prompt` confere só os
invariantes que vêm do código (vale para toda Versão, inclusive `versoes/*/prompt.md`), e as frases fixas da redação
da v001 passaram para um teste (`_FRASES_V001`/`_problemas_da_redacao_v001`) que roda só sobre o modelo e
`prompts/analista/*.md`; um teste prova que um prompt reescrito pelo revisor passa em `conferir_prompt`. m1:
`rascunho_v001()` apagada (CLI e fixture leem `MODELO_V001`). m2: `PROMPTS_ANALISTA` apagada. m3: a guarda do prompt
vazio de `congelar_versao` foi removida (o `ler_secoes` recusa). m5: `memory/MEMORY.md` atualizado.
Command: `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/bt -o tmp_path_retention_policy=failed <bloco>`
por bloco (disco a 97%): tests/unit; tests/integracao/{analista,backtest,rodada,snapshot,vault,llm};
tests/integracao/*.py; tests/sanidade, tests/llm, tests/rede (nada selecionado por padrão). Também
`uv run ruff check .`, `uv run ruff format --check src tests`, `uv run mypy src` e
`diff src/mercado/analista/prompts/v001.md prompts/analista/v001-rascunho.md`.
Exit code: 0 em todos os blocos, menos tests/integracao/vault (1, só as 6 falhas já existentes). ruff 0, format 0
(403 arquivos), mypy 0 (174 arquivos), diff 0 (idênticos).
Output summary: 3151 passed, 6 failed (2753 + 29 + 116 + 50 + 23 + 93 + 4 + 83). São 5 testes a mais que a rodada
anterior (o parametrizado da redação sobre modelo e rascunho, 4 mutações da redação e o da redação reescrita, menos
as 2 mutações que saíram do teste de `conferir_prompt`). As 6 falhas são as mesmas do baseline, sem relação com esta
mudança: `VazamentoNaCopia` ('drawdown', do Lote `risco-001` em revisão) em
test_vault_materializar_temporal::{test_propriedade_copia_nao_menciona_nota_oculta, test_vault_real_materializa} e
test_vault_nucleo_real::test_vault_real_em_cada_data_sem_caso_futuro[4 datas], pendência `[prd-analista #4]` (depende
de o usuário aprovar ou rejeitar o Lote). Nenhuma chamada `-m llm`/`-m rede`.
Verdict: PASS (código e testes desta task). A suíte só fica 100% verde depois da decisão do usuário sobre o Lote
`risco-001`; a aprovação do prompt, o congelamento e as Rodadas continuam pendências do usuário.

## Verification (correções da review thermo-nuclear da Tarefa 8.0, rodada 3)
VERIFICATION REPORT
-------------------
Claim: os 5 menores da rodada 3 (n1–n5) foram aplicados sem regressão. n1: em `conferir_prompt`, a checagem de IV
nos checklists das opções usa a tabela `_TEMAS_DE_OPCOES` (regex no texto original da seção,
`\bIV\b|(?i:vol(?:atilidade)? impl[ií]cita)`), no lugar de `"iv" in s.lower()`. Trocar todo `\bIV\b` do modelo por
"volatilidade" agora acusa travas, venda coberta e put coberta (antes só travas). Há também a mutação nova
`re.sub(r"\bIV\b", "vol", t)` → "não cobre IV". n2: `sem_checklist` foi removido de `conferir_prompt` e
`_SECOES_DE_OPCOES` passou a ser derivado de `CHECKLIST_DO_INSTRUMENTO`. n3: `MEMORY.md` (Handoff e entrada da 8.0)
e o Follow-up de `memory/task_8.md` foram corrigidos, e `PENDENCIAS.md` ganhou um item que corrige a parte (b). n4:
removida a tautologia do teste. n5: novo `mercado analista conferir-prompt <arquivo>` (0 ok, 2 problemas, 1 ilegível)
com teste de integração.
Command: `uv run pytest -q -p no:cacheprovider --basetemp=<scratchpad>/bt -o tmp_path_retention_policy=failed`
(suíte inteira), `uv run ruff check .`, `uv run ruff format --check src tests`, `uv run mypy src`.
Exit code: pytest com 6 falhas (as já existentes), ruff 0, format 0 (403 arquivos), mypy 0 (174 arquivos).
Output summary: 3153 passed, 6 failed, 40 deselected em 909 s. São 2 testes a mais que a rodada 2 (a mutação de IV
e o teste da CLI `conferir-prompt`). As 6 falhas são as mesmas do baseline e não têm relação com esta mudança:
`VazamentoNaCopia` ('drawdown', do Lote `risco-001` em revisão) em
test_vault_materializar_temporal::{test_propriedade_copia_nao_menciona_nota_oculta, test_vault_real_materializa} e
test_vault_nucleo_real::test_vault_real_em_cada_data_sem_caso_futuro[4 datas]. Elas dependem da pendência
`[prd-analista #4]` (o usuário aprovar ou rejeitar o Lote). Nenhuma chamada `-m llm`/`-m rede`.
Verdict: PASS (código e testes desta task). A suíte só fica 100% verde depois da decisão do usuário sobre o Lote
`risco-001`. A aprovação do prompt, o congelamento e as Rodadas continuam pendências do usuário.
