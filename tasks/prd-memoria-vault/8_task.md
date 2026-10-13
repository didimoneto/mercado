---
status: pending
title: "Tarefa 8.0: Foco do Vault — playbooks e experimento de utilidade"
type: knowledge
complexity: medium
dependencies: [7]
---

# Tarefa 8.0: Foco do Vault — playbooks e experimento de utilidade

<critical>Ler os arquivos de prd.md, techspec.md e proposta-foco-do-vault.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>
<critical>Só executar depois que o usuário aprovar `proposta-foco-do-vault.md` (ver tasks/PENDENCIAS.md)</critical>

## Visão Geral

Implementar a proposta de foco do Vault: o tipo `playbook`, o ajuste no prompt do curador, a opção de Vault por Versão e o experimento que mede se o Vault (ou parte dele) melhora a Métrica-alvo do analista.

<requirements>
- Tipo `playbook` em `src/mercado/vault/schema.py` + `knowledge/_modelos/playbook.md` (frontmatter `instrumento`, `situacao`; corpo checklist) com regra atemporal na integridade e sempre visível na materialização
- Prompt do curador: seção obrigatória "Como isto muda uma decisão na B3" nas Notas de conceito; evitar conhecimento geral
- Opção da Versão do analista `vault: nenhum | regras_playbooks | completo` aplicada na montagem do workspace (PRD analista)
- Comando do experimento: roda os braços da proposta nas mesmas Datas de decisão (Treino e Validação, Rodadas amostradas) e gera um relatório comparativo (Métrica-alvo, Decisões válidas, erros de regra)
- Banco de perguntas restrito a regressão das Notas de regra
- Execução real do experimento só com autorização do usuário (custo ~1.100 Decisões)
</requirements>

## Subtarefas

- [ ] 8.1 Tipo `playbook` (schema, modelo, integridade, materialização) com testes
- [ ] 8.2 Ajuste do prompt do curador e Lote de ~10 playbooks em staging
- [ ] 8.3 Opção `vault` na Versão do analista com testes
- [ ] 8.4 Comando e relatório do experimento com o Claude falso
- [ ] 8.5 Atualizar PRD/techspec do vault conforme a proposta
- [ ] 8.6 Rodar todos os testes

## Critérios de Sucesso

- Experimento reproduzível com o Claude falso; relatório comparando os braços
- Decisão sobre o Vault baseada na Métrica-alvo da Validação

## Testes da Tarefa

- [ ] Testes de unidade: schema/integridade/materialização do playbook; opção `vault` da Versão
- [ ] Testes de integração: experimento ponta a ponta com o Claude falso

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `tasks/prd-memoria-vault/proposta-foco-do-vault.md`, `triagem-lotes.md`
- `src/mercado/vault/{schema,integridade,materializar}.py`, `prompts/vault/curador.md`, `src/mercado/analista/{versao,workspace}.py`
