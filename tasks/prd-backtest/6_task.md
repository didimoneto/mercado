---
status: completed
title: "Tarefa 6.0: Métricas por Split, persistência e visão do revisor"
type: backtest
complexity: medium
dependencies: [4, 5]
---

# Tarefa 6.0: Métricas por Split, persistência e visão do revisor

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Calcular as métricas da Rodada (incluindo a Métrica-alvo), gravar todos os artefatos em `runs/<rodada>/` de forma reprodutível e gerar a visão do revisor, que respeita a visibilidade por Split (ADR 0002).

<requirements>
- `backtest/metricas.py`: retorno total e anualizado, Sharpe sobre CDI (`média(r − cdi)/desvio(r − cdi) × √252`), Sortino, volatilidade, drawdown máximo e duração, vs IBOV e vs CDI, hit rate, payoff, expectativa, turnover, custos, IR, exposição média, taxa de Ordens recusadas e não executadas; flag de violação de drawdown > 20%
- Qualidade da Tese por trade: alvo antes do stop, MFE/MAE, motivo de saída
- `backtest/persistencia.py`: `config.json` (hash das Ordens, `carga_id`, versões de config e regras, commit, contrato de Ordem), `ordens.jsonl`, `execucoes/posicoes/trades/eventos/ir/patrimonio.parquet`, `metricas.json`, `motor.log`; sem relógio do sistema nos artefatos
- `relatorio/revisor.py`: `revisor/` com trades detalhados só do Treino, só agregados da Validação, nada do Teste
- Reprodutibilidade byte a byte
</requirements>

## Subtarefas

- [x] 6.1 Métricas com testes em séries sintéticas de valor conhecido
- [x] 6.2 Qualidade da Tese com testes
- [x] 6.3 Persistência com teste de reprodutibilidade (duas execuções → arquivos idênticos)
- [x] 6.4 Visão do revisor com testes de visibilidade por Split
- [x] 6.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Modelos de Dados" (Trades, Patrimônio), "Integridade da Avaliação" (Splits, reprodutibilidade) e "Monitoramento e Observabilidade".

## Critérios de Sucesso

- Métricas sintéticas iguais às calculadas à mão
- `revisor/` de uma Rodada de Validação não contém trades individuais; de Teste, não existe
- Hash idêntico em duas execuções

## Testes da Tarefa

- [x] Testes de unidade: cada métrica, qualidade da Tese, visibilidade
- [x] Testes de integração: Rodada no brinquedo gera todos os artefatos esperados

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/backtest/{metricas,persistencia}.py`, `src/mercado/backtest/relatorio/revisor.py`
