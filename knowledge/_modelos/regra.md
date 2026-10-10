---
tipo: regra
area:  # fundamentalista | tecnica | macro | micro | derivativos | estrategias-opcoes | risco | b3-regras | tributacao | setores | comportamental | academico | geral
tags: []
fontes:                     # ao menos uma fonte aberta (B3, CVM, BCB, Receita, Tesouro, IBGE, Wikipedia, artigos abertos)
  - url:
    consultado_em: {{date:YYYY-MM-DD}}
confianca: media            # alta | media | baixa
status: rascunho            # rascunho | verificada | aprovada
lote:                       # Lote de curadoria de origem, ex.: derivativos-001
vigencia:
  inicio:                   # primeiro dia em que esta versão da regra vale (AAAA-MM-DD)
  fim:                      # último dia; vazio = ainda vigente
---
<!-- Nota de regra: pode citar números de lei e datas de vigência, mas não códigos de negociação. Uma nota por versão da regra; versões ligadas entre si. A verificação de integridade ignora as URLs e a data de consulta só na seção "## Fontes" e, nos links para Casos, só o nome do Caso (a seção e o alias contam); exceções em _config/permitidos.yaml. -->
# {{title}}

**Regra.** O que a regra determina, em uma ou duas frases.

## Vigência

- Vale a partir de AAAA-MM-DD.
- Versão anterior: [[regra-anterior]].
- Versão seguinte: [[regra-seguinte]] (a partir de AAAA-MM-DD). <!-- o fim da vigência só aparece aqui e no frontmatter: o item sai da cópia enquanto a versão seguinte não vale -->

## Como se aplica

## Exemplos numéricos

## Armadilhas

## Links

- [[mapa-AREA]]

## Fontes
