# Tech Spec — Vault de conhecimento (`prd-memoria-vault`)

## Resumo Executivo

O Vault é uma pasta `knowledge/` de markdown puro, aberta no Obsidian e versionada no git. Um módulo Python, `mercado.vault`, cuida de quatro coisas:

- **Leitura**: interpreta notas (frontmatter + wikilinks).
- **Integridade**: valida as regras do PRD (estrutura e temporais).
- **Cópia filtrada**: gera "o Vault em D" como uma pasta separada, só com notas aprovadas e visíveis em D. Links e menções a notas ocultas são removidos do texto, porque até o nome de um Caso futuro vaza informação.
- **Orquestração headless**: roda o curador, o verificador, o respondedor e o juiz via `claude -p`.

Os agentes rodam com `--restricted` e só os tools necessários, cada um com o diretório de trabalho apontando para a pasta que pode tocar. Depois de cada execução, o Python confere no `git status` que nada foi escrito fora da área permitida.

O fluxo de um lote é:

1. `mercado vault lote` cria `knowledge/_lotes/<lote>/`.
2. O curador escreve as notas lá.
3. O verificador devolve JSON validado por schema.
4. Há no máximo um ciclo de correção.
5. Sai um relatório markdown e o usuário revisa no Obsidian.
6. `mercado vault aprovar` move as notas aprovadas para as áreas, roda a integridade e faz um commit.

O mesmo executor headless e a cópia filtrada serão reaproveitados pelo analista no PRD 4 (ADR 0009).

## Arquitetura do Sistema

### Visão Geral dos Componentes

Todos os componentes são novos. O pacote compartilha o esqueleto (`pyproject`, config, CLI) da Tarefa 1.0 de `prd-dados-b3`. Se esta techspec for implementada antes, a primeira tarefa cria esse esqueleto mínimo.

| Componente | Responsabilidade |
|---|---|
| `knowledge/` | O Vault: `00-mapa.md` (raiz), uma pasta por área, `casos/`, `licoes/`, `diario/`, `fontes/`, `_modelos/` (templates Obsidian), `_lotes/` (staging), `.obsidian/` (config mínima) |
| `mercado/vault/nota.py` | Lê uma nota: frontmatter (`python-frontmatter`), corpo, wikilinks (`[[x]]`, `[[x|alias]]`, `[[x#seção]]`, `![[x]]`) |
| `mercado/vault/schema.py` | Modelos pydantic do frontmatter por tipo (conceito, caso, regra, setor, moc, licao, diario, fonte) |
| `mercado/vault/integridade.py` | Checks do RF-20, cada um devolvendo `Problema` (mesma estrutura de `prd-dados-b3`) |
| `mercado/vault/temporal.py` | `visivel_em(nota, D, politica_licoes)`: regra de visibilidade por tipo; a política de Lições é injetável (definida no PRD `revisor`) |
| `mercado/vault/materializar.py` | Gera a cópia filtrada do Vault em D, com reescrita de links e limpeza de frontmatter; cache por hash do conjunto visível |
| `mercado/vault/lote.py` | Orquestra curador → guarda de escrita → verificador → correção → relatório (staging, estado e pendências em `estado_lote.py`; saída do verificador, gerando `schemas/vault/verificacao.json`, em `verificacao.py`; relatório em `relatorio_lote.py`; `aprovar` em `aprovar.py`) |
| `mercado/vault/avaliacao.py` | Banco de perguntas: respondedor + juiz + amostra para o usuário (formato e validação do banco em `banco.py`; modelos do resultado e das saídas dos agentes em `resultado_avaliacao.py`, com os schemas `resposta.json`/`julgamento.json` gerados deles por `esquema_json.py`, como o da verificação; relatório e amostra em `relatorio_avaliacao.py`; `calibrar` em `calibracao.py`; guarda da cópia pelo núcleo sem git de `guarda.py`, `fotografar_pasta`/`reverter_pasta`) |
| `mercado/vault/topicos.py` | Listas de tópicos por área (RF-07) em `knowledge/_config/topicos.yaml` (um tópico = nome da nota futura, tipo e escopo; Casos com área e data candidata), validação (`checar_topicos` → `Problema`) e as 13 listas como `PedidoDeLote` (`ListasDeTopicos.pedidos()`: tópicos pendentes e o `--topicos` do Lote de cada lista) |
| `mercado/vault/nucleo.py` | Progresso do núcleo v1: notas aprovadas por área, mapas que linkam todas e a meta de ~150 notas (`progresso(vault).faltas()`) |
| `mercado/llm/claude.py` | Executor headless de `claude -p` (compartilhado com PRDs 4 e 5): monta a linha de comando, timeout, retry, parse do JSON, registro de uso |
| `prompts/vault/` | `curador.md`, `verificador.md`, `respondedor.md`, `juiz.md` (prompts de sistema versionados) |
| `schemas/vault/` | JSON Schemas: `verificacao.json`, `resposta.json`, `julgamento.json` |
| `avaliacao/perguntas.yaml` | Banco de perguntas, **fora** de `knowledge/` para o respondedor nunca ver as respostas esperadas |
| `mercado/cli.py` | Grupo `mercado vault …` |

