---
tipo: relatorio-qualidade
carga_id: 20261010T220000Z
apta: false
ultimo_pregao: 2026-10-08
gerado_em: 2026-10-10T22:05:00+00:00
criticos: 1
alertas: 2
informativos: 1
---

# Qualidade da base — carga 20261010T220000Z

## Resumo

- Base apta: **não** (1 problema crítico)
- Último pregão: 2026-10-08
- Gerado em: 2026-10-10T22:05:00+00:00
- Problemas: críticos 1 · alertas 2 · informativos 1
- Conferência com o Yahoo: **reprovada**: 3 de 4 pontos (75,0%) com divergência até 0,5% (mínimo 98%)
- Tamanho da base: 633,8 MB
- Tempo da qualidade: 24,20 s

## Problemas críticos (1)

- `pregoes_faltantes` em `cotahist/pregoes`: dias de semana sem pregão (1) — `2025-07-15`

## Alertas (2)

- `precos_inconsistentes` em `cotahist/precos`: fechamento zero (308) — `2026-09-23 X|Y: 0`
- `tabela_vazia` em `-/indices`: tabela sem nenhuma linha

## Informativos (1)

- `versoes_cvm` em `cvm_demonstracoes/demonstracoes`: 1 reapresentado (1)

## Cobertura por fonte e ano

Linhas liberadas até o último pregão, pelo ano da partição.

| Tabela | Fonte | 2025 | 2026 | Total |
| --- | --- | --- | --- | --- |
| pregoes | cotahist | 250 | 193 | 443 |
| precos | cotahist | – | 1.500 | 1.500 |

## Pregões por ano

| Ano | Pregões | Primeiro | Último | Ano completo |
| --- | --- | --- | --- | --- |
| 2025 | 250 | 2025-01-02 | 2025-12-30 | sim |
| 2026 | 193 | 2026-01-02 | 2026-10-08 | não |

## Dados revisados e aproximados

| Tabela | Linhas | Original | Revisado | Aproximado |
| --- | --- | --- | --- | --- |
| pregoes | 443 | 443 | 0 | 0 |
| macro | 10 | 6 | 3 | 1 |

## Conferência com o Yahoo

Resultado: **reprovada**: 3 de 4 pontos (75,0%) com divergência até 0,5% (mínimo 98%).

- Tickers (3): PETR4, VALE3, XPTO3
- Sem pregões em comum com o Yahoo: XPTO3

Maiores divergências (4):

| Ticker | t1 | t2 | Razão base | Razão Yahoo | Divergência |
| --- | --- | --- | --- | --- | --- |
| PETR4 | 2025-03-03 | 2025-06-02 | 1,020000 | 1,000000 | 2,00% |
| VALE3 | 2024-01-02 | 2025-03-03 | 0,800000 | 0,800000 | 0,10% |
| PETR4 | 2025-06-02 | 2026-10-08 | 0,900000 | 0,900000 | 0,00% |
| VALE3 | 2025-03-03 | 2026-10-08 | 1,100000 | 1,100000 | 0,00% |

## Downloads e brutos usados

| Fonte | Brutos | Tamanho | Falhas pendentes | Ausentes do disco | sha256 do conjunto |
| --- | --- | --- | --- | --- | --- |
| bcb | 1 | 2,0 KB | 0 | 0 | `6a711ca66b90c224` |
| cotahist | 2 | 633,7 MB | 1 | 1 | `bd15c3000909cded` |

sha256 de todos os brutos usados: `8a1c163eb6461e58a7a15c562f08c9c348794d2db2b02c3a8b0539deebd26c09`. Lista completa (fonte, caminho, sha256, bytes, data do download, carga): [20261010T220000Z-brutos.csv](20261010T220000Z-brutos.csv).

## Tamanho da base

| Parte | Tamanho |
| --- | --- |
| parquet/pregoes | 83,7 KB |
| raw | 633,7 MB |
| total | 633,8 MB |

## Tempos

| Etapa | Tempo |
| --- | --- |
| levantamentos | 0,50 s |
| conferencia_yahoo | 17,06 s |
| check pregoes_faltantes | 0,02 s |
| total | 24,20 s |
