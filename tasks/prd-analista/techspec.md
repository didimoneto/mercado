# Tech Spec — Agente analista e Rodadas (`prd-analista`)

## Resumo Executivo

Quatro pacotes novos ligam os PRDs anteriores:

- `mercado.snapshot` gera o Snapshot ponto-no-tempo como uma pasta de markdown determinística (resumo + detalhes) a partir de `BaseEm(D)` e da Conta no fechamento de D, com o modo anonimizado e um scanner de vazamento.
- `mercado.analista` cuida das Versões (`versoes/vNNN/`), monta o workspace de cada Decisão (Snapshot + cópia filtrada do Vault), chama o Claude Code via o `ExecutorClaude` do PRD #2 com `--json-schema` da Decisão, valida, faz uma nova tentativa com o erro e converte a Decisão em Ordens v1.
- `mercado.rodada` orquestra a alternância motor ↔ analista (ADR 0011). Para cada pregão do Split: o motor processa até o fechamento; se o pregão é Data de decisão, sai o Snapshot, depois a Decisão, depois as Ordens; o motor recebe as Ordens. O estado é persistido a cada pregão para retomada.

Rodadas completas rodam em par (nomeada + anonimizada), e o relatório traz o indicador de contaminação. A garantia de anti-lookahead do Snapshot é testada com **canários**: dados futuros sintéticos com marcadores únicos que nunca podem aparecer no Snapshot.

## Arquitetura do Sistema

### Visão Geral dos Componentes

Todos os componentes são novos. Reusa `BaseEm` (PRD 1), `vault.materializar` e `llm.ExecutorClaude` (PRD 2), `backtest.Motor`, `ordens`, `metricas`, `relatorio` (PRD 3).

| Componente | Responsabilidade |
|---|---|
| `snapshot/tecnicos.py` | Indicadores técnicos em polars: médias 21/50/200, retornos 1/3/6/12m, RSI 14, ATR 14, vol histórica 21/63, distância da máxima/mínima de 52 semanas, volume relativo, beta 252 vs IBOV |
| `snapshot/gerar.py` | `gerar_snapshot(D, base, conta, schema) -> Path`: `resumo.md`, `macro.md`, `carteira.md`, `eventos.md`, `ativos/<ticker>.md`, `opcoes/<objeto>.md`, `manifesto.json`; formatação determinística |
| `snapshot/opcoes.py` | Cadeia filtrada (negócio nos últimos 5 pregões, 2 próximos vencimentos + 1 trimestral, moneyness 80–120%) e resumo (IV ATM, skew 25Δ, estrutura a termo) |
| `snapshot/anonimizar.py` | Mapeamento por Rodada (semente): ticker → `A01…`, objeto → `O01…`, nomes removidos, datas → `P-n` (pregões antes de D) / `P+n`, preços base 100, valores absolutos → razões + faixa de porte, strikes em % de moneyness, vencimentos em pregões |
| `snapshot/vazamento.py` | Scanner: datas posteriores a D (no anonimizado, qualquer data absoluta), nomes de notas ocultas (manifesto da cópia do Vault), tickers e nomes reais (no anonimizado), canários (nos testes) |
| `analista/versao.py` | `versoes/vNNN/{versao.yaml, prompt.md, risco.yaml}`; congelar = commit + tag `analista-vNNN` |
| `analista/workspace.py` | Monta `ws/` da Decisão: `snapshot/` + `vault/` (hardlinks da cópia materializada em cache) + `LEIA-ME.md` (instrução curta de onde começar) |
| `analista/decisao.py` | Modelo pydantic + `schemas/decisao.v1.json`; validação semântica (revisão de todas as posições, ≤ 3 novas, lado do stop, Universo, instrumentos permitidos) |
| `analista/chamar.py` | Chama o analista com o executor (modelo/esforço da Versão; tools Read, Glob, Grep; `--restricted`; cwd = `ws/`); nova tentativa com a lista de erros; detecção de limite de uso → pausa |
| `analista/conversao.py` | Decisão → Ordens v1 (manter = nada; ajustar/fechar/abrir); desfaz o mapeamento do modo anonimizado |
| `analista/render.py` | `decisao.md` legível (aviso de simulação no topo) |
| `rodada/datas.py` | Datas de decisão: completa = todos os pregões do Split; amostrada = `pregoes[3::10]` (deslocamento fixo 3, igual para todas as Versões) |
| `rodada/orquestrador.py` | Laço motor ↔ analista, persistência, retomada, lock, pares nomeado/anonimizado |
| `rodada/relatorio.py` | Resumo da Rodada: Métrica-alvo, comparação com as Estratégias de referência (mesmas datas e Split), uso e tempo, taxa de validade, contaminação (par completo) |
| `prompts/analista/` | Rascunho da v001 para aprovação |
| `cli.py` | Grupos `mercado analista …` e `mercado rodada …` |

