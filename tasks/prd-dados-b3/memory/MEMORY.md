# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída: `mercado.config`, `mercado.raw.{http,armazem,extracao}`, `mercado.carga`, CLI `mercado dados` com cascas (saem com código 1).
- Tarefa 2.0 concluída: `mercado.regras.{calendario,lote,opcoes,classes}`, `mercado.fontes.{cotahist_layout,cotahist}` (`CotahistFonte`, `carregar_cotahist`), `mercado.tabelas.escrita`.
- Tarefa 4.0 concluída: `mercado.regras.ajuste`, `mercado.fontes.{b3_json,b3_indices,b3_proventos}`, `mercado.derivados` (`precos_ajustados.sql`), tabelas `indices` e `proventos`, `BaseEm.precos(ajustado=True)` e `BaseEm.proventos()`. Carga real validada só numa cópia em scratchpad; `data/` ainda **não** tem `indices`/`proventos` (comando em PENDENCIAS).
- Tarefa 5.0 concluída: `mercado.fontes.{bcb,ibge,tesouro,anbima_ettj,macro,copias,formato_macro}`, tabelas `macro`, `focus`, `curva` (Tesouro), `ettj`, `ettj_svensson`, `BaseEm.macro(series)`. Carga real validada só em cópia no scratchpad; `data/` ainda **não** tem as tabelas macro (comando em PENDENCIAS).
- Tarefa 6.0 concluída: `mercado.fontes.{cvm_comum,cvm_cadastro,cvm_demonstracoes,cvm_versoes,cvm_ipe,cvm}`, `mercado.regras.fundamentos`, `derivados/indicadores.sql`; tabelas `empresas` (versionada por FCA), `demonstracoes` e `capital` (versionadas por documento (cnpj, tipo, dt_refer)), `eventos`; `BaseEm.demonstracoes/eventos/indicadores`. Carga real validada só em cópia no scratchpad; `data/` ainda **não** tem as tabelas CVM e nenhuma versão anterior foi baixada (comandos e decisões em PENDENCIAS).
- Tarefa 3.0 concluída: `mercado.regras.liberacao`, `mercado.tabelas.{schemas,registro}`, `mercado.pit.base_em.BaseEm`, `mercado.qualidade.estado`, CLI `consultar`. Carga real 2010–2026 do COTAHIST em `data/` já no schema canônico; `data/estado.json` ainda não existe (use `permitir_nao_apta=True` até a 8.0).

- Tarefa 7.0 concluída: `mercado.derivados.{universo,precificacao,opcoes_gregas}`, tabelas `universo` (mes, ticker; `acoes_etfs`/`objeto_opcoes`) e `opcoes_gregas` (data, ticker; `situacao`), `BaseEm.universo()` (vigente) e `opcoes(com_gregas=True)`. Validado só em cópia no scratchpad (73 min para 2010–2026); `data/` ainda **não** tem as tabelas (depende de macro/proventos em `data/`; comando em PENDENCIAS).

- Tarefa 8.0 concluída: `mercado.qualidade.{checks,execucao,relatorio,estado}`, `mercado.fontes.yahoo_conferencia`, CLI `mercado dados qualidade [--no-conferir-yahoo]` (0 apta, 2 não apta, 1 erro). `data/estado.json` real existe com **apta=false** (só crítico: divergência Yahoo, porque `data/` não tem proventos); consumidores reais continuam com `permitir_nao_apta=True`.

