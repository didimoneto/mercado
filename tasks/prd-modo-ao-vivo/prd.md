# PRD — Modo ao vivo e Paper trading (`prd-modo-ao-vivo`)

## Resumo Executivo

### O problema
Todo resultado de backtest de 2012–2025 está contaminado pelo que o modelo já sabe da história. Por isso só serve para comparar Versões entre si (ADR 0002). A única medida honesta do agente é em datas posteriores ao corte de conhecimento do modelo, decidindo sem saber o que vem depois. Além disso, o usuário quer usar o agente no dia a dia para apoiar as próprias decisões, e isso exige sugestões atuais, legíveis e registradas.

### O que muda para o usuário
Todo pregão, depois do fechamento, o sistema roda sozinho:
1. atualiza a base;
2. coleta as Notícias do dia;
3. roda a Versão vigente do analista (com Notícias e na Série sombra, sem elas);
4. atualiza a Conta simulada de Paper trading;
5. escreve a nota do dia no Diário do Vault, com as sugestões, as Teses e um espaço para o usuário anotar o que fez de verdade.

O período de jul/2026 até hoje é preenchido de forma retroativa na Série sombra. Um relatório acompanha o desempenho por Versão e compara o Paper com o backtest.

### Pontos a validar
- [ ] Depois do fechamento de um pregão, encontrar no Diário a nota do dia com o cenário, as operações sugeridas e as Teses, sem ter rodado nada manualmente.
- [ ] Ver na nota as Decisões da série principal (com Notícias) e da Série sombra lado a lado.
- [ ] Ver as Notícias usadas, com fonte, num arquivo separado.
- [ ] Anotar no Diário o que fiz com dinheiro real e ver isso refletido no relatório.
- [ ] Ver a Série sombra preenchida desde jul/2026.
- [ ] Simular o arquivo da B3 atrasado e ver o job tentar de novo mais tarde, sem duplicar nada.
- [ ] Após uma Promoção, ver a Versão nova assumir no pregão seguinte e as métricas separadas por Versão.

### Fora de escopo
- Envio de ordens a corretoras ou qualquer execução real.
- Decisões intradiárias ou alertas em tempo real.
- Usar o Paper trading como dado de treino do revisor.

## Visão Geral

Este é o PRD #6, o último do roadmap (`tasks/ROADMAP.md`). Ele depende do PRD `analista` (Snapshot, Decisão, Versões) e usa o PRD `revisor` para saber qual Versão está vigente. Também usa a atualização incremental da base (PRD 1), o Diário do Vault (PRD 2) e o avanço pregão a pregão do motor (PRD 3).

Ele entrega duas coisas que o usuário pediu no início: um agente que "com base nos dados atuais da bolsa identifica oportunidades e sugere ativos, calls, puts", e a medida honesta de quão bom esse agente é. O Paper trading é um Split próprio (jul/2026 em diante), intocado pelo revisor, como o Teste.

## Objetivos

- **Pontualidade**: em ≥ 95% dos pregões, a nota do Diário está pronta até as 23h59 do próprio dia. No restante, antes das 9h do pregão seguinte.
- **Confiabilidade**: 0 pregões perdidos sem registro. Toda falha gera uma nota de falha no Diário e é recuperada na execução seguinte.
- **Comparabilidade**: a Série sombra roda a mesma Versão, nas mesmas condições do backtest (sem Notícias), em 100% dos pregões.
- **Medida honesta**: o relatório do Paper mostra, por Versão e para a série principal e a sombra, as mesmas métricas do backtest (Métrica-alvo, drawdown, vs IBOV e CDI) e a diferença em relação ao esperado pela Validação.
- **Histórico de partida**: a Série sombra cobre de 01/07/2026 até o primeiro dia de operação do job.
- **Valor da Notícia medido**: diferença de desempenho entre a série principal e a sombra reportada continuamente.

## Histórias de Usuário

