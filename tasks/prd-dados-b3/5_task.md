---
status: completed
title: "Tarefa 5.0: Macro — BCB (SGS e Focus), IBGE, Tesouro Direto e ANBIMA"
type: data
complexity: medium
dependencies: [3]
---

# Tarefa 5.0: Macro — BCB (SGS e Focus), IBGE, Tesouro Direto e ANBIMA

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Carregar as séries macroeconômicas com a data em que cada valor ficou público: CDI, Selic diária, meta Selic, PTAX, IPCA, PIB, desemprego, expectativas Focus e curva de juros (Tesouro Direto histórico + ETTJ ANBIMA coletada daqui em diante). Ao fim, `BaseEm(D).macro([...])` devolve só valores já divulgados em D.

<requirements>
- Fonte `bcb` usando **python-bcb** (reusar; não reescrever): SGS 12 (CDI), 11 (Selic diária), 432 (meta Selic), 1 (PTAX venda), 433 (IPCA); séries diárias em blocos de ≤ 10 anos; relê os últimos 60 dias a cada atualização
- Meta Selic: descartar linhas com data > hoje (vigência futura)
- Focus (Olinda): IPCA, Selic, PIB e câmbio; `publicado_em` = 1º pregão da semana seguinte à coleta, hora 8h30
- Fonte `ibge`: SIDRA (PIB 5932/1621, desemprego 4099/6381) + calendário `api/v3/calendario/?qtd=3000` (filtrar localmente por produto_id: IPCA 9256, PIB 9300, PNAD 9171/9173); antes de 2017 usar a defasagem fixa do RF-18a com `qualidade='aproximado'`; valores atuais de períodos antigos com `qualidade='revisado'`; cópia datada a cada carga
- IPCA usa a data de divulgação do calendário do IBGE
- Fonte `tesouro`: CSV `PrecoTaxaTesouroDireto.csv` (`;`, vírgula decimal) → tabela `curva`; cópia datada
- Fonte `anbima_ettj`: POST diário por Dt_Ref (janela de ~3 semanas disponível) → tabela `curva` com parâmetros Svensson e vértices
- Toda regra de liberação vem de `regras/liberacao.py` (tarefa 3)
</requirements>

## Subtarefas

- [x] 5.1 Fixtures reais pequenas (JSON SGS, Focus, SIDRA, calendário IBGE, recorte do CSV do Tesouro, CSV ANBIMA)
- [x] 5.2 BCB SGS + meta Selic com testes (blocos de 10 anos com mock, descarte de data futura)
- [x] 5.3 Focus com testes de liberação (inclusive segunda-feira feriado)
- [x] 5.4 IBGE com calendário, defasagem fixa antes de 2017 e marcas revisado/aproximado, com testes
- [x] 5.5 Tesouro e ANBIMA com testes de parse
- [x] 5.6 Teste de integração: `BaseEm(D).macro()` na véspera e no dia de uma divulgação de IPCA
- [x] 5.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Pontos de Integração" (BCB, IBGE, Tesouro, ANBIMA), "Integridade da Avaliação" (tabela de liberação) e `docs/fontes-de-dados.md` (códigos, endpoints, armadilhas).

## Critérios de Sucesso

- IPCA de um mês só aparece em `BaseEm` a partir do pregão da divulgação
- Focus coletado numa semana só aparece no 1º pregão da semana seguinte
- Nenhuma meta Selic com data futura na base
- Dados pré-2017 do IBGE marcados `aproximado`

## Testes da Tarefa

- [x] Testes de unidade: parse e liberação de cada fonte
- [x] Testes de integração: `BaseEm(D).macro()` em datas de divulgação; anti-lookahead cobrindo `macro`, `focus` e `curva`

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/fontes/{bcb,ibge,tesouro,anbima_ettj}.py`
- `tests/fixtures/macro/`, `tests/unit/fontes/`
