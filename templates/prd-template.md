# Template de Documento de Requisitos de Produto (PRD)

## Resumo Executivo

### O problema
[1-3 frases em linguagem de negócio/investidor, sem jargão técnico.]

### O que muda para o usuário
[1-3 frases: o que o usuário passa a conseguir fazer (ex.: "receber sugestões semanais de operações com opções validadas em backtest").]

### Pontos a validar
- [ ] [Ação observável + resultado esperado, em linguagem de teste.]

### Fora de escopo
- [O que NÃO será entregue neste PRD.]

## Visão Geral

[Visão geral de alto nível da funcionalidade. Qual problema resolve, para quem é e por que é valiosa. Situe a funcionalidade no roadmap do projeto (dados → backtest → memória → analista → revisor → ao vivo).]

## Objetivos

[Objetivos específicos e mensuráveis:

- Como é o sucesso
- Métricas principais (ex.: cobertura de dados, Sharpe/drawdown vs IBOV e CDI, taxa de decisões válidas, ganho em validação entre versões)
- Em qual split a métrica é medida (treino / validação / teste / paper trading)]

## Histórias de Usuário

[Narrativas de uso:

- Como [investidor / revisor / curador / operador do sistema], eu quero [ação] para que [benefício]
- Personas primárias e secundárias (humanas e agentes)
- Fluxos principais e casos extremos (ex.: feriados, deslistagem, desdobramento, opção sem liquidez, vencimento)]

## Funcionalidades Principais

[Para cada funcionalidade:

- O que ela faz
- Por que é importante
- Como funciona em alto nível
- Requisitos funcionais numerados (RF-01, RF-02…)]

## Experiência do Usuário

[Jornada do usuário:

- Como o usuário interage (CLI, Claude Code, vault Obsidian, relatórios)
- Fluxos e interações principais
- Formato das saídas que o usuário lê (relatórios, notas, decisões)]

## Integridade dos Dados e da Avaliação

[OBRIGATÓRIO neste projeto. Declare os requisitos que protegem a validade dos resultados:

- Ponto-no-tempo / anti-lookahead: que dados podem ser usados em cada data D
- Viés de sobrevivência, ajuste de proventos
- Splits envolvidos e quem pode ver cada um
- Riscos de contaminação do conhecimento do LLM]

## Restrições Técnicas de Alto Nível

[Apenas restrições de alto nível (**soluções de design pertencem à Tech Spec**):

- Fontes de dados externas obrigatórias e suas licenças/limites de uso
- Motor LLM (Claude Code) e limites de uso/custo
- Metas de performance (ex.: tempo de uma rodada de backtest, tamanho da base)
- Requisitos não negociáveis de tecnologia]

## Conformidade e Uso Responsável

[Uso pessoal/educacional; ausência de execução de ordens reais; aviso de que não é recomendação de investimento (CVM); respeito a licenças/direitos autorais das fontes; tratamento de credenciais e tokens.]

## Fora de Escopo

[O que esta funcionalidade NÃO incluirá:

- Funcionalidades explicitamente excluídas
- Considerações futuras
- Limites e limitações

(Riscos de implementação técnica serão detalhados na Tech Spec.)]
