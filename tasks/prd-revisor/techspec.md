# Tech Spec — Revisor e Ciclo de melhoria (`prd-revisor`)

## Resumo Executivo

O pacote `mercado.revisor` implementa o Ciclo de melhoria como uma **máquina de estados persistida** em Python. O LLM entra em um único ponto por iteração: o revisor (Opus, esforço alto) roda via `claude -p --restricted` num workspace montado só com o que o Split permite. O workspace contém um "raio-X" estatístico do Treino pré-calculado em Python, uma amostra estratificada de ~30 trades com Decisões e Snapshots, as métricas agregadas da Validação, a Linhagem e os arquivos da Versão vigente.

O revisor devolve um **Plano de mudanças** em JSON validado por schema. O Python aplica o plano:

- valida os limites de risco definidos pelo usuário;
- edita o prompt por seções;
- escreve ou retira Lições, com a evidência num arquivo separado que a materialização do Vault exclui;
- registra Propostas e Pedidos de curadoria;
- cria e congela a Versão nova (PRD 4).

A avaliação reusa as Rodadas do PRD 4. A seleção estatística (critério de Promoção, Sharpe deflacionado, bootstrap pareado, contagem de tentativas) e o Teste periódico ficam num módulo puro e testável. O isolamento de Splits é garantido por uma lista de permissões na montagem do workspace e verificado por teste.

## Arquitetura do Sistema

### Visão Geral dos Componentes

Todos os componentes são novos. Reusa `rodada` e `analista.versao` (PRD 4), `vault.integridade`/`materializar` (PRD 2), `backtest.metricas`/`relatorio` (PRD 3) e `llm.ExecutorClaude` (PRD 2).

| Componente | Responsabilidade |
|---|---|
| `revisor/raiox.py` | Estatísticas do Treino por instrumento, convicção, prazo, motivo de saída, regime (tendência e volatilidade do IBOV, ciclo da Selic), setor; MFE/MAE; calibração da convicção; taxa de "alvo antes do stop"; Teses que violaram a própria invalidação; overtrading (frequência vs resultado) → `raiox.md` + `raiox.json` |
| `revisor/amostra.py` | Amostra estratificada (10 piores, 10 melhores, 10 aleatórios com semente) de trades do Treino, com `decisao.md`, Snapshot extraído e notas lidas |
| `revisor/workspace.py` | Monta `ws/` por **lista de permissões**: `raiox/`, `amostra/`, `validacao/metricas.json` (agregado), `linhagem.md`, `versao/` (prompt, versao.yaml, risco.yaml), `vault/` (cópia atual completa, sem Casos), `limites.yaml`, `LEIA-ME.md` |
| `revisor/plano.py` | Modelo pydantic + `schemas/plano_mudancas.v1.json`; validação semântica (≤ 3 mudanças, cada uma com padrão de erro, hipótese e tipo; parâmetros dentro de `limites_revisor.yaml`; Lições atemporais; seções de prompt existentes) |
| `revisor/aplicar.py` | Aplica o plano: edita seções do prompt; Lições em `knowledge/licoes/<id>.md` + evidência em `knowledge/licoes/_evidencia/<id>.json`; parâmetros em `risco.yaml`; Propostas em `propostas/<id>.md`; Pedidos em `propostas/curadoria/<id>.md`; integridade do Vault; `versao nova` + `congelar` |
| `revisor/selecao.py` | Puro: critério de candidata e de Promoção, Sharpe deflacionado (Bailey & López de Prado), bootstrap pareado dos retornos diários (vigente vs candidata, mesmas datas), contagem de tentativas por Validação, regra de alerta do Teste |
| `revisor/ciclo.py` | Máquina de estados: `DIAGNOSTICO → PLANO → VERSAO → AVALIACAO_AMOSTRADA → [COMPLETA → PROMOCAO] → (TESTE?) → PROXIMA/PARADA`; persistência em `ciclos/<id>/estado.json`; condições de parada; retomada |
| `revisor/linhagem.py` | `versoes/linhagem.jsonl` (append-only) + `linhagem.md` gerado |
| `revisor/relatorio.py` | `ciclos/<id>/relatorio.md`: iterações, diagnósticos, mudanças, resultados, Propostas e Pedidos pendentes, alertas, custo |
| `prompts/revisor/revisor.md` | Prompt de sistema do revisor (categorias de erro, regras das mudanças, formato das Lições, uso do raio-X) |
| `config/limites_revisor.yaml` | Tetos e pisos que o revisor não pode ultrapassar (risco por operação, prêmio, tetos de exposição, modelo e esforço permitidos ao analista); editável só pelo usuário |
| `cli.py` | Grupo `mercado ciclo …` e `mercado proposta …` |

