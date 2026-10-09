# Verification Report — Task 2

## Pre-Change Signal
- Etapa 0: nenhum conflito detectado entre PRD, TechSpec e ADRs. Dependência `[1]`: Tarefa 1.0 `status: completed` e `[x]` em tasks.md.
  Decisão de implementação (não é conflito): o `Fonte` da techspec (`baixar(item, http) -> Path`, `normalizar(list[Path])`) foi adaptado ao armazém da Tarefa 1.0 — o `Armazem` entra no construtor, `baixar(item) -> ResultadoDownload` (falha de rede nunca levanta) e `normalizar(list[ResultadoDownload])`, porque a extração de ZIP só passa por `Armazem.extrair(resultado)`.
- git diff --stat baseline: vazio (`git status --short` sem saída; árvore limpa no início).
- Test baseline: 119 testes, 119 passando, 0 falhando (`uv run pytest -q` -> `119 passed in 4.78s`).

## Execution Checklist
Subtarefas
1. [x] 2.1 Fixtures de linhas reais (`tests/fixtures/cotahist/COTAHIST_A2024.TXT`, `COTAHIST_D08102026.TXT`, `b3_instrumentos_20261008.csv`, procedência em `LEIAME.md`): ação, FII, ETF, BDR, FATCOT 1000, call americana, call europeia, put, deslistado (SOMA3), cabeçalho e trailer. Só o TOTREG do trailer foi reescrito para o tamanho do recorte.
2. [x] 2.2 Parser do layout com testes campo a campo (`test_campos_de_uma_acao_lidos_campo_a_campo`, `test_campos_de_uma_opcao_lidos_campo_a_campo`, `test_layout_tem_245_posicoes_contiguas` + recusas de trailer/tamanho/tipo/numérico/vazio).
3. [x] 2.3 Classificação CODBDI/ESPECI com teste contra lista conhecida (`test_classe_por_codbdi_especi_e_lista_de_etfs`, `test_lista_de_etfs_versionada_contem_etfs_conhecidos_e_nao_contem_outros_fundos`, `test_classe_confere_com_as_categorias_da_b3_na_fixture_diaria`).
4. [x] 2.4 Opções: estilo (`test_estilo_pelo_nomres`, `test_estilo_confere_com_o_optnstyle_da_b3`), vínculo pelo ISIN (`test_opcao_campo_a_campo`, `test_objeto_resolvido_pelo_mapa_de_anos_anteriores_e_nunca_pelo_futuro`).
5. [x] 2.5 `regras/calendario.py` + `config/feriados.yaml` (`test_vespera_de_feriado`, `test_virada_de_ano`, `test_dias_uteis_ate_o_vencimento_atravessando_feriado`, `test_feriados_2025_conferem_com_o_cotahist_2025`).
6. [x] 2.6 `CotahistFonte` (pendentes/baixar/disponíveis/normalizar) integrada ao armazém (`test_pendentes_respeitam_o_armazem_e_o_mensal_cobre_o_mes`, `test_baixar_usa_o_mensal_quando_o_diario_falha`, `test_disponiveis_so_traz_brutos_ok`).
7. [x] 2.7 Integração ZIP de fixture -> Parquets (`tests/integracao/test_cotahist_zip_para_parquet.py`: 3 testes, inclusive idempotência por hash e bruto corrompido sem regravar o ano).
8. [x] 2.8 Todos os testes rodados (abaixo).

