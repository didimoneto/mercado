# Memoria da Tarefa: task_6.md

## Snapshot do Objetivo
Métricas da Rodada (Métrica-alvo Sharpe sobre CDI + drawdown ≤ 20%), trades com a qualidade da Tese, artefatos
reprodutíveis byte a byte em `runs/backtest/<rodada>/` e a visão do revisor por Split (ADR 0002).

## Decisoes Importantes
- **Motor** (aditivo): `PosicaoDia` (data, ativo/chave da série, id_tese, classe, objeto, quantidade com sinal da
  perna, custo_medio/prêmio médio, preco, minima, maxima; `valor` property) gravado em `_registrar_posicoes` no
  fechamento (ações por ticker, depois pernas por Tese); `_estado.extremos_do_dia` (mín/máx de t das ações que
  negociaram em t; senão o fechamento). `PatrimonioDia.bova11` (último fechamento de `ATIVO_REFERENCIA`, None se o
  painel não tem). `ResultadoRodada.posicoes` e `.ordens_recebidas` (conta as recusadas fora da Rodada). Log DEBUG
  por pregão em `_registrar_fechamento` (o conteúdo de `motor.log`).
- **`backtest/trades.py`** (módulo novo, não listado na techspec original — acrescentado na tabela): trade = vida de
  uma posição. Ação por ticker; estrutura pela Tese (`classe == "opcao"`). Fim do trade = primeiro pregão (a partir
  da execução) cujo fechamento não tem a posição (`posicoes`): não depende de quantidade, então desdobramento, entrega
  de exercício somando à posição e saídas parciais não quebram nada. Entrada de perna = execução sem `resultado`.
  **Exercício a valor econômico**: a entrega do objeto é transferida entre trades ao `FatoOpcao.fechamento_objeto`
  (`_Transferencias`, pela identidade `id()` da `Execucao`, que é o mesmo objeto em `execucoes` e `fatos_opcoes`).
  Proventos: créditos com data-com em [entrada, saída). Frações de evento: no `pnl_bruto`. Motivo extra
  `evento_corporativo`. MFE/MAE sobre `valor_entrada` com o caminho fluxo + valor a mercado (máx/mín do pregão nas
  ações) + resultado final. `alvo_antes_do_stop` pelo motivo.
- **`backtest/metricas.py`**: funções puras (`retornos_diarios`, `cdi_diario`, `sharpe`, `sortino`, `volatilidade`,
  `anualizar`, `drawdown`, `retorno_do_benchmark`, `metricas_trades`, `exposicao_media`) + `calcular_metricas(resultado,
  trades, *, split, ordens_invalidas=0) -> dict` (o `metricas.json`: `metrica_alvo`, `carteira`, `benchmarks`,
  `trades`, `custos_ir`, `ordens`, `saude`, `suspeita: null`). `LIMITE_DRAWDOWN = 0.20` (ADR 0003) no módulo.
  Dinheiro como texto ao centavo; razões em float. IR a pagar no fim: opção (3) da pendência #4 (bruto + líquido).
- **`backtest/persistencia.py`**: schemas explícitos (`SCHEMA_*`, `Decimal(38,10)` arredondado HALF_EVEN antes de
  gravar — o polars trunca em silêncio), `ir.gravar_ir` reaproveitado, `texto_json` (indent 2, sem NaN, Decimal em
  texto), `nome_da_rodada` = `<split>-<sha256[:12]>` do `config.json` sem o nome (inclui `carga_id`, commit, hash
  de cada YAML de `config/regras/`), gravação atômica (`.gravando-<split>` → rename), `capturar_log_do_motor`
  (handler em `mercado.backtest`, formato sem hora), `procedencia_do_codigo` (git rev-parse + status de
  src/config/schemas; None sem git), `hashes_dos_artefatos`.
- **`backtest/relatorio/revisor.py`**: lista de permissões `VISIBILIDADE` (treino: metricas.json + trades.parquet;
  validacao: metricas.json; teste: nada) copiando dos artefatos já gravados; regravar apaga a visão anterior.
