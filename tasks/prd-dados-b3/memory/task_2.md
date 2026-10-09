# Memoria da Tarefa: task_2.md

## Snapshot do Objetivo
Calendário de pregões e fonte COTAHIST: parser próprio do layout de 245 posições, tabelas `pregoes`, `precos` e `opcoes` em Parquet particionado por ano, regras centralizadas em `mercado.regras` (calendário, lote, opções, classes).

## Decisoes Importantes
- `Fonte` adaptado ao armazém da 1.0: `CotahistFonte(armazem, feriados=, etfs=, desde=)`, `pendentes(ate) -> list[ItemDownload]`, `baixar(item) -> ResultadoDownload` (tenta `item.alternativas` se falhar), `disponiveis() -> list[ResultadoDownload]` (todo bruto ok do manifesto, conferido com o disco), `normalizar(brutos, *, mapa_isin_anterior=None)`. `ItemDownload` e o Protocol `Fonte` em `mercado/fontes/__init__.py`.
- Arquivos esperados: anual para anos fechados (`desde.year .. ate.year-1`); diário para cada pregão PROJETADO do ano corrente (dias úteis − feriados.yaml), para feriado não virar falha; mensal só como alternativa de diário com falha em mês já fechado; diário coberto por mensal ok não é pendente.
- Precedência ao normalizar um ano: anual > mensal > diário (`selecionar_por_precedencia`). `carregar_cotahist(fonte, raiz_parquet, ate)` refaz TODOS os anos com brutos a cada chamada (≈80 s para 2010–2026); um ano com `ErroLayout`/`ZipRecusado` não é regravado e vai para `ResumoCotahist.erros`.
- Validação do arquivo: linhas de 245, um 00 no início, um 99 no fim, só 00/01/99, campos numéricos/datas estritos, registros dentro do período do nome do arquivo, FATCOT potência de 10 até 10^8.
- TOTREG aceita duas convenções (`com_cabecalho_e_trailer` = n+2 e `so_cotacoes` = n): os dois aparecem em arquivos reais (A2025 e diários de out/2026 contam só os 01).
- Preço por unidade = centavos / (100·FATCOT) em `Decimal(20, 10)` (`regras.lote.TIPO_PRECO`); FATCOT real chega a 1.000.000 (AZUL53 em 2026). Volume `Decimal(18, 2)`; QUATOT já em unidades. Ofertas 0 viram nulo.
- `precos`: TPMERC 010 e 020 (fracionário), todas as classes. Classe (`regras.classes`): acao / etf / fii / bdr / fundo / outro. CODBDI 14 mistura ETF com FIAGRO/FI-Infra/FIP/FIDC/FINAM, então ETF = ISIN em `config/regras/etfs_b3.yaml` (193 ISINs, união de 19 fotos do InstrumentsConsolidated de 2025-06-16 a 2026-10-08; a B3 não serve fotos mais antigas). Fracionário usa o CODBDI do lote do mesmo ISIN no último pregão <= D.
- `opcoes`: TPMERC 070/080 com CODBDI 78/82 (opções de IBOV 74/75 fora, PRD). Estilo: primeiro token do NOMRES termina em "E" e difere das 4 letras do ticker -> europeia (raiz pode ter 5 letras: BRAVA/BRAVAE; pode terminar em E: VALE/VALEE). Objeto: CODISI -> ticker do lote padrão no último pregão <= D (join_asof backward, também com `mapa_isin_anterior` = último ticker por ISIN dos anos já gravados).
- Registros repetidos por (data, codneg, tpmerc) nos mercados usados: se os valores de mercado são idênticos e só a identificação muda (ESPECI, DISMES, ISIN, NOMRES, CODBDI), fica a linha de ESPECI mais longa; se algum valor diverge, `ErroLayout`. Casos reais: RBVA11 (D05062026), BIOM12F (A2022). O termo (030) repete códigos com prazos diferentes e não passa por isso.
- `config/feriados.yaml`: 2025 confirmado (bate com os 250 pregões do A2025), 2026 parcial (conferido até 08/10 contra o COTAHIST), 2027 previsto. Fim de semana e ano trocado são recusados.
- Escritor `tabelas/escrita.py`: um arquivo `ano=AAAA/dados.parquet` por partição, ordenado pela chave, gravação atômica; `anos=` força partição vazia; chave duplicada levanta. Mesma entrada -> mesmos bytes.