**Fluxo de uma iteração**

```
Versão vigente vK + Rodada amostrada Treino (PRD 4)
  └─► raiox + amostra ──► workspace (lista de permissões) ──► claude -p revisor ──► plano.json
        └─► validar plano ──(erro)──► nova tentativa 1×
              └─► aplicar ──► vK+1 (congelada) ──► Rodadas amostradas Treino + Validação
                    └─► selecao: candidata? ──► Rodada completa nomeada+anon ──► Promoção?
                          └─► Teste a cada 5 Promoções (resultado só para o usuário)
```

## Design de Implementação

### Interfaces Principais

```python
class Mudanca(BaseModel):
    tipo: Literal["prompt", "licao_nova", "licao_retirar", "parametro", "proposta"]
    padrao_erro: str; evidencia: list[str]          # ids de trades/Decisões do Treino
    hipotese: str; efeito_esperado: str
    alvo: str                                       # seção do prompt, id da Lição, nome do parâmetro
    conteudo: str | float | dict | None

class PlanoMudancas(BaseModel):                    # schemas/plano_mudancas.v1.json
    diagnostico: str; categorias: list[CategoriaErro]
    mudancas: list[Mudanca] = Field(max_length=3)   # vazio = "nenhuma mudança"
    pedidos_curadoria: list[PedidoCuradoria] = []
    hipoteses_descartadas: list[str] = []           # consultou a Linhagem

# revisor/selecao.py (puro; cada função aceita a sua seção de config/ciclo.yaml, padrão = a do projeto)
def sharpe_comparavel(m: Metricas) -> float: ...     # Métrica-alvo com indefinida = 0
def criterio_candidata(cand: Metricas, vig: Metricas, cfg: CfgSelecao | None = None) -> Veredito: ...
def criterio_promocao(completa_nom: Metricas, completa_anon: Metricas, vig: Metricas,
                      cfg: CfgSelecao | None = None) -> Veredito: ...
def sharpe_deflacionado(sr: float, n_tentativas: int, var_sr_tentativas: float,
                        n_obs: int, assimetria: float, curtose: float) -> float: ...
def sharpe_deflacionado_da_rodada(excesso: Serie, contagem: ContagemTentativas) -> float: ...
def bootstrap_pareado(r_cand: Serie, r_vig: Serie,
                      cfg: CfgBootstrap | None = None) -> IntervaloConfianca: ...  # n=5000, semente=0 no ciclo.yaml
def excesso_diario(patrimonio: pl.DataFrame) -> Serie: ...
def excessos_pareados(cand: pl.DataFrame, vig: pl.DataFrame) -> tuple[Serie, Serie]: ...
def teste_devido(promocoes: int, cfg: CfgTeste | None = None) -> bool: ...
def alerta_teste(teste: Metricas, validacao: Metricas, cfg: CfgTeste | None = None) -> AlertaTeste: ...

# revisor/contador.py (validacao/contador.json; com estado e disco)
class ContagemTentativas(ModeloRevisor):          # carga_id, sharpes, limite; tentativas/variancia/alerta derivados
    ...
def registrar_tentativa(contador: ContadorValidacao, carga_id: str, versao: str, sharpe: float) -> ContadorValidacao: ...
def contagem(contador: ContadorValidacao, carga_id: str, cfg: CfgTentativas | None = None) -> ContagemTentativas: ...
def ler_contador(caminho: Path) -> ContadorValidacao: ...
def gravar_contador(contador: ContadorValidacao, caminho: Path) -> Path: ...
def registrar_na_validacao(*, caminho: Path = ARQUIVO_CONTADOR, carga_id: str, versao: str, sharpe: float,
                           cfg: CfgTentativas | None = None) -> ContagemTentativas: ...
```

