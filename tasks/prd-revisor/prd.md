# PRD — Revisor e Ciclo de melhoria (`prd-revisor`)

## Resumo Executivo

### O problema
A v001 do analista é um ponto de partida, não o melhor agente possível. Melhorar à mão (ler centenas de Decisões, achar padrões de erro, reescrever o prompt, rodar de novo e comparar) é lento e sujeito a autoengano. Sem disciplina estatística, "melhorar" vira decorar o passado: ajustar o agente até ele acertar a história que já conhece.

### O que muda para o usuário
O usuário passa a ter um revisor que, num Ciclo de melhoria autônomo:
- analisa as Decisões e os trades do Treino;
- diagnostica padrões de erro;
- cria uma Versão nova com poucas mudanças, cada uma com hipótese: prompt, Lições no Vault, parâmetros de risco, ou Propostas de código para o usuário aprovar;
- avalia a Versão nova e a promove quando ela supera a vigente na Validação de forma robusta.

O Teste periódico e o controle do número de tentativas evitam que o processo se engane. O usuário acompanha tudo por relatórios e só é chamado para Propostas de código e alertas.

### Pontos a validar
- [ ] Rodar o Ciclo a partir da v001 e receber uma v002 com até 3 mudanças, cada uma ligada a um padrão de erro do Treino e com hipótese escrita.
- [ ] Ver uma Lição criada pelo revisor sem tickers nem datas, com a evidência guardada fora da visão do analista.
- [ ] Ver uma Proposta de código registrada e o Ciclo parado esperando a aprovação.
- [ ] Ver uma Versão candidata passar automaticamente pela Rodada completa (nomeada e anonimizada) e ser promovida ou rejeitada, com o motivo.
- [ ] Ver o número de Versões já avaliadas na Validação e a Métrica-alvo ajustada por esse número.
- [ ] Após a 5ª Promoção, ver o Teste rodado e o resultado mostrado só para o usuário.
- [ ] Confirmar que o revisor nunca recebeu nenhum dado do Teste nem trades individuais da Validação.

### Fora de escopo
- Paper trading (PRD `modo-ao-vivo`). O revisor deste PRD trabalha só com Rodadas históricas.
- Implementar as Propostas de código (feitas por uma sessão do Claude Code depois da aprovação, fora do Ciclo).

## Visão Geral

Este é o PRD #5 do roadmap (`tasks/ROADMAP.md`). Ele depende do PRD `analista`, que fornece Versões, Rodadas, Decisões gravadas e a exportação para o revisor. Também usa as Lições e a integridade do Vault (PRD 2) e a configuração de risco e a visão por Split do motor (PRD 3). É a peça que responde ao objetivo original do usuário: "um revisor que analisa cada passo do agente e melhora constantemente seu conhecimento e seu prompt, para chegarmos ao melhor agente possível". O critério de "melhor" é a Métrica-alvo (ADR 0003), medida na Validação, com as proteções contra autoengano descritas aqui.

## Objetivos

- **Melhoria mensurável**: cada Promoção supera a Versão vigente em ≥ +0,10 de Sharpe sobre o CDI na Validação, confirmado em Rodada completa, com drawdown ≤ 20% (critério de Promoção).
- **Robustez**: toda Promoção registra também a Métrica-alvo ajustada pelo número de tentativas (Sharpe deflacionado). Acima de 30 Versões avaliadas na mesma Validação, o relatório emite alerta.
- **Generalização verificada**: a cada 5 Promoções, o Teste é rodado. Se a Métrica-alvo no Teste ficar mais de 50% abaixo da Validação, ou o drawdown passar de 20%, o Ciclo para.
- **Rastreabilidade**: 100% das mudanças entre Versões ligadas a um padrão de erro, uma hipótese e o resultado observado. 0 mudanças sem registro.
- **Isolamento**: 0 acessos do revisor a dados do Teste ou a trades individuais da Validação (verificado por teste automatizado).
- **Autonomia com controle**: o Ciclo roda sozinho e para só nas condições definidas, sempre com relatório.

## Histórias de Usuário

- Como **usuário**, eu quero disparar o Ciclo de melhoria com um comando e receber um relatório quando ele parar, para melhorar o agente sem acompanhar cada passo.
- Como **usuário**, eu quero aprovar ou recusar Propostas de código, para que mudanças de código passem por mim.
- Como **usuário**, eu quero ver a linhagem das Versões (o que mudou, por quê, com que resultado), para entender a evolução do agente.
- Como **usuário**, eu quero ser alertado quando a melhoria na Validação não se confirmar no Teste, para não me iludir.
- Como **revisor** (agente), eu quero os trades e as Decisões do Treino com os Snapshots e as notas consultadas, para diagnosticar padrões de erro.
- Como **revisor**, eu quero ver o histórico de mudanças anteriores e seus resultados, para não repetir hipóteses que já falharam.
- Como **analista** (agente), eu quero receber Lições gerais e acionáveis, sem referências a ativos ou datas específicos.