Critérios de Sucesso
9. [x] Parser lê 100% das linhas e o total confere com o trailer (`test_le_100_por_cento_das_linhas_e_confere_com_o_trailer_do_anual`, `test_trailer_do_diario_conta_so_as_cotacoes`; nos arquivos reais A2010/A2024/A2025/M09-2026/D02-01/D07-10/D08-10 também).
10. [x] Preço com FATCOT 1000 por unidade (`test_preco_de_ativo_com_fatcot_1000_por_unidade`: FNAM11 médio R$ 0,00033).
11. [x] Toda opção tem tipo, strike, vencimento, estilo e ticker do objeto (`test_toda_opcao_tem_tipo_strike_vencimento_estilo_e_objeto`). Nos dados reais 2010–2026, 0 sem estilo e 0,00–0,23% sem objeto por ano (só ISINs-objeto que não negociam à vista, ex. units extintas "…CDAXX…"), que ficam nulos para o check da Tarefa 8.0.
12. [x] Deslistado presente nas datas em que negociava (`test_ativo_deslistado_presente_nas_datas_em_que_negociava`: SOMA3, 147 pregões até 31/07/2024).
13. [x] Contagem de pregões por ano da fixture (`test_pregoes_por_ano_da_fixture`, `test_pregoes_por_ano_da_fixture_real`: 251 em 2024). Real: 2010–2025 entre 245 e 251; 2026 = 193 até 08/10.

Testes da Tarefa
14. [x] Unidade: parser campo a campo, FATCOT (`test_lote.py`), classificação (`test_classes.py`), estilo e dias úteis (`test_regras_opcoes.py`), vínculo do objeto, calendário (`test_calendario.py`), escritor (`test_escrita.py`).
15. [x] Integração: ZIP de fixture -> Parquets com contagem de linhas e tipos de colunas (`test_zip_de_fixture_ate_os_parquets`).

`<requirements>`
16. [x] Fonte `cotahist`: anual até o ano anterior, diário no ano corrente (dias do calendário projetado, sem download em feriado), mensal como alternativa de diário com falha em mês fechado (`test_esperados_anuais_dos_anos_fechados_e_diarios_dos_pregoes_do_ano`, `test_baixar_usa_o_mensal_quando_o_diario_falha`). Precedência anual > mensal > diário (`test_precedencia_anual_mensal_diario`).
17. [x] Parser próprio dos registros 00/01/99 com validação do trailer. Os arquivos reais usam duas convenções de TOTREG (com e sem cabeçalho/trailer); as duas são aceitas e qualquer outro total é recusado.
18. [x] Preços por unidade (÷ FATCOT) e valores com as 2 casas do layout: os centavos crus ficam no registro do parser; preço por unidade em `Decimal(20, 10)` exato porque o dado real tem FATCOT 1.000.000 (AZUL53, 2026); volume em `Decimal(18, 2)`.
19. [x] `precos` com classe por CODBDI/ESPECI, confirmada no layout e numa lista conhecida: o CODBDI 14 mistura ETFs e outros fundos, então ETF = ISIN na lista `config/regras/etfs_b3.yaml` (193 ETFs, InstrumentsConsolidated 2025-06-16 a 2026-10-08; ISIN estável desde 2010). Evidência: junção COTAHIST × InstrumentsConsolidated e `test_classe_confere_com_as_categorias_da_b3_na_fixture_diaria`. Limitação registrada em PENDENCIAS.
20. [x] `opcoes`: 070 call / 080 put (CODBDI 78/82; opções de índice 74/75 fora), strike = PREEXE, vencimento = DATVEN, estilo pelo NOMRES (regra refinada para raízes de 5 letras e raízes terminadas em E; 15.207/15.207 conferem com o OptnStyle da B3), objeto pelo CODISI resolvido ponto-no-tempo para o ticker à vista.
21. [x] `regras/calendario.py`: passado = datas do COTAHIST; futuro = dias úteis − `config/feriados.yaml` (2025 confirmado, 2026 parcial, 2027 previsto); `dias_uteis(inicio, fim)`.
22. [x] `regras/lote.py` e `regras/opcoes.py` centralizam FATCOT, tipo, estilo e dias úteis até o vencimento (mais `regras/classes.py` para a classe).
23. [x] Escritor simples de Parquet particionado por ano (`tabelas/escrita.py`), determinístico (`test_mesma_entrada_gera_arquivo_identico`) e idempotente.

