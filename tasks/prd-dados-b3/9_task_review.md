# Review: Task 9 - Atualização incremental, carga real e testes de rede (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-11
**Task file**: 9_task.md
**Status**: APPROVED WITH OBSERVATIONS

## Resumo

Rodada 4. A rodada 3 aprovou com observações e listou quatro menores (n1–n4). Conferi os quatro e todos foram
fechados (tabela abaixo). Revisei de novo o diff inteiro do working tree: 23 arquivos alterados e 14 novos. Li o
contexto completo de `orquestrador.py` (555 l.) e de `cli.py` (trecho `dados`), além das mudanças em `raw/armazem.py`,
`raw/http.py`, `derivados/opcoes_gregas.py`, `fontes/b3_proventos*.py`, `regras/correcoes.py`, `config.py`, da
documentação e dos testes novos.

O n2 foi a mudança estrutural da rodada e ficou melhor que a correção sugerida. `desde_da_base(cfg)` saiu, e
`Pedido.desde: date | None` passou a ser resolvido uma única vez em `Contexto.__post_init__` por
`desde_do_calendario(self.calendario_ou_none())`, sobre o mesmo calendário em cache que as etapas usam. O log de
início foi para `executar_carga`, já com o `desde` efetivo. Feriados e calendário agora são lidos uma vez cada.

A Approval Bar thermo-nuclear está atendida:
- nenhuma regressão estrutural;
- nenhum arquivo perto de 1k linhas (`orquestrador.py` 555, `cli.py` 521, `b3_proventos.py` 769, `armazem.py` 515);
- nenhuma ramificação ad hoc em fluxo compartilhado;
- nenhum wrapper ou cast desnecessário;
- lógica no layer canônico: regra de correção em `mercado.regras`, "resposta definitiva" em `raw.http`, filtro do
  manifesto no `Armazem`.

Restam três menores novos, de limpeza, nenhum bloqueante.

