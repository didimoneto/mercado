# PRD — Motor de backtest (`prd-backtest`)

## Resumo Executivo

### O problema
Sem um simulador fiel, não dá para saber se uma Versão do analista é melhor que outra, nem se ela supera o CDI e o IBOV. Ferramentas web gratuitas não cobrem opções da B3, tributação brasileira nem dados ponto-no-tempo. Um simulador otimista (execução no preço do sinal, sem custos, sem IR, opções sem liquidez negociadas à vontade) produz um agente que parece bom só no papel.

### O que muda para o usuário
O usuário passa a ter um motor local que recebe Ordens padronizadas e simula pregão a pregão, de 2012 até hoje, com:
- a Conta simulada e as Regras de risco;
- custos, IR mensal e caixa rendendo CDI;
- proventos;
- exercício e vencimento de opções.

Cada Rodada gera métricas e um dashboard HTML interativo. Quatro estratégias de referência sem LLM servem como benchmark e como detector de bugs.

### Pontos a validar
- [ ] Simular buy & hold de BOVA11 e obter o retorno do ETF no período, descontados só os custos de entrada.
- [ ] Simular "100% CDI" e obter exatamente o CDI acumulado.
- [ ] Rodar a estratégia aleatória e ver resultado próximo do benchmark menos custos, sem lucro sistemático.
- [ ] Rodar a venda coberta mensal e ver exercícios, vencimentos e prêmios corretamente refletidos no caixa e nas posições.
- [ ] Enviar uma Ordem que viole as Regras de risco e vê-la ajustada ou recusada, com o motivo registrado.
- [ ] Abrir o dashboard de uma Rodada e ver curva de patrimônio vs IBOV e CDI, drawdown, trades e IR pago.
- [ ] Comparar duas Rodadas lado a lado no dashboard comparativo.

### Fora de escopo
- O analista, a geração de Decisões e a conversão de Decisão em Ordens (PRD `analista`).
- Promoção de Versões e Ciclo de melhoria (PRD `revisor`).
- Execução em tempo real e Paper trading (PRD `modo-ao-vivo`).

## Visão Geral

Este é o PRD #3 do roadmap (`tasks/ROADMAP.md`). Ele depende do PRD `dados-b3` e é o juiz de todo o sistema. O motor é determinístico e não chama LLM (ADR 0001). Ele lê Ordens de arquivos em disco e dados exclusivamente via `BaseEm` (ADR 0007), e produz métricas e relatórios. A Métrica-alvo (ADR 0003) e os Splits (ADR 0002) são calculados aqui. O motor também precisa servir ao Paper trading (PRD 6) sem reescrita: a mesma lógica de execução, avançando um pregão por vez.

## Objetivos

- **Fidelidade de benchmarks**: buy & hold de BOVA11 com erro ≤ 0,5 p.p. ao ano frente ao retorno ajustado do próprio ETF na base; "100% CDI" com erro ≤ 0,01% no período.
- **Detector de viés**: a estratégia aleatória (média de ≥ 20 sementes) tem retorno médio dentro do intervalo "benchmark menos custos ± 2 desvios", em cada Split.
- **Correção contábil**: em 100% dos pregões, patrimônio = caixa + valor de mercado das posições; nenhuma posição negativa em ações; nenhuma opção vendida sem cobertura.
- **Reprodutibilidade**: a mesma entrada (Ordens + base + configuração) gera resultados idênticos byte a byte.
- **Desempenho**: uma Rodada completa de 2012–2025 com uma estratégia de referência em ≤ 5 minutos num notebook (sem contar o tempo do LLM).
- **Métricas por Split**: toda métrica é calculada e reportada separadamente para Treino, Validação e Teste, e o Teste só é calculado quando pedido explicitamente.

## Histórias de Usuário

- Como **usuário**, eu quero rodar as estratégias de referência e ver se elas batem com o esperado, para confiar no motor antes de testar o analista.
- Como **usuário**, eu quero abrir um dashboard por Rodada e comparar Rodadas, para entender onde uma Versão ganha ou perde.
- Como **analista** (via PRD 4), eu quero que minhas Ordens sejam executadas de forma realista, para que meu desempenho reflita minhas teses e não artefatos do simulador.
- Como **revisor** (PRD 5), eu quero cada trade com Tese, entrada, saída, motivo da saída e resultado, para classificar erros.
- Como **revisor**, eu quero ver no Treino o detalhe por trade, na Validação só agregados, e no Teste nada (ADR 0002).
- Como **modo ao vivo** (PRD 6), eu quero avançar a mesma Conta simulada um pregão por vez.

Casos extremos:
- Ordem para ativo que não negocia em D+1 (suspensão, deslistagem).
- Gap de abertura além do stop; stop e alvo tocados no mesmo pregão.
- Stop atingido no próprio pregão de entrada (vira day trade, com tributação própria).
- Desdobramento ou grupamento com posição aberta; dividendo com venda coberta americana ITM.
- Opção sem negócio por vários pregões; vencimento em feriado; exercício parcial de trava.
- Ativo deslistado com posição aberta.
- Caixa insuficiente para put vendida coberta por caixa ou para exercício.