Etapa 4b (integridade e segurança)
- [x] Leitura por D via `BaseEm`: n/a nesta task (BaseEm vem na 3.0); nenhuma API de leitura por D foi criada. O vínculo opção -> objeto e a classe do fracionário usam só pregões <= D (`join_asof` backward), testado.
- [x] Nenhum dado futuro em Snapshot/Vault/workspace: n/a (sem agentes).
- [x] Teste/Paper trading fora do revisor: n/a.
- [x] Arquivos baixados não confiáveis: ZIP só via `Armazem.extrair` (limites da Tarefa 1.0); layout, tamanho de linha, tipos de registro, campos numéricos/datas, período do arquivo, FATCOT e registros repetidos validados; nada executado; extraídos descartados após a leitura.
- [x] Agentes: n/a.
- [x] Sem credenciais em código, config ou logs.
- [x] Sem corretora/ordens.
- [x] Regras de mercado só em `mercado.regras` + `config/regras/etfs_b3.yaml` (feriados em `config/feriados.yaml`, caminho pedido pela task).
- [x] Dinheiro em `Decimal`; resultados determinísticos (nenhum relógio do sistema nos Parquets; `ResumoCotahist` sem timestamps).

## Verification

Etapa 5b (rodadas anteriores): a carga real 2025–2026 e depois 2010–2026 (via armazém em diretório de dados real) revelou três casos que as fixtures não tinham: FATCOT 1.000.000 (AZUL53) -> escala do preço passou de 6 para 10 casas; RBVA11 repetido no diário de 05/06/2026 só com ESPECI/DISMES diferentes; BIOM12F repetido no anual de 2022 com dois ISINs e os mesmos valores. Correção mínima: `_sem_registros_repetidos` (só nos mercados usados; o termo 030 repete códigos legitimamente) mantém uma linha quando os valores de mercado são idênticos e recusa quando divergem, com testes. Também: classe do fracionário e objeto da opção passaram a usar só o lote já negociado até D. Re-verificação do zero abaixo.

