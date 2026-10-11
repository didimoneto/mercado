# Tech Spec — Dados B3 ponto-no-tempo (`prd-dados-b3`)

## Resumo Executivo

O pacote Python `mercado` (uv, Python 3.12) baixa cada fonte gratuita para um **armazém de brutos** imutável em `data/raw/`, com manifesto de downloads. Depois normaliza o conteúdo em **tabelas Parquet** particionadas por ano e expõe tudo por um arquivo DuckDB (`data/mercado.duckdb`) com views. Toda linha normalizada carrega `publicado_em`, `liberado_em` e `qualidade`. `liberado_em` é calculado num único módulo de regras de mercado (`mercado.regras`), que concentra calendário de pregões, regra de liberação de datas sem hora, lote de cotação e fatores de ajuste de proventos.

Os PRDs seguintes consomem os dados **somente** pela API `BaseEm(D)`. Ela filtra `liberado_em <= D`, escolhe a versão vigente de dados versionados (balanços reapresentados) e se recusa a operar sobre uma base que não esteja apta. Os derivados que dependem só de dados do próprio pregão (Universo, gregas) são materializados. O preço ajustado e os indicadores fundamentalistas são calculados sob demanda dentro de `BaseEm(D)`, porque dependem de D. A garantia de anti-lookahead é um teste de propriedade (hypothesis) que varre todas as tabelas expostas, com datas de todos os Splits.

## Arquitetura do Sistema

### Visão Geral dos Componentes

Todos os componentes são novos (repositório sem código).

| Componente | Responsabilidade |
|---|---|
| `mercado/config.py` | Caminhos (`MERCADO_DATA`, padrão `./data`), parâmetros (limites de liquidez, tolerâncias) lidos de `config/dados.yaml` |
| `mercado/regras/` | **Única fonte das regras de mercado**: `calendario.py` (pregões passados vindos do COTAHIST, futuros vindos de `config/feriados.yaml`), `liberacao.py` (cálculo de `liberado_em`), `lote.py` (FATCOT), `ajuste.py` (fatores de proventos), `opcoes.py` (estilo pelo NOMRES, dias úteis até o vencimento) |
| `mercado/raw/` | `http.py` (cliente httpx com retry/backoff e limite de taxa por host), `armazem.py` (grava bruto com sha256 e manifesto, extração segura de ZIP, idempotência) |
| `mercado/fontes/` | Um módulo por fonte (`baixar()` → bruto; `normalizar()` → DataFrame polars no schema canônico): `cotahist`, `b3_indices`, `b3_proventos`, `cvm_cadastro` (FCA), `cvm_demonstracoes` (CSVs), `cvm_versoes` (LINK_DOC, XML novo e antigo), `cvm_ipe`, `bcb` (via python-bcb: SGS e Focus), `ibge` (SIDRA + calendário), `tesouro`, `anbima_ettj`, `yahoo_conferencia` (só o adaptador: `obter_yahoo` → ajustados) |
| `mercado/tabelas/` | Schemas canônicos (`schemas.py`) e escrita/leitura de Parquet particionado, registro de tabelas (`registro.py`: nome, chaves, se é versionada, coluna de liberação) |
| `mercado/derivados/` | Materializados: `universo.py`, `opcoes_gregas.py`. Sob demanda (SQL usado por `BaseEm`): `precos_ajustados.sql`, `indicadores.sql` |
| `mercado/pit/base_em.py` | API `BaseEm(D)`, o único ponto de leitura para consumidores |
| `mercado/qualidade/` | `checks.py` (cada check devolve `Problema`s de `mercado.problemas`; registro `CHECKS`, tupla de `CheckPorConsulta` declarativos e `CheckPorFuncao`), `conferencia_yahoo.py` (comparação do ajustado com o Yahoo e veredito; o adaptador fica em `fontes/yahoo_conferencia`), `formato.py` (números pt-BR), `relatorio.py` (markdown), `estado.py` (`data/estado.json` com `apta`, códigos de saída) e `execucao.py` (`executar_qualidade` + `gravar_qualidade`, usados por `qualidade` e, na 9.0, por `carregar`/`atualizar`) |
| `mercado/cli.py` | `mercado dados carregar | atualizar | qualidade | consultar` (typer) |
| `mercado/orquestrador.py` | Etapas de `carregar`/`atualizar` (uma por fonte ou derivado, na ordem das dependências: cotahist → b3_indices → b3_proventos → macro → universo → gregas → cvm_cadastro → cvm_ipe → cvm_demonstracoes); fonte que levanta vira `Problema` crítico e as outras seguem; fim = `executar_qualidade` + `gravar_qualidade` |
| `config/` | `dados.yaml` e `feriados.yaml` (versionados) |
| `tests/` | `fixtures/` (recortes reais pequenos), `unit/`, `integracao/`, `rede/` |