> Assinaturas reais da Tarefa 1.0 (desvios justificados em `memory/task_1.md`, "Pronto para Proxima Execucao"): os
> parâmetros do bootstrap (5000 reamostragens, semente 0) e dos critérios vêm de `config/ciclo.yaml` via `cfg`; o
> contador de tentativas ficou em `revisor/contador.py`, separado de `selecao.py` (puro). Modelos do pacote herdam
> `revisor.modelos.ModeloRevisor` (congelado, sem extras).

> Tarefa 2.0 (desvios em `memory/task_2.md`): o raio-X e a amostra leem a Rodada por `revisor/treino.py`
> (`ler_treino(pasta)`: só a visão `backtest/revisor/` do Treino concluído; outro Split → `RodadaForaDoTreino`) e o
> regime/setor de cada Data por `revisor/regimes.py` (`BaseEm(D)` só com `indices`, `macro`, `empresas`). Cada trade
> é ligado uma vez, na leitura, à Decisão de entrada, à operação nova e às revisões (`treino.TradeDoTreino`; um trade
> se identifica por id da Tese **e** instrumento, porque o objeto entregue num exercício leva o id da estrutura; o id
> é lido por `analista.conversao.ler_id_tese_nova`, o inverso de `id_tese_nova`).
> Entradas: `raiox.gravar_raiox(pasta, destino, *, cfg_dados, ciclo=None) -> RaioX` (`raiox.json` + `raiox.md`,
> trocados juntos de forma atômica; `parametros` = `ciclo.versao`) e
> `amostra.gravar_amostra(pasta, destino, *, ciclo=None) -> Amostra` (`amostra.json`, `amostra.md`, `trades/`,
> `decisoes/<D>/` com o Snapshot extraído); `ciclo` é o `CfgCiclo` (padrão: `config/ciclo.yaml`, seções `raiox` e
> `amostra`). "Invalidação ocorreu e a posição não foi fechada" = stop afrouxado numa revisão **e** o preço rompeu o
> stop original com a posição aberta (ação: `mae` além do stop original / preço de entrada); afrouxado sem rompimento
> (ou sem como medir, como numa estrutura) vai à parte como "stop afrouxado preventivamente". O texto da invalidação
> é livre e fica para o revisor julgar pela amostra. A Rodada de Treino dos testes (`tests/fixtures/rodada_treino.py`)
> é gravada direto pelo Claude falso, sem `--reusar-decisoes` (o falso já é determinístico).

**Seções do prompt**: o `prompt.md` do analista tem seções marcadas `<!-- secao: <id> -->` (exigência para a v001 na tarefa 8.0 do PRD 4). O revisor só substitui ou adiciona seções inteiras por id, o que mantém os diffs legíveis e evita corromper o resto do prompt.

### Modelos de Dados

