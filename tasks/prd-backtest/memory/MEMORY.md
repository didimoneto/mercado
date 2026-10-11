# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída (2026-10-11): `regras/{custos,tributacao,vigencia}.py`, `config/regras/{custos,tributacao}.yaml`, vencimento/exercício por época em `regras/opcoes.py`.
- Tarefa 2.0 concluída (2026-10-11): `backtest/{splits,config,painel,ordens,conta,risco,execucao,motor,rodada}.py`, `config/backtest.yaml` + `config/backtest_benchmark.yaml`, `schemas/ordem.v1.json`, CLI `mercado backtest rodar`, mercado de brinquedo em `tests/fixtures/mercado_brinquedo/`.
- Tarefa 3.0 concluída (2026-10-11): `backtest/{gatilhos,eventos}.py`, saídas agendadas/gatilho/deslistagem em
  `execucao.py`, passos 2, 4, 5 (proventos) e 7 do motor; seção `eventos` em `config/backtest.yaml` (`padrao-2`).
- Tarefa 4.0 concluída (2026-10-11): `backtest/ir.py` (classificação comum/day trade, apuração mensal, DARF), passo 9
  do motor, `ResultadoRodada.apuracoes_ir/pagamentos_ir`, Rodada `b.ordens_ir()` no brinquedo.
- Tarefa 5.0 concluída (2026-10-11): `backtest/{estruturas,marcacao}.py`, opções no painel/conta/risco/execução/
  eventos/IR/motor, `config/backtest.yaml` seção `opcoes` (`padrao-3`), `b.ordens_opcoes()` no brinquedo.
- Tarefa 7.0 concluída (2026-10-11): `backtest/estrategias/` (decidem pregão a pregão via `Motor.rodar(decisor=)` e
  PainelPIT próprio), `backtest/{sanidade,referencia}.py`, `config/estrategias.yaml`, CLI `referencia`/`sanidade`.
- Tarefa 8.0 concluída (2026-10-11): `backtest/relatorio/{pagina,dashboard,comparativo}.py`, `dashboard.html` em
  toda Rodada (`persistencia.ARQUIVOS`), CLI `comparar`; plotly 7.1 (override mypy). Verificado no navegador
  offline com Rodadas reais (detalhes em `task_8.md`).
- Tarefa 9.0 concluída (2026-10-11): `Motor.avancar(t, ordens)`/`estado()`/`retomar(painel, estado)`,
  `backtest/estado.py` (`EstadoMotor` + JSON guiado pelos tipos), `backtest/avanco.py` (Conta persistida do Paper
  trading: `criar_conta`, `avancar_conta`), CLI `backtest avancar`; equivalência byte a byte com a Rodada no brinquedo.

## Decisoes Compartilhadas
- Dinheiro das regras em `Decimal`; números dos YAML de regras como texto (float recusado). `custo(...)` arredonda ao centavo (ROUND_HALF_UP) por operação.
- Consultas de `regras.tributacao` devolvem **fração** (0,15), não %. Tabelas carregadas uma vez (`tabela_*_padrao`, `functools.cache`); testes passam `tabela=` explícita.
- Toda tabela com vigência cobre 2010-01-01 em diante e termina aberta (`regras.vigencia`); nada de relógio do sistema.
- Exercício no vencimento: ≥ R$ 0,01 ITM nas duas épocas; `DecisaoExercicio.automatico=False` antes de mai/2021 (modelado, marcar nos eventos).
- Motor lê dados só pelo `PainelPIT` (`abrir_painel`/`painel_da_base` via `BaseEm(fim)`); visão do pregão: `painel.em(t)`. Passos não implementados são métodos `Motor._passo_<nome>` no-op (nomes em `motor.PASSOS`); cada tarefa preenche o seu e o teste-espião de ordem continua valendo.
- Buy & hold e benchmarks rodam com `config/backtest_benchmark.yaml` (teto por ativo/setor 100%, sem stop obrigatório); a do analista é `config/backtest.yaml` (pendência do usuário confirmar a exceção ao RF-30).
- Convenções de dinheiro no motor: financeiro e custos ao centavo (ROUND_HALF_UP), preço de execução no tick de R$ 0,01 contra a Ordem, CDI sem arredondar (caixa do fechamento de t−1 rende o CDI de t−1 no passo 5 de t). Os valores esperados do brinquedo dependem disso (`esperado.py`).
- Config do backtest serializa estável: listas/tuplas, nunca conjuntos nem mapas com chave int (reprodutibilidade byte a byte).
- `Execucao` identifica a posição por `ativo`/`id_tese` (`ordem` é None nas saídas sem Ordem) e traz `motivo_saida`
  (Literal `execucao.MotivoSaida`, os 8 motivos da techspec), `day_trade` e `tipo_custo`. Novas saídas (exercício, pó)
  devem preencher esses campos.
