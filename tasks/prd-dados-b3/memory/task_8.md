# Memoria da Tarefa: task_8.md

## Snapshot do Objetivo
Relatório de qualidade por carga (`data/qualidade/<carga_id>.md` + `<carga_id>-brutos.csv`) e `data/estado.json`
(apta = nenhum crítico), com conferência do preço ajustado contra o Yahoo; `mercado dados qualidade` com saída 0/2/1.

## Decisoes Importantes
- **`Problema` reusado** (`mercado.problemas`, handoff do memoria-vault): novo campo opcional `contagem: int | None`;
  `onde = fonte/tabela` (fontes da tabela unidas por `+`, `-` se vazia; manifesto = `<fonte>/downloads`, Yahoo =
  `yahoo/<fonte>/precos`), exemplos no `trecho` (até `qualidade.exemplos`, `; `). `linha_de_problema` mostra `(contagem)`.
- **Módulos**: `qualidade/checks.py` (levantamentos `cobertura`, `pregoes_por_ano`, `qualidade_por_tabela`,
  `downloads_por_fonte`, `brutos_ausentes`, `conferir_schemas`; `Contexto`; registro `CHECKS` via `@_check(nome,
  *tabelas)`; `rodar_checks`), `qualidade/execucao.py` (`executar_qualidade` sem gravar, `gravar_qualidade`,
  `ResultadoQualidade`, `tamanhos_da_base`), `qualidade/relatorio.py` (`relatorio_markdown`, formatos pt-BR,
  `digest_dos_brutos`), `qualidade/estado.py` (+ `estado_da_qualidade`, `codigo_de_saida`, `SAIDA_*`),
  `fontes/yahoo_conferencia.py`.
- **Leitura**: schema de cada tabela conferido antes (`pit.base_em.particoes_conferidas`, agora pública; só
  metadados). Tabela quebrada = crítico `schema_da_tabela` só dela; as demais entram em `BaseEm(último pregão,
  permitir_nao_apta=True, registro=montar_registro(*válidas))` (o `registro=` do BaseEm passou a ser uso legítimo, não
  só de teste). Sem pregões, D = `date.max` (`TODA_A_BASE`). Nenhum método público novo em `BaseEm`.
- Check só roda se as tabelas dele estão expostas **e têm linhas** (senão repetiria `tabela_vazia`/`schema`).
- **Severidades** calibradas na base real (lista completa em PENDENCIAS #8): tabela vazia = alerta, exceto
  `pregoes`/`precos` = crítico; preços zerados (308 reais), opções sem objeto (7.363), downloads com falha = alerta;
  divergência Yahoo = crítico; Yahoo indisponível = alerta.
- **Pregões faltantes**: (a) anos de `feriados.yaml` -> todo dia de semana sem pregão e não feriado é crítico (e feriado
  com pregão é alerta); (b) qualquer ano -> 3+ dias de semana seguidos sem pregão (`dias_de_semana_sem_pregao`;
  Carnaval/Natal/Sexta-Santa+Tiradentes param em 2). Faixa 245–252 só em **ano completo** (1º pregão até 07/01 e
  último a partir de 27/12; anos do meio sempre).
- **Conferência Yahoo**: 20 ações ON/PN (units fora: sem proventos em dinheiro na B3) do lote padrão por volume nos
  últimos 63 pregões; por ticker 50 datas sorteadas (`random.Random(f"{semente}:{ticker}")`, determinístico entre
  processos) entre as comuns, encadeadas até a âncora (último pregão comum) -> pontos = elos; divergência = |razão
  base / razão Yahoo − 1|. Base ajustada = `BaseEm(D).precos(ajustado=True)`. Fetcher injetável (`ObterAjustados`);
  falha -> `ResultadoConferencia.erro`, nunca levanta. Roda mesmo com `proventos` vazia (é o check que pega a falta).
- **Manifesto**: `raw.armazem.ler_manifesto(cfg)` (DuckDB `read_only`; sem arquivo = `[]`; travado/ilegível =
  `ManifestoIndisponivel` -> alerta). Dentro de uma carga, passe `manifesto=armazem.manifesto()`: no mesmo processo,
  um `Armazem` aberto impede a conexão só-leitura ("different configuration"). `brutos_vigentes` (último ok por
  caminho) e `falhas_pendentes` (última tentativa de (url, caminho) falhou). Brutos ausentes = conferência rápida
  (existe + tamanho), sem sha256 (o completo `conferir_integridade` leria GBs).
- Relatório: frontmatter para Dataview (`tipo: relatorio-qualidade`, `apta`, contagens), seções fixas; sha256 do
  conjunto por fonte (16 hex) e total; lista completa no CSV ao lado. `agora`/`relogio` injetáveis = texto
  reprodutível (snapshot `tests/fixtures/qualidade/relatorio_esperado.md`, regenerar com `ATUALIZAR_SNAPSHOT=1`).
- Config nova `qualidade` (+ `conferencia`) em `config/dados.yaml`/`QualidadeConfig`; `Config.qualidade_dir`.
- CLI: `mercado dados qualidade [--no-conferir-yahoo]` abre log da carga, novo `carga_id`, imprime os críticos e sai com
  `codigo_de_saida`; erro (OSError, duckdb, polars, ValueError) = 1 sem gravar estado. `carregar`/`atualizar`
  continuam cascas (saem 1); a 9.0 deve terminar com `executar_qualidade(..., manifesto=, problemas_da_carga=)` +
  `gravar_qualidade` + `codigo_de_saida`.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado): yfinance 1.7.0 conferido por introspecção/experimento
  (`download(..., auto_adjust=False, multi_level_index=True)` -> colunas `("Adj Close", "PETR4.SA")`, índice
  `datetime64[s]`; `end` exclusivo). Instalado com `uv sync --extra conferencia` (o `uv run` não remove o extra).
  mypy precisa de override para `yfinance`.