VERIFICATION REPORT
-------------------
Claim: Tarefa 2.0 implementada; suíte offline completa passa sem regressão; teste de rede do COTAHIST passa; lint, formatação, tipos e lock limpos.
Command: `uv run pytest -q` ; `uv run pytest -q -m rede tests/rede/test_cotahist_rede.py` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy` ; `uv lock --check`
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 0
Output summary: `237 passed, 1 deselected in 34.06s` (119 da baseline + 118 novos; o deselected é o teste `rede`); `1 passed in 2.50s`; "All checks passed!"; "34 files already formatted"; "Success: no issues found in 18 source files"; "Resolved 69 packages". Testes da task isolados: `117 passed`. Carga real 2010–2026: 17 anos gravados, 4.160 pregões, 4.488.673 linhas em `precos`, 14.677.702 em `opcoes`, `erros {}`.
Verdict: PASS

## Re-verificação após a review thermo-nuclear (2026-10-09)

Correções aplicadas (todas as 10 da review; nenhuma contradiz PRD/techspec/ADRs):
1. [major] Gravação do ano agora é por ano inteiro: `tabelas/escrita.py` ganhou `validar_particoes` (levanta `ParticaoInvalida(ValueError)`) e `escrever_tabelas` (valida as 3 tabelas -> grava todos os `.tmp` -> só então os `os.replace`; erro ao gravar um `.tmp` apaga os temporários). `carregar_cotahist` põe normalização + escrita no mesmo `try` e captura `(ErroLayout, ZipRecusado, ParticaoInvalida)`: o ano vai para `resumo.erros` e a carga segue para o ano seguinte. Não captura `ValueError` genérico, de propósito, para não esconder bugs. A janela restante, entre um `os.replace` e o seguinte, está documentada no módulo.
2. [major] Regras movidas para `mercado.regras`: `CODBDI_OPCOES` + `expr_eh_opcao_de_acao` em `regras/opcoes.py`; `TPMERC_LOTE/FRACIONARIO/VISTA` + `expr_codbdi_referencia` em `regras/classes.py`. A fonte ficou só com o `join_asof`.
3. `disponiveis() -> dict[ArquivoB3, ResultadoDownload]`, e `normalizar` recebe esse mapa. `do_nome` passou a ser chamado só em `disponiveis`. `Armazem.ok_conferido(fonte, url, nome=None) -> ResultadoDownload | None`, com `tem_ok` derivado dele.
4. `ArquivoB3.__post_init__` valida o invariante (A: mes=dia=0; M: dia=0, mes 1..12; D: data válida; ano com 4 dígitos). Os campos não têm mais valor padrão.
5. `fontes.baixar_item(armazem, item)` genérico. O Protocol `Fonte[Bruto]` ganhou `disponiveis` e `normalizar(Mapping[Bruto, ResultadoDownload])`, com contexto opcional keyword-only. A conformidade é verificada pelo mypy (`_conforme: type[Fonte[ArquivoB3]]`; uma mutação de teste foi recusada). A seção "Interfaces Principais" da techspec foi atualizada.
6. Versões escalares `classe/estilo/tipo/preco_por_unidade` removidas. Os testes avaliam as `expr_*` e conferem os Literals (`Classe`, `Estilo`, `TipoOpcao`).
7. O mapa ISIN -> último ticker é montado uma vez e acumulado em ordem, e cada partição de `precos` é lida no máximo uma vez. Na carga real 2010–2026, o mapa novo é idêntico ao antigo nos 17 anos (comparação só de leitura).
8. Leitor do layout em ASCII estrito: `encoding="utf8"` mais a contagem `len_bytes != len_chars`, e cabeçalho/trailer em `ascii`. A primeira `collect()` está protegida (`PolarsError` vira `ErroLayout`). Os 209 arquivos reais foram varridos: 0 bytes acima de 0x7F. O tempo de leitura do A2024 real continua em 1,41 s.
9. `ler_particao` removido (sem uso em produção).
10. ETF/viés de sobrevivência: a pendência foi mantida e o check "cotas CODBDI 14 classificadas `fundo` com volume alto" foi acrescentado em `8_task.md`.

Testes novos: `test_varias_tabelas_validam_todas_antes_de_gravar_qualquer_uma`, `test_erro_ao_gravar_um_temporario_nao_troca_nenhuma_particao`, `test_chave_duplicada_em_opcoes_nao_regrava_nenhuma_tabela_do_ano` (hashes de todos os Parquets iguais, nenhum `.tmp` sobrando), `test_ano_com_erro_nao_interrompe_os_seguintes_e_o_objeto_vem_dos_anos_ja_gravados` (2025 com erro, 2026 gravado, objeto resolvido pelo 2024 do disco; uma mutação no código sem a leitura do disco faz o teste falhar), `test_arquivo_b3_recusa_combinacoes_sem_arquivo_na_b3` (8 casos), `test_byte_fora_do_ascii_*` (3), `test_ok_conferido_devolve_o_mesmo_resultado_de_obter_sem_baixar`, `test_codbdi_de_referencia_do_fracionario_e_o_do_lote_quando_houver`, `test_so_opcoes_sobre_acoes_e_etfs_entram` e `test_tipo_por_mercado_e_nulo_fora_das_opcoes`. Também foi corrigido o harness da integração: um só relógio falso entre execuções, para `baixado_em` não colidir quando a mesma URL é tentada de novo.

VERIFICATION REPORT
-------------------
Claim: Todas as correções da review da Tarefa 2.0 aplicadas. A suíte offline completa passa sem regressão, o teste de rede do COTAHIST passa, e lint, formatação, tipos e lock estão limpos.
Command: `uv run pytest -q` ; `uv run pytest -q -m rede tests/rede/test_cotahist_rede.py` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy` ; `uv lock --check`
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 0
Output summary: `254 passed, 1 deselected in 53.37s` (237 antes + 17 novos; os escalares removidos foram reescritos sobre as `expr_*`; o deselected é o teste `rede`); `1 passed in 1.40s`; "All checks passed!"; "34 files already formatted"; "Success: no issues found in 18 source files"; "Resolved 69 packages". Os Parquets reais em `data/` não foram regravados: a saída não muda, e a equivalência do mapa ISIN foi conferida nos 17 anos.
Verdict: PASS

