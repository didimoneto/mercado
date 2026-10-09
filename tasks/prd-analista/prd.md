# PRD — Agente analista e Rodadas (`prd-analista`)

## Resumo Executivo

### O problema
Os dados ponto-no-tempo, o Vault e o motor de backtest só geram valor quando um agente os usa para decidir. Falta o próprio analista: alguém que, em cada Data de decisão, olhe o mercado como ele era naquele dia, consulte o conhecimento, revise a carteira e proponha operações com Tese, stop e alvo. Falta também a forma de rodar esse analista ao longo da história de modo reproduzível, comparável entre Versões e protegido contra conhecimento do futuro.

### O que muda para o usuário
O usuário passa a ter um analista versionado (v001, v002…) que, a cada Data de decisão:
- recebe um Snapshot do mercado e uma cópia filtrada do Vault;
- revisa cada posição aberta e propõe até 3 operações novas com ações, ETFs e opções;
- explica cada operação numa Tese.

As Decisões viram Ordens, são executadas pelo motor de backtest e geram métricas e dashboard. Uma Rodada amostrada custa ~200 decisões no Treino. A Rodada completa, mais um modo anonimizado, servem para confirmar uma Versão candidata e estimar o quanto o modelo "lembra" da história.

### Pontos a validar
- [ ] Gerar o Snapshot de uma data de 2015 e conferir que nenhum dado, nota ou nome posterior a essa data aparece.
- [ ] Rodar uma Decisão isolada e ler a Decisão em markdown: revisão de cada posição aberta, até 3 operações novas, Tese e invalidação.
- [ ] Rodar uma Rodada amostrada da v001 no Treino de ponta a ponta e abrir o dashboard.
- [ ] Interromper a Rodada no meio e retomá-la sem refazer Decisões já tomadas.
- [ ] Rodar a mesma Rodada nomeada e anonimizada e ver o indicador de contaminação no relatório.
- [ ] Ver que duas Versões diferentes decidiram exatamente nas mesmas datas numa Rodada amostrada.
- [ ] Forçar uma resposta inválida do analista e ver a Data de decisão tratada como "sem novas posições", com registro.

### Fora de escopo
- Revisor, Lições, Propostas e Promoção (PRD `revisor`).
- Paper trading, Notícias e Diário (PRD `modo-ao-vivo`).
- Mudanças no motor, na base ou no Vault (PRDs 1–3).

## Visão Geral

Este é o PRD #4 do roadmap (`tasks/ROADMAP.md`). Ele depende dos PRDs `dados-b3` (`BaseEm`), `memoria-vault` (cópia filtrada do Vault e executor headless) e `backtest` (contrato de Ordens, `avancar`, métricas e dashboard). Ele entrega quatro coisas:

1. **O Snapshot**: tudo o que o analista vê do mercado em D.
2. **O analista**: um agente do Claude Code em modo headless, com prompt versionado.
3. **A conversão de Decisão em Ordens.**
4. **A orquestração de Rodadas**: amostradas, completas, nomeadas e anonimizadas, retomáveis.

Como a Decisão depende da carteira atual, o motor e o analista se alternam ao longo da Rodada, comunicando-se por arquivos em disco (ADR 0011, que atualiza o ADR 0001).

## Objetivos

- **Validade**: ≥ 98% das Decisões de uma Rodada são válidas na primeira ou na segunda tentativa. O restante é tratado como "sem novas posições" e contabilizado.
- **Anti-lookahead**: 0 ocorrências de dados, notas, nomes ou datas posteriores a D no Snapshot e na cópia do Vault, verificado automaticamente em toda Rodada.
- **Comparabilidade**: Rodadas amostradas de Versões diferentes no mesmo Split usam 100% das mesmas Datas de decisão.
- **Custo controlado**: Rodada amostrada no Treino com ~200 Decisões e na Validação com ~75. Tempo e uso registrados por Decisão e por Rodada.
- **Retomada**: uma Rodada interrompida é retomada perdendo no máximo a Decisão em andamento.
- **Linha de base**: a v001 é avaliada em Treino e Validação contra as Estratégias de referência. A Métrica-alvo (Sharpe sobre CDI na Validação) da v001 fica registrada como ponto de partida para o revisor. Não há meta de desempenho para a v001.
- **Contaminação medida**: em toda Rodada completa, a diferença de Métrica-alvo entre o modo nomeado e o anonimizado é reportada.

## Histórias de Usuário

- Como **usuário**, eu quero rodar uma Versão do analista sobre um Split com um comando, para obter métricas e dashboard comparáveis às Estratégias de referência.
- Como **usuário**, eu quero ler cada Decisão em linguagem clara (cenário, revisão das posições, operações, Teses), para entender e auditar o raciocínio.
- Como **usuário**, eu quero aprovar o prompt da v001 antes de congelá-la, para que o ponto de partida reflita minha visão.
- Como **usuário**, eu quero saber quanto do desempenho pode vir de o modelo "lembrar" a história, para não me iludir com o backtest.
- Como **analista** (agente), eu quero um Snapshot com um resumo e detalhes navegáveis e o Vault filtrado, para aprofundar só onde importa.
- Como **revisor** (PRD 5), eu quero as Decisões, os Snapshots e o que o analista consultou no Vault, para diagnosticar erros e propor mudanças.
- Como **motor de backtest**, eu quero receber Ordens válidas no contrato v1, sem saber se vieram de um LLM ou de uma Estratégia de referência.