Casos extremos:
- Nenhum padrão de erro claro: o revisor pode propor "nenhuma mudança" e registrar o diagnóstico.
- Mudança que melhora o Treino e piora a Validação.
- Duas iterações seguidas propondo a mesma hipótese.
- Versão candidata que falha na Rodada completa (melhora na amostrada, não confirma na completa).
- Grande diferença entre o modo nomeado e o anonimizado (alta contaminação) numa candidata.
- Limite de uso do plano atingido no meio do Ciclo.
- Lição que contradiz uma Nota de conceito do Vault.

## Funcionalidades Principais

### F1. Diagnóstico
- **RF-01**: O revisor analisa a Rodada amostrada mais recente da Versão vigente no Treino: trades, Decisões, Teses, motivos de saída, notas do Vault consultadas e Snapshots.
- **RF-02**: Ele classifica erros em categorias (ex.: tese errada, timing de entrada ou saída, dimensionamento ou convicção mal calibrada, ignorou macro, opção cara por IV alta, prazo inadequado, excesso ou falta de operações, desrespeito à própria invalidação) e quantifica o impacto de cada categoria no resultado.
- **RF-03**: Da Validação, ele recebe apenas métricas agregadas. Do Teste, nada.
- **RF-04**: O diagnóstico é gravado como relatório legível.

### F2. Mudanças e Versão nova
- **RF-05**: Cada iteração gera no máximo 3 mudanças. Cada mudança tem padrão de erro de origem, hipótese do efeito esperado e tipo: prompt, Lição, parâmetro de risco ou Proposta.
- **RF-06**: "Nenhuma mudança" é uma saída válida, com diagnóstico registrado.
- **RF-07**: Mudanças de prompt, Lições e parâmetros de risco (dentro dos limites máximos fixados pelo usuário) são aplicadas diretamente numa Versão nova (ADR 0004).
- **RF-08**: Mudanças que exigem código viram Propostas com descrição, motivação e evidência. O Ciclo para até o usuário decidir.
- **RF-09**: O revisor pode registrar Pedidos de curadoria (lacunas de conhecimento no Vault) para o usuário rodar como Lote de curadoria. Isso não para o Ciclo.
- **RF-10**: O revisor consulta o histórico de mudanças e resultados (linhagem) e não repete hipóteses já refutadas sem justificar.

### F3. Lições
- **RF-11**: Lições são regras gerais e acionáveis, sem tickers nem datas, sujeitas à mesma verificação de integridade das Notas de conceito.
- **RF-12**: Cada Lição guarda a evidência (Rodada, Split, período, trades de exemplo) num campo que não aparece na cópia do Vault entregue ao analista.
- **RF-13**: Lições são visíveis ao analista em todos os Splits, como parte da Versão. O ganho delas é julgado na Validação.
- **RF-14**: Lições sem efeito ou prejudiciais em Versões posteriores podem ser retiradas pelo revisor, com registro.

### F4. Avaliação e Promoção
- **RF-15**: Toda Versão nova roda uma Rodada amostrada no Treino (para o próximo diagnóstico) e na Validação (para seleção).
- **RF-16**: Se a Métrica-alvo na Validação for ≥ vigente + 0,10 e o drawdown ≤ 20%, a Versão vira candidata e roda automaticamente a Rodada completa na Validação, nomeada e anonimizada.
- **RF-17**: Se a Rodada completa confirmar o critério, a Versão é promovida automaticamente e o Ciclo para com relatório.
- **RF-18**: O relatório de Promoção mostra a Métrica-alvo bruta e a ajustada pelo número de Versões avaliadas na Validação, o indicador de contaminação (nomeado vs anonimizado) e a comparação com as Estratégias de referência.

### F5. Controle de tentativas e Teste
- **RF-19**: Manter a contagem de Versões avaliadas por Validação e emitir alerta acima de 30.
- **RF-20**: A cada 5 Promoções, rodar o Teste com a Versão vigente e mostrar o resultado só ao usuário.
- **RF-21**: Se a Métrica-alvo no Teste ficar mais de 50% abaixo da Validação, ou violar o drawdown, o Ciclo pausa até o usuário decidir: seguir, voltar a uma Versão anterior ou rever o processo.