**Fluxo de dados**

```
pedido (área, tópicos) ─▶ lote.py ─▶ claude -p curador (cwd=_lotes/<lote>, Read do Vault aprovado via --add-dir somente leitura*)
                                 ─▶ guarda de escrita (git status) ─▶ claude -p verificador (WebFetch) ─▶ verificacao.json
                                 ─▶ [correção 1x] ─▶ relatorio.md ─▶ usuário no Obsidian ─▶ mercado vault aprovar ─▶ áreas + commit
Vault aprovado ─▶ materializar(D) ─▶ runs/vault/<hash>/  ─▶ analista (PRD 4) / respondedor (avaliação)
```
\* "somente leitura" é garantido pela guarda de escrita, não pela CLI: qualquer alteração fora de `_lotes/<lote>/` aborta o lote e é revertida.

## Design de Implementação

### Interfaces Principais

```python
@dataclass(frozen=True)
class Nota:
    caminho: Path; nome: str; meta: Frontmatter; corpo: str; links: list[Link]

def carregar_vault(raiz: Path, *, incluir_staging=False) -> dict[str, Nota]: ...
def checar(vault: dict[str, Nota], cfg: CfgIntegridade) -> list[Problema]: ...
def visivel_em(nota: Nota, d: date, politica_licoes: PoliticaLicoes) -> bool: ...
def materializar(raiz: Path, d: date, politica_licoes, destino: Path, *, calendario: Calendario | None) -> Path: ...  # sem padrão: pular a conferência de pregão é explícito
def calendario_da_base(parquet_dir: Path, feriados: Feriados | None = None) -> Calendario | None: ...  # mercado.regras.calendario: pregões da base + feriados; None sem pregões

class ExecutorClaude:
    def rodar(self, *, prompt: str, sistema: Path, cwd: Path, tools: list[str],
              add_dirs: list[Path] = (), schema: Path | None = None,
              restricted=True, timeout_s=1800) -> RespostaClaude: ...
```

`ExecutorClaude` chama `claude -p --output-format json --restricted --tools <lista> --allowedTools <lista> --permission-mode dontAsk --permission-prompts none --strict-mcp-config --no-session-persistence --append-system-prompt-file <sistema> [--json-schema '<conteúdo do schema>'] [--model M] [--add-dir …]` com `cwd` definido e o prompt pelo **stdin** (`--tools` e `--add-dir` são variádicos e engoliriam um prompt posicional), guarda stdout/stderr em log e devolve o resultado e o uso. `--json-schema` recebe o schema em linha (o executor lê o arquivo `schema`), e a saída estruturada vem em `structured_output`. A falha final (depois do retry) volta como dado em `RespostaClaude.erro`, não como exceção; timeout não repete. O binário é configurável (`MERCADO_CLAUDE_BIN`) para os testes usarem um falso.

### Modelos de Dados

**Estrutura de pastas** (nomes de área estáveis):
`fundamentalista/ tecnica/ macro/ micro/ derivativos/ estrategias-opcoes/ risco/ b3-regras/ tributacao/ setores/ comportamental/ academico/ casos/ licoes/ diario/ fontes/`

**Frontmatter** (campos comuns e específicos):

```yaml
tipo: conceito            # conceito|caso|regra|setor|moc|licao|diario|fonte
area: derivativos
tags: [opcoes, gregas]
fontes:                   # obrigatório exceto moc/diario/licao
  - url: https://...
    consultado_em: 2026-10-12
confianca: alta           # alta|media|baixa
status: aprovada          # rascunho|verificada|aprovada
lote: derivativos-001
# caso:  data_conhecimento: 2015-03-27
# regra: vigencia: {inicio: 2005-01-01, fim: null}
# licao: rodada, split, periodo_evidencia: {inicio, fim}, conceitos: [..]
```

