# Plano — Agente expert em B3 (memória + analista + backtest + revisor)

## Contexto
Pasta `/home/didimo/mercado` está vazia (sem git). Objetivo: um agente que conhece mercado financeiro (técnica, fundamentalista, macro/micro, derivativos), analisa dados atuais da B3 e sugere ativos e operações com opções (calls/puts), validado em backtest histórico local, com um revisor que melhora prompts e conhecimento iterativamente.

Decisões do usuário:
- Conhecimento: **só fontes abertas**.
- Horizonte: **swing + position + opções**, opções **já no MVP**.
- Motor LLM: **o próprio Claude Code** (subagentes `.claude/agents/` + skills), sem API paga. Python só para dados, indicadores, backtest e métricas.

Princípio central: **o loop do revisor só tem sentido com uma métrica confiável e dados fora da amostra**. Por isso o backtest e a separação treino/validação/teste vêm antes do agente.

## Arquitetura
```
mercado/
  pyproject.toml            # uv + Python 3.12 (sistema tem 3.8/3.10; uv instala 3.12)
  CLAUDE.md                 # regras do projeto (as-of date, sem lookahead, formato de saída)
  data/                     # gitignored: raw/, parquet/, mercado.duckdb
  src/mercado/
    ingest/  cotahist.py  cvm.py  bcb.py  ibge.py  brapi.py
    adjust.py               # ajuste de proventos/desdobramentos (COTAHIST não é ajustado)
    features/ tecnicos.py  fundamentos.py  opcoes.py (Black-Scholes, IV, gregas com CDI)
    snapshot.py             # gera "pacote de dados" ponto-no-tempo para uma data D
    backtest/ engine.py  custos.py (emolumentos B3, corretagem, IR swing 15%/opções)  metricas.py
    cli.py                  # `mercado snapshot --as-of 2023-05-12`, `mercado backtest ...`
  knowledge/                # MEMÓRIA do agente (markdown, versionada no git)
    00-indice.md
    fundamentos/ tecnica/ macro/ micro/ derivativos/ gestao-de-risco/ b3-regras/ tributacao/
    licoes/                 # aprendizados gerados pelo revisor (com evidência do backtest)
    fontes.md               # cada fonte com URL e licença
  .claude/
    agents/ analista.md  revisor.md  curador.md
    skills/ consultar-conhecimento/  analisar-mercado/  rodar-backtest/
  prompts/versions/         # v001, v002… do prompt do analista + changelog
  runs/                     # saídas de cada rodada (decisões JSON, métricas, revisão)
```

## Fase 0 — Ambiente
- `git init`, `uv init`, Python 3.12 via `uv python install 3.12`.
- Deps: pandas/polars, duckdb, pyarrow, numpy, scipy, httpx, yfinance (apoio), pytest.

## Fase 1 — Camada de dados (gratuita, ponto-no-tempo)
- **B3 COTAHIST** (arquivos anuais oficiais): ações, ETFs, FIIs, BDRs e **opções** (mercados 070 call / 080 put, com strike e vencimento). Inclui deslistados → evita viés de sobrevivência.
- **Ajuste de proventos**: fatores via eventos corporativos (B3/yfinance `actions`), aplicados só retroativamente à data D.
- **CVM dados abertos** (DFP/ITR): fundamentos com **data de publicação** — usado só se publicado ≤ D.
- **BCB SGS** (Selic, CDI, IPCA, câmbio) e **Focus** (expectativas); **IBGE SIDRA** (PIB, desemprego).
- Cotação corrente no modo "ao vivo": yfinance `.SA` (brapi.dev free exige token e tem cota diária baixa — opcional). Cadeia de opções atual: COTAHIST diário (D-1) da B3.
- Tudo em Parquet + DuckDB. Período inicial sugerido: 2010–hoje.

## Fase 2 — Backtest local (antes do agente)
- Escolha local em vez de ferramentas web: TradingView grátis é limitado a Pine; QuantConnect não cobre B3/opções B3 bem.
- Motor event-driven simples, frequência diária, rebalanceamento semanal (decisão do agente às sextas, execução na abertura seguinte).
- Instrumentos: ação/ETF comprado/vendido, call/put comprada, travas (call spread, put spread), venda coberta. Exercício/expiração no vencimento real.
- Custos: emolumentos B3, slippage por liquidez (volume do COTAHIST), filtro de liquidez mínima em opções, IR.
- Métricas: retorno vs IBOV e CDI, Sharpe, Sortino, max drawdown, hit rate, payoff, turnover, e **qualidade da tese** (stop/alvo atingido como previsto).
- Sanidade: reproduz buy-and-hold do BOVA11/IBOV; estratégia aleatória ≈ benchmark menos custos.
- **Splits fixos**: treino 2012–2019 (revisor vê), validação 2020–2022 (revisor vê só métricas agregadas), **teste 2023–2025 travado** (rodado só ao fim de cada ciclo grande).

## Fase 3 — Memória (base de conhecimento aberta)
- Curador (subagente) monta `knowledge/` a partir de fontes abertas: B3 Educação, BCB (relatórios, glossário, Copom), CVM (cadernos/portal do investidor), Tesouro, IBGE, Wikipedia PT/EN, Investopedia (resumos próprios, sem copiar), papers abertos (SSRN/arXiv, ex.: momentum, value, low-vol no Brasil).
- Formato: notas markdown curtas e atômicas com frontmatter (`tema`, `fonte`, `confiança`), escritas com as próprias palavras + link; `00-indice.md` como mapa. Consulta via Grep/Read (sem vetor store no MVP; avaliar SQLite FTS/embeddings locais se crescer).
- **`knowledge/` é um vault Obsidian (second brain)**: notas atômicas com `[[wikilinks]]` entre conceitos (nomes únicos e estáveis, kebab-case), frontmatter YAML compatível com Dataview (`tema`, `tags`, `fonte`, `confianca`, `versao_origem`), MOCs (mapas de conteúdo) por área em vez de só `00-indice.md`. O agente lê os `.md` direto (Read/Grep e segue links como texto). Obsidian é só interface humana, sem dependência de plugin. `.obsidian/` versionado apenas com config mínima (Dataview, grafo).
  - `licoes/` linkam os conceitos que corrigem e a rodada de evidência; `diario/` recebe uma nota por dia do modo ao vivo (decisões + espaço para comentários do usuário, que o revisor também lê).
  - Teste `pytest` de integridade do vault: links quebrados, frontmatter obrigatório, notas órfãs.
