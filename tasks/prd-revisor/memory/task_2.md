# Memoria da Tarefa: task_2.md

## Snapshot do Objetivo
Raio-X do Treino (`revisor/raiox.py` → `raiox.json` + `raiox.md`) e amostra estratificada (`revisor/amostra.py`: 10
piores, 10 melhores, 10 aleatórios com semente, cada um com a Decisão de entrada e o Snapshot extraído), só de Rodadas
de Treino concluídas.

## Decisoes Importantes
- **Leitura única da Rodada** em `revisor/treino.py` (`ler_treino(pasta) -> TreinoGravado`): só `rodada.yaml`,
  `estado.json`, `referencias.json` e a visão `backtest/revisor/` (`metricas.json`, `trades.parquet`,
  `decisoes/<D>/{decisao.json,decisao.md,notas_lidas.json,snapshot.json}`). Nunca `execucoes`/`posicoes`/tentativas.
  Portões: `rodada.yaml` com Split `treino`, `metricas.json` da visão com `split == "treino"` e `trades.parquet`
  presente → senão `RodadaForaDoTreino` (PermissionError); status ≠ `concluida` → `RodadaRecusada`; formato →
  `TreinoIlegivel`. Trades viram `backtest.trades.Trade` (Decimal do Parquet normalizado, sem zeros de escala).
- **Data de decisão de entrada** = prefixo do id da Tese (`id_tese_nova` = `<D>-<n>-<ativo>`) conferido contra
  `novas[n-1].ativo` da Decisão de D; sem casar (entrega de exercício), a última Data de decisão antes da entrada e
  sem operação (prazo/invalidação None).
- **Regimes** (`revisor/regimes.py`): uma `BaseEm(D, cfg=cfg_dados, registro=TABELAS)` por Data com entrada, só
  `indices`, `macro`, `empresas`. Tendência = IBOV em D > média dos 200 fechamentos até D; volatilidade = desvio
  amostral dos log-retornos de 21 pregões × √252 (baixa < 15%, alta > 25%); Selic = sentido da última mudança da
  `selic_meta` se nos 365 dias até D (senão `estavel`); setor = FCA vigente em D (1º por ticker, cnpj). Faixas fixas
  em `config/ciclo.yaml` (`raiox`), nunca tiradas da própria Rodada.
- **Estatísticas**: só trades fechados; acerto = `pnl_liquido > 0`; retorno médio simples. Calibração = grupos por
  convicção + `acerto_cresce`/`retorno_cresce` (não decrescente nos níveis com trade; None com < 2 níveis). Prazo =
  `prazo_pregoes` da operação nova em faixas `[5, 20, 60]` (`≤ 5`, `6–20`, `21–60`, `> 60`, `sem prazo`).
  Overtrading = grupos por mês da Data de decisão e por nº de operações novas da Decisão + trades por Decisão que abriu
  (conta também os abertos). Referências = `Referencias.metrica_alvo_por_estrategia()` com `rotulo()`; `acima_de` com
  indefinida = 0 (como a seleção).
- **[SUPERADO pela seção "Review thermo-nuclear (rodada 2)": invalidação ocorrida = stop afrouxado E stop original
  rompido; o resto vai para `stops_afrouxados_preventivamente`]** **"Invalidação ocorreu e a posição não foi
  fechada"**: o texto da invalidação é livre (não verificável). Proxy
  mecânico = revisão `ajustar` que **afrouxou o stop** (para longe do alvo; sentido = sinal de alvo − stop da Ordem),
  com o texto da invalidação ao lado. O texto fica para o revisor julgar pela amostra. Ressalva: a escala é a do stop
  da Ordem; um desdobramento no meio pode parecer afrouxamento (o motor ajusta o stop, a visão do revisor não diz).
- **[SUPERADO pela seção "Review thermo-nuclear (rodada 2)": desempate e sorteio pela chave (id da Tese,
  instrumento), não só pelo id; nome do arquivo `<nn>-<estrato>-<instrumento>-<id>.json`]** **Amostra**: só fechados,
  ordenados por `pnl_liquido` (R$), desempate pelo id; piores → melhores (dos que sobram)
  → `random.Random(semente).sample` sobre o resto em ordem de id; com menos trades, cada estrato leva o que houver
  nessa ordem (8 fechados e 10 piores pedidos → 8 "piores"). Destino gravado por `arquivos.gravacao_atomica`
  (substitui inteiro): `amostra.json`, `amostra.md`, `trades/<nn>-<estrato>-<id>.json` (trade + operação + revisões),
  `decisoes/<D>/` uma vez por Data (`decisao.md`, `decisao.json`, `notas_lidas.json` copiados da visão + `snapshot/`
  extraído por `rodada.compactar.extrair` depois de conferir o caminho dentro da Rodada e o sha256 da referência).