## Funcionalidades Principais

### F1. Contrato de Ordens
O motor aceita um único formato de Ordem, usado tanto pelo analista (via PRD 4) quanto pelas estratégias de referência.
- **RF-01**: Uma Ordem descreve: Data de decisão, instrumento (ação/ETF, call, put, trava de alta, trava de baixa, venda coberta, put vendida coberta), ativo(s) e séries, direção (abrir/fechar/ajustar), stop, alvo, convicção, prazo máximo, identificador da Tese e texto da Tese.
- **RF-02**: Ordens inválidas (formato, ativo fora do Universo em D, instrumento não permitido) são rejeitadas com motivo registrado e não interrompem a Rodada.
- **RF-03**: O contrato é versionado. Uma Rodada registra qual versão do contrato usou.

### F2. Simulação pregão a pregão
- **RF-04**: A simulação avança por Pregões. Ordens de D são executadas no pregão D+1.
- **RF-05**: Execução na abertura de D+1 com slippage proporcional à liquidez do ativo. A ordem não executa se o ativo não negociar em D+1 e é registrada como não executada.
- **RF-06**: Stops e alvos são verificados a cada pregão contra mínima e máxima. Gap além do stop executa na abertura. Se stop e alvo forem tocados no mesmo pregão, assume-se o stop.
- **RF-07**: Prazo máximo vencido fecha a posição na abertura seguinte.
- **RF-08**: Rodadas amostradas: nos pregões sem Decisão, o motor só gerencia stops, alvos, prazos, proventos e vencimentos. A carteira é contínua.

### F3. Regras de risco e dimensionamento
- **RF-09**: O motor calcula o tamanho de cada posição a partir de stop e convicção. A perda até o stop é ≤ 1% do patrimônio por operação, o prêmio de opção comprada ≤ 2%, e os tetos de exposição (por ativo, por setor, total em opções) ficam em configuração.
- **RF-10**: Ordem que exceda limites é reduzida ao máximo permitido. Se ficar abaixo do lote mínimo, é recusada. O motivo é sempre registrado.
- **RF-11**: Instrumentos proibidos (venda a descoberto, opção vendida sem cobertura) são sempre recusados.
- **RF-12**: As Regras de risco são parâmetros versionados em configuração, editáveis pelo revisor (ADR 0004) e registrados em cada Rodada.

### F4. Opções
- **RF-13**: Opções sem negócio no pregão são marcadas por preço teórico, com a vol implícita do último negócio. Entrada e saída só em pregão com negócio na série, ou no vencimento.
- **RF-14**: No vencimento, opções dentro do dinheiro (≥ R$ 0,01) são exercidas, gerando compra ou venda do ativo-objeto ao strike. Fora do dinheiro, viram pó. Vale a regra de vencimento da época (3ª segunda-feira até abr/2021, 3ª sexta-feira depois).
- **RF-15**: Calls americanas vendidas (venda coberta) são consideradas exercidas antecipadamente na data-com quando o dividendo supera o valor extrínseco da call.
- **RF-16**: Travas e vendas cobertas são tratadas como estruturas: o motor garante a cobertura durante toda a vida da posição e fecha as pernas de forma consistente.

### F5. Caixa, proventos e eventos corporativos
- **RF-17**: Caixa livre rende 100% do CDI diário.
- **RF-18**: O direito a proventos nasce na data-com e o crédito ocorre na data de pagamento. JCP é creditado líquido do IR retido vigente (15% até 2025, 17,5% desde 2026).
- **RF-19**: Desdobramentos, grupamentos e bonificações ajustam a quantidade e o preço médio das posições abertas. Frações são liquidadas em dinheiro.
- **RF-20**: Posição em ativo deslistado é liquidada pelo último preço negociado, com registro.

### F6. Custos e tributação
- **RF-21**: Custos por operação: emolumentos da B3 conforme a tabela vigente em cada data (tabela de custos com vigência), corretagem zero e slippage.
- **RF-22**: IR apurado mensalmente:
  - 15% sobre ganho líquido em operações comuns;
  - isenção para meses com vendas de ações ≤ R$ 20 mil (a isenção não vale para ETFs nem para opções);
  - 20% em day trade;
  - IRRF retido conforme a regra vigente.
- **RF-23**: Compensação de prejuízos por natureza (operações comuns e day trade em separado), transportada sem prazo.
- **RF-24**: O IR é pago no último dia útil do mês seguinte, saindo do caixa.
- **RF-25**: Regras de custo e tributação são parametrizadas com vigência, para aplicar a regra válida em cada data do backtest.

### F7. Estratégias de referência
- **RF-26**: Buy & hold BOVA11 e 100% CDI (benchmarks).
- **RF-27**: Momentum top-N: compra os N ativos do Universo com maior retorno de 6–12 meses, rebalanceamento mensal.
- **RF-28**: Venda coberta mensal: BOVA11 + venda de call fora do dinheiro do vencimento seguinte.
- **RF-29**: Aleatória: Ordens válidas sorteadas com semente fixa. Múltiplas sementes por Rodada.
- **RF-30**: Todas usam o mesmo contrato de Ordens e as mesmas Regras de risco do analista.