## Re-verificação após a 2ª review thermo-nuclear (2026-10-09)

Correções aplicadas (as 5 da review; nenhuma contradiz PRD/techspec/ADRs):
- m1 + m5: `carregar_cotahist` percorre `sorted(set(por_ano) | anos_gravados)` até `max(por_ano)`. Processa o ano se ele tem bruto (`try/except/else`) e depois acumula o mapa ISIN pela partição do disco (`_ler_lote_padrao(raiz, ano)`, que devolve None sem partição). O último ano não é lido, porque ninguém depois dele usa o mapa. Saíram `so_no_disco`, `gravados`, o ramo de erro que relia o disco e o caminho em memória. Um único helper, `_lote_padrao(precos) -> (isin, data, ticker)`, é usado por `_mapa_isin` e `_ler_lote_padrao`, e `_acumular_mapa_isin` recebe os dados já nesse formato (`_ler_precos` foi removido).
- m2: `ArquivoB3.do_nome` devolve None quando o nome casa com o padrão mas a data não existe (`COTAHIST_M132026.ZIP`, `COTAHIST_D31022026.ZIP`). Testes novos: os dois nomes em `test_nomes_e_urls_dos_arquivos_b3` e `test_disponiveis_ignora_e_registra_bruto_ok_com_data_inexistente` (o log é registrado e o bruto ignorado).
- m3: em `escrever_tabelas`, os `os.replace` agora estão dentro do mesmo `try/except BaseException`, que apaga os `.tmp` restantes. Os já trocados não existem mais, então sobram só os não trocados. O docstring do módulo cobre a exceção e a interrupção. Teste novo: `test_erro_ao_trocar_uma_particao_nao_deixa_temporario`, em que o 2º `os.replace` falha, não sobra nenhum `.tmp` e só a 1ª partição mudou.
- m4: `escrever_particoes` removido. `tests/unit/tabelas/test_escrita.py` foi reescrito sobre `escrever_tabelas({tabela: df}, ...)`.

Regressão encontrada na verificação e corrigida (vinha da 1ª review, item 8 "ASCII estrito"): a carga real recusou os anuais de 2012 e 2014 (`invalid utf-8 sequence`). Eles têm o byte 0xC7 (latin-1 "Ç", "JOAÇABA", JOAG6L, TPMERC 017) no NOMRES. **A afirmação anterior de que havia "0 bytes > 0x7F nos 209 arquivos" estava errada**: a varredura com `grep -P` sob `LC_ALL=C` não detecta esses bytes. Só a carga real é uma varredura confiável, e só 2012 e 2014 têm bytes fora do ASCII. A recusa contradiz o PRD (carregar todo o histórico), então o leitor passou a tratar o arquivo como latin-1 (ISO-8859-1, um byte por posição). O caminho rápido continua igual (UTF-8 estrito, válido só para ASCII puro). Se o arquivo não for ASCII puro, ele é transcodificado de latin-1 para UTF-8 num diretório temporário ao lado do arquivo e lido de novo. O tamanho da linha passou a ser conferido em caracteres, e o cabeçalho e o trailer são decodificados como latin-1. Os testes `test_byte_fora_do_ascii_*` foram trocados por `test_byte_latin1_no_corpo_e_lido_na_posicao_certa` (o Ç fica na posição do NOMRES, o resto não muda e o temporário é apagado), `test_utf8_multibyte_e_lido_como_latin1_e_desloca_a_linha` e `test_byte_latin1_no_cabecalho_e_lido_como_texto`.