- `config/ciclo.yaml` foi para `versao: "ciclo-2"` com as seções `raiox` e `amostra` (`CfgRaiox`, `CfgAmostra` em
  `revisor/config.py`; `raiox.json` grava `parametros` = essa versão).
- **Fixture 2.1** (`tests/fixtures/rodada_treino.py`): a Rodada é gravada pelo Claude falso com um roteiro próprio de
  9 trades (alvo, stop, prazo, fechamento, day trade, aberto, stop afrouxado), uma vez por módulo
  (`rodada_treino_gravada`, ~10 s). Desvio do texto da subtarefa ("via `--reusar-decisoes`"): não precisou do reuso —
  o Claude falso já é determinístico e o reuso byte a byte é testado no PRD 4. O fixture de módulo define
  `MERCADO_CLAUDE_BIN` explicitamente (o autouse do conftest é por função e ainda não valeu no setup do módulo).

## Aprendizados
- Context7 MCP indisponível (ToolSearch não acha): polars `to_dicts()` (Decimal(38,10) → `Decimal` com escala 10),
  `pl.read_parquet` e pydantic v2 (json-mode serializa `Decimal`/`date` dentro de `dict[str, object]`) conferidos por
  execução.
- O validador da Decisão (`analista.regras`) recusa afrouxar stop quando a perda até o novo stop passa do risco da
  convicção de abertura: em posição no lucro, quase nenhum afrouxamento passa. No roteiro, o afrouxamento é de OGXP3
  (4,50 → 4,35) logo no início.
- Uma Decisão com revisão faltando ou de posição já fechada vira "sem novas posições" (inválida 2×) e as seguintes
  desandam: todo roteiro precisa revisar exatamente as posições abertas no fechamento de D.
- O Snapshot extraído tem `resumo.md`, `macro.md`, `carteira.md`, `eventos.md`, `ativos/*.md`, `opcoes/*.md` e
  `manifesto.json` (~400 KB a amostra de 3 Datas no brinquedo).
