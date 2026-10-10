---
status: completed
title: "Tarefa 4.0: Proventos, preço ajustado sob demanda e índices"
type: data
complexity: high
dependencies: [3]
---

# Tarefa 4.0: Proventos, preço ajustado sob demanda e índices

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Trazer dividendos, JCP, desdobramentos, grupamentos, bonificações e subscrições das APIs públicas da B3, com data de aprovação e data-com. Calcular o preço ajustado dentro de `BaseEm(D)` usando só eventos liberados até D. Trazer também o histórico diário dos índices (IBOV, IFIX, setoriais). Ao fim, `BaseEm(D).precos(ajustado=True)` funciona sem vazar eventos futuros.

<requirements>
- Fonte `b3_proventos`: `GetListedCashDividends` e `GetListedSupplementCompany` (parâmetros em base64; ver `docs/fontes-de-dados.md`); lista de emissores a partir dos tickers do COTAHIST e da lista de empresas listadas da B3; cópia datada do JSON a cada carga
- Tabela `proventos` com data_aprovacao, data_com, data_pagamento, tipo, valor ou fator; `liberado_em` = próximo pregão após data_aprovacao
- Marcar como alerta (para a tarefa 8) evento com `liberado_em > data_com`
- Registrar emissores sem nenhum provento retornado (lacuna de deslistados, RF-10)
- `regras/ajuste.py`: fator de dividendo/JCP = `1 − valor/fechamento_data_com`; fator de desdobramento/grupamento/bonificação = razão do evento
- `precos_ajustados.sql` usado por `BaseEm`: aplica os fatores de eventos com `data_ex <= D` e `liberado_em <= D` a todos os preços anteriores à data-ex
- Fonte `b3_indices`: `GetPortfolioDay` um ano por chamada; tabela `indices`; liberado no próprio pregão
</requirements>

## Subtarefas

- [x] 4.1 Fixtures JSON reais pequenas (PETR com dividendos, JCP e desdobramento; um emissor deslistado vazio; IBOV de um ano)
- [x] 4.2 Normalização de proventos com testes (tipos, datas, valores pt-BR)
- [x] 4.3 `regras/ajuste.py` com testes sintéticos de resultado conhecido (dividendo, 1:2, 10:1)
- [x] 4.4 SQL de ajuste em `BaseEm` com teste: evento ainda não liberado em D não altera a série vista em D
- [x] 4.5 Fonte de índices com testes de parse da matriz dia × mês
- [x] 4.6 Teste de integração: COTAHIST + proventos de fixture → `BaseEm(D).precos(ajustado=True)` antes e depois da data-ex e da aprovação
- [x] 4.7 Rodar todos os testes (o anti-lookahead da tarefa 3 deve cobrir as tabelas novas automaticamente)

## Detalhes de Implementação

Ver techspec: "Modelos de Dados" (`proventos`, `indices`), "Integridade da Avaliação" (preço ajustado sob demanda) e "Pontos de Integração" (B3 JSON).

## Critérios de Sucesso

- Série ajustada da fixture igual ao resultado calculado à mão
- `BaseEm(D)` com D entre a aprovação e a data-ex não aplica o dividendo; com D após a data-ex aplica
- Lacuna de proventos de deslistados registrada
- IBOV de fixture carregado com o número correto de pregões

## Testes da Tarefa

- [x] Testes de unidade: normalização de proventos, fatores de ajuste, parse de índices
- [x] Testes de integração: preço ajustado ponto-no-tempo via `BaseEm`; anti-lookahead cobrindo `proventos` e `indices`

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/fontes/{b3_proventos,b3_indices}.py`, `src/mercado/regras/ajuste.py`, `src/mercado/derivados/precos_ajustados.sql`
- `tests/fixtures/b3/`, `tests/unit/regras/test_ajuste.py`
