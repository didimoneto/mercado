# Memoria da Tarefa: task_2.md

## Snapshot do Objetivo
Opções no Snapshot: `opcoes/<OBJETO>.md` para cada objeto de opções do Universo (cadeia filtrada por liquidez, prazo e
moneyness, com IV e gregas; resumo de volatilidade; proventos até os vencimentos) e a seção `## Opções` no
`resumo.md` (próximo vencimento, IV ATM, IV de referência e percentil, skew 25Δ).

## Decisoes Importantes
- **Módulos**: `snapshot/opcoes.py` = análise pura sobre quadros (`CadeiaLida` → `analisar` → `OpcoesObjeto`; filtro,
  IV ATM, skew, termo, IV de referência, percentil); `snapshot/leitura.py::ler_opcoes` lê de `BaseEm(D)` (SQL com
  janela de data, nunca `BaseEm.opcoes(objeto)` sem limite) e põe em `Dados.opcoes`; `snapshot/opcoes_md.py` renderiza
  o arquivo e a seção do resumo. `PREGOES_NEGOCIO_OPCOES` mudou de `leitura` para `opcoes` (leitura importa opcoes;
  opcoes não importa leitura).
- **Filtro** (schema 1; critério de mensal **superado em 2026-10-12**, ver "Correções da review" abaixo): negócio em algum dos últimos 5 pregões até D; vencimento > D e **mensal** (o com mais séries
  líquidas no mês do objeto: semanais, que só existem desde 2024, ficam de fora); os 2 próximos mensais + o 1º
  trimestral (mar/jun/set/dez) depois deles; moneyness `regras.opcoes.moneyness(strike, fechamento bruto do objeto no
  último pregão com negócio da janela)` em [0,8; 1,2]. Vencimentos escolhidos entre as séries que passam em liquidez e
  moneyness. Série sem negócio em D mostra preço/IV/gregas do último negócio + "Neg. há" (pregões).
- **Sem calendário futuro** (a parte de `eh_vencimento_mensal` foi **superada em 2026-10-12** pela regra aproximada, ver abaixo): `config/feriados.yaml` só cobre 2025–2027, então nenhum `Calendario` projetado serve para
  datas históricas. "Pregões até o vencimento" = `du_venc` (de `opcoes_gregas`, do pregão do último negócio) − pregões
  sem negócio até D. `regras.opcoes.eh_vencimento_mensal` não é usado (precisa de `cal.eh_pregao` no futuro).
- **Volatilidade**: só séries `calculada` com negócio em D, todos os strikes do vencimento. IV ATM = média (call/put)
  do strike mais próximo do fechamento (empate → menor strike). Skew 25Δ = IV(put Δ mais perto de −0,25) − IV(call Δ
  mais perto de +0,25), tolerância 0,10, senão n/d. IV de referência por pregão = IV ATM do 1º mensal com `du_venc` ≥
  10, nos últimos 252 pregões (lidos só perto do dinheiro, moneyness 0,8–1,2 de `opcoes_gregas`); percentil =
  100 × fração ≤ a de D, só com ≥ 21 pregões.
- **Proventos**: tipos em dinheiro (`regras.ajuste.TIPOS_EM_DINHEIRO`) liberados até D com data-ex > D (ou sem data-ex
  e data-com ≥ D) e até o último vencimento mostrado.
- **Orçamento**: `opcoes_md.TETO_TOKENS = 2900` (testado < `ORCAMENTO_DETALHE`); o que sobra das partes fixas é
  dividido igualmente entre os vencimentos; cada um mostra as séries mais líquidas que cabem, ordenadas por tipo e
  strike, com aviso "… N séries menos líquidas omitidas". `formato.quantas_cabem` e `formato.linha_de_aviso`
  (extraídos de `tabela_cortada`, que continua igual).
- **Notação Δ Γ Θ ν**: "delta", "gama", "theta", "vega" e "rho" são notas em staging (`knowledge/_lotes/derivativos-001`)
  e o scanner trata nomes de staging como ocultos em toda D → o Snapshot real falhava no scanner. A política do
  scanner (task 1) não foi mudada; pendência registrada (PRD RF-26 fala em "nomes de **Casos** ocultos").
- **Scanner**: `secoes.OPCOES = "## Opções"` (resumo) é local permitido dos vencimentos; `secoes.DIVIDENDOS_OPCOES`
  (`opcoes/<TICKER>.md`) é local permitido dos proventos do próprio ticker. `opcoes/<OBJ>.md` inteiro já era local dos
  vencimentos.
- Arquivo `opcoes/<OBJ>.md` existe para todo objeto, com "Sem séries líquidas: …" quando a cadeia fica vazia (ou o
  objeto não negociou na janela).

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado): polars por introspecção/execução.
- Base real: 6 objetos de opções por mês; PETR4 tem até ~240 séries por vencimento no mês → o corte por liquidez
  sempre atua nos objetos grandes (PETR4, BBAS3, ITUB4, BBDC4). Consultas da cadeia e do histórico de 252 pregões
  levam ~30 ms por objeto. Semanais de PETR4 só a partir de 2024 (Teste).
