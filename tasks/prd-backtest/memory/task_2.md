# Memoria da Tarefa: task_2.md

## Snapshot do Objetivo
Esqueleto funcional do motor: `PainelPIT` com guarda anti-futuro, Conta simulada, contrato de Ordem v1, Regras de
risco, execução de ações na abertura de D+1 e laço com os 10 passos; buy & hold e 100% CDI de ponta a ponta no
mercado de brinquedo; CLI `mercado backtest rodar`.

## Decisoes Importantes
- **Benchmark x Regras de risco** (tensão PRD RF-30 × objetivo de fidelidade do buy & hold): `config/backtest.yaml`
  (regras do analista, `versao: padrao-1`) + `config/backtest_benchmark.yaml` (mesmas regras, teto por ativo/setor
  100% e `exigir_stop: false`, `versao: benchmark-1`). Ordem sem stop: recusada se `exigir_stop`; senão só tetos e
  caixa dimensionam. Pendência do usuário registrada. Não foi criado campo `quantidade` na Ordem.
- `CfgBacktest` (`backtest/config.py`) reusa `ModeloRegra`/`Percentual`/`DecimalTexto` de `regras.vigencia`
  (números como texto, `*_pct` → fração). `fator_conviccao` é **lista de 5** (índice = convicção − 1; mapa com chave
  int não sobrevivia ao dump JSON) e `instrumentos_permitidos` é **tupla** (frozenset sairia em ordem variável no
  dump → quebraria a reprodutibilidade byte a byte da tarefa 6). `CfgRisco.fator(conviccao)`.
- Splits em `backtest/splits.py` (ADR 0002); `split_da_rodada(nome, incluir_teste=)` levanta `SplitTravado`
  (não `Teste...`: pytest coleta classes `Test*`).
- `PainelPIT(inicio, fim, pregoes, precos, macro, universo, empresas, indices, proventos)` recebe quadros; em produção
  `abrir_painel(inicio, fim, extras=, cfg=)` / `painel_da_base(base, inicio, fim=, extras=)` leem via `BaseEm(fim)`
  (`base.sql`/`precos`/`macro`/`proventos`; setor de `empresas_versoes` por versão liberada). Carrega tickers do
  Universo (acoes_etfs ∪ objeto_opcoes) dos meses desde o anterior ao início + `extras` (`ATIVO_REFERENCIA="BOVA11"`),
  preços do lote padrão (`tpmerc 010`) desde `HISTORICO_DIAS=60` antes. **Cadeias de opções não são carregadas**
  (tarefa 5 acrescenta).
- Guarda: `em(t)` só avança (`CursorRetroativo`; mesmo t permitido), `t > fim` → `AcessoFuturoError`; leitura com
  data > t → `AcessoFuturoError`; linha com `liberado_em > t` fica invisível; `_entregue` confere de novo na saída e
  atualiza `maior_data_lida`; `acessos` conta cada leitura. Exceção declarada: a lista de pregões (calendário).
- `VisaoPregao`: `barra(ticker, d=None)`, `ultima_barra`, `volume_medio(ticker, n)` (n pregões **antes** de t; sem
  negócio = 0; média sobre os disponíveis), `cdi(data_ref)`, `ultimo_cdi()`, `ibov()`, `universo()`,
  `objetos_opcoes()`, `setor(ticker)`, `proventos()`.
- Conta: caixa nunca negativo (`CaixaInsuficiente`), venda > posição → `PosicaoInsuficiente`, custo médio inclui os
  custos de compra; venda não muda o custo médio. CDI entra **sem arredondar** (financeiro e custos ao centavo).
- Risco: preço de referência = último fechamento até D; stop ≥ referência ou alvo ≤ referência → recusa; tetos em
  reais (ativo, exposição bruta, caixa livre, setor quando há setor) descontando o `Comprometido` do dia; uma
  posição por ativo (abrir de novo → recusa "use ajustar ou fechar"); instrumentos de opções → "ainda não é simulado
  pelo motor"; fora de `instrumentos_permitidos` → "não permitido pelas Regras de risco".
- Fechar e abrir no mesmo pregão: o motor recebe fechamentos e ajustes antes das aberturas e o fechamento libera o
  valor da posição ao fechamento de D (`Comprometido.fechando`); no leilão vendas executam antes das compras e a
  compra é limitada ao caixa real.
- Execução: abertura de t ± slippage (bps da faixa do volume médio de 21 pregões antes de t), tick de R$ 0,01 contra a
  Ordem (ROUND_CEILING/FLOOR); participação ≤ 10% da `quantidade` do pregão; compra limitada ao caixa
  (`maximo_pelo_caixa`); custo `custo(t, "leilao", financeiro)`. Excedente não vai para o pregão seguinte.