- Disco a 99% (2,2 GB livres): a suíte inteira é lenta (~1h30) e corre risco de ENOSPC.

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/revisor/{treino,regimes,raiox,amostra}.py`; `tests/fixtures/{rodada_treino,trades_sinteticos}.py`;
  `tests/unit/revisor/{test_regimes,test_raiox,test_amostra}.py`; `tests/integracao/revisor/test_raiox_amostra_treino.py`.
- Modificados: `config/ciclo.yaml` (ciclo-2, seções `raiox`/`amostra`), `src/mercado/revisor/config.py`
  (`CfgRaiox`, `CfgAmostra`), `tests/unit/revisor/test_config_ciclo.py`, `tasks/prd-revisor/techspec.md` (nota da
  Tarefa 2.0 e arquivos).

## Erros e Correcoes
- 1º roteiro: afrouxar o stop de BBDC4 no lucro foi recusado pelo validador (risco da convicção) e as Decisões
  seguintes ficaram inválidas (revisões de posições que não existiam) → afrouxamento movido para OGXP3 no início.
- Teste da amostra esperava OGXP3 entre os 2 piores; o 2º pior é VALE3 do prazo (−285,48 < −279,01).

## Pronto para Proxima Execucao
- Tarefa 4 (workspace): `raiox.gravar_raiox(pasta_rodada, ws / "raiox", cfg_dados=amb.dados(), ciclo=ciclo)` e
  `amostra.gravar_amostra(pasta_rodada, ws / "amostra", ciclo=ciclo)` (`ciclo: CfgCiclo`, resolvido uma vez pelo
  Ciclo; sem ele, `config/ciclo.yaml`). Os dois trocam o diretório `destino` inteiro (atômico): dar a cada um a sua
  pasta. Os dois já recusam Rodada fora
  do Treino; o teste de isolamento da Tarefa 4 pode usar `fixtures.rodada_treino.gravar(tmp, monkeypatch)` para a
  Rodada de Treino e trocar o `split` do `rodada.yaml` numa cópia (como `_trocar_split` no teste de integração) para
  simular as outras.
- A amostra aponta o Snapshot da Rodada (`runs/<id>/decisoes/<D>/snapshot.tar.zst`, fora do git): num clone sem ele,
  `gravar_amostra` levanta `TreinoIlegivel` ("não está na Rodada").

## Follow-up Notes
- Afrouxamento de stop atravessando evento corporativo (desdobramento) pode dar falso positivo: a visão do revisor não
  tem o stop ajustado pelo motor. Se incomodar, exportar os ajustes (eventos) na visão do Treino.
- `devolvido_medio_ganhos` pode ser negativo (proventos entram no retorno, não no MFE); se o revisor confundir, usar
  `pnl_bruto` sem proventos na conta.
- Os trades abertos no fim não entram na amostra nem nas estatísticas (só na contagem); uma posição aberta com grande
  perda no fim do Treino ficaria invisível ao revisor — reavaliar se a Rodada real terminar com muitas abertas.
- Etapa 7 (review) pulada nesta execução autônoma por instrução do orquestrador do workflow.

## Review thermo-nuclear (rodada 2) — correções aplicadas
- **Code judo**: a ligação trade → Decisão de entrada / operação nova / revisões é feita **uma vez** em `ler_treino`
  (`treino.ligar` → `TradeDoTreino(trade, d, operacao: OperacaoNova | None, operacoes_na_decisao, revisoes)`;
  `TreinoGravado.trades: tuple[TradeDoTreino, ...]`). Saíram `data_da_decisao`/`operacao`/`revisoes`/`fechados` do
  `TreinoGravado`, a tupla ad hoc, `OperacaoDoTrade`/`RevisaoDoTrade` e o `dict[str, object]` (o
  `TradeDaAmostra` tem `operacao: OperacaoNova | None`, `revisoes: list[Revisao]`, `trade: Trade`; o JSON das
  revisões agora é `{"d", "revisao": {...RevisaoPosicao}}`). `raiox.TradeAnotado` herda de `TradeDoTreino` + `setor`
  e `regime` (`prazo`/`invalidacao` são propriedades da operação).
- **Identidade do trade = (id da Tese, instrumento)** (`treino.chave_do_trade`), **não** só o id: o objeto entregue
  no exercício de uma estrutura vira trade de ação com o id da Tese da estrutura (`backtest/exercicio.py:203/213`,
  `backtest/trades.py:421`). Recusar id repetido (o que `escolher` fazia) recusaria toda Rodada real com opção
  exercida. Agora `ler_trades` recusa (`TreinoIlegivel`) só o par repetido; `escolher` desempata e sorteia pela chave;
  o nome do arquivo da amostra leva o instrumento (`<nn>-<estrato>-<instrumento>-<id>.json`).
- **Configuração na borda**: `regimes.contextos(..., cfg: CfgRaiox)` e `amostra.escolher(fechados, cfg: CfgAmostra)`
  exigem a seção; `raiox.raiox_da_rodada(pasta, *, cfg_dados, ciclo: CfgCiclo)`; padrão (`cfg_ciclo_padrao()`) só em
  `gravar_raiox(pasta, destino, *, cfg_dados, ciclo=None)` e `gravar_amostra(pasta, destino, *, ciclo=None)`.
  `RaioX.parametros` = `ciclo.versao` do mesmo objeto que deu as faixas (antes era sempre a do disco).
- `gravar_raiox` grava `raiox.json` + `raiox.md` numa `arquivos.gravacao_atomica(destino)` (os dois ou nenhum).
- **Invalidação ocorrida** = stop afrouxado **e** stop original rompido com a posição aberta: numa ação,
  `mae <= sentido × (stop_original / preco_entrada − 1)` (`raiox.stop_rompido`; o stop original vale até o
  afrouxamento, então o rompimento só pode ter vindo depois). `RaioX.teses_invalidadas` (rompido) e
  `RaioX.stops_afrouxados_preventivamente` (não rompido, ou `stop_rompido` nulo: estrutura de opções, sem `mae` ou sem
  preço de entrada). Modelo `StopAfrouxado` (antes `TeseInvalidada`) com `stop_rompido`. `afrouxamentos` devolve
  `Afrouxados(stop_original, afrouxamentos) | None`. O MAE inclui custos: margem pequena a favor de "rompido" num
  stop tocado por centavos.
- Roteiro do fixture: BOVA11 (T9) com stop 63,50 (antes 60,00), afrouxado para 63,00 em D5 sem romper (mínima ≥
  64,10). Stop apertado deixa a quantidade presa no teto por ativo (20%), então a perda até 63,00 cabe no risco da
  convicção 4 e o validador aceita. T9 fica aberta: nenhuma estatística de fechados mudou.
- Menores: `_por_regime(getattr)` → `chave_de_regime(Callable[[Regime], str])` testada via `agrupar`; níveis de
  convicção de `backtest.ordens.CONVICCOES` (o `analista.decisao` só reimporta, e o mypy recusa reexportar);
  `arquivos.decimal_sem_zeros` usado em `treino._valor`, `regimes` e `analista/regras._legivel`;
  `selecao.valor_comparavel` (indefinida = 0) usado por `sharpe_comparavel` e `raiox.comparar_referencias`;
  `backtest.trades.trades_fechados` em `agrupar` (agrupa tudo e filtra cada grupo), `calcular` e `gravar_amostra`;
  `Overtrading.operacoes_por_decisao` → `trades_por_decisao`; `PASTA_SNAPSHOT` removido (`amostra.md` usa
  `rodada.compactar.RAIZ_NO_TAR`); `trades/` criado uma vez antes do laço; conferência do Snapshot (caminho dentro da
  Rodada, sha256 presente e igual) em `treino.DecisaoTreino.arquivo_snapshot()` (sob demanda: o raio-X não exige o
  Snapshot, que fica fora do git); a amostra só chama `extrair`.
- Testes novos: `test_parametros_do_ciclo_injetado`, `test_referencia_do_snapshot_recusada_na_amostra` (fora da
  Rodada; sha256 nulo — e o raio-X segue funcionando), `test_referencia_de_outra_data_recusada`,
  `test_trade_repetido_no_parquet_recusado`; unitários `test_stop_rompido_pela_excursao_adversa`,
  `test_stops_afrouxados_separa_invalidacao_ocorrida_de_preventivo`, `test_mesmo_id_de_tese_em_instrumentos_diferentes`,
  `test_prazo_e_invalidacao_vem_da_operacao_nova`.
- Techspec (nota da Tarefa 2.0) atualizada com as assinaturas, a regra da invalidação e o desvio do fixture 2.1.

## Review thermo-nuclear (rodada 3) — correções aplicadas (todas as 10, nenhuma recusada)
- **`treino.Entrada(operacao, operacoes_na_decisao)`** (congelado): `TradeDoTreino(trade, d, entrada: Entrada | None,
  revisoes)` — os dois opcionais que andavam juntos viraram um; `d` fica à parte (existe sem operação). Saiu a tupla
  `tuple[date, OperacaoNova, int]` de `_entrada`, que agora recebe o id já lido e devolve `Entrada | None`; o fallback
  é `max(Datas < entrada, default=None)`.
- **`analista.conversao.ler_id_tese_nova(id) -> IdTeseNova | None`** (NamedTuple `d, indice, ativo`, ao lado de
  `id_tese_nova`; data inválida ou formato errado → None). `treino._ID_TESE` removido. Testes em
  `tests/unit/analista/test_analista_conversao.py` (ida e volta com hypothesis + ids fora do formato).
- **`raiox.TradeAnotado` por composição**: `TradeAnotado(ligado: TradeDoTreino, setor, regime)` com propriedades
  `trade`, `d`, `revisoes`, `operacoes_na_decisao`, `prazo`, `invalidacao` delegando a `ligado`; construtor
  `TradeAnotado.de(x, contexto: ContextoD | None)`. Saiu o `**vars(x)`.
- **`raiox.calcular(treino, ctx, ciclo: CfgCiclo)`**: anota por dentro (`anotar`) e lê faixas e `parametros` do mesmo
  `ciclo` (fim do par `cfg`/`versao` solto).
- **`amostra.escolher(fechados: Sequence[TradeDoTreino], cfg)`** com `Escolhido(estrato, ligado: TradeDoTreino)`
  (campo chamado `ligado`, como em `TradeAnotado`, em vez do `x` sugerido); `amostra.fechados(treino)` filtra os
  abertos. Saíram o `por_chave` do `montar` e o `ValueError` de chave repetida (a recusa fica só em
  `treino.ler_trades`, coberta por `test_trade_repetido_no_parquet_recusado`; o unitário `test_recusa_trades_repetidos`
  foi removido).
- **`ItemAmostra.instrumento`** e coluna "Instrumento" no `amostra.md` (depois de "Tese"); critério diz "desempate
  pelo id da Tese e o instrumento". Integração confere `| <T3> | acao | OGXP3 |` no md.
- **`backtest.ordens.INSTRUMENTO_ACAO: Final[Instrumento] = "acao"`**, usado em `backtest.trades._RegrasAcao.tipo`,
  na descrição do trade de ação e em `raiox.stop_rompido`.
- `CfgRaiox`: validadores separados `_volatilidade_ordenada` e `_faixas_crescentes` (mensagens iguais).
- **Testes novos**: `tests/unit/revisor/test_treino.py` (Decisões sintéticas em memória: id que não confere — ativo
  errado, n fora, n=0, data inválida, Data sem Decisão, formato livre — cai na última Decisão antes da entrada; Decisão
  "sem novas posições"; sem Decisão anterior → `d=None`; ação entregue no exercício liga à operação da call; revisões
  só depois da Data de entrada e só da Tese; sem `Entrada`, revisões depois da Decisão anterior);
  `test_anotar_pelo_contexto_da_data_de_entrada` em `test_raiox.py`; `trades_sinteticos.ligado(...)`.
- MEMORY.md: regra compartilhada da invalidação atualizada (rodada 2) e handoff com `ciclo=ciclo`.

## Review thermo-nuclear (rodada 4) aplicada

- **`treino.Entrada(d, operacao, operacoes_na_decisao)`**: a Data de decisão de entrada mora na `Entrada`; `ligar`
  virou `d = entrada.d if entrada else max(Decisões antes da entrada)` (saiu o `if id_tese is not None and entrada
  is not None` que só estreitava tipo).
- **`TradeDoTreino.operacao/operacoes_na_decisao/prazo/invalidacao`** (propriedades, None sem `Entrada`): os fatos da
  entrada ficam onde a `Entrada` mora. `raiox.TradeAnotado` ficou só com `ligado`, `setor`, `regime` e um único
  delegado `trade`; o raio-X lê `a.ligado.d/revisoes/prazo/invalidacao/operacoes_na_decisao`; `amostra.montar` usa
  `x.operacao`.
- **`TreinoGravado.fechados`** (`cached_property`, tupla na ordem do parquet; o filtro de
  `backtest.trades.trades_fechados`): saiu `amostra.fechados(treino)`; `gravar_amostra` e `montar` usam o mesmo valor
  (calculado uma vez).
- **`_ler_decisao` exige `pasta.name == d.isoformat()`** (`TreinoIlegivel` "não é a Data de decisão em ISO"):
  `date.fromisoformat` aceita `20120105` no 3.12. Com nomes ISO únicos, as pastas já vêm em ordem de Data e sem Data
  repetida: `decisoes = {x.d: x for x in ...}` (saiu o `sorted` de tuplas com `DecisaoTreino` não ordenável).
- **`raiox.sentido(trade) -> Literal[1, -1] | None`** (pela Ordem de abertura; None sem stop/alvo ou alvo = stop),
  usado em `afrouxamentos` e `stop_rompido` (este agora também devolve None com alvo = stop).
- **Fixture `rodada_treino`**: `from mercado.analista.conversao import id_tese_nova as tese` (saiu o helper local).
- Testes novos/ajustados: `test_sentido_pela_ordem_de_abertura`, caso alvo = stop em `test_stop_rompido...`,
  `test_prazo_e_invalidacao_vem_da_operacao_nova` sobre `TradeDoTreino`,
  `test_pasta_de_decisao_fora_do_nome_iso_recusada` (integração: cópia `decisoes/20120105/` ao lado da ISO), e
  `treino.fechados`/ordem das `decisoes` em `test_trades_da_rodada_sao_os_do_roteiro`; `Entrada(D, ...)` em
  `test_treino.py`; `anotado(...)` sem `Entrada` quando `d=None`.
