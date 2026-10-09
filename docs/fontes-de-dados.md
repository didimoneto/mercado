# Fontes de dados gratuitas — pesquisa de 2026-10-09

[V] = verificado no download/API/página oficial · [?] = incerto. Insumo para a techspec do `prd-dados-b3`.

## B3 COTAHIST
- [V] `https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{AAAA}.ZIP` (anual), `_M{MMAAAA}` (mensal), `_D{DDMMAAAA}` (diário). Desde 1986.
- [V] Diário publicado entre ~20:15 e ~21:45 (Brasília), observado, sem prazo oficial.
- [V] Layout: SeriesHistoricas_Layout.pdf no site da B3 (URL com hash). Registros de 245 bytes: 00 cabeçalho, 01 cotação, 99 trailer.
- [V] Opções: mercado 070 = call, 080 = put. PREEXE (189-201) já **ajustado por proventos**; o strike não sai do código da série. DATVEN (203-210) = vencimento. CODISI das opções = ISIN do **ativo-objeto**, que serve de vínculo. INDOPC e PTOEXE vêm zerados na prática.
- [V] Preços não ajustados; FATCOT = lote de cotação (1/1000). Deslistados incluídos. [?] Termos de uso não publicados.

## Proventos / eventos corporativos
- [V] B3 listedCompaniesProxy (não documentada): `GetListedCashDividends` dá dividendos e JCP desde ~1996, com dateApproval, data-com e valor. `GetListedSupplementCompany` dá desdobramentos, grupamentos, bonificações e subscrições. Lacuna: empresas deslistadas voltam vazias (viés de sobrevivência).
- [V] CVM IPE: data de entrega (sem hora) de avisos aos acionistas, fatos relevantes e comunicados; cobre deslistadas; os valores ficam no documento.
- [V] yfinance: só data-ex; soma dividendo e JCP da mesma data; sem data de anúncio. Uso só para conferência.

## CVM Dados Abertos (`dados.cvm.gov.br/dados/CIA_ABERTA/DOC/`) — licença ODbL
- [V] DFP desde 2010, ITR desde 2011, FRE e FCA desde 2010, IPE desde 2003. Atualização semanal.
- [V] O índice tem VERSAO, DT_RECEB e LINK_DOC. **As reapresentações sobrescrevem os números no ZIP** (só a última versão fica). Para ponto-no-tempo é preciso buscar a versão original pelo LINK_DOC.
- [V] FCA valor_mobiliario liga ticker ↔ CNPJ, com datas de negociação. IPE é agrupado por ano de entrega.

## BCB — licença ODbL
- [V] SGS `api.bcb.gov.br/dados/serie/bcdata.sgs.{cod}/dados?formato=json&dataInicial=&dataFinal=`. Séries diárias: máximo de 10 anos por consulta.
- [V] Códigos: Selic meta 432, Selic diária 11, CDI diário 12, IPCA 433, PTAX venda 1. [?] CDI anual 4389, PTAX compra 10813.
- [V] Armadilha: a série 432 traz data futura (vigência até o próximo Copom). Indexar pela data da decisão.
- [V] Focus (Olinda ExpectativasMercado*): desde 1999, ponto-no-tempo real (Data de coleta).

## IBGE SIDRA
- [V] `apisidra.ibge.gov.br/values/t/{t}/n1/all/v/{v}/p/all`. PIB: tabelas 5932 / 1621 / 1846. Desemprego: 4099 / 6381 (desde 2012).
- [V] Sem vintages: a série inteira é sobrescrita a cada divulgação.

## Índices B3
- [V] indexStatisticsProxy GetPortfolioDay (não documentada): IBOV diário desde 1968, IFIX desde 2012, um ano por chamada.
- [V] Só a carteira teórica atual. Não há histórico gratuito da carteira.

## yfinance / brapi
- [V] yfinance 1.7 exige Python ≥ 3.10 (curl_cffi). Não cobre opções B3. Deslistados voltam vazios. Rate limit e bloqueio de IP frequentes. Termos proíbem redistribuição.
- [V] brapi free: token, 15 mil req/mês, histórico de 3 meses. Inútil para backtest.

## Feriados
- [V] Ofícios anuais da B3 (2026: OC 003/2026-VNC + errata 041/2026). Feriados municipais de SP mudaram ao longo do tempo. Recomendação: calendário passado = datas de pregão presentes no COTAHIST.