**A aprovação cobre a entrega de código e testes.** O critério de sucesso "base real apta" continua não atingido:
`data/estado.json` tem `apta=false`, carga `20261011T012826Z`, Yahoo 91,9% < 98%. A causa são eventos em ações
ausentes na B3 (PRIO3 2019, SBSP3 2013, WEGE3 2013/2015, UGPA3 2021). Isso depende de decisão do usuário
(PENDENCIAS #9), e a task deve continuar `blocked`.

### Menores da rodada 3: conferência

| Item | Situação | Onde foi conferido |
|---|---|---|
| n1 metadado `fonte` do YAML | ✅ fechado | `correcoes_proventos.yaml:10` `fonte: b3_proventos`; a procedência foi para o comentário do cabeçalho; `_ArquivoCorrecoes.fonte: Literal["b3_proventos"]` (`regras/correcoes.py:57`), com teste de recusa |
| n2 feriados/calendário lidos duas vezes | ✅ fechado | `orquestrador.py:97,113-116,288-294,347-357`; grep sem `desde_da_base` em `src`/`tests` |
| n3 teste de ajuda por identidade de objeto | ✅ fechado | `test_atualizar.py:169-181`: compara o `--help` dos dois comandos via `CliRunner` e confere a lista `orq.NOMES` |
| n4 percentual desatualizado | ✅ fechado | `9_task_verification.md:23` cita 91,9% (carga `20261011T011922Z`) |

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/orquestrador.py` (novo, 555 l.) | ✅ | — |
| `src/mercado/cli.py` (521 l.) | ✅ | o1 |
| `src/mercado/raw/http.py`, `src/mercado/raw/armazem.py` | ✅ | — |
| `src/mercado/derivados/opcoes_gregas.py` | ✅ | — |
| `src/mercado/fontes/b3_proventos.py`, `src/mercado/fontes/b3_proventos_brutos.py` | ✅ | — |
| `src/mercado/regras/correcoes.py` (novo), `config/regras/correcoes_proventos.yaml` (novo) | ✅ | — |
| `src/mercado/config.py`, `config/dados.yaml`, `src/mercado/regras/__init__.py`, `.gitignore` | ✅ | — |
| `tests/unit/test_orquestrador.py`, `tests/integracao/test_atualizar.py` (novos) | ✅ | o3 |
| `tests/rede/test_pontos_a_validar_rede.py` (novo) | ⚠️ | 1 falha conhecida (Yahoo, decisão do usuário) |
| `tests/unit/{test_cli,test_config}.py`, `tests/unit/raw/test_armazem.py`, `tests/unit/derivados/test_gregas_pipeline.py`, `tests/unit/fontes/test_b3_proventos.py`, `tests/integracao/test_proventos_precos_ajustados.py`, `tests/rede/test_b3_json_rede.py`, fixtures `ABEV_*` | ✅ | — |
| `tasks/prd-dados-b3/{9_task,9_task_verification,tasks,techspec}.md`, `memory/*`, `tasks/PENDENCIAS.md` | ✅ | o2 |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **o1: o fim de `qualidade` ficou como cópia do fim de `_executar_carga`, e `_OPCAO_YAHOO` não foi reaproveitada**
  (`src/mercado/cli.py:137-141,150` × `:210-215`; `:88-90` × `:185-190`).
  - A task criou `_OPCAO_YAHOO`, mas `qualidade` continua com o mesmo texto de ajuda escrito inline.
  - O bloco de saída também está repetido nos dois comandos: filtrar críticos, `formatar_texto`, a linha
    "base apta / base NÃO apta (último pregão …); relatório em …" e `typer.Exit(codigo_de_saida(estado))`.
  - É pequeno, mas é exatamente a regra "o fim de `carregar`/`atualizar` é igual a `mercado dados qualidade`" (9.7)
    mantida em dois lugares: uma mudança de texto ou de código de saída precisa ser feita duas vezes.
  - *Correção*: usar `conferir_yahoo: Annotated[bool, _OPCAO_YAHOO] = True` em `qualidade` e extrair o fim para um
    helper, chamado pelos dois comandos (a mensagem do pregão ausente fica só em `_executar_carga`, antes do `Exit`):

    ```python
    def _imprimir_qualidade(resultado: ResultadoQualidade, estado: Estado, relatorio: Path) -> None:
        criticos = [p for p in resultado.problemas if p.severidade is Severidade.CRITICO]
        if criticos:
            typer.echo(formatar_texto(criticos), nl=False)
        situacao = "base apta" if estado.apta else "base NÃO apta"
        typer.echo(f"{situacao} (último pregão {estado.ultimo_pregao or 'nenhum'}); relatório em {relatorio}")
    ```

- **o2: a memória do PRD cita uma função que não existe mais** (`tasks/prd-dados-b3/memory/MEMORY.md:21`).
  - A linha "Orquestração (9.0)" diz "`atualizar` começa em `desde_da_base`", mas a função foi removida no n2.
  - `MEMORY.md` é o que as próximas tasks leem primeiro, então uma referência morta engana quem vier depois.
  - `memory/task_9.md:93` tem o mesmo texto, mas lá é histórico e a linha 130 registra a remoção; pode ficar.
  - *Correção*: trocar por "`atualizar` começa em `Contexto.desde` (`Pedido.desde` None → `desde_do_calendario`:
    1º/jan do ano do primeiro pregão gravado)".

- **o3: falta um teste direto de `atualizar_gregas` com pregão já gravado no ano anterior**
  (`src/mercado/derivados/opcoes_gregas.py:413-424`).
  - Os testes existentes cobrem a equivalência com a carga completa por sha256 e o caso "nada novo" por `mtime`.
  - Não há caso em que o último pregão gravado está em dezembro de um ano e os pregões novos já estão em janeiro do
    ano seguinte.
  - Nesse caso, `pregoes_por_ano` só tem o ano novo e `preservar_resto_do_ano` encontra a partição ainda
    inexistente. Pela leitura, o comportamento está correto, mas é justamente a fronteira que o modo incremental
    introduz.
  - *Correção*: um teste parametrizado no `test_gregas_pipeline.py` com o último pregão em 30/12 e `ate` em 05/01.
    Ele deve conferir que a partição do ano anterior fica byte a byte igual e que a nova é igual à de
    `carregar_gregas` para o mesmo intervalo.

## ✅ Pontos positivos

- O n2 foi resolvido apagando um conceito (`desde_da_base`) em vez de passar parâmetros adiante. O início efetivo
  agora tem uma única fonte, o calendário em cache do `Contexto`, e o log mostra o valor resolvido.
- `Armazem.ultimos_ok` passou a filtrar no DuckDB (`QUALIFY row_number()` por caminho, com prefixo do endpoint), e
  `conferir_integridade` reaproveita esse método. O índice `downloads_caminho` vem com o motivo do desenho (o ART só
  é usado com igualdade em uma coluna). Isso fecha o follow-up m8 da 4.0 sem duplicar SQL.
- `RelatoCotahist`/`PregaoAusente` e `raw.http.resposta_definitiva` mantêm "transitório" num lugar só
  (`_STATUS_TRANSITORIOS`), e `status_http` fica só em memória, sem mudar o schema do manifesto.
- Lista de correções versionada em `mercado.regras` e validada (ISIN, `TIPOS`, chave única, `extra="forbid"`,
  `Literal` da fonte). O que ela ignora aparece no relatório (`provento_corrigido`), então nada some em silêncio.
- Testes fortes:
  - COTAHIST real servido com 404 × 503;
  - idempotência e retomada conferidas por hash dos Parquets;
  - os três códigos de saída e o 130 do Ctrl+C, com o estado inalterado;
  - `hoje` fora de `feriados.yaml` não levanta depois de gravado o estado.
- Pendências honestas e acionáveis em `PENDENCIAS.md`: código de saída do "não publicado", custo diário em disco,
  limite do ENET, gregas incrementais diante de provento tardio e a suposição do 404 da B3, com o comando para
  conferir.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ (gregas de D só de `BaseEm(D)`; `cnpjs_do_universo` lê via `BaseEm`; correções são regra versionada, não dado futuro) |
| Techspec e ADRs | ⚠️ (código de saída do "pregão não publicado" interpretado e registrado como pendência; critério "apta" aguardando decisão do usuário) |
| Qualidade estrutural (thermo-nuclear) | ✅ (o1 menor) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ (YAML com `safe_load` + pydantic; nenhuma credencial; downloads pelo `Armazem`) |
| Testes | ✅ offline / ⚠️ `-m rede` com 1 falha conhecida (Yahoo, PENDENCIAS #9); o3 menor |

## Verificações executadas

- `uv run pytest -q` → **1705 passed, 35 deselected** em 368 s (rodada 3: 1704).
- `uv run ruff check .` → All checks passed.
- `uv run mypy src` → Success: no issues found in 82 source files.
- `-m rede` não foi rodado pelo revisor. A verificação da task registra 19 passed / 1 failed; a falha é o limiar do
  Yahoo, decisão reservada ao usuário.
- O recálculo das gregas iniciado na rodada 3 terminou: `data/logs/carga_task9_review_gregas.out` acaba em "base NÃO
  apta (último pregão 2026-10-09)", com o crítico `divergencia_yahoo` como único problema; `data/estado.json` tem
  `apta=false`, carga `20261011T012826Z`.
- Conferido por grep: nenhum `desde_da_base` em `src`/`tests`; a única referência viva está em `MEMORY.md:21` (o2).

## Recomendações

1. o1–o3 são limpezas pequenas, sem mudança de comportamento; podem ir numa próxima passada ou junto com a
   retomada da task depois da decisão do usuário.
2. Rodar `uv run pytest -m rede -q` agora que o recálculo das gregas terminou, para confirmar 19/1 sobre a base final.
3. Manter a task `blocked` até a decisão em PENDENCIAS #9:
   - fonte complementar ou item "incluir" na lista de correções para os eventos em ações;
   - tolerância da conferência com o Yahoo;
   - código de saída do "pregão não publicado".

## Veredito

**APPROVED WITH OBSERVATIONS.** Não há problemas críticos nem maiores. Os quatro menores da rodada 3 foram fechados,
e o n2 foi resolvido apagando um conceito. A Approval Bar thermo-nuclear está atendida, e restam três menores
(o1–o3). A aprovação vale para a entrega de código e testes. O critério de sucesso "base real apta" segue pendente
de decisão do usuário (PENDENCIAS #9), e a task permanece `blocked`.