- Proventos chegam ao motor por `VisaoPregao.proventos_efetivos(depois_de)` (um por evento, em `max(data_ex,
  liberado_em)`); o direito usa a quantidade do fechamento da data-com (snapshot por pregão no passo 8). Sem data de
  pagamento (~94% do histórico) o crédito é no data-ex; JCP líquido pela alíquota da data do crédito.
- `fator` da tabela `proventos` já é a razão (ações depois ÷ antes); não reconverter com `razao_do_fator_b3`.

- IR: `Conta.ir_a_pagar` é property sobre `Conta.ir_pendente` (`DebitoIR`); estado do IR = `ir_pendente`,
  `saldo_irrf` (crédito de IRRF), `prejuizos` + `_Estado.pregoes_ir_do_mes` (vai para o estado do Paper trading).
  Último pregão do mês é injetável (`Motor(..., ultimo_pregao_do_mes=)`). `Execucao.classe` é obrigatório. Ganchos de
  opções: venda com `motivo_saida` em `ir.MOTIVOS_EXERCICIO` = venda por exercício; pó = venda a zero (`"po"`);
  `ir.valor_com_premio`. `ir.gravar_ir` existe, mas só a Tarefa 6 grava `runs/<rodada>/ir.parquet`.
- Opções: série = `SerieOpcao.chave` "TICKER@vencimento" (ticker se repete por ano); `visao.serie_opcao(ticker)`
  resolve a série viva; preços da perna em `precos[chave]`. Posições em opções só em `Conta.estruturas` (uma por
  Tese; pernas casadas; vendida com sinal −1); venda coberta trava ações **já na carteira**; put coberta/trava de
  crédito reservam caixa (`Conta.caixa_livre` é o que paga compras e IR). Invariantes em todo fechamento
  (`estruturas.verificar_cobertura`).
- Execução de opção: só com negócio em todas as pernas; encerramento sem negócio vira saída agendada por Tese
  (`Motor.opcoes.saidas`, `backtest.motor_opcoes`). Abertura de vendida = `Execucao` venda sem `resultado`; encerramento de vendida =
  compra com `resultado`; exercício/pó/liquidação têm `abertura=None` (não pareiam em day trade no IR).

- Estado do motor entre pregões: **tudo** o que um pregão lê do anterior está em `estado.EstadoMotor`. Quem
  acrescentar estado novo ao `Motor`/`_Estado`/`OrquestradorOpcoes` que atravessa pregões precisa pô-lo no
  `EstadoMotor` (+ `Motor.estado`/`retomar`); senão a equivalência `avancar` = `rodar`
  (`test_motor_avancar`, `test_backtest_avanco`) quebra. Uniões de dataclasses no estado são etiquetadas pelo nome da
  classe (renomear uma classe da fila muda o formato: subir `VERSAO_ESTADO`).
- `persistencia.quadro_*` recebem sequências (execuções, posições, eventos, dias de patrimônio com `anterior=`), não o
  `ResultadoRodada`; `persistencia.trocar_diretorio` é a troca atômica de diretório (Rodada e Conta do Paper trading).

## Aprendizados Compartilhados
- Mercado de brinquedo: `from fixtures import mercado_brinquedo as b` (`b.quadros()`, `b.painel(...)` em memória, `b.gravar_base(dir, tabelas, apta=)` para `BaseEm`, `b.adulterar(quadros, depois_de=t)`, `b.ordem(ativo, data, **campos)`); resultados à mão em `fixtures/mercado_brinquedo/esperado.py` e `LEIAME.md`. Tarefas seguintes acrescentam proventos/eventos ao gerador sem mudar os números existentes (ou atualizam `esperado.py` + LEIAME junto).
- Nomes de arquivo de teste precisam ser únicos no repo (sem `__init__.py` nos testes).
- Brinquedo: BBDC4 (proventos, subscrição, desdobramento 1:2 no pregão 40, dividendo tardio) e OGXP3 (para de
  negociar no 25); `ITUB4` fica de fora de propósito (os testes a usam como "fora do Universo"); `b.ordens_eventos()`
  + `esperado.py` têm a Rodada de eventos; `adulterar` também estraga proventos liberados depois de t.