## Aprendizados
- Context7 indisponível de novo (ToolSearch "context7" sem resultado); polars 2.0.0 conferido por introspecção: `scan_csv(separator="\x01", quote_char=None, schema={"linha": pl.String}, encoding="utf8-lossy")` lê o TXT em ~1,4 s para 2,6 M linhas; `str.slice`, `str.to_integer(strict=True)`, `str.to_date`; `Decimal(38,s) / int` mantém a escala; `join_asof(..., by=..., check_sortedness=False)` exige os dois lados já ordenados por data (com `by` o polars não confere e avisa); `replace_strict(..., default=None, return_dtype=...)`.
- InstrumentsConsolidated (`arquivos.b3.com.br/api/download/requestname?fileName=InstrumentsConsolidated&date=AAAA-MM-DD` -> token -> `/api/download/?token=`) é latin-1, `;`, primeira linha "Status do Arquivo"; só existe para ~16 meses para trás. Colunas úteis: `SctyCtgyNm`, `ISIN`, `OptnStyle`, `UndrlygTckrSymb1`.
- Diário do ano anterior continua disponível na B3 (D23122025 = 200).
- Opções com ISIN-objeto que nunca negocia à vista existem (units extintas com ISIN "…CDAXX…"): 0–0,23% por ano ficam com `objeto_ticker` nulo.
- ETF ISIN estável: BOVA11/PIBB11/SMAL11 têm no A2010 o mesmo ISIN de 2026.

## Arquivos e Superficies Afetadas
- Novos: `config/feriados.yaml`, `config/regras/etfs_b3.yaml`, `src/mercado/regras/{calendario,lote,opcoes,classes}.py`, `src/mercado/fontes/{__init__,cotahist_layout,cotahist}.py`, `src/mercado/tabelas/{__init__,escrita}.py`, `tests/fixtures/cotahist/*`, `tests/unit/regras/{test_calendario,test_lote,test_regras_opcoes,test_classes}.py`, `tests/unit/fontes/{test_cotahist_layout,test_cotahist}.py`, `tests/unit/tabelas/test_escrita.py`, `tests/integracao/test_cotahist_zip_para_parquet.py`, `tests/rede/test_cotahist_rede.py`, `tasks/PENDENCIAS.md`.
- Alterados: `src/mercado/config.py` (`Config.parquet_dir`), `src/mercado/raw/armazem.py` (`descartar_extracao`, `_destino_extracao`), `tests/unit/raw/test_armazem.py` (+1 teste), `docs/fontes-de-dados.md` (seção "COTAHIST na prática").
- Dados reais (fora do git): `data/raw/cotahist/` (A2010–A2025 + 193 diários de 2026), `data/parquet/{pregoes,precos,opcoes}/`, `data/mercado.duckdb`, `data/logs/` (inclui o script `carga_cotahist_task2.py` usado na carga).

## Erros e Correcoes
- FATCOT 1.000.000 real (AZUL53) recusado -> escala 10 e lotes até 10^8.
- Chave duplicada real (RBVA11 diário; BIOM12F anual 2022) quebrava a escrita -> deduplicação só quando os valores de mercado são idênticos; termo excluído da regra.
- PETRC385 (fixture) tem objeto PETR3: o recorte anual ganhou PETR3 inteira.
- Teste de rede: 12 séries de 08/10/2026 sem objeto (units extintas) -> o teste aceita < 0,5% e exige que esses ISINs não existam à vista.