## Pesquisa técnica 2 (2026-10-09)

### CVM: versão original
- [V] O índice DFP/ITR tem **uma linha por versão** (ID_DOC, DT_RECEB, LINK_DOC). Exemplo: Bradesco DFP 2025 v1 154611 (05/02/2026) e v2 155703 (25/03/2026). ITR 2011: 513 de 2510 linhas com VERSAO > 1. Os CSVs de demonstrações têm só a última versão.
- [V] LINK_DOC = `rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?CodigoInstituicao=1&NumeroSequencialDocumento=<ID_DOC>` gera um ZIP na hora, sem login nem captcha. A conexão cai com frequência (reset), então é preciso retry com backoff. O peso vem do PDF interno, até ~10 MB.
- [V] Formato novo: `<CDCVM>DFP<data>v<N>.xml`, raiz `XmlDemonstracoesFinanceiras`, `<Conta><CodigoConta>/<UltimoExercicio>/<PenultimoExercicio>`, valores em texto pt-BR, escala em `EscalaMoeda`, `VersaoDocumento` e `MotivoReapresentacao`.
- [V] Formato antigo (ex.: 2011): o `.itr`/`.dfp` dentro do ZIP é outro ZIP, com `InfoFinaDFin.xml` (`NumeroConta`, `ValorConta1..12`) e `PeriodoDemonstracaoFinanceira.xml`. [?] O mapeamento ValorContaN ↔ período não foi confirmado. [?] O ano da troca de formato também não. Não há layout oficial público. Parser de terceiros: pycvm 0.4.1 (MIT, 2023).

### Curva de juros
- [V] Tesouro Direto: CSV `PrecoTaxaTesouroDireto.csv` (tesourotransparente CKAN), de 31/12/2004 a D-1, `;` e vírgula decimal, com taxas e PUs de Prefixado, IPCA+, Selic etc. É a fonte histórica da curva.
- [V] ANBIMA ETTJ: `POST anbima.com.br/informacoes/est-termo/CZ-down.asp` (Idioma=PT, Dt_Ref, saida=csv) devolve parâmetros Svensson e vértices PRE/IPCA, sem cadastro, mas só para as **últimas ~3 semanas**. Histórico só coletando todo dia a partir de agora.

### Futuros B3
- [V] `b3.com.br/pesquisapregao/download?filelist=PR{AAMMDD}.zip,` traz o PriceReport BVBG.086 (4 XMLs de ~130 MB por dia; o último é o final) com ajuste (AdjstdQt), taxa de ajuste (AdjstdQtTax) e contratos em aberto de DI1, DOL, IND etc. Cobertura gratuita **só de ~2018 em diante**.

### IBGE calendário
- [V] `servicodados.ibge.gov.br/api/v3/calendario/?qtd=3000` devolve datas de divulgação de 05/01/2017 a 2027. produto_id: IPCA 9256, PIB trimestral 9300, PNAD mensal 9171, PNAD trimestral 9173. Filtros `de`/`ate` não funcionam; filtrar localmente. [?] O horário parece estar em UTC. Antes de 2017, usar a defasagem fixa (RF-18a).

### Focus
- [V] Olinda só tem `Data` (coleta diária). Não há data de publicação. Os dados da semana aparecem no relatório seguinte. [?] A publicação costuma ser na segunda por volta das 8h30, mudando com feriados. Regra adotada: coleta até a sexta da semana S fica liberada no primeiro pregão da semana S+1.

### Opções: estilo
- [V] Puts sobre ações: 100% europeias. Calls: mistas (~64% americanas). Opções de índice: europeias.
- [V] No COTAHIST, o estilo vem no NOMRES (posições 28-39): raiz com sufixo "E" = europeia. Bateu 100% com o `OptnStyle` do InstrumentsConsolidated (`arquivos.b3.com.br/api/download/requestname?fileName=InstrumentsConsolidated&date=AAAA-MM-DD` → token).

### Bibliotecas (PyPI, 2026-10-09)
- polars 2.0.0 (major nova), duckdb 1.5.6, scipy 1.18.1, QuantLib 1.43 (wheels), vollib 1.0.11 (sucessor do py_vollib; o py_vollib_vectorized está abandonado), **python-bcb 0.4.0** (SGS, Olinda e Focus; reusar).
- Parsers de COTAHIST (b3fileparser 0.2.1, bovespa) são fracos. O layout fixo de 245 bytes é trivial em polars.
