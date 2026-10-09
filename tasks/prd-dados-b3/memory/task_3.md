# Memoria da Tarefa: task_3.md

## Snapshot do Objetivo
Contrato central da base: regras de `liberado_em`, schemas canônicos com colunas comuns, registro de tabelas, escrita idempotente guiada pelo registro e `BaseEm(D)` como porta única de leitura, com teste de propriedade anti-lookahead que varre todo o registro.

## Decisoes Importantes
- `regras/liberacao.py`: `liberado_em(publicado_em, hora, cal)` — hora <= `FECHAMENTO` (17h) num pregão -> o próprio pregão; sem hora, depois do fechamento ou fora de pregão -> `cal.proximo_pregao` (estritamente depois). Constantes `HORA_FOCUS` (8h30), `HORA_IBGE` (9h), `FIM_DO_DIA` (`time.max`, CDI/Selic diária/PTAX/Tesouro/ANBIMA). Especiais: `publicacao_focus(data_coleta, cal)` (1º pregão após o domingo da semana da coleta), `liberado_meta_selic(inicio_vigencia, *, hoje) -> date | None` (None = descartar; não usa calendário, vale a própria data), `provento_liberado_depois_da_data_com`, `expr_liberado_no_pregao` (identidade documentada, para tabelas grandes do pregão). Não há versão vetorizada geral: fontes com datas sem hora (Tarefas 4–6) devem mapear as datas únicas pelo escalar (ou acrescentar uma `expr_` aqui).
- `tabelas/schemas.py`: `COLUNAS_COMUNS` (publicado_em, liberado_em Date; qualidade `pl.Enum(QUALIDADES)`; fonte, carga_id String) sempre no fim; `PREGOES/PRECOS/OPCOES`; `validar_schema` exige mesmas colunas, ordem e tipos, comuns sem nulos e `liberado_em >= publicado_em` (`SchemaInvalido(ValueError)`).
- `tabelas/registro.py`: `Tabela(nome, schema, chave, particao, versionamento=None)`; `Versionamento(coluna, documento)`; `REGISTRO` (pregoes, precos, opcoes); `montar_registro` recusa nomes/relações repetidos; `Tabela.relacoes` = (nome,) ou (nome, nome+"_versoes").
- **Versão vigente por documento**, não por chave: `QUALIFY versao = max(versao) OVER (PARTITION BY documento)`; a v2 entra inteira (conta que só existia na v1 some). `<tabela>_versoes` expõe todas as versões liberadas até D (sem lookahead; auditoria RF-32). Techspec atualizada.
- `escrever_tabelas(tabelas, raiz, *, anos=None, registro=REGISTRO)`: sem `chaves`/`coluna_data` (vêm do registro); tabela fora do registro -> `KeyError`; schema -> `SchemaInvalido` antes de gravar qualquer arquivo.
- **`carga_id` das linhas = carga que baixou o bruto** (`ResultadoDownload.carga_id`, novo campo obrigatório, vem da linha do manifesto). Assim duas cargas diferentes geram Parquets idênticos (comprovado na base real: 51 arquivos, mesmo sha256). `normalizar_registros` exige a coluna `carga_id` nos registros (`CotahistFonte._registros` acrescenta).
- `BaseEm` (`pit/base_em.py`): DuckDB `:memory:` com `enable_external_access=False`, `python_enable_replacements=False`, `lock_configuration=True`; cada tabela é um `pyarrow.dataset` filtrado (`_liberadas_ate`) registrado com o nome da tabela; tabela sem partições = dataset vazio com o schema. Cada partição é conferida contra o schema canônico ao abrir. Não abre `data/mercado.duckdb` -> **resolve o risco do lock** do armazém (leitura nunca disputa a carga). `sql(consulta, parametros=None)`; `precos(tickers, desde)`, `opcoes(objeto, com_gregas=False)` devolvem no schema canônico (qualidade volta a Enum); `precos(ajustado=True)`, `opcoes(com_gregas=True)` e proventos/demonstracoes/indicadores/eventos/macro/universo levantam `NotImplementedError` citando a tarefa. `opcoes(objeto)` devolve o histórico até D (não só a cadeia de D).
- Estado: `qualidade/estado.py` (`Estado(apta, carga_id, ultima_carga: AwareDatetime, ultimo_pregao)`, `ler_estado`, `gravar_estado` atômico, `EstadoInvalido`), `Config.estado_path`. Sem arquivo ou inválido -> `BaseNaoApta` (conservador), salvo `permitir_nao_apta=True`.
- CLI `consultar --em D [--permitir-nao-apta] [--csv] [--linhas N] SQL`: 0 ok, 2 `BaseNaoApta`, 1 erro de SQL/schema; avisa no stderr quando a base não está apta.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); APIs conferidas por experimento: DuckDB 1.5.6 `connect(config=...)` aceita as 3 travas; com `enable_external_access=false` views sobre `read_parquet` quebram, mas datasets pyarrow registrados funcionam (o pyarrow lê). `information_schema.tables` lista registrados como VIEW. pyarrow 26 `Dataset.filter(expr)`; `ds.dataset([], format="parquet", schema=...)` cria dataset vazio. polars Enum vai ao Parquet como dictionary e volta do DuckDB como VARCHAR.
- `pyarrow` sem stubs: override `ignore_missing_imports` no `pyproject.toml`.
- Tipos do pyarrow são imutáveis: para testar "sem filtro" foi preciso a costura `_liberadas_ate` (monkeypatch do módulo).

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/regras/liberacao.py`, `src/mercado/tabelas/{schemas,registro}.py`, `src/mercado/pit/{__init__,base_em}.py`, `src/mercado/qualidade/{__init__,estado}.py`, `tests/unit/regras/test_liberacao.py`, `tests/unit/tabelas/test_registro.py`, `tests/unit/pit/test_base_em.py`, `tests/unit/qualidade/test_estado.py`, `tests/integracao/test_anti_lookahead.py`.
- Alterados: `src/mercado/tabelas/{__init__,escrita}.py`, `src/mercado/fontes/cotahist.py`, `src/mercado/raw/armazem.py` (`ResultadoDownload.carga_id`), `src/mercado/config.py` (`estado_path`), `src/mercado/cli.py` (`consultar`), `src/mercado/regras/__init__.py`, `pyproject.toml` (mypy override), `tests/unit/tabelas/test_escrita.py`, `tests/unit/fontes/test_cotahist.py`, `tests/unit/raw/test_armazem.py`, `tests/unit/test_cli.py`, `tests/integracao/test_cotahist_zip_para_parquet.py`, `tasks/prd-dados-b3/techspec.md`.
- Dados reais: `data/parquet/{pregoes,precos,opcoes}` regravados no schema canônico (logs `data/logs/20261009T232737Z.log`, `20261009T232915Z.log`, `cotahist_carga_task3*.out`).

## Erros e Correcoes
- `monkeypatch.setattr(pyarrow Dataset, "filter")` falha (tipo imutável) -> costura `_liberadas_ate`.
- Contagem esperada de pregões até 30/07/2024 na fixture era 146, não 145.

## Pronto para Proxima Execucao
- Nova tabela: definir schema em `tabelas/schemas.py` (via `_com_colunas_comuns`), registrar em `REGISTRO` com chave/particao (e `Versionamento` se reapresentável). O teste de propriedade passa a cobri-la sozinho; se o schema usar um dtype novo (ex.: Datetime, List), acrescente-o em `_valor` de `tests/integracao/test_anti_lookahead.py` (o gerador falha explicitamente).
- Novo método público em `BaseEm`: acrescentar em `CHAMADAS` do teste de propriedade (`test_todo_metodo_publico_de_leitura_esta_coberto` falha senão). Trocar o `NotImplementedError` do método pela consulta via `self._linhas(tabela, condicoes)`.
- 4.0: `precos(ajustado=True)` deve calcular sob demanda dentro de `BaseEm` (SQL sobre `precos` e `proventos` já filtrados).
- 6.0: `demonstracoes`/`capital` com `Versionamento("versao", documento=(cnpj, dt_refer, ...))` — decidir o documento (provavelmente cnpj + dt_refer + tipo DFP/ITR).
- 8.0: `qualidade/estado.py` já existe (modelo + leitura/gravação); falta gerar o estado a partir dos checks.
- Real `data/` ainda não tem `estado.json`: consumidores reais precisam de `permitir_nao_apta=True` até a 8.0.

## Follow-up Notes
- `cotahist._ler_lote_padrao` ainda lê `precos` direto do Parquet (dentro da normalização, não é consumidor); aceitável, mas se a regra "leitura só por BaseEm" for estendida à escrita, mover para um leitor interno de `tabelas`.
- Desempenho: cada `BaseEm(D)` confere o schema de todas as partições (~50 arquivos hoje, 0,03 s); com ~15 tabelas × 17 anos continua barato, mas o motor (PRD 3) deve reutilizar uma instância por D.
- `opcoes(objeto)` devolve o histórico até D: na base real, `BaseEm(2026-10-08).opcoes("PETR4", com_gregas=False)` = 1.292.709 linhas em ~5 s (2015: 122 mil em 0,18 s). Para o Snapshot (PRD 4) / gregas (7.0), decidir entre um `desde=` e a semântica "cadeia em D".
- Suíte offline subiu para ~108 s (propriedade ~26 s, integração COTAHIST ~37 s).

## Correções da review thermo-nuclear (2ª rodada)
- `Tabela.versionada` removida: perguntar `t.versionamento is not None` (estreita o tipo).
- Validação da escrita é `escrita._validar(df, tabela, anos)` (schema + nulos/anos/chave); `validar_particoes` não existe mais.
- `carregar_cotahist` captura também `SchemaInvalido` (ano vai para `erros`); `KeyError` (tabela fora do registro) continua abortando. Teste de integração novo cobre o caminho.
- `_sem_registros_repetidos`: `carga_id` é valor, não identificação (invariante: cada pregão vem de um só bruto; quebra -> `ErroLayout`).
- `expr_liberado_no_pregao` é identidade de propósito: fontes de índices (5.0) devem usá-la.
- `consultar --permitir-nao-apta` sai 0 mesmo em base não apta (documentado; não usar para testar aptidão).

## Correções da review thermo-nuclear (3ª rodada)
- `test_a_propriedade_detecta_versao_errada` adultera só `CREATE VIEW` (troca `max(`->`min(`) e afirma que exatamente 1 view foi adulterada; se `BaseEm` deixar de criar a view versionada via `execute("CREATE VIEW ... max(...)")`, o teste falha em vez de passar por acaso.

## Correções da review thermo-nuclear (4ª rodada)
- `BaseEm`: ler estado e decidir aptidão estão separados (`_estado_e_motivo` devolve `(estado, motivo)`; construtor levanta `BaseNaoApta(motivo)` ou, com `permitir_nao_apta`, `log.warning(motivo)`). Novo `BaseEm.motivo_nao_apta` (None se apta); o CLI `consultar` imprime esse motivo no aviso.
- `BaseEm.d`, `BaseEm.estado`, `BaseEm.motivo_nao_apta` são `@property` somente leitura (relações filtradas no construtor; reatribuir D mentiria sobre `sql()`). `NAO_LEITURA` do teste anti-lookahead inclui os três.
- Suíte: 391 passed.
