# Custos e tributação B3 (PF) — pesquisa de 2026-10-09

[V] = fonte oficial (B3, Receita, Planalto) · [?] = secundária/inferência. Insumo para `config/regras/custos.yaml` e `tributacao.yaml`.

## Emolumentos (% sobre o financeiro, comprador e vendedor; tributos incluídos; faixa de ADTV mais baixa)

| Vigência | À vista comum | À vista day trade | Leilão (abertura/fechamento, não DT) | Opção (prêmio) | Opção DT | Exercício |
|---|---|---|---|---|---|---|
| 2012-01-01 a 2013-03-31 | 0,0345% [?] | 0,025% [?] | igual à comum | 0,134% [?] | 0,045% [?] | tabela à vista sobre strike × qtd |
| 2013-04-01 a 2021-02-01 | 0,0325% [?] | 0,025% [?] | 0,0345% a partir de 2013-12-02 [?] | 0,134% [?] | 0,045% [?] | idem |
| 2021-02-02 a 2025-07-31 | 0,0300% [?] | 0,0230% [?] | 0,0320% [?] | 0,134% [?] | 0,045% [?] | idem |
| 2025-08-01 → | 0,0300% [V] | 0,0230% [V] | 0,0320% [V] | 0,134% [V] | 0,045% [V] | idem [V] |

- [V] Desde 01/08/2025, a faixa é definida pelo volume médio diário (ADTV) do CPF no mês anterior (CE 026/2025-VPC). O OC 120/2025 (2026) não mudou os emolumentos de negociação.
- Fontes: b3.com.br (tarifas de ações à vista, Tarifacao_Equities_V3_PT.pdf); InfoMoney 05/03/2013 e "guidance 2021".

## IR (Lei 11.033/2004; IN RFB 1.585/2015) [V]
- 15% em operações comuns (à vista, opções, ETF de ações). 20% em day trade.
- Isenção de vendas ≤ R$ 20 mil/mês: **só ações à vista**. Não vale para ETF, opções, day trade nem ações vendidas por exercício (art. 59 §2º). O ouro tem isenção própria.
- IRRF de 0,005%: no à vista, sobre a venda; em opções, sobre a soma positiva dos prêmios do dia; não incide no exercício; dispensado se o total do mês for ≤ R$ 1. IRRF de 1% sobre o resultado positivo do day trade.
- Exercício: o prêmio compõe o custo ou o preço (art. 60). Opção que vira pó gera ganho do lançador e perda do titular no vencimento.
- Compensação: operações comuns compensam entre si, sem prazo (à vista, opções, ETF etc.); day trade só com day trade; FII só com FII.
- MP 1.303/2025: vigência encerrada, sem efeito.

## JCP [V]
- IRRF de 15% até 31/12/2025; **17,5% desde 01/01/2026** (LC 224/2025).

## Opções: vencimento e exercício [V]
- Desde 05/2021: vencimento na **3ª sexta-feira**; exercício automático após o pregão do vencimento se a opção estiver ≥ R$ 0,01 dentro do dinheiro pelo fechamento do objeto.
- Antes: vencimento na 3ª segunda-feira, último pregão no dia anterior, exercício manual. Modelagem adotada: exercer se estiver dentro do dinheiro [?].
- A data de vencimento de cada série vem do DATVEN do COTAHIST.
- Conferido no COTAHIST da base (2026-10-11, `mercado.regras.opcoes`): o "último pregão no dia anterior" vale só de abr/2013 a abr/2021; até mar/2013 havia negócios no próprio vencimento. 3ª segunda sem pregão → pregão seguinte; 3ª sexta sem pregão → pregão anterior; carnaval na 3ª segunda foi caso a caso (2010-02-08, 2012-02-13, 2015-02-09, 2021-02-22).

## Lotes e tick
- Ações: lote padrão 100, fracionário 1–99 (sufixo F) [V parcial]. Opção = 100 ações [?]. Tick R$ 0,01 [?]. ETFs e BDRs podem ter lote próprio: ler do cadastro de instrumentos.