**Fluxo de dados**

```
fonte externa ──baixar──▶ data/raw/<fonte>/… + manifesto (DuckDB: downloads)
            ──normalizar──▶ data/parquet/<tabela>/ano=AAAA/*.parquet  (+ publicado_em, liberado_em, qualidade)
            ──derivar────▶ data/parquet/universo, opcoes_gregas
            ──checar─────▶ data/qualidade/<carga_id>.md + data/estado.json (apta?)
consumidor (PRD 3/4/6) ──▶ BaseEm(D) ──▶ views DuckDB filtradas por liberado_em <= D
```

## Design de Implementação

### Interfaces Principais

```python
class Fonte(Protocol[Bruto]):            # Bruto = como a fonte identifica cada bruto (ex.: ArquivoB3)
    nome: str                            # o Armazem entra no construtor da fonte
    def pendentes(self, ate: date) -> list[ItemDownload]: ...       # o que falta no armazém
    def baixar(self, item: ItemDownload) -> ResultadoDownload: ...  # fontes.baixar_item(armazem, item):
                                                                    # Armazem.obter + item.alternativas;
                                                                    # falha de rede nunca levanta
    def disponiveis(self) -> dict[Bruto, ResultadoDownload]: ...    # brutos ok conferidos com o disco
    def normalizar(self, brutos: Mapping[Bruto, ResultadoDownload]) -> dict[str, pl.DataFrame]: ...
        # tabela -> linhas canônicas; ZIP extraído por Armazem.extrair(resultado); a fonte pode aceitar
        # argumentos keyword-only opcionais de contexto (COTAHIST: mapa_isin_anterior)

def liberado_em(publicado_em: date, hora: time | None, cal: Calendario) -> date:
    """Primeiro pregão em que o dado pode ser usado no fechamento (ver Integridade)."""
```

```python
class BaseEm:
    def __init__(self, d: date, *, permitir_nao_apta: bool = False,
                 cfg: Config | None = None, registro: Registro = REGISTRO): ...
        # BaseNaoApta se estado.apta=False, sem estado.json ou estado inválido; registro= só para testes
    def precos(self, tickers=None, desde=None, ajustado=False) -> pl.DataFrame: ...
    def opcoes(self, objeto: str, com_gregas=True) -> pl.DataFrame: ...
    def proventos(self, tickers=None) -> pl.DataFrame: ...
    def demonstracoes(self, cnpj: str) -> pl.DataFrame: ...      # versão vigente em D
    def indicadores(self, tickers=None) -> pl.DataFrame: ...
    def eventos(self, desde: date) -> pl.DataFrame: ...
    def macro(self, series: list[str]) -> pl.DataFrame: ...
    def universo(self) -> pl.DataFrame: ...
    def sql(self, consulta: str, parametros=None) -> pl.DataFrame: ...  # só as relações já filtradas por D
```

`BaseEm` registra, numa conexão DuckDB efêmera em memória, cada tabela de `tabelas/registro.py` como um `pyarrow.dataset` já filtrado por `liberado_em <= D` (o DuckDB nunca recebe o caminho dos Parquets). Para tabelas versionadas, a relação `<tabela>` é uma view com a maior versão liberada de cada **documento** (`QUALIFY versao = max(versao) OVER (PARTITION BY documento)`, a versão inteira, nunca conta a conta), e `<tabela>_versoes` traz todas as versões liberadas até D. A conexão nasce com `enable_external_access=false`, `python_enable_replacements=false` e `lock_configuration=true`: `sql()` não lê arquivos (`read_parquet`, `ATTACH`, `COPY`) nem reabre o acesso. Nenhuma relação sem filtro é exposta pela classe, e `BaseEm` não abre `data/mercado.duckdb` (sem disputa com o lock de escrita do armazém). Métodos cujas tabelas ainda não existem levantam `NotImplementedError` com a tarefa que os entrega. `universo()` devolve o Universo **vigente** em D (as linhas do mês mais recente liberado; o histórico fica na relação `universo` de `sql()`). `opcoes(objeto, com_gregas=True)` junta a cada linha de `opcoes` as colunas de `opcoes_gregas` do mesmo pregão (schema `OPCOES_COM_GREGAS`; nulas na série que não foi calculada), mais `qualidade_gregas` (a `qualidade` da linha de `opcoes_gregas`: a pior entre a opção, o spot, o CDI e os proventos usados; `qualidade` continua a da opção). `universo()` não confere se o mês é o de D; as gregas avisam no log quando o Universo vigente num pregão não é o do mês dele. `precos(ajustado=True)` roda `derivados/precos_ajustados.sql` sobre as relações já filtradas e devolve o schema de `precos`, com os preços ajustados e quantidade/volume brutos. SQL direto em `mercado.duckdb` fica só para exploração manual.