**Fluxo por pregão t de uma Rodada**

```
motor.processar_ate_fechamento(t) ──► Conta(t)
   └─ t ∈ datas_de_decisao?
        ├─ gerar_snapshot(t, BaseEm(t), Conta(t)) [→ anonimizar] ──► vazamento.scan ──► falha = Rodada inválida
        ├─ materializar(Vault, t) [sem Casos no anonimizado] ──► vazamento.scan
        ├─ workspace ──► claude -p (analista) ──► decisao.json ──► validar ──(erro)──► nova tentativa 1×
        └─ conversao ──► Ordens(t)
motor.receber_ordens(t, Ordens(t))  ──► persistir estado da Rodada
```

## Design de Implementação

### Interfaces Principais

```python
def gerar_snapshot(d: date, base: BaseEm, conta: ContaView, schema: str,
                   destino: Path, anon: Anonimizador | None = None) -> Manifesto: ...

class Decisao(BaseModel):                 # schemas/decisao.v1.json
    versao: Literal[1]; cenario: str
    revisao: list[RevisaoPosicao]         # uma por posição aberta (id_posicao)
    novas: list[OperacaoNova] = Field(max_length=3)
    notas_vault: list[str] = []

class RevisaoPosicao(BaseModel):
    id_posicao: str; acao: Literal["manter", "ajustar", "fechar"]
    novo_stop: float | None = None; novo_alvo: float | None = None; justificativa: str

class OperacaoNova(BaseModel):
    instrumento: InstrumentoPermitido; ativo: str; series: list[str] = []
    stop: float; alvo: float; referencia_gatilho: Literal["objeto", "premio"]
    conviccao: int = Field(ge=1, le=5); prazo_pregoes: int; tese: str; invalidacao: str

def decidir(versao: Versao, ws: Path) -> ResultadoDecisao: ...   # inclui tentativas, uso, status
def para_ordens(dec: Decisao, d: date, conta: ContaView, anon: Anonimizador | None) -> list[Ordem]: ...
```

**Desvios de interface da implementação** (Tarefa 6, registrados na review): as assinaturas acima são as do plano;
o código ficou assim, com a mesma responsabilidade:

- `gerar_snapshot(d, base, conta, schema, destino) -> Manifesto` é só o nomeado, e o anonimizado é
  `gerar_snapshot_anonimizado(d, base, conta, schema, destino, anon) -> (Manifesto, MapaAnonimo)`: o `MapaAnonimo`
  de D (códigos ↔ reais, referências da escala base 100) é produzido junto com o Snapshot e precisa voltar a quem
  chama, que o grava **fora** do workspace e o usa para desfazer a Decisão; com `anon` opcional o retorno mudaria de
  tipo conforme o argumento. Por cima dos dois, `snapshot.modo` (`Nomeado`/`Anonimizado`, e o Snapshot de D gerado
  em cada um: `escanear`, `escanear_vault`, `rotulo_d`, `gravar_mapa`, `com_mapa`) é o que a Rodada, a Decisão
  isolada e o Snapshot isolado usam, sem perguntar em que modo estão (`analista.isolada.ContextoDeD(ctx, snapshot,
  aviso)`, com `desanonimizador()`).
