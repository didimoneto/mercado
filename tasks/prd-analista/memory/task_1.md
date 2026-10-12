# Memoria da Tarefa: task_1.md

## Snapshot do Objetivo
Snapshot nomeado de uma Data de decisão (pasta de markdown determinística + `manifesto.json`) derivado só de
`BaseEm(D)` e de uma `ContaView` somente leitura, com indicadores técnicos próprios, scanner de vazamento, base
sintética com canários e CLI `mercado analista snapshot`.

## Decisoes Importantes
- **Datas futuras conhecidas em D**: vencimentos de séries negociadas, data-com/data-ex/pagamento de proventos já
  liberados e datas citadas no texto de Eventos entregues até D podem aparecer no Snapshot. O scanner recebe
  `datas_permitidas=datas_conhecidas_em_d(base, d)` (`snapshot.conhecidas`, consulta independente a `BaseEm(D)`), cada
  data só nos locais dela (arquivo + seção); "mês de aaaa" só com `so_mes` do mesmo mês naquele local. O manifesto não
  leva datas e nunca é local permitido. A curva do Tesouro mostra prazo em anos (não a data de vencimento) para não
  gerar datas futuras.
- **Nada da carga no Snapshot**: nem `carga_id`, nem `ultima_carga`, nem `ultimo_pregao` da base; o manifesto só tem D,
  schema, listas de ativos, sha256/bytes/tokens por arquivo e o hash do conjunto (testado).
- **Técnicos**: RSI de Cutler (médias simples das últimas 14 variações), ATR = média simples de 14 TR, vol = desvio
  amostral dos log-retornos × √252, beta = cov/var de retornos simples sobre 252 pares de pregões consecutivos de ativo
  e IBOV (janela incompleta → nulo); preços ajustados por proventos até D (`BaseEm.precos(ajustado=True)`). Wilder
  dependeria do início da série; Cutler só da janela (Snapshot independe do histórico carregado).
- **Orçamento**: tokens ≈ ceil(chars/3) (conservador para tabelas pt-BR); resumo ≤ 8000, detalhe ≤ 3000. Listas longas
  (Eventos, proventos) cortadas por `LIMITE_*` com linha de aviso; arquivo ainda acima do orçamento → `OrcamentoExcedido`
  e nada é gravado.
- **Formato**: ponto decimal, sem milhar (mesmo formato dos números da Decisão), `n/d` para ausente, datas ISO.
- **ContaView**: `id_posicao` = `id_tese`; P&L com `EstadoMotor.precos_fechamento`; margens pelas mesmas contas do
  motor (exposição bruta só ações; prêmios = `estruturas.premio_investido`). Teses (texto) entram por `teses={id: texto}`
  (o motor não guarda o texto; a Rodada da tarefa 5 deve passar as Teses das Decisões).
- `vault.materializar.termos_ocultos(raiz, d)` extraído da guarda da cópia (mesma lista: nomes + aliases de notas fora
  da cópia, staging incluído, Diários fora) para o scanner do Snapshot.
- Eventos IPE: só das companhias do Universo/carteira (join por CNPJ via `empresas`), sem "Valores Mobiliários
  negociados e detidos" (formulário mensal, ruído).

## Aprendizados
- Context7 indisponível nesta sessão (ToolSearch não encontrou): APIs de polars 2.0 / hypothesis 6.168 por introspecção.
- Base real: `empresas` (FCA) só existe a partir de 2018-02 → antes disso o Snapshot real não tem setor, fundamentos nem
  Eventos (o join por CNPJ fica vazio). 20 datas reais (2012–2022) passam no scanner; resumo 2,2k–3,0k tokens; maior
  detalhe ~2,9k antes do ajuste dos limites (eventos.md em 2019+), ~2,6k depois.
