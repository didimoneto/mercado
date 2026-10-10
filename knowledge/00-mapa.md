---
tipo: moc
area: geral
tags: [mapa]
confianca: alta
status: aprovada
lote: estrutura-000
---
# Mapa do Vault

> [!warning] Aviso
> Este Vault é material educacional de uso pessoal. **Não é recomendação de investimento.** Nenhuma nota
> aqui indica comprar ou vender qualquer ativo, e nada neste projeto envia ordens reais.

Base de conhecimento do agente analista sobre o mercado brasileiro: notas curtas, em português, escritas a
partir de fontes abertas (B3, CVM, BCB, Receita Federal, Tesouro, IBGE, Wikipedia, artigos acadêmicos
abertos), verificadas contra as fontes citadas e aprovadas pelo usuário.

## Áreas

- [[mapa-fundamentalista|Análise fundamentalista]] — Demonstrações financeiras, indicadores, valuation e qualidade de lucros.
- [[mapa-tecnica|Análise técnica]] — Tendência, suportes e resistências, médias, volume, indicadores e padrões de preço.
- [[mapa-macro|Macroeconomia]] — Juros, inflação, câmbio, política monetária e fiscal, atividade e ciclos.
- [[mapa-micro|Microeconomia]] — Oferta e demanda, estrutura de mercado, formação de preço e incentivos.
- [[mapa-derivativos|Derivativos (opções, gregas, volatilidade)]] — Opções, futuros e termo; precificação, gregas e volatilidade.
- [[mapa-estrategias-opcoes|Estratégias com opções]] — Travas, financiamentos, proteções, spreads e montagens com opções.
- [[mapa-risco|Gestão de risco e dimensionamento]] — Tamanho de posição, stops, drawdown, correlação e diversificação.
- [[mapa-b3-regras|Regras e funcionamento da B3]] — Pregão, leilões, liquidação, custódia, proventos e ajuste de opções.
- [[mapa-tributacao|Tributação de renda variável]] — Imposto de renda sobre ações, opções, fundos e day trade; isenções e compensação de prejuízos.
- [[mapa-setores|Setores da B3]] — Como cada setor ganha dinheiro, o que o move e os indicadores que importam.
- [[mapa-comportamental|Finanças comportamentais]] — Vieses, heurísticas e erros recorrentes de decisão.
- [[mapa-academico|Evidência acadêmica e fatores]] — Fatores de risco, anomalias e o que os estudos com dados do Brasil mostram.

## Casos e fontes

- [[mapa-casos|Casos históricos]] — fatos datados; o analista só os vê depois da data de conhecimento.
- [[mapa-fontes|Fontes]] — as fontes abertas citadas pelas notas.

## Como o Vault é organizado

- Uma nota = um conceito. Nomes em kebab-case, únicos e estáveis; ligações por wikilinks.
- Notas de conceito, regra e setor são atemporais: sem anos de eventos nem códigos de negociação.
  Exemplos históricos ficam nos Casos. A verificação de integridade (`mercado vault integridade`) confere
  isso; as exceções aceitas ficam em `_config/permitidos.yaml`.
- Notas de regra trazem a vigência (início e fim) de cada versão da regra.
- As Lições do revisor ficam na pasta `licoes/` e o Diário do Paper trading na pasta `diario/`; o formato
  de cada uma está no `README.md` da pasta.
- Lotes de curadoria em revisão ficam em `_lotes/`; os modelos de nota, em `_modelos/`.
- `lote: estrutura-000` é o Lote de bootstrap reservado: marca os mapas estruturais (este mapa e os
  `mapa-*`), criados junto com o Vault e não por um Lote de curadoria. Nenhum Lote real usa esse nome.