- **`rodada.rodar_e_gravar(ordens, pedido, cfg, *, runs=RUNS_BACKTEST, cfg_dados, calendario, ordens_invalidas)` →
  `RodadaGravada(diretorio, resultado, trades, metricas)`**; `executar_rodada` mantém a assinatura (usa `_simular`,
  que devolve também o `carga_id`).
- **CLI** `backtest rodar` grava sempre (`--runs`, padrão `runs/backtest/`), mostra Sharpe/drawdown/trades e o
  diretório; o tempo de execução só no terminal.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); polars 2.0.0 conferido por introspecção: Decimal com
  escala maior que a da coluna é **truncado** sem erro; `write_parquet` é determinístico (teste de hash passa).
- Reprodutibilidade conferida também entre processos (`PYTHONHASHSEED` 1 e 2, CLI duas vezes, `sha256sum` das duas
  árvores: idênticas). `capturar_log_do_motor` desliga a propagação do logger durante a captura (DEBUG por pregão
  não vaza para o terminal); o diretório temporário da gravação é `tempfile.mkdtemp(dir=runs, prefix=".gravando-")`.
- Reconciliação exata no brinquedo: patrimônio final − capital = Σ pnl_liquido dos trades + Σ CDI − Σ IR pago (até
  1e-24, precisão do contexto Decimal) — boa guarda contra trade mal montado.
