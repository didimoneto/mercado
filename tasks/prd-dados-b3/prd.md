# PRD — Dados B3 ponto-no-tempo (`prd-dados-b3`)

## Resumo Executivo

### O problema
O agente só aprende algo útil se for testado em dados que ele não poderia "conhecer do futuro". Hoje não existe uma base gratuita que mostre a bolsa brasileira exatamente como ela era vista em cada pregão: as fontes trazem preços sem ajuste, balanços já reapresentados, indicadores macro revisados e listas de ativos sem as empresas que deixaram de existir.

### O que muda para o usuário
O usuário passa a ter uma base local, de 2010 até hoje, com preços de ações, ETFs, FIIs, opções e índices, proventos, fundamentos, Eventos da CVM e macro. Ele consegue perguntar "o que era conhecido no fechamento do pregão D?" e receber só o que estava publicado até ali. Um comando atualiza a base a cada pregão, e um relatório mostra a qualidade dos dados depois de cada carga.

### Pontos a validar
- [ ] Rodar a carga histórica e obter pregões de 2010 até o último pregão publicado, sem buracos no calendário.
- [ ] Consultar os dados em uma data D e verificar que nenhum registro tem data de publicação posterior a D.
- [ ] Ver no Universo de uma data de 2015 ao menos uma empresa que já foi deslistada.
- [ ] Comparar o fechamento ajustado de ~20 ativos líquidos com uma fonte externa e ver divergência abaixo da tolerância.
- [ ] Consultar a DRE do Bradesco do 4T2025 em 20/03/2026, antes da reapresentação de 25/03/2026, e obter os números da versão original. Na mesma consulta em 26/03/2026, obter os números reapresentados.
- [ ] Ver a cadeia de opções de PETR4 em uma data com strike, vencimento, vol implícita e gregas.
- [ ] Rodar a atualização incremental duas vezes no mesmo dia sem duplicar dados.
- [ ] Ler o relatório de qualidade e encontrar cobertura por fonte e ano, buracos, divergências e dados marcados como revisados.

### Fora de escopo
- Backtest, Snapshot, agentes e vault (PRDs seguintes).
- Agendamento da atualização diária (PRD `modo-ao-vivo`).
- Dados intradiários, livro de ofertas e Notícias da web.

## Visão Geral

Este é o PRD #1 do roadmap (`tasks/ROADMAP.md`) e a fundação de todos os outros. Ele entrega a camada de dados ponto-no-tempo, gratuita e local que o backtest (PRD 3), o Snapshot do analista (PRD 4) e o modo ao vivo (PRD 6) vão consumir. O usuário é uma pessoa física que estuda a B3 e quer avaliar com honestidade um agente de decisão. O valor está na **integridade**: um backtest sobre dados contaminados por informação futura produz um agente que parece ótimo e não é.

Fontes, formatos e armadilhas pesquisados estão em `docs/fontes-de-dados.md`.

## Objetivos

- **Cobertura temporal**: pregões de 02/01/2010 até o último pregão publicado; 2010–2011 servem de aquecimento antes do Treino (2012).
- **Cobertura de ativos**: 100% dos ativos negociados no mercado à vista e no de opções que aparecem nos arquivos oficiais de cotações, inclusive deslistados.
- **Ponto-no-tempo**: 0 registros com data de publicação posterior a D em qualquer consulta "como em D" (verificado por teste automático em todos os Splits).
- **Precisão de preços**: fechamento ajustado de 20 ativos líquidos, em 50 datas aleatórias, com divergência ≤ 0,5% frente a uma fonte externa independente em ≥ 98% dos pontos.
- **Opções**: vol implícita calculada para ≥ 95% das séries com liquidez mínima; payoff no vencimento consistente com o fechamento do ativo-objeto em 100% dos casos testados.
- **Atualização**: o último pregão fica disponível na base em até 1 hora depois da publicação oficial, com execução idempotente.
- **Qualidade**: cada carga gera um relatório; uma falha crítica bloqueia o uso da base até ser resolvida.

Estas métricas são de dados e valem para todos os Splits igualmente. Não há métrica de desempenho de investimento neste PRD.

## Histórias de Usuário