- Inclui regras operacionais B3: vencimentos de opções, códigos de séries, lote, leilão, horário, tributação.

## Fase 4 — Agente analista
- `.claude/agents/analista.md` + skill `analisar-mercado`. Entrada: `mercado snapshot --as-of D` (preços, indicadores, fundamentos publicados, macro, cadeia de opções com IV/gregas, carteira atual). Consulta `knowledge/`.
- Saída **JSON estrito** validado por schema: `ticker, instrumento (acao/call/put/trava…), direcao, tamanho_%, entrada, stop, alvo, vencimento/strike, horizonte, tese, gatilho_invalidacao, confianca, notas_kb_usadas`.
- Regras de risco duras aplicadas pelo motor (não pelo LLM): risco máx. por trade, exposição total, perda máx. em opções.

### Ponte backtest ↔ analista (Claude Code como oráculo externo, via disco)
- Duas etapas desacopladas:
  1. `mercado decidir --versao v001 --datas treino` → para cada data D: gera `runs/v001/snapshots/D.json` e chama headless
     `claude -p --agent analista --output-format json --json-schema schemas/decisao.json --allowedTools Read,Grep,Glob < snapshot`
     (flags confirmadas em `claude --help`), grava `runs/v001/decisoes/D.json`. Retomável: pula datas já decididas.
  2. `mercado backtest --versao v001` → motor Python lê só os arquivos de decisão e simula. Testável com pytest sem LLM.
- JSON inválido / recusa / timeout: 1 nova tentativa; se falhar, registra em `runs/v001/erros.log` e trata a data como "sem novas posições" (não derruba a rodada). Taxa de falha entra nas métricas.
- O analista só tem acesso de leitura a `knowledge/` e ao snapshot (sem web, sem `data/`), para não vazar dados futuros.

## Fase 5 — Revisor e ciclo de melhoria
- `.claude/agents/revisor.md`: lê decisões + resultados realizados do **treino**, classifica erros (tese errada, timing, sizing, ignorou macro, opção cara/IV alta…), propõe: (a) nova versão do prompt em `prompts/versions/`, (b) notas em `knowledge/licoes/` com evidência.
- Promoção de versão só se melhora **validação** (não treino) acima de um limiar; teste só no fim. Tudo versionado no git (diff de prompt + métricas por versão em `runs/`).

## Riscos que o plano trata explicitamente
1. **Contaminação de memória do LLM** (o modelo "lembra" o que aconteceu com PETR4 em 2020). Anonimização é vazada (Selic+IPCA+câmbio identificam o mês) e esconder ticker/setor anula o conhecimento fundamentalista. Então:
   - Scores de backtest 2012–2025 são **relativos** (v001 vs v002 sob a mesma contaminação), não promessa de desempenho.
   - Flag `--anonimizar`: rodar nomeado e anonimizado; a diferença entre eles estima a contaminação.
   - **Métrica principal honesta = paper trading pós-corte de conhecimento (jul/2026→)**. Desde o dia 1 gravar snapshots e decisões diárias reais em `runs/live/` para essa janela crescer.
2. **Overfitting do revisor**: splits fixos e teste travado.
3. **Custo/limite de uso do Claude Code**: cada decisão é uma chamada de agente; decisões semanais com amostragem (ex.: 1 data/mês no treino nas primeiras rodadas), universo restrito (ex.: top 40 por liquidez + opções de PETR4/VALE3/BOVA11/ITUB4/BBDC4…).
4. Uso pessoal/educacional; **sem execução de ordens** reais.

## Ordem de entrega (MVP)
Por que a memória não é o passo 1: as notas ficam melhores quando citam exemplos reais da camada de dados, e as `licoes/` do revisor precisam do backtest para ter evidência. A estrutura de `knowledge/` e o curador podem começar em paralelo à Fase 1.

1. Fase 0 + COTAHIST (ações + opções) + BCB → DuckDB.
2. Backtest com estratégia baseline determinística (ex.: momentum + venda coberta) e testes de sanidade.
3. `snapshot` ponto-no-tempo + anonimização.
4. Base de conhecimento v1 (núcleo ~100–200 notas).
5. Analista v001 → rodada no treino → revisor → v002… → validação → teste.
6. Modo "ao vivo": snapshot de hoje → sugestões.

## Verificação
- Ingestão: fechamento ajustado vs yfinance `.SA` para ~20 tickers líquidos em datas aleatórias (tolerância pequena); IBOV/BOVA11 reconstruído confere.
- Opções: IV calculada para séries líquidas em faixa plausível; payoff no vencimento confere com preço do ativo.
- `pytest` para custos, ajuste de proventos, motor (casos sintéticos com resultado conhecido), anti-lookahead (snapshot de D não contém nenhum dado > D).
- Backtest reproduz retorno buy-and-hold BOVA11 no período.
- Ciclo completo: `runs/v001` e `runs/v002` com métricas de treino e validação lado a lado; relatório do revisor justificando cada mudança.
