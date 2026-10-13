# Memoria da Tarefa: task_1.md

## Snapshot do Objetivo
Módulo puro `mercado.revisor.selecao` com todas as regras numéricas que decidem sobre Versões (candidata, Promoção,
Sharpe deflacionado, bootstrap pareado, contador de tentativas na Validação, alerta e periodicidade do Teste) e os
parâmetros em `config/ciclo.yaml` (`mercado.revisor.config`).

## Decisoes Importantes
- **Métrica-alvo indefinida (None no `metricas.json`) vale 0** em toda comparação (`sharpe_comparavel`): None sai
  quando o excesso sobre o CDI não tem desvio (Rodada rendeu o CDI). Rodada com < 3 pregões → `MetricasIncomparaveis`.
  O bootstrap aplica a mesma regra por reamostragem (desvio ≤ 1e-12 → Sharpe 0).
- **Fronteira do ΔSharpe**: Δ arredondado a 9 casas antes de comparar com 0,10 (1,20 − 1,10 = 0,0999…98 em float).
  Drawdown comparado cru (`dd <= limite`), igual à `violacao_drawdown` do `metricas.json`.
- **Drawdown de 20% em dois lugares**: `config/ciclo.yaml` (`selecao.drawdown_max_pct`, `teste.drawdown_max_pct`) e
  `backtest.metricas.LIMITE_DRAWDOWN`. A carga do `ciclo.yaml` **recusa** valor diferente do LIMITE (ADR 0003), então
  não há como divergirem.
- **Split**: critérios de candidata/Promoção exigem as três `Metricas` com `split == "validacao"` e o mesmo período
  (início, fim, pregões); `alerta_teste` exige `teste` + `validacao`. `carga_id` e Datas de decisão são conferidos por
  quem escolhe as Rodadas (Ciclo, Tarefa 6).
- **Promoção**: decide só pela nomeada; a anonimizada gera `sharpe_anonimizado` e `contaminacao` (= nomeada −
  anonimizada) no `Veredito`, sem limiar de "alta contaminação" (ver Follow-up).
- **Sharpe deflacionado**: núcleo `sharpe_deflacionado(sr, N, var, T, assimetria, curtose)` em unidades por período
  (não anualizadas), curtose não excedente; N = 1 ou var = 0 → SR0 = 0 (= PSR contra 0). Wrapper
  `sharpe_deflacionado_da_rodada(excesso, contagem)` calcula SR/assimetria/curtose do excesso diário (momentos
  populacionais, como o artigo) e desanualiza a variância dos Sharpes do contador (÷ 252).
- **Contador** `validacao/contador.json` (raiz do repo, versionado; `ARQUIVO_CONTADOR`):
  `{"formato": 1, "split": "validacao", "cargas": {carga_id: [{versao, sharpe}]}}`. Idempotente por Versão (mesmo
  Sharpe = no-op; outro = `TentativaDivergente`); `carga_id` vazio/None recusado; base nova começa do zero e as antigas
  ficam. Alerta: `tentativas > 30`. Variância amostral (n − 1). Sem trava de processo (Ciclo é um processo só).
- `alerta_teste`: regra literal `sr_teste < 0,5 × sr_validacao` (arredondada a 9 casas), também com Sharpe da
  Validação ≤ 0; `teste_devido(promocoes)` = múltiplo positivo de 5.
- Bootstrap: IID por dia (sem blocos), percentis; defaults de `config/ciclo.yaml` (5000, 90%, semente 0) quando os
  argumentos são None.

## Aprendizados
- Context7 MCP não estava disponível nesta sessão: APIs de numpy 2.5.3 (`default_rng`, `percentile`) e scipy 1.18.1
  (`norm.ppf/cdf`, `skew`, `kurtosis(fisher=False)`) conferidas por introspecção/execução.
- Exemplo do artigo (Bailey & López de Prado 2014, JPM 40(5)): N=100, V=1/2 (anual), SR anual 2,5, T=1250 (250/ano),
  γ3=−3, γ4=10 → SR0 = 0,1132, DSR = 0,9004 — reproduzido exatamente.