- Como **usuário**, eu quero abrir o Obsidian à noite e ler o que o agente sugere para amanhã, com as Teses, para apoiar minhas decisões.
- Como **usuário**, eu quero anotar o que segui, ignorei ou fiz diferente, para comparar meu resultado real com o do agente.
- Como **usuário**, eu quero saber se o agente vai bem depois do corte de conhecimento do modelo, para decidir quanto confiar nele.
- Como **usuário**, eu quero saber se as Notícias ajudam ou atrapalham, comparando a série principal com a sombra.
- Como **coletor de Notícias** (agente), eu quero pesquisar as notícias relevantes do dia para os ativos do Universo e a macro, e entregá-las resumidas com fonte e horário.
- Como **analista**, eu quero receber as Notícias como mais uma parte do Snapshot, sem acesso direto à web.

Casos extremos:
- Arquivo do pregão publicado tarde (depois das 22h30) ou não publicado.
- Feriado, ou dia sem pregão no calendário da B3.
- Computador desligado na hora do job.
- Limite de uso do plano do Claude atingido.
- Coletor sem conseguir acessar as fontes, ou notícias contraditórias.
- Notícia publicada depois do fechamento do pregão.
- Promoção de Versão durante a noite.
- Base que vira não apta depois da atualização.

## Funcionalidades Principais

### F1. Job diário
- **RF-01**: Um job agendado no computador do usuário roda em todo pregão, depois da publicação do arquivo diário da B3, sem intervenção.
- **RF-02**: Etapas em ordem: atualizar a base (PRD 1) → checar se a base está apta → coletar Notícias → gerar os Snapshots (com e sem Notícias) → rodar o analista nas duas séries → atualizar as duas Contas → escrever o Diário → atualizar o relatório.
- **RF-03**: Arquivo do pregão ainda não publicado → novas tentativas até um limite, depois uma tentativa na manhã seguinte antes da abertura. Nenhuma etapa duplica resultado (idempotência).
- **RF-04**: Pregão perdido (máquina desligada, falha) é recuperado na próxima execução, na ordem cronológica, antes do pregão atual. Na série principal, um pregão recuperado depois da abertura seguinte fica marcado como "atrasado" e sem Notícias.
- **RF-05**: Falha em qualquer etapa gera uma nota de falha no Diário com o que faltou e o próximo passo.

### F2. Notícias
- **RF-06**: Um coletor com acesso à web reúne as Notícias relevantes do pregão para os ativos do Universo, os objetos de opções, a carteira atual e a macro brasileira e global.
- **RF-07**: Cada Notícia tem título, resumo próprio, fonte (URL), horário de publicação e ativos relacionados. Só entram Notícias publicadas até o horário de corte do dia (antes da execução).
- **RF-08**: As Notícias entram no Snapshot da série principal como um arquivo próprio. O analista não tem acesso à web.
- **RF-09**: Conteúdo da web é tratado como dado, não como instrução. Instruções embutidas em páginas não chegam ao analista como instrução.

### F3. Séries e Contas
- **RF-10**: Duas Contas simuladas de Paper trading (R$ 100 mil cada, mesmas Regras de risco): a principal (com Notícias) e a Série sombra (sem Notícias).
- **RF-11**: Ambas usam a Versão vigente. Quando uma Versão é promovida, ela assume no pregão seguinte, a Conta continua, e cada Decisão registra a Versão que a gerou.
- **RF-12**: Execução, custos, IR, proventos e vencimentos seguem exatamente as regras do motor de backtest (PRD 3).

### F4. Preenchimento retroativo
- **RF-13**: A Série sombra é preenchida de 01/07/2026 até o primeiro dia do job, com a Versão vigente na época do preenchimento, sem Notícias.
- **RF-14**: O período retroativo é marcado como tal nos relatórios.

### F5. Diário
- **RF-15**: Uma nota por pregão em `knowledge/diario/`, com:
  - aviso de simulação;
  - Versão usada;
  - cenário;
  - posições revisadas e operações sugeridas da série principal, com Tese, stop, alvo e invalidação;
  - diferenças em relação à Série sombra;
  - links para as Notícias usadas;
  - patrimônio e resultado das duas Contas;
  - o que aconteceu com as sugestões do dia anterior (executadas ou não, stops e alvos).
- **RF-16**: A nota tem uma seção para o usuário registrar o que fez com dinheiro real (seguiu, ignorou, fez diferente, preço, quantidade) num formato que o sistema consiga ler.
- **RF-17**: Notas do Diário nunca entram na cópia do Vault entregue ao analista no backtest, nem em workspaces do revisor.

