# Memoria da Tarefa: task_3.md

## Snapshot do Objetivo
Decisão do analista: modelo pydantic + `schemas/decisao.v1.json` (camada 1), regras de D em Python (camada 2) com
mensagens específicas em português, conversão em Ordens v1 do motor e `decisao.md` legível. Sem LLM.

## Decisoes Importantes
- **Contexto de D** (`regras.ContextoDecisao`): a techspec tinha `para_ordens(dec, d, conta, anon)`, sem Universo.
  Assinatura real (final): `v = validar(bruto, ctx, anon=None)` e `para_ordens(v)` (a `Validacao` guarda o `ctx`),
  com `ctx = ContextoDecisao(conta:
  ContaView, universo, objetos_opcoes, preco(ativo), serie(ticker), premio(serie), cfg: CfgBacktest)` (`ctx.d` =
  `conta.d`). Construtores: `contexto_do_pregao(visao: VisaoPregao, conta: ContaView, cfg: CfgBacktest)` (a Rodada, com a visão do
  motor no fechamento de D: `motor.painel.em(t)` depois de `processar_ate_fechamento(t)`) e
  `ContextoDecisao.de_tabelas(...)` (testes; tarefa 4 pode montar do Snapshot/BaseEm se precisar validar fora do motor).
- **Regras = as do motor**: lado do stop/alvo por `risco.gatilhos_fora_da_referencia` com a referência de
  `risco_opcoes.referencia_do_gatilho` (novas) ou a do `ajustar` do motor (revisões: ação = `PosicaoView.preco`;
  estrutura pelo objeto = último fechamento; pelo prêmio = `±PosicaoView.preco`, sinal trocado na trava de crédito e
  nas vendidas cobertas); séries por `estruturas.montar_pernas`; contagem por `PERNAS_NA_ABERTURA`. (Corrigido na
  revisão thermo-nuclear, ver abaixo: a referência do `ajustar` e o laço de séries eram cópias; agora são do motor.)
- Regras extras para o motor não recusar: uma posição por ativo em ações (nova onde já há ação aberta = erro, mesmo
  fechando no mesmo dia, porque o motor recusa "já há posição aberta" até a venda executar em D+1); duas novas no
  mesmo ativo; venda coberta só com ação do objeto em carteira que não está sendo fechada; prêmio de referência > 0;
  stop de ação afrouxado só até o risco da convicção da abertura (`limites_da_conta(patrimônio, cfg)`, como
  `risco._avaliar_ajuste`).
  Dimensionamento (tetos, caixa, lote) fica com o motor: Ordem válida pode ser recusada por margem/lote ou não
  executada por liquidez.
- **Schema**: stop/alvo `float` (Decimal geraria `anyOf number|string`); ≤ 2 casas conferido na camada 2
  (`em_reais`). `ativo` sem pattern (códigos `A01` do anonimizado). `revisao` e `novas` obrigatórios (lista vazia
  explícita); `notas_vault` opcional; `referencia_gatilho` obrigatório (sem padrão). Convicção 1–5, prazo ≥ 1 e ≤ 3
  novas ficam no schema (camada 1) com mensagens traduzidas (`erros_de_schema`).
- **Conversão**: revisões na ordem da Decisão (antes das novas); `manter` → nada; `ajustar`/`fechar` com
  `id_tese = id_posicao`, `tese = justificativa`, instrumento/ativo/convicção/referência da posição, prazo nulo
  (mantém); novas → `abrir` com `id_tese = f"{D}-{n}-{ativo}"` (`id_tese_nova`) e `tese = OperacaoNova.tese`
  (a invalidação fica só na Decisão). Tudo ou nada: regras violadas ou Ordem fora do contrato → `DecisaoInvalida`.
- **Anonimizado**: gancho `Desanonimizador.desfazer(Decisao) -> Decisao` (Protocol, em `analista.regras`), aplicado
  por `validar(bruto, ctx, anon)` entre o schema e as regras (traduz códigos, preços base 100 e prêmios em % de
  volta); `para_ordens` não roda o gancho.
- `decisao.md` reusa `snapshot.formato.cabecalho` (aviso de simulação único) e `formato.num`; notas como `[[nota]]`.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado): pydantic 2.14 por introspecção (tipos de erro
  `too_long`, `greater_than_equal`, `literal_error`, `json_invalid`, `extra_forbidden`, `missing`...; `gt=0` em float
  vira `0.0` no `ctx`).
