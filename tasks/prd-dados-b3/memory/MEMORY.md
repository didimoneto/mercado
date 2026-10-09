# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída: `mercado.config`, `mercado.raw.{http,armazem,extracao}`, `mercado.carga`, CLI `mercado dados` com cascas (saem com código 1).

## Decisoes Compartilhadas
- Todo download passa por `Armazem.obter(fonte, url, nome=None, *, datado=False, metodo="GET", **kwargs)`; falha de rede nunca levanta (vira linha `falha` no manifesto e `ResultadoDownload.ok=False`). `caminho` relativo a `data/raw/` (`<fonte>/<nome>`, nome padrão = último segmento da URL).
- Invariante: um `caminho` pertence a uma única URL. Outra URL com um `nome` que já tem `ok` de outra URL levanta `ValueError` antes de requisitar; use `nome` distinto (ex.: codificar parâmetros do POST no nome). A mesma URL em caminhos diferentes é permitida.
- Idempotência: não baixa de novo se a última linha `ok` de `(url, caminho)` confere com o disco. Conferência rápida = tamanho (manifesto) + mtime (tabela `cache_disco`); sha256 completo só quando divergem. Verificação completa: `Armazem.conferir_integridade(fonte=None) -> list[LinhaManifesto]` (divergentes/ausentes; para `mercado dados qualidade`, Tarefa 8.0).
- `Fonte.pendentes` (Tarefa 2.0+) filtra com `Armazem.tem_ok(fonte, url, nome=None)`, que recebe os mesmos argumentos de `obter`, monta o caminho pela mesma regra (sem `datado`) e faz a mesma conferência com o disco de `obter` (bruto apagado/alterado volta a ser pendente; pode renovar `cache_disco`). Nunca remontar `f"{fonte}/{nome}"` no chamador.
- `Armazem.manifesto(fonte=None) -> list[LinhaManifesto]` (dataclass frozen; colunas url, baixado_em, fonte, caminho, sha256, status, bytes, erro, carga_id).
- ZIPs só via `Armazem.extrair(resultado)` / `extrair_zip(...)` (limites em `config/dados.yaml` > `zip`); extraídos vão para `data/extraido/`, nunca para `data/raw/`.
- Manifesto `downloads` em `data/mercado.duckdb`, `baixado_em` em TIMESTAMP UTC (sem pytz). Só recebe inserções (histórico auditável, RF-29); o único estado mutável é `cache_disco(caminho PK, mtime_ns)` (o tamanho vem de `downloads.bytes`), cache descartável da conferência rápida. Não há migrações de esquema hoje; a primeira migração real deve ganhar módulo próprio (ex.: `PRAGMA user_version`), nunca `ALTER` avulso no DDL.
- ZIP interno = extensão em `zip.extensoes_aninhadas` (`.zip`, `.itr`, `.dfp`); `x.zip` vira `x/` e colisão com uma pasta `x/` do mesmo nível é recusada em qualquer ordem de entradas.
- Fuso da B3: `mercado.regras.FUSO_B3` (usado na cópia datada do armazém).

## Aprendizados Compartilhados
- Context7 indisponível na sessão da Tarefa 1.0; APIs conferidas por introspecção. polars 2.0.0 instalado e ainda não usado: conferir a API antes do primeiro uso (Tarefa 2.0).
- Testes sem `__init__.py`: nomes de arquivo de teste únicos entre pastas.

## Riscos Abertos
- `Armazem` segura uma conexão de escrita em `data/mercado.duckdb` durante toda a carga: o lock do DuckDB bloqueia leitura por outro processo (`BaseEm`, `consultar`). Decidir a estratégia de conexão na Tarefa 3.0.
- Separador `\` em ZIPs antigos da CVM é recusado hoje (ver memory/task_1.md Follow-up).

## Handoffs
