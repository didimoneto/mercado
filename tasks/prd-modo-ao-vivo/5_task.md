---
status: pending
title: "Tarefa 5.0: Preenchimento retroativo da Série sombra"
type: agent
complexity: medium
dependencies: [2]
---

# Tarefa 5.0: Preenchimento retroativo da Série sombra

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Preencher a Série sombra de 01/07/2026 até o primeiro dia do job, sem Notícias, reusando o orquestrador de Rodadas do PRD 4 num Split `paper`, e entregar o estado resultante à Conta sombra do job.

<requirements>
- Split `paper` em `rodada/datas.py` (PRD 4): de 2026-07-01 até a data informada; tipo completa (todo pregão)
- `aovivo/retroativo.py`: roda a Rodada com a Versão vigente, sem Notícias, sem par anonimizado; ao fim, copia o estado da Conta e as Decisões para `aovivo/contas/sombra` e `aovivo/pregoes/<D>/sombra/`; segmento com `retroativo: true`
- Recusar se a Conta sombra já tiver pregões depois de `--desde`
- Retomável (herda a retomada da Rodada)
- `mercado aovivo retroativo [--desde 2026-07-01]`
- Diários retroativos **não** são gerados (o Diário é a superfície do dia a dia); o período aparece no relatório
</requirements>

## Subtarefas

- [ ] 5.1 Split `paper` com testes
- [ ] 5.2 Retroativo com o Claude falso na base sintética, com testes
- [ ] 5.3 Entrega à Conta sombra e continuidade com o job diário (teste: retroativo + dois pregões do job)
- [ ] 5.4 Recusa em caso de sobreposição, com teste
- [ ] 5.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: `aovivo/retroativo.py` e "Integridade da Avaliação" (Retroativo).

## Critérios de Sucesso

- A Conta sombra continua sem salto entre o retroativo e o primeiro pregão do job
- Segmento retroativo marcado

## Testes da Tarefa

- [ ] Testes de unidade: Split `paper`, recusa
- [ ] Testes de integração: retroativo → job diário

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/aovivo/retroativo.py`, `src/mercado/rodada/datas.py`
