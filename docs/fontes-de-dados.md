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
- [V] Detalhes conferidos na Tarefa 4.0 (2026-10-10). URL: `https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/<Método>/<base64 do JSON>`.
  - `GetInitialCompanies` `{"language","pageNumber","pageSize"}`: lista de ~3.500 emissores (código de 4 caracteres, `tradingName`, CNPJ, `type`: "1" empresas, "4" BDR/ETP, "7" outros); inclui deslistadas recentes (CIEL).
  - `GetListedCashDividends` `{"language","pageNumber","pageSize","tradingName"}`: o `tradingName` é o nome de pregão **exato** (sem diferenciar maiúsculas e espaços nas pontas: "BRADESCO" dá 904 registros, "BRADESC" zero), igual ao NOMRES do COTAHIST. `pageSize` até 120; com 200 volta `totalRecords: null` e nenhum resultado (HTTP 200). Cada linha traz `typeStock` (ON/PN/PNA/PNB...; units não têm linha própria), `corporateAction` (DIVIDENDO, JRS CAP PROPRIO, RENDIMENTO), `dateApproval`, `lastDatePriorEx` (data-com), `valueCash`, `quotedPerShares` (1000 antes de ~2000: valor por mil ações) e o fechamento da data-com; **não** traz data de pagamento, e o provento pago em parcelas aparece em linhas idênticas (PETR4 25/04/2024: duas linhas de R$ 0,55015787).
  - `GetListedSupplementCompany` `{"issuingCompany","language"}`: `stockDividends` (por ISIN; `factor` de DESDOBRAMENTO e BONIFICACAO é o percentual de ações novas — MGLU 2020 1:4 = 300, CIEL 2017 20% = 20 —, o de GRUPAMENTO é a própria razão — MGLU 2024 10:1 = 0,1), `subscriptions` (percentual e preço), `cashDividends` só dos proventos recentes, com `paymentDate`. Rótulos fora desses (ex.: "RESG TOTAL RV" da CIEL em 2024) não são eventos de ajuste. Emissor desconhecido: HTTP 200 com corpo vazio.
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
- [V] Tarefa 4.0 (2026-10-10): `.../indexStatisticsProxy/IndexCall/GetPortfolioDay/<base64 de {"index","language","year"}>` (`year` em texto). `results` é uma matriz dia × mês (`day` 1–31, `rateValue1`..`rateValue12` em pt-BR, nulo sem pregão); `min`/`max` são agregados. 2024: 251 valores = 251 pregões, em todos os 25 índices de `config/dados.yaml` (IBOV, IFIX, IBXX, IBXL, IBRA, SMLL, MLCX, IDIV, IMOB, IFNC, ICON, IEEX, INDX, IMAT, UTIL, IGCX, IGCT, IGNM, ITAG, IVBX, ISEE, ICO2, BDRX, AGFS, IFIL). Ano em que o índice não existia: `results: null` (AGFS, IFIL em 2010); IFIX tem um valor só em 2010 (30/12).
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