**Relatório do verificador** (`schemas/vault/verificacao.json`): por nota, uma lista de afirmações `{texto, fonte_url, classificacao: confirmada|divergente|sem_fonte, comentario}` e uma `recomendacao: aprovar|corrigir|rejeitar`.

**Banco de perguntas** (`avaliacao/perguntas.yaml`): `{id, area, pergunta, resposta_esperada, aprovada_por_usuario: bool}`. Resultado em `avaliacao/resultados/<data>.json` + `.md`.

**Visibilidade em D** (`temporal.py`):

| Tipo | Visível em D se | Reescrita na cópia |
|---|---|---|
| conceito, setor, moc, fonte | status = aprovada | — |
| caso | aprovada e `data_conhecimento < D` (estritamente antes; data sem hora → pregão seguinte, como na base de dados: com D pregão, equivale a `liberado_em(data_conhecimento, None, cal) <= D`; `materializar(..., calendario=cal)` recusa D que não é pregão) | — |
| regra | aprovada e `vigencia.inicio <= D` | se `fim > D` ou nulo, o campo `fim` é removido (o fim futuro é informação futura); se `fim <= D`, a nota recebe o aviso "revogada" |
| licao | `politica_licoes(nota, D)` (PRD 5; padrão: oculta) | — |
| diario | nunca (nem no ao vivo; ADR 0014) | — |
| staging (`_lotes/`), `_modelos/` | nunca | — |

**Reescrita de links na cópia**: o que cita uma nota não visível sai inteiro, com o link **e o alias**. A unidade vem dos blocos do Markdown (CommonMark com tabelas, via `markdown-it-py`), não das linhas físicas: na prosa, o parágrafo (todas as linhas, inclusive continuações preguiçosas); num título, a seção (até o próximo título de nível igual ou maior); no item de lista, o item com os subitens e continuações; na tabela, a linha (ou a tabela inteira, se o link está no cabeçalho); no callout (`> [!note]`), o callout inteiro, com o título. Um título cuja seção ficou vazia pela remoção também sai. Tirar só o link deixaria o resto da frase ("— quebrou em 2023", "Sucedida por") contando o que o link escondia (reviews da Tarefa 3.0). Embeds (`![[...]]`) de notas ocultas também são removidos; no frontmatter, o texto que cita nota oculta sai inteiro. A guarda `VazamentoNaCopia` procura, na cópia inteira (inclusive anexos de texto), o nome e os `aliases` do frontmatter de toda nota fora da cópia, inclusive as do staging (exceto Diários, cujo nome é a data do pregão, e `_modelos/`, cujo nome é o próprio `tipo`). Campos `lote`, `status` e `confianca` são retirados do frontmatter da cópia (ruído para o analista).

### Interfaces de Linha de Comando e Agentes

| Comando | Comportamento |
|---|---|
| `mercado vault integridade [--incluir-staging]` | Roda os checks e imprime o relatório. Código 0 = sem erros |
| `mercado vault lote <area> --topicos "a; b; c"` | Cria `_lotes/<area>-NNN/pedido.md`, roda curador → verificador → (correção) → verificador e escreve `relatorio.md`. Termina com o caminho do relatório. `mercado vault lote --retomar <lote>` retoma um Lote parado a partir da etapa que falhou (`estado.json`) |
| `mercado vault aprovar <lote> [--rejeitar n1,n2]` | Aplica as edições feitas pelo usuário no staging, move as aprovadas para as áreas (status aprovada), remove as rejeitadas, lista links pendentes, roda a integridade (falha = não move) e faz `git commit -m "vault: lote <lote>"`. A integridade do Lote (no relatório e no `aprovar`) é uma **simulação pós-movimento**: os checks rodam numa cópia do Vault aprovado com as notas do Lote já gravadas nos destinos e os mapas atualizados (`incorporar.simular`), não com `--incluir-staging` (que acusaria toda nota nova como órfã e o mapa sem o link) |
| `mercado vault topicos [--arquivo X]` | Valida as listas de tópicos (código 0 = sem problema crítico; lista não aprovada é alerta), mostra por lista se está aprovada, quantos tópicos já viraram nota e o `mercado vault lote <area> --topicos "..."` com os que faltam, e o progresso do núcleo v1 |
| `mercado vault materializar --em D [--destino X]` | Gera a cópia filtrada e imprime o caminho |
| `mercado vault avaliar [--amostra 0.1] [--area A]` | Materializa o Vault de hoje (D = último pregão até hoje) numa pasta própria da execução (`runs/avaliacao-copias/<data>/<hash16>/`, o cwd do respondedor; logs e uso em `runs/avaliacao/<data>/`, nem acima nem ao lado da cópia, porque o prompt do juiz traz o gabarito), roda o respondedor e o juiz para cada pergunta aprovada (resposta "não encontrado no Vault" não vai ao juiz: incorreta e sem cobertura por regra), gera o resultado por área com as lacunas e `avaliacao/amostra-<data>.md` para o usuário marcar, sem o veredito do juiz. Acerto = coberta (nota relevante citada e existente) **e** correta. Grava o commit de `knowledge/` no resultado |
| `mercado vault calibrar <amostra.md>` | Lê as marcações do usuário e calcula a concordância com o juiz |

