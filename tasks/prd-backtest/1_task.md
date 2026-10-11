---
status: completed
title: "Tarefa 1.0: Regras de custos e tributação com vigência"
type: backtest
complexity: medium
dependencies: []
---

# Tarefa 1.0: Regras de custos e tributação com vigência

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Centralizar em `mercado.regras` as regras de custos (emolumentos) e de tributação, parametrizadas por vigência em YAML, para que o motor aplique a regra válida em cada data do backtest. Módulos puros, sem dependência do motor.

<requirements>
- `config/regras/custos.yaml`: lista de vigências (início, fim) com as taxas por tipo: à vista comum, leilão (não day trade), à vista day trade, opção (prêmio), opção day trade, exercício (usa a taxa à vista sobre strike × quantidade). Valores e fontes em `docs/custos-e-tributacao.md`; cada valor carrega a marca de confiança (V ou ?)
- `config/regras/tributacao.yaml`: alíquotas (comum 15%, day trade 20%), isenção de R$ 20 mil (só ações à vista; exclui ETF, opções, ações vendidas por exercício), IRRF (0,005% comum; 1% day trade; dispensa ≤ R$ 1), IR sobre JCP por vigência (15% até 2025-12-31; 17,5% desde 2026-01-01), categorias de compensação
- `regras/custos.py`: `custo(data, tipo, valor_financeiro) -> Decimal`
- `regras/tributacao.py`: consultas por data (alíquota, isenção, IRRF, JCP); sem lógica de apuração (que fica na tarefa 4)
- `regras/opcoes.py` (estender o do PRD #1): regra de vencimento e exercício por época (até abr/2021: 3ª segunda, exercício manual modelado como "exerce se ITM"; depois: 3ª sexta, automático se ≥ R$ 0,01 ITM)
- Validação do YAML na carga: vigências contíguas, sem sobreposição, cobrindo de 2010 até hoje
- Usar Decimal (ou centavos inteiros) para dinheiro
</requirements>

## Subtarefas

- [x] 1.1 Testes e implementação de `regras/custos.py` + YAML (fronteiras de vigência, cada tipo)
- [x] 1.2 Testes e implementação de `regras/tributacao.py` + YAML (JCP 15% vs 17,5%, isenção por tipo de ativo)
- [x] 1.3 Validação do YAML (lacuna ou sobreposição de vigência gera erro)
- [x] 1.4 Regra de vencimento e exercício por época em `regras/opcoes.py`, com testes
- [x] 1.5 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Modelos de Dados" (Custos, IR) e "Visão Geral dos Componentes" (`regras/`); valores em `docs/custos-e-tributacao.md`.

## Critérios de Sucesso

- `custo(2013-03-31, ...)` e `custo(2013-04-01, ...)` usam tabelas diferentes
- JCP em 2025-12-31 = 15%; em 2026-01-02 = 17,5%
- YAML com sobreposição é rejeitado

## Testes da Tarefa

- [x] Testes de unidade: custos, tributação, validação do YAML, vencimento e exercício
- [x] Testes de integração: carga das configs reais do repositório sem erros

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/regras/{custos,tributacao,opcoes}.py`, `config/regras/{custos,tributacao}.yaml`
- `docs/custos-e-tributacao.md`
