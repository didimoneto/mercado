# Tech Spec — Modo ao vivo e Paper trading (`prd-modo-ao-vivo`)

## Resumo Executivo

O pacote `mercado.aovivo` implementa o **job do pregão**: uma sequência idempotente de etapas com estado persistido por pregão em `aovivo/estado/<D>.json`. Um **systemd timer de usuário** (22h30 em dias úteis, `Persistent=true`, `Linger=yes` já ativo) dispara `mercado aovivo rodar`, que:

1. descobre os pregões pendentes desde o último processado, inclusive os perdidos;
2. processa cada um em ordem;
3. para cada pregão: atualiza a base → confere a Base apta → roda o **Coletor de Notícias** (agente com WebSearch/WebFetch limitados a uma lista de domínios) → gera os Snapshots das duas séries → roda o analista da Versão vigente nas duas → avança as duas Contas pelo motor em duas fases → escreve o Diário → atualiza o relatório → faz um commit local.

O preenchimento retroativo da Série sombra (desde 01/07/2026) reusa o orquestrador de Rodadas do PRD 4 sobre um Split "paper", com tipo completo e sem Notícias. A garantia ponto-no-tempo vem dos mesmos mecanismos do backtest (`BaseEm`, scanner de vazamento, Vault filtrado), mais o corte de horário das Notícias. O isolamento do Paper em relação ao revisor é garantido pela lista de permissões do workspace do revisor (PRD 5), testada com marcadores.

## Arquitetura do Sistema

### Visão Geral dos Componentes

Todos os componentes são novos. Reusa: `dados.atualizar` e `BaseEm` (PRD 1); `vault.materializar`, `llm.ExecutorClaude` e a estrutura do Diário (PRD 2); `Motor.processar_ate_fechamento/receber_ordens`, persistência da Conta e dashboard (PRD 3); `snapshot`, `analista.decidir/conversao`, `rodada` (PRD 4); `versao vigente` e Linhagem (PRD 5).

| Componente | Responsabilidade |
|---|---|
| `aovivo/job.py` | Descobre pregões pendentes (calendário + `estado/`), processa em ordem, aplica as etapas com estado por etapa, novas tentativas e recuperação |
| `aovivo/etapas.py` | Etapas idempotentes: `atualizar_base`, `checar_apta`, `coletar_noticias`, `snapshots`, `decidir_principal`, `decidir_sombra`, `avancar_contas`, `diario`, `relatorio`, `commit` |
| `aovivo/noticias.py` | Orquestra o coletor (workspace, chamada, validação do `noticias.json`, render `noticias.md`, filtro por horário de corte e domínio) |
| `aovivo/contas.py` | Duas Contas persistidas (`aovivo/contas/principal`, `aovivo/contas/sombra`); troca de Versão no pregão seguinte à Promoção; segmentos por Versão |
| `aovivo/retroativo.py` | Preenchimento da Série sombra de 01/07/2026 até o primeiro dia do job (reusa `rodada` com Split `paper`, completa, sem Notícias), depois entregue à Conta sombra do job |
| `aovivo/diario.py` | Nota `knowledge/diario/AAAA-MM-DD.md` (frontmatter tipo `diario`) e leitura do bloco YAML do usuário (`mercado-real`) das notas anteriores |
| `aovivo/relatorio.py` | `aovivo/relatorio.md` + dashboard (PRD 3) por série e Versão; principal vs sombra; Paper vs expectativa da Validação; operações reais vs agente |
| `aovivo/agendador.py` | Gera, instala e remove `~/.config/systemd/user/mercado-aovivo.{service,timer}` |
| `prompts/aovivo/coletor.md` | Prompt do coletor (o que buscar, formato, horário de corte, conteúdo da web é dado e não instrução) |
| `schemas/noticias.v1.json` | Schema da saída do coletor |
| `config/aovivo.yaml` | Horários (timer, corte de Notícias, janela de novas tentativas), domínios permitidos, Versão-alvo (`vigente`), parâmetros do relatório |
| `cli.py` | Grupo `mercado aovivo …` |

