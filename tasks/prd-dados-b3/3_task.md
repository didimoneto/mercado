---
status: completed
title: "Tarefa 3.0: Regras de liberação, tabelas Parquet e API BaseEm(D) com teste anti-lookahead"
type: data
complexity: high
dependencies: [2]
---

# Tarefa 3.0: Regras de liberação, tabelas Parquet e API BaseEm(D) com teste anti-lookahead

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Construir o contrato central da base: toda linha tem `publicado_em`, `liberado_em` e `qualidade`, e os consumidores só leem por `BaseEm(D)`, que devolve apenas o que estava liberado no fechamento de D. Esta tarefa vem cedo para que cada fonte das tarefas seguintes já nasça testada contra o anti-lookahead (ADR 0007).

<requirements>
- `regras/liberacao.py` implementa exatamente a tabela "Cálculo de liberado_em" da techspec (fechamento às 17h; data sem hora → próximo pregão **após** a publicação)
- `tabelas/schemas.py` com os schemas canônicos e as colunas comuns (`publicado_em`, `liberado_em`, `qualidade`, `fonte`, `carga_id`)
- `tabelas/registro.py`: para cada tabela, chave, se é versionada e coluna de versão
- Escrita idempotente em `data/parquet/<tabela>/ano=AAAA/` (reescrita por partição; mesma entrada → mesmo arquivo)
- `pit/base_em.py`: `BaseEm(D)` com os métodos da techspec; views DuckDB filtradas por `liberado_em <= D`; tabelas versionadas devolvem a maior versão liberada até D; `BaseEm.sql()` só enxerga views filtradas
- `BaseEm` lê `data/estado.json` e levanta `BaseNaoApta` se `apta=false` (a menos de `permitir_nao_apta=True`). Nesta tarefa o estado pode ser escrito manualmente nos testes; a geração real vem na tarefa 8
- Migrar `pregoes`, `precos` e `opcoes` da tarefa 2 para os schemas canônicos (preços: liberado no próprio pregão)
- Subcomando `mercado dados consultar --em D "<sql>"`
</requirements>

## Subtarefas

- [x] 3.1 Testes de `liberacao` caso a caso (cada linha da tabela da techspec, sexta→segunda, véspera de feriado) e implementação
- [x] 3.2 Schemas e registro de tabelas com testes de validação de schema
- [x] 3.3 Escritor/leitor Parquet particionado e idempotente com testes (hash igual em duas escritas)
- [x] 3.4 `BaseEm` (views filtradas, versão vigente, `BaseNaoApta`) com testes usando tabelas sintéticas, incluindo uma tabela versionada com v1/v2
- [x] 3.5 **Teste de propriedade (hypothesis)**: para D aleatório em cada Split, toda tabela registrada tem `max(liberado_em) <= D` via `BaseEm(D)`; esse teste deve varrer automaticamente toda tabela adicionada ao registro no futuro
- [x] 3.6 Adaptar a fonte COTAHIST aos schemas canônicos
- [x] 3.7 Subcomando `consultar`
- [x] 3.8 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Interfaces Principais" (`BaseEm`, `liberado_em`), "Modelos de Dados" (colunas comuns) e "Integridade da Avaliação" (tabela de liberação e versionamento).

## Critérios de Sucesso

- Nenhum caminho público de leitura devolve dado com `liberado_em > D`
- O teste de propriedade cobre todas as tabelas registradas sem precisar ser editado quando uma tabela nova entra
- Tabela versionada: `BaseEm(antes_v2)` devolve v1 e `BaseEm(depois_v2)` devolve v2
- `BaseEm` recusa base não apta

## Testes da Tarefa

- [x] Testes de unidade: liberação, schemas, escrita idempotente, seleção de versão, BaseNaoApta
- [x] Testes de integração: COTAHIST de fixture → Parquet canônico → `BaseEm(D).precos()`/`opcoes()`; teste de propriedade anti-lookahead

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/regras/liberacao.py`, `src/mercado/tabelas/{schemas,registro}.py`, `src/mercado/pit/base_em.py`
- `tests/unit/regras/test_liberacao.py`, `tests/integracao/test_anti_lookahead.py`
- `docs/adr/0007-baseem-porta-unica-de-leitura.md`