VERIFICATION REPORT
-------------------
Claim: As 5 correções da 2ª review da Tarefa 2.0 foram aplicadas e a regressão latin-1 foi corrigida. A suíte offline completa passa, o teste de rede passa, e lint, formatação, tipos e lock estão limpos. A carga real 2010–2026 grava os 17 anos sem erro e com saída byte a byte idêntica à anterior.
Command: `uv run pytest -q` ; `uv run pytest -q -m rede tests/rede/test_cotahist_rede.py` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy` ; `uv lock --check` ; `uv run python data/logs/carga_cotahist_task2.py /home/didimo/mercado/data 2010-01-01 2026-10-08` + `sha256sum` de todos os Parquets antes e depois
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 0 ; 0
Output summary: `256 passed, 1 deselected in 54.40s`; `1 passed in 2.11s`; "All checks passed!"; "34 files already formatted"; "Success: no issues found in 18 source files"; "Resolved 69 packages". Carga real: `anos [2010..2026]` (17), `linhas {'pregoes': 4160, 'precos': 4488673, 'opcoes': 14677702}`, `erros {}`, 75 s. Os 51 Parquets têm sha256 idêntico ao de antes das mudanças, inclusive 2012 e 2014 (o registro com Ç é TPMERC 017 e não entra em `precos`/`opcoes`). Nenhum `.tmp` ou `.utf8-*` sobrou em `data/`.
Verdict: PASS

## Re-verificação após a 3ª review thermo-nuclear (2026-10-09)

Correções aplicadas (as 3 da review; nenhuma contradiz PRD/techspec/ADRs):
- major (`cotahist_layout.py`): a codificação é decidida antes da leitura. `_eh_ascii(caminho)` lê o arquivo em blocos de 16 MB e testa `bytes.isascii()`. Se for ASCII, `_ler` é chamado direto no arquivo; senão, o arquivo é transcodificado de latin-1 no `TemporaryDirectory(.utf8-*)` e `_ler` lê a cópia. Saíram `_ForaDoAscii`, o parâmetro `so_ascii`, a coluna `nao_ascii` e o ramo `if so_ascii and nao_ascii`; o `except PolarsError` da contagem tem um só desfecho (`ErroLayout`). Cada arquivo passa pelo polars uma vez. Docstring do módulo atualizado. Os 3 testes de codificação continuam iguais; teste novo `test_arquivo_ascii_e_lido_direto_sem_pasta_utf8` (espiona `tempfile.TemporaryDirectory`: nenhuma pasta é criada e os registros batem com a leitura do fixture).
- minor (`docs/fontes-de-dados.md`): o item [V] sobre codificação foi reescrito ("latin-1, quase todos ASCII puro; A2012 e A2014 trazem 0xC7 ("JOAÇABA") no NOMRES; o parser lê como latin-1, um byte por posição").
- minor (`cotahist.py`): `carregar_cotahist` retorna cedo com `if not por_ano: return resumo`, usa `ultimo = max(por_ano)` e só `if ano > ultimo: break` no laço.

VERIFICATION REPORT
-------------------
Claim: As 3 correções da 3ª review da Tarefa 2.0 foram aplicadas. A suíte offline completa passa, o teste de rede passa, lint, formatação, tipos e lock estão limpos, e os anuais reais de 2012 (latin-1) e 2024 (ASCII) são lidos pelo novo caminho.
Command: `uv run pytest -q` ; `uv run pytest -q -m rede tests/rede/test_cotahist_rede.py` ; `uv run ruff check src tests` ; `uv run ruff format --check src tests` ; `uv run mypy` ; `uv lock --check` ; leitura com `ler_cotahist` de A2012 e A2024 extraídos de `data/raw/cotahist/` num diretório de rascunho
Exit code: 0 ; 0 ; 0 ; 0 ; 0 ; 0 ; 0
Output summary: `257 passed, 1 deselected in 53.15s` (256 + 1 novo); `1 passed in 1.57s`; "All checks passed!"; "34 files already formatted"; "Success: no issues found in 18 source files"; "Resolved 69 packages". Real: A2012 `_eh_ascii=False`, 330.633 registros, `com_cabecalho_e_trailer`, 0,39 s; A2024 `_eh_ascii=True` (0,18 s para a varredura), 2.635.561 registros, 1,58 s; nenhum `.utf8-*` sobrou. Os Parquets em `data/` não foram regravados (a saída do leitor não muda).
Verdict: PASS