- Rodar a suíte inteira leva ~9,5 min; a do backtest ~2 min.

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/backtest/{trades,metricas,persistencia}.py`, `src/mercado/backtest/relatorio/{__init__,revisor}.py`,
  `tests/unit/backtest/{test_metricas,test_trades,test_visao_revisor}.py`,
  `tests/integracao/backtest/test_backtest_persistencia.py`.
- Modificados: `src/mercado/backtest/{motor,rodada,__init__}.py`, `src/mercado/cli.py`, `tests/unit/backtest/test_motor.py`
  (+1 teste, +1 assert), `tests/integracao/backtest/test_backtest_cli.py` (`--runs` tmp, asserts dos artefatos),
  `tasks/prd-backtest/techspec.md` (linha de `trades.py`), `tasks/PENDENCIAS.md` (4 itens `[prd-backtest #6]`).

## Erros e Correcoes
- Primeiro desenho do trade de opção exercida mostrava −100% (só o prêmio) com o intrínseco no trade da ação →
  transferência a valor econômico.
- Teste de reconciliação com `==` falhou no 24º dígito → tolerância 1e-15.

## Pronto para Proxima Execucao
- Tarefa 7 (sanidade): `metricas.json["suspeita"]` existe como `null` para a sanidade preencher; `rodar_e_gravar`
  grava cada Rodada (sementes da aleatória = Ordens diferentes = diretórios diferentes); `metricas.calcular_metricas`
  serve para comparar com tolerâncias; `benchmarks.bova11`/`cdi_acumulado` já calculados.
- Tarefa 8 (dashboard): ler `patrimonio.parquet` (com `ibov`, `bova11`, `retorno`), `trades.parquet`, `ir.parquet`,
  `posicoes.parquet` (exposição), `metricas.json` (`suspeita`, `violacao_drawdown`); acrescentar `dashboard.html` na
  gravação (hoje `ARQUIVOS` não o inclui: o teste de "todos os artefatos" compara o conjunto exato — atualizar).
- Tarefa 9 (Paper trading): `Motor.posicoes`/`ordens_recebidas` são listas do motor (persistir se o estado for
  retomado); trade de posição herdada sem entrada sai com `valor_entrada` 0 e sem retorno/MFE/MAE.
- `_Transferencias` casa as entregas de exercício pela identidade (`id()`) da `Execucao`: um `ResultadoRodada`
  remontado de disco/estado persistido (Tarefa 9) teria objetos diferentes — `montar_trades` agora **levanta
  ValueError** (`conferir`) em vez de zerar as transferências; quem remontar precisa casar por outra chave.
- PRD revisor: lê `revisor/metricas.json` e `revisor/trades.parquet` (colunas em `persistencia.SCHEMA_TRADES`).

## Follow-up Notes
- RF-37 "Teste omitido, salvo quando o usuário pede explicitamente": não há opção para expor o Teste ao revisor
  (pendência).
- Proventos com direito na vida da posição mas creditados depois do fim da Rodada não entram no trade (nem no
  patrimônio).
- Não há trilha própria das Ordens inválidas na leitura (só a contagem em `metricas.json`; os motivos vão para o
  stderr da CLI).
- `pnl_liquido` de estruturas não tem proventos (opções não recebem); estrutura sem Ordem de abertura (não ocorre
  hoje) vira instrumento "estrutura".

## Correções da review (rodada 1, padrão thermo-nuclear) — 2026-10-11
- **M1 `Metricas` (pydantic)**: `metricas.py` define o contrato congelado `Metricas` (`extra="forbid"`) com
  `MetricaAlvo`, `Carteira`, `Benchmarks`, `MetricasTrades`, `CustosIR`, `ContagemOrdens`, `Saude`; dinheiro é
  `Dinheiro = Annotated[Decimal, quantize ao centavo, serializado como texto "110.00" no JSON]`, datas ISO.
  `calcular_metricas`/`metricas_trades` devolvem modelos; `gravar_rodada(metricas: Metricas)` grava
  `texto_json(m.model_dump(mode="json"))`; `RodadaGravada.metricas: Metricas`; a CLI lê atributos.
  `Metricas.model_validate_json(arquivo) == metricas` (testado). **Removidas as duplicatas** de `carteira`
  (`sharpe_cdi`, `drawdown_maximo`, `violacao_drawdown`): ficam só em `metrica_alvo`. `suspeita: str | None = None`
  (tipo provisório; a Tarefa 7 pode trocar por um submodelo).
- **M2 entrega de exercício explícita**: `execucao.EntregaExercicio(id_tese, preco_referencia)` e
  `Execucao.entrega_exercicio` (None fora da entrega), preenchida em `exercicio._entregar_objeto` (recebe agora o
  `fechamento_objeto`). `trades.py` lê `x.entrega_exercicio` (`_transferencia`, `_fluxo`, `_financeiro`);
  `_Transferencias`, `_Entrega`, `_transferencias` e `conferir` apagados; `montar_trades` não recebe mais
  `fatos_opcoes`. `execucoes.parquet` ganhou `entrega_id_tese` e `entrega_preco_referencia`: trades saem iguais de
  um `ResultadoRodada` copiado/remontado (teste com `deepcopy`) — a ressalva para a Tarefa 9 acabou.
- **M3**: `Motor.rodar` emite uma linha INFO de resumo (período, pregões, patrimônio, execuções, Ordens
  recebidas/recusadas/não executadas, marcações por modelo), sem relógio; teste exige exatamente uma linha
  `INFO mercado.backtest.motor:`.
- **`backtest/resultado.py`** (novo): `Evento`, `TipoEvento`, `PatrimonioDia`, `PosicaoDia`, `ResultadoRodada` e
  `posicoes_do_fechamento` (ex-`Motor._registrar_posicoes`). `motor.py` reimporta (os testes que importam
  `ResultadoRodada` de `motor` continuam valendo); metricas/trades/persistencia/cli importam de `resultado`.
  `motor.py`: 945 → 830 linhas.
- **trades por regra de tipo**: `_RegrasAcao` / `_RegrasEstrutura(entregas)` (chave, e_entrada, quantidade,
  preco_entrada, preco_saida, recebido, proventos, fracoes, descricao) escolhidas uma vez por segmento
  (`_Segmento.regras`); `_Janela` carrega chave/início/último/fim; sem `if s.estrutura` no `_trade`; `_preco` com
  flag virou `preco_entrada`/`preco_saida`. `trades_fechados` é usado em `metricas_trades`.
- **payoff**: perdas = `pnl_liquido < 0`; trade a zero conta no hit rate (não é acerto) e fica fora das médias.
- **persistencia**: `_quadro_de(objetos, schema, extras)` por `getattr` em todos os quadros (extras: colunas da
  Ordem e da entrega nas execuções, `retorno` no patrimônio); `_quadro` não muta as linhas; guarda de import
  `_conferir_schema` para Execucao, PosicaoDia, Trade, Evento e PatrimonioDia. Troca atômica `_trocar`: destino →
  `.antigo-<rodada>`, temporário → destino, apaga o antigo; na falha restaura o antigo e apaga o temporário (teste
  com `Path.rename` falhando). `capturar_log_do_motor` não desliga mais a propagação (WARNING chega ao stderr;
  DEBUG/INFO não, pois não há handler acima — `lastResort` é WARNING). Um `Filter` no logger não serviria: rodaria
  antes dos handlers do próprio logger e cortaria o DEBUG do `motor.log` também.
- **motor**: `_receber(ordem)` é o único ponto que conta `ordens_recebidas` (fora da Rodada em `rodar` e no passo
  10); nenhum evento `ordem_recebida` novo para as de fora (trilha inalterada).
- **techspec**: `runs/backtest/<rodada>/` em "Contexto", "Fluxo de dados" (com `motor.log`) e "Monitoramento";
  tempo de execução fora de `metricas.json` (só no terminal); linha de `backtest/resultado.py` na tabela.

### Pronto para Próxima Execução (atualizado)
- Tarefa 7: marcar suspeita com `metricas.model_copy(update={"suspeita": ...})` e regravar **os dois**
  `metricas.json` (o da Rodada e o `revisor/metricas.json`, que é cópia) — ou chamar `gravar_visao_revisor` de novo.
- Tarefa 8: ler `metricas.json` com `Metricas.model_validate_json`; Sharpe/drawdown/violação estão só em
  `metrica_alvo`.
- Tarefa 9: trades de um resultado remontado funcionam se `Execucao.entrega_exercicio` for persistido (colunas
  `entrega_*` de `execucoes.parquet`).

### Correções da review — rodada 2 (itens menores)
- `persistencia`: docstrings honestas sobre a troca (dois `rename`; instante sem `<rodada>/` entre eles); comentário
  em `_trocar` sobre apagar `.antigo-*` órfão (mesmo hash de entradas → mesmo conteúdo). Sem `renameat2`.
- `motor.log`: resumo do motor fala em "entregues ao motor"/"recusadas pelo motor"; `rodar_e_gravar` agora calcula
  trades e métricas dentro de `capturar_log_do_motor` e loga (logger `mercado.backtest.rodada`) a linha
  "Ordens da Rodada: ..." que bate com `metricas.json` (inclui `ordens_invalidas`).
- `trades._Regras(ABC)` com `@abstractmethod` em chave/e_entrada/quantidade/preco_entrada/preco_saida/descricao.
- `Metricas.split: NomeSplit` (de `backtest.splits`); `calcular_metricas(split: NomeSplit)`, `Procedencia.split:
  NomeSplit`; `_simular` devolve `(resultado, carga_id, split.nome)`.
- Testes de integração importam `ResultadoRodada` de `mercado.backtest.resultado`.

### Correções da review — rodada 3 (itens menores)
- `relatorio.revisor`: `VISIBILIDADE: Mapping[NomeSplit, ...]` e `gravar_visao_revisor(dir_rodada, split: NomeSplit)`;
  o `ValueError` para Split desconhecido continua (chamada dinâmica); o teste com "paper" leva `type: ignore[arg-type]`.
- `persistencia`: `Procedencia.codigo_alterado: bool` virou `codigo_diff: str | None` = sha256 de
  `git diff HEAD --binary -- src config schemas` + (caminho, conteúdo) de cada arquivo não rastreado nessas pastas;
  None com a árvore limpa ou sem git. `config.json` → `codigo: {commit, alterado, diff_sha256}` (`alterado` derivado:
  None sem git). Como entra no hash do nome, mudanças locais diferentes no mesmo commit dão Rodadas diferentes, e o
  comentário de `_trocar` (".antigo-* órfão tem o mesmo conteúdo") vale também com a árvore suja.
  Teste novo `tests/unit/backtest/test_procedencia_codigo.py` (repo git temporário).
- `rodada._simular` devolve `_Simulacao(resultado, carga_id, split)` (dataclass frozen) em vez de tupla posicional.
- Para a Tarefa 7: "mesmo `carga_id` e commit" (techspec, Rodada suspeita) deve comparar `codigo.commit` **e**
  `codigo.diff_sha256` do `config.json`; senão uma Rodada com árvore suja compara um código diferente.
