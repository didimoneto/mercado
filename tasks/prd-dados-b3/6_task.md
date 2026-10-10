---
status: completed
title: "Tarefa 6.0: CVM — cadastro, demonstrações com versões originais, Eventos, capital e indicadores"
type: data
complexity: high
dependencies: [3, 4]
---

# Tarefa 6.0: CVM — cadastro, demonstrações com versões originais, Eventos, capital e indicadores

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Carregar os dados abertos da CVM: vínculo ticker ↔ CNPJ (FCA), demonstrações DFP/ITR **em todas as versões entregues** (a última vem dos CSVs; as anteriores são baixadas pelo LINK_DOC e lidas dos XMLs), composição do capital e Eventos (IPE). Calcular os indicadores fundamentalistas ponto-no-tempo em `BaseEm(D)`. É a parte mais lenta e frágil da carga (ADR 0006).

<requirements>
- Fonte `cvm_cadastro` (FCA valor_mobiliario): tabela `empresas` com ticker, CNPJ e período de validade
- Fonte `cvm_demonstracoes`: ZIPs anuais DFP (2010→) e ITR (2011→) com cópia datada; CSVs BPA, BPP, DRE, DFC (individual e consolidado) → `demonstracoes` com `versao` = última versão do índice
- Fonte `cvm_versoes`: para cada linha do índice com versão menor que a última, baixar o LINK_DOC (0,5 req/s, retry, retomável pelo manifesto, prioridade para empresas que já estiveram no Universo), descartar o PDF e ler o XML:
  - formato novo: `XmlDemonstracoesFinanceiras`, contas em `<Conta>`, valores pt-BR, escala em `EscalaMoeda`
  - formato antigo: ZIP interno `.itr`/`.dfp` com `InfoFinaDFin.xml` e `PeriodoDemonstracaoFinanceira.xml`; **confirmar com fixture o vínculo ValorContaN ↔ período antes de generalizar**
  - XML lido com defusedxml
- Validação cruzada: a última versão lida do XML deve bater com o CSV oficial; se o download da versão original falhar, a linha da última versão fica `qualidade='revisado'`
- Tabela `capital` (composição do capital): **confirmar se o arquivo existe nos ZIPs DFP/ITR**; se não existir, registrar a alternativa (FRE) no MEMORY e decidir com o usuário
- Fonte `cvm_ipe` → `eventos` (categoria, tipo, assunto, data de entrega, link); calendário de resultados quando disponível
- `indicadores.sql` em `BaseEm`: TTM = 4 últimos trimestres liberados (4T = DFP − 9M do ITR); balanço = último liberado; valor de mercado = Σ classes (preço bruto de D × quantidade); P/L, P/VP, EV/EBITDA, ROE, ROIC, margens, dívida líquida/EBITDA, DY 12m (usa `proventos` da tarefa 4)
</requirements>

## Subtarefas

- [x] 6.1 Fixtures: recortes de CSVs DFP/ITR de 2 empresas (uma com reapresentação), índice com versões, XML novo (recorte Energisa v1), XML antigo (recorte ITR 3T2011), FCA e IPE
- [x] 6.2 Cadastro FCA com testes (troca de ticker)
- [x] 6.3 Demonstrações CSV com testes
- [x] 6.4 Parser XML novo e antigo com testes; validação cruzada XML × CSV
- [x] 6.5 Downloader de versões (fila priorizada, retomada, descarte do PDF) com testes com mock
- [x] 6.6 Capital (ou alternativa) com testes
- [x] 6.7 IPE com testes
- [x] 6.8 Indicadores SQL com testes de resultado conhecido (empresa sintética com 5 trimestres)
- [x] 6.9 Teste de integração: `BaseEm` antes e depois de uma reapresentação devolve v1 e v2
- [x] 6.10 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Modelos de Dados" (`empresas`, `demonstracoes`, `capital`, `eventos`), "Integridade da Avaliação" (versionamento, indicadores), "Riscos Conhecidos" e `docs/fontes-de-dados.md` (seção CVM: versão original).

## Critérios de Sucesso

- Para a empresa de fixture com reapresentação, `BaseEm` devolve a versão certa em cada D
- Indicadores da empresa sintética iguais aos calculados à mão
- Falha de download de versão original vira `qualidade='revisado'` e não interrompe a carga
- Eventos liberados no pregão seguinte à entrega

## Testes da Tarefa

- [x] Testes de unidade: FCA, CSVs, XML (novo e antigo), downloader, IPE, indicadores
- [x] Testes de integração: seleção de versão via `BaseEm`; anti-lookahead cobrindo `demonstracoes`, `capital`, `eventos` e `empresas`

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `src/mercado/fontes/{cvm_cadastro,cvm_demonstracoes,cvm_versoes,cvm_ipe}.py`, `src/mercado/derivados/indicadores.sql`
- `tests/fixtures/cvm/`
- `docs/adr/0006-fundamentos-na-versao-original-entregue.md`
