# Fixtures do COTAHIST (Tarefa 2.0 do dados-b3)

Recortes de arquivos reais baixados de `bvmf.bmfbovespa.com.br/InstDados/SerHist/` em 2026-10-09.

- `COTAHIST_A2024.TXT`: cabeçalho e 689 registros 01 do `COTAHIST_A2024.ZIP` — PETR4 e PETR3 em todos os
  251 pregões de 2024, SOMA3 inteira (deslistada em 31/07/2024), PETR4F (fracionário), FNAM11 (FATCOT 1000),
  BOVA11 (ETF), HGLG11 (FII), KNCA11 (FIAGRO no CODBDI 13), AAPL34 (BDR), BRAV3 e opções BRAVA/BRAVAE (raiz
  de 5 letras), PETRC385 (call americana), PETRO360 (put europeia), calls europeias PETRE, SOMAA730 (call sobre
  o deslistado), uma opção de IBOV (CODBDI 74, excluída) e um termo PETR4T (TPMERC 030, excluído).
- `COTAHIST_D08102026.TXT`: cabeçalho e 27 registros 01 do `COTAHIST_D08102026.ZIP` — ações, ETFs, FIIs,
  FIAGRO/FI-Infra no CODBDI 14, BDR, IBOV11, recibo BBDC9, fracionário, lote PETR4Q (TPMERC 021) e opções
  americanas/europeias de PETR, VALE e BRAV.
- `b3_instrumentos_20261008.csv`: colunas `TckrSymb`, `SctyCtgyNm`, `ISIN`, `OptnStyle` e `OptnTp` do
  InstrumentsConsolidated da B3 de 2026-10-08 para os tickers do recorte diário (gabarito de classe e estilo).

Cabeçalho e registros 01 são as linhas originais, byte a byte. Só o TOTREG do trailer (posições 32–42) foi
reescrito para a quantidade do recorte, mantendo a convenção do arquivo de origem: o anual conta cabeçalho e
trailer (689 + 2); o diário conta só os registros 01 (27).
