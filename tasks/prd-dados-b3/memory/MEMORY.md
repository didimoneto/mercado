# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída: `mercado.config`, `mercado.raw.{http,armazem,extracao}`, `mercado.carga`, CLI `mercado dados` com cascas (saem com código 1).
- Tarefa 2.0 concluída: `mercado.regras.{calendario,lote,opcoes,classes}`, `mercado.fontes.{cotahist_layout,cotahist}` (`CotahistFonte`, `carregar_cotahist`), `mercado.tabelas.escrita`. Carga real 2010–2026 do COTAHIST já está em `data/` (raw + Parquet no schema da 2.0, sem colunas de liberação).

## Decisoes Compartilhadas
- Todo download passa por `Armazem.obter(fonte, url, nome=None, *, datado=False, metodo="GET", **kwargs)`; falha de rede nunca levanta (vira linha `falha` no manifesto e `ResultadoDownload.ok=False`). `caminho` relativo a `data/raw/` (`<fonte>/<nome>`, nome padrão = último segmento da URL).
- Invariante: um `caminho` pertence a uma única URL. Outra URL com um `nome` que já tem `ok` de outra URL levanta `ValueError` antes de requisitar; use `nome` distinto (ex.: codificar parâmetros do POST no nome). A mesma URL em caminhos diferentes é permitida.
- Idempotência: não baixa de novo se a última linha `ok` de `(url, caminho)` confere com o disco. Conferência rápida = tamanho (manifesto) + mtime (tabela `cache_disco`); sha256 completo só quando divergem. Verificação completa: `Armazem.conferir_integridade(fonte=None) -> list[LinhaManifesto]` (divergentes/ausentes; para `mercado dados qualidade`, Tarefa 8.0).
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

## Aprendizados Compartilhados
- Context7 indisponível nas sessões das Tarefas 1.0 e 2.0; APIs conferidas por introspecção (polars 2.0.0: ver memory/task_2.md).
- polars `join_asof` com `by` não confere a ordenação: ordenar os dois lados por data e passar `check_sortedness=False`.
- Dados reais da B3 têm surpresas que fixtures não mostram (TOTREG em duas convenções, FATCOT 10^6, registros repetidos): validar cada fonte nova também contra uma carga real pequena.
- Testes sem `__init__.py`: nomes de arquivo de teste únicos entre pastas.

## Riscos Abertos
- ETFs deslistados antes de 2025-06-16 são classificados `fundo` (lista é união de fotos recentes da B3) — decisão do usuário em tasks/PENDENCIAS.md; afeta o Universo (7.0).
- `config/feriados.yaml`: 2027 `previsto`, fim de 2026 `parcial` (PENDENCIAS).
- `Armazem` segura uma conexão de escrita em `data/mercado.duckdb` durante toda a carga: o lock do DuckDB bloqueia leitura por outro processo (`BaseEm`, `consultar`). Decidir a estratégia de conexão na Tarefa 3.0.
- Separador `\` em ZIPs antigos da CVM é recusado hoje (ver memory/task_1.md Follow-up).

## Handoffs
- Para 3.0: `pregoes`/`precos`/`opcoes` não têm `publicado_em`, `liberado_em`, `qualidade`, `fonte`, `carga_id`; chaves (data), (data, ticker), (data, ticker). Migrar em `mercado.fontes.cotahist` e regravar `data/parquet` rodando de novo `data/logs/carga_cotahist_task2.py` (só renormaliza; ~80 s).
- Para 9.0: `carregar_cotahist` refaz todos os anos a cada chamada; o diário do dia dá 404 até ~21h45 e vira linha `falha`.