- Como **usuário**, eu quero carregar o histórico de 2010 até hoje com um comando, para ter a base pronta sem montar arquivos à mão.
- Como **usuário**, eu quero atualizar a base depois de cada pregão com um comando idempotente, para manter o Paper trading em dia.
- Como **usuário**, eu quero ler um relatório de qualidade depois de cada carga, para saber se posso confiar nos dados antes de rodar uma Rodada.
- Como **motor de backtest** (PRD 3), eu quero preços brutos, proventos com data-com e cadeia de opções com vencimentos reais, para simular execução, dividendos em caixa e exercício.
- Como **gerador de Snapshot** (PRD 4), eu quero consultar qualquer dado "como era conhecido em D", para que o analista nunca veja o futuro.
- Como **analista** (PRD 4), eu quero indicadores fundamentalistas e gregas já calculados, para gastar raciocínio em teses e não em contas.
- Como **revisor** (PRD 5), eu quero saber que dados foram revisados ou aproximados, para não tirar Lições de artefatos dos dados.

Casos extremos que a base precisa tratar:
- Feriados, inclusive municipais de São Paulo que mudaram ao longo do tempo, e pregões com horário especial.
- Desdobramentos, grupamentos e bonificações, com strike das opções ajustado pela bolsa.
- Troca de ticker ou de razão social, fusões e deslistagem.
- Opção sem negócio no dia, vencimento em feriado, séries com mesmo código em vencimentos diferentes.
- Balanço reapresentado; empresa que atrasa a entrega; trimestre do PIB revisado.
- Meta Selic vigente até o próximo Copom (nunca usar data futura).

## Funcionalidades Principais

### F1. Calendário de pregões
Define quais dias são Pregões. É a régua de tempo de todo o sistema.
- **RF-01**: A base deve conter o calendário de pregões de 2010 até hoje, derivado dos pregões efetivamente ocorridos.
- **RF-02**: A base deve conhecer os pregões futuros do ano corrente, conforme o calendário oficial da B3, para calcular dias até o vencimento.

### F2. Preços do mercado à vista, opções e índices
Preços diários (abertura, máxima, mínima, fechamento, médio, volume financeiro, quantidade de negócios) de ações, ETFs, FIIs, opções sobre ações/ETFs e índices (IBOV, IFIX e setoriais).
- **RF-03**: Guardar o preço bruto, como negociado, para todos os ativos e pregões, incluindo deslistados.
- **RF-04**: Ligar cada opção ao seu ativo-objeto e registrar tipo (call/put), strike vigente no pregão, vencimento e estilo.
- **RF-05**: Guardar o histórico diário dos índices IBOV, IFIX e setoriais disponíveis gratuitamente.
- **RF-06**: Tratar o lote de cotação (ativos cotados por lote de 1.000) para que todo preço fique por unidade.

### F3. Proventos e eventos corporativos
Dividendos, JCP, desdobramentos, grupamentos, bonificações e subscrições.
- **RF-07**: Registrar cada provento com valor, tipo, data de aprovação, data-com e data de pagamento quando houver.
- **RF-08**: Registrar a data em que cada provento ficou público. Quando houver comunicado na CVM, vale a data de entrega desse comunicado, sujeita à regra geral de datas sem hora (ver Integridade).
- **RF-09**: Disponibilizar uma série de preço ajustado por proventos que, consultada em D, use só os eventos conhecidos até D.
- **RF-10**: Marcar ativos deslistados cujos proventos não puderam ser obtidos, para que a lacuna apareça no relatório de qualidade.

### F4. Fundamentos
Demonstrações financeiras (DFP anual e ITR trimestral) e indicadores derivados.
- **RF-11**: Guardar as demonstrações (balanço, DRE, fluxo de caixa) **na versão originalmente entregue** e em cada reapresentação, com a data de entrega de cada versão.
- **RF-12**: Consultada em D, a base deve devolver a versão mais recente já liberada em D pela regra geral de datas sem hora, nunca uma reapresentação posterior.
- **RF-13**: Calcular indicadores ponto-no-tempo por ativo e pregão: P/L, P/VP, EV/EBITDA, ROE, ROIC, margem bruta, margem líquida, dívida líquida/EBITDA e dividend yield 12 meses, combinando o preço de D com o último balanço entregue até D.
- **RF-14**: Ligar ticker ↔ empresa (CNPJ) ao longo do tempo, inclusive em trocas de ticker.

### F5. Eventos CVM
Fatos relevantes, comunicados ao mercado e avisos aos acionistas.
- **RF-15**: Registrar cada Evento com empresa, categoria, assunto, data de entrega e link do documento, de 2010 até hoje.
- **RF-16**: Disponibilizar o calendário de divulgação de resultados conhecido em D.