- `para_ordens(dec, d, conta, anon)` virou `regras.validar(bruto, ctx, anon: Desanonimizador | None) -> Validacao`
  seguido de `conversao.para_ordens(validacao)`: a desanonimização (`conversao.Desanonimizacao(mapa)`) tem de rodar
  **antes** das regras de D (que conferem stop, alvo e ativo nos valores reais) e uma vez só, então fica na porta
  única da validação, e a conversão só aceita uma `Validacao` (não há como converter contra outra Conta ou outro D).

- (Tarefa 7) O relatório ficou em três módulos: `rodada/relatorio.py` (o `relatorio.md`), `rodada/decisoes.py`
  (validade, erros e agregados lidos das Decisões gravadas; a exportação ao revisor) e `rodada/referencias.py` (as
  Estratégias de referência no mesmo Split, resumidas em `runs/<id>/referencias.json`). A exportação ao revisor fica
  em `runs/<id>/backtest/revisor/` (a visão do motor, estendida por `revisor.gravar_decisoes_revisor` com
  `decisoes.json` e, no Treino, `decisoes/<D>/`). `--reusar-decisoes` (`rodada/reuso.py`) não cria Rodada nova: refaz
  o backtest em `runs/<id>/reuso/` com as Ordens de `decisoes/<D>/ordens.jsonl` (as que o motor recebeu; refazer a
  conversão do `decisao.json` exigiria o contexto de D) e compara arquivo a arquivo com o `backtest/` original.
  Review da Tarefa 7: o `relatorio.md` gravado no fim de cada execução e a regeneração ficam em `rodada/fechamento.py`;
  a regra "Decisão concluída → Ordens" é uma só (`rodada/registro.ordens_da_decisao`, usada pela Rodada, pela
  retomada e pelo reuso); `decisoes.json` (`AgregadosDecisoes`) e `snapshot.json` (`ReferenciaSnapshot`) são modelos
  pydantic, e os agregados só têm contagens de validade e falhas (sem uso, durações, pausas nem id de Rodada).

**Mudança exigida no PRD 3** (tarefa 9.0 do backtest): `Motor.avancar` passa a ter duas fases públicas, `processar_ate_fechamento(t)` (passos 1–9) e `receber_ordens(t, ordens)` (passo 10). `avancar(t, ordens)` continua existindo como atalho para as duas.

### Modelos de Dados

**Versão** (`versoes/v001/versao.yaml`):

```yaml
id: v001
prompt: prompt.md
modelo: sonnet            # alias aceito pelo --model do Claude Code
esforco: medium           # --effort
schema_snapshot: 1
vault_commit: <sha>
risco: risco.yaml         # cópia congelada de config/backtest.yaml
contrato_ordem: 1
```

**Rodada** (`runs/<id>/`, onde id = `<versao>-<split>-<tipo>[-anon]-<n>`):

```
rodada.yaml          # versão, split, tipo, anon, semente, datas_de_decisao (hash), carga_id, commits
estado.json          # último pregão processado, fase, status (rodando|pausada|concluida|invalida)
conta/               # estado do motor (PRD 3)
decisoes/<D>/        # decisao.json, decisao.md, tentativas/*.json, uso.json, notas_lidas.json,
                     # snapshot.tar.zst, vazamento.json
backtest/            # artefatos do motor (trades, métricas, dashboard)
relatorio.md
```

`.gitignore`: `runs/**/snapshot.tar.zst`, `runs/**/conta/`. Decisões, métricas e relatórios vão para o git.

**Orçamento de tamanho do Snapshot** (verificado em teste com contagem aproximada de tokens): `resumo.md` ≤ ~8 mil tokens; cada arquivo de detalhe ≤ ~3 mil; histórico diário de 63 pregões + semanal até 252 nos detalhes.

**Notas lidas**: o analista declara `notas_vault` na Decisão. Quando o executor usa saída `stream-json`, as chamadas reais de Read sob `vault/` também são extraídas. [?] Confirmar o formato dos eventos de tool use no stream-json na implementação; se não for viável, vale só o autodeclarado.

