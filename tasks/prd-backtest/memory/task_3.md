# Memoria da Tarefa: task_3.md

## Snapshot do Objetivo
Completar o ciclo de vida de posições em ações no motor: stop/alvo/prazo a cada pregão (gap, prioridade do stop, day
trade), desdobramento/grupamento/bonificação, direitos e créditos de proventos (JCP líquido) e deslistagem, tudo com
motivo na trilha e só com eventos liberados via `PainelPIT`.

## Decisoes Importantes
- **Gatilhos** (`backtest/gatilhos.py`, puro): `verificar(gatilhos, barra, *, alta, entrou_no_pregao) -> Disparo |
  None` (`motivo`, `preco` na série de referência, `na_abertura`). Gap (posição de antes do pregão): abertura no stop ou
  além → stop na abertura; idem alvo. Intradiário: stop antes do alvo. Posição aberta no próprio leilão: sem gap; se
  a entrada já abriu além do stop, dispara a preço de abertura fora do leilão. `serie_de_referencia(referencia,
  ativo=, serie=)` + `ordens.ganha_com_alta` dão o caminho objeto × prêmio (o motor só usa objeto/alta=True para ação;
  a Tarefa 5 pluga opções). `prazo_vencido(gatilhos, pregoes_na_posicao)`: conta o pregão da entrada (prazo 1 = entra
  em t, sai na abertura de t+1).
- **Execução das saídas** (`execucao.py`): stop = preço do gatilho − slippage da faixa (tick para baixo), limitado a
  [mínima, máxima] do pregão; alvo = preço do alvo sem slippage (ordem limitada); gap → taxa `leilao`; intradiário →
  `vista` ou `vista_day_trade` se `aberta_em == t` (`Execucao.day_trade=True`). Participação de 10% também vale; a
  sobra vira `Saida` agendada com o mesmo motivo. A entrada de um day trade continua pagando `leilao` (follow-up).
- `Execucao` mudou: ganhou `ativo`, `id_tese`, `tipo_custo`, `motivo_saida` (`MotivoSaida` = Literal dos 8 motivos
  da techspec) e `day_trade`; `ordem` agora é `Ordem | None` (None em gatilho/prazo/deslistagem); `abertura` é
  `Decimal | None` (None na deslistagem). Venda por Ordem tem `motivo_saida="fechamento"`.
- **Fechamento por Ordem vende a posição inteira do pregão da execução** (não a quantidade de D: um desdobramento no
  data-ex mudaria a quantidade).
- **Saídas agendadas** (`execucao.Saida`; `_Estado.saidas`): executam no passo 3 **antes** dos Fechamentos e das
  Aberturas; sem negócio ou cortada pela participação → `SaidaAdiada`/resto continua na fila (diferente de Ordem,
  nunca se perde). Uma por ativo; posição que sai por outro caminho limpa a saída.
- **Proventos** (`eventos.py` + `painel.Provento`): o painel indexa por `efetivo_em = max(data_ex, liberado_em)` e
  `VisaoPregao.proventos_efetivos(depois_de)` entrega cada evento uma vez (o motor passa o pregão anterior; no 1º
  pregão, o pregão carregado anterior, para eventos antigos não se aplicarem a uma Conta recebida). Direito =
  quantidade no **fechamento da data-com**, lida de um snapshot por pregão gravado no passo 8
  (`_Estado.fechamentos/quantidades`; antes do 1º pregão, as quantidades da Conta recebida). Funciona também para o
  evento tardio (liberado depois do data-ex; registrado com "liberado em ..., depois do data-ex ...").
- **Crédito**: no 1º pregão a partir de `data_pagamento`; **sem data de pagamento (~94% do histórico real) → crédito
  no pregão em que o direito nasce (data-ex)**; pagamento já passado (tardio) → no pregão da liberação. JCP: IR
  retido = `ao_centavo(bruto × regras_ir(data do crédito).jcp)` (a data do crédito define a alíquota: IRRF incide no
  pagamento/crédito). Dividendo/rendimento brutos. Pendência do usuário registrada.