### Modelos de Dados

Colunas comuns a toda tabela normalizada: `publicado_em DATE`, `liberado_em DATE`, `qualidade ENUM('original','revisado','aproximado')`, `fonte VARCHAR`, `carga_id VARCHAR`. `carga_id` é a carga que baixou o bruto de origem (linha do manifesto), não a carga que normalizou: o mesmo bruto gera o mesmo Parquet em qualquer carga. Schemas em `tabelas/schemas.py`; chave, coluna de partição (`ano=AAAA`) e versionamento (`coluna`, `documento`) em `tabelas/registro.py`.

| Tabela | Chave | Colunas principais | Origem |
|---|---|---|---|
| `pregoes` | data | data | COTAHIST + `feriados.yaml` |
| `precos` | data, ticker | codbdi, tpmerc, especi, isin, abertura, maxima, minima, fechamento, medio, vol_financeiro, negocios, quantidade (por unidade, FATCOT aplicado) | COTAHIST (mercados 010/020 à vista, FIIs, ETFs, BDRs) |
| `opcoes` | data, ticker | tipo (call/put), objeto_isin, objeto_ticker, strike (PREEXE), vencimento (DATVEN), estilo (NOMRES "E"), preços, negócios, volume | COTAHIST 070/080 |
| `indices` | data, indice | valor | B3 indexStatisticsProxy |
| `proventos` | isin, tipo, data_aprovacao, data_com, parcela | emissor, ticker, data_ex, data_pagamento (quando a B3 informa), valor (dinheiro por ação), fator (razão do evento: ações depois ÷ antes), liberado_apos_data_com | B3 listedCompaniesProxy |
| `empresas` | cnpj, ticker, **id_documento** | dt_refer, denominacao, valor_mobiliario, classe_pn, inicio, fim, segmento, setor; versionada por FCA (documento = cnpj): vale a lista do FCA mais recente liberado | CVM FCA valor_mobiliario + geral (só ações/units em bolsa) |
| `demonstracoes` | cnpj, **tipo** (DFP/ITR), dt_refer, demonstracao, consolidado, cd_conta, **periodo** (saldo/acumulado/trimestre), **versao** | dt_ini_exerc, dt_fim_exerc, ds_conta, vl_conta, escala, conta_fixa, id_doc (`publicado_em` = DT_RECEB); documento = (cnpj, tipo, dt_refer) | CVM CSV (última versão) + LINK_DOC (versões anteriores); BPA, BPP, DRE, DFC_MI, DFC_MD e DVA (a DVA dá a depreciação do EBITDA) |
| `capital` | cnpj, tipo, dt_refer, versao | qtd_on, qtd_pn, qtd_total, tesouraria_on/pn/total (como informadas), escala_qtd, id_doc; documento = (cnpj, tipo, dt_refer) | CSV `composicao_capital` dos ZIPs DFP/ITR (só **desde 2020**; escala inferida pelo lucro por ação) + XML das versões anteriores (escala do documento) |
| `eventos` | **num_protocolo** (numProtocolo do link) | protocolo (Protocolo_Entrega, pode faltar), versao (nula até 2015), cnpj, denominacao, codigo_cvm, categoria, tipo, especie, assunto, data_referencia, data_entrega, apresentacao, link | CVM IPE (linhas repetidas removidas) |
| `macro` | serie, data_ref | valor (`Decimal(28,10)`); `data_ref` = dia (séries diárias) ou 1º dia do período de referência | BCB SGS (cdi, selic, selic_meta, ptax_venda, ipca), IBGE SIDRA (pib_var_trimestral, pib_indice_dessaz, desemprego_trimestral, desemprego_movel) |
| `focus` | indicador, data_coleta, data_referencia | mediana, media, desvio, minimo, maximo, respondentes | BCB Olinda `ExpectativasMercadoAnuais` (ipca, selic, pib, cambio; só `baseCalculo` 0) |
| `curva` | data, titulo, vencimento | taxa_compra, taxa_venda, pu_compra, pu_venda, pu_base | Tesouro Direto (2004→) |
| `ettj` | data, curva, vertice_du | taxa | ANBIMA ETTJ (pre, ipca, inflacao_implicita, pre_circular_3361; coleta diária daqui em diante) |
| `ettj_svensson` | data, curva | beta1..beta4, lambda1, lambda2 (float) | ANBIMA ETTJ (pre, ipca) |
| `universo` | mes, ticker | isin, classe (acao/etf), acoes_etfs (entre as 40), objeto_opcoes (entre os ~6 objetos), posicao, vol_medio, presenca, posicao_opcoes, vol_medio_opcoes, presenca_opcoes; uma linha por ticker (PETR4 pode ser ação do top 40 e objeto ao mesmo tempo, por isso dois booleanos em vez de `tipo`); liberado no 1º pregão do mês | derivado de `BaseEm(pregão anterior ao 1º do mês)` |
| `opcoes_gregas` | data, ticker | objeto_ticker, spot, du_venc, taxa, vp_dividendos, moneyness (strike/spot), iv, delta, gama, theta (por dia útil), vega (por 1 p.p.), modelo (`pl.Enum`: `black_scholes`/`quantlib_fd_dividendos`), situacao (`pl.Enum`: calculada, iliquida, sem_solucao, no_vencimento, sem_calendario, sem_objeto, sem_taxa — sem CDI divulgado ou o último com mais de `gregas.cdi_defasagem_maxima` pregões); uma linha por série negociada em D sobre os objetos do Universo vigente | derivado de `BaseEm(D)` |
| `downloads` (manifesto) | url, baixado_em | fonte, caminho, sha256, status, bytes | armazém |