### Interfaces de Linha de Comando e Agentes

| Comando | Comportamento |
|---|---|
| `mercado analista rascunhar-prompt` | Gera `prompts/analista/v001-rascunho.md` para o usuário revisar |
| `mercado analista versao nova --de v001 [--prompt X] [--modelo …]` | Cria `versoes/vNNN/` |
| `mercado analista versao congelar vNNN` | Verifica a integridade do Vault, copia o risco, fixa o `vault_commit`, faz commit e tag |
| `mercado analista snapshot --em D [--anonimizado] [--destino X]` | Gera um Snapshot isolado (com Conta vazia ou de uma Rodada) |
| `mercado analista decidir --versao vNNN --em D [--rodada id]` | Uma Decisão isolada para depuração |
| `mercado rodada rodar --versao vNNN --split S --tipo amostrada\|completa [--anonimizado] [--incluir-teste]` | Roda; `completa` sem `--anonimizado` agenda também o par anonimizado |
| `mercado rodada retomar <id>` / `status [<id>]` | Retomada e progresso (Decisões feitas/total, uso, tempo estimado) |

**Agente analista**: `claude -p --restricted --tools Read,Glob,Grep --model <modelo> --effort <esforço> --append-system-prompt-file versoes/vNNN/prompt.md --output-format json --json-schema schemas/decisao.v1.json`, com cwd = `ws/`. Prompt do usuário: "Data de decisão: <D ou P0>. Leia `snapshot/resumo.md` primeiro; consulte o Vault em `vault/` quando útil; responda com a Decisão." Na nova tentativa, a mensagem traz os erros de validação.

## Pontos de Integração

- **Claude Code CLI**: por meio do `ExecutorClaude` (PRD 2). Timeout de 20 min por Decisão. Uma nova tentativa para JSON inválido ou erro de validação. **Limite de uso do plano**: quando a saída indica limite atingido ([?] identificar a mensagem ou código na implementação), a Rodada vai para `pausada` sem consumir a nova tentativa, e `retomar` continua daquele ponto.
- **BaseEm** (PRD 1): o Snapshot usa `BaseEm(D)` diretamente, uma consulta por Data de decisão, o que é aceitável. O motor usa o PainelPIT (ADR 0010).
- **Vault** (PRD 2): `materializar(D)` em cache por conjunto visível, hardlinkado em cada workspace. No anonimizado, a política exclui Casos.
- **Motor** (PRD 3): `processar_ate_fechamento` / `receber_ordens`, métricas, dashboard e visão do revisor.

## Integridade da Avaliação

- **Anti-lookahead do Snapshot por construção**: `gerar_snapshot` recebe só `BaseEm(D)` e a `ContaView` em D (somente leitura). Indicadores técnicos usam janelas que terminam em D.
- **Teste de canários** (hypothesis): sobre uma base sintética, injetar após D tickers, valores e datas com marcadores únicos (ex.: ticker `CNRY3`, preço 987654,32, Evento "CANARIO"). Para D aleatório, o Snapshot e a cópia do Vault não contêm nenhum canário.
- **Scanner de vazamento em produção**: roda em cada Decisão. Qualquer ocorrência deixa a Rodada `invalida` e para a execução.
  - Regex de datas (`dd/mm/aaaa`, `aaaa-mm-dd`, "mês de aaaa") posteriores a D.
  - Nomes de notas ocultas.
  - No anonimizado: qualquer data absoluta e qualquer ticker ou nome real, a partir da tabela `empresas`, com busca por palavra inteira.