### F8. Métricas
- **RF-31**: Por Rodada e por Split: retorno total e anualizado, Sharpe sobre CDI (Métrica-alvo), Sortino, volatilidade, drawdown máximo e duração, retorno vs IBOV e vs CDI, hit rate, payoff, expectativa por trade, turnover, custos e IR pagos, exposição média e taxa de Ordens recusadas ou não executadas.
- **RF-32**: Qualidade da Tese por trade: se o alvo ou o stop foi atingido primeiro, retorno máximo favorável e adverso durante a vida da posição, e motivo de saída.
- **RF-33**: Indicador de violação da restrição de drawdown (> 20%) destacado.

### F9. Saídas e visibilidade por Split
- **RF-34**: Cada Rodada grava em `runs/` os artefatos: configuração usada, Ordens recebidas, execuções, posições diárias, trades, eventos (proventos, exercícios, IR) e métricas em formato legível por máquina.
- **RF-35**: Dashboard HTML interativo por Rodada: curva de patrimônio vs IBOV e CDI, drawdown, exposição, tabela de trades filtrável, IR e custos por mês, métricas por Split.
- **RF-36**: Dashboard comparativo entre Rodadas/Versões: métricas lado a lado e curvas sobrepostas.
- **RF-37**: Uma visão para o revisor que respeita a visibilidade por Split: detalhe por trade no Treino, só agregados na Validação, Teste omitido, salvo quando o usuário pede explicitamente.

### F10. Execução incremental
- **RF-38**: O motor pode avançar uma Conta simulada existente pregão a pregão, persistindo o estado, para uso no Paper trading.

## Experiência do Usuário

- **Comandos de terminal** (`mercado backtest rodar …`, `mercado backtest comparar …`, `mercado backtest referencia …`) e uso a partir do Claude Code.
- **Fluxo**: escolher Ordens (arquivo de uma Rodada do analista ou estratégia de referência) + Split + configuração → rodar → abrir o dashboard HTML no navegador → comparar com outras Rodadas.
- **Dashboard**: abre offline no navegador, sem servidor. Gráficos interativos (zoom, hover, filtro de trades). Cabeçalho com o aviso de que é simulação e não recomendação.
- **Erros**: mensagens dizem qual Ordem foi recusada e por quê; Rodada com base não apta é recusada.

## Integridade dos Dados e da Avaliação

- **Ponto-no-tempo**: o motor lê dados só via `BaseEm`. Ao processar o pregão t, usa `BaseEm(t)`. Uma Ordem de D nunca é executada com preço de D.
- **Execução realista**: abertura de D+1 com slippage; stop prioritário sobre alvo; opções só negociadas em pregão com negócio na série.
- **Sobrevivência**: ativos deslistados existem na simulação até o último pregão e são liquidados.
- **Proventos e eventos**: aplicados nas datas reais (data-com, pagamento, ex), usando só eventos liberados.
- **Splits**: a Métrica-alvo é calculada na Validação. Treino e Validação podem rodar sempre. O Teste exige pedido explícito (`--incluir-teste`) e fica fora da visão do revisor (ADR 0002).
- **Benchmarks e estratégia aleatória** são a defesa contra bugs que inflam resultados. Uma Rodada com benchmarks fora da tolerância é marcada como suspeita.
- **Contaminação do LLM**: não se aplica ao motor (determinístico). O PRD 4 trata do analista.

## Restrições Técnicas de Alto Nível

- Depende da base do PRD `dados-b3` apta e acessada só por `BaseEm`.
- Determinístico, local, sem rede durante a simulação, sem LLM.
- Mesma lógica de execução para backtest e Paper trading.
- Dashboard HTML autocontido, abrível offline, de tamanho razoável (≤ ~20 MB por Rodada).
- Desempenho conforme os Objetivos.
- Tabelas de custos e tributação com vigência, pesquisadas e versionadas. A techspec confirma os números oficiais: a B3 anunciou mudança de tarifas em 2026 e a alíquota de opções precisa ser confirmada na legislação.

## Conformidade e Uso Responsável

- Simulação para uso pessoal e educacional. Nenhuma ordem real é enviada a corretora (não há integração com corretoras).
- O cálculo de IR é aproximado e serve só para a simulação. Não substitui apuração fiscal real.
- Dashboards trazem o aviso de que resultados passados simulados não garantem resultados futuros e não são recomendação de investimento.

## Fora de Escopo

- Geração de Decisões e conversão Decisão → Ordens (PRD `analista`).
- Promoção, Versões e Ciclo de melhoria (PRD `revisor`).
- Agendamento e Notícias do Paper trading (PRD `modo-ao-vivo`).
- Venda a descoberto de ações, opções vendidas descobertas, futuros, aluguel de ações, margem e alavancagem.
- Simulação intradiária e livro de ofertas.
- Integração com corretoras e envio de ordens reais.
- Otimização automática de parâmetros das estratégias de referência.
- Tributação completa (come-cotas, declaração anual, DARF real).