- **Razão** (desdobramento/grupamento/bonificação; `fator` da base já é a razão, não converter): vários no mesmo
  data-ex multiplicam; `Conta.aplicar_razao(ativo, razao, preco_fracao, gatilhos)` arredonda quantidade × razão a 6
  casas (`CASAS_QUANTIDADE`; 7:1 vem 0,142857142850), custo total preservado, fração vendida a fechamento da data-com
  ÷ razão (ao centavo, sem custo; `Fracionamento.resultado_fracao` para o IR); sem ação inteira → posição sai. Stop e
  alvo ÷ razão ao centavo (HALF_UP). Bonificação sem custo atribuído (simplificação).
- **Subscrição**: só registrada (`subscricao_ignorada`).
- **Deslistagem**: `config/backtest.yaml` `eventos.deslistagem_pregoes_sem_negocio: 21` (nova seção `CfgEventos`,
  versão da config → `padrao-2`). No passo 2 de t, pregões estritamente entre o último negócio (marcação) e t ≥ 21 →
  `liquidar_deslistado` pelo último fechamento (tick), sem custo. Pendência do usuário registrada.
- `ResultadoRodada` ganhou `creditos: tuple[Credito, ...]` e `ajustes_corporativos: tuple[AjusteCorporativo, ...]`.
- Grupo de proventos aplicado em ordem: dinheiro (direitos), sem ajuste (subscrição), razão.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); só stdlib/polars já usados no repo.
- Base real: `data_pagamento` nula em 94% dos dividendos/JCP (só informada desde ~2018); ~50% dos dividendos com
  `liberado_apos_data_com`, mas só 4 eventos liberados depois do data-ex. `data_ex` nunca nula hoje.
- Brinquedo: `ITUB4` é usado pelos testes como "fora do Universo" — os ativos novos são `BBDC4` (eventos) e `OGXP3`
  (deslistado). `adulterar` agora também estraga proventos liberados depois de t.
- Somar Decimals de 28 dígitos em outra ordem muda o último dígito: compare caixas na mesma ordem das operações do
  motor (créditos antes do CDI no passo 5).
- Rodar a suíte em background enquanto se edita config contamina a baseline (3 falsos negativos em
  `test_cfg_backtest.py`).
