# PRD — Vault de conhecimento (`prd-memoria-vault`)

## Resumo Executivo

### O problema
O analista precisa raciocinar como um economista e um operador experiente da B3. Para isso, precisa de uma base de conhecimento confiável, em português, com o que é específico do mercado brasileiro: regras da bolsa, tributação, setores, derivativos locais. Conhecimento escrito sem cuidado traz dois riscos: erros (alucinação) e "conhecimento do futuro" (citar em 2015 algo que só aconteceu em 2020), o que invalida o backtest.

### O que muda para o usuário
O usuário passa a ter um Vault Obsidian com ~150 notas núcleo, verificadas e aprovadas por ele, que o analista consulta a cada Decisão. As notas cobrem 12 áreas. Um curador escreve as notas em Lotes de curadoria, um verificador confere cada afirmação contra as fontes, e o usuário aprova no Obsidian. Casos históricos ficam datados e só aparecem para o analista depois da data em que se tornaram conhecidos.

### Pontos a validar
- [ ] Abrir `knowledge/` no Obsidian e navegar pelos mapas de conteúdo de cada área até qualquer nota em no máximo 2 cliques.
- [ ] Rodar o curador numa área e receber um Lote de curadoria com relatório do verificador antes da revisão.
- [ ] Rejeitar uma nota no lote e ver que ela não entra no Vault aprovado.
- [ ] Rodar a verificação de integridade e obter zero links quebrados, zero notas sem fonte e zero notas de conceito citando eventos datados.
- [ ] Simular a visão do analista numa data de 2015 e não encontrar nenhum caso histórico posterior a 2015.
- [ ] Responder ao banco de perguntas de referência consultando só o Vault e atingir a meta de cobertura.

### Fora de escopo
- Lições do revisor (o formato é definido aqui; a escrita é do PRD `revisor`).
- Diário do Paper trading (o espaço é reservado aqui; o conteúdo é do PRD `modo-ao-vivo`).
- Fichas de empresas específicas.

## Visão Geral

Este é o PRD #2 do roadmap (`tasks/ROADMAP.md`). Ele não depende do PRD `dados-b3` e pode correr em paralelo. Ele entrega o Vault, a "memória" de longo prazo do agente, montado só com fontes abertas (decisão do planejamento inicial, `docs/plano-inicial.md`), e o processo contínuo de curadoria que o faz crescer. O Vault é consumido pelo analista (PRD 4), recebe Lições do revisor (PRD 5) e o Diário do modo ao vivo (PRD 6). O estado do Vault faz parte de cada Versão do analista. Por isso mudanças nele precisam ser rastreáveis e aprovadas.

## Objetivos

- **Núcleo v1**: ~150 notas aprovadas cobrindo as 12 áreas, cada área com ao menos 8 notas e um mapa de conteúdo.
- **Rastreabilidade**: 100% das notas de conceito e de caso com ao menos uma fonte aberta citada (URL) e data de consulta.
- **Correção**: 100% das notas passam pelo verificador. Afirmações marcadas como divergentes = 0 nas notas aprovadas.
- **Integridade estrutural**: 0 links quebrados, 0 notas sem frontmatter obrigatório, 0 notas órfãs (sem nenhum link de entrada) fora dos mapas.
- **Integridade temporal**: 0 notas de conceito com eventos datados ou tickers específicos. 100% dos casos com data de conhecimento.
- **Utilidade**: um banco de ≥ 60 perguntas de referência (ex.: "como é tributada a venda de opção em swing trade?", "o que acontece com o strike de uma opção quando a empresa paga dividendo na B3?") com ≥ 90% respondidas corretamente consultando só o Vault.
- **Esforço do usuário**: revisar um Lote de curadoria de ~15 notas em até ~30 minutos, porque o relatório do verificador aponta onde olhar.

Estes objetivos não envolvem Splits. O efeito do Vault no desempenho é medido indiretamente nas Rodadas (PRDs 4 e 5), comparando Versões.

## Histórias de Usuário

- Como **usuário**, eu quero pedir ao curador um Lote de curadoria de uma área, para o Vault crescer sem que eu precise escrever tudo.
- Como **usuário**, eu quero revisar e aprovar ou rejeitar notas no Obsidian, guiado pelo relatório do verificador, para só entrar no Vault o que eu confio.
- Como **usuário**, eu quero navegar o Vault no grafo e nos mapas de conteúdo, para estudar e entender o que o agente "sabe".
- Como **curador** (agente), eu quero um padrão claro de nota e de fontes permitidas, para produzir notas consistentes.
- Como **verificador** (agente), eu quero conferir cada afirmação factual contra as fontes citadas, para barrar alucinações antes da revisão humana.
- Como **analista** (agente, PRD 4), eu quero encontrar rapidamente as notas relevantes para uma situação de mercado e seguir os links, sem ver casos posteriores à Data de decisão.
- Como **revisor** (agente, PRD 5), eu quero um lugar e um formato definidos para Lições, que linkam os conceitos que corrigem.

