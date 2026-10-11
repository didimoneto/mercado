---
status: completed
title: "Tarefa 2.0: Motor mínimo — PainelPIT, Conta, Ordens, risco, execução de ações e benchmarks"
type: backtest
complexity: high
dependencies: [1]
---

# Tarefa 2.0: Motor mínimo — PainelPIT, Conta, Ordens, risco, execução de ações e benchmarks

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Construir o esqueleto funcional do motor, que já simula ações/ETFs compradas com caixa rendendo CDI: o `PainelPIT` com guarda anti-futuro (ADR 0010), a Conta simulada, o contrato de Ordens v1, o dimensionamento pelas Regras de risco, a execução na abertura de D+1 com slippage e o laço por pregão com a ordem de passos da techspec. Ao fim, buy & hold e 100% CDI rodam de ponta a ponta.

<requirements>
- **Mercado de brinquedo** em `tests/fixtures/mercado_brinquedo/`: 3 ativos, 1 objeto com opções, CDI, 60 pregões, com resultados esperados calculados à mão (usado em todas as tarefas do PRD)
- `backtest/painel.py`: `PainelPIT` construído com `BaseEm(fim)`; cursor que só avança; `AcessoFuturoError` em qualquer acesso com data ou `liberado_em` > t; contador de acessos; carregar só o Universo do Split + ativos com posição + objetos de opções
- `backtest/ordens.py` + `schemas/ordem.v1.json`: modelo pydantic da techspec (inclui `referencia_gatilho`: objeto|premio); JSONL; Ordem inválida → recusada com motivo, sem interromper
- `backtest/conta.py`: caixa, posições (custo médio), direitos, IR a pagar, prejuízos por categoria (campos; lógica de IR na tarefa 4); invariante patrimônio = caixa + posições
- `backtest/risco.py`: dimensionamento por convicção (`f = {1:.2, 2:.4, 3:.6, 4:.8, 5:1.0}` × 1% do patrimônio), tetos de `config/backtest.yaml`, arredondamento ao lote (100 + fracionário), recusa de instrumentos proibidos e abaixo do lote
- `backtest/execucao.py`: abertura de D+1; sem negócio → não executa; slippage por faixa de liquidez; participação ≤ 10% do volume; custo com a taxa de **leilão** (tarefa 1)
- `backtest/motor.py`: laço com os 10 passos da techspec (os passos ainda não implementados ficam como no-op explícito); CDI diário no caixa
- Rodada recusada se a base não estiver apta
- CLI: `mercado backtest rodar --ordens <jsonl> --split <S> [--incluir-teste]`; Teste recusado sem a flag
</requirements>

## Subtarefas

- [x] 2.1 Mercado de brinquedo com resultados esperados documentados
- [x] 2.2 `PainelPIT` com testes (erro no futuro; cursor monotônico)
- [x] 2.3 Ordens + schema com testes de validação
- [x] 2.4 Conta com testes de invariantes
- [x] 2.5 Risco com testes (convicção, tetos, lote, proibidos)
- [x] 2.6 Execução com testes (abertura D+1 ≠ fechamento D; sem negócio; slippage por faixa; participação)
- [x] 2.7 Motor mínimo + CDI + CLI
- [x] 2.8 Teste de propriedade: dados futuros adulterados após t não mudam nenhum resultado até t
- [x] 2.9 Integração: buy & hold e 100% CDI no mercado de brinquedo batem com o esperado
- [x] 2.10 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces Principais" (Ordem, Motor, PainelPIT e ordem dos passos), "Modelos de Dados" (dimensionamento, slippage, lote) e "Integridade da Avaliação".

## Critérios de Sucesso

- 100% CDI no brinquedo = CDI acumulado exato
- Buy & hold no brinquedo = retorno esperado menos custos de entrada
- Qualquer acesso ao futuro levanta erro; teste de adulteração passa

## Testes da Tarefa

- [x] Testes de unidade: painel, ordens, conta, risco, execução
- [x] Testes de integração: Rodadas de buy & hold e CDI; propriedade anti-lookahead

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/backtest/{painel,ordens,conta,risco,execucao,motor}.py`, `schemas/ordem.v1.json`, `config/backtest.yaml`, `src/mercado/cli.py`
- `tests/fixtures/mercado_brinquedo/`, `tests/unit/backtest/`, `tests/integracao/backtest/`
- `docs/adr/0010-painelpit-no-motor-de-backtest.md`
