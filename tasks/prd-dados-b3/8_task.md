---
status: completed
title: "Tarefa 8.0: Qualidade — checks, relatório, Base apta e conferência com Yahoo"
type: data
complexity: medium
dependencies: [4, 5, 6, 7]
---

# Tarefa 8.0: Qualidade — checks, relatório, Base apta e conferência com Yahoo

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Gerar, a cada carga, o relatório de qualidade em markdown e o `data/estado.json` que diz se a base está apta. Uma falha crítica deixa a base não apta, e `BaseEm` passa a recusá-la. Inclui a conferência de retornos ajustados com o Yahoo Finance (só para checagem, nunca como dado).

<requirements>
- `qualidade/checks.py`: cada check devolve `Problema(severidade, fonte, tabela, descricao, contagem, exemplos)`, com severidade crítico/alerta/informativo. Checks mínimos:
  - cobertura por fonte e ano; pregões faltantes (245–252 por ano)
  - ativos sem preço; opções sem objeto
  - cotas do CODBDI 14 classificadas `fundo` com volume alto (possível ETF fora de `config/regras/etfs_b3.yaml`, ex.: ETFs deslistados antes de 2025-06-16 como ESGU11/ESGD11; ver tasks/PENDENCIAS.md)
  - proventos com `liberado_em > data_com`; proventos sem preço de referência; emissores sem proventos (deslistados)
  - versões CVM recuperadas vs falhas; dados `revisado`/`aproximado`
  - falhas de download do manifesto
  - mudança de schema em fonte não documentada (crítico só para a tabela afetada)
  - divergência frente ao Yahoo
- Conferência Yahoo (grupo opcional `conferencia`): 20 tickers líquidos × 50 datas aleatórias; compara razão adj(t1)/adj(t2); tolerância 0,5% em ≥ 98% dos pontos (parâmetros em config); falha do Yahoo (rate limit) = alerta, não crítico
- `qualidade/relatorio.py`: `data/qualidade/<carga_id>.md` legível no Obsidian, com resumo, problemas por severidade, sha256 dos brutos usados, tamanho da base e tempos
- `qualidade/estado.py`: `data/estado.json` (`apta`, `ultima_carga`, `ultimo_pregao`, `carga_id`)
- Subcomando `mercado dados qualidade`; `carregar` passa a terminar com o código de saída da techspec (0 apta, 2 não apta, 1 erro)
</requirements>

## Subtarefas

- [x] 8.1 Estrutura `Problema` e registro de checks com testes
- [x] 8.2 Cada check com fixture defeituosa que o dispara e fixture limpa que não dispara
- [x] 8.3 Conferência Yahoo com mock (unidade) e marcador `rede` (real)
- [x] 8.4 Relatório markdown com teste de snapshot do texto
- [x] 8.5 `estado.json` + integração com `BaseEm` (`BaseNaoApta`)
- [x] 8.6 Códigos de saída do CLI com testes (`mercado dados qualidade`: 0/2/1, `tests/integracao/test_qualidade_cli.py`; `carregar`/`atualizar` ficaram para a subtarefa 9.7 da Tarefa 9.0)
- [x] 8.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Monitoramento e Observabilidade", "Testes de Sanidade" e "Visão Geral dos Componentes" (`qualidade/`).

## Critérios de Sucesso

- Uma fixture com pregão faltando gera problema crítico e `apta=false`; `BaseEm` recusa
- Uma fixture limpa gera `apta=true`
- Relatório abre no Obsidian com seções e contagens corretas

## Testes da Tarefa

- [x] Testes de unidade: cada check, relatório, estado
- [x] Testes de integração: mini-base de fixtures → `mercado dados qualidade` → estado e relatório; `BaseEm` respeitando o estado

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/qualidade/{checks,relatorio,estado}.py`, `src/mercado/fontes/yahoo_conferencia.py`, `src/mercado/cli.py`
- `tests/unit/qualidade/`