- No mercado de brinquedo `PETRC21` só negocia nos pregões pares e VALE3 não negocia em P[10]: Ordens válidas
  decididas na véspera de um pregão sem negócio viram "não executadas" (não recusadas).
- A integração achou um bug real: fechar uma **estrutura** sobre o objeto marcava as ações do objeto como "fechando"
  e bloqueava a venda coberta (corrigido: só posições em ação contam).
- `jsonschema` não está instalado: "validada contra `ordem.v1.json`" = ida e volta por `linha_jsonl` →
  `ler_ordens_de_texto` + conferência estrutural (campos, obrigatórios, enums) no teste de propriedade.

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/analista/{__init__,decisao,regras,conversao,render}.py`, `schemas/decisao.v1.json`,
  `tests/fixtures/decisoes_analista.py`, `tests/unit/analista/test_analista_{decisao,conversao,render}.py`,
  `tests/integracao/analista/test_analista_decisao_motor.py`.
- Modificados (além do frontmatter da task e do `tasks.md`):
  - `src/mercado/backtest/risco.py`: `stop_afrouxado_demais` (fonte única do stop afrouxado, motor `_avaliar_ajuste`
    e validação da Decisão).
  - `src/mercado/backtest/risco_opcoes.py`: `resolver_series` (fonte única das séries vivas de uma abertura, motor
    `_avaliar_abertura_estrutura` e validação).
  - `src/mercado/snapshot/conta.py`: `PosicaoView.acoes_cobertas`; tipos `Instrumento`/`ReferenciaGatilho` nos campos;
    `ContaView.acao/vendas_cobertas/acoes_cobertas/acoes_livres`; `RiscoView.das_regras` e `_numeros_das_regras`
    (`_NumerosDasRegras`), a fonte única dos campos do quadro que vêm das Regras.

## Erros e Correcoes
- Bug da venda coberta × fechamento de estrutura (acima).
- Mensagens com `Decimal` cru do motor (`39.6400000000`) → `_legivel` normaliza o número antes de comparar (o valor
  não muda).
- Estratégia de hypothesis ingênua só gerava Decisões válidas sem novas: reescrita para mirar perto das referências
  (~7% válidas com novas; teste de controle garante o ramo válido com todos os tipos de item).

## Pronto para Proxima Execucao
- Tarefa 4 (`chamar`): `v = validar(texto_json, ctx, anon)` → `Validacao(decisao, erros, ctx)`; `v.mensagem()` é a
  lista de erros para a nova tentativa; `decisao_json(dec)` grava `decisao.json`; `decisao_md(dec, d, conta)` grava o
  md. O schema para `--json-schema` é `ARQUIVO_SCHEMA_DECISAO`.
- Tarefa 5 (Rodada): depois de `processar_ate_fechamento(t)`, `conta = conta_view(motor.conta, t,
  motor.estado().precos_fechamento, cfg, pregoes=..., teses=...)`, `ctx = contexto_do_pregao(motor.painel.em(t),
  conta, cfg)`, `ordens = para_ordens(validar(texto, ctx))`; `DecisaoInvalida` na segunda vez → "sem novas posições"
  (`receber_ordens(t, [])`). Teses para a carteira: `{id_tese: tese}` das Ordens `abrir` (e a invalidação da Decisão,
  se quiser mostrá-la).
- Tarefa 6: implementar `Desanonimizador`; `id_tese` das novas leva D (`2012-01-03-1-PETR4`) e aparece na carteira:
  no anonimizado precisa ser remapeado (vazaria data e ticker). Os erros de `validar` citam tickers/preços reais: no
  anonimizado, validar a Decisão anonimizada contra um contexto anonimizado ou traduzir as mensagens.

## Follow-up Notes
- `ContextoDecisao.de_tabelas` é o caminho para validar sem o motor (ex.: `mercado analista decidir` isolado da
  tarefa 4): falta um construtor a partir de `snapshot.leitura.Dados`/`BaseEm(D)` (preço = último fechamento bruto,
  séries vivas, prêmio de marcação); hoje só existe o da `VisaoPregao`.
- (Resolvido na própria task, depois da revisão do advisor: o afrouxamento de stop além do risco da convicção da
  abertura agora é regra da camada 2, com `cfg` no contexto.)

## Correções da revisão thermo-nuclear (3_task_review.md)
- **C1 (crítico)**: `fechar` uma posição em ação com ações travadas por venda coberta agora é erro da camada 2
  (`regras._regra_fechamento`: "fechar PETR4: 400 das 1000 ações cobrem a venda coberta t-vc; recompre a venda
  coberta antes (...) ou mantenha as ações"). O motor continua vendendo só as livres (semântica do PRD backtest,
  intocada). Contagem por `ContaView.acoes_cobertas/acoes_livres` (desde a 2ª revisão: o número do motor,
  `Conta.acoes_cobertas`, gravado em `PosicaoView.acoes_cobertas`; `vendas_cobertas` só lista os ids).
- **m7**: venda coberta nova exige ações **livres** (`ContaView.acoes_livres > 0`), além de ações em carteira que
  ficam.
- **M1**: `_referencia_da_posicao` reescrita: cada perna de `PosicaoView.pernas` → `ctx.serie(ticker)` com o sinal
  do `+/-`, prêmios por `serie.chave` de `ctx.premio` (marcação do motor), objeto por `ctx.preco`, e
  `risco_opcoes.referencia_do_gatilho` (o mesmo de `_avaliar_ajuste_estrutura`). Série que não resolve (ou sem
  prêmio, com gatilho pelo prêmio) = erro explícito; sem fallback por `custo < 0`, sem casts.
- **M2**: helpers canônicos no motor, usados pelo motor e pela validação, com o texto do motor:
  `risco.stop_afrouxado_demais(quantidade, referencia, stop_atual, novo_stop, *, conviccao, risco)` e
  `risco_opcoes.resolver_series(tickers, objeto, serie_opcao, t) -> (series, motivos)` (o motor recusa pelo
  primeiro motivo, a validação mostra todos). Mensagem de série agora "sem negócio até D (ou já vencida)".
- **M3**: fixture com `conta_motor(venda_coberta=True)` (Conta real + preços de D; `t-vc` = 400 PETRC22 vendidas
  sobre as 1000 PETR4) e `VisaoFixa` (visão de D para o `risco.avaliar_ordem`). Nova propriedade (300 exemplos):
  Decisão válida → Ordens → `avaliar_ordem` em sequência com um `Comprometido`: nenhuma `Recusada` além de lote
  (dimensionamento) e todo `Fechamento`/`FechamentoEstrutura` com a quantidade inteira. Teste de mutação manual:
  desligando a regra C1, a propriedade falha (`600 == 1000`). Integração: em P[11] do mercado de brinquedo, fechar
  as PETR4 que cobrem a venda coberta é inválido.
- **m1/m5**: `validar(bruto, ctx, anon=None)` é a porta única (schema → `Desanonimizador.desfazer` → regras);
  `Validacao.decisao` é a Decisão real; `para_ordens(validacao, ctx)` (depois `para_ordens(validacao)`, ver a 2ª
  revisão abaixo) converte a `Validacao` (`Validacao.exigir()`
  levanta `DecisaoInvalida`), sem rodar regras de novo. Ramo morto `versao != CONTRATO_DECISAO` removido.
  `Desanonimizador` mudou para `analista.regras`.
- **m2**: `ContextoDecisao` lê tudo de `cfg.risco` (`instrumentos_permitidos` inclusive); `de_tabelas(..., cfg)`
  obrigatório; `__post_init__` recusa `ContaView` montada com outros `instrumentos_permitidos`. Fixture
  `contexto(conta, cfg)`.
- **m3**: `PosicaoView.instrumento: Instrumento`, `referencia_gatilho: ReferenciaGatilho` (sem casts; render sem
  `.get` de fallback). **m4**: `_Carteira` (ações por ativo, ativos fechando, `Counter` das novas em ação) montada
  antes do laço; regra sem efeito colateral; repetidas acusadas em todas as ocorrências ("2 operações novas abrem
  VALE3"). **m6**: `render._preco` removido (`f.num`).
- **m8**: camada 2 em `src/mercado/analista/regras.py` (`ContextoDecisao`, `contexto_do_pregao`, regras,
  `Desanonimizador`, `Validacao`, `validar`); `decisao.py` ficou com modelo/schema/erros/`ler_decisao`/`em_reais`/
  `decisao_json` (191 linhas).

### Pronto para Proxima Execucao (atualizado)
- Imports: `from mercado.analista.regras import ContextoDecisao, contexto_do_pregao, validar, Validacao,
  Desanonimizador`; `from mercado.analista.conversao import para_ordens`.
- Tarefa 4: `v = validar(texto_json, ctx, anon)`; se `not v.valida`, `v.mensagem()` volta ao analista; se válida,
  `ordens = para_ordens(v)` (no `v.ctx`, sem revalidar). Tarefa 5: idem com `ctx = contexto_do_pregao(...)`.

## Correções da 2ª revisão thermo-nuclear (5 menores)
- **m1 (memória)**: `MEMORY.md` (bloco "Decisão:" e lista de módulos com `regras`), as seções antigas deste arquivo
  (contexto, anonimizado, "Pronto para Proxima Execucao") e `3_task_verification.md` (Etapa 0) agora dizem a API real:
  `v = validar(bruto, ctx, anon)` → `para_ordens(v)`, `ContextoDecisao`/`contexto_do_pregao`/`Desanonimizador` em
  `analista.regras`.
- **m2 (cobertas do motor)**: `PosicaoView.acoes_cobertas: int` (ação: `Conta.acoes_cobertas(ativo)` do motor, gravado
  por `conta_view`; estrutura: 0). `ContaView.acao(ativo)`, `acoes_cobertas`/`acoes_livres` leem esse campo;
  `_regra_fechamento` lê `p.acoes_cobertas`. `vendas_cobertas(ativo)` ficou só para os ids da mensagem. Teste:
  `test_acoes_cobertas_vem_do_motor_e_nao_da_view` (monkeypatch de `Conta.acoes_cobertas` → a view acompanha).
- **m3 (guarda das Regras)**: `RiscoView.das_regras(cfg) -> bool` (snapshot/conta.py) recalcula cada número que vem
  das Regras (`limites_da_conta` sobre patrimônio/exposição/prêmios: margens, tetos, prêmio máximo, risco da
  convicção 5) e compara as Regras copiadas (`teto_setor`, `fator_conviccao`, `exigir_stop`,
  `instrumentos_permitidos`). `ContextoDecisao.__post_init__` usa esse helper. Teste parametrizado com as 9 Regras.
- **m4 (pendência)**: item (c) de `[prd-analista #3]` em `tasks/PENDENCIAS.md` ganhou as duas regras (fechar ações
  que cobrem venda coberta = erro; venda coberta nova exige ações livres). Só acréscimo.