- Hypothesis + `tmp_path` dentro de `@given` dá HealthCheck: usar `tempfile.TemporaryDirectory()` e fixture de módulo.
- Ids/textos de teste não podem conter "canario" (o scanner de canários pega sem diferenciar maiúsculas).

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/snapshot/{__init__,tecnicos,conta,formato,gerar,vazamento,isolado}.py`,
  `tests/fixtures/base_sintetica/{__init__.py,LEIAME.md}`, `tests/unit/snapshot/test_snapshot_{tecnicos,conta,formato,
  gerar,vazamento}.py`, `tests/integracao/snapshot/test_snapshot_{canarios,cli,base_real}.py`,
  `tests/unit/vault/test_vault_termos_ocultos.py`.
- Modificados: `src/mercado/vault/materializar.py` (refatoração: `_visiveis`, `_proibidos`, `termos_ocultos`),
  `src/mercado/config.py` (`SNAPSHOTS_PADRAO`), `src/mercado/cli.py` (grupo `analista`, comando `snapshot`).

## Erros e Correcoes
- Scanner apontou data-com futura de provento anunciado (D=2012-01-10) e "AGOE de 29/04/2020" num Evento de 2020-03-18
  → ambos são conhecidos em D: hoje entram em `datas_conhecidas_em_d` (na época, num `datas_futuras` que saiu).
- `valor_mercado` nulo na base sintética quando o capital tinha classe sem ticker negociado → capital só da classe
  negociada.

## Pronto para Proxima Execucao
(Superado: ver "Pronto para Proxima Execucao (atualizado)" abaixo. A única fonte de datas permitidas é
`datas_conhecidas_em_d(base, d)`.)
- Tarefa 4/5: `gerar_snapshot(d, BaseEm(d), conta_view(motor.conta, d, motor.precos_fechamento, cfg, pregoes=...,
  teses=...), "1", ws/snapshot)` e depois `escanear(ws/snapshot, d, notas_ocultas=termos_ocultos(vault, d),
  datas_permitidas=datas_conhecidas_em_d(base, d))`; ocorrência → Rodada `invalida`.
- Tarefa 6 (anonimizado): `Manifesto.modo` é `Literal["nomeado"]` → estender; o scanner ganha as regras de ticker/nome
  real e "qualquer data absoluta" (então `datas_permitidas` não vale lá).

## Follow-up Notes
- Base real sem FCA antes de 2018: Treino quase todo sem setor/fundamentos/Eventos no Snapshot (PRD `dados-b3`:
  carregar FCA histórico ou ligar ISIN→CNPJ por outra fonte). Registrado em PENDENCIAS.
- `materializar` do `knowledge/` real hoje falha (`VazamentoNaCopia`: 'drawdown' citado em `00-mapa.md` e
  `risco/mapa-risco.md` sem nota aprovada) — pré-existente, PRD `memoria-vault`; o scanner do Snapshot usa só
  `termos_ocultos`, que funciona.
- `conhecidas.datas_conhecidas_em_d` permite as datas citadas no texto de **todos** os Eventos da janela (não só das linhas que sobram depois do
  corte pelo orçamento). Inofensivo (todos são PIT), mas pode ser restringido às linhas mostradas se o scanner da
  Rodada precisar ser mais estrito.

## Correções da review thermo-nuclear (2026-10-11)
- **M1 — `gerar.py` decomposto** (1027 → 96 linhas, só orquestração + orçamento): `snapshot/leitura.py` (leitores por
  domínio `ler_selecao`/`ler_mercado`/`ler_agenda`/`ler_macro` → `Dados(selecao, mercado, agenda, macro)`;
  `pregoes_ate(base)`, `DataNaoEPregao`), `snapshot/resumo.py` (`resumo_md`), `snapshot/detalhes.py` (`macro_md`,
  `carteira_md`, `eventos_md`, `ativo_md`, tabelas de rótulos, `PREGOES_DIARIOS/SEMANAIS`, `LIMITE_*`),
  `snapshot/manifesto.py` (`Manifesto`, `montar_manifesto`, `gravar` atômico, `ler_manifesto`). `formato.py` ganhou
  `AVISO`, `cabecalho`, `tabela_cortada`, `documento` e as larguras `CHARS_*`. `renderizar_snapshot` removido (m4).
  Imports mudaram: `DataNaoEPregao` vem de `regras.calendario` (3ª review; antes `snapshot.leitura`); `Manifesto`/`ler_manifesto` de `snapshot.manifesto`.
- **M2 — datas futuras com local**: `vazamento.DataFutura(data, origem, locais: tuple[Local(arquivo, secao)], so_mes)`;
  `escanear(..., datas_permitidas=Iterable[DataFutura])` aceita a data só no arquivo e na seção (último título `## `,
  por prefixo; `###` não troca a seção); "mês de aaaa" só passa com `so_mes=True` do mesmo mês naquele local.
  `snapshot/conhecidas.py::datas_conhecidas_em_d(base, d)` é a **consulta independente** a `BaseEm(D)` (não usa
  `leitura`): vencimentos de séries negociadas nos últimos `PREGOES_DE_HISTORICO` pregões (resumo/Eventos,
  eventos/Vencimentos, carteira/Posições, `opcoes/<OBJ>.md`), proventos com data > D de **qualquer** ticker
  (resumo/Eventos, eventos/Proventos, `ativos/<TICKER>.md`/Proventos do próprio ticker), datas citadas em assunto/
  categoria/tipo dos Eventos da janela `PREGOES_EVENTOS` (resumo/Eventos, eventos/Eventos (IPE)). O scanner (isolado,
  Rodada) **nunca** lê o manifesto. (A seção do resumo hoje é `## Agenda` e o manifesto não é local: ver as reviews
  seguintes.)