## Decisoes Compartilhadas
- Todo download passa por `Armazem.obter(fonte, url, nome=None, *, datado=False, metodo="GET", **kwargs)`; falha de rede nunca levanta (vira linha `falha` no manifesto e `ResultadoDownload.ok=False`). `caminho` relativo a `data/raw/` (`<fonte>/<nome>`, nome padrão = último segmento da URL).
- Invariante: um `caminho` pertence a uma única URL. Outra URL com um `nome` que já tem `ok` de outra URL levanta `ValueError` antes de requisitar; use `nome` distinto (ex.: codificar parâmetros do POST no nome). A mesma URL em caminhos diferentes é permitida.
- Idempotência: não baixa de novo se a última linha `ok` de `(url, caminho)` confere com o disco. Conferência rápida = tamanho (manifesto) + mtime (tabela `cache_disco`); sha256 completo só quando divergem. Verificação completa: `Armazem.conferir_integridade(fonte=None) -> list[LinhaManifesto]` (divergentes/ausentes; manual — o relatório de qualidade da 8.0 só confere existência + tamanho, `qualidade.checks.brutos_ausentes`).
- `Fonte.pendentes` (Tarefa 2.0+) filtra com `Armazem.tem_ok(fonte, url, nome=None)` (ou `ok_conferido`, que devolve o resultado), que recebe os mesmos argumentos de `obter`, monta o caminho pela mesma regra (sem `datado`) e faz a mesma conferência com o disco de `obter` (bruto apagado/alterado volta a ser pendente; pode renovar `cache_disco`). Nunca remontar `f"{fonte}/{nome}"` no chamador.
- `Armazem.manifesto(fonte=None) -> list[LinhaManifesto]` (dataclass frozen; colunas url, baixado_em, fonte, caminho, sha256, status, bytes, erro, carga_id).
- ZIPs só via `Armazem.extrair(resultado)` / `extrair_zip(...)` (limites em `config/dados.yaml` > `zip`); extraídos vão para `data/extraido/`, nunca para `data/raw/`.
- Manifesto `downloads` em `data/mercado.duckdb`, `baixado_em` em TIMESTAMP UTC (sem pytz). Só recebe inserções (histórico auditável, RF-29); o único estado mutável é `cache_disco(caminho PK, mtime_ns)` (o tamanho vem de `downloads.bytes`), cache descartável da conferência rápida. Não há migrações de esquema hoje; a primeira migração real deve ganhar módulo próprio (ex.: `PRAGMA user_version`), nunca `ALTER` avulso no DDL.
- ZIP interno = extensão em `zip.extensoes_aninhadas` (`.zip`, `.itr`, `.dfp`); `x.zip` vira `x/` e colisão com uma pasta `x/` do mesmo nível é recusada em qualquer ordem de entradas.
- Fuso da B3: `mercado.regras.FUSO_B3` (usado na cópia datada do armazém).
- Fontes: `ItemDownload(fonte, url, nome=None, alternativas=())`, `baixar_item(armazem, item)` (laço genérico das alternativas) e Protocol `Fonte[Bruto]` em `mercado/fontes/__init__.py`; a fonte recebe o `Armazem` no construtor, `baixar(item) -> ResultadoDownload`, `disponiveis() -> dict[Bruto, ResultadoDownload]` (via `Armazem.ok_conferido`), `normalizar(Mapping[Bruto, ResultadoDownload], *, <contexto opcional>)` (extração via `Armazem.extrair` + `Armazem.descartar_extracao`). Conformidade checada pelo mypy (`_conforme: type[Fonte[ArquivoB3]] = CotahistFonte` sob `TYPE_CHECKING`).
- `Armazem.ok_conferido(fonte, url, nome=None) -> ResultadoDownload | None`: o resultado que `obter` devolveria sem baixar (mesma conferência com o disco); `tem_ok` = `ok_conferido(...) is not None`.
- Parquet: `Config.parquet_dir` (`data/parquet`), `mercado.tabelas.escrita`: `escrever_tabelas({tabela: df}, raiz, chaves=, coluna_data=, anos=None)` valida todas as tabelas (`validar_particoes` -> `ParticaoInvalida(ValueError)`: data nula, ano fora de `anos`, chave duplicada), grava todos os `.tmp` e só então faz os `os.replace` (erro antes disso não muda nenhuma partição); `escrever_particoes(df, raiz, tabela, ...)` é o atalho de uma tabela. Um `ano=AAAA/dados.parquet` ordenado pela chave (mesmos bytes para a mesma entrada). Também `anos_gravados`, `caminho_particao` (`ler_particao` removido: a leitura fica para `BaseEm`, Tarefa 3.0).
- Dinheiro do COTAHIST: preço por unidade `mercado.regras.lote.TIPO_PRECO = Decimal(20, 10)` (FATCOT real até 10^6), volume `Decimal(18, 2)`.
- Calendário: `Calendario(pregoes_passados, carregar_feriados())` — passado só do COTAHIST, futuro = dias úteis − `config/feriados.yaml`; fora disso `CalendarioIndisponivel`. `dias_uteis(a, b)` conta pregões em (a, b].
- Classe dos ativos: `mercado.regras.classes` (acao/etf/fii/bdr/fundo/outro; `expr_classe`, `expr_codbdi_referencia` do fracionário, `TPMERC_LOTE/FRACIONARIO/VISTA`); ETF = ISIN em `config/regras/etfs_b3.yaml` (o CODBDI 14 mistura ETFs e outros fundos). Opções sobre ações/ETFs: `mercado.regras.opcoes.expr_eh_opcao_de_acao` (070/080 + CODBDI 78/82). As regras são só expressões polars (`expr_*`); não há versões escalares.