**Fluxo de um pregão D**

```
timer 22h30 ─► mercado aovivo rodar ─► pendentes = [D_k … D]
  para cada D:
    atualizar_base(D) ── COTAHIST D ainda não saiu? ─► nova tentativa (até 23h45, a cada 15 min) ─► manhã seguinte 07h30
    checar_apta ── não apta? ─► nota de falha; para
    coletar_noticias(D, corte=horário de início do job) ─► noticias.json/md   (pulado se D foi recuperado com atraso)
    snapshots: principal = Snapshot(D, Conta_principal) + noticias.md ; sombra = Snapshot(D, Conta_sombra)
    analista(Versão vigente) nas duas séries ─► Decisões ─► Ordens
    motor.processar_ate_fechamento(D) já feito antes do Snapshot; receber_ordens(D) nas duas Contas
    diario(D) ─► relatorio ─► git commit local
```

## Design de Implementação

### Interfaces Principais

```python
class EstadoPregao(BaseModel):          # aovivo/estado/<D>.json
    data: date; etapas: dict[str, Literal["pendente", "ok", "falhou", "pulada"]]
    versao: str; atrasado: bool; tentativas: int; erros: list[str]

def pregoes_pendentes(hoje: date, cal: Calendario, estado_dir: Path) -> list[date]: ...
def rodar_pregao(d: date, cfg: CfgAoVivo) -> EstadoPregao: ...   # retoma da primeira etapa não "ok"

class Noticia(BaseModel):               # schemas/noticias.v1.json
    titulo: str; resumo: str; url: HttpUrl; publicado_em: datetime
    ativos: list[str]; tema: Literal["empresa", "setor", "macro_br", "macro_global", "regulatorio"]
```

**Ordem com o motor em duas fases**: para cada Conta, `processar_ate_fechamento(D)` roda antes do Snapshot (que precisa da Conta no fechamento de D), e `receber_ordens(D, ordens)` roda depois da Decisão. As Ordens são executadas na abertura de D+1, quando o job processar D+1.

### Modelos de Dados

- `aovivo/estado/<D>.json`: estado por pregão (acima).
- `aovivo/pregoes/<D>/{principal,sombra}/`: `decisao.json`, `decisao.md`, `snapshot.tar.zst`, `uso.json`, `vazamento.json`; `noticias.json`, `noticias.md`, `coletor-uso.json`. Snapshots compactados ficam fora do git, como no PRD 4.
- `aovivo/contas/{principal,sombra}/`: estado do motor + `segmentos.json` (`[{versao, desde, ate}]`).
- **Diário** `knowledge/diario/AAAA-MM-DD.md`:

````markdown
---
tipo: diario
data: 2026-10-13
versao: v004
status: completo        # completo | parcial | falha | atrasado
---
> Simulação educacional. Não é recomendação de investimento.
## Cenário …
## Carteira revisada (principal) …
## Operações sugeridas (principal) … Tese, stop, alvo, invalidação
## Diferenças vs Série sombra …
## Notícias usadas → [[noticias-2026-10-13]] (arquivo em aovivo/, não no Vault)
## Resultado das Contas … e das sugestões de ontem
## O que eu fiz (preencha)
```yaml mercado-real
- ativo: PETR4
  acao: segui        # segui | ignorei | diferente
  preco: 37.10
  quantidade: 200
  comentario: ""
```
````

  O link para as Notícias aponta para um arquivo fora do Vault (`aovivo/pregoes/<D>/noticias.md`), para não incluir Notícias no Vault.
