# Base sintética (PRD `analista`)

Gerador: `__init__.py` (`from fixtures import base_sintetica as s`). Amplia o mercado de brinquedo do PRD `backtest`
(`tests/fixtures/mercado_brinquedo/`, que não muda) para o Snapshot:

| O quê | Como |
|---|---|
| Pregões | `s.PREGOES_2011` (250 dias de semana de 2011 menos `FERIADOS_2011`) + os 60 do brinquedo |
| Preços 2011 | fórmula do brinquedo com i < 0 (−250 a −1) + oscilação `amplitude·sin(2πi/17)` (zera em i = 0); volume com ±30% |
| IBOV 2011 | 57.000 + 50·i + 900·sin(2πi/23) |
| Macro | CDI 2011 (0,0405% ao dia), PTAX diária, Selic meta (Copom 2011–mar/2012), IPCA mensal (liberado no dia 10 do mês seguinte), PIB trimestral, desemprego |
| Focus | toda sexta: IPCA, Selic, PIB e câmbio para 2012 e 2013 (liberado no pregão seguinte) |
| Curva | toda quarta: Tesouro Prefixado 2014 e 2017, Tesouro IPCA+ 2035 |
| Fundamentos | FCA de BBDC4 (setor); ITR/DFP de 3T10 a 4T11 de PETR4 e VALE3 (`DOCUMENTOS`, R$ mil) e capital (só a classe negociada) |
| Eventos (IPE) | 8 entregas de PETR4/VALE3 em 2011–2012 (`EVENTOS`), liberadas no pregão seguinte |

## Casos a mais (`s.acrescentar(quadros, tabela, linhas)`)

Cópia das tabelas com linhas a mais no fim de uma tabela (colunas do schema canônico; as que faltam ficam nulas). Para
Eventos, `s.evento(protocolo, ticker, entrega, liberado, categoria, tipo, assunto, referencia)` monta a linha:
`s.gravar(dir, s.acrescentar(s.quadros(), "eventos", [s.evento(...)]))`.

## Cadeia de opções ampla (`s.com_cadeia_ampla(quadros)`)

Cópia com as séries de `s.CADEIA_AMPLA` sobre PETR4 (abril, maio, junho e setembro de 2012 e uma semanal em
2012-04-09), prêmios de Black-Scholes num sorriso com skew de put (`_vol_sintetica`) e as gregas pelo cálculo do PRD #1
(`b._opcoes_gregas`). Casos para o filtro da cadeia em `s.D_CADEIA` (2012-03-01, PETR4 a 22,05): strikes fora de
80–120%, série sem negócio nos últimos 5 pregões, série lançada depois de D, semanal, 3º vencimento mensal (maio) e 2º
trimestral (setembro). A cadeia filtrada esperada está no docstring de `CADEIA_AMPLA`. Opcional: a base canônica não
muda. `s.linha_opcao(...)` monta uma linha de `opcoes` sobre PETR4 para casos a mais.

## Canários (`s.com_canarios(quadros, depois_de=D)`)

Tudo o que só é liberado depois de D ganha marcadores (`s.CANARIOS`): `CNRY3` (preços depois de D, Universo do mês
seguinte, provento), 987654,32 (preços, índices, opções, macro, Focus e demonstrações liberados depois de D; IV das
gregas), "CANARIO" (Evento entregue em D e liberado no pregão seguinte, FCA novo de PETR4), 15/07/2031 (data de
referência do Evento, pagamento do provento, vencimento da série `CNRYA99`) e `CNRYD22` (série de PETR4 lançada
depois de D, strike 22, vencimento de abril, 500 negócios por pregão e gregas calculadas com vol canário: passaria em
todos os filtros da cadeia de opções se a leitura vazasse). Inclui os casos em que a data do dado é
até D mas a liberação é depois (provento de PETR4 aprovado em D com data-com até D; Evento entregue em D; reapresentação
versão 2 de todo ITR/DFP já liberado). Nada liberado até D muda: o Snapshot de D sobre a base com canários é byte a
byte igual ao da base limpa (`tests/integracao/snapshot/test_snapshot_canarios.py`).
