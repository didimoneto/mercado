# Memoria da Tarefa: task_7.md

## Snapshot do Objetivo
As cinco Estratégias de referência (Ordens no contrato v1, decididas pregão a pregão pelo PainelPIT), os comandos
`mercado backtest referencia` e `mercado backtest sanidade` (tolerâncias do PRD em Treino e Validação, sensibilidade a
custos +50%) e a marca `suspeita` das Rodadas.

## Decisoes Importantes
- **Estratégia decide no fechamento de cada pregão** (`estrategias.base.Estrategia.decidir(visao, conta)`), não gera
  um JSONL antes: `Motor.rodar(..., decisor=)` chama o decisor depois dos passos 1–9 com a Conta de t e junta as
  Ordens às do dia (passo 10). A estratégia lê o mercado só por um **PainelPIT próprio** (aberto na mesma
  `BaseEm(fim do Split)`, `painel_da_base(historico_dias=, opcoes_de=)`), para não mexer no contador de leituras do
  painel do motor: assim o `ordens.jsonl` gravado, rodado com `rodar`, reproduz a Rodada **byte a byte** (teste
  `test_estrategia_reproduz_byte_a_byte_pelo_ordens_jsonl`) — é a reconciliação com a techspec ("estratégias → Ordens
  JSONL") e o ADR 0001 (o motor continua lendo Ordens).
- `rodada.rodar_estrategia_e_gravar(estrategia, pedido, cfg, ...)`; `rodar_e_gravar` ganhou `permitir_nao_apta`;
  `RodadaGravada.ordens`; `_Simulacao` tem `ordens` e `base_apta`.
- Configs: `config/estrategias.yaml` (`estrategias.config.CfgEstrategias`, `config` de cada estratégia resolvido a
  partir da pasta do arquivo). bh, cdi e venda coberta usam `backtest_benchmark.yaml`; momentum e aleatória, a do
  analista (`backtest.yaml`).
- **Venda coberta**: só propõe a call se o objeto é `objeto_opcoes` do Universo de t (BOVA11 só desde 2020-04);
  mensal = ~~vencimento a ≤ 4 dias do `vencimento_nominal` do mês~~ (substituído, ver "Correções da review": `regras.opcoes.eh_vencimento_mensal`); sobra < 100 ações sem estrutura → `fechar` e
  recompra. Painel novo: `VisaoPregao.series_negociadas(objeto)`, `.pregoes_anteriores(n)`, `.calendario`.
- **Momentum**: rebalanceia no primeiro pregão de cada mês em que decide; retorno ajustado só por
  `TIPOS_DE_RAZAO` (a subscrição também tem `fator` — não usar!); ETFs fora; empate pelo ticker.
- **Aleatória**: `random.Random(semente)`; frações sorteadas viram `Decimal` com 6 casas.
- **Custos +50%** (substituído, ver "Correções da review": `TabelaCustos`/`Cobranca` explícitas): `regras.custos.multiplicador_de_custos(fator)` (ContextVar) aplicado pelo Motor em
  `processar_ate_fechamento`/`receber_ordens` com `cfg.execucao.multiplicador_custos` (campo novo, padrão 1, fora do
  YAML) — entra no `config.json`/nome da Rodada. `referencia.com_custos(cfg, m)` muda também a versão
  (`+custosx1.5`).
- **Sanidade** (`backtest/sanidade.py` puro + `backtest/referencia.py` orquestra): checagens `bh_bova11`, `cdi`,
  `aleatoria` (faixa ± 2σ com benchmark de mesma exposição BOVA11/CDI e custos = emolumentos + IR), `aleatoria_sem_lucro`
  (t ≤ 2, decisão: **gate** que marca suspeita; pendência), `venda_coberta` (desfecho x fechamento do objeto na base;
  `ok=None` sem vencimentos), `desempenho` (≤ 300 s/Rodada), `sensibilidade_custos` (bh com custos +50% ≤ bh).
  Referências lidas direto da `BaseEm` (preço ajustado, CDI de `macro`, fechamentos brutos).
- **Suspeita**: resultado em `runs/backtest/sanidade/<carga>-<commit12>-<diff12|limpo>.json`; `rodar_e_gravar`
  marca as Rodadas novas com a mesma chave; `marcar_rodadas` regrava `metricas.json` + `revisor/metricas.json` das
  existentes (e desmarca se uma sanidade posterior aprova). Base não apta (`--permitir-nao-apta`) → sempre suspeita.
  Sem commit (sem git) não há chave. `Metricas.suspeita` continua `str | None`.
- CLI: `referencia` (0/2/1 como `rodar`; estratégia desconhecida = 2) e `sanidade` (0 aprovada, 1 reprovada, 2 recusada).

## Aprendizados
- Context7 não disponível nesta sessão (só ToolSearch de ferramentas deferidas sem context7); usadas as APIs já em uso
  no repo (pydantic 2, polars, typer) e introspecção.
- Base real: Rodada de 2012–2019 (bh, aleatória, momentum) em ~10 s; venda coberta na Validação ~9 s.
- No brinquedo, o buy & hold **reprova** a tolerância anual (0,95 p.p./ano: o custo de entrada anualizado em 59
  pregões) — esperado; só a base real mede a tolerância.
- Baseline da suíte: 2372 testes, 2367 passed, 5 failed (Vault real, pré-existentes).

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/backtest/estrategias/{__init__,base,config,bh_bova11,cdi,momentum,venda_coberta,aleatoria}.py`,
  `src/mercado/backtest/{sanidade,referencia}.py`, `config/estrategias.yaml`,
  `tests/unit/backtest/{test_estrategias,test_sanidade,test_painel_estrategias,test_custos_sensibilidade,test_cfg_estrategias}.py`,
  `tests/integracao/backtest/test_backtest_referencia.py`, `tests/sanidade/backtest/test_sanidade_base_real.py` (`-m lento`).
- Modificados: `src/mercado/backtest/{motor,painel,rodada,config,__init__}.py`, `src/mercado/regras/custos.py`,
  `src/mercado/cli.py`, `tasks/prd-backtest/techspec.md`, `tasks/PENDENCIAS.md`.

## Erros e Correcoes
- Momentum usava todo `fator` não nulo → a subscrição (fator 0,1) derrubava BBDC4 → só `TIPOS_DE_RAZAO`.
- Venda coberta na Validação real propunha calls antes de 2020-04 (90 recusas) → checa `objetos_opcoes()`.

## Pronto para Proxima Execucao
- Tarefa 8: `runs/backtest/sanidade/` **não é Rodada** (pular ao listar `runs/backtest/*`, junto com `.gravando-*`/
  `.antigo-*`); `metricas.json["suspeita"]` é texto ou null.
- Tarefa 9 (substituído, ver "Correções da review — rodada 2"): ~~`avancar` precisa passar por `processar_ate_fechamento`/`receber_ordens` (é lá que o multiplicador de
  custos entra)~~; toda fábrica de execução recebe a tabela `cfg.custos()` explicitamente; `Motor.rodar(decisor=)` é o mesmo padrão que o analista ao vivo pode usar.

## Follow-up Notes
- O resultado da sanidade guarda tempos medidos (não é reprodutível byte a byte; não é artefato de Rodada).
- Momentum ignora proventos em dinheiro (momentum de preço).
- Sanidade oficial pendente de base apta (PENDENCIAS).
- Processo: estratégias implementadas e testadas na mesma etapa (não estritamente RED→GREEN por componente).

## Correções da review thermo-nuclear (2026-10-11)
- Vencimento mensal da venda coberta: `regras.opcoes.eh_vencimento_mensal(v, cal)` (canônico, `vencimento_padrao`);
  a estratégia passa `visao.calendario`. `VendaCoberta(cfg, lote_opcoes=...)` agora exige o lote (de `opcoes.lote`).
- `RodadaGravada` ganhou `chave: ChaveSanidade` e `base_apta: bool` (antes de `ordens`); a sanidade usa esses campos.
- `sanidade.texto_suspeita` é a única composição do texto `suspeita`; gravações com `mercado.arquivos.gravar_atomico`.
- `referencia`: `SementesInvalidas(ValueError)`; `rodar_referencia(nome: str)` valida por
  `estrategias.nome_estrategia`; `rodar_sanidade` = `_rodadas_do_split` + `_checagens_do_split`.
- CLI `referencia`: só `EstrategiaDesconhecida`/`SementesInvalidas`/Split/base viram 2; `ValueError` interno sai 1.
- **Custos sem ContextVar**: `TabelaCustos` (vigências × fator), `custos_vigentes()`, `CfgBacktest.custos()`. Toda
  fábrica de execução com custo recebe `custos=` explicitamente (`comprar_posicao`, `vender_posicao`,
  `execucao_de_perna`, `exercicio.vencer(e, visao, conta, custos)`); sem tabela e com `tipo_custo` → `ValueError`.
  A nota antiga "Tarefa 9: o multiplicador entra em processar_ate_fechamento/receber_ordens" fica obsoleta: `avancar`
  herda os custos da config pelos mesmos caminhos, sem contexto a ativar.
- `estrategias.config`: `config` resolvido por `field_validator` com `context={"pasta": ...}` na carga.
- Momentum: `FOLGA_INICIO_PREGOES = 5` (preço do início da janela no máximo 5 pregões antes do início).
- Techspec: reprodução byte a byte condicionada ao mesmo estado da sanidade (`suspeita`).
- Suíte: 5 failed (Vault real, pré-existentes), 2447 passed; ruff/mypy limpos.

## Correções da review thermo-nuclear — rodada 2 (2026-10-11)
- **`Cobranca`** (`regras.custos`): dataclass frozen `(tipo: TipoCusto, tabela: TabelaCustos)` com `.custo(t, bruto)`;
  `TabelaCustos.cobranca(tipo)` a monta. As fábricas recebem um único `cobranca: Cobranca | None` (None = sem custo):
  `comprar_posicao` (obrigatória), `vender_posicao`, `execucao_de_perna` (posicional, no lugar de `tipo_custo`),
  `_PernaNoLeilao.executar`, `_fluxo`, `exercicio._encerrar_perna`/`_liquidar_pernas`. `execucao._taxa` e a guarda de
  `execucao_de_perna` sumiram; `Execucao.tipo_custo` = `cobranca.tipo` (na perna, só com financeiro > 0).
  `exercicio.vencer(e, visao, conta, custos: TabelaCustos)` e `_entregar_objeto(custos=)` continuam recebendo a tabela
  (escolhem o tipo por perna).
- **`custo(data, tipo, valor, *, tabela: TabelaCustos)`**: tabela obrigatória, sem `isinstance` nem fallback (a
  `TabelaVigencias` crua não é mais aceita); quem quer as taxas vigentes passa `custos_vigentes()`. Os testes de
  `regras` envolvem a tabela em `TabelaCustos(tabela_teste)`. Teste novo: `custo` sem tabela → `TypeError`.
- `referencia`: `_Contexto` (cfg, runs, cfg_dados, calendario, permitir_nao_apta, avisar) + `_rodar(contexto, nome,
  split, *, sementes, multiplicador_custos)` de módulo (sem closure nem Protocol `_Rodar`); `_RodadasDoSplit(cdi,
  vigentes: _Conjunto, sensivel: _Conjunto)`, `_Conjunto(bh, vc, aleatorias)`. A ordem de `rodadas` no resultado da
  sanidade agora é cdi, bh, vc, aleatórias, depois o conjunto sensível.
- `sanidade.ChaveSanidade.do_config` lê o `config.json` por um contrato pydantic (`_ChaveNoConfig`: `base.carga_id`,
  `codigo.commit`, `codigo.diff_sha256`, obrigatórios, `str | None`); `ValidationError` se faltar.
- `estrategias.criar_estrategia(nome: NomeEstrategia, ...)`: um `match` com os cinco casos (semente checada no
  `case "aleatoria"` e no `case _ if semente is not None`), sem dict de lambdas nem revalidação do nome.
- `Estrategia.nome` docstring aponta `NomeEstrategia`/`criar_estrategia`; `RodadaGravada.ordens` obrigatório.
- Docs: `MEMORY.md` (handoff de custos), `PENDENCIAS.md` (vencimento mensal da venda coberta).
- Suíte (rodada 2): 5 failed (Vault real, pré-existentes), 2449 passed; ruff/format/mypy limpos.

## Rodada 3 da review (thermo-nuclear)
- `persistencia.diretorios_de_rodadas(runs, *, ignorar=())`: o único jeito de listar as Rodadas em `runs/backtest/`.
  Ignora `.gravando-*`, `.antigo-*` e qualquer nome oculto, além de `ignorar` (a sanidade passa `DIR_SANIDADE`).
  `marcar_rodadas` o usa. **Tarefa 8: usar este helper** (não usar `glob("*/config.json")`, que no Python 3.12 casa
  diretórios ocultos).
- `exercicio.vencer(..., cfg: CfgBacktest)` substitui o `custos: TabelaCustos` de antes. Todos os caminhos de
  exercício e execução derivam a tabela com `cfg.custos()`. Isso substitui a linha anterior desta memória sobre
  `vencer` receber a tabela.
- `CfgSanidade`: `sementes_sensibilidade <= sementes` (validator). A sensibilidade pareia as aleatórias por
  `zip(vigentes, sensivel)`, porque as sementes da sensibilidade são um prefixo das vigentes.
- `rodar_referencia(nome: NomeEstrategia)`: a CLI valida o nome com `nome_estrategia` (borda).
  `RodadaReferencia.multiplicador_custos` fica só para a linha de progresso.
- Docstrings: o resultado da sanidade fica em `<runs>/sanidade/<chave>.json` (padrão `runs/backtest/sanidade/`).
- Suíte: 5 failed (Vault real, pré-existentes), 2452 passed. ruff, format e mypy limpos.
