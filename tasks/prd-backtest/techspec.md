# Tech Spec — Motor de backtest (`prd-backtest`)

## Resumo Executivo

Motor próprio, orientado a eventos, em Python + polars, no pacote `mercado.backtest`. Um laço avança Pregão a Pregão sobre uma **Conta simulada** em memória e aplica, numa ordem fixa dentro de cada pregão:

1. eventos corporativos;
2. execução das Ordens do pregão anterior no leilão de abertura;
3. gatilhos de stop, alvo e prazo;
4. proventos e CDI;
5. vencimentos e exercícios;
6. marcação a mercado;
7. apuração de IR;
8. recebimento das Ordens do dia.

As regras de mercado novas (custos e tributação com vigência) entram em `mercado.regras`, junto com calendário, ajuste e opções do PRD #1, e os números ficam em `config/regras/*.yaml`. Para desempenho, o motor lê os dados por um **PainelPIT**: carregado uma vez via `BaseEm(fim do Split)`, ele só entrega linhas com `liberado_em <= pregão corrente` e levanta erro em qualquer acesso ao futuro (ADR 0010).

As estratégias de referência produzem Ordens no mesmo contrato do analista. Cada Rodada grava artefatos em Parquet e JSON em `runs/backtest/<rodada>/` e gera um dashboard Plotly autocontido. O mesmo motor avança uma Conta persistida um pregão por vez para o Paper trading.

## Arquitetura do Sistema

### Visão Geral dos Componentes

Todos os componentes são novos. Reusa do PRD #1: `BaseEm`, `regras/{calendario,ajuste,lote,opcoes}`, a precificação de `derivados/opcoes_gregas` e a estrutura `Problema`.