- Liberação: só `mercado.regras.liberacao` (`liberado_em(publicado_em, hora, cal)`; `FECHAMENTO`, `HORA_FOCUS`, `HORA_IBGE`, `FIM_DO_DIA`; `publicacao_focus`, `liberado_meta_selic`, `expr_liberado_no_pregao`).
- Tabela nova = schema em `tabelas/schemas.py` (colunas comuns no fim) + `Tabela(...)` em `tabelas/registro.REGISTRO` (chave, `particao` Date, `Versionamento(coluna, documento)` se reapresentável). Escrita: `escrever_tabelas({nome: df}, raiz, anos=)` valida o schema canônico. Leitura: só `BaseEm(D)`; o teste de propriedade (`tests/integracao/test_anti_lookahead.py`) cobre a tabela sozinho e exige que todo método público novo de `BaseEm` entre em `CHAMADAS`.
- Versionadas: a vigente em D é a maior versão liberada **por documento** (versão inteira); `<tabela>_versoes` expõe todas as versões liberadas até D.
- `carga_id` das linhas = carga que baixou o bruto (`ResultadoDownload.carga_id`), não a carga atual: mesmo bruto -> mesmo Parquet (idempotência byte a byte entre cargas).
- `BaseEm` usa DuckDB em memória travado (sem arquivos, sem variáveis Python, config bloqueada) com `pyarrow.dataset` já filtrados; nunca abre `data/mercado.duckdb`. Métodos sem dados levantam `NotImplementedError` com a tarefa (desde a 7.0 nenhum método público levanta).

- Fonte que se sobrescreve: `ItemDownload(..., datado=True)` e `Armazem.tem_ok/ok_conferido(..., datado=True)` (cópia de hoje); cópias de outros dias são lidas do `manifesto(fonte)` e conferidas com `ok_conferido(fonte, url, nome_com_data)`.
- Serviços JSON da B3: `mercado.fontes.b3_json` (`url_b3`/`parametros_b3`, `numero_br`, `data_br`, `ler_json`, `ErroFormatoB3`); o nome do bruto é sempre explícito (o base64 pode ter `/`).
- Proventos ligam ao preço pelo **ISIN**; chave (isin, tipo, data_aprovacao, data_com, parcela). Preço ajustado: fator por (ISIN, data-ex) = `1 − Σdinheiro/fechamento_data_com` × `1/Π razões` (`regras.ajuste.fator_data_ex`/`sql_fator_data_ex`). Units, FIIs e ETFs não recebem dinheiro (a B3 não informa nesses serviços).
- Tabelas compartilhadas entre fontes (`macro` = SGS + SIDRA): normalizar todas antes de gravar e não regravar tabela de fonte que falhou (`fontes.macro.carregar_macro`, `TABELAS_POR_FONTE`); `escrever_tabelas` substitui a partição inteira.
- Cópias que se acumulam: `fontes.copias.Conferidor[K]` (primeira no disco e válida, cache por cópia) e as janelas anuais com releitura de 60 dias do BCB (`janelas`, `copias_que_valem`, bruto `AnoDaCopia`).
- POST de formulário: `ItemDownload(..., formulario=((campo, valor), ...))`; mesma URL em vários brutos exige a chave no `nome` (ANBIMA: `ettj/AAAA-MM-DD.csv`).
- Regras IBGE em `regras.liberacao`: `ProdutoIbge`, `divulgacao_aproximada_ibge`, `liberado_ibge`; qualidade `aproximado` (sem data oficial) prevalece sobre `revisado` (SIDRA, valor atual).
- Números de fontes externas: polars arredonda em silêncio ao converter para `pl.Decimal`; usar `fontes.formato_macro` (`decimal_exato`, `serie_decimal_virgula`).
- Testes de fonte sem rede: `tests/fakes/armazem_falso.py` (`armazem_falso(data_dir, {url: bytes})` -> Armazem real + servidor falso + relógio ajustável).

