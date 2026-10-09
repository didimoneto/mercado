---
status: pending
title: "Tarefa 6.0: Ciclo de melhoria, Linhagem, relatório, Propostas e Teste periódico"
type: agent
complexity: high
dependencies: [1, 5]
---

# Tarefa 6.0: Ciclo de melhoria, Linhagem, relatório, Propostas e Teste periódico

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Juntar tudo numa máquina de estados persistida que roda o Ciclo de melhoria sozinho (diagnóstico → plano → Versão → Rodadas → candidata → completa → Promoção → Teste periódico), para nas condições definidas, pode ser retomada e mantém a Linhagem e os relatórios.

<requirements>
- `revisor/ciclo.py`: estados `DIAGNOSTICO → PLANO → VERSAO → AVALIACAO_AMOSTRADA → [COMPLETA → PROMOCAO] → (TESTE?) → PROXIMA | PARADA`; persistência em `ciclos/<id>/estado.json` a cada transição; retomada de qualquer estado
- Rodadas pelo PRD 4: amostradas de Treino e Validação da Versão nova; completa nomeada + anonimizada para candidatas (automática, ADR 0013)
- Condições de parada: teto (padrão 5), estagnação (padrão 4 sem candidata), Proposta pendente, após cada Promoção, alerta do Teste, limite de uso; `carga_id` mudou → refazer Rodadas da vigente antes de comparar
- Teste a cada 5 Promoções: Rodada amostrada com `--incluir-teste` gravada em `teste/` (fora de `runs/` exportável); alerta → `pausado_alerta_teste`
- `revisor/linhagem.py`: `versoes/linhagem.jsonl` append-only + `linhagem.md`
- `revisor/relatorio.py`: `ciclos/<id>/relatorio.md` atualizado a cada transição, com alertas no topo, Propostas e Pedidos pendentes, ΔSharpe com IC do bootstrap, Sharpe deflacionado, contaminação, custo estimado e real
- Comandos: `mercado ciclo iniciar|retomar|status|linhagem`, `mercado proposta listar|aprovar|recusar`, `mercado versao vigente [--definir]`
</requirements>

## Subtarefas

- [ ] 6.1 Máquina de estados com testes de cada transição
- [ ] 6.2 Condições de parada com testes (uma por condição)
- [ ] 6.3 Retomada após processo morto em cada estado, com testes
- [ ] 6.4 Teste periódico e alerta, com testes
- [ ] 6.5 Linhagem e relatório com testes de conteúdo
- [ ] 6.6 Comandos de Proposta e de Versão vigente
- [ ] 6.7 Integração de ponta a ponta com o Claude falso e Rodadas reaproveitadas: v001 → v002 → completa → Promoção → parada
- [ ] 6.8 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: `revisor/ciclo.py`, "Fluxo de uma iteração", "Modelos de Dados" e "Monitoramento e Observabilidade".

## Critérios de Sucesso

- Ciclo de ponta a ponta no brinquedo com Promoção e parada correta
- Retomada sem duplicar Versões nem Rodadas
- Resultado do Teste nunca aparece em workspace de agente

## Testes da Tarefa

- [ ] Testes de unidade: transições, paradas, linhagem, relatório
- [ ] Testes de integração: Ciclo completo; Proposta pendente → aprovar → retomar; estagnação; alerta do Teste

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/revisor/{ciclo,linhagem,relatorio}.py`, `src/mercado/cli.py`, `ciclos/`, `versoes/linhagem.jsonl`, `teste/`
