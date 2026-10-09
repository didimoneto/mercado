---
status: completed
title: "Tarefa 2.0: Calendário de pregões e COTAHIST (preços e opções)"
type: data
complexity: high
dependencies: [1]
---

# Tarefa 2.0: Calendário de pregões e COTAHIST (preços e opções)

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Baixar e interpretar os arquivos oficiais de cotações da B3 (COTAHIST) de 2010 até hoje e produzir as tabelas `pregoes`, `precos` e `opcoes` em Parquet. O calendário de pregões é a régua de tempo do sistema inteiro. Ao fim, é possível listar todos os pregões e consultar preços brutos de qualquer ativo, inclusive deslistados, e a cadeia de opções com strike, vencimento, estilo e ativo-objeto.

<requirements>
- Fonte `cotahist`: anual até o ano anterior, diário para o ano corrente, mensal como fallback (URLs em `docs/fontes-de-dados.md`)
- Parser próprio do layout fixo de 245 bytes (registros 00, 01, 99), validando o trailer (quantidade de registros)
- Preços por unidade (dividir pelo FATCOT); valores monetários com 2 casas decimais conforme o layout
- `precos`: ações, ETFs, FIIs e BDRs do mercado à vista, com classe identificada por CODBDI/ESPECI (**confirmar os códigos no layout e numa lista conhecida de ETFs**)
- `opcoes`: mercados 070 (call) e 080 (put); strike = PREEXE (já ajustado pela bolsa); vencimento = DATVEN; estilo pelo NOMRES (raiz com sufixo "E" = europeia); objeto pelo ISIN do ativo-objeto (CODISI), resolvido para o ticker do objeto
- `regras/calendario.py`: pregões passados = datas presentes no COTAHIST; futuros = dias úteis menos `config/feriados.yaml` (ano corrente e o próximo); função de dias úteis entre duas datas
- `regras/lote.py` e `regras/opcoes.py` (estilo, dias úteis até o vencimento) centralizam essas regras
- Escrita em Parquet particionado por ano (o módulo `tabelas/` completo vem na tarefa 3; aqui basta um escritor simples que a tarefa 3 vai adotar)
</requirements>

## Subtarefas

- [x] 2.1 Fixture: recortar linhas reais de um COTAHIST diário e de um anual (ação, FII, ETF, BDR, ativo com FATCOT 1000, call americana, call europeia, put, ativo deslistado, cabeçalho e trailer)
- [x] 2.2 Parser do layout com testes campo a campo
- [x] 2.3 Classificação de classes (CODBDI/ESPECI) com teste contra lista conhecida de ETFs e FIIs
- [x] 2.4 Opções: estilo, vínculo com o objeto via ISIN, testes
- [x] 2.5 `regras/calendario.py` + `config/feriados.yaml` com testes (véspera de feriado, virada de ano, dias úteis até o vencimento)
- [x] 2.6 `Fonte` cotahist: pendentes/baixar/normalizar integrados ao armazém da tarefa 1
- [x] 2.7 Teste de integração: de um ZIP de fixture até os Parquets `pregoes`, `precos` e `opcoes`
- [x] 2.8 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Modelos de Dados" (tabelas `pregoes`, `precos`, `opcoes`), "Visão Geral dos Componentes" (`regras/`, `fontes/`) e `docs/fontes-de-dados.md` (posições do layout de opções e estilo pelo NOMRES).

## Critérios de Sucesso

- O parser lê 100% das linhas da fixture e o total confere com o trailer
- Preço de ativo com FATCOT 1000 aparece por unidade
- Toda opção da fixture tem tipo, strike, vencimento, estilo e ticker do objeto
- Ativo deslistado presente em `precos` nas datas em que negociava
- Contagem de pregões por ano da fixture correta

## Testes da Tarefa

- [x] Testes de unidade: parser (campo a campo), FATCOT, classificação, estilo, vínculo do objeto, calendário
- [x] Testes de integração: ZIP de fixture → Parquets, com contagem de linhas e tipos de colunas

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/fontes/cotahist.py`, `src/mercado/regras/{calendario,lote,opcoes}.py`, `config/feriados.yaml`
- `tests/fixtures/cotahist/`, `tests/unit/fontes/test_cotahist.py`, `tests/unit/regras/`
- `docs/fontes-de-dados.md`
