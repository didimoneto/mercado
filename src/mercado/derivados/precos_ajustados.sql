-- Preço ajustado por proventos em D (techspec, "Integridade da Avaliação"; usado por BaseEm.precos).
--
-- `precos` e `proventos` são as relações de BaseEm(D): já chegam só com o que foi liberado até D, então
-- um evento ainda não liberado em D nunca altera a série. Aqui se escolhem os eventos com data-ex até D,
-- agrupados por (ISIN, data-ex), e o fechamento de referência. A fórmula do fator vem pronta de
-- `mercado.regras.ajuste` (marcador fator_data_ex entre chaves, preenchido por `mercado.derivados.sql_precos_ajustados`)
-- e as listas de tipos, também de `mercado.regras.ajuste`, chegam como parâmetros.
--
-- Parâmetros: $d (Data de decisão), $tpmerc_lote (mercado do lote padrão, de onde vem o fechamento da
-- data-com), $tickers (lista ou NULL para todos), $desde (data ou NULL), $tipos_em_dinheiro e
-- $tipos_de_razao (listas de `tipo`).
WITH pedidos AS (
    SELECT * FROM precos
    WHERE ($tickers::VARCHAR[] IS NULL OR list_contains($tickers::VARCHAR[], ticker))
      AND ($desde::DATE IS NULL OR data >= $desde::DATE)
),
eventos AS (
    SELECT isin, tipo, data_com, data_ex, valor, fator
    FROM proventos
    WHERE data_ex IS NOT NULL AND data_ex <= $d::DATE AND isin IN (SELECT DISTINCT isin FROM pedidos)
),
-- O fechamento de referência vem de `precos` inteiro (a data-com pode ser anterior a $desde).
-- Um fechamento por (ISIN, pregão): numa troca de código, dois tickers do mesmo ISIN podem negociar no
-- mesmo pregão; vale o de maior quantidade (empate: o menor ticker), para o ASOF JOIN ser determinístico.
lote AS (
    SELECT isin, data, fechamento FROM precos
    WHERE tpmerc = $tpmerc_lote AND isin IN (SELECT DISTINCT isin FROM eventos)
    QUALIFY row_number() OVER (PARTITION BY isin, data ORDER BY quantidade DESC, ticker) = 1
),
-- Fechamento bruto do lote padrão do ISIN no último pregão até a data-com (o último com direito).
com_referencia AS (
    SELECT e.*, l.fechamento AS fechamento_data_com
    FROM eventos e ASOF LEFT JOIN lote l ON e.isin = l.isin AND e.data_com >= l.data
),
-- Uma linha por (ISIN, data-ex): soma do dinheiro, produto das razões e o fechamento da data-com.
por_data_ex AS (
    SELECT
        isin,
        data_ex,
        sum(valor) FILTER (WHERE list_contains($tipos_em_dinheiro::VARCHAR[], tipo)) AS valor_dinheiro,
        product(fator) FILTER (WHERE list_contains($tipos_de_razao::VARCHAR[], tipo)) AS razao,
        max(fechamento_data_com) FILTER (WHERE list_contains($tipos_em_dinheiro::VARCHAR[], tipo)) AS fechamento_data_com
    FROM com_referencia
    GROUP BY isin, data_ex
),
fatores AS (
    SELECT isin, data_ex, {fator_data_ex} AS fator
    FROM por_data_ex
),
-- Fator de um preço anterior à data-ex `data_ex`: o produto dos fatores das data-ex a partir dela.
acumulados AS (
    SELECT isin, data_ex,
        product(fator) OVER (PARTITION BY isin ORDER BY data_ex DESC ROWS UNBOUNDED PRECEDING) AS fator_acumulado
    FROM fatores
    WHERE fator IS NOT NULL
),
ajustados AS (
    SELECT p.*, coalesce(a.fator_acumulado, 1.0) AS fator_ajuste
    FROM pedidos p ASOF LEFT JOIN acumulados a ON p.isin = a.isin AND p.data < a.data_ex
)
SELECT * EXCLUDE (fator_ajuste) REPLACE (
    CAST(abertura * fator_ajuste AS DECIMAL(20, 10)) AS abertura,
    CAST(maxima * fator_ajuste AS DECIMAL(20, 10)) AS maxima,
    CAST(minima * fator_ajuste AS DECIMAL(20, 10)) AS minima,
    CAST(medio * fator_ajuste AS DECIMAL(20, 10)) AS medio,
    CAST(fechamento * fator_ajuste AS DECIMAL(20, 10)) AS fechamento,
    CAST(oferta_compra * fator_ajuste AS DECIMAL(20, 10)) AS oferta_compra,
    CAST(oferta_venda * fator_ajuste AS DECIMAL(20, 10)) AS oferta_venda
)
FROM ajustados
ORDER BY data, ticker
