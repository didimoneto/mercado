# Memoria da Tarefa: task_8.md

## Snapshot do Objetivo
Rascunhar o prompt de sistema da v001 (`mercado analista rascunhar-prompt` → `prompts/analista/v001-rascunho.md`,
com seções marcadas para o revisor), e depois — com a aprovação do usuário — congelar a v001 e rodar a linha de base
(Treino e Validação contra as Estratégias de referência). Nesta execução autônoma só a parte de código/rascunho e o
smoke real foram feitos; aprovação, congelamento e Rodadas reais ficaram como pendências do usuário.

## Decisoes Importantes
- **`mercado.analista.prompt`**: o rascunho como dados (`_SECOES_V001`: id, título, corpo), `rascunho_v001()`
  (determinístico, confere o próprio contrato), `IDS_V001`, e o contrato das seções para o PRD `revisor`:
  `ler_secoes(texto) -> PromptSecionado(preambulo, secoes)` / `montar(p)` (ida e volta exata, `SecaoPrompt.texto` =
  texto bruto do marcador até a próxima seção), `marcador(id)`, `PromptInvalido`. Regras: linha exatamente
  `<!-- secao: <id> -->` seguida de `## título`; ids kebab-case ASCII únicos; todo `## ` precisa do marcador logo
  antes; marcador malformado (`<!--secao`, `seção`, maiúsculas) é recusado.
- **Ids da v001** (estáveis; o título pode mudar): `papel`, `snapshot`, `vault`, `processo`, `revisao-carteira`,
  `checklist-acao`, `checklist-call-put`, `checklist-travas`, `checklist-venda-coberta`, `checklist-put-coberta`,
  `risco`, `resposta`.
