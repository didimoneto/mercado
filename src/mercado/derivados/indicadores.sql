-- Indicadores fundamentalistas em D (techspec, "Integridade da Avaliação"; RF-13; usado por BaseEm.indicadores).
--
-- As relações são as de BaseEm(D): `demonstracoes`, `capital` e `empresas` já trazem só o liberado até D e,
-- de cada documento, a versão vigente; `precos` e `proventos` só o liberado até D. As escolhas de mercado
-- (contas, padrões de descrição, alíquota, janela do DY, classes do FCA) chegam como parâmetros de
-- `mercado.regras.fundamentos.parametros_indicadores` (ver o docstring de lá para as regras).
--
-- Parâmetros: $d, $tickers (lista ou NULL), $tpmerc_lote, $tipos_em_dinheiro e os de `parametros_indicadores`.
--
-- Escala -> multiplicador: `$multiplicadores[list_position($escalas, escala)]` (de `MULTIPLICADOR_ESCALA`; escala
-- desconhecida = nulo). Nas contas não acontece (`fontes.cvm_demonstracoes.ler_contas` recusa escala desconhecida).
-- No capital, nula quer dizer que o próprio documento não deu a escala: vale a do capital da companhia liberado
-- mais recentemente com escala (`escalas_herdadas`; só o que BaseEm(D) vê, então nunca algo liberado depois de D),
-- e as datas desse documento entram nas do indicador, que fica 'aproximado' (herdar é uma inferência). Sem
-- nenhuma, as quantidades ficam nulas.
-- Qualidade -> código: `list_position($qualidades, qualidade)` (1 = original ... 3 = aproximado; o pior é o maior).
WITH
-- Contas do período do próprio documento, em reais.
contas AS (
    SELECT cnpj, tipo, dt_refer, demonstracao, consolidado, cd_conta, periodo, ds_conta, dt_ini_exerc,
        CAST(vl_conta AS DOUBLE) * $multiplicadores[list_position($escalas, escala)] AS valor,
        publicado_em, liberado_em, list_position($qualidades, CAST(qualidade AS VARCHAR)) AS codigo_qualidade
    FROM demonstracoes
    WHERE dt_fim_exerc = dt_refer
),
-- Um documento por (companhia, data de referência) — a DFP se houver as duas — e, dele, o consolidado se existir.
documentos AS (
    SELECT cnpj, tipo, dt_refer, bool_or(consolidado) AS consolidado,
        max(publicado_em) AS publicado_em, max(liberado_em) AS liberado_em,
        max(codigo_qualidade) AS pior_qualidade
    FROM contas
    GROUP BY cnpj, tipo, dt_refer
    QUALIFY row_number() OVER (PARTITION BY cnpj, dt_refer ORDER BY tipo = 'DFP' DESC, tipo) = 1
),
c AS (
    SELECT contas.* FROM contas JOIN documentos USING (cnpj, tipo, dt_refer, consolidado)
),
-- Documentos no plano das companhias comerciais/industriais (o EBIT tem a descrição padrão).
industriais AS (
    SELECT DISTINCT cnpj, dt_refer FROM c
    WHERE demonstracao = 'DRE' AND cd_conta = $conta_ebit AND ds_conta ILIKE $padrao_ebit
),
-- Lucro do período: a conta de 2º nível da DRE com a descrição de lucro do período (o código muda com o
-- plano: 3.11 nas companhias, 3.09 no Itaú), a de maior código; dela, a parte da controladora se houver.
contas_lucro AS (
    SELECT cnpj, dt_refer, cd_conta, valor FROM c
    WHERE demonstracao = 'DRE' AND periodo = 'acumulado' AND regexp_full_match(cd_conta, $conta_lucro_nivel)
      AND ds_conta ILIKE $padrao_lucro AND NOT ds_conta ILIKE $padrao_lucro_antes
    QUALIFY row_number() OVER (PARTITION BY cnpj, dt_refer ORDER BY cd_conta DESC) = 1
),
lucros AS (
    SELECT l.cnpj, l.dt_refer, coalesce(max(f.valor), max(l.valor)) AS lucro
    FROM contas_lucro l
    LEFT JOIN c f ON f.cnpj = l.cnpj AND f.dt_refer = l.dt_refer AND f.demonstracao = 'DRE'
        AND f.periodo = 'acumulado' AND starts_with(f.cd_conta, l.cd_conta || '.')
        AND length(f.cd_conta) = length(l.cd_conta) + 3 AND f.ds_conta ILIKE $padrao_controladora
    GROUP BY l.cnpj, l.dt_refer
),
-- Fluxos acumulados do exercício até a data de referência de cada documento.
acumulados AS (
    SELECT c.cnpj, c.dt_refer,
        min(c.dt_ini_exerc) FILTER (WHERE c.demonstracao = 'DRE') AS inicio,
        max(lu.lucro) AS lucro,
        max(c.valor) FILTER (WHERE i.cnpj IS NOT NULL AND c.demonstracao = 'DRE' AND c.cd_conta = $conta_receita) AS receita,
        max(c.valor) FILTER (WHERE i.cnpj IS NOT NULL AND c.demonstracao = 'DRE' AND c.cd_conta = $conta_resultado_bruto) AS bruto,
        max(c.valor) FILTER (WHERE i.cnpj IS NOT NULL AND c.demonstracao = 'DRE' AND c.cd_conta = $conta_ebit) AS ebit,
        abs(max(c.valor) FILTER (WHERE i.cnpj IS NOT NULL AND c.demonstracao = 'DVA' AND c.cd_conta = $conta_depreciacao)) AS depreciacao
    FROM c
    LEFT JOIN industriais i ON i.cnpj = c.cnpj AND i.dt_refer = c.dt_refer
    LEFT JOIN lucros lu ON lu.cnpj = c.cnpj AND lu.dt_refer = c.dt_refer
    WHERE c.periodo = 'acumulado' AND c.demonstracao IN ('DRE', 'DVA')
    GROUP BY c.cnpj, c.dt_refer
),
-- Cada trimestre isolado: o 1º do exercício é o próprio acumulado; os demais, acumulado − acumulado do trimestre
-- anterior do mesmo exercício (o 4º é DFP − 9 meses do ITR). Sem o anterior, nulo.
trimestres AS (
    SELECT a.cnpj, a.dt_refer,
        CASE WHEN primeiro THEN a.lucro ELSE a.lucro - p.lucro END AS lucro,
        CASE WHEN primeiro THEN a.receita ELSE a.receita - p.receita END AS receita,
        CASE WHEN primeiro THEN a.bruto ELSE a.bruto - p.bruto END AS bruto,
        CASE WHEN primeiro THEN a.ebit ELSE a.ebit - p.ebit END AS ebit,
        CASE WHEN primeiro THEN a.depreciacao ELSE a.depreciacao - p.depreciacao END AS depreciacao
    FROM (
        SELECT *, inicio = last_day(dt_refer - INTERVAL 3 MONTH) + 1 AS primeiro FROM acumulados
    ) a
    LEFT JOIN acumulados p
        ON p.cnpj = a.cnpj AND p.inicio = a.inicio AND p.dt_refer = last_day(a.dt_refer - INTERVAL 3 MONTH)
),
-- O documento liberado mais recente de cada companhia: balanço e fim da janela TTM.
ultimos AS (
    SELECT cnpj, max(dt_refer) AS dt_refer FROM documentos GROUP BY cnpj
),
janela AS (
    SELECT u.cnpj, u.dt_refer AS ultimo, d.dt_refer
    FROM ultimos u
    JOIN documentos d ON d.cnpj = u.cnpj AND d.dt_refer IN (
        u.dt_refer,
        last_day(u.dt_refer - INTERVAL 3 MONTH),
        last_day(u.dt_refer - INTERVAL 6 MONTH),
        last_day(u.dt_refer - INTERVAL 9 MONTH)
    )
),
-- Soma dos 4 trimestres; nula se algum faltar.
ttm AS (
    SELECT j.cnpj,
        CASE WHEN count(t.lucro) = 4 THEN sum(t.lucro) END AS lucro,
        CASE WHEN count(t.receita) = 4 THEN sum(t.receita) END AS receita,
        CASE WHEN count(t.bruto) = 4 THEN sum(t.bruto) END AS bruto,
        CASE WHEN count(t.ebit) = 4 THEN sum(t.ebit) END AS ebit,
        CASE WHEN count(t.depreciacao) = 4 THEN sum(t.depreciacao) END AS depreciacao
    FROM janela j LEFT JOIN trimestres t ON t.cnpj = j.cnpj AND t.dt_refer = j.dt_refer
    GROUP BY j.cnpj
),
-- Datas e qualidade dos documentos usados (janela inteira, que inclui o balanço).
insumos_docs AS (
    SELECT j.cnpj, max(d.publicado_em) AS publicado_em, max(d.liberado_em) AS liberado_em,
        max(d.pior_qualidade) AS pior_qualidade
    FROM janela j JOIN documentos d ON d.cnpj = j.cnpj AND d.dt_refer = j.dt_refer
    GROUP BY j.cnpj
),
-- Patrimônio líquido: a conta de 2º nível do passivo com a descrição padrão (2.03; 2.07 nos bancos).
contas_pl AS (
    SELECT c.cnpj, c.cd_conta, c.valor
    FROM c JOIN ultimos u ON u.cnpj = c.cnpj AND u.dt_refer = c.dt_refer
    WHERE c.demonstracao = 'BPP' AND regexp_full_match(c.cd_conta, '2\.\d\d') AND c.ds_conta ILIKE $padrao_patrimonio
    QUALIFY row_number() OVER (PARTITION BY c.cnpj ORDER BY c.cd_conta) = 1
),
balancos AS (
    SELECT u.cnpj, u.dt_refer,
        max(pl.valor) - coalesce(sum(c.valor) FILTER (
            WHERE c.demonstracao = 'BPP' AND starts_with(c.cd_conta, pl.cd_conta || '.')
                AND length(c.cd_conta) = length(pl.cd_conta) + 3 AND c.ds_conta ILIKE $padrao_nao_controladores
        ), 0) AS patrimonio,
        sum(c.valor) FILTER (WHERE i.cnpj IS NOT NULL AND c.demonstracao = 'BPP' AND list_contains($contas_divida, c.cd_conta)) AS divida,
        sum(c.valor) FILTER (WHERE i.cnpj IS NOT NULL AND c.demonstracao = 'BPA' AND list_contains($contas_caixa, c.cd_conta)) AS caixa
    FROM ultimos u
    JOIN c ON c.cnpj = u.cnpj AND c.dt_refer = u.dt_refer AND c.periodo = 'saldo'
    LEFT JOIN contas_pl pl ON pl.cnpj = u.cnpj
    LEFT JOIN industriais i ON i.cnpj = u.cnpj AND i.dt_refer = u.dt_refer
    GROUP BY u.cnpj, u.dt_refer
),
-- A última composição do capital liberada de cada companhia.
ultimo_capital AS (
    SELECT * FROM capital
    QUALIFY row_number() OVER (PARTITION BY cnpj ORDER BY dt_refer DESC, tipo = 'DFP' DESC, tipo) = 1
),
-- A escala do capital liberado mais recentemente com escala conhecida (para quando a da última composição é nula).
escalas_herdadas AS (
    SELECT cnpj, escala_qtd, liberado_em, publicado_em FROM capital
    WHERE escala_qtd IS NOT NULL
    QUALIFY row_number() OVER (
        PARTITION BY cnpj ORDER BY liberado_em DESC, publicado_em DESC, dt_refer DESC, versao DESC, tipo
    ) = 1
),
-- A escala de cada companhia: a do próprio documento ou, se nula, a herdada (h só casa nesse caso). Herdar é uma
-- inferência (a companhia pode mudar de unidade entre documentos): a qualidade vai a 'aproximado' (a pior, então a
-- do documento que deu a escala não muda nada), e as datas dele entram no indicador (greatest ignora nulos).
capital_escalado AS (
    SELECT u.cnpj, u.qtd_on, u.tesouraria_on, u.qtd_pn, u.tesouraria_pn,
        coalesce(u.escala_qtd, h.escala_qtd) AS escala,
        greatest(u.liberado_em, h.liberado_em) AS liberado_em,
        greatest(u.publicado_em, h.publicado_em) AS publicado_em,
        greatest(
            list_position($qualidades, CAST(u.qualidade AS VARCHAR)),
            CASE WHEN h.cnpj IS NOT NULL THEN list_position($qualidades, 'aproximado') END
        ) AS codigo_qualidade
    FROM ultimo_capital u
    LEFT JOIN escalas_herdadas h ON h.cnpj = u.cnpj AND u.escala_qtd IS NULL
),
-- Ações em circulação por classe (nulas se a escala é desconhecida).
acoes AS (
    SELECT cnpj,
        (qtd_on - tesouraria_on) * $multiplicadores[list_position($escalas, escala)] AS on_circulacao,
        (qtd_pn - tesouraria_pn) * $multiplicadores[list_position($escalas, escala)] AS pn_circulacao,
        liberado_em, publicado_em, codigo_qualidade
    FROM capital_escalado
),
-- Ações e units negociadas segundo o FCA vigente (com fim de negociação até D ficam de fora). Todas entram no
-- valor de mercado; o filtro $tickers vale só para as linhas devolvidas.
tickers AS (
    SELECT cnpj, ticker, liberado_em, publicado_em,
        list_position($qualidades, CAST(qualidade AS VARCHAR)) AS codigo_qualidade,
        CASE
            WHEN list_contains($sufixos_on, regexp_extract(ticker, '^[A-Z0-9]{4}(\d+)$', 1)) THEN 'ON'
            WHEN list_contains($sufixos_pn, regexp_extract(ticker, '^[A-Z0-9]{4}(\d+)$', 1)) THEN 'PN'
        END AS classe
    FROM empresas
    WHERE list_contains($vms_acoes, valor_mobiliario) AND (fim IS NULL OR fim >= $d::DATE)
    -- um ticker numa companhia só: a do FCA liberado mais recente (código reaproveitado depois de uma fusão)
    QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY liberado_em DESC, id_documento DESC, cnpj) = 1
),
-- Último fechamento do lote padrão de cada ticker até D.
cotacoes AS (
    SELECT ticker, max(data) AS data_preco, arg_max(fechamento, data) AS fechamento, arg_max(isin, data) AS isin,
        arg_max(quantidade, data) AS quantidade
    FROM precos
    WHERE tpmerc = $tpmerc_lote AND ticker IN (SELECT ticker FROM tickers)
    GROUP BY ticker
),
-- O preço de cada classe da companhia: o ticker com o fechamento mais recente e, no empate, o mais negociado.
-- A classe vem do sufixo do ticker (convenção da B3), não do Valor_Mobiliario do FCA, que tem erros (a Magalu
-- registra MGLU3 como preferencial).
classes AS (
    SELECT t.cnpj, t.classe, q.fechamento
    FROM tickers t JOIN cotacoes q USING (ticker)
    WHERE t.classe IS NOT NULL
    QUALIFY row_number() OVER (
        PARTITION BY t.cnpj, t.classe ORDER BY q.data_preco DESC, q.quantidade DESC, t.ticker
    ) = 1
),
valor_mercado AS (
    SELECT a.cnpj,
        CASE
            WHEN a.on_circulacao IS NULL OR a.pn_circulacao IS NULL THEN NULL
            WHEN a.on_circulacao > 0 AND won.fechamento IS NULL THEN NULL
            WHEN a.pn_circulacao > 0 AND wpn.fechamento IS NULL THEN NULL
            ELSE a.on_circulacao * coalesce(CAST(won.fechamento AS DOUBLE), 0)
                + a.pn_circulacao * coalesce(CAST(wpn.fechamento AS DOUBLE), 0)
        END AS valor
    FROM acoes a
    LEFT JOIN classes won ON won.cnpj = a.cnpj AND won.classe = 'ON'
    LEFT JOIN classes wpn ON wpn.cnpj = a.cnpj AND wpn.classe = 'PN'
),
-- Proventos em dinheiro por ação dos últimos 12 meses (data-ex em (D − janela, D]), pelo ISIN.
dividendos AS (
    SELECT isin, sum(CAST(valor AS DOUBLE)) AS por_acao
    FROM proventos
    WHERE list_contains($tipos_em_dinheiro::VARCHAR[], tipo) AND data_ex IS NOT NULL
      AND data_ex > $d::DATE - $janela_dy_dias::INTEGER AND data_ex <= $d::DATE
      AND isin IN (SELECT isin FROM cotacoes)
    GROUP BY isin
),
base AS (
    SELECT t.ticker, t.cnpj, q.data_preco, q.fechamento AS preco, b.dt_refer,
        vm.valor AS valor_mercado,
        tt.receita AS receita_ttm,
        tt.ebit + tt.depreciacao AS ebitda_ttm,
        tt.lucro AS lucro_ttm,
        tt.bruto AS bruto_ttm,
        tt.ebit AS ebit_ttm,
        b.patrimonio AS patrimonio_liquido,
        b.divida - b.caixa AS divida_liquida,
        coalesce(dv.por_acao, CASE WHEN q.isin IS NOT NULL THEN 0 END) AS dividendos_12m,
        greatest(t.publicado_em, q.data_preco, ac.publicado_em, ins.publicado_em) AS publicado_em,
        greatest(t.liberado_em, q.data_preco, ac.liberado_em, ins.liberado_em) AS liberado_em,
        $qualidades[greatest(t.codigo_qualidade, ac.codigo_qualidade, ins.pior_qualidade)] AS qualidade
    FROM tickers t
    JOIN cotacoes q USING (ticker)
    LEFT JOIN valor_mercado vm ON vm.cnpj = t.cnpj
    LEFT JOIN ttm tt ON tt.cnpj = t.cnpj
    LEFT JOIN balancos b ON b.cnpj = t.cnpj
    LEFT JOIN acoes ac ON ac.cnpj = t.cnpj
    LEFT JOIN insumos_docs ins ON ins.cnpj = t.cnpj
    LEFT JOIN dividendos dv ON dv.isin = q.isin
    WHERE $tickers::VARCHAR[] IS NULL OR list_contains($tickers::VARCHAR[], t.ticker)
)
SELECT
    ticker, cnpj, data_preco, preco, dt_refer, valor_mercado, receita_ttm, ebitda_ttm, lucro_ttm,
    patrimonio_liquido, divida_liquida,
    valor_mercado / nullif(lucro_ttm, 0) AS p_l,
    valor_mercado / nullif(patrimonio_liquido, 0) AS p_vp,
    (valor_mercado + divida_liquida) / nullif(ebitda_ttm, 0) AS ev_ebitda,
    lucro_ttm / nullif(patrimonio_liquido, 0) AS roe,
    ebit_ttm * (1 - $aliquota_ir_csll) / nullif(patrimonio_liquido + divida_liquida, 0) AS roic,
    bruto_ttm / nullif(receita_ttm, 0) AS margem_bruta,
    lucro_ttm / nullif(receita_ttm, 0) AS margem_liquida,
    divida_liquida / nullif(ebitda_ttm, 0) AS divida_liquida_ebitda,
    dividendos_12m / nullif(CAST(preco AS DOUBLE), 0) AS dy_12m,
    publicado_em, liberado_em, qualidade
FROM base
ORDER BY ticker
