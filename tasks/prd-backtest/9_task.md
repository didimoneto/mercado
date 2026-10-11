---
status: completed
title: "Tarefa 9.0: Avanço pregão a pregão para o Paper trading"
type: backtest
complexity: medium
dependencies: [6]
---

# Tarefa 9.0: Avanço pregão a pregão para o Paper trading

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Permitir que o mesmo motor avance uma Conta simulada persistida um pregão por vez (RF-38), para o modo ao vivo (PRD 6), com resultado idêntico ao de uma Rodada contínua no mesmo período.

<requirements>
- Estado da Conta serializável (caixa, posições, estruturas, direitos, IR a pagar, prejuízos, Ordens pendentes, último pregão processado) em `<conta>/estado.json` + histórico em Parquet
- `Motor.avancar(ordens_do_dia)` processa o próximo pregão ainda não processado; idempotente (rodar duas vezes no mesmo pregão não duplica)
- **Duas fases públicas** (exigência do PRD `analista`, ADR 0011): `processar_ate_fechamento(t)` (passos 1–9) expõe a Conta no fechamento de t; `receber_ordens(t, ordens)` (passo 10) recebe as Ordens decididas com essa Conta. `avancar(t, ordens)` é atalho para as duas
- `mercado backtest avancar --conta <dir> --ordens <jsonl>`
- Recusa avançar se a base ainda não tiver o pregão seguinte ou não estiver apta
</requirements>

## Subtarefas

- [x] 9.1 Serialização do estado com testes (ida e volta)
- [x] 9.2 `avancar` com testes de idempotência
- [x] 9.3 Teste de equivalência: `avancar` pregão a pregão = `rodar` contínuo no brinquedo (artefatos idênticos)
- [x] 9.4 Comando CLI
- [x] 9.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces Principais" (`Motor.avancar`) e "Testes de Integração".

## Critérios de Sucesso

- Equivalência exata entre `avancar` e `rodar`
- Avançar duas vezes no mesmo pregão não altera o estado

## Testes da Tarefa

- [x] Testes de unidade: serialização, idempotência
- [x] Testes de integração: equivalência no brinquedo

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/backtest/{motor,conta,persistencia}.py`, `src/mercado/cli.py`

## Notas herdadas da Tarefa 3 (review thermo-nuclear)

- O painel carrega `HISTORICO_DIAS` (60 dias corridos) de pregões antes do início. A contagem de pregões do prazo
  (desde `aberta_em`) e da deslistagem (desde o último negócio) agora **falha** (`RuntimeError` "antes do primeiro
  pregão carregado") quando o início da contagem cai antes desse histórico, em vez de subcontar em silêncio. No Paper
  trading, a Conta recebida pode ter posições abertas há mais tempo: a carga do painel precisa cobrir o
  `min(aberta_em)` das posições com prazo e o último negócio de cada posição (mais o limite de deslistagem).
- Estado do motor a persistir: `_Estado.saidas` é `dict[str, Saida]` (uma por ativo), `ultimo_negocio`,
  `fechamentos`/`quantidades` e a fila; `Conta.direitos`.