- Download que precisa ser reduzido antes de virar bruto (PDF da CVM): `ItemDownload(preparar=...)` -> `Armazem.obter(preparar=)`; o manifesto guarda sha256/bytes do arquivo preparado; `ValueError` do `preparar` = linha `falha`. Ler poucos arquivos de ZIP grande ou de ZIP interno sem extrair: `Armazem.ler_do_zip(resultado, *caminho)` / `listar_zip` (mesmos limites da extração).
- Dados com data de entrega sem hora (CVM): `regras.liberacao.liberado_entrega_cvm` + `liberacoes_por_data(serie, regra)` (uma chamada por data distinta).
- Indicadores: regras e contas só em `regras.fundamentos` (parâmetros do SQL por `parametros_indicadores`); contas cujo código muda com o plano (lucro, PL) são achadas pela descrição; classe ON/PN pelo sufixo do ticker (o `Valor_Mobiliario` do FCA erra).

- Fim de toda carga (9.0): `executar_qualidade(cfg, carga_id, agora=, manifesto=armazem.manifesto(), problemas_da_carga=..., obter_yahoo=yahoo_conferencia.obter_yahoo)` + `gravar_qualidade` + `codigo_de_saida(estado)`. Com um `Armazem` aberto no mesmo processo, `raw.armazem.ler_manifesto` (só leitura) falha: passe o manifesto. Problema de fonte = `mercado.problemas.Problema` com `onde="fonte/tabela"`, exemplos no `trecho`, `contagem` opcional; crítico deixa a base não apta.
- Check novo de qualidade: função `@_check(nome, *tabelas)` em `qualidade/checks.py` lendo por `ctx.base.sql(...)` (BaseEm no último pregão, só tabelas de schema válido e com linhas); teste com a mini-base `tests/fakes/base_qualidade.py` (limpa = zero problemas).

## Aprendizados Compartilhados
- Context7 indisponível nas sessões das Tarefas 1.0 a 6.0; APIs conferidas por introspecção/experimento (polars 2.0.0: memory/task_2.md; DuckDB 1.5.6/pyarrow 26: memory/task_3.md).
- polars `join_asof` com `by` não confere a ordenação: ordenar os dois lados por data e passar `check_sortedness=False`.
- Dados reais da B3 têm surpresas que fixtures não mostram (TOTREG em duas convenções, FATCOT 10^6, registros repetidos): validar cada fonte nova também contra uma carga real pequena.
- Testes sem `__init__.py`: nomes de arquivo de teste únicos entre pastas.
- Disco: ~8 GB livres em 10/10/2026 (raiz 96%); o scratchpad é compartilhado entre sessões. Cargas grandes (versões da CVM, ~28 GB) dependem de decisão do usuário.
- `test_anti_lookahead.py`: chave inteira sozinha é sorteada em 10^9; a contagem de views versionadas vem do registro.

- Derivados leem por `BaseEm(D, permitir_nao_apta=True)` (rodam antes da qualidade); Universo antes das gregas; `carregar_universo`/`carregar_gregas(cfg, cal, desde, ate)` refazem anos inteiros. Gregas usam processos **spawn**: script/CLI que as chama precisa do guard `if __name__ == "__main__"`.

