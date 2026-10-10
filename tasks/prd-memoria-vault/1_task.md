---
status: completed
title: "Tarefa 1.0: Estrutura do Vault, leitura de notas e schemas de frontmatter"
type: knowledge
complexity: medium
dependencies: []
---

# Tarefa 1.0: Estrutura do Vault, leitura de notas e schemas de frontmatter

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Criar a pasta `knowledge/` como um vault Obsidian válido, com a estrutura de áreas, mapas de conteúdo vazios, modelos de nota e configuração mínima, mais o código que lê uma nota (frontmatter + wikilinks) e valida o frontmatter por tipo. Ao fim, o usuário abre `knowledge/` no Obsidian e navega pelos mapas, e o Python carrega o Vault inteiro como objetos `Nota`.

<requirements>
- Se o esqueleto do pacote (Tarefa 1.0 de `prd-dados-b3`) ainda não existir, criar o mínimo: `pyproject.toml` (uv, Python 3.12), `src/mercado/`, `src/mercado/cli.py` (typer) e pytest. Não duplicar se já existir
- Pastas: `fundamentalista/ tecnica/ macro/ micro/ derivativos/ estrategias-opcoes/ risco/ b3-regras/ tributacao/ setores/ comportamental/ academico/ casos/ licoes/ diario/ fontes/ _modelos/ _lotes/ _config/`
- `00-mapa.md` (raiz, com aviso de que não é recomendação de investimento) e um mapa de conteúdo (MOC) por área, linkados entre si
- Modelos Obsidian em `_modelos/` para cada tipo de nota (conceito, caso, regra, setor, moc, licao, diario, fonte), seguindo o frontmatter da techspec
- Formato das Lições (`licoes/README.md`) e do Diário (`diario/README.md`) documentados (RF-24, RF-25)
- `.obsidian/` mínima versionada (core plugins, grafo; Dataview em community-plugins); `.gitignore` com `knowledge/.obsidian/workspace*`
- `mercado/vault/nota.py`: `Nota` e `carregar_vault()` com `python-frontmatter`; wikilinks `[[x]]`, `[[x|alias]]`, `[[x#seção]]`, `![[x]]`; ignora `_lotes/` e `_modelos/` por padrão
- `mercado/vault/schema.py`: modelos pydantic do frontmatter por tipo (campos obrigatórios da techspec)
</requirements>

## Subtarefas

- [x] 1.1 Esqueleto mínimo do pacote, se necessário
- [x] 1.2 Estrutura de pastas, `00-mapa.md`, MOCs, READMEs de licoes/diario, `.obsidian/`
- [x] 1.3 Modelos de nota em `_modelos/`
- [x] 1.4 Testes e implementação de `nota.py` (frontmatter, todos os formatos de wikilink, nomes com acento)
- [x] 1.5 Testes e implementação de `schema.py` (cada tipo válido e inválido)
- [x] 1.6 Teste de integração: carregar o próprio `knowledge/` recém-criado sem erros
- [x] 1.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Visão Geral dos Componentes", "Modelos de Dados" (estrutura de pastas e frontmatter) e "Interfaces Principais" (`Nota`, `carregar_vault`).

## Critérios de Sucesso

- `knowledge/` abre no Obsidian; do mapa raiz chega-se a qualquer MOC em 1 clique
- Caso sem `data_conhecimento` e regra sem `vigencia` são rejeitados pelo schema
- Todos os formatos de wikilink são reconhecidos

## Testes da Tarefa

- [x] Testes de unidade: `nota.py`, `schema.py`
- [x] Testes de integração: carregar o Vault real

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `knowledge/` (estrutura completa), `.gitignore`
- `src/mercado/vault/{nota,schema}.py`
- `tests/unit/vault/`