- **Isolamento do agente**: `--restricted`, só leitura, cwd no workspace. O workspace não contém nada além de `snapshot/` e `vault/`. A guarda de escrita (PRD 2) confere que nada foi alterado fora de `ws/`.
- **Comparabilidade**: `pregoes[3::10]` fixo; o hash das Datas de decisão fica gravado em `rodada.yaml`, e a comparação entre Rodadas exige o mesmo hash.
- **Splits**: o Teste exige `--incluir-teste`. A exportação para o revisor estende a visão do PRD 3: Decisões e Snapshots só do Treino.
- **Reprodutibilidade**: o Snapshot é determinístico (mesmo D, mesma base e mesma Conta → mesmo hash, testado). O backtest pode ser refeito a partir de `decisoes/*/decisao.json` sem LLM (`mercado rodada rodar --reusar-decisoes <id>`), o que também serve para depurar o motor.
- **Contaminação**: um par completo (nomeado + anonimizado) com as mesmas datas. O relatório mostra o Δ da Métrica-alvo e o Δ da taxa de acerto das Teses.

## Abordagem de Testes

TDD com o Claude falso do PRD 2 (roteiros de Decisões válidas, inválidas, que estouram o tempo ou que batem no limite de uso). Base sintética derivada do mercado de brinquedo do PRD 3, ampliada com fundamentos, Eventos e macro. `-m llm` para testes com o Claude real.

### Testes Unidade

- `tecnicos`: cada indicador em séries de valor conhecido; nenhum usa dados após D.
- `gerar`: estrutura de arquivos, seções do resumo, orçamento de tamanho, determinismo (hash).
- `opcoes`: filtro de liquidez, prazo e moneyness; IV ATM e skew em cadeia sintética.
- `anonimizar`: mapeamento estável na Rodada; datas relativas; base 100; faixas de porte; ida e volta (anonimizar → desfazer) nas Ordens.
- `vazamento`: cada regra com casos positivos e negativos.
- `decisao`: schema e validações semânticas (posição sem revisão, 4 novas, stop do lado errado, fora do Universo, instrumento proibido).
- `conversao`: cada tipo de item → Ordens v1 corretas.
- `chamar`: nova tentativa com erros; limite de uso → pausa; timeout.
- `datas`: amostrada idêntica entre Versões; completa = todos os pregões.

### Testes de Integração

- Rodada amostrada de ponta a ponta na base sintética com o Claude falso: Decisões, Ordens, motor, métricas, dashboard, relatório.
- Retomada: interromper após k Decisões (processo morto) → `retomar` → mesmo resultado que a execução contínua.
- Pausa por limite de uso e retomada.
- Par completo nomeado + anonimizado com o Claude falso: relatório de contaminação gerado.
- Teste de canários (propriedade).
- `--reusar-decisoes` reproduz o backtest idêntico.

### Testes de Sanidade / Regressão de Resultados

- `-m llm`: uma Decisão real com a v001 numa data de 2015; Decisão válida; scanner limpo.
- `-m llm`: Rodada amostrada curta (um trimestre do Treino) com a v001; uso e tempo por Decisão registrados no MEMORY para estimar Rodadas inteiras.
- Na base real: Snapshot de 20 datas aleatórias passa no scanner e no orçamento de tamanho.

## Sequenciamento de Desenvolvimento

### Ordem de Construção

1. **Indicadores técnicos + gerador do Snapshot (nomeado) + scanner + teste de canários**: o contrato de dados com o LLM, que vem primeiro.
2. **Opções no Snapshot** (cadeia filtrada e resumo).
3. **Decisão (schema + validação) + conversão em Ordens + render markdown.**
4. **Versões + workspace + chamada do analista** (com o Claude falso), incluindo nova tentativa e pausa.
5. **Mudança de duas fases no motor** (PRD 3, tarefa 9.0) + **orquestrador da Rodada** (amostrada), persistência e retomada.
6. **Modo anonimizado** + pares completos + indicador de contaminação.
7. **Relatório da Rodada + exportação ao revisor + `--reusar-decisoes`.**
8. **Prompt v001**: rascunho → aprovação do usuário → congelar v001 → Decisão real (`-m llm`) → Rodada amostrada curta → Rodadas amostradas de Treino e Validação da v001 (linha de base).

### Dependências Técnicas

- PRD 1 (base apta), PRD 2 (materializar, executor, integridade do Vault com conteúdo mínimo), PRD 3 (motor com duas fases, métricas, dashboard).
- `zstandard` (compactação dos Snapshots), polars, pydantic.

