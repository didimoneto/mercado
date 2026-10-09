# mercado

Sistema pessoal que estuda a B3, sugere operações com ações, ETFs e opções e é avaliado em backtest ponto-no-tempo e em paper trading.

## Language

### Dados e tempo

**Pregão**:
Um dia de negociação da B3. Toda a linha do tempo do sistema é contada em pregões.
_Avoid_: dia útil, sessão

**Data de decisão (D)**:
O pregão em cujo fechamento o analista decide; a execução ocorre na abertura do pregão seguinte.
_Avoid_: data de referência, as-of

**Ponto-no-tempo**:
Propriedade de um dado: só pode ser usado em D se já estava publicado no fechamento de D.
_Avoid_: point-in-time, sem lookahead

**Data de publicação**:
Data em que um dado ficou público (entrega na CVM, divulgação oficial, decisão do Copom, coleta do Focus). É ela, e não a data a que o dado se refere, que define o Ponto-no-tempo.
_Avoid_: data de referência, data do dado

**Base apta**:
Estado da base de dados depois de uma carga sem problemas críticos no relatório de qualidade. Só uma Base apta pode alimentar Rodadas e o Paper trading.

**Snapshot**:
O pacote de dados ponto-no-tempo de uma Data de decisão, que é tudo o que o analista enxerga sobre o mercado.
_Avoid_: contexto, input, pacote

**Modo anonimizado**:
Forma de gerar Snapshots com tickers e nomes trocados por códigos, datas relativas e preços normalizados (sem Casos no Vault), usada nas Rodadas completas para estimar a contaminação do LLM.
_Avoid_: modo cego

**Universo**:
O conjunto de ativos operáveis em D: as 40 ações/ETFs com maior volume financeiro médio de 3 meses (recalculado mensalmente com dados da época) mais as opções dos ~6 ativos-objeto com opções mais líquidas.
_Avoid_: watchlist, carteira teórica

### Operação

**Conta simulada**:
Carteira fictícia de R$ 100 mil sobre a qual as decisões são executadas no backtest e no paper trading.
_Avoid_: portfólio, conta

**Instrumentos permitidos**:
Ação/ETF comprado, call ou put comprada, trava de alta/baixa, venda coberta e put vendida coberta por caixa. Venda a descoberto de ações e opção vendida descoberta são proibidas.

**Decisão**:
A saída estruturada do analista para uma Data de decisão: zero ou mais operações novas e ajustes nas posições abertas.
_Avoid_: sinal, recomendação, call (ambíguo com a opção)

**Ordem**:
Instrução padronizada aceita pelo motor de backtest (instrumento, direção, stop, alvo, convicção, prazo, Tese). A Decisão do analista é convertida em Ordens; as Estratégias de referência geram Ordens diretamente.
_Avoid_: trade, sinal

**Estratégia de referência**:
Estratégia determinística sem LLM (buy & hold BOVA11, 100% CDI, momentum, venda coberta, aleatória) usada como benchmark e detector de bugs do motor.
_Avoid_: baseline, benchmark (quando se referir à estratégia)

**Tese**:
A justificativa de uma operação, com gatilho de invalidação explícito.
_Avoid_: racional, motivo

### Avaliação

**Split**:
Período fixo da história com papel definido: Treino (2012–2019), Validação (2020–2022), Teste (2023–2025, travado) e Paper trading (jul/2026 em diante).
_Avoid_: janela, fold

**Rodada**:
Uma execução do analista de uma Versão sobre um Split, gerando decisões, backtest e métricas em `runs/`.
_Avoid_: run, ciclo, época

**Rodada amostrada**:
Rodada em que o analista decide em ~1 de cada 10 pregões; nos demais o motor só gerencia stops, alvos e vencimentos. A carteira é contínua.
_Avoid_: rodada parcial

**Rodada completa**:
Rodada em que o analista decide em todo pregão; só é usada para a Versão candidata à promoção.

**Versão**:
Uma configuração congelada do analista identificada como v001, v002…: prompt, estado do vault, schema do Snapshot e regras de risco. Qualquer um desses pode ser alterado pelo revisor.
_Avoid_: modelo, release

