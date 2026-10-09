---
status: completed
title: "Tarefa 1.0: Esqueleto do projeto e armazém de brutos"
type: chore
complexity: medium
dependencies: []
---

# Tarefa 1.0: Esqueleto do projeto e armazém de brutos

<critical>Ler os arquivos de prd.md e techspec.md desta pasta, se você não ler esses arquivos sua tarefa será invalidada</critical>

## Visão Geral

Criar a base técnica sobre a qual todas as fontes serão construídas: projeto Python 3.12 com uv, configuração, CLI vazia, cliente HTTP robusto e o armazém de arquivos brutos com manifesto de downloads e extração segura de ZIP. Ao fim, `mercado --help` funciona e qualquer fonte futura consegue baixar um arquivo de forma idempotente.

<requirements>
- Projeto gerenciado por uv com Python 3.12 (`uv python install 3.12`); pacote em `src/mercado/`
- Dependências da techspec (seção Dependências Técnicas); yfinance só no grupo opcional `conferencia`
- **Antes de escrever código com polars, consultar a API do polars 2.x via Context7** (major lançada em 06/10/2026)
- `.gitignore` com `data/`; caminho dos dados configurável por `MERCADO_DATA` (padrão `./data`)
- `config/dados.yaml` com parâmetros (limites de taxa por host, timeouts, tolerâncias)
- Cliente HTTP: timeout 60 s, até 6 tentativas com backoff exponencial + jitter, limite de requisições por host, User-Agent identificável
- Armazém: grava bruto em `data/raw/<fonte>/...`, calcula sha256, registra no manifesto `downloads` (DuckDB) e não baixa de novo o que já está ok
- Suporte a "cópia datada" para fontes que se sobrescrevem (nome do arquivo com a data do download)
- Extração de ZIP segura: sem `..` nem caminhos absolutos, limite de tamanho descompactado e de níveis de ZIP aninhado
- CLI (typer) com o grupo `mercado dados` e subcomandos vazios: carregar, atualizar, qualidade, consultar
- Logging em `data/logs/<carga_id>.log`
</requirements>

## Subtarefas

- [x] 1.1 `pyproject.toml` (uv, 3.12, dependências, marcadores pytest `rede` e `lento`), `.gitignore`, `config/dados.yaml`
- [x] 1.2 `mercado/config.py` (caminhos e parâmetros) com testes
- [x] 1.3 `mercado/raw/http.py` (retry, backoff, limite por host) com testes usando servidor HTTP local/mocks
- [x] 1.4 `mercado/raw/armazem.py` (gravar, sha256, manifesto, idempotência, cópia datada) com testes
- [x] 1.5 Extração segura de ZIP (inclusive ZIP dentro de ZIP) com testes de ataques (path traversal, zip bomb pequena)
- [x] 1.6 `mercado/cli.py` com o grupo `dados` e logging por carga
- [x] 1.7 Rodar todos os testes

## Detalhes de Implementação

Ver techspec: "Visão Geral dos Componentes" (`config.py`, `raw/`, `cli.py`), "Pontos de Integração" (tratamento comum e Segurança) e "Interfaces de Linha de Comando".

## Critérios de Sucesso

- `uv run mercado --help` e `uv run mercado dados --help` funcionam
- Baixar a mesma URL duas vezes faz uma única requisição; o manifesto tem uma linha com status ok
- Uma falha transitória (HTTP 500/reset) é recuperada pelo retry; uma falha permanente é registrada no manifesto sem derrubar o processo
- ZIP malicioso é recusado com erro claro

## Testes da Tarefa

- [x] Testes de unidade: config, backoff/retry, limite de taxa, sha256, idempotência, cópia datada, extração segura
- [x] Testes de integração: baixar de um servidor HTTP local um ZIP aninhado, extrair e registrar no manifesto

<critical>SEMPRE CRIE E EXECUTE OS TESTES DA TAREFA ANTES DE CONSIDERÁ-LA FINALIZADA</critical>

## Arquivos relevantes
- `pyproject.toml`, `.gitignore`, `config/dados.yaml`
- `src/mercado/config.py`, `src/mercado/cli.py`, `src/mercado/raw/http.py`, `src/mercado/raw/armazem.py`
- `tests/unit/raw/`, `tests/integracao/`