## Pronto para Proxima Execucao
- Tarefa 3.0: as tabelas ainda NÃO têm `publicado_em`, `liberado_em`, `qualidade`, `fonte`, `carga_id`; chaves `pregoes(data)`, `precos(data, ticker)`, `opcoes(data, ticker)`. Para migrar: acrescentar as colunas em `normalizar_registros`/`carregar_cotahist` (preços e opções liberados no próprio pregão) e adotar `tabelas.escrita` (ou estendê-lo) com os schemas canônicos. Depois disso, rodar de novo o script de carga para regravar `data/parquet` (brutos já estão no armazém; ~80 s).
- Calendário para `BaseEm`/liberação: `Calendario(pregoes_passados, carregar_feriados())`; `proximo_pregao(d)` é estritamente depois de d; antes do primeiro pregão conhecido e em ano sem feriados cadastrados levanta `CalendarioIndisponivel` (inclusive em `CotahistFonte.pendentes`).
- Tarefa 7.0: `dias_uteis_ate_vencimento(d, vencimento, cal)`; classe `etf` vem da lista versionada (ETFs deslistados antes de 2025-06-16 ficam `fundo`, ver PENDENCIAS).
- Tarefa 8.0: checks naturais: `opcoes.objeto_ticker` nulo, anos em `ResumoCotahist.erros`, falhas de download, buracos no calendário (dia útil sem pregão fora do feriados.yaml), cotas do CODBDI 14 classificadas `fundo` com volume alto.
- Tarefa 9.0: `carregar_cotahist` refaz todos os anos; restringir ao(s) ano(s) com brutos novos (`ResumoCotahist.baixados`) e tratar "pregão D ainda não publicado" (o diário do dia dá 404 até ~21h45 e vira falha).

## Follow-up Notes
- `carregar_cotahist` reprocessa 2010–2026 inteiro a cada chamada (~80 s); a atualização incremental deveria refazer só o ano corrente (Tarefa 9.0).
- `pendentes` re-tenta todo dia útil que falhou (ex.: fechamento extraordinário da bolsa) em toda carga; avaliar marcar como "sem pregão confirmado" quando o mensal do mês fechado não tiver a data.
- Atualizar `config/regras/etfs_b3.yaml` periodicamente (novas fotos do InstrumentsConsolidated) — sem isso ETFs novos ficam `fundo`. Script de geração não foi versionado (a geração está descrita no cabeçalho do YAML).
- `ArquivoB3.do_nome` aceita `.TXT` e `.ZIP`; os nomes no ZIP real são `COTAHIST_A2024.TXT` etc. O `_registros` exige exatamente um TXT no ZIP.
- `CotahistFonte.disponiveis` chama `tem_ok` + `obter` por URL (2 conferências); se ficar lento com milhares de diários, expor no armazém uma listagem de oks conferidos.

## Mudanças após a review thermo-nuclear (2026-10-09)
Substituem as linhas acima que dizem o contrário: `disponiveis() -> list[...]`, `normalizar(brutos: list)`, "`disponiveis` chama `tem_ok` + `obter`", "escritor recusa com ValueError", `ler_particao` e as versões escalares das regras.
- Escrita: `tabelas.escrita.escrever_tabelas({tabela: df}, raiz, chaves=, coluna_data=, anos=)` valida tudo (`validar_particoes` -> `ParticaoInvalida(ValueError)`), grava todos os `.tmp` e só então faz os `os.replace`. `escrever_particoes` é o atalho de uma tabela. `ler_particao` foi removido; a Tarefa 3.0 lê por `caminho_particao`/`BaseEm`.
- `carregar_cotahist`: normalização e escrita no mesmo `try`, capturando `(ErroLayout, ZipRecusado, ParticaoInvalida)`. Um ano inválido não toca nenhuma das 3 tabelas e a carga segue para os anos seguintes. O mapa ISIN -> último ticker do lote é acumulado em ordem: partições só no disco (anos sem bruto) e anos com erro são lidos do disco uma vez; anos refeitos entram pelo `precos` em memória. Para a carga incremental da 9.0, o mesmo laço já serve se `por_ano` tiver só os anos com bruto novo (os outros entram como "só no disco").
- Regras: `regras.opcoes.CODBDI_OPCOES` + `expr_eh_opcao_de_acao(tpmerc, codbdi)`; `regras.classes.TPMERC_LOTE/TPMERC_FRACIONARIO/TPMERC_VISTA` + `expr_codbdi_referencia(tpmerc, codbdi, codbdi_lote)`. Não existem mais `classe()`, `estilo()`, `tipo()` nem `preco_por_unidade()`; use as `expr_*` (os Literals `Classe`, `Estilo`, `TipoOpcao` continuam como domínio dos valores).
- Fonte: `fontes.baixar_item(armazem, item)` (alternativas, genérico); Protocol `Fonte[Bruto]` com `disponiveis() -> dict[Bruto, ResultadoDownload]` e `normalizar(Mapping[Bruto, ResultadoDownload], *, contexto opcional)`. `CotahistFonte.disponiveis() -> dict[ArquivoB3, ResultadoDownload]` usa `Armazem.ok_conferido` (uma conferência por URL; resolve o follow-up antigo). Techspec "Interfaces Principais" atualizada.
- `ArquivoB3(ano, mes, dia, tipo)` sem valores padrão e com `__post_init__` validando; construir pelos classmethods.
- Layout: ASCII estrito (209 arquivos reais conferidos, 0 bytes > 0x7F); `PolarsError` na contagem vira `ErroLayout`.
- Tarefa 8.0: o check "cotas CODBDI 14 `fundo` com volume alto" agora está em `8_task.md`.
- Aprendizado: no harness de integração, o relógio falso precisa ser um só entre execuções, senão `downloads(url, baixado_em)` colide quando a mesma URL é tentada de novo.