- **m5 (ctx da Validacao)**: `Validacao(decisao, erros, ctx)`; `validar` grava o `ctx`; `para_ordens(validacao)` (sem
  `ctx`) converte no contexto da própria validação: não há como converter contra outra Conta/outro D. Chamadas nos
  testes atualizadas; teste `test_para_ordens_converte_no_contexto_da_validacao`.

## Correções da 3ª revisão thermo-nuclear (3 menores)
- **Fonte única do quadro das Regras** (`snapshot/conta.py`): `_numeros_das_regras(patrimonio, exposicao, investido,
  cfg) -> _NumerosDasRegras` (TypedDict com os 9 campos de `RiscoView` que vêm das Regras; o mypy confere o `**`).
  `conta_view` monta `RiscoView(..., **_numeros_das_regras(...))`; `RiscoView.das_regras` virou
  `all(getattr(self, k) == v for k, v in _numeros_das_regras(...).items())`. Campo novo das Regras entra só no
  TypedDict + na função, e a guarda acompanha. Teste novo `test_das_regras_confere_cada_campo_que_vem_das_regras`
  (adulterar qualquer campo derivado → `das_regras` falso; os campos do TypedDict existem em `RiscoView`).
  Escolhi TypedDict em vez de um `QuadroRegras` aninhado para não mudar o acesso `conta.risco.teto_ativo` etc. usado
  pelo render/Snapshot.
- **Memória**: seção "Arquivos e Superficies Afetadas" com `regras.py` e os 3 arquivos existentes modificados.
- **`_Carteira` sem `acoes`** (`analista/regras.py`): `_regras_nova_acao` e `_regra_venda_coberta` usam
  `ctx.conta.acao(op.ativo)`; `_Carteira` ficou só com `fechando` e `repetidas` (`fechando` calculado direto sobre
  `ctx.conta.posicoes` em ação).
