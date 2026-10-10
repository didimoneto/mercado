---
status: completed
title: "Tarefa 3.0: Visibilidade em D e cópia filtrada do Vault"
type: knowledge
complexity: high
dependencies: [1]
---

# Tarefa 3.0: Visibilidade em D e cópia filtrada do Vault

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Implementar "o Vault como visto em D": a regra de visibilidade por tipo de nota e a geração de uma cópia filtrada em que notas ocultas e qualquer menção a elas desaparecem. É o contrato com o analista (PRD 4) e com a avaliação (tarefa 6), e a principal defesa contra lookahead pelo Vault (ADR 0008, ADR 0009).

<requirements>
- `mercado/vault/temporal.py`: `visivel_em(nota, D, politica_licoes)` exatamente conforme a tabela "Visibilidade em D" da techspec; caso visível só se `data_conhecimento < D`; regra visível se `vigencia.inicio <= D`; política de Lições injetável, padrão = oculta; diário (inclusive no ao vivo) e staging nunca
- `mercado/vault/materializar.py`: `materializar(raiz, D, politica_licoes, destino)`:
  - copia só notas visíveis
  - remove link **e alias** de notas ocultas, embeds de notas ocultas e linhas/itens de lista que ficarem vazios
  - em regras: remove `fim` futuro do frontmatter; marca "revogada" se `fim <= D`
  - remove `lote`, `status` e `confianca` do frontmatter
  - em Lições, remove também `rodada`, `split` e `periodo_evidencia` (evidência; CONTEXT.md e `knowledge/licoes/README.md`)
  - nunca copia `licoes/_evidencia/` (evidência das Lições; exigência do PRD `revisor`)
  - grava `.origem.json` (hash do commit de `knowledge/`, D, lista de notas)
  - cache: mesmo conjunto visível → mesma cópia (hash)
- `mercado vault materializar --em D [--destino X]`
</requirements>

## Subtarefas

- [x] 3.1 Testes da tabela de visibilidade caso a caso (inclusive fronteira `data_conhecimento == D`) e implementação
- [x] 3.2 Testes de reescrita (link simples, com alias, com seção, embed, item de lista, linha mista) e implementação
- [x] 3.3 Regras com vigência e limpeza de frontmatter, com testes
- [x] 3.4 `.origem.json` e cache, com testes
- [x] 3.5 **Teste de propriedade (hypothesis)**: para D aleatório entre 2012 e hoje, sobre uma fixture com Casos e regras em várias datas, a cópia não contém arquivo, link, alias nem o nome de nenhuma nota oculta
- [x] 3.6 Comando CLI
- [x] 3.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Modelos de Dados" (tabela de visibilidade e reescrita de links), "Integridade da Avaliação" e "Interfaces Principais".

## Critérios de Sucesso

- Busca textual pelo nome de qualquer nota oculta na cópia retorna zero ocorrências
- Duas materializações do mesmo commit e mesma D produzem conteúdo idêntico
- Regra com fim futuro aparece sem o campo `fim`

## Testes da Tarefa

- [x] Testes de unidade: visibilidade, reescrita, regras, cache
- [x] Testes de integração: materializar fixture e Vault real; propriedade anti-lookahead

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/vault/{temporal,materializar}.py`, `src/mercado/cli.py`
- `tests/unit/vault/test_temporal.py`, `tests/unit/vault/test_materializar.py`, `tests/fixtures/vault_temporal/`
- `docs/adr/0008-vault-atemporal-com-casos-datados.md`, `docs/adr/0009-agentes-leem-copia-filtrada-do-vault.md`
