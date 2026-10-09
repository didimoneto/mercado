# Memoria da Tarefa: task_1.md

## Snapshot do Objetivo
Base técnica do pacote `mercado`: config, cliente HTTP com retry/limite por host, armazém de brutos com manifesto DuckDB e extração segura de ZIP, CLI `mercado dados` (cascas) e log por carga.

## Decisoes Importantes
- Extração de ZIP ficou em `raw/extracao.py` (não dentro de `armazem.py` como a techspec sugere) por coesão: é usada pelo armazém (`Armazem.extrair`) e pode ser usada direto pelas fontes; `armazem.py` só grava/manifesta.
- Conteúdo extraído vai para `data/extraido/<fonte>/<caminho sem .zip>/` (`Config.extraido_dir`), separado de `data/raw/` (imutável). É descartável e refeito a cada `extrair`.
- Manifesto `downloads`: uma linha por tentativa (`ok`/`falha`), PK `(url, baixado_em)`, `caminho` relativo a `data/raw`, `baixado_em` em TIMESTAMP UTC sem fuso (TIMESTAMPTZ exige `pytz` no fetch do DuckDB, que não está nas dependências).
- Idempotência por `(url, caminho)`: a última linha `ok` dessa URL nesse caminho conferindo com o disco => não baixa. Conferência rápida = tamanho (`downloads.bytes`) + mtime (`cache_disco`); sha256 completo só quando o mtime diverge (e, se confere, o mtime novo vai para o cache). Arquivo ausente ou alterado => baixa de novo e registra nova linha. Outra URL pedindo um caminho que já tem `ok` de outra URL => `ValueError` antes de requisitar (invariante "um caminho pertence a uma URL"). `tem_ok` usa a mesma conferência.
- Cópia datada usa a data local de São Paulo do relógio injetado (`agora`), para que a carga das ~22h não ganhe a data UTC do dia seguinte.
- Falha definitiva de rede no armazém nunca levanta: vira linha `falha` e `ResultadoDownload(ok=False)`. Erros de programação (fonte/nome inválidos, relógio sem fuso) levantam `ValueError`.
- Retry: transitórios = erro de transporte (timeout, reset, protocolo), 408, 429, 5xx. Demais não-2xx são permanentes e falham na hora. Backoff `wait_exponential_jitter(multiplier=base, max, jitter=base)` (o parâmetro `initial` está deprecado no tenacity 9.2).
- Razão de compressão só é avaliada em arquivos > 1 MiB (constante em `extracao.py`); limites de bytes contam os bytes realmente gravados, não o cabeçalho.
- CLI: subcomandos ainda não implementados saem com código 1 e "ainda não implementado (Tarefa N)" para não enganar o timer do modo ao vivo. `carregar`/`atualizar` já abrem o log da carga.

## Aprendizados
- Context7 não estava disponível nesta sessão (ToolSearch "context7" sem resultado). APIs conferidas por introspecção no venv: tenacity 9.2.1, typer 0.27.3, httpx 0.28.1, duckdb 1.5.6, pydantic 2.14, polars 2.0.0 instalado. Nenhum código polars foi escrito nesta task: a consulta da API do polars 2.x continua pendente para a Tarefa 2.0.
- A instalação editável do `mercado` criada antes de existir `src/mercado/` não tinha `.pth`; foi preciso `uv sync --reinstall-package mercado`.
- Sem `__init__.py` em `tests/`, os nomes de arquivos de teste precisam ser únicos entre pastas (modo de import padrão do pytest).
- `logging.lastResort` imprime WARNING+ no stderr quando não há handler; por isso o CLI só registra em log dentro de `log_da_carga`.
- ruff, mypy e types-pyyaml estão no grupo dev (desde 2026-10-09); rodar `uv run ruff ...` e `uv run mypy` (config em `[tool.ruff]`/`[tool.mypy]` do pyproject).

## Arquivos e Superficies Afetadas
- `pyproject.toml` (config ruff), `config/dados.yaml` (`max_total_descompactado_bytes`, comentários)
- `src/mercado/__init__.py`, `config.py`, `carga.py`, `cli.py`, `raw/__init__.py`, `raw/http.py`, `raw/armazem.py`, `raw/extracao.py`
- `tests/unit/test_config.py`, `tests/unit/test_cli.py`, `tests/unit/raw/test_http.py`, `test_armazem.py`, `test_extracao.py`, `tests/integracao/test_download_zip_aninhado.py`