## COTAHIST na prática (Tarefa 2.0 do dados-b3, 2026-10-09)
Conferido nos arquivos reais A2010, A2024, A2025, M01–M09/2026 e D02/01, D07/10 e D08/10/2026, e no InstrumentsConsolidated de 2026-10-08.
- [V] Arquivos em latin-1, quase todos ASCII puro; A2012 e A2014 trazem 0xC7 ("JOAÇABA") no NOMRES; o parser lê como latin-1, um byte por posição. Linhas de 245 posições + CRLF. O diário do ano anterior continua disponível (D23122025 = 200); o do dia ainda não publicado dá 404.
- [V] TOTREG do trailer tem **duas convenções**: conta cabeçalho + trailer (A2010, A2024, M09/2026, D02/01/2026) ou só os registros 01 (A2025, D07/10 e D08/10/2026). O parser aceita as duas e recusa qualquer outro total.
- [V] TPMERC presentes: 010 vista, 012/013 exercício de opções, 017 leilão, 020 fracionário, 021 (lotes "M"/"Q" de PETR4M/PETR4Q), 030 termo, 070/080 opções. `precos` usa 010/020; `opcoes` usa 070/080 com CODBDI 78/82 (CODBDI 74/75 = opções de IBOV, FATCOT 100 em 2026, fora de escopo).
- [V] CODBDI: 02 lote padrão (inclui IBOV11 "IBO/" e SMLL11 "SML)", que não são ações), 05–09/11 situações especiais, 58 "outros" (GOLL4 em 2024), 10 direitos/recibos, 12 FII, 13 FIAGRO (2024; em 2026 os FIAGRO estão no 14), 14 **mistura ETFs com FIAGRO, FI-Infra, FIP, FIDC e FINAM/FINOR**, 22 bônus, 34/35/36 BDR (36 = BDR de ETF), 96 fracionário. Até ~2012 os BDRs vinham no CODBDI 02 com ESPECI DRN/DR3.
- [V] ETF não sai do CODBDI/ESPECI (todas as cotas são "CI"). A separação usa o ISIN contra `config/regras/etfs_b3.yaml` (193 ETFs: união de 19 fotos do InstrumentsConsolidated de 2025-06-16 a 2026-10-08, SctyCtgyNm "ETF EQUITIES"/"ETF FOREIGN INDEX"; a B3 só serve ~16 meses para trás). O ISIN é estável (BOVA11, PIBB11, SMAL11 iguais em 2010 e 2026). [?] ETFs deslistados antes de 2025-06-16 (ex.: ESGU11, ESGD11) ficam como `fundo`.
- [V] FATCOT observados: 1, 100 (opções de índice) e 1000 (FINAM/FINOR; em 2010, 7.015 registros). Preços vêm por lote; QUATOT já está em unidades e VOLTOT em reais (FNAM11 02/01/2024: PREMED 0,33 por mil × 715.000 cotas ≈ VOLTOT R$ 242,21).
- [V] Estilo: o primeiro token do NOMRES é a raiz da série, que nem sempre tem 4 letras (BRAVA/BRAVAE e AZZAS/AZZASE em 2024) e pode terminar em E (VALE/VALEE). Regra: europeia se o token termina em "E" e difere das 4 primeiras letras do ticker. 15.207/15.207 séries de 08/10/2026 conferem com o `OptnStyle`.
- [V] (data, ISIN) é único no mercado 010. Opções cujo ISIN-objeto não negocia à vista existem (08/10/2026: 12 séries de units extintas com ISIN provisório "…CDAXX…", CPLE/AUAU/VAMO) e ficam com `objeto_ticker` nulo.
- [V] Ativo deslistado continua no arquivo do ano em que negociava (SOMA3: 147 pregões, de 02/01 a 31/07/2024).
- [V] Pregões: 251 em 2024, 250 em 2025, 187 de jan–set/2026. 09/07 e 25/01 têm pregão (desde 2022); 20/11, 24/12 e 31/12 não; Quarta-feira de Cinzas tem.