- `ciclos/<id>/estado.json`: estado da máquina, iteração, Versão vigente, Versão em avaliação, condições de parada atingidas.
- `ciclos/<id>/iter-<n>/`: `ws/` (efêmero, fora do git), `plano.json`, `plano.md`, `uso.json`, Rodadas referenciadas.
- `versoes/linhagem.jsonl` (uma linha por Versão): `{versao, mae, mudancas[], metricas_treino, metricas_validacao, metricas_completa?, sharpe_deflacionado, tentativas_na_validacao, decisao, motivo, custo}`.
- `knowledge/licoes/<id>.md`: frontmatter tipo `licao` (PRD 2) com `versao_origem` e `conceitos` (links) e texto atemporal. `knowledge/licoes/_evidencia/<id>.json` guarda Rodada, Split, período e ids de trades. A pasta `_evidencia/` é excluída pela materialização, por regra explícita no `materializar` (ajuste no PRD 2).
- `propostas/<id>.md`: status `pendente|aprovada|recusada|implementada`, motivação, evidência, mudança desejada.
- `validacao/contador.json`: Versões avaliadas por `(split=validacao, carga_id)`, com Sharpe de cada uma (usado na variância do Sharpe deflacionado).
- `teste/<id>/` (fora do workspace de qualquer agente): resultados do Teste periódico, mostrados só no relatório ao usuário.

### Interfaces de Linha de Comando e Agentes

| Comando | Comportamento |
|---|---|
| `mercado ciclo iniciar [--teto 5] [--estagnacao 4]` | Inicia a partir da Versão vigente (exige Rodada amostrada de Treino e Validação dela, ou as roda antes) |
| `mercado ciclo retomar <id>` / `status [<id>]` | Retomada e estado |
| `mercado proposta listar` / `aprovar <id>` / `recusar <id> [--motivo]` | Gestão de Propostas. Aprovar não implementa; marca para uma sessão de implementação |
| `mercado versao vigente [--definir vNNN]` | Mostra ou volta a Versão vigente (decisão do usuário após alerta do Teste) |
| `mercado ciclo linhagem` | Gera `linhagem.md` e o comparativo de Versões (dashboard do PRD 3) |

**Agente revisor**: `claude -p --restricted --tools Read,Glob,Grep --model opus --effort high --append-system-prompt-file prompts/revisor/revisor.md --output-format json --json-schema schemas/plano_mudancas.v1.json`, com cwd = `ws/`. Timeout de 40 min; uma nova tentativa com os erros de validação; limite de uso → estado `pausado`.

## Pontos de Integração

- **PRD 4**: `rodada.rodar(versao, split, tipo, anon)`, `analista.versao.nova/congelar`, exportação `revisor/` das Rodadas (só Treino com detalhe). Rodadas completas disparadas pelo próprio Ciclo (Promoção automática, ADR 0013).
- **PRD 3**: métricas da Rodada (retornos diários para o bootstrap e o Sharpe deflacionado), dashboard comparativo, `config/backtest.yaml` (cópia em `risco.yaml` da Versão).
- **PRD 2**: integridade do Vault (Lições atemporais), `materializar` (excluir `licoes/_evidencia/`), executor headless.
- **Claude Code CLI**: só o revisor (Opus) e, via PRD 4, o analista.

## Integridade da Avaliação

- **Isolamento de Splits por construção**: `workspace.py` copia apenas os caminhos de uma lista de permissões. Teste automatizado: depois de rodar Rodadas de Treino, Validação e Teste no brinquedo, o workspace não contém nenhum arquivo cujo caminho ou conteúdo identifique a Validação (exceto `validacao/metricas.json` agregado) nem o Teste (busca por ids de Rodada, datas do período e marcadores injetados nas Rodadas de Validação e Teste).
- **Revisor sem web e sem repositório**: `--restricted`, só leitura, cwd no workspace; guarda de escrita (PRD 2).
- **Lições**: a integridade do Vault aplica a regra atemporal ao tipo `licao`. A evidência fica em `_evidencia/`, excluída da cópia do analista (teste no PRD 2 ampliado).
- **Seleção**:
  - candidata exige ΔSharpe ≥ 0,10 e DD ≤ 20% na Validação amostrada;
  - Promoção exige o mesmo na Rodada completa nomeada.
  - **Informativos** (não bloqueiam, por decisão de Promoção automática com critério fixo): o bootstrap pareado (IC de 90% do ΔSharpe) e o Sharpe deflacionado, ambos reportados; se o par anonimizado divergir muito, a contaminação é destacada no relatório.