- **M3**: `backtest.risco.limites_da_conta(patrimonio, cfg) -> LimitesConta` (teto_ativo, teto_setor,
  teto_exposicao, teto_premios, premio_max_operacao; `margem_exposicao(exp)`, `margem_premios(inv)`,
  `risco_da_operacao(conv)`) usada por `_avaliar_abertura`, `risco_opcoes` e `conta_view`. Assinatura difere da
  sugerida (exposição/investido como argumentos dos métodos): `_avaliar_abertura` não calcula prêmios investidos.
  `RiscoView.risco_por_operacao = risco_da_operacao(patrimonio, CONVICCAO_MAXIMA=5)` (respeita `fator_conviccao[4]`).
- **M4**: `isolado.conta_persistida` lê `ordens.jsonl` (hoje `backtest.avanco.ler_conta_e_ordens`, estado e Ordens
  da mesma cópia; `ordens.ler_ordens_de_texto`) e `teses_de_abertura` pega a última Ordem `abrir`
  da Tese decidida antes de `aberta_em`.
- **M5**: `--vault` que não é pasta → saída 1 (antes de gerar); `--sem-vault` explícito → "scanner sem notas
  ocultas"; `snapshot_isolado(vault=...)` é obrigatório (keyword) e erros de `termos_ocultos` propagam (CLI: saída 1).
  `ResultadoSnapshot.notas_conferidas`.
- m1: `tecnicos.tecnicos_de_fechamentos` / `tecnicos_da_serie` (IBOV sem preço fabricado); m2: constantes nomeadas;
  m3: `SAIDA_NAO_APTA`/`SAIDA_ERRO`; m5: "{acima200} de {com200} acima da MM200"; m6: `leitura.pregoes_ate`.

## Pronto para Proxima Execucao (atualizado)
- Tarefa 4/5: depois de `gerar_snapshot`, ainda com `BaseEm(d)` aberta:
  `escanear(ws/snapshot, d, notas_ocultas=termos_ocultos(vault, d), datas_permitidas=datas_conhecidas_em_d(base, d))`
  (não usar `manifesto.datas_futuras`). Vault ilegível = erro, não aviso.
- Tarefa 2 (opções): `opcoes/<objeto>.md` já tem local permitido para os vencimentos em `conhecidas`
  (`Local("opcoes/<OBJ>.md")`, sem seção); renderizar em `detalhes.py`/módulo próprio e somar em `gerar._renderizar`.
- Tarefa 6 (anonimizado): `Manifesto.modo` em `manifesto.py`; o scanner anonimizado não usa `datas_permitidas`.

## 2ª review thermo-nuclear (10 itens menores) — o que mudou
- `Manifesto.datas_futuras`, `conhecidas.mostradas` e o local `manifesto.json` saíram: o manifesto só tem D e o
  conteúdo; `gerar` não chama `conhecidas`. Scanner continua com `datas_permitidas=datas_conhecidas_em_d(base, d)`.
- `snapshot/secoes.py`: títulos `## ` de contrato (EVENTOS, EVENTOS_IPE, PROVENTOS, VENCIMENTOS_OPCOES, POSICOES),
  prefixos. Tarefas 2/6: título novo que receba data conhecida → constante aqui + `Local` em `conhecidas`.