## Macro na prática (Tarefa 5.0 do dados-b3, 2026-10-10)
Conferido nas APIs reais em 2026-10-10 (fixtures em `tests/fixtures/macro/`, ver o LEIAME de lá).
- [V] **SGS**: `api.bcb.gov.br/dados/serie/bcdata.sgs.{cod}/dados?formato=json&dataInicial=dd/mm/aaaa&dataFinal=dd/mm/aaaa` (barras codificadas `%2F` funcionam). Valores em texto com ponto (`"0.043739"`, até 6 casas no CDI). Intervalo sem dados = HTTP 404 com `{"erro": {..."Value(s) not found"}}`; janela diária acima de 10 anos = erro `"O sistema aceita uma janela de consulta de, no máximo, 10 anos..."`. A série 432 (meta Selic) é diária e vai até a próxima reunião do Copom (em 10/10/2026: até 04/11/2026). O IPCA (433) vem com `data` = dia 1 do mês.
- [V] **python-bcb 0.4.0** baixa pelo próprio cliente httpx global (`bcb.http._CLIENT`), por fora do armazém; o construtor de consultas OData baixa os metadados do serviço. O projeto reusa só `bcb.sgs._get_url_and_payload` (URL do SGS) e `bcb.Expectativas.BASE_URL`; o HTTP é do `Armazem`.
- [V] **Focus (Olinda)** `ExpectativasMercadoAnuais`: sem limite de `$top` (um ano inteiro, 80.932 linhas, 19 MB, veio numa resposta). Indicadores exatos: `IPCA`, `Selic`, `PIB Total`, `Câmbio` (com acento). Cada (Indicador, Data, DataReferencia) aparece com `baseCalculo` 0 e 1 (0 = respostas dos últimos 30 dias; 1 = últimos 5 dias úteis); `IndicadorDetalhe` nulo nesses quatro. `Data` só em dias úteis (nada em 12–13/02/2024, Carnaval). O espaço no `$filter` precisa ser `%20`: com `+` o Olinda responde HTTP 400.
- [V] **SIDRA**: PIB 5932 (v 6564, % contra o trimestre anterior com ajuste sazonal) e 1621 (v 584, índice encadeado dessazonalizado), ambos com `c11255/90707` (PIB a preços de mercado), desde 1996; desemprego 4099 (trimestre civil, `D3C`=AAAATT) e 6381 (trimestre móvel, `D3C`=AAAAMM do último mês), v 4099, desde 2012. Valor ausente = `...` (1º trimestre da 5932) ou `..`.
- [V] **Calendário IBGE** (`api/v3/calendario/?qtd=3000`): 2.431 itens em ordem decrescente de data (2027 → 2017), uma página. Produtos mensais (IPCA 9256, PNAD 9171) preenchem só `ano/mes_referencia_inicio` (fim = 0), mas há exceções com fim preenchido; trimestrais (PIB 9300, PNAD 9173) trazem o último mês do trimestre em `mes_referencia_fim`. Há itens `tipo_id` 5 (estudos) dos mesmos produtos e um item mensal sem mês (PNAD de 30/10/2018). Horas inconsistentes (03:00, 11:00, 11:59, 12:00, 13:00, 17:36:59): só a data é usada.
- [V] Atraso entre o fim do período e a divulgação (2017–2027): IPCA 5–12 dias; PIB 59–66; PNAD mensal 24–62 (pico na pandemia); PNAD trimestral 43–69. Por isso a defasagem fixa do RF-18a usada antes de 2017 é: IPCA no 15º pregão do mês seguinte, PIB +70 dias, PNAD mensal +45 dias, PNAD trimestral +70 dias (o teste `test_defasagem_fixa_e_conservadora_em_todo_o_calendario_da_fixture` confere que nunca antecipa).
- [V] **Tesouro Direto**: CKAN `tesourotransparente.gov.br/ckan/dataset/df56aa42-.../resource/796d2059-.../download/precotaxatesourodireto.csv` (~15 MB, ~177 mil linhas, ASCII, `;`, vírgula decimal sem milhar, desde 2004; atualizado em D-1). Sem chave repetida (título, vencimento, Data Base); taxa de compra 0,00 é real (Tesouro Selic curto).
- [V] **ANBIMA ETTJ**: POST `Idioma=PT&Dt_Ref=dd/mm/aaaa&saida=csv` responde latin-1 com 4 blocos (parâmetros Svensson; ETTJ IPCA/PRE/inflação implícita por dia útil até ~10.500 du; PRE da Circular 3.361; erro título a título). Fim de semana, feriado ou data fora da janela (~3 semanas: 22 dias corridos ainda respondem) = **HTTP 200 com corpo vazio**.