- **Contador de tentativas**: incrementado em toda Rodada amostrada de Validação de uma Versão nova. Alerta acima de 30. Reiniciado só se a `carga_id` mudar (nova base → Rodadas da vigente refeitas).
- **Teste**: a cada 5 Promoções, Rodada amostrada no Teste com `--incluir-teste`, gravada em `teste/`, nunca em `runs/` exportável. Se Sharpe_teste < 0,5 × Sharpe_validação ou DD > 20%, o estado vira `pausado_alerta_teste`.

## Abordagem de Testes

TDD com o Claude falso (roteiros de Planos válidos, inválidos, vazios e com parâmetros fora do limite) e o mercado de brinquedo/base sintética dos PRDs 3 e 4 com Rodadas pré-gravadas (`--reusar-decisoes`) para não depender do LLM.

### Testes Unidade

- `raiox`: cada estatística em trades sintéticos de resultado conhecido; calibração da convicção.
- `amostra`: estratificação determinística com semente; só do Treino.
- `plano`: schema; > 3 mudanças rejeitado; parâmetro fora do limite rejeitado; Lição com ticker/ano rejeitada; seção inexistente rejeitada.
- `aplicar`: edição de seção do prompt; Lição + evidência nos lugares certos; parâmetro em `risco.yaml`; Proposta e Pedido criados; Versão congelada com Vault íntegro.
- `selecao`: critérios em casos de fronteira (+0,09, +0,10, DD 20,1%); Sharpe deflacionado contra exemplo publicado (Bailey & López de Prado); bootstrap com semente; contador; regra de alerta do Teste.
- `ciclo`: cada transição da máquina de estados; cada condição de parada.
- `linhagem`: append-only e geração do markdown.

### Testes de Integração

- Ciclo de ponta a ponta com o Claude falso e Rodadas reaproveitadas: v001 → v002 candidata → completa → Promoção → parada após Promoção; relatório e linhagem corretos.
- Proposta pendente → parada → `proposta aprovar` → `retomar`.
- Estagnação: 4 iterações sem candidata → parada.
- 5ª Promoção → Teste → queda simulada → `pausado_alerta_teste`.
- **Isolamento de Splits** (teste com marcadores, descrito acima).
- Retomada após processo morto em cada estado.

### Testes de Sanidade / Regressão de Resultados

- `-m llm`: uma iteração real do revisor sobre a Rodada de Treino da v001 (do PRD 4); o plano é válido, as mudanças são ligadas a evidências reais e as Lições passam na integridade.
- Primeira execução real do Ciclo (teto 2) após a linha de base: registrar custo e tempo por iteração no MEMORY.

## Sequenciamento de Desenvolvimento

### Ordem de Construção

1. **`selecao.py`**: puro, base de toda decisão automática; testes de fronteira e Sharpe deflacionado.
2. **`raiox` + `amostra`** sobre Rodadas gravadas.
3. **Plano**: schema, validação, `limites_revisor.yaml`.
4. **`aplicar`** (prompt por seções, Lições + evidência, parâmetros, Propostas, Pedidos) + ajuste no `materializar` para excluir `_evidencia/`.
5. **Workspace com lista de permissões + teste de isolamento.**
6. **Prompt do revisor + chamada** (Claude falso; depois `-m llm`).
7. **Máquina de estados do Ciclo + Linhagem + relatório + comandos de Proposta.**
8. **Teste periódico + alerta + `versao vigente --definir`.**
9. **Execução real**: iteração única, depois Ciclo com teto 2.

### Dependências Técnicas

- PRD 4 concluído até a linha de base (v001 com Rodadas de Treino e Validação), com o prompt seccionado.
- PRD 2: integridade aplicada a Lições e exclusão de `_evidencia/` no `materializar`.
- `numpy`/`scipy` para estatística.

