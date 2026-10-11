# Fixtures dos serviços JSON da B3 (Tarefa 4.0 do dados-b3)

Respostas reais de `sistemaswebb3-listados.b3.com.br`, baixadas em 2026-10-10. Os parâmetros vão em base64 no
último segmento da URL (ver `docs/fontes-de-dados.md`).

- `IBOV_2024.json`: `indexStatisticsProxy/IndexCall/GetPortfolioDay` de `{"index":"IBOV","year":"2024"}`, inteiro
  (matriz dia × mês com 251 valores = 251 pregões de 2024).
- `PETR_dinheiro_p1.json`, `PETR_dinheiro_p2.json`: `GetListedCashDividends` de `tradingName` PETROBRAS — recorte
  de 88 dos 343 registros (todos os de 2023, 2024 e 2026, mais um de 2008 e um de 1996, cotado por mil ações),
  divididos em duas páginas. Só o bloco `page` (pageSize, totalRecords, totalPages) foi reescrito para o recorte;
  os registros são os originais, byte a byte, na ordem da B3 (inclui parcelas repetidas idênticas, como o
  dividendo de R$ 0,55015787 com data-com 25/04/2024).
- `PETR_eventos.json`, `MGLU_eventos.json`, `CIEL_eventos.json`: `GetListedSupplementCompany` inteiros (PETR:
  desdobramento 2008, grupamento 2000, bonificação 1994, subscrição 1974 e proventos recentes com data de
  pagamento; MGLU: desdobramento 1:4 de 2020, grupamento 10:1 de 2024, bonificação de 5% de 2025 e subscrição
  de 2024; CIEL: "RESG TOTAL RV" de 2024, que não é bonificação).
- `LLXL_eventos.json`: resposta real **vazia** (0 bytes) do `GetListedSupplementCompany` para LLXL (LLX
  Logística, deslistada em 2014); `LLXL_dinheiro_p1.json`: `GetListedCashDividends` de `LLX LOG` com
  `totalRecords: 0` (lacuna de deslistado, RF-10).
- `empresas_p1.json`: `GetInitialCompanies` recortado a 5 empresas (PETR, MGLU, CIEL, BBDC e o ETP CBTC, tipo 4);
  o bloco `page` foi reescrito.
- `ABEV_dinheiro_p1.json` e `ABEV_dinheiro_S_barra_A_p1.json`: `GetListedCashDividends` da Ambev (review da
  Tarefa 9.0), inteiros. O primeiro com `tradingName` "AMBEV SA" (40 registros, de 2014 a 2026; byte a byte igual ao de "AMBEV S.A."); o segundo
  com "AMBEV S/A", o nome de pregão que a própria lista da B3 informa (`totalRecords: 0`, cópia real de
  `data/raw` de 10/10/2026). `ABEV_eventos.json`: `GetListedSupplementCompany` de ABEV, inteiro.
  `ABEV_empresas_p1.json`: `GetInitialCompanies` recortado à linha real da Ambev (`tradingName` "AMBEV S/A");
  o bloco `page` foi reescrito.