- O brinquedo (PRD backtest) só tem pregões do Treino e preços lineares: Sharpes enormes (±20 a 60) e drawdown ~0. O
  teste de integração troca o rótulo do Split das `Metricas` lidas (`model_copy(update={"split": ...})`).
- `excesso_diario(patrimonio.parquet)` reproduz o `metrica_alvo.valor` gravado com rel 1e-9 (mesmas funções
  `retornos_diarios`/`cdi_diario`).
- A suíte completa é lenta (~3.200 testes, dezenas de minutos); sem pytest-xdist.

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/revisor/{__init__,config,selecao,contador,modelos}.py`, `config/ciclo.yaml`,
  `tests/fixtures/metricas_sinteticas.py` (builder de `Metricas` sintéticas, reutilizável pelas Tarefas 2–6),
  `tests/unit/revisor/{test_config_ciclo,test_selecao,test_contador}.py`,
  `tests/integracao/revisor/test_selecao_rodadas_brinquedo.py`.

## Erros e Correcoes
- Teste de DSR com série de Sharpe diário ~1 dava Φ(≈10) = 1,0 exato; trocada por série com Sharpe diário ~0,1.

## Pronto para Proxima Execucao
- Tarefa 6 (Ciclo) chama: `criterio_candidata(cand_val_amostrada, vig_val_amostrada)`,
  `registrar_na_validacao(carga_id=, versao=, sharpe=sharpe_comparavel(m))` em toda Rodada amostrada de Validação de
  Versão nova, `criterio_promocao(nom, anon, vig)`, `bootstrap_pareado(*excessos_pareados(pat_cand, pat_vig))`,
  `sharpe_deflacionado_da_rodada(excesso_diario(pat), contagem)`, `teste_devido(n_promocoes)` e
  `alerta_teste(teste, validacao)`. Patrimônio via `backtest.relatorio.artefatos.ler_rodada(dir).patrimonio`.
- Tarefa 6 deve acrescentar ao `config/ciclo.yaml`/`CfgCiclo` o teto de iterações (5) e a estagnação (4).

## Follow-up Notes
- Limiar de "contaminação alta" para destacar no relatório (RF-18, techspec): não definido no PRD/techspec; o
  `Veredito` só traz o Δ. Decidir na Tarefa 6 (relatório) — possivelmente parâmetro do usuário em `ciclo.yaml`.
- Contador sem trava entre processos: se o Ciclo puder rodar em paralelo, envolver `registrar_na_validacao` em
  `arquivos.trava_exclusiva`.

## Review thermo-nuclear aplicada (m1–m10, 2026-10-13)
- **m9**: o contador saiu de `selecao.py` para `src/mercado/revisor/contador.py` (`ARQUIVO_CONTADOR`,
  `TentativaDivergente`, `ContadorIlegivel`, `TentativaValidacao`, `ContadorValidacao`, `ContagemTentativas`,
  `registrar_tentativa`, `contagem`, `ler_contador`, `gravar_contador`, `registrar_na_validacao`). `selecao.py` ficou
  puro (só lê `config/ciclo.yaml` quando a seção não é passada) e importa `ContagemTentativas` para o DSR. Testes do
  contador em `tests/unit/revisor/test_contador.py`. Trava entre processos continua como follow-up (não adicionada).
- **m2**: `ContagemTentativas(carga_id, sharpes, limite)`; `tentativas`, `variancia` (amostral, None com < 2) e
  `alerta` são `@computed_field` (saem no `model_dump`, mas não são aceitos na construção: instância incoerente
  impossível). Para N/variância arbitrários, chamar `sharpe_deflacionado` direto.
- **m3**: `sharpe_deflacionado_da_rodada` levanta `ValueError` ("registre a Rodada no contador antes do DSR") com
  contagem vazia (não é validação do modelo: `contagem()` de base sem Rodadas devolve 0 legitimamente).
- **m4**: `registrar_na_validacao(*, caminho=ARQUIVO_CONTADOR, carga_id, versao, sharpe, cfg=None)` — tudo por nome.
- **m5**: `_exigir_carga` = `if not carga_id` (sem `isinstance`); teste só com `""`.
- **m1**: `bootstrap_pareado(r_cand, r_vig, cfg: CfgBootstrap | None = None)` (difere da assinatura `n=5000, semente=0`
  da techspec, mas com os mesmos padrões via `config/ciclo.yaml`); a checagem de `n`/`nivel` saiu (o `CfgBootstrap` já
  valida). Testes: `cfg_ciclo_padrao().bootstrap.model_copy(update={"reamostragens": ..., "semente": ...})`.
- **m8**: `backtest.metricas.DESVIO_NULO` público (era `_DESVIO_NULO`), importado por `selecao`.
- **m7**: casos com Validação ≤ 0 fixados no teste (−1,0/−0,8 alerta; −1,0/−0,4 não; 0,0/−0,01 alerta; 0,0/0,0 não).
  Regra literal mantida até o usuário decidir (PENDENCIAS `[prd-revisor #1]` m7, já registrada).
- **m6**: não aplicado (decisão do usuário; PENDENCIAS `[prd-revisor #1]` m6 já registrada). Chaves de drawdown e o
  validador continuam.
- **m10**: fixture renomeada para `tests/fixtures/metricas_sinteticas.py`, com `**trocas` (topo substitui; seção dict
  mescla só as chaves dadas); `tests/unit/backtest/test_dashboard.py::_metricas` delega a ela.

### Pronto para Proxima Execucao (atualizado; substitui o bullet acima sobre o contador)
- Tarefa 6: `from mercado.revisor.contador import registrar_na_validacao` e chamar
  `registrar_na_validacao(caminho=<injetado pelo Ciclo>, carga_id=, versao=, sharpe=sharpe_comparavel(m))`;
  `bootstrap_pareado(*excessos_pareados(pat_cand, pat_vig))` (cfg opcional);
  `sharpe_deflacionado_da_rodada(excesso_diario(pat), contagem)` exige a Rodada já registrada.

## Review thermo-nuclear rodada 2 aplicada (2026-10-13)
- `ContagemTentativas`: `tentativas`/`variancia`/`alerta` agora são `@property` comuns (não `@computed_field`):
  `model_dump()` traz só `carga_id`, `sharpes`, `limite` e volta por `model_validate`/`model_validate_json`
  (substitui a nota do m2 acima). Quem persistir N (Linhagem, Tarefa 6) grava `tentativas=k.tentativas` explicitamente.
- `ler_contador(caminho)` e `gravar_contador(contador, caminho)` exigem o caminho; só `registrar_na_validacao`
  (por nome) mantém `ARQUIVO_CONTADOR` como padrão. Teste `test_io_do_contador_exige_caminho`.
- Base `ModeloRevisor` (congelado, `extra="forbid"`) em `src/mercado/revisor/modelos.py`; `selecao` e `contador` a
  importam (Tarefas 2–6 devem herdar dela).
- `tests/fixtures/metricas_sinteticas.py`: padrões com `is not None` (0/"" não somem); `test_dashboard._metricas`
  mescla a seção `custos_ir` (override parcial mantém `custos=12.34`); teste de drawdown passa só as chaves trocadas.
- `techspec.md` "Interfaces Principais" atualizada com as assinaturas reais (cfg, `sharpe_deflacionado_da_rodada`,
  `revisor/contador.py`, `ModeloRevisor`) e nota de desvio apontando para esta memória.

## Review thermo-nuclear rodada 3 aplicada (2026-10-13)
- `sharpe_deflacionado_da_rodada`: desvio (`np.std(ddof=1)`) calculado uma vez só (guarda e Sharpe usam o mesmo).
- `ContagemTentativas.variancia` usa `statistics.variance` (sem numpy em `contador.py`); None com < 2 Sharpes.
- `contagem()` mantém `_exigir_carga` só pela mensagem de domínio (comentário explica a redundância com `min_length=1`).
- Seção "Arquivos e Superficies Afetadas" corrigida (`metricas_sinteticas.py`, `contador.py`, `modelos.py`,
  `test_contador.py`); `MEMORY.md` ganhou Handoff sobre `ModeloRevisor` e "Estado Atual" completo.
