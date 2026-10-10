# Fixtures das fontes macro (Tarefa 5.0 do dados-b3)

Respostas reais baixadas em 2026-10-10 (detalhes das APIs em `docs/fontes-de-dados.md`, "Macro na prática").

- `sgs_12_2024T1.json`: SGS 12 (CDI diário) de 01/01 a 31/03/2024, inteiro.
- `sgs_11_2024_01.json`, `sgs_1_2024_01.json`: SGS 11 (Selic diária) e 1 (PTAX venda) de janeiro/2024.
- `sgs_433_2023_2024.json`: SGS 433 (IPCA mensal) de 2023 e 2024.
- `sgs_432_2026.json`: SGS 432 (meta Selic) de 01/01 a 31/12/2026, baixado em 10/10/2026: vai até 04/11/2026
  (vigência futura, até a próxima reunião do Copom).
- `focus_anuais_2024_02.json`: Olinda `ExpectativasMercadoAnuais` com IPCA, Selic, PIB Total e Câmbio,
  `baseCalculo` 0, coletas de 05 a 23/02/2024 (Carnaval em 12–13/02) — **recorte**: a consulta também filtrou
  `DataReferencia` 2024 e 2025 e ordenou por data (104 linhas originais, byte a byte).
- `sidra_5932.json`, `sidra_1621.json`, `sidra_4099.json`, `sidra_6381.json`: as consultas inteiras de
  `mercado.fontes.ibge.SERIES_SIDRA` (`p/all`).
- `ibge_calendario.json`: `api/v3/calendario/?qtd=3000` **recortado** aos produtos 9256, 9300, 9171 e 9173 com
  `ano_referencia_inicio` em 2016, 2017, 2023, 2024 e 2026 (inclui os itens `tipo_id` 5 desses anos) mais 3 itens
  de outros produtos; os campos de texto longos `descricao` e `descricao_produto` foram esvaziados e `count`/
  `showingTo` reescritos. Os demais campos são os originais.
- `tesouro_recorte.csv`: `PrecoTaxaTesouroDireto.csv` **recortado** ao cabeçalho e às linhas de Data Base 02 a
  04/01/2024 (todas), 12 linhas de 07–08/10/2026 e 6 de 04/01/2005; linhas originais.
- `anbima_ettj_2026-10-08.csv`: resposta inteira do POST da ETTJ da ANBIMA para Dt_Ref 08/10/2026 (latin-1, CRLF).