| Componente | Responsabilidade |
|---|---|
| `regras/custos.py` + `config/regras/custos.yaml` | Emolumentos por vigência e tipo (à vista comum, leilão, day trade, opção, opção day trade, exercício) |
| `regras/tributacao.py` + `config/regras/tributacao.yaml` | Alíquotas, isenção, IRRF e IR sobre JCP por vigência; regras de categoria e compensação |
| `regras/opcoes.py` (estende) | Regra de vencimento/exercício por época (3ª segunda até abr/2021, 3ª sexta depois; exercício se ≥ R$ 0,01 ITM) e exercício antecipado por dividendo |
| `backtest/ordens.py` | Modelo pydantic da Ordem v1, leitura/escrita JSONL, validação contra o Universo em D |
| `backtest/painel.py` | `PainelPIT` com cursor de pregão e guarda anti-futuro |
| `backtest/conta.py` | Estado: caixa, posições (lotes com custo médio para IR; FIFO intradiário para day trade), estruturas, direitos a proventos, IR a pagar, prejuízos acumulados por categoria |
| `backtest/estruturas.py` | Trava de alta/baixa, venda coberta, put coberta por caixa: pernas, invariantes de cobertura, fechamento consistente |
| `backtest/risco.py` | Dimensionamento por stop e convicção, tetos de exposição, lote mínimo, recusa de instrumentos proibidos |
| `backtest/risco_opcoes.py` | Regras de risco das estruturas de opções: validação das séries e das pernas, gatilhos pelo objeto ou pelo prêmio, dimensionamento por perda, prêmio, caixa/reserva e limites do instrumento |
| `backtest/execucao.py` | Preenchimento na abertura de D+1, slippage por faixa de liquidez, limite de participação; `Execucao` e as fábricas de compra/venda de ação |
| `backtest/execucao_opcoes.py` | Execução das estruturas de opções no leilão: regra "opção só com negócio", slippage por faixa da série, lote de opções, caixa livre e reserva |
| `backtest/gatilhos.py` | Stop, alvo e prazo sobre o objeto ou o prêmio; gap; prioridade do stop |
| `backtest/eventos.py` | Desdobramento/grupamento/bonificação, direitos e créditos de proventos, deslistagem |
| `backtest/exercicio.py` | Vencimento das opções, exercício (inclusive antecipado por dividendo), pó e liquidação pelo intrínseco |
| `backtest/marcacao.py` | Marcação no fechamento; opção sem negócio por modelo (IV do último negócio, mesmos modelos do PRD #1) |
| `backtest/ir.py` | Apuração mensal, compensação, IRRF, DARF no último pregão do mês seguinte |
| `backtest/motor.py` | Laço por pregão, ordem dos passos, registro de eventos |
| `backtest/resultado.py` | O que a Rodada produz (`ResultadoRodada`, `PatrimonioDia`, `PosicaoDia`, `Evento`): tipos de dados lidos por métricas, trades e persistência |
| `backtest/motor_opcoes.py` | Os passos do motor para as estruturas de opções (`OrquestradorOpcoes`): encerramentos agendados, gatilhos, prazos, vencimentos, eventos do objeto, marcação, ajuste de gatilhos |
| `backtest/metricas.py` | Métricas por Split no contrato `Metricas` (pydantic, `metricas.json`) |
| `backtest/trades.py` | Trades da Rodada (vida de cada posição, a partir das execuções e das posições diárias) com a qualidade da Tese (MFE/MAE, alvo antes do stop, motivo de saída) |
| `backtest/estrategias/` | `bh_bova11`, `cdi`, `momentum`, `venda_coberta`, `aleatoria` → Ordens JSONL: cada uma decide no fechamento de cada pregão com a `VisaoPregao` do painel dela e a Conta (`Motor.rodar(decisor=)`); as Ordens decididas são o `ordens.jsonl` da Rodada, que reproduz a Rodada byte a byte com `rodar` |
| `backtest/estrategias/config.py` + `config/estrategias.yaml` | Parâmetros das estratégias (N, janela, stop, OTM, sorteio), a configuração do motor de cada uma e as tolerâncias da sanidade |
| `backtest/sanidade.py` | Checagens das tolerâncias (funções puras), referências lidas direto da `BaseEm` (ETF ajustado, CDI, fechamento do objeto), registro do resultado em `runs/backtest/sanidade/<chave>.json` e a marca `suspeita` das Rodadas da mesma base e código |
| `backtest/referencia.py` | Rodadas das estratégias (`referencia`, uma por semente na aleatória), sensibilidade a custos +50% (`execucao.multiplicador_custos`; o motor passa a tabela escalada, `CfgBacktest.custos()`, a todo cálculo de custo) e a orquestração da `sanidade` |
| `backtest/persistencia.py` | Artefatos da Rodada, manifesto, troca atômica de diretório (também usada pela Conta do Paper trading) |
| `backtest/estado.py` | `EstadoMotor`: o que um pregão lê do anterior (Conta, fila, saídas agendadas, estado do IR, quantidades por fechamento, configuração congelada), o objeto que o motor muda pregão a pregão; `plano` (as fases do ADR 0011 num lugar só: o que um avanço faz ou a recusa); JSON por `pydantic.TypeAdapter` estrito (Decimal exato como texto, fila etiquetada por `tipo`) |
| `backtest/avanco.py` | Conta simulada persistida do Paper trading (`<conta>/estado.json` + histórico em Parquet nos schemas da Rodada): `criar_conta`, `avancar_conta` (um pregão por processo, `BaseEm(t)`, painel com o histórico das posições; `criar=` cria e processa o primeiro pregão numa gravação), gravação atômica, um avanço por vez (`flock`) |
| `backtest/relatorio/` | `dashboard.py` (Plotly autocontido, montado dos artefatos gravados; regravado pela sanidade quando a `suspeita` do `metricas.json` difere da que ele mostra; tabela de trades em `trades.js`, recurso estático), `comparativo.py` (`<runs>/comparativos/`), `artefatos.py` (leitura dos artefatos da Rodada), `figuras.py` (curvas sobre as séries de `metricas` e figuras de patrimônio/drawdown comuns aos dois), `pagina.py` (documento, aviso, métricas por Split e guarda de referências externas comuns aos dois), `revisor.py` (visão por Split) |
| `cli.py` | Grupo `mercado backtest` |

**Fluxo de dados**

```
Ordens JSONL (analista via PRD 4 | estratégia de referência)
        │
        ▼
motor.py ──► PainelPIT (BaseEm(fim), cursor t) ──► regras/* ──► Conta simulada
        │
        ▼
runs/backtest/<rodada>/{config.json, ordens.jsonl, execucoes.parquet, posicoes.parquet, trades.parquet,
                        eventos.parquet, ir.parquet, patrimonio.parquet, metricas.json, motor.log,
                        dashboard.html, revisor/}
```

## Design de Implementação

### Interfaces Principais

```python
class Ordem(BaseModel):                     # contrato v1 (schemas/ordem.v1.json)
    versao: Literal[1]; data_decisao: date; id_tese: str; tese: str
    acao: Literal["abrir", "fechar", "ajustar"]
    instrumento: Literal["acao", "call", "put", "trava_alta", "trava_baixa",
                         "venda_coberta", "put_coberta"]
    ativo: str; series: list[str] = []      # pernas de opção, quando houver
    stop: float | None; alvo: float | None
    referencia_gatilho: Literal["objeto", "premio"] = "objeto"
    conviccao: int = Field(ge=1, le=5); prazo_pregoes: int | None

class Motor:
    def __init__(self, painel: PainelPIT, estado: EstadoMotor): ...  # o estado é a entrada canônica (o mesmo objeto)
    @classmethod
    def novo(cls, painel: PainelPIT, cfg: CfgBacktest, conta: Conta | None = None, *,
             capital_inicial: Decimal | None = None) -> Motor: ...  # Motor(painel, EstadoMotor.inicial(...))
    def rodar(self, ordens: Iterable[Ordem], inicio: date, fim: date) -> ResultadoRodada: ...
    def avancar(self, t: date, ordens: list[Ordem]) -> Conta: ...   # Paper trading (RF-38): as duas fases, idempotente
    def executar(self, feito: Plano, ordens: list[Ordem] | None) -> Conta: ...  # as fases de estado.plano(...)
    def processar_ate_fechamento(self, t: date) -> Conta: ...   # passos 1–9 (ADR 0011)
    def receber_ordens(self, t: date, ordens: list[Ordem]) -> None: ...  # passo 10
    def estado(self) -> EstadoMotor: ...                        # o que o pregão seguinte lê (JSON em backtest.estado)
    @classmethod
    def retomar(cls, painel: PainelPIT, estado: EstadoMotor) -> Motor: ...  # Motor(painel, cópia do estado)
```

```python
class PainelPIT:
    def em(self, t: date) -> "VisaoPregao": ...   # só avança; t < cursor → erro
    # VisaoPregao.precos(), .opcoes(), .proventos(), .cdi() filtram liberado_em <= t
    # Acesso a qualquer linha com data/liberado_em > t levanta AcessoFuturoError
```

**Ordem dos passos dentro do pregão t** (fixa e testada):

1. `painel.em(t)`.
2. Eventos com data-ex = t: ajustes de quantidade e preço médio; registro de direitos a proventos para posições existentes no fechamento da data-com.
3. Execução, no leilão de abertura de t, das Ordens recebidas em t−1 e das saídas agendadas.
4. Gatilhos intradiários (mín/máx de t) sobre todas as posições, inclusive as abertas no passo 3 (que viram day trade se fecharem em t).
5. Créditos de proventos com pagamento em t; rendimento CDI do caixa de t−1.
6. Se t é vencimento: exercício/pó. Se t é data-com: checagem de exercício antecipado das calls americanas vendidas.
7. Prazos vencidos → saída agendada para t+1.
8. Marcação a mercado no fechamento de t; registro de posições e patrimônio.
9. Se t é o último pregão do mês: apuração de IR. Se t é o último pregão do mês seguinte a uma apuração: débito do DARF.
10. Recebimento das Ordens com `data_decisao = t`: validação, dimensionamento com o patrimônio de t e fila para t+1.

### Modelos de Dados

- **Ordem**: acima. Um JSONL por Rodada; uma Rodada registra `contrato_ordem: 1`.
- **Dimensionamento** (`risco.py`): risco da operação = `patrimonio × 1% × f(conviccao)`, com `f = {1: .2, 2: .4, 3: .6, 4: .8, 5: 1.0}`. Para ação: `qtd = risco / (entrada − stop)`, arredondado ao lote. Para opção comprada: `qtd = min(risco/perda_até_stop, patrimonio × 2% / prêmio)`. Tetos padrão em `config/backtest.yaml`: 20% por ativo, 35% por setor, 10% em prêmio de opções compradas, exposição bruta ≤ 100%. Tudo isso é editável pelo revisor e versionado na Rodada.
- **Slippage** (`execucao.py`): ações/ETFs em bps por faixa de volume financeiro médio de 21 pregões: ≥ R$ 100 mi → 5 bps; ≥ R$ 20 mi → 10; ≥ R$ 5 mi → 25; abaixo → 50. Opções: `max(1 tick, k × prêmio)` com k = 2%/5%/10% por faixa de volume da série. Participação ≤ 10% do volume do pregão; o excedente fica sem execução e é registrado.
- **Lote**: ações em lote padrão 100 com fracionário permitido para o resto; opções em múltiplos de 100. O lote de ETFs e BDRs vem do cadastro (PRD #1).
- **Custos** (`config/regras/custos.yaml`): lista de vigências com taxas por tipo, conforme `docs/custos-e-tributacao.md`. Execução na abertura usa a taxa de **leilão**. O exercício usa a taxa à vista sobre strike × quantidade.
- **IR** (`ir.py`):
  - categorias `comum` e `day_trade`;
  - custo médio ponderado por ativo; day trade identificado por compra e venda do mesmo ativo no mesmo pregão (FIFO);
  - isenção quando as vendas de ações à vista no mês ≤ R$ 20 mil (exclui ETF, opções e ações vendidas por exercício);
  - prêmio incorporado ao custo ou ao preço no exercício; opção que vira pó = ganho ou perda no vencimento;
  - IRRF de 0,005% (venda à vista; soma positiva de prêmios do dia; não no exercício) e de 1% em day trade, abatidos do DARF;
  - prejuízo transportado sem prazo por categoria.
- **Trades** (`trades.parquet`): id_tese, instrumento, pernas, entrada/saída (data, preço, quantidade), motivo de saída (`stop|alvo|prazo|fechamento|exercicio|po|deslistagem|exercicio_antecipado`), P&L bruto e líquido, custos, MFE/MAE, `alvo_antes_do_stop`.
- **Patrimônio** (`patrimonio.parquet`): t, caixa, valor das posições, patrimônio, retorno diário, CDI do dia, IBOV, BOVA11.

### Interfaces de Linha de Comando e Agentes

| Comando | Comportamento |
|---|---|
| `mercado backtest rodar --ordens <jsonl> --split treino [--config X] [--incluir-teste]` | Roda uma Rodada; sem `--incluir-teste`, o Split Teste é recusado |
| `mercado backtest referencia <estrategia> --split S [--sementes 20] [--permitir-nao-apta]` | Gera as Ordens da estratégia pregão a pregão e roda (uma Rodada por semente na aleatória) |
| `mercado backtest comparar <rodada> <rodada> …` | Dashboard comparativo |
| `mercado backtest sanidade [--permitir-nao-apta]` | Roda benchmarks, venda coberta e aleatória (20 sementes) em Treino e Validação, mais custos +50%, e verifica as tolerâncias do PRD; saída 0 aprovada, 1 reprovada, 2 recusada (base não apta) |
| `mercado backtest avancar --conta <dir> [--ordens <jsonl>] [--pregao D] [--criar [--config X]]` | Avança a Conta persistida um pregão (Paper trading): com `--ordens`, o pregão inteiro; sem elas, só até o fechamento (a Conta espera as Ordens do pregão, ADR 0011). Um `--ordens` sem nenhuma Ordem (sem data) é do último fechamento: repetido, nunca abre um pregão novo (o pregão seguinte inteiro sem Ordens pede `--pregao`). Idempotente no mesmo pregão com as mesmas Ordens; recusa (saída 2) base não apta, base sem o pregão seguinte, pregão fora de ordem, outras Ordens num pregão já feito, linhas inválidas no JSONL e Conta em uso por outro avanço; `--criar` só deixa a Conta criada se o primeiro pregão for processado |

Sem agentes neste PRD. O PRD 4 grava as Ordens do analista; o PRD 5 lê `revisor/`.

## Pontos de Integração

- **Base de dados (PRD #1)**: via `PainelPIT` construído com `BaseEm`. Base não apta → `BaseNaoApta` → Rodada recusada.
- **Precificação de opções (PRD #1)**: a marcação por modelo reusa as funções de `derivados/opcoes_gregas` (vollib/QuantLib), sem reimplementar.
- **Sem rede, sem LLM** durante a simulação.
- **Plotly** (biblioteca Python, `include_plotlyjs=True`) para o HTML autocontido; tabela de trades com filtro em JS simples embutido.

## Integridade da Avaliação

- **Anti-lookahead**: o `PainelPIT` é a única fonte de dados do motor. Ele só avança e levanta `AcessoFuturoError` em qualquer leitura com data ou `liberado_em` > t. Teste de propriedade: em execuções com Ordens aleatórias, nenhuma leitura excede o cursor (contador instrumentado), e substituir os dados futuros por lixo (NaN / preços × 1000) após t não altera nenhum resultado até t.
- **Ordem de D nunca usa preço de D**: a execução ocorre no passo 3 do pregão seguinte, testado com fixture em que o preço de abertura de D+1 difere do fechamento de D.
- **Splits**: cada Rodada cobre um Split com capital inicial de R$ 100 mil. O Teste exige `--incluir-teste` e registra isso no `config.json`. `relatorio/revisor.py` exporta trades só do Treino, `metricas.json` agregado da Validação e nada do Teste.
- **Sobrevivência e eventos**: deslistados e eventos vêm da base. Posição em deslistado é liquidada no último pregão negociado.
- **Reprodutibilidade**: sem relógio do sistema, sem aleatoriedade fora das sementes declaradas. O `config.json` guarda o hash das Ordens, o `carga_id` da base, as versões de config e regras e o commit do código. Teste: duas execuções produzem Parquets e métricas idênticos byte a byte. A reprodução byte a byte vale com o mesmo estado da sanidade: `metricas.json["suspeita"]` é o único campo que lê estado de fora das entradas da Rodada (o `runs/backtest/sanidade/<chave>.json` da mesma base e código, ver "Rodada suspeita"), e uma sanidade reprovada (ou aprovada depois) muda esse campo nas Rodadas da chave.
- **Rodada suspeita**: se `sanidade` estiver fora da tolerância no mesmo `carga_id` e commit, a Rodada é marcada como `suspeita` em `metricas.json`.

## Abordagem de Testes

TDD: cada componente começa pelos testes. Fixtures sintéticas pequenas (um "mercado de brinquedo" com 3 ativos, 1 objeto de opções e 60 pregões, com resultados calculados à mão) e um recorte real da base para integração.

### Testes Unidade

- `regras/custos` e `regras/tributacao`: escolha da vigência na fronteira de datas; cada tipo de taxa; JCP 15% vs 17,5%.
- `ordens`: validação (instrumento proibido, fora do Universo, stop incoerente).
- `risco`: dimensionamento por convicção; tetos; arredondamento ao lote; recusa abaixo do lote.
- `execucao`: abertura D+1; sem negócio → não executa; slippage por faixa; participação de 10%.
- `gatilhos`: gap além do stop; stop e alvo no mesmo pregão → stop; gatilho pelo objeto vs pelo prêmio; prazo.
- `eventos`: desdobramento 1:2 e grupamento 10:1 com posição aberta e fração em dinheiro; direito na data-com e crédito no pagamento; deslistagem.
- `opcoes/estruturas`: exercício ITM ≥ R$ 0,01 e pó; vencimento pré e pós 2021; exercício antecipado por dividendo; invariantes de cobertura de trava e venda coberta; put coberta com caixa insuficiente → recusada.
- `marcacao`: opção sem negócio marcada por IV do último negócio.
- `ir`: isenção ≤ R$ 20 mil (ações sim, ETF não); day trade a 20% com IRRF de 1%; compensação por categoria; prêmio no custo no exercício; DARF no mês seguinte.
- `metricas`: Sharpe sobre CDI, drawdown, MFE/MAE em séries sintéticas com valor conhecido.
- `painel`: `AcessoFuturoError`; cursor só avança.

### Testes de Integração

- Mercado de brinquedo: Rodada completa com cada Estratégia de referência; patrimônio = caixa + posições em todo pregão; nenhuma posição de ação negativa; nenhuma opção vendida descoberta.
- Propriedade anti-lookahead (hypothesis): dados futuros adulterados não mudam o passado.
- Reprodutibilidade byte a byte.
- `avancar` pregão a pregão produz o mesmo resultado que `rodar` no mesmo período (com o `fim` da Rodada no último pregão do mês e nada pendente nele: o fechamento da Rodada não tem equivalente no Paper trading); a Conta persistida, avançada pela `BaseEm(t)` de cada pregão, grava os mesmos bytes que a Rodada em `ordens.jsonl` e nos Parquets de execuções, posições, eventos, IR e patrimônio.
- Dashboard gerado abre (HTML válido, plotly embutido, sem requisições externas: busca por `http` em `<script src>`).

### Testes de Sanidade / Regressão de Resultados (base real)

- Buy & hold BOVA11: erro ≤ 0,5 p.p./ano frente ao retorno ajustado do ETF.
- 100% CDI: erro ≤ 0,01% no período.
- Aleatória (≥ 20 sementes): média dentro de benchmark − custos ± 2 desvios, por Split.
- Venda coberta mensal: contagem de exercícios e pós coerente com o fechamento do objeto em cada vencimento.
- Desempenho: Rodada de 2012–2025 de uma estratégia de referência em ≤ 5 minutos.

## Sequenciamento de Desenvolvimento

### Ordem de Construção

1. **Regras de custos e tributação + configs com vigência** (puras, sem dependências).
2. **PainelPIT + Conta + Ordens + risco + execução de ações + motor mínimo** (ações compradas, caixa, CDI) + benchmark 100% CDI e buy & hold.
3. **Gatilhos + eventos corporativos + proventos + deslistagem.**
4. **IR mensal completo.**
5. **Opções**: compra de call/put, marcação por modelo, vencimento/exercício, estruturas (travas, venda coberta, put coberta), exercício antecipado.
6. **Métricas por Split + persistência + visão do revisor.**
7. **Estratégias de referência** (momentum, venda coberta, aleatória) + `sanidade`.
8. **Dashboard por Rodada + comparativo.**
9. **`avancar` (Paper trading)** + teste de equivalência com `rodar`.

### Dependências Técnicas

- PRD #1 implementado e Base apta (para integração e sanidade). Do 1 ao 5, desenvolvimento com o mercado de brinquedo.
- Bibliotecas: polars, pydantic, plotly, hypothesis; reuso de vollib/QuantLib via PRD #1.

## Monitoramento e Observabilidade

- `eventos.parquet` registra cada fato da simulação (ordem recebida, recusada com motivo, ajustada, executada, não executada, gatilho, provento, exercício, IR), que é a trilha de auditoria.
- Log `runs/backtest/<rodada>/motor.log` com contagens por pregão em DEBUG e resumo em INFO (sem data/hora: o arquivo é reprodutível byte a byte; avisos em WARNING também chegam ao terminal).
- `metricas.json` inclui contadores de saúde: Ordens recusadas e não executadas, opções marcadas por modelo, leituras do painel e pregões. O tempo de execução fica fora dos artefatos (reprodutíveis byte a byte) e só aparece no terminal da CLI.
- O dashboard mostra o status `suspeita` em destaque.

## Considerações Técnicas

### Decisões Principais

- **Motor próprio orientado a eventos** (escolha do usuário): backtrader, vectorbt e nautilus não cobrem opções da B3, IR brasileiro, exercício nem a garantia de ponto-no-tempo da base.
- **PainelPIT pré-carregado com guarda** em vez de `BaseEm(t)` a cada pregão (ADR 0010): ~3.500 consultas DuckDB por Rodada tornariam a meta de 5 minutos inviável. A guarda e o teste de adulteração mantêm a mesma garantia.
- **Execução no leilão de abertura** com a tarifa de leilão: é o que de fato acontece numa ordem enviada antes da abertura.
- **Gatilho pelo objeto ou pelo prêmio por Ordem** (escolha do usuário); o padrão é o objeto, porque funciona com opção ilíquida.
- **Custo médio ponderado** para o IR (regra brasileira) e FIFO só para identificar day trade.
- **Estruturas como objetos de primeira classe**: garantir a cobertura de travas e vendas cobertas é invariante do motor, não responsabilidade do analista.
- **Plotly autocontido**: abre offline. Servidor local rejeitado por fricção.

### Riscos Conhecidos

| Risco | Mitigação |
|---|---|
| Tabelas de emolumentos pré-2025 incertas ([?]) | Valores em config com fonte e marca de incerteza; impacto pequeno (centésimos de %); análise de sensibilidade (+50% nos custos) no relatório de sanidade |
| Abertura de opções raramente negocia | Regra "só com negócio" + slippage alto em séries ilíquidas; métrica de Ordens não executadas |
| Complexidade do IR (exercício, day trade, compensação) | Casos de teste derivados da IN 1.585 com resultado calculado à mão |
| Exercício pré-2021 era manual | Modelado como exercício se ITM; marcado nos eventos |
| Dashboard pesado com muitos trades | Amostragem da curva diária no zoom-out, tabela paginada |
| PainelPIT consumir muita memória | Carregar só o Universo do Split + ativos com posição + objetos de opções do Universo |

### Conformidade com Padrões

- `CLAUDE.md`: ponto-no-tempo (PainelPIT + teste de adulteração); Teste travado (`--incluir-teste`, visão do revisor); termos canônicos (Ordem, Estratégia de referência, Conta simulada, Regras de risco, Split, Rodada).
- ADR 0001 (motor sem LLM, lê Ordens do disco); ADR 0002 (Splits e visibilidade); ADR 0003 (Métrica-alvo calculada em `metricas.py`); ADR 0004 (regras de risco em config editável pelo revisor); ADR 0007 (dados via `BaseEm`, com a exceção controlada do ADR 0010).
- Regras de mercado centralizadas em `mercado.regras` (custos, tributação, opções, calendário, ajuste).

### Arquivos relevantes e dependentes

- **Criar**: `src/mercado/regras/{custos,tributacao}.py`, `config/regras/{custos,tributacao}.yaml`, `config/backtest.yaml`, `schemas/ordem.v1.json`, `src/mercado/backtest/{ordens,painel,conta,estruturas,risco,execucao,gatilhos,eventos,marcacao,ir,motor,metricas,persistencia}.py`, `src/mercado/backtest/estrategias/*.py`, `src/mercado/backtest/relatorio/{dashboard,comparativo,revisor}.py`, `tests/{unit,integracao,sanidade}/backtest/`, `tests/fixtures/mercado_brinquedo/`.
- **Modificar**: `src/mercado/regras/opcoes.py` (vencimento e exercício por época), `src/mercado/cli.py` (grupo `backtest`).
- **Referência**: `docs/custos-e-tributacao.md`, `tasks/prd-dados-b3/techspec.md`.
- **Dependentes**: PRD 4 (grava Ordens), PRD 5 (lê `revisor/` e `metricas.json`, edita `config/backtest.yaml`), PRD 6 (`avancar`).