- Motor: `processar_ate_fechamento(t)` (passos 1–9) / `receber_ordens(t, ordens)` (passo 10) com checagem de ordem
  das fases; `rodar(ordens, inicio=None, fim=None)`; `resultado()`. Passos 2, 4, 6, 7, 9 são métodos `_passo_*` com
  log DEBUG (no-op explícito). Ordem no último pregão → `NaoExecutada("a Rodada terminou...")`.
- `backtest/rodada.py`: `executar_rodada(ordens, PedidoRodada(split, incluir_teste), cfg, cfg_dados=)` abre
  `BaseEm(split.fim)` e monta o painel dos pregões do Split. CLI: 0 ok, 2 recusada (base não apta, Teste sem flag,
  Split/config inválidos), 1 erro. Nada é persistido ainda (tarefa 6).
- `schemas/ordem.v1.json` gerado com `mercado.vault.esquema_json.gravar` (`uv run python -m mercado.backtest.ordens`).
  Stop/alvo são `Decimal` (techspec dizia float; Etapa 4b pede Decimal para dinheiro) e lidos do JSON sem float.

## Aprendizados
- Context7 indisponível nesta sessão (ToolSearch "context7" sem resultado); usei pydantic 2/polars já usados no repo.
- `uv run pytest -q` baseline: 1827 testes, 1822 passed, 5 failed (Vault real, `VazamentoNaCopia` 'drawdown' do Lote
  risco-001 em staging — pré-existente, já em PENDENCIAS).
- Testes do repo sem `__init__.py`: nomes de arquivo de teste precisam ser únicos (já existe `tests/unit/test_config.py`
  e `tests/integracao/test_anti_lookahead.py`; por isso `test_cfg_backtest.py` e `test_backtest_anti_lookahead.py`).
