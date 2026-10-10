# Lições do revisor

Pasta reservada às **Lições**: notas escritas pelo revisor (PRD `revisor`) a partir de evidência de uma
Rodada no Treino. Este PRD (`memoria-vault`) define só o formato e o espaço; quem escreve é o revisor.

Uma Lição é uma **regra geral e atemporal**: sem tickers nem datas de eventos, com a mesma verificação das
Notas de conceito (ADR 0012). Ela liga os conceitos do Vault que corrige ou complementa.

## Arquivo

`licoes/<id>.md`, com `<id>` em kebab-case, único e estável (ex.: `licao-stop-em-alta-volatilidade`).
Este `README.md` não é nota (o leitor do Vault o ignora).

## Frontmatter

```yaml
tipo: licao
area: risco                 # uma das 12 áreas (ou geral)
tags: [stops]
confianca: media            # alta | media | baixa
status: rascunho            # rascunho | verificada | aprovada
lote: revisor-c001          # Ciclo/iteração do revisor que criou a Lição (kebab-case; ver nota abaixo)
rodada: r-0007              # Rodada de origem da evidência
split: treino               # Lições só nascem de evidência do Treino
periodo_evidencia:          # período das Decisões que servem de evidência
  inicio: 2014-01-02
  fim: 2015-06-30
conceitos:                  # wikilinks para os conceitos que a Lição corrige (ao menos um)
  - "[[stop-loss]]"
  - "[[volatilidade-implicita]]"
fontes: []                  # opcional
```

O schema está em `src/mercado/vault/schema.py` (`Licao`).

> Sobrecarga provisória: na Lição, `lote` guarda o Ciclo/iteração do revisor, não um Lote de curadoria
> (conjunto de notas escritas pelo curador e revisadas pelo usuário). Resolve-se junto com a escolha do
> formato da Lição (ponto em aberto abaixo).

## Corpo

1. **Regra**: uma frase com o que fazer diferente.
2. **Por quê**: o padrão de erro que a evidência mostrou, descrito sem tickers nem datas.
3. **Como aplicar**: quando a regra vale e quando não vale.
4. **Conceitos**: os mesmos links do frontmatter, no texto.

## Visibilidade

A cópia do Vault entregue ao analista decide se a Lição aparece em D pela política de Lições do PRD
`revisor` (ADR 0012: visível em todos os Splits). Campos de evidência (`rodada`, `split`,
`periodo_evidencia`) nunca chegam ao analista.

> Ponto em aberto: a techspec do PRD `revisor` propõe guardar a evidência (Rodada, Split, período, ids de
> trades) num arquivo separado, `licoes/_evidencia/<id>.json`, e levar só `versao_origem` e `conceitos` no
> frontmatter. A pasta `_evidencia/` já é ignorada pelo leitor do Vault. A escolha entre os dois formatos
> está registrada em `tasks/PENDENCIAS.md`.