Casos extremos:
- Fontes que discordam entre si (ex.: regra de tributação alterada ao longo do tempo).
- Regras da B3 ou da Receita que mudaram dentro do período do backtest (ex.: horários, isenções). A nota precisa dizer desde quando vale cada versão da regra.
- Nota rejeitada que outra nota aprovada linkava.
- Duas notas sobre o mesmo conceito com nomes diferentes.

## Funcionalidades Principais

### F1. Estrutura do Vault
- **RF-01**: O Vault vive em `knowledge/` e é um vault Obsidian válido, com configuração mínima versionada (grafo e Dataview).
- **RF-02**: Tipos de nota: **conceito** (atemporal), **caso** (histórico datado), **regra** (regra de mercado/tributação com vigência), **setor**, **mapa de conteúdo** (MOC), **lição** (PRD 5), **diário** (PRD 6) e **fonte**.
- **RF-03**: Cada nota tem frontmatter obrigatório: tipo, área, tags, fontes (URL + data de consulta), confiança (alta/média/baixa), status (rascunho/verificada/aprovada), lote de origem. Casos também levam data de conhecimento. Regras levam vigência (início e fim).
- **RF-04**: Nomes de nota únicos, estáveis e em kebab-case; ligações por wikilinks; uma nota = um conceito.
- **RF-05**: Um mapa de conteúdo por área e um mapa raiz que leva a todos.

### F2. Áreas do núcleo v1
- **RF-06**: Cobrir 12 áreas: análise fundamentalista; análise técnica; macroeconomia; microeconomia; derivativos (opções, gregas, volatilidade); estratégias com opções; gestão de risco e dimensionamento; regras e funcionamento da B3; tributação de renda variável; setores da B3; finanças comportamentais; evidência acadêmica e fatores (com foco em estudos no Brasil).
- **RF-07**: Cada área tem uma lista de tópicos aprovada pelo usuário antes do primeiro Lote de curadoria.

### F3. Curadoria (curador)
- **RF-08**: O curador produz um Lote de curadoria por pedido do usuário (área + tópicos), com ~10–20 notas em status rascunho.
- **RF-09**: O curador usa só fontes abertas: B3 (incluindo B3 Educação), CVM, BCB, Receita Federal, Tesouro, IBGE, Wikipedia, artigos acadêmicos abertos e materiais públicos equivalentes. Toda nota é escrita com palavras próprias, sem copiar trechos.
- **RF-10**: O curador liga as notas novas às existentes e atualiza o mapa de conteúdo da área.
- **RF-11**: O curador não escreve eventos datados nem tickers em notas de conceito, regra ou setor. Exemplos históricos vão para notas de caso.

### F4. Verificação (verificador)
- **RF-12**: Antes da revisão humana, um verificador independente confere cada afirmação factual de cada nota do lote contra as fontes citadas e classifica: confirmada, divergente, sem fonte.
- **RF-13**: O verificador gera um relatório do lote com, por nota, as afirmações divergentes ou sem fonte, e uma recomendação (aprovar, corrigir, rejeitar). Notas sem pendências viram status verificada.
- **RF-14**: O curador pode corrigir as notas apontadas antes de o lote ir ao usuário (no máximo um ciclo de correção).

### F5. Revisão e aprovação (usuário)
- **RF-15**: O usuário revisa o lote no Obsidian e aprova, edita ou rejeita cada nota. Notas aprovadas passam a status aprovada. Rejeitadas são removidas e os links para elas são reportados.
- **RF-16**: Cada lote aprovado vira um único commit identificável. Só notas aprovadas contam para o analista.

### F6. Casos datados e visão temporal
- **RF-17**: Notas de caso têm data de conhecimento (a data em que o fato ficou público).
- **RF-18**: Deve ser possível obter "o Vault como visto em D": todas as notas aprovadas exceto casos com data de conhecimento posterior a D e Lições cuja evidência não seja permitida em D (regra detalhada no PRD `revisor`).
- **RF-19**: Notas de regra com vigência devem permitir saber qual versão da regra valia em D.

### F7. Integridade do Vault
- **RF-20**: Uma verificação automática reporta: links quebrados, frontmatter ausente ou inválido, notas órfãs, nomes duplicados, notas sem fonte, notas de conceito/regra/setor contendo anos ou tickers, casos sem data de conhecimento, notas não aprovadas referenciadas por aprovadas.
- **RF-21**: A verificação roda a cada lote e antes de congelar uma Versão. Qualquer erro impede o congelamento.