### F6. Ciclo de melhoria
- **RF-22**: Um comando inicia o Ciclo a partir da Versão vigente: diagnóstico → mudanças → Versão nova → Rodadas amostradas → [candidata → Rodada completa → Promoção], repetindo.
- **RF-23**: O Ciclo para em qualquer destas condições, com relatório: teto de iterações por execução (padrão 5), estagnação (padrão 4 iterações seguidas sem candidata), Proposta pendente, após cada Promoção, alerta do Teste, limite de uso do plano.
- **RF-24**: O Ciclo pode ser retomado do ponto onde parou.

### F7. Linhagem e relatórios
- **RF-25**: Manter a linhagem das Versões: Versão-mãe, mudanças, hipóteses, métricas no Treino e na Validação, decisão (promovida, rejeitada, descartada) e motivo.
- **RF-26**: Relatório do Ciclo em markdown (abrível no Obsidian): iterações, diagnósticos, mudanças, resultados, Propostas e Pedidos de curadoria pendentes, próximos passos.
- **RF-27**: Visão comparativa entre Versões (reaproveitando o dashboard comparativo do PRD 3).

## Experiência do Usuário

- **Comandos** a partir do Claude Code: iniciar ou retomar o Ciclo, ver o status, listar Propostas e decidir sobre elas (aprovar ou recusar), ver a linhagem, voltar a uma Versão anterior como vigente.
- **Notificação** de parada: resumo no terminal e relatório do Ciclo. Propostas e Pedidos de curadoria aparecem no topo.
- **Leitura**: diagnósticos e relatórios em markdown legível, com links para Decisões e trades de exemplo do Treino.
- **Fluxo de Proposta**: o usuário lê a Proposta → aprova → uma sessão do Claude Code implementa com testes (fluxo normal de tarefas do projeto) → o usuário retoma o Ciclo.

## Integridade dos Dados e da Avaliação

- **Splits**: o revisor vê trades e Decisões só do Treino; da Validação, apenas métricas agregadas; do Teste, nada (ADR 0002). Um teste automatizado verifica que nenhum artefato do Teste nem trade individual da Validação chega ao workspace do revisor.
- **Lições**: atemporais e sem tickers. A evidência fica fora da visão do analista. Como são construídas com dados do Treino, o efeito delas é julgado só na Validação.
- **Overfitting da Validação**: contagem de tentativas, Sharpe deflacionado, alerta acima de 30 tentativas, Teste a cada 5 Promoções com pausa automática em caso de queda.
- **Contaminação do LLM**: toda candidata roda o par nomeado/anonimizado. O relatório de Promoção mostra a diferença. A medida absoluta continua sendo o Paper trading (PRD 6).
- **Mudanças de código**: sempre por Proposta aprovada, para evitar que uma mudança no Snapshot introduza lookahead sem ser vista (ADR 0004).
- **Comparabilidade**: Versões são comparadas nas mesmas Datas de decisão (PRD 4) e com a mesma base (`carga_id`). Se a base mudar, as Rodadas da Versão vigente são refeitas antes da comparação.

## Restrições Técnicas de Alto Nível

- O motor LLM é o Claude Code headless (ADR 0001), com o revisor em Opus e esforço alto. O analista usa o modelo da Versão.
- Depende do PRD 4: Rodadas, Versões, exportação para o revisor e reuso de Decisões. Do PRD 3: config de risco e comparativo. Do PRD 2: Lições, integridade e materialização.
- Os limites máximos para os parâmetros de risco editáveis pelo revisor são definidos pelo usuário e não podem ser alterados pelo revisor.
- O custo do Ciclo é dominado pelas Rodadas do analista. O relatório estima o custo antes de cada Rodada completa e registra o custo real.

## Conformidade e Uso Responsável

- Uso pessoal e educacional. Nenhuma Versão, promovida ou não, executa ordens reais nem constitui recomendação de investimento.
- Mudanças de código só com aprovação explícita do usuário.
- Tudo versionado no repositório privado: Versões, Lições, Propostas, relatórios e linhagem.

## Fora de Escopo

- Paper trading e uso das Versões no ao vivo (PRD 6). A Versão promovida é a que o PRD 6 usa.
- Implementação automática de Propostas de código pelo revisor.
- Otimização automática por busca de hiperparâmetros (grid/bayesiana) de prompts ou parâmetros. O revisor muda por diagnóstico e hipótese, não por força bruta.
- Revisor com acesso à web.
- Múltiplos revisores ou debate entre agentes.
- Mudar a Métrica-alvo ou os Splits (exigiria um novo ADR e invalidaria a comparação histórica).