**Agentes** (prompts em `prompts/vault/`, todos com `--restricted`):

| Agente | cwd | Tools | Saída |
|---|---|---|---|
| curador | `_lotes/<lote>/` | Read, Write, Edit, Glob, Grep, WebSearch, WebFetch; `--add-dir knowledge` para ler notas existentes e linkar | notas `.md` no staging + `notas-do-curador.md` |
| verificador | `_lotes/<lote>/` | Read, Glob, Grep, WebFetch, WebSearch | JSON (`--json-schema verificacao.json`) |
| respondedor | cópia materializada | Read, Glob, Grep | JSON (`resposta.json`: resposta, encontrado, notas usadas) |
| juiz | diretório temporário vazio | nenhum | JSON (`julgamento.json`: correta, nota_relevante, justificativa, lacuna) |

Confirmado na Tarefa 4.0 (`tests/llm/test_llm_claude_restricted.py`, Claude Code 2.1.296): sob `--restricted`, `--tools` com WebFetch reabilita o WebFetch; arquivos em `--add-dir` podem ser lidos; escrita fora do cwd e das pastas de `--add-dir` é negada (aparece em `permission_denials`). Atenção: pelo help ("confines the file tools to the working directories (--add-dir included)") e pela mensagem de negação ("is outside <cwd>, <add-dir>"), as pastas de `--add-dir` também são **graváveis** (não exercitado com escrita real), então o "somente leitura" do `knowledge/` para o curador continua dependendo da guarda de escrita via git.

## Pontos de Integração

- **Claude Code CLI** (≥ 2.1.295, headless): único motor LLM (ADR 0001). Timeout por chamada de 30 min, 1 retry em erro de processo ou JSON inválido; uma falha marca o item como "falhou" no relatório sem derrubar o lote. Uso (tokens e custo, quando presentes no JSON de saída) registrado em `_lotes/<lote>/uso.jsonl`.
- **Web** (só curador e verificador): fontes abertas da lista do PRD. O prompt do curador traz a lista de domínios preferidos. O verificador tem que usar a URL citada na nota.
- **git**: `aprovar` faz commit; a guarda de escrita usa `git status --porcelain`. Exige árvore limpa fora de `_lotes/` antes de começar um lote. Antes do commit, a integridade roda sobre o Vault simulado depois do movimento (cópia temporária com as notas aprovadas nos destinos e os mapas atualizados); qualquer problema bloqueia sem mexer no Vault.
- **Obsidian**: só leitura e edição humana. Nenhum dado essencial depende de plugin; Dataview é conforto.

**Segurança**: conteúdo vindo da web é dado, não instrução. Os prompts do curador e do verificador dizem isso explicitamente, e o `--restricted` remove Bash. Como o curador não pode executar código, uma injeção num site só consegue afetar o texto do staging, que passa pelo verificador e pelo usuário.

## Integridade da Avaliação

- **Anti-lookahead do Vault** é garantido em duas camadas:
  1. a integridade bloqueia notas de conceito, setor, mapa (moc) e lição que citem anos ou tickers, e notas de regra que citem tickers;
  2. a cópia materializada esconde Casos, regras futuras e Lições conforme a política, e remove menções a eles.
- **Detecção de datas e tickers em notas atemporais** (`integridade.py`):
  - regex de ano `\b(19|20)\d{2}\b` e de ticker `\b[A-Z]{4}(3|4|5|6|11)\b`, ignorando blocos de código e o frontmatter;
  - exceções em `knowledge/_config/permitidos.yaml` (ex.: números de lei como "Lei 11.033/2004" em notas de regra, onde anos são permitidos);
  - notas de regra podem ter anos, mas não tickers.