## Riscos Abertos
- ETFs deslistados antes de 2025-06-16 são classificados `fundo` (lista é união de fotos recentes da B3) — decisão do usuário em tasks/PENDENCIAS.md; afeta o Universo (7.0).
- `config/feriados.yaml`: 2027 `previsto`, fim de 2026 `parcial` (PENDENCIAS).
- (Resolvido na 3.0) O lock de escrita do `Armazem` em `data/mercado.duckdb` não afeta `BaseEm`/`consultar`, que leem só os Parquets; continua bloqueando outro `Armazem` (duas cargas simultâneas).
- Separador `\` em ZIPs antigos da CVM é recusado hoje (ver memory/task_1.md Follow-up).

- IV dos dados reais abaixo da meta de 95% (92,9%) e indício de strike protegido por proventos na B3 (PENDENCIAS #7).

## Handoffs
- Para 7.0: `empresas` só tem tickers a partir do FCA 2018 (PENDENCIAS); os CNPJs do Universo devem virar `prioritarios` de `CvmVersoesFonte` (passada a `fontes.cvm.carregar_demonstracoes`).
- (Atendido na 8.0, exceto o que depende da orquestração 9.0) Para 8.0: resumos tipados da CVM em `fontes.cvm` (`ResumoCargaCvm`, `ResumoDemonstracoes`); separar versão anterior "pendente" de "falhou" (hoje todas `revisado`); `fontes.cvm_versoes.comparar_com_csv` para check amostral.
- Para 8.0: `DiagnosticoProventos.problemas()` (lacunas RF-10, emissores sem cópia, eventos sem ativo, rótulos ignorados) só existe em memória durante `carregar_proventos`; `proventos.liberado_apos_data_com` é o alerta persistido. Evento de dinheiro sem fechamento de referência não ajusta (dá para detectar por SQL: data-com sem preço do ISIN até ela).
- Para 9.0: `carregar_proventos` re-baixa ~836 emissores por dia (~50 min); `carregar_indices` 25 requisições/dia após a carga histórica.
- Estrutura `Problema` já existe em `mercado.problemas` (criada pela Tarefa 2.0 do `memoria-vault`): `Problema(severidade, check, onde, descricao, trecho)`, `Severidade` crítico/alerta/informativo, `tem_critico`, `formatar_texto`, `formatar_markdown(titulo=)`. A Tarefa 8.0 deve reutilizá-la (`onde` = `fonte/tabela`, exemplos/contagem no `trecho` ou estendendo a dataclass), sem criar outra.
- Para 4.0–7.0: cada fonte nova registra suas tabelas e calcula `liberado_em` pela `regras.liberacao`; datas sem hora precisam mapear as datas únicas pelo escalar (não há `expr_` geral).
- Regravar `data/parquet` do COTAHIST depois de mudar a normalização: `uv run python data/logs/carga_cotahist_task2.py "$PWD/data" 2010-01-01 <hoje>` (~80 s; segura o lock do manifesto).
- Para 9.0: `carregar_macro(FontesMacro.criar(armazem, cal, desde=), raiz, ate)` já orquestra as 5 fontes macro (~25 requisições/dia depois da primeira carga de ~123); as cópias datadas somam ~19 MB/dia (Tesouro 14 MB) — evitar cópia idêntica à anterior. ANBIMA só tem ~3 semanas: o histórico depende de coletar todo dia.
- Para 7.0: taxa livre de risco = `BaseEm(D).macro(["cdi"])` (% ao dia; em D o último visível é o de D−1).
- Para 9.0: `carregar_cotahist` refaz todos os anos a cada chamada; o diário do dia dá 404 até ~21h45 e vira linha `falha`.
- Para 8.0/9.0 (da 7.0): checks de `opcoes_gregas.situacao` (sem_solucao, sem_objeto, sem_taxa, sem_calendario) e meses sem Universo; a 9.0 precisa de um modo incremental das gregas (o ano inteiro de 2025 leva ~9 min).
