---
status: pending
title: "Tarefa 7.0: Commit local, agendador systemd e recuperação de pregões"
type: cli
complexity: medium
dependencies: [3, 4]
---

# Tarefa 7.0: Commit local, agendador systemd e recuperação de pregões

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Tornar o job autônomo: commit local por pregão, agendamento por systemd timer de usuário e todos os caminhos de recuperação (B3 atrasada, máquina desligada, limite de uso, pregão atrasado).

<requirements>
- Etapa `commit`: `git commit -- <caminhos do job>` (Diário, decisões json/md, Notícias json/md, relatório, estado), mensagem `aovivo: pregão D`; sem push; não incluir outras alterações do usuário
- Novas tentativas com o `Relogio`: COTAHIST não publicado → a cada 15 min até 23h45 → 07h30 do dia seguinte
- Pregão concluído depois da abertura de D+1 → `atrasado = true`, sem Notícias, Diário com `status: atrasado`
- `aovivo/agendador.py`: gera `~/.config/systemd/user/mercado-aovivo.service` (`Type=oneshot`, `ExecStart=uv run mercado aovivo rodar`, `WorkingDirectory`, `TimeoutStartSec=3h`) e `.timer` (`OnCalendar=Mon..Fri 22:30` com fuso se suportado, `Persistent=true`); `mercado aovivo agendar ligar|desligar|ver` (`systemctl --user daemon-reload/enable --now/disable`)
- Logs em `aovivo/logs/`; `status` mostra o próximo disparo (`systemctl --user list-timers`)
- Lock para impedir duas execuções simultâneas do job
</requirements>

## Subtarefas

- [ ] 7.1 Commit seletivo com testes (repositório git temporário com alterações alheias)
- [ ] 7.2 Novas tentativas e atraso com o relógio injetado, com testes
- [ ] 7.3 Recuperação de "máquina desligada" (vários pregões pendentes), com teste
- [ ] 7.4 Agendador: geração dos arquivos com testes; comandos com `systemctl` mockado
- [ ] 7.5 Lock com teste
- [ ] 7.6 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Pontos de Integração" (systemd, git) e "Riscos Conhecidos".

## Critérios de Sucesso

- Commit contém só os caminhos do job
- Todos os cenários de recuperação terminam com o pregão processado ou com uma nota de falha clara

## Testes da Tarefa

- [ ] Testes de unidade: commit, novas tentativas, agendador, lock
- [ ] Testes de integração: sequência de pregões com atraso, desligamento e limite de uso

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/aovivo/{etapas,agendador,job}.py`, `~/.config/systemd/user/mercado-aovivo.{service,timer}`