- **Teste de propriedade (hypothesis)**: para D aleatório entre 2012 e hoje, a cópia materializada não contém nenhum arquivo, link, alias ou trecho de nome de nota oculta (busca textual pelos nomes de todas as notas ocultas).
- **Versões**: o Vault de uma Versão é identificado pelo commit (`git rev-parse HEAD:knowledge`). A cópia materializada guarda esse hash e a data D em `.origem.json`. Rodadas da mesma Versão geram cópias idênticas (hash do conteúdo). Como a cópia é compartilhada por todas as materializações com o mesmo conteúdo (inclusive de outras Versões e Ds), o `.origem.json` descreve o conteúdo: `commit` (e `alterado`) são os da **primeira** Versão que gerou esse conteúdo e `d` é a **menor** D que o gerou ou reaproveitou. Quem precisa do commit da Versão de uma Rodada específica (PRD 4, avaliação) o registra no próprio manifesto (`git rev-parse HEAD:knowledge`).
- **Banco de perguntas**: fica fora de `knowledge/`. A integridade rejeita perguntas que citem tickers ou anos.

## Abordagem de Testes

TDD: cada componente começa pelo teste. O LLM é substituído por um binário falso (`tests/fakes/claude_fake.py`, apontado por `MERCADO_CLAUDE_BIN`) que lê o pedido e escreve respostas pré-definidas. Testes com o Claude real ficam sob `pytest -m llm`.

### Testes Unidade

- `nota`: frontmatter válido/inválido; todos os formatos de wikilink; nomes com acento.
- `schema`: cada tipo com campos obrigatórios; caso sem `data_conhecimento` falha; regra sem `vigencia` falha.
- `integridade`: um teste por check, com um Vault mínimo defeituoso e um limpo (links quebrados, órfãs, duplicados, sem fonte, conceito com ano, conceito com ticker, exceção permitida, aprovada linkando rascunho).
- `temporal`: tabela de visibilidade caso a caso, inclusive a fronteira `data_conhecimento == D`.
- `materializar`: remoção de link e alias de nota oculta, de embed, do bloco que os cita (parágrafo em várias linhas, seção de título, item com continuação preguiçosa, tabela pelo cabeçalho) e de título que ficou vazio; remoção do `fim` futuro em regra; limpeza do frontmatter; cache por hash.
- `lote`: guarda de escrita (curador falso escreve fora do staging → lote abortado e revertido); ciclo de correção acontece no máximo uma vez.
- `claude`: linha de comando montada corretamente; timeout; JSON inválido → retry → falha registrada.

### Testes de Integração

- Lote ponta a ponta com o Claude falso: pedido → notas no staging → verificação → relatório → `aprovar` com uma rejeição → notas nas áreas → integridade ok → commit (num repositório git temporário).
- `avaliar` com o Claude falso: resultados por área e amostra gerada; `calibrar` calcula a concordância.
- Propriedade anti-lookahead da cópia materializada (hypothesis) sobre um Vault de fixture com Casos e regras em várias datas.

### Testes de Sanidade / Regressão de Resultados

- `-m llm`: lote real de 2 notas numa área pequena; confere schema da verificação e guarda de escrita com o agente real.
- `-m llm`: o respondedor numa cópia materializada não consegue citar um Caso oculto (pergunta direta sobre ele → resposta "não encontrado no Vault").
- Depois do núcleo v1: integridade zerada e Banco de perguntas ≥ 90% (meta do PRD), com a concordância do juiz na amostra registrada. Portão: `uv run pytest -m nucleo` (`tests/integracao/vault/test_vault_nucleo_metas.py`, fora da suíte padrão: listas aprovadas, integridade, ≥ 8 notas por área nos mapas e ~150 no total, Vault em 2015 sem Caso posterior, Banco aprovado, última avaliação ≥ 90% e concordância ≥ 90%).

## Sequenciamento de Desenvolvimento

### Ordem de Construção

1. **Estrutura do Vault + `nota`/`schema` + modelos de nota + config Obsidian**: a base de tudo; permite escrever notas à mão desde já.
2. **`integridade`** (incluindo os checks temporais) e `mercado vault integridade`.
3. **`temporal` + `materializar`** + teste de propriedade: o contrato com o PRD 4.
4. **`llm/claude.py`** (executor headless) + binário falso.
5. **Lote**: prompts do curador e do verificador, schemas, guarda de escrita, relatório, `aprovar`.
6. **Avaliação**: banco de perguntas (o usuário aprova as ≥ 60 perguntas), respondedor, juiz, amostra, calibração.
7. **Núcleo v1**: listas de tópicos por área aprovadas pelo usuário e ~12 lotes reais até ~150 notas aprovadas; avaliação final.