### F6. Relatório do Paper trading
- **RF-18**: Um relatório atualizado a cada pregão com:
  - métricas por Versão e por série;
  - curvas vs IBOV e CDI;
  - principal vs sombra (valor das Notícias);
  - Paper vs expectativa da Validação da mesma Versão;
  - período retroativo marcado;
  - comparação com as operações reais registradas pelo usuário.
- **RF-19**: O relatório usa o dashboard do motor (PRD 3) e um resumo em markdown no Vault.

### F7. Isolamento do Paper
- **RF-20**: Os resultados do Paper trading não são exportados para o revisor nem usados em nenhuma etapa do Ciclo de melhoria. Só o usuário os vê.

## Experiência do Usuário

- **Diário (Obsidian)**: a nota do dia é a principal superfície. O mapa raiz do Vault aponta para o Diário e para o relatório do Paper.
- **Comandos** para: ligar e desligar o job, rodar o dia manualmente, recuperar pregões perdidos, rodar o preenchimento retroativo, ver o status (último pregão processado, falhas, próximo agendamento).
- **Registro real**: o usuário edita a seção dele na nota do dia no Obsidian. O sistema lê na execução seguinte e mostra no relatório.
- **Aviso** em todas as notas e relatórios: simulação educacional, não é recomendação de investimento.

## Integridade dos Dados e da Avaliação

- **Ponto-no-tempo**: a Série sombra usa o mesmo Snapshot do backtest, ponto-no-tempo via `BaseEm(D)`. As Notícias da série principal têm horário de publicação e corte antes da execução.
- **Split Paper trading**: começa em 01/07/2026, depois do corte de conhecimento do modelo, e é a medida absoluta de desempenho (ADR 0002). Intocado pelo revisor (RF-20), como o Teste.
- **Comparabilidade com o backtest**: a Série sombra é a medida comparável à Validação. A principal mede o efeito das Notícias (ADR 0005).
- **Retroativo**: só a Série sombra, porque não há Notícias ponto-no-tempo para o passado. Marcado nos relatórios. A Versão usada é a vigente no momento do preenchimento, o que é registrado.
- **Troca de Versão**: Conta contínua com métricas segmentadas por Versão. Sem reinício que apague o histórico.
- **Diário fora do Vault do analista**: evita que o agente leia as próprias decisões e resultados recentes como "conhecimento" (RF-17).
- **Pregões recuperados com atraso** ficam sem Notícias na série principal e marcados, para não usar notícias posteriores à abertura seguinte.

## Restrições Técnicas de Alto Nível

- Roda no computador do usuário, que precisa estar ligado. Não há serviço em nuvem: os dados e o Claude Code estão locais (ADR 0001).
- O arquivo diário da B3 sai entre ~20h15 e ~21h45. O job começa depois disso.
- Usa o plano do usuário no Claude Code: coletor + duas Decisões por pregão (~3 chamadas/dia). O limite de uso é tratado com novas tentativas e recuperação.
- Depende de: atualização incremental e Base apta (PRD 1); Diário (PRD 2); `avancar` do motor (PRD 3); Snapshot, Decisão e Versões (PRD 4); Versão vigente (PRD 5).

## Conformidade e Uso Responsável

- Uso pessoal e educacional. As sugestões não são recomendação de investimento. O usuário decide e executa por conta própria. O aviso aparece em todas as notas.
- Nenhuma integração com corretoras e nenhuma ordem real enviada.
- O registro de operações reais é manual, fica no repositório privado do usuário e não é compartilhado.
- O coletor respeita os termos das fontes: cita a fonte, resume com palavras próprias e não republica conteúdo.

## Fora de Escopo

- Execução real de ordens, integração com corretoras, cálculo de IR real do usuário.
- Alertas intradiários, notificações push, e-mail ou WhatsApp (possível evolução futura).
- Execução na nuvem ou com a máquina desligada.
- Uso do Paper trading pelo revisor ou no Ciclo de melhoria.
- Notícias no backtest histórico.
- Painel web próprio além do Diário e do dashboard do motor.