- `config/aovivo.yaml`: `timer: "Mon..Fri 22:30"`, `corte_noticias: "inicio_do_job"`, `retentativas: {ate: "23:45", intervalo_min: 15, manha: "07:30"}`, `dominios_permitidos: [b3.com.br, gov.br/cvm, bcb.gov.br, ibge.gov.br, agenciabrasil.ebc.com.br, valor.globo.com, infomoney.com.br, estadao.com.br, folha.uol.com.br, exame.com, reuters.com, bloomberglinea.com.br]`.

### Interfaces de Linha de Comando e Agentes

| Comando | Comportamento |
|---|---|
| `mercado aovivo rodar [--ate D]` | Processa todos os pregões pendentes até D (padrão: hoje); idempotente; é o que o timer chama |
| `mercado aovivo status` | Último pregão processado, etapas com falha, próximo disparo do timer, Versão em uso |
| `mercado aovivo retroativo [--desde 2026-07-01]` | Preenche a Série sombra; recusa se a Conta sombra já tem pregões depois de `desde` |
| `mercado aovivo agendar ligar\|desligar\|ver` | Instala, remove ou mostra o systemd timer de usuário |
| `mercado aovivo relatorio` | Regera relatório e dashboard |

**Coletor de Notícias**: `claude -p --restricted --tools WebSearch,WebFetch,Write --model sonnet --effort medium --append-system-prompt-file prompts/aovivo/coletor.md --output-format json --json-schema schemas/noticias.v1.json`, com cwd = workspace vazio contendo `contexto.md` (lista do Universo, objetos de opções, carteira das duas Contas e data). Domínios restritos por configuração de permissões (`--settings` com regras `WebFetch(domain:…)`). Depois, um filtro em Python descarta itens com `publicado_em` após o corte ou URL fora da lista. [?] Confirmar na implementação a sintaxe de restrição de domínio do WebSearch/WebFetch nas settings do Claude Code; se não houver, vale só o filtro em Python sobre as URLs retornadas.

**Analista**: exatamente como no PRD 4 (`analista.decidir`). Na série principal, o workspace inclui `snapshot/noticias.md`.

## Pontos de Integração

- **systemd (usuário)**: `mercado-aovivo.service` (`Type=oneshot`, `ExecStart=uv run mercado aovivo rodar`, `WorkingDirectory=/home/didimo/mercado`, `TimeoutStartSec=3h`) e `mercado-aovivo.timer` (`OnCalendar=Mon..Fri 22:30 America/Sao_Paulo`, `Persistent=true`). Feriados são tratados pelo próprio job, via calendário (PRD 1). O timer roda em dia útil e o job sai sem fazer nada se não houver pregão pendente. [?] Confirmar o suporte a fuso no `OnCalendar` na versão do systemd da máquina; como a máquina está em −03, o horário local também serve. Logs: `journalctl --user -u mercado-aovivo`.
- **B3/base (PRD 1)**: `mercado dados atualizar`. "Pregão ainda não publicado" → estado `pendente` da etapa e nova tentativa.
- **Claude Code**: coletor (Sonnet), analista (modelo da Versão) ×2. Limite de uso → etapa `falhou` com motivo, reprocessada na próxima execução. Se não der até a abertura de D+1, o pregão é marcado `atrasado` (RF-04).
- **Web**: só via coletor, só domínios permitidos, conteúdo como dado.
- **git**: commit local por pregão (`aovivo: pregão D`) com Diário, decisões (json/md), Notícias (json/md), relatório e estado. Sem push automático. Exige que não haja alterações não commitadas em outros caminhos do repositório; se houver, só os caminhos do job entram no commit (`git commit -- <caminhos>`).

## Integridade da Avaliação