### F8. Banco de perguntas de referência
- **RF-22**: Manter um banco de ≥ 60 perguntas com respostas esperadas, aprovadas pelo usuário, cobrindo todas as áreas.
- **RF-23**: Uma avaliação responde às perguntas consultando só o Vault e reporta cobertura (nota relevante encontrada) e acerto por área, apontando lacunas para os próximos lotes.

### F9. Espaços para outros PRDs
- **RF-24**: Reservar `licoes/` com formato de Lição: Rodada e Split de origem, evidência, conceitos linkados e status.
- **RF-25**: Reservar `diario/` com formato de nota do Diário.

## Experiência do Usuário

- **Onde**: o usuário trabalha no Obsidian (leitura, grafo, revisão, edição) e no Claude Code (pedir lotes, rodar verificação e avaliação).
- **Fluxo de um lote**: o usuário pede "lote de derivativos: tópicos X, Y, Z" → curador escreve → verificador confere e o curador corrige → o usuário recebe um resumo com o link do relatório → revisa no Obsidian → aprova → commit.
- **Revisão rápida**: o relatório do verificador lista primeiro as notas com pendências e, em cada uma, as afirmações a conferir com o link da fonte.
- **Leitura**: notas curtas (alvo de 150–600 palavras), com definição no topo, explicação, aplicação na B3, armadilhas, links e fontes.
- **Idioma**: português do Brasil, com termos técnicos em inglês entre parênteses quando forem de uso comum.

## Integridade dos Dados e da Avaliação

- **Lookahead pelo Vault**: notas de conceito, regra e setor são atemporais e não podem citar eventos datados nem tickers. Isso é verificado automaticamente (RF-20). Fatos históricos só existem como casos datados, invisíveis ao analista antes da data de conhecimento (RF-18).
- **Regras que mudaram no tempo**: notas de regra registram vigência, para que o analista em 2014 aplique a regra de 2014 (RF-19).
- **Lições e Splits**: Lições nascem de evidência do Treino. A regra de visibilidade de Lições em Rodadas do próprio Treino é decidida no PRD `revisor`. Este PRD só garante que cada Lição carregue Rodada, Split e período da evidência para que a regra possa ser aplicada.
- **Versões**: o estado do Vault que entra numa Versão é um commit identificável. Duas Rodadas da mesma Versão veem exatamente o mesmo Vault.
- **Contaminação do LLM**: o Vault não reduz o que o modelo já sabe sobre o passado (ADR 0002). Ele só evita acrescentar contaminação.
- **Banco de perguntas**: as perguntas avaliam conhecimento conceitual e não citam desempenho de ativos, para não virar vazamento indireto.

## Restrições Técnicas de Alto Nível

- Motor: Claude Code (curador e verificador como agentes do projeto), sem API paga (ADR 0001).
- Formato: markdown puro, compatível com Obsidian. Nenhuma informação essencial pode depender de plugin, porque o analista lê os arquivos diretamente.
- O Vault é versionado no git. Tamanho modesto (texto), sem binários pesados.
- Pesquisa web durante a curadoria é permitida e esperada. Durante as Rodadas, o analista não acessa a web (ADR 0005).
- Custo: o curador e o verificador consomem o plano do usuário. Lotes de ~15 notas mantêm cada execução gerenciável.

## Conformidade e Uso Responsável

- Somente fontes abertas. Nenhum livro, curso ou material pago ou protegido é copiado ou resumido em detalhe. As notas são escritas com palavras próprias e citam a fonte. Conteúdo derivado da Wikipedia (CC BY-SA) é atribuído.
- O Vault é material educacional pessoal e não constitui recomendação de investimento. O mapa raiz diz isso explicitamente.
- Nenhuma credencial ou dado pessoal no Vault.
- Repositório privado (GitHub didimoneto).

## Fora de Escopo

- Escrita de Lições (PRD `revisor`) e de Diários (PRD `modo-ao-vivo`). Aqui só o formato e o espaço.
- Fichas de empresas específicas. Dados de empresas vêm da base ponto-no-tempo (PRD `dados-b3`).
- Notícias e conteúdo de mercado do dia a dia.
- Busca semântica por embeddings ou banco vetorial (avaliar se o Vault crescer muito além do núcleo).
- Expansão além do núcleo v1. Lotes adicionais seguem o mesmo processo, mas não são metas deste PRD.
- Publicação do Vault (Obsidian Publish, site).
- Material que o usuário já possua (PDFs, cursos). A decisão foi usar só fontes abertas.
