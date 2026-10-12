---
status: completed
title: "Tarefa 1.0: Snapshot nomeado com indicadores técnicos, scanner de vazamento e canários"
type: agent
complexity: high
dependencies: []
---

# Tarefa 1.0: Snapshot nomeado com indicadores técnicos, scanner de vazamento e canários

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Gerar o Snapshot de uma Data de decisão: uma pasta de markdown determinística com resumo e detalhes, derivada só de `BaseEm(D)` e da Conta em D. Inclui os indicadores técnicos próprios, o scanner de vazamento e o teste de canários, que é a principal garantia anti-lookahead deste PRD.

<requirements>
- **Base sintética** em `tests/fixtures/base_sintetica/` (amplia o mercado de brinquedo do PRD 3 com fundamentos, Eventos, macro e Focus), com gerador de canários pós-D (ticker `CNRY3`, preço 987654,32, Evento "CANARIO", data futura)
- `snapshot/tecnicos.py` em polars: médias 21/50/200, retornos 1/3/6/12m, RSI 14, ATR 14, vol histórica 21/63, distância da máxima/mínima de 52 semanas, volume relativo, beta 252 vs IBOV; janelas terminando em D
- `snapshot/gerar.py`: `resumo.md` (mercado, macro, Universo ranqueado, Eventos, vencimentos, carteira), `macro.md`, `carteira.md`, `eventos.md`, `ativos/<ticker>.md` (63 pregões diários + semanal até 252, técnicos, fundamentos, proventos) e `manifesto.json`; aviso de simulação no topo do resumo
- Recebe uma `ContaView` somente leitura (posições com id, Tese, stop/alvo, P&L, dias, exposição e margem pelas Regras de risco)
- Formatação determinística (ordem, casas decimais, sem relógio do sistema) → mesmo hash
- Orçamento de tamanho: `resumo.md` ≤ ~8 mil tokens, cada detalhe ≤ ~3 mil (contagem aproximada em teste)
- `snapshot/vazamento.py`: datas posteriores a D (formatos dd/mm/aaaa, aaaa-mm-dd, "mês de aaaa"), nomes de notas ocultas (do manifesto da cópia do Vault), canários; o modo anonimizado é estendido na tarefa 6
- `mercado analista snapshot --em D [--destino X]`
</requirements>

## Subtarefas

- [x] 1.1 Base sintética com canários
- [x] 1.2 Indicadores técnicos com testes de valor conhecido e de janela
- [x] 1.3 Gerador (estrutura, seções, determinismo, orçamento) com testes
- [x] 1.4 Scanner com testes positivos e negativos
- [x] 1.5 Teste de propriedade dos canários (hypothesis): para D aleatório, nenhum canário no Snapshot
- [x] 1.6 Comando CLI e geração em 20 datas da base real (quando disponível), com scanner e orçamento
- [x] 1.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Visão Geral dos Componentes" (`snapshot/`), "Modelos de Dados" (orçamento) e "Integridade da Avaliação" (canários, scanner).

## Critérios de Sucesso

- Nenhum canário aparece em nenhum Snapshot do teste de propriedade
- Mesmo D + mesma base + mesma Conta → mesmo hash
- Orçamento de tamanho respeitado

## Testes da Tarefa

- [x] Testes de unidade: técnicos, gerador, scanner
- [x] Testes de integração: Snapshot na base sintética; canários; base real (se apta)

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/snapshot/{tecnicos,gerar,vazamento}.py`, `tests/fixtures/base_sintetica/`, `tests/unit/snapshot/`