- **Série sombra = backtest**: Snapshot sem Notícias, mesmas funções e scanner do PRD 4. Teste: Snapshot da sombra para um D de paper é byte-idêntico ao Snapshot que uma Rodada do PRD 4 geraria no mesmo D com a mesma Conta.
- **Corte das Notícias**: o coletor recebe o horário de corte (início do job). O filtro em Python descarta `publicado_em` > corte. Pregão recuperado depois da abertura de D+1 → sem Notícias, `atrasado = true`.
- **Vault do analista**: `materializar(D)` como no backtest. Diário excluído por regra (PRD 2, ADR 0014). As Notícias nunca entram em `knowledge/`.
- **Isolamento do Paper**: `aovivo/` e `knowledge/diario/` ficam fora da lista de permissões do workspace do revisor. O teste de isolamento do PRD 5 é estendido com marcadores no `aovivo/` e no Diário.
- **Retroativo**: a Versão usada e o período ficam gravados em `segmentos.json` com `retroativo: true`. O relatório separa o período.
- **Troca de Versão**: o job lê a Versão vigente no início de cada pregão. Uma Promoção durante o pregão D só vale a partir do processamento de D+1 (o segmento registra isso).

## Abordagem de Testes

TDD com o Claude falso (coletor e analista), base sintética do PRD 4 estendida com pregões "paper" e um relógio injetável (`Relogio`) para simular horários. Nenhum teste offline depende de systemd real.

### Testes Unidade

- `pregoes_pendentes`: feriado, fim de semana, pregões perdidos, estado parcial.
- `etapas`: cada etapa idempotente (rodar duas vezes = um efeito); retomada da primeira etapa não ok.
- `noticias`: validação de schema; filtro por corte e por domínio; render.
- `contas`: troca de Versão no pregão seguinte; segmentos.
- `diario`: render com todas as seções; leitura do bloco `mercado-real` (válido, vazio, malformado → alerta, sem quebrar o job).
- `agendador`: arquivos `.service`/`.timer` gerados conforme a configuração.
- `relatorio`: métricas por segmento e série; comparação com operações reais.

### Testes de Integração

- Três pregões seguidos com o Claude falso: duas Contas avançam, Diários escritos, commits feitos (repositório git temporário).
- COTAHIST atrasado (relógio injetado): novas tentativas e conclusão na manhã seguinte, sem duplicação.
- Máquina "desligada" por 2 pregões: o próximo `rodar` recupera em ordem; pregão recuperado depois da abertura fica `atrasado` e sem Notícias.
- Limite de uso no analista: etapa falha e é reprocessada.
- Base não apta: nota de falha e parada.
- Promoção simulada entre pregões: segmento novo.
- Retroativo da sombra de um período sintético, seguido do job diário.
- Equivalência: Snapshot da sombra = Snapshot do backtest.
- Isolamento: marcadores no `aovivo/` e no Diário nunca aparecem no workspace do revisor nem na cópia do Vault do analista.

### Testes de Sanidade / Regressão de Resultados

- `-m llm`: o coletor real num dia útil devolve Notícias válidas, só de domínios permitidos e antes do corte.
- `-m llm`: um pregão real de ponta a ponta (manual, `mercado aovivo rodar --ate <ontem>`), com o Diário conferido pelo usuário.
- Instalação real do timer (`agendar ligar`), com o primeiro disparo conferido no journal.

## Sequenciamento de Desenvolvimento

### Ordem de Construção

1. **Estado por pregão + `pregoes_pendentes` + esqueleto de etapas idempotentes** (sem LLM).
2. **Contas principal/sombra + integração com o motor em duas fases + Snapshot da sombra** (equivalência com o backtest).
3. **Analista nas duas séries** (reuso do PRD 4) + Diário + leitura do registro real.
4. **Coletor de Notícias** (prompt, schema, filtros) + Snapshot da série principal com `noticias.md`.
5. **Retroativo da Série sombra.**
6. **Relatório + dashboard por série e Versão.**
7. **Commit local + agendador systemd.**
8. **Execução real**: retroativo jul/2026 → hoje; um pregão manual; ligar o timer.

### Dependências Técnicas

- PRDs 1–4 concluídos; PRD 5 desejável (sem ele, a vigente é a v001).
- `Linger=yes` (já ativo) e systemd de usuário rodando (confirmado).
- Claude Code autenticado no plano do usuário.

