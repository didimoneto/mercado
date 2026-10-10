# Diário do Paper trading

Pasta reservada ao **Diário**: uma nota por pregão do Paper trading, escrita pelo job do modo ao vivo
(PRD `modo-ao-vivo`), com as decisões do dia, as duas séries (principal e sombra) e uma seção para o
usuário registrar o que fez com dinheiro real. Este PRD (`memoria-vault`) define só o formato e o espaço.

O Diário **nunca** entra na cópia do Vault do analista nem no workspace do revisor (ADR 0014).

## Arquivo

`diario/AAAA-MM-DD.md`, uma nota por pregão. Este `README.md` não é nota (o leitor do Vault o ignora).

## Frontmatter

```yaml
tipo: diario
data: 2026-10-13            # pregão a que o Diário se refere
versao: v004                # Versão do analista vigente no pregão
status: completo            # completo | parcial | falha | atrasado
tags: []                    # opcional
```

O Diário não passa por Lote de curadoria, por isso não leva `area`, `fontes`, `confianca` nem `lote`, e o
seu `status` descreve o job do dia, não a revisão. O schema está em `src/mercado/vault/schema.py` (`Diario`).

## Corpo

```markdown
> Simulação educacional. Não é recomendação de investimento.
## Cenário
## Carteira revisada (principal)
## Operações sugeridas (principal)      — tese, stop, alvo, invalidação
## Diferenças vs Série sombra
## Notícias usadas                      — link para o arquivo em aovivo/, fora do Vault
## Resultado das Contas                 — e das sugestões de ontem
## O que eu fiz (preencha)              — bloco YAML `mercado-real`, editado pelo usuário
```

O bloco do usuário segue o formato da techspec do PRD `modo-ao-vivo`:

````markdown
```yaml mercado-real
- ativo: ...
  acao: segui        # segui | ignorei | diferente
  preco: 0.00
  quantidade: 0
  comentario: ""
```
````