**Métrica-alvo**:
Sharpe sobre o CDI medido na Validação, com drawdown máximo ≤ 20% como restrição eliminatória.
_Avoid_: score, performance

**Promoção**:
Ato de aceitar uma Versão nova como a vigente. Exige Métrica-alvo na Validação ≥ vigente + 0,10 numa Rodada amostrada, confirmada numa Rodada completa, com drawdown ≤ 20%. O Teste roda a cada 5 promoções.

**Regras de risco**:
Limites aplicados pelo motor, nunca pelo LLM: perda até o stop ≤ 1% do capital por operação, prêmio de opção comprada ≤ 2% e tetos de exposição. O analista propõe stop, alvo e convicção; o motor calcula o tamanho.

**Ciclo de melhoria**:
Sequência autônoma de iterações (diagnóstico no Treino → até 3 mudanças com hipótese → Versão nova → Rodadas amostradas → [candidata → Rodada completa → Promoção automática]). Para no teto de iterações, por estagnação, em Proposta pendente, após cada Promoção, em alerta do Teste ou no limite de uso.
_Avoid_: treinamento, loop

**Linhagem**:
Histórico de Versões com Versão-mãe, mudanças, hipóteses, métricas e decisão (promovida, rejeitada, descartada).

**Pedido de curadoria**:
Registro do revisor apontando uma lacuna de conhecimento no Vault, para o usuário rodar como Lote de curadoria.

**Proposta**:
Pedido do revisor de mudança que exige código (ex.: campo novo no Snapshot), registrado em `propostas/` e aplicado só após aprovação do usuário. Parâmetros de risco em config são editados direto pelo revisor, sem Proposta.

**Evento**:
Fato relevante, comunicado ou data de resultado/provento publicado na CVM, com data de publicação; entra no Snapshot no backtest e no ao vivo.

**Notícia**:
Conteúdo da web lido pelo analista só no modo ao vivo; nunca existe no backtest.

**Coletor de Notícias**:
Agente com acesso à web, usado só no modo ao vivo, que reúne e resume as Notícias do pregão com fonte e horário. O analista nunca acessa a web diretamente.

**Série sombra**:
Decisões do Paper trading geradas pela mesma Versão sem Notícias, mantidas em paralelo à série principal para comparar com o backtest.

**Diário**:
Nota do vault (`knowledge/diario/`) escrita a cada pregão do Paper trading com as decisões do dia, as duas séries e uma seção para o usuário registrar o que fez com dinheiro real. Nunca entra na cópia do Vault do analista nem no workspace do revisor.

### Conhecimento

**Vault**:
A base de conhecimento do agente em `knowledge/`: notas markdown atômicas com wikilinks, abertas no Obsidian.
_Avoid_: memória, KB, second brain

**Nota de conceito**:
Nota atemporal do Vault que explica um conceito sem citar eventos datados nem tickers.

**Caso**:
Nota do Vault sobre um fato histórico, com data de conhecimento. Fica invisível ao analista em Datas de decisão anteriores a essa data.
_Avoid_: exemplo histórico, case

**Nota de regra**:
Nota do Vault sobre uma regra de mercado ou de tributação, com vigência (início e fim), para que se aplique a regra válida em D.

**Curador**:
Agente que escreve notas do Vault em Lotes de curadoria a partir de fontes abertas.

**Verificador**:
Agente que confere cada afirmação de um Lote de curadoria contra as fontes citadas, antes da revisão do usuário.

**Banco de perguntas de referência**:
Perguntas com respostas esperadas, aprovadas pelo usuário, usadas para medir se o Vault cobre o que o analista precisa saber.

**Lição**:
Nota do vault escrita pelo revisor a partir de evidência de uma Rodada no Treino. É atemporal (sem tickers nem datas), visível ao analista em todos os Splits, e a evidência fica fora da visão do analista.
_Avoid_: aprendizado, insight

**Lote de curadoria**:
Conjunto de notas de uma área escritas pelo curador e revisadas pelo usuário num único commit antes de entrar numa Versão.