## Erros e Correcoes
- `ModuleNotFoundError: mercado` com o pacote criado: reinstalação editável.
- Idempotência só por caminho devolvia o bruto de outra URL com o mesmo nome: filtro por `url` + teste.
- `pytz` exigido pelo DuckDB ao ler TIMESTAMPTZ: coluna passou a TIMESTAMP em UTC.
- Mensagem "não implementado" duplicada no stderr (lastResort): log só dentro do contexto da carga.

## Pronto para Proxima Execucao
- Uso típico de uma fonte: `with Http(cfg.http) as http, Armazem(cfg, http, carga_id=id) as a: r = a.obter("cotahist", url, "2024/COTAHIST_A2024.ZIP"); arquivos = a.extrair(r) if r.ok else ...`.
- `fonte` precisa casar `[a-z0-9_]+`; `nome` pode ter subpastas, nunca `..`/absoluto. POST: `a.obter(..., metodo="POST", data={...})`.
- `carga_id` via `mercado.carga.novo_carga_id(datetime)` e log via `with log_da_carga(cfg, carga_id)`.
- Antes de escrever código polars na 2.0: conferir a API do polars 2.x (Context7 se disponível; senão introspecção/docs instaladas).

## Follow-up Notes
- Resolvido em 2026-10-09: o fuso agora é `mercado.regras.FUSO_B3`, importado pelo armazém.
- ZIPs antigos da CVM gerados no Windows podem usar `\` como separador; hoje são recusados como caminho inseguro. Se a Tarefa 6.0 encontrar isso em dados reais, normalizar `\` -> `/` antes da validação (mantendo a recusa de `..`).
- `Retry-After` de respostas 429 não é respeitado (só backoff); avaliar se alguma fonte exigir.
- O manifesto não registra parâmetros do corpo de POST; a identidade é `(url, caminho)`, então fontes com POST para a mesma URL devem codificar os parâmetros no nome (ex.: ANBIMA por `Dt_Ref`).
- `Armazem` mantém uma conexão de escrita em `data/mercado.duckdb` durante a carga; o lock de arquivo do DuckDB bloqueia `BaseEm`/`consultar` em outro processo enquanto isso. Considerar na Tarefa 3.0 (ex.: manifesto em arquivo DuckDB separado ou conexão curta).

## Correções da review thermo-nuclear (2026-10-09)
- `extracao.py`: ZIP interno detectado por `ZipConfig.extensoes_aninhadas` (padrão e `config/dados.yaml`: `.zip`, `.itr`, `.dfp`; validadas com ponto e minúsculas). Nunca pelo conteúdo (xlsx/docx são ZIPs). `x.itr` vira a pasta `x/`. Fixture de integração agora usa `016616ITR30092011.itr` com `InfoFinaDFin.xml`.
- `extracao.py`: BadZipFile/NotImplementedError (Deflate64)/RuntimeError (criptografia)/zlib.error/EOFError ao descompactar uma entrada viram `ZipRecusado("<zip>: '<entrada>' não pôde ser descompactado (...)")`. EOFError só tem teste por monkeypatch (o zipfile 3.12 acusa "overlapped entries" antes num arquivo truncado artificialmente).
- `http.py`: só `TimeoutException`, `NetworkError`, `RemoteProtocolError` e 408/429/5xx são transitórios; `UnsupportedProtocol`/`LocalProtocolError`/`ProxyError` falham na 1ª tentativa. Qualquer `httpx.RequestError` final vira `ErroHttp` com o nº real de tentativas. `_com_retry` usa `retentador(passo)` (sem laço nem `AssertionError`). `LimitadorPorHost` reserva o horário dentro da trava e dorme fora dela.
- `armazem.py`: invariante "um `caminho` pertence a uma única URL": outra URL com o mesmo `nome` já `ok` levanta `ValueError("<rel> já pertence a <url>; use `nome` distinto")` antes de requisitar (falhas não reservam o caminho). A mesma URL em caminhos diferentes continua permitida (POST ANBIMA por `Dt_Ref`, cópias datadas).
- `armazem.py`: `manifesto()` devolve `list[LinhaManifesto]` (dataclass frozen); novos `tem_ok(url, caminho_relativo)` (só manifesto) e `conferir_integridade(fonte=None)` (sha256 completo do último ok de cada caminho; para `mercado dados qualidade`, Tarefa 8.0). `ResultadoDownload.baixado_agora` é False em falha. `_registrar(resultado, momento)` deriva a linha do resultado; `Status = Literal["ok","falha"]`.
- `armazem.py`: coluna `mtime_ns` no manifesto (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS` migra bancos antigos). Conferência rápida: tamanho + mtime iguais → sem sha256; mtime diferente → sha256 completo e, se confere, o mtime da linha é atualizado.
- `mercado/regras/__init__.py` criado com `FUSO_B3`; o armazém importa daqui (Follow-up do fuso resolvido). Os módulos de regras das próximas tarefas devem usar este fuso.
- `config.py`: `MERCADO_CONFIG` escolhe o YAML; `data_dir` no YAML é recusado com ValueError claro; docstring documenta que `RAIZ_PROJETO` exige instalação editável.
- `pyproject.toml`: ruff, mypy e types-pyyaml no grupo dev; `[tool.mypy] strict = true` (files = src, plugin pydantic). Rodar `uv run ruff ...` e `uv run mypy` (não mais `uvx`).
- Suíte: 112 passed.

