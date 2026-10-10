---
status: completed
title: "Tarefa 7.0: Universo mensal e gregas das opções"
type: data
complexity: high
dependencies: [4, 5]
---

# Tarefa 7.0: Universo mensal e gregas das opções

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Materializar o Universo de cada mês (40 ações/ETFs mais líquidos, mais os ~6 ativos-objeto com opções mais líquidas) usando só dados até o 1º pregão do mês. Calcular, para as opções desses objetos com liquidez mínima, a vol implícita e as gregas de cada pregão. Ao fim, `BaseEm(D).universo()` e `BaseEm(D).opcoes(objeto, com_gregas=True)` funcionam.

<requirements>
- `derivados/universo.py`: no 1º pregão de cada mês, volume financeiro médio dos 63 pregões anteriores; elegibilidade = negociado em ≥ 90% desses pregões; top 40 ações/ETFs; top ~6 objetos por volume de opções; inclui deslistados enquanto negociavam; parâmetros em `config/dados.yaml`
- `derivados/opcoes_gregas.py`, por série com liquidez mínima (parâmetro, ex.: ≥ 10 negócios no pregão):
  - insumos: fechamento da opção e do objeto (bruto), strike PREEXE, dias úteis até o vencimento (`regras/opcoes.py`, base 252), taxa = CDI do dia anualizado, dividendos liberados até D com data-ex entre D e o vencimento
  - europeias: Black-Scholes vetorizado (vollib) sobre `S − VP(dividendos)`
  - americanas: árvore binomial do QuantLib com dividendos discretos **só** quando há dividendo antes do vencimento; caso contrário, igual à europeia
  - série sem negócio ou sem solução de IV: `iv` nulo (nunca preencher com outro dia)
  - multiprocessamento por pregão
- Ambas as tabelas materializadas com `liberado_em` = pregão de referência
</requirements>

## Subtarefas

- [ ] 7.1 Universo com testes (janela correta, elegibilidade, deslistado incluído, sem uso de dado do próprio mês)
- [ ] 7.2 Precificação europeia: round-trip preço → IV → preço com testes
- [ ] 7.3 Precificação americana com QuantLib: round-trip e caso "sem dividendo = europeia", com testes
- [ ] 7.4 Pipeline de gregas por pregão com seleção de liquidez e IV nula, com testes
- [ ] 7.5 Teste de desempenho: um ano de gregas dos objetos de fixture dentro de um limite registrado no MEMORY
- [ ] 7.6 Teste de integração via `BaseEm`
- [ ] 7.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Modelos de Dados" (`universo`, `opcoes_gregas`), "Decisões Principais" (gregas por estilo) e "Integridade da Avaliação" (gregas).

## Critérios de Sucesso

- Universo de fixture igual ao calculado à mão
- IV recupera a vol de entrada com erro < 1e-4 em europeias e americanas
- IV calculada para ≥ 95% das séries líquidas da fixture
- Nenhuma IV preenchida para série sem negócio

## Testes da Tarefa

- [ ] Testes de unidade: universo, precificação europeia e americana, seleção de liquidez
- [ ] Testes de integração: `BaseEm(D).universo()` e `opcoes(com_gregas=True)`; anti-lookahead cobrindo as tabelas novas

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/derivados/{universo,opcoes_gregas}.py`, `src/mercado/regras/opcoes.py`, `config/dados.yaml`
- `tests/unit/derivados/`
