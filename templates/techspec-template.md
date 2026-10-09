# Template de Especificação Técnica

## Resumo Executivo

[Breve visão técnica da abordagem. Resuma as decisões arquiteturais principais e a estratégia de implementação em 1-2 parágrafos.]

## Arquitetura do Sistema

### Visão Geral dos Componentes

[Componentes principais e responsabilidades:

- Nomes dos componentes e funções primárias **liste cada componente novo ou modificado** (módulos em `src/mercado/`, agentes/skills em `.claude/`, notas em `knowledge/`)
- Relacionamentos entre componentes
- Fluxo de dados (fonte externa → raw → Parquet/DuckDB → snapshot → agente → decisão → backtest → métricas → revisor)]

## Design de Implementação

### Interfaces Principais

[Interfaces principais (≤20 linhas por exemplo):

```python
class FonteDados(Protocol):
    def baixar(self, inicio: date, fim: date) -> Path: ...
    def carregar(self, caminho: Path) -> pl.DataFrame: ...
```

]

### Modelos de Dados

[Estruturas essenciais:

- Tabelas DuckDB/Parquet (colunas, chaves, particionamento)
- Schemas JSON (snapshot, decisão, métricas) — versionados em `schemas/`
- Frontmatter das notas do vault]

### Interfaces de Linha de Comando e Agentes

[Comandos `mercado …` (argumentos, saídas, códigos de erro) e contratos de agentes/skills do Claude Code (entrada, ferramentas permitidas, saída, invocação headless).]

## Pontos de Integração

[Somente se houver integrações externas:

- Fontes (B3, CVM, BCB, IBGE, yfinance…): URL, formato, limites, licença
- Autenticação/tokens
- Tratamento de erros, retentativas, cache e idempotência dos downloads]

## Integridade da Avaliação

[Como a implementação garante: ponto-no-tempo (anti-lookahead), viés de sobrevivência, ajuste de proventos, isolamento dos splits, reprodutibilidade (seeds, versões de dados e de prompt).]

## Abordagem de Testes

### Testes Unidade

[Componentes principais, mocks (apenas serviços externos/LLM), cenários críticos, casos sintéticos com resultado conhecido.]

### Testes de Integração

[Componentes testados juntos, fixtures de dados reais pequenos (ex.: um mês de COTAHIST).]

### Testes de Sanidade / Regressão de Resultados

[Ex.: buy-and-hold BOVA11 reproduz retorno; snapshot de D não contém dados > D; payoff de opções no vencimento confere.]

## Sequenciamento de Desenvolvimento

### Ordem de Construção

[1. Primeiro componente (por que primeiro)
2. Segundo componente (dependências)
3. Subsequentes
4. Integração e testes]

### Dependências Técnicas

[Dependências bloqueantes: dados que precisam estar baixados, PRDs anteriores, ferramentas.]

## Monitoramento e Observabilidade

[Logs (níveis e onde ficam), relatórios de cada rodada em `runs/`, métricas de qualidade de dados, custo/uso do Claude Code por rodada.]

## Considerações Técnicas

### Decisões Principais

[Escolhas e justificativas, trade-offs, alternativas rejeitadas. Decisões difíceis de reverter → ADR em `docs/adr/`.]

### Riscos Conhecidos

[Desafios, mitigações, áreas que precisam de pesquisa.]

### Conformidade com Padrões

[Liste as regras de `CLAUDE.md`, ADRs em `docs/adr/` e termos de `CONTEXT.md` que se aplicam.]

### Arquivos relevantes e dependentes

[Arquivos a criar/modificar, dependentes e de teste.]
