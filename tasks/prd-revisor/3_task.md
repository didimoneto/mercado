---
status: pending
title: "Tarefa 3.0: Plano de mudanças e aplicação na Versão nova"
type: agent
complexity: high
dependencies: []
---

# Tarefa 3.0: Plano de mudanças e aplicação na Versão nova

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Definir o Plano de mudanças que o revisor devolve, validá-lo (schema, regras e limites do usuário) e aplicá-lo em Python para criar e congelar uma Versão nova.

<requirements>
- `schemas/plano_mudancas.v1.json` + modelos (`PlanoMudancas`, `Mudanca`, `PedidoCuradoria`, `CategoriaErro`)
- Validação:
  - ≤ 3 mudanças, cada uma com padrão de erro, hipótese, efeito esperado e ids de evidência que existam no Treino
  - seção do prompt existente (marcação `<!-- secao: id -->`)
  - parâmetros dentro de `config/limites_revisor.yaml` (editável só pelo usuário)
  - Lições passam na regra atemporal da integridade do Vault
  - plano vazio é válido
- `revisor/aplicar.py`:
  - prompt: substituir ou adicionar seção por id
  - Lição nova em `knowledge/licoes/<id>.md` (tipo `licao`, `versao_origem`, `conceitos`) + evidência em `knowledge/licoes/_evidencia/<id>.json`; retirada de Lição com registro
  - parâmetros em `risco.yaml` da nova Versão
  - Propostas em `propostas/<id>.md` (status pendente); Pedidos em `propostas/curadoria/<id>.md`
  - integridade do Vault → `analista versao nova` + `congelar` (PRD 4)
- Confirmar que as tarefas do PRD 2 (regra atemporal em `licao`; `materializar` sem `_evidencia/`) e do PRD 4 (prompt seccionado) estão feitas; se não, fazê-las primeiro
</requirements>

## Subtarefas

- [ ] 3.1 Schema e modelos com testes
- [ ] 3.2 Validação semântica e limites com testes (um por regra)
- [ ] 3.3 Aplicação de cada tipo de mudança com testes
- [ ] 3.4 Versão nova congelada a partir de um plano, com teste de integração (repositório git temporário)
- [ ] 3.5 Teste: evidência da Lição não aparece na cópia materializada do Vault
- [ ] 3.6 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces Principais" (`Mudanca`, `PlanoMudancas`, seções do prompt) e "Modelos de Dados" (Lições, Propostas).

## Critérios de Sucesso

- Parâmetro fora do limite e Lição com ticker são rejeitados
- Versão nova criada, com diff de prompt restrito às seções alteradas

## Testes da Tarefa

- [ ] Testes de unidade: schema, validação, aplicação
- [ ] Testes de integração: plano → Versão congelada; evidência ausente na cópia do Vault

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `schemas/plano_mudancas.v1.json`, `src/mercado/revisor/{plano,aplicar}.py`, `config/limites_revisor.yaml`, `propostas/`, `knowledge/licoes/`