- `tests/fixtures/mercado_brinquedo` é importável como `fixtures.mercado_brinquedo` (rootdir `tests/` no sys.path).
- Base real (não apta) explorada com `permitir_nao_apta`: painel do Treino em ~2,8 s (1.976 pregões, 104 tickers);
  buy & hold BOVA11 2012–2019 com a config de benchmark: +94,1%.

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/backtest/{__init__,splits,config,painel,ordens,conta,risco,execucao,motor,rodada}.py`,
  `config/backtest.yaml`, `config/backtest_benchmark.yaml`, `schemas/ordem.v1.json`,
  `tests/fixtures/mercado_brinquedo/{__init__.py,esperado.py,LEIAME.md}`,
  `tests/unit/backtest/test_{painel,ordens,conta,cfg_backtest,risco,execucao,motor}.py`,
  `tests/integracao/backtest/test_backtest_{benchmarks,anti_lookahead,cli}.py`.
- Modificados: `src/mercado/cli.py` (grupo `backtest`, comando `rodar`, docstring de códigos de saída).

## Erros e Correcoes
- `fator_conviccao` como mapa `{1: ...}` não recarregava do dump JSON (chaves viram texto) → lista.
- Teste de rotação de caixa mostrou que um fechamento no mesmo pregão não liberava caixa para a abertura → o
  `Comprometido` passou a somar o valor liberado e o motor recebe fechamentos antes das aberturas.

## Pronto para Proxima Execucao
- Tarefa 3 (gatilhos/eventos): implementar `_passo_eventos_corporativos`, `_passo_gatilhos`, `_passo_prazos` e a parte
  de proventos de `_passo_proventos_e_cdi` em `motor.py`; `Posicao` já guarda `stop/alvo/prazo_pregoes/
  referencia_gatilho/aberta_em/id_tese`; `Conta.direitos` (lista de `Direito`) existe sem lógica; `VisaoPregao.proventos()`
  devolve os proventos liberados até t (quadro canônico). Saídas agendadas: hoje a fila só tem `Aceita` de Ordens;
  uma saída de gatilho que não executa (sem negócio) precisa persistir até executar (hoje o excedente/não executado
  some). Day trade (entrada e saída no mesmo pregão) ainda paga `leilao`.
- Tarefa 4 (IR): `Conta.ir_a_pagar`, `Conta.prejuizos` (`comum`/`day_trade`) existem; `Execucao.resultado` traz o ganho
  líquido da venda sobre o custo médio.
- Tarefa 5 (opções): `INSTRUMENTOS_SIMULADOS` em `risco.py`; o painel não carrega `opcoes` (acrescentar em
  `painel_da_base`, só objetos do Universo).
- Tarefa 6: `ResultadoRodada` (patrimônio diário com CDI/IBOV, execuções, não executadas, recusadas, eventos,
  `acessos_painel`, `cfg`, `contrato_ordem`); `CfgBacktest.model_dump(mode="json")` recarrega igual.
- Tarefa 7: buy & hold usa `config/backtest_benchmark.yaml`; 100% CDI = arquivo de Ordens vazio.
- Tarefa 9: `processar_ate_fechamento`/`receber_ordens` prontos; `PainelPIT.em(t)` aceita repetir t; falta `avancar`
  e o estado serializável.

## Follow-up Notes
- Lote de ETFs/BDRs "do cadastro" não existe na base: hoje vale `lote.padrao` (100) para todos, com fracionário.
- Fracionário executa ao preço do lote padrão (o mercado fracionário tem livro e preço próprios).
- Participação usa a quantidade do próprio pregão de execução (o volume total do dia só é conhecido no fechamento).
- `teto_premio_opcoes` e `premio_opcao_max` estão na config mas só serão usados com opções (tarefa 5).
- O processo foi parcialmente test-after (código e testes na mesma etapa, não estritamente RED→GREEN por componente).

## Correções da review thermo-nuclear (2026-10-11)
- **risco.py (code judo)**: `avaliar_ordem` devolve `Abertura(ordem, quantidade, referencia, ajustes) | Fechamento(ordem,
  quantidade) | Ajuste(ordem, stop, alvo, prazo_pregoes) | Recusada`; `NaFila = Abertura | Fechamento` (fila do motor e
  `executar`). `Aceita` (com o sentinela quantidade 0) não existe mais. `dimensionar_acao(ordem, *, patrimonio,
  preco_referencia, limites, cfg) -> Abertura | Recusada` (sem `isinstance(str)`). `Comprometido` = `compras: ativo →
  (setor, valor)` + `fechando`; `total`, `liberado` e `no_setor(setor)` derivados; `caixa`, `abrindo` e `por_ativo`
  removidos (o teto por ativo é `patrimônio × teto_ativo`, porque a segunda abertura do mesmo ativo já é recusada).
- **ajustar passa pelas Regras de risco**: campo nulo mantém o gatilho atual (decisão registrada em PENDENCIAS); o
  resultado é validado com o fechamento de D: sem stop com `exigir_stop` → recusa; stop ≥ referência / alvo ≤
  referência → recusa; stop igual ou mais apertado (ou primeiro stop de posição sem stop) sempre aceito; stop afrouxado
  só se `quantidade × (referência − stop) ≤ risco_da_operacao(patrimônio, convicção do ajuste)`. O motor aplica o
  `Ajuste` já em D (`Conta.ajustar_gatilhos` com os valores finais).
- **motor.py**: despacho com `match` sobre a variante (sumiu o `if ordem.acao == "ajustar"`); passos em
  `Motor.PASSOS_DO_PREGAO` (tupla de funções, sem `getattr` por string) e `PASSOS` derivado dos nomes; o espião do teste
  troca `Motor.PASSOS_DO_PREGAO` por `monkeypatch`. Invariante tautológica removida (fica `caixa < 0`).
  `capital_inicial`: de `cfg` numa Conta nova, `conta.caixa` numa Conta recebida sem posições, obrigatório (kw-only)
  numa Conta recebida com posições. Ordens fora da Rodada: evento datado no primeiro pregão.
- **conta.py**: `comprar(ativo, quantidade, preco, custo, *, classe, id_tese, aberta_em, stop, alvo, prazo_pregoes,
  referencia_gatilho)` (não recebe mais `Posicao` com custo médio descartado); quantidade ≤ 0 → `ValueError`.
- **splits.py**: `SplitDesconhecido(ValueError)`; `SPLITS: Mapping[str, Split]` e `SPLITS.get(nome)`;
  `pregoes_do_split` removida (o painel acha os pregões; a tarefa 5 do PRD analista cita `pregoes_do_split[3::10]` —
  usar `painel.pregoes`). CLI: `SplitDesconhecido` junto de `BaseNaoApta`/`SplitTravado` → saída 2; `ValueError`
  restante (base sem pregões no Split) → 1.
- **painel.py**: `painel_da_base(base, inicio, fim=, extras=)` é o ponto de entrada único (usado por `abrir_painel` e
  pela Rodada): aceita datas que não são pregões, recorta do primeiro ao último pregão do período com uma leitura só
  dos pregões e levanta `SemPregoes(ValueError)`; `rodada.executar_rodada` relança com o nome do Split. `_setor`
  escolhe por `(liberado_em, id_documento)`. O teste de adulteração em disco chama `executar_rodada`.
- **config**: `carregar_cfg_backtest` aceita `base: <arquivo>` (relativo ao arquivo; recursivo, ciclo é erro) com
  mescla por seção; `config/backtest_benchmark.yaml` só tem `base`, `versao` e as 3 sobreposições de risco.
- **ordens.py**: stop/alvo com `decimal_places=2` (tick); docstring corrigida (a leitura passa por float; com 2 casas
  é exata); descrições nos campos (semântica do ajustar) entram em `schemas/ordem.v1.json` (regerado).
- Não aplicado: participação/“sem negócio” do dia inteiro na execução (observação da review; a techspec pede isso e a
  simplificação já está em PENDENCIAS).
- Testes novos: ajustes (só stop mantém alvo/prazo, nulos mantêm, sem stop recusado, sem exigir_stop, apertado sempre
  aceito, afrouxado dentro/fora do risco, gatilho do lado errado), `Comprometido`, motor (ajuste afrouxado recusado e
  gatilhos mantidos, capital da Conta recebida, datas das recusas fora da Rodada), setor por liberação, recorte do
  painel/`SemPregoes`, overlay da config (mescla, base inexistente/não texto/ciclo), Ordem com 3+ casas recusada.

## Correções da 2ª review thermo-nuclear (2026-10-11)
- **Gatilhos** (`ordens.Gatilhos`, frozen: stop, alvo, prazo_pregoes, referencia_gatilho) substitui o trio repetido:
  `Posicao.gatilhos`, `Conta.comprar(..., conviccao=, gatilhos=)` (ambos obrigatórios), `Conta.ajustar_gatilhos(ativo,
  gatilhos)`, `risco.Ajuste(ordem, gatilhos)`; `Ordem.gatilhos` é property (não entra no schema JSON).
- **Posicao.conviccao** (obrigatória, 1–5) = convicção da Ordem de abertura; o stop afrouxado por `ajustar` é medido
  contra o risco dessa convicção, não a do ajuste (pendência registrada). Motivo da recusa cita "convicção da abertura".
- **motor**: `Motor.PASSOS_ATE_FECHAMENTO: ClassVar[tuple[Callable[[Motor, date], None], ...]]` (passos 1–9);
  `receber_ordens` chama `_passo_ordens` direto; `PASSOS = (*nomes dos 9, "ordens")`. O espião do teste troca
  `PASSOS_ATE_FECHAMENTO` e `_passo_ordens`. `TipoEvento` (Literal dos 8 tipos) em `Evento.tipo` e `_registrar`.
  `resultado()` leva `copy.deepcopy(self.conta)` (foto que não muda no Paper trading).
- **painel**: `abrir_painel` removida — `painel_da_base(base, ...)` é o único ponto de entrada (produção via
  `rodada.executar_rodada`); `pregao_anterior`/`pregao_seguinte` removidos (sem consumidor). **splits**:
  `INICIO_PAPER_TRADING` e `Split.contem` removidos (voltam com a tarefa que os usar).
- **cli**: `backtest rodar` captura `SemPregoes` (não `ValueError` amplo) para a saída 1.
- **config**: arquivo com `base` precisa declarar `versao`; a versão carregada é `"<própria>+<da base>"` (encadeia:
  `neto-1+filho-1+padrao-1`); benchmark = `benchmark-1+padrao-1`.
- **execucao**: reduções de participação e de caixa juntam os dois motivos (`"; "`); o do caixa conta só o que o caixa
  cortou.
- **ordens**: docstring — float → Decimal exato até ~15 dígitos significativos.
- Testes novos: convicção da abertura x do ajuste; participação + caixa juntos; foto do `resultado()` no meio da
  Rodada; versão encadeada; overlay sem `versao` recusado; `Posicao` com convicção fora de 1–5.

### 3ª review thermo-nuclear (2026-10-11)
- **Convicção**: uma única fonte em `ordens.CONVICCOES = range(1, 6)` e `ordens.Conviccao` (Annotated ge/le derivados
  do range). `Ordem.conviccao: Conviccao`; `Posicao.__post_init__` e `CfgRisco.fator` checam `not in CONVICCOES`.
  O schema `ordem.v1.json` ficou igual (minimum 1, maximum 5).
- **config**: uma base sem `versao` (texto não vazio) levanta `ValueError("<base>: configuração base sem versao")`, e a
  versão composta é sempre `<própria>+<base>`.
- **risco**: `Compra(NamedTuple: setor, valor)` em `Comprometido.compras: dict[str, Compra]`.
- **cli**: `backtest rodar` usa `SAIDA_NAO_APTA` (config inválida) e `SAIDA_ERRO` (Ordens ilegíveis), sem literais.
- **execucao**: `quantidade = pedida` e `motivos: list[str] = []` em linhas separadas. **__init__**: docstring de `splits`.
- Testes novos: base sem versao recusada; `CfgRisco.fator` com convicção 0 e 6.
