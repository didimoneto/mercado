"""Os títulos de seção (`## `) do Snapshot que são contrato entre os renderizadores (`snapshot.resumo`,
`snapshot.detalhes`) e os locais das datas conhecidas em D (`snapshot.conhecidas`, para o scanner de vazamento).

Cada constante é o **começo** do título: o renderizador pode completar (`f"{PROVENTOS} (últimos 12 meses...)"`) e o
scanner compara pelo prefixo (`vazamento.Local.secao`). Por isso nenhuma constante pode ser começo de outra (um
`## Eventos` no resumo liberaria também a seção `## Eventos (IPE)`; o teste `test_snapshot_secoes` confere).
Compartilha só o layout, nunca os dados: a consulta das datas conhecidas continua independente do que o gerador leu.
"""

from __future__ import annotations

AGENDA = "## Agenda"
"""`resumo.md`: Eventos recentes, proventos anunciados e próximos vencimentos de opções."""
EVENTOS_IPE = "## Eventos (IPE)"
"""`eventos.md`: os Eventos (IPE) da janela."""
PROVENTOS = "## Proventos"
"""`eventos.md` e `ativos/<TICKER>.md`: proventos recentes e anunciados."""
VENCIMENTOS_OPCOES = "## Vencimentos de opções"
"""`eventos.md`: os próximos vencimentos das séries negociadas."""
POSICOES = "## Posições"
"""`carteira.md`: cada posição aberta em detalhe."""
OPCOES = "## Opções"
"""`resumo.md`: IV ATM e próximo vencimento de cada objeto de opções."""
DIVIDENDOS_OPCOES = "## Dividendos, JCP e rendimentos até os vencimentos"
"""`opcoes/<OBJETO>.md`: os proventos em dinheiro anunciados com data-ex até o último vencimento mostrado."""