### F6. Macro
Juros, inflação, câmbio, atividade, expectativas e curva de juros.
- **RF-17**: Guardar as séries diárias de CDI, Selic diária e PTAX, e a meta Selic **indexada pela data da decisão do Copom**.
- **RF-18**: Guardar IPCA mensal com a data de divulgação de cada mês.
- **RF-18a**: Quando não houver data oficial de divulgação histórica, usar uma defasagem fixa conservadora (ex.: IPCA no 15º dia útil do mês seguinte; PIB 70 dias após o fim do trimestre; desemprego 45 dias após o fim do trimestre móvel). O dado fica marcado como "data aproximada". A techspec tenta primeiro localizar o histórico do calendário de divulgações do IBGE.
- **RF-19**: Guardar as expectativas Focus (IPCA, Selic, PIB, câmbio) com a data de coleta e a data de publicação de cada pesquisa. O uso segue a data de publicação.
- **RF-20**: Guardar PIB trimestral e desemprego com a data de divulgação de cada período. Valores revisados depois da divulgação ficam marcados como "revisado".
- **RF-21**: Guardar uma curva de juros (estrutura a termo) e câmbio de fontes gratuitas, como substitutas dos futuros de DI e dólar. Futuros de verdade (DI, dólar, índice) entram só se houver fonte histórica gratuita confiável.

### F7. Universo ponto-no-tempo
- **RF-22**: Calcular, no primeiro pregão de cada mês, o Universo: as 40 ações/ETFs com maior volume financeiro médio dos 3 meses anteriores, usando só dados até aquele pregão.
- **RF-23**: Identificar no mesmo pregão os ~6 ativos-objeto com opções mais líquidas, cujas opções entram no Universo.
- **RF-24**: Aplicar critérios mínimos de elegibilidade (ex.: negociado em ≥ 90% dos pregões da janela) para excluir ativos ilíquidos.

### F8. Camada derivada de opções
- **RF-25**: Para cada série de opção do Universo com liquidez mínima, em cada pregão: vol implícita, delta, gama, theta, vega, moneyness e dias úteis até o vencimento, usando o CDI do dia como taxa livre de risco e considerando proventos conhecidos até D.
- **RF-26**: Séries sem negócio no pregão ficam sem vol implícita e marcadas como tal; a base nunca preenche esse valor com preço de outro dia.

### F9. Carga histórica e atualização incremental
- **RF-27**: Um comando faz a carga completa de 2010 até hoje e pode ser retomado depois de uma interrupção sem baixar de novo o que já foi baixado.
- **RF-28**: Um comando incremental traz o(s) pregão(ões) faltante(s) e as atualizações das demais fontes. Rodado várias vezes, produz o mesmo resultado.
- **RF-29**: Guardar uma cópia de cada arquivo bruto baixado, com data do download, para reprocessamento e auditoria, e para construir versões ponto-no-tempo das fontes que sobrescrevem o próprio histórico.
- **RF-30**: Respeitar limites de requisição das fontes, com novas tentativas e pausas, sem bloquear a carga inteira por falha numa fonte secundária.

### F10. Consulta ponto-no-tempo
- **RF-31**: Toda consulta a dados aceita uma Data de decisão D e devolve apenas o que estava publicado até o fechamento de D.
- **RF-32**: A consulta deixa claro, para cada dado, sua data de publicação e se é original, revisado ou aproximado.

### F11. Relatório de qualidade
- **RF-33**: Cada carga gera um relatório markdown com: cobertura por fonte e ano, pregões faltantes, ativos sem preço, proventos sem preço de referência, divergência de preço ajustado frente a uma fonte externa, opções sem ativo-objeto, dados revisados ou aproximados e falhas de download.
- **RF-34**: O relatório classifica problemas em crítico/alerta/informativo. Um problema crítico marca a base como "não apta" até a próxima carga limpa, e os PRDs seguintes devem recusar uma base não apta.

## Experiência do Usuário

- **Interface**: comandos de terminal (`mercado dados carregar`, `mercado dados atualizar`, `mercado dados qualidade`, `mercado dados consultar --em D …`), que também podem ser disparados de dentro do Claude Code.
- **Fluxo principal**: primeira carga (pode levar horas, com progresso visível e retomada) → relatório de qualidade → uso pelos PRDs seguintes → atualização a cada pregão → novo relatório.
- **Saídas legíveis**: relatórios em markdown que abrem bem no Obsidian; mensagens de erro dizem qual fonte falhou, o que ficou faltando e como retomar.
- **Exploração**: o usuário pode consultar a base diretamente (SQL) para estudar ativos, sem passar pelo agente.

## Integridade dos Dados e da Avaliação

