---
status: completed
title: "Tarefa 5.0: Orquestrador da Rodada amostrada com retomada"
type: agent
complexity: high
dependencies: [2, 4]
---

# Tarefa 5.0: Orquestrador da Rodada amostrada com retomada

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Implementar a Rodada: alternância motor ↔ analista pregão a pregão (ADR 0011), com Datas de decisão fixas entre Versões, persistência a cada pregão, retomada, pausa por limite de uso e lock. Ao fim, `mercado rodada rodar` executa uma Rodada amostrada de ponta a ponta e gera os artefatos do motor.

<requirements>
- Pré-requisito no PRD 3: `Motor.processar_ate_fechamento(t)` e `receber_ordens(t, ordens)` (tarefa 9.0 do backtest); se ainda não existir, implementar lá primeiro
- `rodada/datas.py`: amostrada = `pregoes_do_split[3::10]`; completa = todos; hash das datas gravado em `rodada.yaml`
- `rodada/orquestrador.py`: para cada pregão t: `processar_ate_fechamento(t)` → se t é Data de decisão: Snapshot → scanner → `materializar` → scanner → workspace → `decidir` → conversão → `receber_ordens(t, …)` → persistir `estado.json` + Conta
- Recusar se a base não estiver apta ou a integridade do Vault falhar; Teste só com `--incluir-teste`
- Vazamento detectado → status `invalida` e parada
- Lock por diretório de Rodada (impede duas execuções da mesma); Rodadas diferentes podem rodar em paralelo
- Snapshot compactado (`zstandard`) em `decisoes/<D>/snapshot.tar.zst`; `.gitignore` atualizado
- `mercado rodada rodar|retomar|status` com progresso, uso acumulado e tempo estimado
</requirements>

## Subtarefas

- [x] 5.1 Datas de decisão com testes (iguais entre Versões)
- [x] 5.2 Laço com o Claude falso na base sintética, com testes
- [x] 5.3 Persistência e retomada: matar o processo após k Decisões → `retomar` → resultado idêntico à execução contínua
- [x] 5.4 Pausa por limite de uso e retomada
- [x] 5.5 Lock e paralelismo entre Rodadas
- [x] 5.6 Vazamento → Rodada inválida (teste com canário forçado)
- [x] 5.7 Comandos e status
- [x] 5.8 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Fluxo por pregão", "Modelos de Dados" (Rodada) e "Interfaces de Linha de Comando"; ADR 0011.

## Critérios de Sucesso

- Retomada produz o mesmo resultado que a execução contínua
- Duas Versões com as mesmas datas na Rodada amostrada
- Base não apta ou Vault inválido → Rodada recusada

## Testes da Tarefa

- [x] Testes de unidade: datas, persistência, lock
- [x] Testes de integração: Rodada amostrada completa com o Claude falso; retomada; pausa; vazamento

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/rodada/{datas,orquestrador}.py`, `src/mercado/backtest/motor.py` (duas fases), `src/mercado/cli.py`, `.gitignore`