- `snapshot/celulas.py` (como_float, relativo, por_ticker, cdi_anual) e `snapshot/tabelas.py` (focus_tabela,
  prazo_anos, proventos_linhas, CABECALHO_PROVENTOS); `leitura` só lê, `resumo` não importa `detalhes`.
- Bug corrigido em `vazamento._permitida`: `so_mes` permitido não libera mais o dia 1 em ISO/BR (e vice-versa).
- `conhecidas.PREGOES_HISTORICO_OPCOES = 263` (constante própria); `vazamento._na_secao(do_arquivo, secao)`.
- `LimitesConta.riscos_por_conviccao` (sem `patrimonio`/`cfg`); `risco_da_operacao(conv)` levanta fora de 1..5.
- `backtest.avanco.ler_conta_e_ordens(diretorio)` (estado + Ordens da mesma cópia); `isolado` usa.
- CLI: grupo `analista` em `src/mercado/cli_analista.py` (não importa `mercado.cli`); novos comandos das tarefas
  3–8 vão lá.
- Testes novos: `tests/unit/snapshot/test_snapshot_conhecidas.py` (o provento do brinquedo é de BBDC4).
- Adiado (review disse "Later"): `tecnicos_da_serie`/`calcular_tecnicos` devolverem dataclass `Tecnicos` tipada no
  lugar de `dict`/linhas de DataFrame (eliminaria os ~40 `como_float(t.get(...))`). Fazer antes/na Tarefa 2.

## 3ª review thermo-nuclear (9 itens menores, n1–n9) — o que mudou
- n1: `backtest.avanco.ler_ordens_da_conta` apagada; a única leitura das Ordens é `ler_conta_e_ordens(diretorio)`.
- n2/n3: uma só `DataNaoEPregao(ValueError)` em `mercado.regras.calendario`; `vault.materializar` e
  `snapshot.leitura` a levantam (importam de lá; o nome continua acessível em `vault.materializar` porque é importado
  ali). `cli.py` e `cli_analista.py` importam de `regras.calendario`, sem alias. O formato de data das opções da CLI
  é `mercado.cli_comum.FORMATO_DATA` (módulo novo, não importa `cli`/`cli_analista`). Não foi para `mercado.config`
  porque o import de `config` em `cli.py` passaria de 120 colunas e voltaria a ser multilinha (contra n7).
- n4: testes do scanner não usam mais `Local(arquivo="manifesto.json")` (agora `opcoes/PETR4.md`); o teste da pasta
  confere que uma data permitida em outro arquivo **é** vazamento no `manifesto.json`.
  `test_nenhuma_data_conhecida_e_permitida_no_manifesto` em `test_snapshot_conhecidas.py`. Linhas velhas desta
  memória (`manifesto.datas_futuras`) reescritas.
- n5: a seção do resumo virou `secoes.AGENDA = "## Agenda"` (era `EVENTOS = "## Eventos"`, começo de
  `"## Eventos (IPE)"`). Fronteira de palavra não resolvia (`"## Eventos (IPE)"` começa com `"## Eventos "`).
  `tests/unit/snapshot/test_snapshot_secoes.py`: nenhuma constante é começo de outra. Tarefas 2/6: título novo em
  `secoes` precisa passar nesse teste.
- n6: `vazamento.Local` e `DataFutura` são `@dataclass(frozen=True, order=True)` (só em memória; nada os serializa —
  se o `vazamento.json` da tarefa 5 gravar, a serialização fica com quem grava). `Local.secao: str = ""` (vazia = o
  arquivo todo; era `None`, o que quebraria `order=True`), então `_na_secao` é só `secao.startswith(x.secao)` e
  `conhecidas` ordena com `sorted(locais)` (sem `_ordenados`). `Local("arquivo")` posicional funciona.
- n7: import de `mercado.config` em `cli.py` voltou a uma linha.
- n8: fixture `base_sintetica` com API pública `evento(...)` e `acrescentar(tabelas, tabela, linhas)` (cópia com
  linhas a mais); os testes não chamam mais `s._evento`/`s._quadro`.
- n9: `isolado.conta_persistida` levanta `EstadoInvalido` (CLI: saída 1, nada gerado) se `ordens.jsonl` tem linha
  inválida, em vez de descartar e mostrar `Tese: n/d`. Teste
  `test_conta_com_ordem_invalida_e_erro_sem_gerar_nada` (CLI).