## Sanidade na base real (Tarefa 7, exploratória: base NÃO apta, carga 20261011T012826Z, código 068a71f+diff)
- Treino: bh 94,14% (8,83% a.a. x ETF ajustado 8,90%: erro 0,064 p.p.); CDI 105,27% (erro 0); aleatória 20 sementes
  média 89,5% x benchmark−custos 100,8% (σ 25,2%; t do excesso −1,70); venda coberta não aplicável; Rodada ≤ 11,7 s.
- Validação: bh −5,95% (erro 0,462 p.p./ano, perto do limite 0,5); CDI 20,35% (erro 0); aleatória 13,0% x 15,5%
  (σ 7,2%; t −2,02); venda coberta −15,31%, 31 vencimentos coerentes (13 exercícios, 18 pós); Rodada ≤ 9,1 s.
- Sensibilidade custos +50%: bh −0,035 p.p. (Treino), aleatória −1,4 p.p. (Treino). Aprovada; refazer com base apta.

## Riscos Abertos
- Emolumentos antes de 2025-08-01 têm confiança "?" (inclui 2010–2011 repetindo 2012 e leilão = comum até 2013-12-01); pendência do usuário registrada.

- Rodar a suíte enquanto se edita `src/`, `config/` ou `schemas/` faz falhar os testes da sanidade em
  `test_backtest_referencia.py` (a chave da sanidade inclui o hash do `git diff`).

## Handoffs
- Tarefa 6 → 7/8/9: uma Rodada com artefatos = `rodada.rodar_e_gravar(...)` → `RodadaGravada(diretorio, resultado,
  trades, metricas)` em `runs/backtest/<split>-<hash12>/` (nome = hash das entradas, sem relógio; a mesma entrada
  regrava os mesmos bytes). `persistencia.ARQUIVOS` é o conjunto exato testado (o `dashboard.html` da Tarefa 8 entra
  nele e no teste). `metricas.json["suspeita"]` é `null` até a sanidade (Tarefa 7). Trades vêm de
  `trades.trades_da_rodada(resultado)` (usa `ResultadoRodada.posicoes`, as posições no fechamento de cada pregão);
  o exercício é transferido entre o trade da estrutura e o da ação ao fechamento do objeto (soma = caixa).
  Visão do revisor: `relatorio.revisor.VISIBILIDADE` (treino: métricas + trades; validação: métricas; teste: nada).
- Tarefa 7 → 8/9: `runs/backtest/sanidade/` NÃO é Rodada (pular ao listar `runs/backtest/*`); `metricas.json["suspeita"]`
  = texto (base não apta e/ou checagens reprovadas da sanidade com a mesma chave carga+commit+diff) ou null. Custos
  (inclusive os +50% da sensibilidade, `cfg.execucao.multiplicador_custos`): toda fábrica de execução recebe a tabela
  `cfg.custos()` explicitamente (`comprar_posicao`/`vender_posicao`/`execucao_de_perna` como
  `regras.custos.Cobranca(tipo, tabela)`, `exercicio.vencer(..., cfg)`, que chama `cfg.custos()`) e `custo()` exige a tabela; o `avancar`
  passa a mesma tabela, sem estado ambiente.
- Tarefa 8 → 9: o dashboard é montado só dos artefatos gravados (`relatorio.dashboard.gerar_dashboard(dir)`, exige
  `config.json`, `metricas.json` e os Parquets de patrimônio/posições/trades/execuções/IR); quem mudar `metricas.json`
  depois da gravação (como `sanidade.marcar_rodadas`) deve refazê-lo. `runs/backtest/comparativos/` não é Rodada
  (sem `config.json`).
- Tarefa 9 → PRD 4/6 (analista, modo ao vivo): o dia do Paper trading é `avanco.avancar_conta(dir, None)`
  (pregão t até o fechamento) → Snapshot com `avanco.ler_conta(dir).motor.conta` → Decisão → Ordens de t →
  `avancar_conta(dir, ordens)`. A configuração fica congelada no `estado.json` da Conta (ADR 0014). A Conta não gera
  trades, métricas nem dashboard (só o histórico em Parquet nos schemas da Rodada).