## Monitoramento e Observabilidade

- `estado.json` e `mercado rodada status`: progresso, Decisões válidas/inválidas/sem novas posições, uso acumulado (tokens e custo, quando o JSON de saída trouxer), tempo médio por Decisão, ETA.
- `decisoes/<D>/uso.json` e `tentativas/`: auditoria por Decisão.
- `relatorio.md` da Rodada: Métrica-alvo, comparação com as Estratégias de referência, taxa de validade, contaminação, top erros de validação.
- Logs em `runs/<id>/rodada.log`.

## Considerações Técnicas

### Decisões Principais

- **Alternância motor ↔ analista em duas fases** (ADR 0011): exige o ajuste do PRD 3 descrito acima. A alternativa (decidir tudo antes) não permite revisar a carteira.
- **Snapshot como pasta navegável de markdown** (escolha do usuário): o analista já navega o Vault com Read/Grep, e o mesmo padrão evita contexto gigante.
- **Indicadores próprios em polars**: conjunto pequeno e testado. TA-Lib traz dependência em C e pandas-ta está pouco mantido.
- **Validação em duas camadas**: `--json-schema` garante a forma; a validação semântica em Python garante as regras, e os erros voltam ao analista na nova tentativa.
- **Amostragem `pregoes[3::10]`**: determinística e igual entre Versões (escolha do usuário), o que permite comparação pareada.
- **Anonimização por razões e faixas de porte**: valores absolutos (receita em R$) identificariam empresas grandes.
- **Snapshots compactados fora do git** (escolha do usuário) e reproduzíveis por hash.

### Riscos Conhecidos

| Risco | Mitigação |
|---|---|
| Custo e tempo de Rodadas (~200 Decisões) | Modelo e esforço por Versão; Rodada curta de calibração antes; retomada; pausa no limite de uso |
| Anonimização imperfeita (o modelo reconhece a empresa pelo perfil) | Medida pelo par completo; o Paper trading continua sendo a medida honesta |
| Snapshot grande demais para o contexto | Orçamento testado; resumo autossuficiente; detalhes sob demanda |
| `--json-schema` com o modelo recusando ou truncando | Nova tentativa; "sem novas posições" registrado; taxa de validade monitorada |
| Mensagem de limite de uso não identificável | Fallback: falha no mesmo padrão 2× seguidas → pausa |
| Viés de LLM (excesso de operações, convicção alta) | Métricas por convicção no relatório para o revisor |

### Conformidade com Padrões

- `CLAUDE.md`: ponto-no-tempo (Snapshot só de `BaseEm(D)`, canários, scanner); Teste travado; termos canônicos (Snapshot, Decisão, Ordem, Tese, Versão, Rodada amostrada/completa, Modo anonimizado).
- ADR 0001/0011 (Claude Code via disco, alternância), 0002 (Splits e contaminação), 0003 (Métrica-alvo no relatório), 0005 (sem web no backtest), 0007 (dados via `BaseEm`), 0008/0009 (Vault filtrado e restrito), 0010 (motor com PainelPIT).

### Arquivos relevantes e dependentes

- **Criar**: `src/mercado/snapshot/{tecnicos,gerar,opcoes,anonimizar,vazamento}.py`, `src/mercado/analista/{versao,workspace,decisao,chamar,conversao,render}.py`, `src/mercado/rodada/{datas,orquestrador,relatorio}.py`, `schemas/decisao.v1.json`, `prompts/analista/`, `versoes/`, `tests/{unit,integracao}/{snapshot,analista,rodada}/`, `tests/fixtures/base_sintetica/`.
- **Modificar**: `src/mercado/backtest/motor.py` (duas fases; tarefa 9.0 do PRD 3), `src/mercado/backtest/relatorio/revisor.py` (Decisões do Treino), `src/mercado/cli.py`, `.gitignore`.
- **Dependentes**: PRD 5 (revisor lê `decisoes/`, cria Versões, roda Rodadas), PRD 6 (gera Snapshot e Decisão diários com a Versão vigente, com e sem Notícias).