- **Sem números das Regras de risco no prompt**: os limites aparecem no Snapshot (`carteira.md`, "Regras de risco e
  margens", vindos do `risco.yaml` da Versão). O revisor pode editar o risco sem deixar o prompt desatualizado. Teste
  garante: sem `%`, sem forma de ticker, sem ano/data (o prompt vale nos dois modos e em qualquer D).
- **Teste de deriva do schema**: `test_regras_de_resposta_citam_todos_os_campos_da_decisao` exige que a seção
  `resposta` cite cada campo de `Decisao`/`OperacaoNova`/`RevisaoPosicao` — mudar o schema sem mudar o prompt quebra.
- CLI `rascunhar-prompt [--destino]`: nunca sobrescreve (2 se existe; o usuário pode ter editado), 1 em erro de
  gravação. `PROMPTS_ANALISTA` em `mercado.config`.
- Orçamento do prompt: ≤ 4000 tokens (chars/3; hoje ~3,9k). Vai em toda Decisão via `--append-system-prompt-file`.
- Não criei `versoes/v001/`: o id v001 fica para o usuário (`versao nova --prompt ...`). O smoke usa `versoes/` em
  diretório temporário.

## Aprendizados
- Context7 indisponível (ToolSearch sem resultado): nenhuma lib nova; APIs do projeto conferidas por leitura.
- Smoke real com o rascunho (sonnet/medium, Vault das fixtures, Conta vazia, base não apta):
  - 2015-06-10: válida na 1ª, 0 Ordens (mercado em queda, Selic alta), 8,9 s, US$ 0,0755, leu só `resumo.md`;
  - 2016-04-06: válida na 1ª, 1 Ordem (ação), 13,5 s, US$ 0,0606, leu `resumo.md` + 1 `ativos/<T>.md`.
  - Estimativa otimista (Claude só): Treino ~200 × ~US$ 0,07 ≈ US$ 14 e ~40 min; Validação ~75 ≈ US$ 5 e ~15 min.
    Com carteira cheia, Vault real e mais leituras deve subir 2–3×; e o plano estava a 82% da janela semanal (Tarefa 4).
  - Observado: o analista citou a invalidação além do stop (stop 26,00, invalidação ~25,5) → o rascunho ganhou a regra
    "invalidação de preço vem antes do stop ou junto". E notou "Setores n/d" (FCA só desde 2018).
- A suíte inteira não cabe no disco (98%, ~4 GB livres): rodar em blocos com `--basetemp` próprio apagado a cada
  bloco (`tmp_path_retention_policy=failed`). O basetemp da execução inteira passa de 1,6 GB em 6%.

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/analista/prompt.py`, `prompts/analista/v001-rascunho.md` (gerado),
  `tests/unit/analista/test_analista_prompt.py`, `tests/integracao/analista/test_analista_prompt_cli.py`,
  `tests/llm/test_llm_analista_prompt_v001.py` (`-m llm`, 1–2 chamadas).
- Modificados: `src/mercado/cli_analista.py` (comando `rascunhar-prompt`), `src/mercado/config.py`
  (`PROMPTS_ANALISTA`).

## Erros e Correcoes
- Primeira versão dos testes: última seção termina com um só `\n` (não `\n\n`) e a seção `resposta` não citava
  `acao`/`justificativa` — corrigido no prompt; o teste aceita `` `versao: 1` `` como citação do campo.
- A execução da suíte inteira de uma vez foi interrompida (basetemp crescendo com o disco a 98%) e refeita em blocos.

## Pronto para Proxima Execucao
- Usuário: revisar/editar `prompts/analista/v001-rascunho.md`, depois `uv run mercado analista versao nova --prompt
  prompts/analista/v001-rascunho.md` (sonnet/medium por padrão) e `uv run mercado analista versao congelar v001`.
- Depois (com base apta e Vault real materializando): Rodadas `uv run mercado rodada rodar --versao v001 --split
  treino` e `--split validacao`; registrar a Métrica-alvo da v001 (Validação) e a taxa de validade no MEMORY.
- PRD `revisor`: editar o prompt só por `analista.prompt.ler_secoes`/`montar` (substituir `SecaoPrompt.texto` de um
  id, ou acrescentar uma seção nova com `marcador(id)` + `## título`), e conferir com `ler_secoes` antes de gravar.

## Follow-up Notes
- (Resolvido na review thermo-nuclear, m7) `versao congelar` confere o contrato das seções (`ler_secoes`) do
  `prompt.md` e recusa (saída 2) um prompt fora dele; `nova_versao` segue aceitando prompt livre.
- `mercado rodada rodar` não tem como limitar a Rodada a um sub-período (a "Rodada curta de um trimestre do Treino"
  da techspec): ou uma opção `--ate`, ou a calibração por algumas `mercado analista decidir` (pendência do usuário).
- Etapa 7 (review) foi pulada nesta execução autônoma por instrução do orquestrador do workflow.

## Correções da review thermo-nuclear (Tarefa 8.0)
- **M1, uma só fonte do texto**: o prompt da v001 saiu do Python (`_SECOES_V001`, a montagem e a autoconferência foram
  removidas). Agora ele é o dado de pacote `src/mercado/analista/prompts/v001.md` (`prompt.MODELO_V001`), e o wheel
  do hatch o inclui. `rascunho_v001()` só lê o modelo, e `rascunhar-prompt` o copia sem sobrescrever.
- **M1, conferência do conteúdo**: `prompt.conferir_prompt(texto) -> list[str]` (vazia = ok) passou a conter as
  conferências que eram testes de conteúdo: `ler_secoes`; as 12 seções `IDS_V001` presentes (seção nova do revisor
  é aceita); `CHECKLIST_DO_INSTRUMENTO` cobrindo `Instrumento`; IV/prazo/proventos/liquidez nos checklists de
  opções; papel, etapas na ordem, `**cada** posição aberta` e ações da revisão; Vault e Snapshot; campos da Decisão
  em `resposta`; `versao: {Literal}`; sem ticker/ano/data/`%`/canário; orçamento. Os testes a rodam sobre o modelo,
  `prompts/analista/*.md` e `versoes/*/prompt.md` (parametrizado por arquivo). Se o usuário editar o rascunho, o
  teste aponta a frase que sumiu.
- **M2 e m4, números do contrato**: `ORCAMENTO_PROMPT = ORCAMENTO_RESUMO // 2` (4000) e contagem por
  `snapshot.formato.tokens_aprox` (ceil) na CLI, no teste e em `conferir_prompt`. `de 0 a {MAXIMO_NOVAS}
  operações`, `Convicção de {min(CONVICCOES)} a {max(CONVICCOES)}` e `{CASAS_PRECO} casas decimais` também são
  exigidos. Um teste com monkeypatch prova que esses números vêm do código.
- **m3, caminho do rascunho**: há uma só constante, `config.RASCUNHO_V001_PADRAO`, que serve de padrão e de
  `--help` (`_RASCUNHO_V001_NO_PROJETO`, calculado na importação). O Typer avalia a anotação (`from __future__ import
  annotations`) quando o comando é invocado, e `test_analista_decidir` troca `cli_analista.RAIZ_PROJETO`. Um
  `relative_to` dentro da anotação quebrava 17 testes, por isso o cálculo foi para a importação.
- **m5**: `_SECOES_V001` não existe mais. **m6**: `ler_secoes` carrega `anterior_e_marcador` em vez de olhar a
  linha anterior.
- **m7, congelar confere o contrato**: `congelar_versao` roda `ler_secoes` e levanta `VersaoInvalida` ("fora do
  contrato das seções"), saída 2 na CLI. `nova_versao` continua aceitando prompt livre, porque um rascunho pode ser
  editado. Os testes que congelam usam `tests/fixtures/prompt_analista.prompt_secionado()`. Há um teste novo de
  recusa e uma pendência em `PENDENCIAS.md` com o comando de `conferir_prompt`. O congelamento confere só o
  contrato, não o conteúdo: as regras de conteúdo são da v001 e o revisor pode precisar mudá-las.
- **m2, status**: o `8_task.md` ganhou uma nota no topo e `tasks.md` uma anotação ("código pronto; meta pendente do
  usuário"), como no precedente `prd-memoria-vault` 7.0. O `status: completed` ficou para o workflow não reabrir a
  task.

## Correções da review thermo-nuclear, rodada 2 (Tarefa 8.0)
- **m4, invariantes × redação**: `conferir_prompt` ficou só com o que vem do código e vale para toda Versão (contrato
  das seções, `IDS_V001`, `CHECKLIST_DO_INSTRUMENTO` × `Instrumento`, IV/prazo/proventos/liquidez nas opções, ações de
  `RevisaoPosicao.acao`, `notas_vault`, campos da Decisão, `versao`, `MAXIMO_NOVAS`/`CONVICCOES`/`CASAS_PRECO`,
  `ReferenciaGatilho`, sem ticker/ano/`%`/canário, orçamento). As frases fixas da v001 ("recomendação de
  investimento", "certezas", "Nenhuma operação nova", "simulação", "A07", "P0", "`snapshot/resumo.md` primeiro",
  "00-mapa.md", "mapa-<area>.md", "vigência", "revogada: true", "**cada** posição aberta" e as etapas na ordem)
  foram para `test_analista_prompt.py` (`_FRASES_V001`/`_problemas_da_redacao_v001`), parametrizado só sobre o modelo
  e `prompts/analista/*.md`, nunca sobre `versoes/*/prompt.md`. Um teste prova que um prompt com a redação reescrita
  passa em `conferir_prompt`. Escolhi esta opção e não "chamar `conferir_prompt` em `congelar_versao`": as Versões de
  teste congelam o prompt pequeno `prompt_secionado()`, e o congelamento continua conferindo só o contrato.
- **m1**: `rascunho_v001()` apagada; a CLI e a fixture leem `MODELO_V001.read_text(encoding="utf-8")`.
- **m2**: `PROMPTS_ANALISTA` apagada; `RASCUNHO_V001_PADRAO = RAIZ_PROJETO / "prompts" / "analista" /
  "v001-rascunho.md"` é a única constante.
- **m3**: `congelar_versao` perdeu a guarda `if not texto_prompt.strip()` (o `ler_secoes` já recusa: "nenhuma seção
  marcada"). Nenhum teste esperava "prompt vazio" no congelamento; a guarda de `nova_versao` ficou.
- **m5**: `MEMORY.md` (entrada da Tarefa 8.0 e "Decisoes Compartilhadas") descreve o desenho atual.

## Correções da review thermo-nuclear, rodada 3 (Tarefa 8.0)
- **n1, IV com fronteira de palavra**: `conferir_prompt` procurava `"iv" in s.lower()`, que casa com "ativo",
  "derivativos", "objetivo". Agora há a tabela `_TEMAS_DE_OPCOES` (tema → regex) procurada no texto original da
  seção: IV = `\bIV\b|(?i:vol(?:atilidade)? impl[ií]cita)` (aceitei também "vol implícita", que o modelo usa no
  checklist de call/put); prazo, proventos e liquidez sem diferenciar maiúsculas. Mutação nova no teste:
  `re.sub(r"\bIV\b", "vol", t)` → "não cobre IV" (com o modelo, acusa travas, venda coberta e put coberta).
- **n2**: `sem_checklist` saiu de `conferir_prompt` (invariante do código, já coberto por
  `test_todo_instrumento_tem_checklist`); o import de `Instrumento` saiu do módulo. `_SECOES_DE_OPCOES` é derivado de
  `CHECKLIST_DO_INSTRUMENTO` (`dict.fromkeys` dos valores sem `acao`).
- **n3**: o Handoff do `MEMORY.md` e o Follow-up acima diziam que `versao congelar` não confere o contrato (já
  confere desde a m7). Acrescentei em `PENDENCIAS.md` um item que corrige a parte (b) do item anterior.
- **n4**: removida a tautologia `assert texto == MODELO_V001.read_text(...)` de
  `test_modelo_ids_na_ordem_e_formato_das_secoes`.
- **n5, CLI**: `mercado analista conferir-prompt <arquivo>` roda `conferir_prompt` (0 = imprime "<arquivo>: ok
  (~N tokens)", 2 = um `problema: ...` por linha no stderr, 1 = arquivo ilegível). Teste em
  `tests/integracao/analista/test_analista_prompt_cli.py`. Não confere a redação da v001 (só os testes fazem isso
  sobre o modelo e os rascunhos).