## Monitoramento e Observabilidade

- `mercado ciclo status`: estado, iteração, Versão vigente e em avaliação, tentativas na Validação, custo acumulado, próxima ação.
- `ciclos/<id>/relatorio.md` atualizado a cada transição; alertas (Teste, contagem > 30, contaminação alta) no topo.
- `versoes/linhagem.md` + dashboard comparativo das Versões.
- Uso por chamada do revisor em `iter-<n>/uso.json`; custo das Rodadas agregado do PRD 4.

## Considerações Técnicas

### Decisões Principais

- **Plano em JSON aplicado pelo Python** (escolha do usuário): mudanças verificáveis, limites garantidos em código e diffs pequenos por seção. Rejeitado: o revisor editar arquivos diretamente.
- **Raio-X + amostra estratificada** (escolha do usuário): o Python faz a parte estatística barata e exata, e o LLM faz a interpretação. Classificar todo trade por LLM multiplicaria as chamadas.
- **Máquina de estados persistida**: o Ciclo é longo e interrompível (limite de uso, Propostas). Retomada determinística.
- **Lista de permissões no workspace**: isolamento de Splits garantido por construção e testado com marcadores, sem depender de o revisor "não olhar".
- **Critério de Promoção fixo e estatísticas robustas informativas**: respeita a Promoção automática (ADR 0013) sem mover a régua, e dá ao usuário os sinais de overfitting.

### Riscos Conhecidos

| Risco | Mitigação |
|---|---|
| Revisor propõe mudanças genéricas ou sem ligação com a evidência | Schema exige ids de evidência do Treino; validação confere que existem |
| Lições redundantes ou contraditórias com o Vault | O revisor recebe o Vault atual; a integridade detecta duplicatas de nome; Lições podem ser retiradas |
| Ruído: ΔSharpe +0,10 por acaso | Confirmação na Rodada completa; bootstrap e Sharpe deflacionado reportados; Teste periódico |
| Custo das Rodadas completas automáticas | Estimativa e custo real no relatório; teto de iterações; parada após cada Promoção |
| Mudança na base (`carga_id`) no meio do Ciclo | Ciclo detecta e refaz as Rodadas da vigente antes de comparar |
| Prompt sem seções marcadas | Requisito explícito na v001 (PRD 4, tarefa 8.0); validação recusa planos para prompts sem marcação |

### Conformidade com Padrões

- `CLAUDE.md`: Teste travado (revisor nunca vê; só o usuário vê o Teste periódico); termos canônicos (Ciclo de melhoria, Linhagem, Proposta, Pedido de curadoria, Lição, Promoção, Métrica-alvo).
- ADR 0002 (Splits), 0003 (Métrica-alvo), 0004 (mudanças diretas vs Proposta), 0008/0009 (Vault atemporal e cópia filtrada), 0011 (Rodadas alternadas), 0012 (Lições em todos os Splits), 0013 (Promoção automática com guardas).

### Arquivos relevantes e dependentes

- **Criar**: `src/mercado/revisor/{treino,regimes,raiox,amostra,workspace,plano,aplicar,selecao,ciclo,linhagem,relatorio}.py`, `schemas/plano_mudancas.v1.json`, `prompts/revisor/revisor.md`, `config/limites_revisor.yaml`, `propostas/`, `ciclos/`, `versoes/linhagem.jsonl`, `tests/{unit,integracao}/revisor/`.
- **Modificar**: `src/mercado/vault/materializar.py` (excluir `licoes/_evidencia/`), `src/mercado/vault/integridade.py` (regra atemporal para `licao`), `src/mercado/cli.py`, `.gitignore` (`ciclos/*/iter-*/ws/`, `teste/`), PRD 4 tarefa 8.0 (prompt seccionado).
- **Dependentes**: PRD 6 usa a Versão vigente; os Pedidos de curadoria alimentam o fluxo de lotes do PRD 2.