## Correções da review thermo-nuclear, rodada 2 (2026-10-09)
- `extracao.py`: `_extrair_entradas` copia todas as entradas do nível e só depois expande os ZIPs internos (lista local `internos`); a colisão `x.zip` × pasta `x/` agora é recusada nas duas ordens (antes uma ordem juntava as origens em `x/`). Efeito colateral: em `extrair_zip` os arquivos de ZIPs internos vêm depois dos arquivos soltos do mesmo nível. Teste parametrizado com as duas ordens.
- `armazem.py`: `mtime_ns` saiu de `downloads` (e de `LinhaManifesto`); nova tabela `cache_disco(caminho PK, bytes, mtime_ns)`, upsert (`INSERT OR REPLACE`) em `_registrar` (download ok) e em `obter` quando a conferência passa. `_confere_com_disco` virou predicado puro (só lê). O manifesto só recebe inserções (teste `test_manifesto_so_recebe_insercoes`).
- `armazem.py`: removidos o `ALTER TABLE ... ADD COLUMN IF NOT EXISTS mtime_ns` e o teste da migração (nenhum manifesto real existia com o esquema antigo). Bancos de desenvolvimento criados com a coluna `mtime_ns` continuam funcionando (a coluna fica sem uso; INSERTs nomeiam as colunas) — apagar `data/mercado.duckdb` se quiser o esquema limpo.
- `armazem.py`: `tem_ok(fonte, url, nome=None)` monta o caminho com a mesma `_caminho_relativo` de `obter` (agora função de módulo, sem `datado`/momento); o sufixo datado foi separado em `_datar(relativo, momento)`. Argumentos inválidos levantam o mesmo `ValueError` de `obter`.
- `MEMORY.md`: Decisões Compartilhadas com o invariante de caminho, a conferência rápida, `cache_disco` e a API (`tem_ok`, `conferir_integridade`, `LinhaManifesto`); Handoff do fuso removido (já resolvido).
- Suíte: 117 passed; ruff/format/mypy strict limpos.

## Correções da review thermo-nuclear, rodada 3 (2026-10-09)
- `armazem.py`: `tem_ok(fonte, url, nome=None)` agora faz a mesma conferência com o disco de `obter` (`_ultimo_ok` + `_vale_no_disco`), sem SQL próprio. Bruto apagado ou alterado no disco volta a ser pendente para `Fonte.pendentes`. Pode renovar `cache_disco` quando confere pelo sha256 (para a próxima chamada ser rápida mesmo que `obter` não seja chamado).
- `armazem.py`: `_confere_com_disco` virou `_conferir_com_disco(linha) -> _ResultadoConferencia(estado: Conferencia, mtime_ns)` com `Conferencia` = `DIVERGE` / `CACHE` / `SHA256` (só lê). `_vale_no_disco(linha)` faz o upsert só quando o estado é `SHA256`, usando o mtime do stat da conferência (stat antes de ler o conteúdo). `_guardar_no_cache(relativo, mtime_ns)` é um upsert direto, sem stat nem SELECT; a comparação com o cache existe num lugar só.
- `cache_disco.bytes` removida: tabela é `cache_disco(caminho PK, mtime_ns)`; o tamanho vem de `downloads.bytes`. Não havia `data/mercado.duckdb` real; um banco de desenvolvimento antigo com a coluna `bytes NOT NULL` quebraria o upsert — apagar o arquivo (o cache é descartável).
- Testes: `test_tem_ok_recebe_os_argumentos_de_obter_e_confere_o_disco` (unlink => `not tem_ok`), `test_tem_ok_recusa_bruto_alterado_e_renova_o_cache_quando_so_o_mtime_mudou`, `test_conferencia_por_cache_nao_regrava_o_cache`.
- `MEMORY.md` atualizada (`tem_ok` confere o disco; esquema do `cache_disco`). Item de idempotência das Decisões Importantes reescrito.
- Suíte: 119 passed; ruff/format/mypy strict limpos.