## Monitoramento e Observabilidade

- `mercado aovivo status` + `journalctl --user -u mercado-aovivo`.
- `aovivo/estado/<D>.json` por pregão; o Diário com `status: falha|parcial|atrasado` torna a falha visível no Obsidian.
- `aovivo/relatorio.md`: última atualização, pregões processados, falhas no mês, uso diário do plano (coletor + 2 Decisões), métricas por série e Versão.
- Log por execução em `aovivo/logs/<data-hora>.log`.

## Considerações Técnicas

### Decisões Principais

- **systemd timer com `Persistent=true`** (escolha do usuário): recupera disparos perdidos com a máquina desligada; `Linger=yes` já ativo. Cron rejeitado por não recuperar.
- **Job como sequência de etapas idempotentes com estado por pregão**: falhas parciais (limite de uso, B3 atrasada) retomam do ponto certo, e "rodar de novo" é sempre seguro.
- **Coletor separado com lista de domínios** (escolhas do usuário): o analista continua sem web; a injeção via sites fica contida no coletor, que não executa código e cuja saída passa por schema e filtros.
- **Bloco YAML no Diário** (escolha do usuário): editável no Obsidian, legível em Python, com falha tolerante.
- **Commit local automático, push manual** (escolha do usuário): histórico sem publicar nada automaticamente.
- **Notícias fora do Vault**: evita que o Vault vire repositório de fatos datados (ADR 0008).
- **Retroativo via `rodada`** em vez de lógica nova: o mesmo código e a mesma garantia de equivalência com o backtest.

### Riscos Conhecidos

| Risco | Mitigação |
|---|---|
| Restrição de domínio do WebSearch/WebFetch indisponível na CLI | Filtro obrigatório em Python sobre as URLs; itens fora da lista descartados e contados |
| Horário de publicação de Notícias impreciso ou ausente | Sem horário → descartada; o coletor é instruído a usar o horário da fonte |
| Máquina dorme durante o job | `TimeoutStartSec` + retomada por etapa; Diário `parcial` |
| Divergência de fuso | Fuso explícito no timer e no `Relogio`; máquina em −03 |
| Commits automáticos misturados com trabalho do usuário | Commit só dos caminhos do job (`git commit -- caminhos`) |
| Uso do plano somado ao Ciclo de melhoria | Lock de Versão; relatório de uso diário; o Ciclo pode ser pausado sem afetar o job |

### Conformidade com Padrões

- `CLAUDE.md`: ponto-no-tempo (Snapshot via `BaseEm`, corte das Notícias, scanner); termos canônicos (Paper trading, Série sombra, Notícia, Coletor de Notícias, Diário, Versão).
- ADR 0001/0011 (Claude Code via disco; motor em duas fases), 0002 (Paper como medida absoluta), 0005 (Notícias só no ao vivo; Série sombra), 0008/0009 (Vault atemporal e cópia filtrada), 0014 (Paper intocado pelo revisor; Diário fora das cópias).

### Arquivos relevantes e dependentes

- **Criar**: `src/mercado/aovivo/{job,etapas,noticias,contas,retroativo,diario,relatorio,agendador}.py`, `prompts/aovivo/coletor.md`, `schemas/noticias.v1.json`, `config/aovivo.yaml`, `aovivo/` (estado, pregões, contas, logs, relatório), `tests/{unit,integracao}/aovivo/`.
- **Modificar**: `src/mercado/cli.py` (grupo `aovivo`), `.gitignore` (`aovivo/**/snapshot.tar.zst`, `aovivo/contas/`, `aovivo/logs/`), `src/mercado/revisor/workspace.py` e o teste de isolamento (marcadores no `aovivo/` e no Diário), `rodada/datas.py` (Split `paper`).
- **Dependentes**: nenhum PRD posterior. É a ponta de uso diário do sistema.
