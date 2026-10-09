---
status: pending
title: "Tarefa 1.0: Estado por pregão, pregões pendentes e etapas idempotentes"
type: cli
complexity: medium
dependencies: []
---

# Tarefa 1.0: Estado por pregão, pregões pendentes e etapas idempotentes

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Criar o esqueleto do job do pregão sem LLM: o estado persistido por pregão, a descoberta dos pregões pendentes (inclusive perdidos) e o executor de etapas idempotentes que retoma da primeira etapa não concluída.

<requirements>
- `aovivo/job.py`: `pregoes_pendentes(hoje, calendario, estado_dir)` usando o calendário de pregões (PRD 1); processamento em ordem cronológica
- `aovivo/estado/<D>.json` (`EstadoPregao`): etapas `pendente|ok|falhou|pulada`, versão, `atrasado`, tentativas, erros
- `aovivo/etapas.py`: registro das etapas na ordem da techspec, cada uma como função idempotente com stub nesta tarefa (as reais vêm nas tarefas seguintes); `rodar_pregao(D)` retoma da primeira etapa não ok
- Etapa `atualizar_base` real (chama `mercado dados atualizar`) com o caso "pregão ainda não publicado" → etapa `pendente`
- Etapa `checar_apta` real: base não apta → nota de falha e parada
- `Relogio` injetável (para testar horários) e `config/aovivo.yaml`
- `mercado aovivo rodar [--ate D]` e `mercado aovivo status`
</requirements>

## Subtarefas

- [ ] 1.1 `pregoes_pendentes` com testes (feriado, fim de semana, perdidos, estado parcial)
- [ ] 1.2 Estado e executor de etapas com testes de idempotência e retomada
- [ ] 1.3 `atualizar_base` e `checar_apta` com testes (mock do PRD 1)
- [ ] 1.4 `Relogio`, config e comandos
- [ ] 1.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces Principais" (`EstadoPregao`, `pregoes_pendentes`, `rodar_pregao`) e "Fluxo de um pregão D".

## Critérios de Sucesso

- Rodar duas vezes o mesmo pregão não repete nenhuma etapa concluída
- Pregões perdidos são processados em ordem antes do atual

## Testes da Tarefa

- [ ] Testes de unidade: pendentes, estado, executor
- [ ] Testes de integração: `aovivo rodar` sobre três pregões sintéticos com stubs

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/aovivo/{job,etapas}.py`, `config/aovivo.yaml`, `src/mercado/cli.py`