- Smoke real: buy & hold ITUB4 2012–2019 (benchmark) em 3,4 s, 124 créditos, desdobramento 2018 (razão 1,5) com fração.

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/backtest/{gatilhos,eventos}.py`, `tests/unit/backtest/{test_gatilhos,test_eventos}.py`,
  `tests/integracao/backtest/test_backtest_eventos.py`.
- Modificados: `src/mercado/backtest/{__init__,config,conta,execucao,motor,painel}.py`, `config/backtest.yaml`
  (seção `eventos`, `padrao-2`), `config/backtest_benchmark.yaml` (comentário), `tests/fixtures/mercado_brinquedo/
  {__init__.py,esperado.py,LEIAME.md}` (BBDC4, OGXP3, `PROVENTOS_BBDC4`, `negocia`, `ordens_eventos`), testes de
  `test_{motor,execucao,painel,cfg_backtest}.py`, `test_backtest_{anti_lookahead,cli}.py`.

## Erros e Correcoes
- Teste antigo de ajuste usava stop 19,90 em PETR4 que agora dispara no pregão de entrada (mínima 19,85) → stop 19,60.
- Detalhes da trilha com a escala da base (0.500000000000) → `_num` normaliza; preço da deslistagem quantizado ao tick.

## Pronto para Proxima Execucao
- Tarefa 4 (IR): vendas em `execucoes` com `resultado`, `day_trade`, `tipo_custo`, `motivo_saida`; fração de evento em
  `ajustes_corporativos[i].fracionamento.resultado_fracao` (é alienação); JCP já líquido (IR exclusivo na fonte, não
  entra no DARF); a entrada de um day trade pagou `leilao` (reclassificar se quiser a taxa day trade nas duas pernas).
  Deslistagem vende sem custo (`tipo_custo=None`).
- Tarefa 5 (opções): `gatilhos.verificar` já serve opção (passar a barra da série de referência e `alta=
  ganha_com_alta(instrumento, referencia)`); `executar_gatilho` é específico de ação (vende a própria barra) — opções
  precisam de um executor que venda o prêmio mesmo quando o gatilho é pelo objeto. Ajuste de strike das opções em
  eventos do objeto não foi feito. `_passo_gatilhos` hoje assume ação (`alta=True`).
- Tarefa 6: persistir `creditos`, `ajustes_corporativos`, o snapshot de quantidades (posições diárias) e os novos
  tipos de evento; `motivo_saida` alimenta `trades.parquet`. Direitos a receber não entram no patrimônio
  (caixa + posições, invariante do PRD): queda no data-ex até o pagamento quando há data de pagamento.
- Tarefa 9: `_Estado` ganhou `saidas`, `ultimo_negocio`, `fechamentos/quantidades` — precisam ir para o estado
  persistido do Paper trading; `Conta.direitos` também.

## Follow-up Notes
- Entrada de day trade cobrada a `leilao` (a B3 aplica a taxa day trade nas duas pernas) — Tarefa 4 decide.
- Bonificação: custo atribuído pela companhia (Lei 9.249/95 art. 10) não está na base; hoje custo total preservado.
- Evento tardio de razão: entre o data-ex e a liberação a posição fica com a quantidade antiga marcada ao preço já
  ajustado (e um stop pode disparar em gap); aplica-se à posição atual só se ela foi aberta até a data-com
  (`aberta_em <= data_com`; rodada 2 da review). 1–2 casos reais.
- Dividendos acima de R$ 50 mil/mês por empresa tributados desde 2026 (Lei 15.270/2025) não são simulados.
- Proventos de ETFs/FIIs não estão na fonte B3 de proventos (rendimentos de BOVA11 etc. não existem na base).
- Suspensão longa (≥ 21 pregões) é tratada como deslistagem (liquidação pelo último preço).

## Correções da review thermo-nuclear (rodada 1, 2026-10-11)
- **C1 (crítico)**: Abertura na fila decidida antes do data-ex de desdobramento/grupamento/bonificação é
  **cancelada** no passo 2 (`Motor._cancelar_aberturas` + `eventos.cancela_abertura(grupo, data_decisao)`:
  `grupo.razao and data_decisao < data_ex`; tardio não cancela) → `NaoExecutada("evento corporativo no pregão de
  execução: ...")` na trilha. Opção (a) da review (prática da B3); a (b) "ajustar" ficou como pendência do usuário.
  Testes: `test_motor.py` (cancelada no data-ex; decidida no data-ex executa) e cenário no brinquedo
  (`test_backtest_eventos.py`, LEIAME "Variação").
- **M1**: `eventos.aplicar_grupo(conta, grupo, *, na_data_com, preco_data_com, t) -> list[FatoEvento]` com fatos
  tipados `DireitoCriado | SemDireito | SubscricaoIgnorada | AjusteAplicado | SemEfeito(motivo="posicao_saiu" |
  "aberta_depois_da_data_com")`. `preco_data_com` é um callable (só pedido quando há razão a aplicar: nenhuma leitura
  extra do painel nos grupos só de dinheiro). O motor só faz o `match` de formatação.
- **M2**: `execucao._vender` é a única fábrica de `Execucao` de venda (fechamento, gatilho, saída agendada,
  deslistagem; `tipo_custo=None` → sem custo). `_vender_no_leilao(...) -> Execucao | str` é o caminho do leilão
  (fechamento por Ordem = saída com motivo `fechamento`; `str` vira `NaoExecutada` ou `SaidaAdiada`). A compra é
  `_comprar_no_leilao` e usa `_bps_do_ativo`/`_quantidade_na_participacao(…, excedente)` ("sem execução" numa Ordem,
  "ficam agendadas" numa saída).
- **M3**: `_Estado.saidas: dict[str, Saida]`; limpeza num ponto só (passo 3, **depois das saídas e antes da fila**:
  fica a saída de quem ainda tem posição). Tem que ser antes das compras: limpar depois da fila deixava uma saída
  velha (posição que saiu no gatilho) vender a recompra do mesmo ativo (teste
  `test_saida_agendada_de_posicao_que_saiu_nao_vende_a_reentrada`, pego na revisão final).
  `_agendar_saida` não checa; cada caller checa uma vez (`_passo_prazos` no topo do laço — também evita repetir
  `prazo_vencido` com a saída adiada; `_passo_gatilhos` com `resta > 0 and ativo not in saidas`).
- Menores: preço da fração = `VisaoPregao.ultima_barra(ticker, ate=data_com)` (novo parâmetro `ate`; sem preço →
  `RuntimeError`), sem o fallback de t−1 que dava escala dupla e `KeyError` no 1º pregão de Conta recebida;
  `PainelPIT.primeiro_pregao` + `Motor._contar_pregoes_carregados` falham quando prazo/deslistagem começariam antes do
  histórico carregado (nota na `9_task.md`); trilha com `_num` (gatilho e stop/alvo do evento; gatilho ausente = "—");
  `gatilhos.serie_de_referencia` removida (a Tarefa 5 cria a escolha da série); `eventos.deslistado` virou
  `eventos.deslistagem(ultimo, t, *, contar_pregoes, limite) -> int | None` (detecção inteira); `executar_gatilho`
  devolve `ResultadoGatilho(execucao, resta)` (NamedTuple; o motor agenda o resto).
- Tarefa 5: sem `serie_de_referencia`; quem pluga opções passa a barra da série de referência a `verificar`.

## Correções da review thermo-nuclear (rodada 2, 2026-10-11)
- **Crítico**: `eventos.aplicar_grupo` — a razão só se aplica à posição atual se `posicao.aberta_em <= grupo.data_com`
  (senão `SemEfeito("aberta_depois_da_data_com")`); `na_data_com` decide só o direito em dinheiro. Antes, um evento
  tardio multiplicava uma posição vendida e reaberta entre o data-ex e a liberação (1:2: 200 → 400, stop 9 → 4,50).
  `aberta_em` é confiável porque o risco recusa abrir com posição aberta (risco.py: "já há posição aberta").
  Testes: `test_eventos.py` (reprodução + aberta na própria data-com ajusta; fixture `_conta(aberta_em=)`; o teste
  antigo usa `aberta_em=EX`) e `test_motor.py::test_razao_tardia_nao_ajusta_a_posicao_reaberta_entre_o_data_ex_e_a_liberacao`
  (desdobramento sintético em PETR4 no brinquedo, data-com 10, liberação 20).
- `Motor.rodar`: no fim, cada saída em `_estado.saidas` vira fato `saida_adiada` ("a Rodada terminou antes do leilão de
  execução") e `saidas` é limpo (como a fila).
- `execucao._quantidade_da_saida(posicao, barra, cfg, excedente)`: sem fracionário, o resto `quantidade % lote.padrao`
  vai junto numa saída da posição inteira (leilão: fechamento/saída agendada; e gatilho), fora do teto de participação
  (que corta só os lotes inteiros). Checagem de "nada a vender" virou `quantidade <= 0`. Com a config padrão
  (fracionário) nada muda. Pendência "só conferir" em PENDENCIAS.
- `_cancelar_aberturas` numa passada (`fica`/`canceladas`).
- Teste novo da deslistagem com último negócio antes do primeiro pregão carregado (calendário do brinquedo cortado
  no 27, OGXP3 negocia até o 25).
- Docstring de `eventos`: parágrafo de `aplicar_grupo` depois da lista (com a regra data-com/aberta_em).
- Rodada 3 da review (menor, só doc): o caso "evento de razão liberado depois do data-ex" (Abertura da data-com não
  cancelada e executada na escala antiga; stop/alvo antigos depois da liberação; marcação com quantidade antiga até a
  liberação) virou pendência em `tasks/PENDENCIAS.md` ([prd-backtest #3], opções aceitar / tratar como conhecido no
  data-ex / excluir do Universo). Sem mudança de código; suíte com 2111 passed e as 5 falhas do Vault real
  ([backtest #1]).