Casos extremos:
- Universo do mês sem opções líquidas para um objeto.
- Carteira cheia (tetos de exposição atingidos) e o analista ainda propõe operações.
- Analista propõe ativo fora do Universo, instrumento proibido ou stop do lado errado.
- Decisão que fecha uma perna de uma estrutura.
- Data de decisão em véspera de vencimento de opções.
- Erro, recusa ou estouro de tempo do Claude Code. Limite de uso do plano atingido no meio da Rodada.
- Mudança de mês no meio da Rodada, com o Universo novo e uma posição aberta fora dele.

## Funcionalidades Principais

### F1. Snapshot
- **RF-01**: Para cada Data de decisão, gerar um Snapshot composto de um resumo e de arquivos de detalhe navegáveis, todos derivados exclusivamente de `BaseEm(D)` e do estado da Conta simulada em D.
- **RF-02**: O resumo contém: mercado (IBOV, volatilidade, amplitude), macro (juros, inflação, câmbio, expectativas Focus, curva), Universo ranqueado com métricas técnicas e fundamentalistas principais, Eventos recentes e próximos (resultados, proventos), calendário de vencimentos de opções e a carteira atual (posições, P&L, Teses, stops e alvos, dias em aberto, exposição e margem disponível pelas Regras de risco).
- **RF-03**: Os detalhes trazem, por ativo do Universo: histórico de preços e indicadores técnicos (tendência, momento, volatilidade, volume), fundamentos e indicadores, Eventos e proventos. Por objeto de opções: a cadeia de opções líquidas com vol implícita, gregas e superfície resumida.
- **RF-04**: Os indicadores técnicos usados no Snapshot são calculados ponto-no-tempo.
- **RF-05**: O conteúdo e o formato do Snapshot são versionados (schema do Snapshot), e a versão do schema faz parte da Versão do analista.

### F2. Modo anonimizado
- **RF-06**: Em modo anonimizado, tickers e nomes de empresas viram códigos estáveis dentro da Rodada, datas viram relativas (pregão 0, 1, …), preços são normalizados (base 100) e setor e fundamentos são mantidos. Os níveis macro são mantidos (o vazamento de época é aceito e registrado).
- **RF-07**: No modo anonimizado, a cópia do Vault exclui Casos, que identificariam empresas e épocas.
- **RF-08**: As Decisões anonimizadas são traduzidas de volta para os ativos reais antes de virar Ordens.

### F3. Analista
- **RF-09**: O analista é um agente do Claude Code em modo headless que lê o Snapshot e a cópia filtrada do Vault em D, sem acesso à web, ao repositório nem à base de dados.
- **RF-10**: A Versão define: prompt do analista, modelo e nível de esforço, versão do schema do Snapshot, commit do Vault e Regras de risco.
- **RF-11**: O prompt da v001 é rascunhado pelo Claude, com processo de análise em etapas (macro → setor → ativo → instrumento → risco), checklist por tipo de operação e instruções de uso do Vault, e só é congelado após a aprovação do usuário.

### F4. Decisão
- **RF-12**: A Decisão é estruturada e validada por schema. Ela contém:
  - leitura do cenário;
  - revisão obrigatória de cada posição aberta (manter, ajustar stop/alvo ou fechar, sempre com justificativa);
  - de 0 a 3 operações novas, cada uma com instrumento, ativo/séries, stop, alvo, referência do gatilho (objeto ou prêmio), convicção (1–5), prazo, Tese e gatilho de invalidação;
  - notas do Vault consultadas.
- **RF-13**: "Nenhuma operação nova" é uma Decisão válida.
- **RF-14**: Decisão inválida (formato, regra violada) gera uma nova tentativa com a mensagem de erro. Se falhar de novo, a Data de decisão vira "sem novas posições", mantendo as posições abertas, com registro.
- **RF-15**: Cada Decisão é gravada também em markdown legível.

### F5. Conversão em Ordens
- **RF-16**: Cada item da Decisão vira Ordens no contrato v1 do motor. Itens que o motor rejeitaria por regra (fora do Universo, instrumento proibido, stop incoerente) são rejeitados já na conversão, com motivo visível na próxima Decisão.