- `opcoes_gregas.du_venc` existe em todas as situações (calculada, iliquida, sem_solucao, no_vencimento); IV/gregas só
  em `calculada`.
- pytest importa os testes pelo basename: um teste de integração não pode ter o mesmo nome de um de unidade
  (`test_snapshot_opcoes.py` → o de integração virou `test_snapshot_cadeia_opcoes.py`).
- Base sintética: `s.com_cadeia_ampla(s.quadros())` (séries `s.CADEIA_AMPLA`, gregas pelo cálculo do PRD #1, em cache)
  e `s.D_CADEIA` = 2012-03-01; cadeia esperada no docstring de `CADEIA_AMPLA`. `s.linha_opcao(...)` monta linha de
  `opcoes`. Canário novo `s.CANARIO_SERIE = "CNRYD22"` (em `s.CANARIOS`), série lançada depois de D que passaria nos
  filtros, com gregas canário.

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/snapshot/opcoes.py`, `src/mercado/snapshot/opcoes_md.py`,
  `tests/unit/snapshot/test_snapshot_opcoes.py` (24), `tests/unit/snapshot/test_snapshot_opcoes_md.py` (8),
  `tests/integracao/snapshot/test_snapshot_cadeia_opcoes.py` (6, inclui o controle de que `CNRYD22` passaria no
  filtro: só os canários de opções, porque o Snapshot inteiro depois de D estoura com o CDI canário).
- Modificados: `snapshot/leitura.py` (`ler_opcoes`, `Dados.opcoes`), `snapshot/gerar.py` (`opcoes/<OBJ>.md`),
  `snapshot/resumo.py` (seção `## Opções`), `snapshot/secoes.py` (OPCOES, DIVIDENDOS_OPCOES), `snapshot/conhecidas.py`
  (locais novos), `snapshot/detalhes.py` (import), `snapshot/formato.py` (`quantas_cabem`, `linha_de_aviso`),
  `tests/fixtures/base_sintetica/{__init__.py,LEIAME.md}` (cadeia ampla, canário de opção),
  `tests/unit/snapshot/{test_snapshot_gerar,test_snapshot_conhecidas,test_snapshot_formato}.py`,
  `tests/integracao/snapshot/test_snapshot_canarios.py` (base com cadeia ampla + controle do CNRYD22).

## Erros e Correcoes
- 1ª rodada na base real: scanner apontou "delta/gama/theta/vega" (notas em staging) e `opcoes/BBDC4.md` passou de
  3000 tokens (~3019) com limite fixo de 2100 caracteres por vencimento → notação em símbolos e orçamento dinâmico.
  Depois: 20 datas sem ocorrência, maior `opcoes/*.md` 2893 tokens.
- Colisão de basename de teste (ver Aprendizados).

## Pronto para Proxima Execucao
- Tarefa 5 (Rodada): nada novo a passar ao scanner; `datas_conhecidas_em_d(base, d)` já cobre os locais novos.
- Tarefa 6 (anonimizado): `opcoes/<OBJ>.md` tem datas absolutas (vencimentos, data-com/ex, data do fechamento) e
  strikes/preços absolutos → o anonimizador precisa de vencimento em pregões (já há `pregoes` por vencimento), strike em
  % (`moneyness` já está na tabela) e prêmio em % do objeto; o objeto vira `O01…`. `OpcoesObjeto`/`Vencimento` têm os
  campos para isso sem reler a base.
- Tarefa 3/4 (Decisão): as séries mostradas são as que o analista pode citar em `OperacaoNova.series`; série fora da
  cadeia filtrada (ex.: menos líquida omitida) ainda pode existir na base.

## Follow-up Notes
- Política do scanner: notas em staging contam como ocultas em toda D (decisão da Tarefa 1); o PRD RF-26 fala em
  "nomes de Casos ocultos". Enquanto houver Lote não aprovado com nome genérico, qualquer texto do Snapshot pode virar
  falso positivo (aqui evitado com Δ Γ Θ ν). Pendência registrada.
- Objetos de opções de posições abertas fora do Universo de D não ganham `opcoes/<OBJ>.md` (só `selecao.objetos`);
  a revisão de uma estrutura aberta sobre objeto que saiu do Universo fica só com `carteira.md`. Avaliar na Tarefa 5.
- IV de referência mistura vencimentos diferentes ao longo dos 252 pregões (o 1º mensal com ≥ 10 pregões em cada dia);
  uma IV de prazo constante (interpolada a 21 pregões) seria mais comparável — mudança de schema.

## Correções da review thermo-nuclear (2026-10-12)
- **Crítico — vencimento mensal**: a heurística "o com mais séries no mês" (`vencimentos_mensais`, apagada) escolhia
  uma semanal como mensal depois que o mensal do mês vencia (base real 2024-03-18: 03-22/04-19/06-21 → agora
  04-19/05-17/06-21; idem 2024-06-24, 2025-03-24, 2025-08-18). Regra nova em `regras/opcoes.py`, sem calendário:
  `eh_vencimento_mensal_aproximado(v)` (exceção de carnaval do mês em `_VENCIMENTOS_EXCEPCIONAIS`; senão
  |v − `vencimento_nominal`| ≤ `TOLERANCIA_VENCIMENTO_MENSAL` = 3 dias), `MESES_VENCIMENTO_TRIMESTRAL`,
  `eh_vencimento_trimestral(v)`. Conferido nos 340 vencimentos da base (226 meses): 1 mensal por mês, sempre o
  principal; desvio −1..+1 dia; semanais a ≥ 7 dias. `snapshot/opcoes.py` só guarda `escolher_vencimentos`
  ("2 próximos + 1º trimestral") e usa a regra em `filtrar_cadeia` e `iv_referencia_diaria`. A ressalva antiga "sem
  calendário futuro, `eh_vencimento_mensal` não serve" continua valendo para a regra exata; a aproximada não precisa.
- **Leitura**: `BaseEm.opcoes(objeto, com_gregas, desde=, vencimento_depois_de=)` (condições como em `precos`, teste
  nos dois ramos). `_cadeia_lida` faz **uma** chamada `base.opcoes(objeto, desde=início dos 252 pregões)` e divide em
  polars: `linhas` (janela de 5 pregões, vencimento > D) e `historico` (calculada, iv não nula, moneyness 0,8–1,2).
  `_SQL_CADEIA` e `_SQL_HISTORICO_IV` apagados. Custo medido: ~0,6 s por objeto na base real (PETR4, 135 mil linhas).
- **Moneyness** vetorizado: `regras.opcoes.expr_moneyness(strike, spot)` (confere spot > 0 uma vez; spot 0 levanta
  `ValueError` em vez de virar "sem spot"); `iv_atm` usa `spot is None`.
- `historico_iv` agrega min/mediana/máx num `select(...).row(0)`; `Vencimento.pregoes` por `select(max).item()`: sem
  `# type: ignore` no módulo. `_proventos_ate(proventos, limite)` (um filtro; limite nulo → nenhum).
- **Percentil**: mantido o comportamento (janela **com D**, nunca 0); docstring e texto do `opcoes/<OBJ>.md` dizem
  "D incluído" — não muda a semântica já registrada na pendência (f).
- **Vols**: `CadeiaLida`/`OpcoesObjeto` têm `vol21`/`vol63` (de `mercado.tecnicos`, passados por
  `ler_opcoes(base, d, pregoes, selecao, tecnicos)`); `opcoes_md(d, analise)` sem parâmetros opcionais; `gerar.py`
  não consulta mais os técnicos.
- **Agenda × cadeia**: documentado (docstrings de `leitura`, texto do `eventos.md` e linha do `resumo.md`): a agenda
  lista os 3 próximos vencimentos de qualquer tipo (semanais inclusive); `eventos.md` ganhou a coluna "Tipo"
  (mensal/semanal, pela regra aproximada); a cadeia (`opcoes/<OBJ>.md`) só mensais.
- Pendência nova em `tasks/PENDENCIAS.md` corrigindo o item (a) de #2.

## Rodada 3 da review (thermo-nuclear)
- `BaseEm.opcoes(objeto, com_gregas, desde=)`: removido `vencimento_depois_de` (sem consumidor). `_cadeia_lida`
  continua filtrando `vencimento > D` em polars.
- IV ATM numa regra só: `_iv_atm_por(df, chaves, spot_expr)` em `snapshot/opcoes.py`, usado por `iv_atm`
  (por vencimento, `pl.lit(spot)`; levanta `ValueError` se receber mais de um vencimento) e por `iv_referencia_diaria`
  (por data, `pl.col("spot")`).
- `opcoes_md`: um único early return para `sem_series` (`_secao_volatilidade` mantém a própria checagem, porque
  também é chamada no fluxo normal).
- Comentários de teste/fixture corrigidos (2017-02-22 hipotético; PETRD22W a 7 dias do nominal).
- `ler_agenda.mensal` segue com `map_elements`, de propósito: ver o relatório de verificação.

## Rodada 4 da review (thermo-nuclear)
- Teste novo `test_iv_atm_recusa_mais_de_um_vencimento` cobre a guarda `ValueError("iv_atm espera um único
  vencimento")`.
- `opcoes_md.py`: `_secao_volatilidade` virou `_texto_volatilidade(analise)` (sempre) + `_tabela_termo(d,
  vencimentos)` (só no fluxo normal); `sem_series` agora é checado num lugar só (early return de `opcoes_md`).
  Markdown gerado idêntico.