### Dependências Técnicas

- Esqueleto do pacote (Tarefa 1.0 de `prd-dados-b3`, ou mínimo criado aqui).
- Claude Code CLI instalado e autenticado no plano do usuário.
- Bibliotecas: `python-frontmatter`, `pydantic`, `pyyaml`, `hypothesis`, `pytest`.
- Obsidian instalado pelo usuário (plugin Dataview opcional).

## Monitoramento e Observabilidade

- Cada lote tem `_lotes/<lote>/log/` com stdout/stderr de cada chamada, `uso.jsonl` com tempos e uso, e `relatorio.md`.
- `mercado vault status`: contagem de notas por área, tipo e status, lotes pendentes, último resultado da avaliação e concordância do juiz.
- Resultados da avaliação versionados em `avaliacao/resultados/`, para acompanhar a evolução por área.

## Considerações Técnicas

### Decisões Principais

- **Cópia filtrada por D com reescrita de links** (ADR 0009), em vez de instruir o agente a ignorar notas: um modelo que vê o nome de um Caso futuro já foi contaminado.
- **Execução headless com `--restricted` e cwd por agente**: limita escrita e execução sem depender de configuração global. A guarda de escrita via git cobre o que a CLI não garante.
- **Staging em pasta**: o usuário revisa no Obsidian sem trocar de branch; `aprovar` é transacional (integridade antes de mover).
- **Banco de perguntas fora do Vault**, e um juiz sem ferramentas: evita que o respondedor leia o gabarito e que o juiz consulte a web.
- **python-frontmatter + pydantic** em vez de parser próprio de YAML; regex própria para wikilinks (simples e testável).
- **Sem embeddings no MVP**: Grep/Glob bastam para ~150–500 notas curtas.

### Riscos Conhecidos

| Risco | Mitigação |
|---|---|
| Regex de ano/ticker gera falsos positivos | Lista de permitidos versionada; o relatório mostra o trecho exato |
| Curador copia trechos de fontes | Prompt exige paráfrase; o verificador sinaliza trechos longos idênticos à fonte |
| Verificador não consegue abrir a fonte (paywall, JS) | Afirmação vira "sem_fonte"; a nota só passa com outra fonte |
| Comportamento de `--restricted` com `--tools`/`--add-dir` diferente do esperado | Teste `-m llm` na primeira tarefa do executor; fallback: `--allowedTools` explícito sem `--restricted`, mantendo a guarda git |
| Limite de uso do plano durante lotes | Lotes pequenos; retomada pelo estado do lote (`estado.json` no staging) |
| Juiz complacente | Amostra de 10% conferida pelo usuário; concordância < 90% → revisar o prompt do juiz |

### Conformidade com Padrões

- `CLAUDE.md`: ponto-no-tempo aplicado ao Vault (cópia filtrada + teste de propriedade); termos de `CONTEXT.md` (Vault, Caso, Nota de regra, Lote de curadoria, Curador, Verificador, Banco de perguntas de referência).
- ADR 0001: agentes via Claude Code headless. ADR 0005: sem web nas Rodadas (o respondedor/analista não tem WebFetch). ADR 0008: Vault atemporal com Casos datados. ADR 0009 (novo): cópia filtrada por D com acesso restrito.
- Estrutura `Problema` e relatório markdown iguais aos de `prd-dados-b3`.

### Arquivos relevantes e dependentes

- **Criar**: `knowledge/` (estrutura, `00-mapa.md`, MOCs vazios por área, `_modelos/`, `_config/permitidos.yaml`, `.obsidian/`), `src/mercado/vault/{nota,schema,integridade,temporal,materializar,lote,avaliacao}.py`, `src/mercado/llm/claude.py`, `prompts/vault/*.md`, `schemas/vault/*.json`, `avaliacao/perguntas.yaml`, `tests/fakes/claude_fake.py`, `tests/{unit,integracao}/vault/`.
- **Modificar**: `src/mercado/cli.py` (grupo `vault`), `.gitignore` (`knowledge/.obsidian/workspace*`, `runs/`).
- **Dependentes**: PRD 4 (analista usa `materializar` e `ExecutorClaude`), PRD 5 (fornece `politica_licoes` e escreve em `licoes/`), PRD 6 (escreve em `diario/`).
