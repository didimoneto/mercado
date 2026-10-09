---
status: pending
title: "Tarefa 3.0: Analista nas duas séries, Diário e registro de operações reais"
type: agent
complexity: medium
dependencies: [2]
---

# Tarefa 3.0: Analista nas duas séries, Diário e registro de operações reais

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Rodar a Versão vigente do analista nas duas séries a cada pregão (reuso do PRD 4) e escrever a nota do Diário com todas as seções do PRD, incluindo o bloco YAML em que o usuário registra o que fez com dinheiro real, lido nas execuções seguintes.

<requirements>
- Etapas `decidir_principal` e `decidir_sombra`: `analista.decidir` + `conversao` (PRD 4); artefatos em `aovivo/pregoes/<D>/{principal,sombra}/`; scanner de vazamento; limite de uso → etapa `falhou` para reprocessar
- `aovivo/diario.py` → `knowledge/diario/AAAA-MM-DD.md` no formato da techspec:
  - frontmatter `tipo: diario`, `data`, `versao`, `status`
  - aviso de simulação; cenário; carteira revisada; operações sugeridas com Tese, stop, alvo e invalidação; diferenças vs Série sombra
  - link para as Notícias (arquivo fora do Vault); resultado das Contas e das sugestões de ontem
  - bloco ```yaml mercado-real``` vazio para o usuário
- Leitura dos blocos `mercado-real` das notas anteriores (válido, vazio, malformado → alerta sem quebrar o job) → `aovivo/real.jsonl`
- Nota de falha (`status: falha`) quando o pregão não puder ser concluído
- Confirmar que o `materializar` (PRD 2) exclui `diario/` e que o Diário passa na integridade do Vault
</requirements>

## Subtarefas

- [ ] 3.1 Decisões nas duas séries com o Claude falso, com testes
- [ ] 3.2 Render do Diário com teste de conteúdo
- [ ] 3.3 Leitura do registro real com testes (válido, vazio, malformado)
- [ ] 3.4 Nota de falha com teste
- [ ] 3.5 Teste: o Diário não aparece na cópia materializada do Vault
- [ ] 3.6 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Modelos de Dados" (Diário) e PRD F5.

## Critérios de Sucesso

- Nota do dia completa a partir de Decisões do Claude falso
- Registro real lido corretamente e falhas de formato não quebram o job

## Testes da Tarefa

- [ ] Testes de unidade: render, leitura YAML
- [ ] Testes de integração: pregão sintético → Decisões → Diário; exclusão do Diário da cópia do Vault

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/aovivo/{diario,etapas}.py`, `knowledge/diario/`, `src/mercado/vault/materializar.py` (PRD 2)
