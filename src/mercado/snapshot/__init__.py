"""Snapshot (PRD `analista`): tudo o que o analista enxerga do mercado numa Data de decisão D.

- `tecnicos`: indicadores técnicos em polars, com janelas terminando em D;
- `conta`: `ContaView`, a visão somente leitura da Conta simulada em D (posições, Teses, gatilhos, P&L, exposição e
  margem pelas Regras de risco, via `backtest.risco.limites_da_conta`);
- `gerar`: `gerar_snapshot`, a pasta de markdown determinística (resumo + detalhes + `manifesto.json`) derivada só de
  `BaseEm(D)` e da `ContaView`, com o orçamento de tamanho; lê por `leitura`, renderiza por `resumo` e `detalhes`
  (formatação de `formato`, células de `celulas`, tabelas compartilhadas de `tabelas`, títulos de seção de
  `secoes`) e grava por `manifesto`;
- `vazamento`: o scanner de vazamento (datas posteriores a D fora dos locais das conhecidas em D, nomes de notas
  ocultas do Vault, canários);
- `conhecidas`: as datas posteriores a D conhecidas em D e os locais de cada uma, por uma consulta independente a
  `BaseEm(D)` (o manifesto não lista datas);
- `isolado`: o Snapshot isolado da CLI (`mercado analista snapshot`), com a Conta nova ou persistida;
- `anonimizar` e `rotulos`: o modo anonimizado (códigos estáveis na Rodada, datas relativas, preços base 100,
  fundamentos em razões e porte; `gerar.gerar_snapshot_anonimizado`) e os rótulos que os renderizadores usam nos
  dois modos; o scanner do anonimizado está em `vazamento`;
- `modo`: o modo como objeto (`Nomeado`/`Anonimizado`, e o Snapshot de D gerado em cada um, com o scanner, o rótulo
  de D e o mapa), para que a Rodada, a Decisão isolada e o Snapshot isolado não perguntem em que modo estão.

Uso pessoal e educacional: as Decisões tomadas a partir do Snapshot são simuladas e não constituem recomendação de
investimento.
"""