- Base real (10/10/2026): qualidade inteira ~24 s (Yahoo ~17 s, `BaseEm(D).precos()` 3,4 s, checks < 1,1 s cada).
- Divergência real 59% com `proventos` vazia: desdobramentos (CPLE3 10:1, PRIO3) não ajustam; esperar a carga de
  proventos para medir de verdade.
- polars: `with_columns(expr.cast(...))` sem `.alias` cria coluna `literal` quando a expressão começa por `pl.when(lit)`.

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/qualidade/{checks,execucao,relatorio}.py`, `src/mercado/fontes/yahoo_conferencia.py`,
  `tests/fakes/base_qualidade.py`, `tests/unit/qualidade/{test_checks,test_relatorio}.py`,
  `tests/unit/fontes/test_yahoo_conferencia.py`, `tests/integracao/test_qualidade_cli.py`,
  `tests/rede/test_yahoo_rede.py`, `tests/fixtures/qualidade/relatorio_esperado.md`.
- Alterados: `problemas.py` (`contagem`), `config.py` + `config/dados.yaml`, `raw/armazem.py` (`ler_manifesto`,
  `ManifestoIndisponivel`, `brutos_vigentes`, `falhas_pendentes`), `pit/base_em.py` (`particoes_conferidas` pública,
  docstring do `registro=`), `qualidade/estado.py`, `cli.py`, `pyproject.toml` (override mypy), testes de
  config/problemas/estado/armazem/cli, `techspec.md` (componentes e CLI).
- Dados reais: `data/estado.json` (apta=false), `data/qualidade/20261010T193213Z{.md,-brutos.csv}`,
  `data/logs/20261010T193213Z.log`.

## Erros e Correcoes
- Fixture: um nível de preço deslocado no Yahoo falso só muda 1 elo por ticker (a razão absorve escala) -> o teste de
  divergência usa crescimento de 1%/dia.
- `versoes_cvm` informativo saía mesmo sem reapresentação -> só com documento reapresentado.
- `ler_manifesto` falha com o `Armazem` aberto no mesmo processo -> documentado e testado (passar o manifesto).

## Pronto para Proxima Execucao
- 9.0: fim de `carregar`/`atualizar` = `resultado = executar_qualidade(cfg, carga_id, agora=, manifesto=
  armazem.manifesto(), problemas_da_carga=[*DiagnosticoProventos.problemas(), erros de fonte -> Problema crítico
  `fonte/tabela`], obter_yahoo=yahoo_conferencia.obter_yahoo)`; `gravar_qualidade(cfg, resultado)`; `raise
  typer.Exit(codigo_de_saida(estado))`. Erro de formato de fonte (ErroFormatoB3, ErroLayout) deve virar Problema
  crítico só da tabela afetada (a tabela não é regravada).
- Para a base real ficar apta: carregar proventos (e o resto) em `data/` e rever a tolerância do Yahoo se units ou
  outras lacunas conhecidas pesarem (PENDENCIAS #8).

## Follow-up Notes
- `emissores_sem_proventos` tira o emissor com `left(ticker, 4)` no SQL; `regras.classes` tem o padrão
  `_EMISSOR_DO_TICKER` (privado, regex): se a review pedir, expor uma regra de emissor em `mercado.regras`.
- Defasagem por fonte (ex.: `macro`/`indices` sem o último pregão) não é checada; candidata para a 9.0 (atualização
  diária).
- `payoff no vencimento` e `comparar_com_csv` (amostral das versões CVM) ficaram para os testes `-m rede` da 9.0.
- `DiagnosticoProventos.problemas()` (só em memória durante `carregar_proventos`) depende da orquestração da 9.0 para
  chegar ao relatório (`problemas_da_carga`).
- Os avisos "base não apta ... permitir_nao_apta" do `BaseEm` aparecem no log de toda rodada de qualidade (esperado,
  a qualidade lê a base antes de decidir); se incomodar, um parâmetro para silenciar no `BaseEm`.

## Correções da review thermo-nuclear (8.0) — 2026-10-10
- M1 (code judo): `qualidade/checks.py` sem decorator nem lista mutável. `CHECKS` é uma tupla explícita (validada
  por `_nomes_unicos`, ValueError em nome repetido) de `Check` (Protocol: `nome`, `tabelas`, `__call__(ctx)`).
  `CheckPorConsulta` (dataclass declarativa: nome, tabelas, severidade, tabela do `onde`, descricao, consulta,
  ordem, exemplo(linha dict), parametros) substitui os 7 checks repetidos (pregao_sem_precos/opcoes via
  `_pregao_sem`, precos_inconsistentes, ativos_sem_preco, empresas_sem_preco, opcoes_sem_objeto,
  provento_liberado_apos_data_com, provento_sem_preco_referencia); `CheckPorFuncao` para os de lógica em Python.
  A ordem da tupla é a de antes (o snapshot do relatório não mudou). O arquivo continua único `checks.py` (a
  techspec cita esse nome; o split em pacote era opcional). Check novo da 9.0: `CheckPorConsulta` sempre que der.
- M2: `fontes/yahoo_conferencia.py` só com o adaptador (`obter_yahoo`, `_ajustados_do_yahoo`, `SCHEMA_AJUSTADOS`,
  `ConferenciaIndisponivel`, `ObterAjustados`); comparação, `SCHEMA_PONTOS` e `ResultadoConferencia` em
  `qualidade/conferencia_yahoo.py`. Formatadores `numero/percentual/tamanho/segundos` em `qualidade/formato.py`
  (checks não importa mais relatorio). O CLI e o teste continuam usando `yahoo_conferencia.obter_yahoo` por
  atributo (o monkeypatch depende disso).
- m5: `ResultadoConferencia(tickers, cfg: ConferenciaConfig, pontos, sem_dados, erro)`; `tolerancia` e
  `fracao_minima` viraram propriedades.
- m3: `arquivos.gravar_atomico(caminho, texto, newline=)` (temporário + os.replace, remove o .tmp em falha), usado
  por `gravar_estado`, pela lista CSV (montada em StringIO, `newline=""` mantém o CRLF do csv) e pelo .md; estado
  por último. Docstring do CLI: "1 = erro (data/estado.json não atualizado)". Teste novo de falha real dentro de
  `gravar_qualidade` (`test_falha_ao_gravar_o_relatorio_mantem_o_estado_anterior`).
- m4 pluralização "2 problemas críticos" (teste); m6 `Contexto.exemplos` com `islice` (teste de consumo
  preguiçoso); m7 `raw.armazem.por_fonte` usado por checks (downloads, downloads_por_fonte) e relatorio; m8
  docstring de `versoes_cvm` com a premissa da numeração 1..N; m9 "o mesmo sorteio para os mesmos dados" (config e
  conferencia_yahoo); m10 subtarefa 9.7 em `9_task.md`. Techspec (linhas 20/24) atualizada com os módulos novos.
- Extra: `divergencia_yahoo` ordena os exemplos com desempate (ticker, t1), porque empates em 900% trocavam de ordem
  entre execuções.
- Base real: `uv run mercado dados qualidade` -> `data/qualidade/20261010T195839Z.md`, saída 2, mesmos problemas da
  carga 20261010T193213Z (só o crítico `divergencia_yahoo`, 59,0%; PENDENCIAS #8 continua valendo).

## Segunda review thermo-nuclear (2026-10-10)
- `ResultadoConferencia.piores()` (ordem: divergência desc, ticker, t1) é o único lugar da ordenação; checks usa o
  resultado inteiro e relatorio usa `.head(_PIORES_PONTOS)`. As propriedades `tolerancia`/`fracao_minima` saíram:
  use `c.cfg.tolerancia` e `c.cfg.fracao_minima`.
- `checks.Contexto.manifesto: Sequence[LinhaManifesto] | ManifestoIndisponivel` (o campo `motivo_sem_manifesto` saiu).
  `downloads` e `versoes_cvm` testam com isinstance; `execucao` passa `()` para `downloads_por_fonte`/`brutos_vigentes`
  quando o manifesto está indisponível.
- `arquivos.gravar_atomico` grava no temporário `<nome>.<pid>.tmp`. `vault/estado_lote.py` agora usa o helper (a cópia
  `_gravar_atomico` saiu).
- `conferencia_yahoo.TABELAS = ("precos", "proventos", "pregoes")`. Se faltar uma delas (schema quebrado) e o Yahoo
  foi pedido, `execucao` monta `ResultadoConferencia((), cfg, erro="tabelas fora da base (schema inválido): ...")`,
  que vira o alerta `conferencia_yahoo_indisponivel` com a causa. O check `divergencia_yahoo` continua exigindo só
  `("precos",)`. ARMADILHA: `rodar_checks` também pula checks cujas tabelas não têm linhas. Exigir proventos no
  check fazia a base real (proventos vazio) sair APTA com a conferência reprovada. Há um teste que cobre isso
  (`test_conferencia_roda_com_proventos_vazio_e_reprova`).
- Base real: `data/qualidade/20261010T203135Z.md` com 1 crítico `divergencia_yahoo` (59,0%), 18 alertas e `apta: false`.

## Terceira review thermo-nuclear (2026-10-10)
- `regras.classes.PADRAO_EMISSOR_DO_TICKER` agora é público (antes `_EMISSOR_DO_TICKER`). O regex funciona igual no Polars e no DuckDB (RE2). No SQL, use `regexp_extract(ticker, $padrao, 1)` junto com `regexp_matches(ticker, $padrao)`; não use `left(ticker, 4)`. Tickers fora do lote padrão (SNSL3M, BPAC13, XPTO3B) não têm emissor. `emissores_sem_proventos` usa o regex.
- `checks.downloads_por_fonte(manifesto, brutos, raw_dir)`: `brutos` são os vigentes, calculados uma vez em `execucao`. `checks.brutos_ausentes(brutos, raw_dir)` recebe os vigentes, não o manifesto.
- `execucao._manifesto` resolve o manifesto: o da carga ou `ler_manifesto`; se estiver indisponível, devolve o próprio erro. `execucao._conferencia` devolve None quando o Yahoo não foi pedido; se faltar uma das `conferencia_yahoo.TABELAS`, devolve `erro`. A variável `vigentes` passou a se chamar `linhas`.
- `versoes_cvm` compara com `fontes.cvm_versoes.FONTE` (importado como `FONTE_CVM_VERSOES`).
- `carregar_feriados`: `yaml.YAMLError` vira ValueError ("YAML inválido"), e a CLI mostra `erro:` em vez de traceback.
- `vault/materializar._reaproveitar` usa `arquivos.gravar_atomico`; não sobrou nenhuma outra cópia de "pid + replace" em `src` (`grep getpid`).
- Base real: `data/qualidade/20261010T205323Z.md` com as mesmas contagens de antes (1 crítico, 18 alertas).