- **Ponto-no-tempo (anti-lookahead)**: cada registro tem uma data de publicação. Uma consulta em D só enxerga registros publicados até o fechamento de D. Regras específicas:
  - Preços e opções: publicados no próprio pregão.
  - Proventos: a partir da data em que ficaram públicos (RF-08), não da data-com.
  - Fundamentos: a partir da data de entrega da versão consultada, sempre a original antes da reapresentação (RF-11/12).
  - Eventos: data de entrega na CVM.
  - Meta Selic: data da decisão do Copom, nunca a vigência futura.
  - IPCA, PIB e desemprego: data de divulgação oficial.
  - Focus: data de coleta.
- **Regra geral de datas sem hora**: toda Data de publicação que só tem dia, sem hora, libera o dado a partir do pregão **seguinte**. Vale para entregas na CVM (Eventos, DFP/ITR, comunicados de proventos), para o Focus (coletado na sexta e publicado na segunda) e para as divulgações do IBGE. Isso evita usar algo divulgado depois do fechamento. A exceção são preços e opções do próprio pregão.
- **Viés de sobrevivência**: deslistados permanecem na base e entram no Universo enquanto eram negociados. Lacunas de proventos de deslistados são medidas e reportadas (RF-10).
- **Ajuste de proventos**: a série ajustada consultada em D usa só os eventos conhecidos até D. O preço bruto é sempre preservado, e o backtest credita proventos em caixa.
- **Revisões conhecidas e aceitas**: PIB e desemprego do IBGE não têm histórico de versões gratuito. Os valores entram na data de divulgação original com os números atuais e ficam marcados como "revisado". Daqui para frente, as cópias guardadas (RF-29) dão ponto-no-tempo exato.
- **Splits**: este PRD não separa Splits. Ele garante que qualquer Split possa ser consultado sem vazar dados do seguinte. O teste de anti-lookahead roda em datas de todos os Splits.
- **Contaminação do LLM**: fora deste PRD (tratada no PRD 4 com o modo anonimizado). Este PRD só garante que os dados não adicionam contaminação.

## Restrições Técnicas de Alto Nível

- **Somente fontes gratuitas**, sem cadastro pago: arquivos oficiais de cotações da B3, dados abertos da CVM, BCB (SGS e Focus), IBGE e serviços públicos da B3 para proventos e índices. Uma fonte externa independente (ex.: Yahoo Finance) entra apenas para conferência, nunca como dado da base.
- **Algumas fontes da B3 não são documentadas** e podem mudar sem aviso. A base tem que detectar a quebra e reportar, sem corromper dados já carregados.
- **Base local** no computador do usuário; tamanho estimado na casa de poucos GB. Precisa caber e ser consultável num notebook.
- **Tempo**: carga histórica completa em até ~1 dia de execução, retomável; atualização incremental em minutos.
- **Python ≥ 3.10** (o sistema tem 3.8 por padrão; bibliotecas atuais exigem versão nova).
- O arquivo diário de cotações da B3 sai entre ~20h15 e ~21h45. A atualização do pregão só é possível depois disso.

## Conformidade e Uso Responsável

- Uso pessoal e educacional. A base não é redistribuída, e arquivos brutos e base ficam fora do controle de versão.
- Licenças: CVM e BCB sob ODbL (atribuição registrada em `docs/fontes-de-dados.md`). A B3 não publica termos para os arquivos históricos: uso pessoal, sem redistribuição. Dados do Yahoo usados só para conferência local.
- Acesso educado às fontes: limites de taxa, cache local e nada de baixar de novo o que já existe.
- Tokens opcionais (se algum dia houver) ficam em variável de ambiente, nunca no repositório.
- Este PRD não executa ordens nem gera recomendação de investimento.

## Fora de Escopo

- Backtest, Snapshot, analista, revisor, vault e modo ao vivo (PRDs 2–6).
- Agendamento automático da atualização (PRD 6). Aqui só existe o comando.
- Dados intradiários, livro de ofertas, negócios a negócio.
- Notícias da web.
- Carteira teórica histórica do IBOV (não existe fonte gratuita; o Universo próprio a substitui).
- Mercados fora da B3 e criptoativos.
- Futuros reais de DI, dólar e índice, se não houver fonte gratuita confiável. Nesse caso valem as substitutas do RF-21.
- Opções sobre índice e sobre futuros.
- BDRs: ficam guardados na base porque vêm nos arquivos de cotações, mas não entram no Universo.
- Interface gráfica. A visualização fica com o Obsidian e com consultas diretas.