Identificação de classes no COTAHIST pelo CODBDI e pela ESPECI ([?] confirmar os códigos no layout: 02 lote padrão, 12 FII, 14 ETF/certificados). Ações são ON/PN/UNT no mercado 010. Os ETFs serão confirmados contra a lista de ETFs da B3 no fixture.

### Interfaces de Linha de Comando e Agentes

| Comando | Comportamento |
|---|---|
| `mercado dados carregar [--desde 2010-01-01] [--fontes …] [--no-conferir-yahoo]` | Carga completa e retomável: para cada fonte, `pendentes → baixar → normalizar`, depois derivados (Universo e gregas refeitos desde `--desde`) e qualidade. Progresso por fonte. Código de saída 0 = base apta, 2 = base não apta (ou fonte desconhecida), 1 = erro (sem estado novo), 130 = interrompida (Ctrl+C; rodar de novo retoma pelo manifesto). Versões anteriores da CVM: no máximo `cvm.versoes_por_carga` por carga, companhias do Universo primeiro |
| `mercado dados atualizar [--fontes …] [--no-conferir-yahoo]` | Mesmo pipeline com `pendentes(ate=hoje)`, a partir de 1º de janeiro do ano do primeiro pregão já gravado; Universo só a partir do último ano calculado e gregas só dos pregões depois do último calculado. Se o COTAHIST do pregão esperado (último pregão até hoje pelo calendário) ainda não saiu, as outras fontes rodam assim mesmo (ETTJ e cópias datadas do dia) e a carga termina com a mensagem "pregão D ainda não publicado", sem mudar o código de saída (0 se a base continua apta) (a confirmar, PENDENCIAS #9; texto original: "termina com código 0") |
| `mercado dados qualidade [--no-conferir-yahoo]` | Reexecuta só os checks, o relatório e o `estado.json` (D = último pregão). Mesmos códigos de saída de `carregar` |
| `mercado dados consultar --em D "<sql>"` | Atalho para `BaseEm(D).sql` (exploração) |

Não há agentes neste PRD. Os PRDs 4 e 6 importam `BaseEm`.

## Pontos de Integração

Detalhes e evidências estão em `docs/fontes-de-dados.md`. Tratamento comum: httpx com timeout de 60 s, até 6 tentativas com backoff exponencial e jitter (tenacity), limite de taxa por host (padrão 1 req/s; CVM ENET 0,5 req/s) e cabeçalho User-Agent identificável. Uma falha de fonte secundária vira `Problema` no relatório e não interrompe as outras fontes.

| Fonte | Como | Idempotência / vintage |
|---|---|---|
| COTAHIST | anual até o ano anterior; diário para o ano corrente (mensal como fallback) | arquivo imutável por nome; o anual do ano corrente não é usado |
| B3 proventos / índices | JSON (parâmetros em base64), um emissor ou ano por chamada | proventos: bruto datado `AAAA-MM-DD` a cada carga, uma página por arquivo (vale a cópia completa mais recente de cada emissor); índices: ano fechado baixado uma vez, ano corrente datado a cada carga (só entram pregões anteriores ao dia da cópia) |
| CVM DFP/ITR/FCA/IPE (ZIPs) | `dados.cvm.gov.br`; CSVs lidos do ZIP em memória (`Armazem.ler_do_zip`) | **cópia datada a cada carga** do ano de `ate` e do anterior (ZIPs mudam semanalmente; daqui em diante dá vintage exato); anos antigos: uma cópia sem data |
| CVM versões | documento do ENET (URL do LINK_DOC montada do ID_DOC, em https) de toda linha do índice com versão < última, fila priorizada e limitada por carga | imutável por ID_DOC. O PDF é descartado antes de o armazém registrar o bruto (`Armazem.obter(preparar=)`) |
| BCB SGS / Focus | Armazém faz o HTTP; python-bcb dá a URL do SGS (`bcb.sgs._get_url_and_payload`) e a base do Olinda (as funções de download dele usam um cliente httpx próprio, fora do armazém). Uma consulta por série e ano (bloco ≤ 10 anos) | ano fechado (anterior ao ano de `ate − 60 dias`) baixado uma vez (se a cópia `ok` for ilegível, uma cópia datada do ano por carga até uma válida); janela aberta (até 2 anos) com cópia datada a cada carga: relê os últimos 60 dias |
| IBGE | SIDRA + `api/v3/calendario/?qtd=3000` | cópia datada (base para vintages futuros) |
| Tesouro / ANBIMA | CSV completo / POST diário | Tesouro: cópia datada; ANBIMA: um arquivo por Dt_Ref (pregões das últimas 3 semanas antes de `ate`; corpo vazio num pregão da janela = falha de download, o dia continua pendente; resposta 200 fora do formato fica no armazém e o dia é pedido de novo numa cópia datada) |
| Yahoo | yfinance (grupo opcional `conferencia`), só para o check de divergência | nunca entra em tabela consumível |

**Segurança**: todo arquivo baixado é tratado como não confiável. A extração de ZIP valida caminhos (sem `..` nem caminhos absolutos) e impõe limites de tamanho descompactado e de aninhamento (ZIP dentro de ZIP nos documentos antigos da CVM). XML é lido com `defusedxml`. Não há credenciais.

## Integridade da Avaliação

**Cálculo de `liberado_em`** (implementado só em `regras/liberacao.py`; fechamento considerado às 17h00):

| Dado | publicado_em | hora conhecida | liberado_em |
|---|---|---|---|
| Preços, opções, índices | data do pregão | fechamento | o próprio pregão |
| Demonstrações, IPE, avisos | DT_RECEB / Data_Entrega | não | próximo pregão **após** publicado_em |
| Proventos | data_aprovacao | não | próximo pregão após aprovação; alerta se > data_com |
| Focus | 1º pregão da semana seguinte à coleta | 8h30 | esse pregão |
| IPCA, PIB, PNAD (≥ 2017) | calendário IBGE | 9h | o pregão da divulgação |
| IPCA, PIB, PNAD (< 2017 ou fora do calendário) | defasagem fixa (RF-18a): IPCA 15º pregão do mês seguinte; PIB +70 d; PNAD mensal +45 d; PNAD trimestral +70 d | não | próximo pregão, `qualidade='aproximado'` (PIB/PNAD com data oficial ficam `revisado`) |
| Meta Selic (SGS 432) | data de início de vigência | — | essa data. Linhas com data > hoje são descartadas na carga |
| CDI, Selic diária, PTAX | data_ref | fim do dia | próximo pregão |
| Tesouro / ANBIMA | Data Base | fim do dia | próximo pregão |

- **Versionamento**: `demonstracoes` e `capital` guardam todas as versões. `BaseEm` escolhe a maior versão com `liberado_em <= D`. Quando o download de uma versão falha, a primeira versão disponível depois da versão faltante recebe `qualidade='revisado'` e o problema vai ao relatório. `empresas` é versionada pelo FCA (`id_documento`).
- **Preço ajustado sob demanda**: em `BaseEm(D)`, o fator de cada evento com `data_ex <= D` e `liberado_em <= D` é aplicado a todos os preços anteriores à data-ex, ligados pelo ISIN (o fracionário do mesmo ISIN também ajusta). Por (ISIN, data-ex): dinheiro (dividendo/JCP/rendimento) `1 − Σvalor/fechamento_data_com` (fechamento bruto do lote padrão no último pregão até a data-com); desdobramento/grupamento/bonificação `1/razão`. Subscrição fica na tabela sem ajustar. Fórmulas em `regras/ajuste.py` (escalar e SQL); seleção em `derivados/precos_ajustados.sql`. Um evento ainda não liberado em D nunca altera a série vista em D (teste de propriedade `tests/integracao/test_precos_ajustados_pit.py`).
- **Indicadores** (SQL em `BaseEm`, `derivados/indicadores.sql`; regras e contas em `regras/fundamentos.py`): fluxo TTM = soma dos 4 últimos trimestres liberados (cada trimestre = acumulado − acumulado anterior do exercício; 4T = DFP − 9M acumulado do ITR; faltando um, nulo); balanço = último liberado (consolidado se houver); valor de mercado = Σ classes (preço bruto de D × ações em circulação da última composição de capital liberada; escala ausente no documento = a do capital da companhia liberado mais recentemente até D (datas dele entram no indicador, que fica no mínimo `aproximado`); sem nenhuma, nulo). Receita, EBITDA (EBIT 3.05 + D&A 7.04.01 da DVA) e dívida só no plano das companhias industriais (bancos e seguradoras ficam nulos nesses); lucro (parte da controladora) e patrimônio líquido achados pela descrição da conta, porque o código muda com o plano (lucro 3.11 ou 3.09; PL 2.03 ou 2.07); classe ON/PN pelo sufixo do ticker.
- **Gregas**: só usam dados do pregão D e proventos liberados até D com data-ex entre D e o vencimento.
- **Sobrevivência**: `precos` e `universo` incluem deslistados. O check `proventos_deslistados` conta emissores do COTAHIST sem nenhum provento na B3 e informa a quantidade.
- **Reprodutibilidade**: cada carga tem `carga_id` e o relatório registra os sha256 dos brutos usados.

## Abordagem de Testes

TDD: cada componente começa pelo teste que o especifica. Testes offline por padrão; `pytest -m rede` acessa a internet.

### Testes Unidade

- `regras/liberacao`: tabela acima caso a caso. Sexta → segunda, véspera de feriado, Focus com feriado na segunda, Selic com data futura.
- `regras/calendario`: pregões derivados de fixture; dias úteis até o vencimento atravessando feriado.
- `regras/ajuste`: série sintética com dividendo, desdobramento 1:2 e grupamento 10:1, com resultado conhecido. Um evento não liberado em D não altera a série.
- `fontes/cotahist`: parse de linhas reais de 245 bytes (ação, FII, opção call americana, put europeia, ativo com FATCOT 1000, trailer).
- `fontes/cvm_versoes`: XML formato novo (recorte da Energisa v1) e antigo (recorte do ITR 3T2011), valores pt-BR e escala.
- `derivados/opcoes_gregas`: IV recupera a vol de entrada (round-trip) em europeia (vollib) e americana (QuantLib); call americana sem dividendo até o vencimento = europeia; série sem negócio fica com `iv` nulo.
- `derivados/universo`: deslistado entra enquanto negociava; janela usa só pregões anteriores ao 1º do mês; elegibilidade de 90%.
- `qualidade/checks`: cada check dispara com fixture defeituosa; severidade crítica deixa `apta=False`.

### Testes de Integração

- Monta uma mini-base de ponta a ponta a partir de `tests/fixtures/` (um mês de COTAHIST recortado, CSVs CVM de 2 empresas incluindo uma reapresentação, JSONs BCB e IBGE) e consulta via `BaseEm`.
- **Anti-lookahead (propriedade, hypothesis)**: para D aleatório em cada Split, toda tabela exposta por `BaseEm(D)` tem `max(liberado_em) <= D`. Para tabelas versionadas, a versão devolvida é a correta.
- `atualizar` rodado 2× seguidas produz Parquets idênticos (hash).
- `BaseEm` levanta `BaseNaoApta` com `estado.apta=False`.

### Testes de Sanidade / Regressão de Resultados (`-m rede`, rodados após a carga real)

- Bradesco DFP 2025: `BaseEm(2026-03-20)` devolve os números da v1 e `BaseEm(2026-03-26)` os da v2 (ponto a validar do PRD).
- Divergência de retorno ajustado frente ao Yahoo (razão adj(t1)/adj(t2) em 20 tickers × 50 datas) ≤ 0,5% em ≥ 98% dos pontos.
- Payoff no vencimento: para séries vencidas, o valor intrínseco calculado com o fechamento do objeto no vencimento é coerente com o último preço negociado (tolerância por liquidez).
- Contagem de pregões por ano entre 245 e 252, sem buracos.
- Tamanho total da base e tempo de `BaseEm(D).precos()` registrados no relatório.

## Sequenciamento de Desenvolvimento

### Ordem de Construção

1. **Esqueleto**: `pyproject` (uv, 3.12), config, CLI vazia, `raw/` (http + armazém + extração segura), pytest e hypothesis. Tudo depende disso.
2. **Calendário + COTAHIST** (`precos`, `opcoes`, `pregoes`): é a régua de tempo e a maior fonte.
3. **`regras/liberacao` + `tabelas/` + `BaseEm` + teste anti-lookahead**: o contrato central, cedo, para que cada fonte nova já nasça testada contra ele.
4. **Proventos + ajuste sob demanda + índices.**
5. **Macro**: BCB (SGS e Focus), IBGE (com calendário), Tesouro, ANBIMA.
6. **CVM**: FCA (ticker ↔ CNPJ), demonstrações CSV, versões via LINK_DOC (é a parte mais lenta e frágil, então roda em background e retomável), IPE, capital; depois indicadores.
7. **Universo** (depende de 2) e **opções/gregas** (depende de 2, 4 e 5).
8. **Qualidade + relatório + conferência Yahoo + `estado.apta`.**
9. **`atualizar` incremental** e testes de idempotência.
10. **Carga real completa** + testes `-m rede` + ajuste das tolerâncias.

### Dependências Técnicas

- `uv python install 3.12` (o sistema tem 3.8/3.10).
- Dependências: polars 2.x, duckdb 1.5, httpx, tenacity, python-bcb, QuantLib, vollib, typer, defusedxml, pytest, hypothesis; opcional `yfinance` (grupo `conferencia`). **polars 2.0 saiu em 06/10/2026**: confirmar mudanças de API via Context7 antes de implementar.
- Disco: estimativa de ~5–15 GB com brutos (os PDFs da CVM são descartados).
- Rede estável para a primeira carga (estimada em várias horas por causa das versões da CVM).

## Monitoramento e Observabilidade

- Logs em `data/logs/<carga_id>.log` (INFO por fonte: itens pendentes, baixados, falhas; DEBUG por requisição).
- Relatório `data/qualidade/<carga_id>.md`, que é o painel do usuário: cobertura por fonte e ano, problemas por severidade, versões CVM recuperadas vs falhas, divergência frente ao Yahoo, contagem de dados `revisado`/`aproximado`, tempos e tamanho.
- `data/estado.json`: `apta`, `ultima_carga`, `ultimo_pregao`, `carga_id`, lido por `BaseEm` e pelos PRDs seguintes.
- O manifesto `downloads` permite auditar qualquer linha até o arquivo bruto.

## Considerações Técnicas

### Decisões Principais

- **Parquet + DuckDB + polars**: colunar, rápido num notebook, sem servidor. SQLite rejeitado por performance analítica; DuckDB único rejeitado por portabilidade e reescrita.
- **`BaseEm` como porta única** (ADR 0007): concentra o anti-lookahead num lugar testável. Views SQL soltas foram rejeitadas porque qualquer consumidor poderia esquecer o filtro.
- **Ajuste e indicadores sob demanda, Universo e gregas materializados**: o primeiro par depende de D (materializar por D explode o volume); o segundo depende só do próprio pregão.
- **Parser próprio de COTAHIST e de XML da CVM**: as bibliotecas existentes são abandonadas ou fracas. O formato é estável e simples. **python-bcb reusado** para SGS e Focus.
- **Gregas por estilo** (escolha do usuário): europeias com Black-Scholes sobre `S − VP(dividendos)` (vol implícita do vollib série a série, porque o vollib não aceita vetores; preço e gregas vetorizados em numpy); americanas com QuantLib e dividendos discretos, **só** quando há dividendo liberado antes do vencimento (caso contrário a americana = europeia). O QuantLib 1.43 não aceita dividendos na árvore binomial (`BinomialVanillaEngine(process, steps)`); o motor com dividendos discretos e exercício antecipado é a diferença finita `FdBlackScholesVanillaEngine(process, dividendos, passos_tempo, passos_preco)`, e a vol implícita é a raiz (Brent) do preço desse mesmo motor. Tempo em dias úteis/252 e taxa = último CDI divulgado até D (recusado se tiver mais de `gregas.cdi_defasagem_maxima` pregões, padrão 5: a série fica `sem_taxa`), contínua na base 252 (`regras/opcoes.py`); dias úteis pelo calendário da base (pregões ocorridos + `feriados.yaml`).
- **Futuros fora do MVP**: curva histórica pelo Tesouro Direto, câmbio pela PTAX, ETTJ ANBIMA coletada daqui em diante.
- **Cópias datadas das fontes que se sobrescrevem** (CVM, IBGE, B3 JSON): custo pequeno de disco que dá vintages exatos para o Paper trading.

### Riscos Conhecidos

| Risco | Mitigação |
|---|---|
| Endpoints da B3 não documentados mudam | Check de schema na normalização; falha vira `Problema` crítico só para a tabela afetada; brutos antigos preservados |
| ENET da CVM reseta conexões; volume grande de versões | Retry com backoff, 0,5 req/s, retomada pelo manifesto, prioridade para empresas do Universo |
| Formato antigo da CVM (ValorContaN ↔ período) incerto | Teste com fixture real antes de generalizar; comparar a última versão do XML com o CSV oficial (devem bater) |
| Proventos de deslistados ausentes na B3 | Medido no relatório; avaliar extrair do IPE (avisos aos acionistas) num PRD futuro |
| Códigos CODBDI/ETF incertos | Confirmar no layout e numa fixture com lista conhecida de ETFs |
| Cálculo de IV de americanas lento | Só onde há dividendo; multiprocessamento por pregão; materializado uma vez |
| polars 2.0 recém-lançado | Verificar API via Context7; fixar versão no lock |

### Conformidade com Padrões

- `CLAUDE.md`: ponto-no-tempo (`BaseEm` + teste de propriedade); termos canônicos (Pregão, Data de publicação, Base apta, Universo, Evento).
- ADR 0001 (oráculo via disco): `BaseEm` é a fonte do Snapshot no PRD 4.
- ADR 0002 (splits): o teste anti-lookahead amostra datas de todos os Splits.
- ADR 0005: Notícias fora desta base.
- ADR 0006: versões originais da CVM via LINK_DOC; IBGE com `revisado`/`aproximado`.
- ADR 0007 (novo): `BaseEm` como porta única de leitura.

### Arquivos relevantes e dependentes

- **Criar**: `pyproject.toml`, `.gitignore` (data/), `config/dados.yaml`, `config/feriados.yaml`, `src/mercado/{config.py,cli.py}`, `src/mercado/regras/*`, `src/mercado/raw/*`, `src/mercado/fontes/*`, `src/mercado/tabelas/*`, `src/mercado/derivados/*`, `src/mercado/pit/base_em.py`, `src/mercado/qualidade/*`, `tests/{fixtures,unit,integracao,rede}/…`.
- **Dependentes (PRDs futuros)**: backtest (PRD 3) e Snapshot (PRD 4) consomem `BaseEm`; modo ao vivo (PRD 6) agenda `mercado dados atualizar`.
- **Referência**: `docs/fontes-de-dados.md`, `tasks/prd-dados-b3/prd.md`.