### F6. Rodadas
- **RF-17**: Uma Rodada roda uma Versão sobre um Split, alternando motor e analista: o motor avança até a próxima Data de decisão, o Snapshot é gerado com a Conta em D, o analista decide, e as Ordens entram no motor.
- **RF-18**: Rodada amostrada: Datas de decisão a cada 10 pregões, com deslocamento fixo, idênticas para todas as Versões no mesmo Split. Nos demais pregões, só o motor atua.
- **RF-19**: Rodada completa: Decisão em todo pregão. Roda nomeada e anonimizada, e reporta a diferença de Métrica-alvo como indicador de contaminação.
- **RF-20**: O Teste só roda por pedido explícito do usuário (ADR 0002).
- **RF-21**: A Rodada é retomável: cada Decisão concluída e o estado da Conta são persistidos antes da próxima.
- **RF-22**: Rodadas independentes (Splits diferentes, modo nomeado e anonimizado) podem rodar em paralelo.
- **RF-23**: Recusar a Rodada se a base não estiver apta ou se a integridade do Vault falhar.

### F7. Registros para o revisor
- **RF-24**: Para cada Decisão, guardar: o Snapshot (ou referência reproduzível a ele), a Decisão bruta e em markdown, as notas do Vault lidas, tentativas e erros, tempo e uso.
- **RF-25**: Respeitar a visibilidade por Split ao expor registros ao revisor: Treino com detalhe completo, Validação só com agregados, Teste nada.

### F8. Verificação de vazamento
- **RF-26**: Toda Rodada verifica automaticamente cada Snapshot e cada cópia do Vault contra a lista de dados posteriores a D (datas, nomes de Casos ocultos e, no modo anonimizado, tickers e nomes reais). Um vazamento invalida a Rodada.

## Experiência do Usuário

- **Comandos de terminal** a partir do Claude Code: rodar uma Rodada (Versão, Split, amostrada ou completa, nomeado ou anonimizado), rodar uma Decisão isolada numa data (para depuração), retomar, listar Versões, congelar uma Versão nova.
- **Leitura**: a pasta da Rodada traz o dashboard do motor e uma pasta de Decisões em markdown, abríveis no Obsidian (ex.: cenário do dia, carteira revisada, operações com Tese).
- **Progresso**: a Rodada mostra Decisões feitas/total, tempo estimado e uso acumulado. Ao fim, imprime um resumo com a Métrica-alvo e a comparação com as Estratégias de referência.
- **Aprovação do prompt da v001**: o usuário recebe o rascunho, edita ou aprova, e a v001 é congelada com commit.

## Integridade dos Dados e da Avaliação

- **Ponto-no-tempo**: o Snapshot é gerado só a partir de `BaseEm(D)` e da Conta em D. O Vault chega por cópia filtrada (ADR 0009). O analista roda em modo restrito, sem web, repositório nem base (ADR 0009). Uma verificação automática de vazamento roda em toda Rodada (RF-26).
- **Contaminação do LLM**: o modelo pode conhecer a história. Por isso:
  - resultados de 2012–2025 só valem para comparar Versões entre si (ADR 0002);
  - toda Rodada completa roda também anonimizada, e a diferença é reportada;
  - a medida absoluta de desempenho é o Paper trading (PRD 6).
- **Splits**: Rodadas amostradas no Treino e na Validação; Teste só por pedido explícito. O revisor vê o Treino em detalhe e a Validação só em agregados.
- **Comparabilidade**: as mesmas Datas de decisão entre Versões. A Versão congela tudo o que influencia a Decisão, e a Rodada registra o modelo efetivamente usado.
- **Reprodutibilidade**: o LLM não é determinístico. A Rodada guarda Snapshots e Decisões para que o backtest possa ser refeito a partir das Decisões gravadas sem chamar o LLM.
- **Sobrevivência**: o Universo de D (PRD 1) inclui ativos depois deslistados. O analista não sabe quais serão.

## Restrições Técnicas de Alto Nível

- O motor LLM é o Claude Code em modo headless, no plano do usuário (ADR 0001), com o executor e o modo restrito definidos no PRD `memoria-vault`.
- Depende de: `BaseEm` e Base apta (PRD 1), cópia filtrada do Vault e integridade (PRD 2), contrato de Ordens v1, `avancar`, métricas e dashboard (PRD 3).
- O tamanho do Snapshot precisa caber confortavelmente no contexto do modelo, e o resumo precisa ser lido sem abrir os detalhes.
- Decisões dentro de uma Rodada são sequenciais (a Decisão depende da carteira). O paralelismo é só entre Rodadas.
- O limite de uso do plano pode interromper Rodadas. A retomada é obrigatória.

## Conformidade e Uso Responsável

- Uso pessoal e educacional. As Decisões são simuladas e não constituem recomendação de investimento. As saídas em markdown e o dashboard trazem esse aviso.
- Nenhuma integração com corretoras e nenhuma ordem real.
- Prompts, Snapshots e Decisões ficam locais, no repositório privado do usuário (Snapshots grandes podem ficar fora do git).

## Fora de Escopo

- Revisor, Lições, Propostas, Promoção e Ciclo de melhoria (PRD `revisor`). Este PRD só registra o que o revisor vai consumir.
- Paper trading, Notícias, Série sombra e Diário (PRD `modo-ao-vivo`).
- Múltiplos analistas especializados ou debate entre agentes (possível evolução futura).
- Execução de ordens reais e integração com corretoras.
- Alterar o contrato de Ordens ou o motor (PRD 3).
- Dados intradiários.
