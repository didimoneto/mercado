---
status: blocked
title: "Tarefa 9.0: Atualização incremental, carga real e testes de rede"
type: data
complexity: medium
dependencies: [8]
---

# Tarefa 9.0: Atualização incremental, carga real e testes de rede

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Fechar o PRD: comando `mercado dados atualizar` idempotente para o último pregão, primeira carga real completa de 2010 até hoje e execução dos testes contra as fontes reais (`-m rede`), incluindo os pontos a validar do PRD. Ao fim, existe uma Base apta real em `data/` e um relatório de qualidade que o usuário revisa.

<requirements>
- `carregar` e `atualizar` orquestram todas as fontes: `pendentes → baixar → normalizar`, derivados, qualidade; uma fonte secundária com falha não interrompe as outras
- `atualizar`: se o COTAHIST do dia ainda não saiu, termina com código 0 e a mensagem "pregão D ainda não publicado"; relê janelas recentes das fontes que se sobrescrevem; coleta a ETTJ ANBIMA do dia
- Idempotência: rodar `atualizar` duas vezes seguidas produz Parquets idênticos (hash)
- Carga retomável após interrupção (Ctrl+C) sem baixar de novo o que já estava ok
- Progresso visível por fonte
- Testes `-m rede` (pontos a validar do PRD):
  - Bradesco DFP 2025: `BaseEm(2026-03-20)` devolve v1 e `BaseEm(2026-03-26)` devolve v2
  - divergência frente ao Yahoo dentro da tolerância
  - payoff no vencimento coerente para séries vencidas
  - pregões de 2010 até o último publicado, sem buracos
  - cadeia de opções de PETR4 com IV e gregas numa data
  - Universo de 2015 contendo ao menos um ativo hoje deslistado
- Registrar no `memory/MEMORY.md`: tempo da carga completa, tamanho da base, problemas encontrados e tolerâncias ajustadas
</requirements>

## Subtarefas

- [x] 9.1 Orquestrador de `carregar`/`atualizar` com testes (fonte que falha não bloqueia as outras)
- [x] 9.2 Idempotência e retomada com testes (hash dos Parquets, interrupção simulada)
- [x] 9.3 Caso "pregão ainda não publicado" com teste
- [x] 9.4 Testes `-m rede` dos pontos a validar
- [ ] 9.5 Executar a carga real completa, revisar o relatório, corrigir problemas críticos — carga feita e problemas de código corrigidos (consulta de proventos com "/", evento falso do ITUB 2011); a base segue **não apta** (Yahoo 91,9% < 98%) por eventos em ações que a B3 não traz: bloqueada na decisão do usuário (fonte complementar e/ou tolerância, `tasks/PENDENCIAS.md` [prd-dados-b3 #9])
- [x] 9.6 Rodar **todos** os testes (offline e `-m rede`)
- [x] 9.7 Fim de `carregar`/`atualizar` igual a `mercado dados qualidade` (follow-up da review da 8.0): chamar `executar_qualidade(cfg, carga_id, agora=..., manifesto=<manifesto do armazém aberto>, problemas_da_carga=<problemas das fontes>, obter_yahoo=...)`, depois `gravar_qualidade(cfg, resultado)` e sair com `codigo_de_saida(estado)` (0 apta, 2 não apta; 1 só em erro, sem estado novo). Hoje os dois comandos são stub e saem sempre com 1; teste de integração dos três códigos

## Detalhes de Implementação

Ver techspec: "Interfaces de Linha de Comando", "Testes de Sanidade / Regressão de Resultados" e "Sequenciamento" (itens 9 e 10). Pontos a validar no PRD, "Resumo Executivo".

Follow-up da review da Tarefa 4.0 (m8, desempenho da carga diária): `B3ProventosFonte._copias_que_valem`
materializa em Python o manifesto inteiro de `b3_proventos` (~600 mil linhas/ano) duas vezes por carga
(`pendentes()` via `emissores()` e `disponiveis()`), e `pendentes()` faz ~1.700 `tem_ok`/`ok_conferido`, cada um
com um scan de `downloads` (`Armazem._ultimo_ok` sem índice). Fazer: filtrar o manifesto no DuckDB (por endpoint e
só a última linha ok por caminho, `QUALIFY row_number() ...`) em vez de trazer tudo para Python; criar índice em
`downloads(url, caminho)` ou conferir em lote. Medir o tempo de `atualizar` com o manifesto de 1+ ano.

## Critérios de Sucesso

- Base real apta (`estado.json` com `apta=true`) de 2010 até o último pregão publicado
- Todos os pontos a validar do PRD passam
- Duas execuções seguidas de `atualizar` não mudam a base

## Testes da Tarefa

- [x] Testes de unidade: orquestrador, caso de pregão não publicado
- [x] Testes de integração: idempotência e retomada com fixtures; suíte `-m rede` contra as fontes reais

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/cli.py`, `src/mercado/orquestrador.py`
- `tests/integracao/test_atualizar.py`, `tests/rede/`
- `tasks/prd-dados-b3/memory/MEMORY.md`