## Mudanças após a 2ª review thermo-nuclear (2026-10-09)
Substituem as linhas acima que dizem o contrário.
- `escrever_particoes` foi **removido**. Use `escrever_tabelas({tabela: df}, raiz, chaves={tabela: chave}, coluna_data=, anos=)`. Os `os.replace` estão no mesmo `try` que apaga os `.tmp`: uma exceção na troca não deixa temporário, e as partições já trocadas são corrigidas pela carga seguinte.
- `carregar_cotahist`: um laço só sobre `sorted(set(por_ano) | anos_gravados(precos))` até `max(por_ano)`. Depois de cada ano (com ou sem bruto, gravado ou com erro), o mapa ISIN é acumulado pela partição do disco: `_ler_lote_padrao(raiz, ano)`, que devolve None se não houver partição. O último ano não é lido. `_lote_padrao(precos) -> (isin, data, ticker)` é a única definição do recorte do lote padrão. `_ler_precos` não existe mais. Para a 9.0 (incremental), basta `por_ano` ter só os anos com bruto novo.
- `ArquivoB3.do_nome` devolve None também para nomes com data inexistente (M13, D31/02). `disponiveis` registra o caso no log e ignora o bruto.
- **Correção de fato:** "ASCII estrito, 0 bytes > 0x7F nos 209 arquivos" estava ERRADO. Os anuais de 2012 e 2014 têm 0xC7 (latin-1 "Ç" em "JOAÇABA", TPMERC 017). O `grep -P '[\x80-\xff]'` com `LC_ALL=C` não detecta esses bytes, então só a carga real serve de varredura. O leitor (`cotahist_layout.ler_cotahist`) agora trata o arquivo como latin-1: tenta primeiro o caminho rápido (UTF-8 estrito, só ASCII) e, se o arquivo não for ASCII puro, transcodifica de latin-1 para UTF-8 num temporário em `caminho.parent/.utf8-*/` e lê de novo. O tamanho da linha é conferido em `len_chars`. Com a regra estrita da 1ª review, a carga real recusava 2012 e 2014. Agora são 17 anos, `erros {}`, e a saída é idêntica à anterior.
- Follow-up (Tarefa 1.0 / armazém): com `carregar_config(data_dir=Path("data"))` (caminho **relativo**), a extração quebra em `raw/extracao.py` (`destino / p.relative_to(temporario)` -> `ValueError: '/home/.../COTAHIST_A2010.extraindo/COTAHIST_A2010.TXT' is not in the subpath of 'data/extraido/...'`). Com caminho absoluto funciona. Correção sugerida: `resolve()` no `data_dir` em `carregar_config` ou nos dois lados do `relative_to`.

## Mudanças após a 3ª review thermo-nuclear (2026-10-09)
Substituem as linhas acima que dizem o contrário.
- `cotahist_layout.ler_cotahist` não tenta mais o caminho rápido e cai para latin-1 por exceção. Ele decide antes: `_eh_ascii(caminho)` (blocos de 16 MB, `bytes.isascii()`; ~0,18 s no A2024). ASCII -> `_ler` direto; senão, transcodifica de latin-1 para `caminho.parent/.utf8-*/` e `_ler` lê a cópia. `_ForaDoAscii`, `so_ascii` e `nao_ascii` não existem mais; `PolarsError` na contagem é sempre `ErroLayout`.
- `carregar_cotahist`: `if not por_ano: return resumo`; `ultimo = max(por_ano)` não é mais opcional.
- `docs/fontes-de-dados.md`: o item de codificação agora diz latin-1 (A2012/A2014 com 0xC7).
- Teste novo: `test_arquivo_ascii_e_lido_direto_sem_pasta_utf8`.
