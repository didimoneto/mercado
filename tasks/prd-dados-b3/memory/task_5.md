# Memoria da Tarefa: task_5.md

## Snapshot do Objetivo
Séries macro com a data em que cada valor ficou público: SGS (CDI, Selic, meta Selic, PTAX, IPCA), Focus,
SIDRA (PIB, desemprego) com o calendário do IBGE, Tesouro Direto e ETTJ da ANBIMA; `BaseEm(D).macro([...])`.

## Decisoes Importantes
- **python-bcb x armazém**: as funções públicas do python-bcb (`sgs.get`, OData `collect`) baixam pelo cliente httpx global da biblioteca, fora do `Armazem` (sem RF-29, limite de taxa, servidor falso). O HTTP é do armazém; do python-bcb vêm `bcb.sgs._get_url_and_payload` (URL do SGS; `test_url_sgs_vem_do_python_bcb` quebra se mudar) e `bcb.Expectativas.BASE_URL`. O construtor OData exige baixar `$metadata`, então o `$filter` do Focus é escrito à mão. Override mypy `bcb.*` no pyproject.
- **Olinda recusa `+` como espaço** (HTTP 400): `url_focus` usa `urlencode(..., quote_via=quote)` (`%20`). O `httpx.URL(params=)` usaria `+`.
- **Janelas anuais com releitura** (`fontes/copias.py`): ano fechado = anterior ao ano de `ate − 60 dias` (uma cópia sem data, imutável: `<chave>/<ano>.json`); janela aberta (até 2 anos) datada por carga (`<chave>/<ini>-<fim>_AAAA-MM-DD.json`). De cada (chave, ano) vale a fechada; senão a aberta mais nova válida. Bruto = `AnoDaConsulta(chave, ano)` (a mesma cópia aberta vale para 2 anos; a cópia volta por `AnoDaConsulta.copia(bruto)`). Escolha única `copias_que_valem` (genérica, indexada pela consulta; usada por SGS/Focus, IBGE, Tesouro e ANBIMA).
- **Meta Selic**: `hoje` = dia da cópia aberta (do nome do bruto), ou 31/12 do ano fechado (só baixado depois do fim do ano). Nunca `date.today()`.
- **IPCA** (SGS 433) usa o calendário do IBGE: `BcbSgsFonte(..., divulgacoes=ibge.divulgacoes)` (`Callable[[], DivulgacoesIbge]` obrigatório no construtor, só chamado com IPCA nos brutos). Sem calendário -> `CalendarioIbgeAusente` e `macro` não é regravada.
- **Regras IBGE em `regras/liberacao.py`**: `ProdutoIbge` (IPCA, PIB, PNAD_MENSAL, PNAD_TRIMESTRAL), `divulgacao_aproximada_ibge` (IPCA 15º pregão do mês seguinte via `proximo_pregao` repetido; PIB +70 d; PNAD mensal +45 d; **PNAD trimestral +70 d**, porque o calendário mostra até 69 d), `liberado_ibge(div, aproximada=, cal=)` (oficial: 9h -> pregão da divulgação; aproximada: pregão seguinte).
- **Calendário IBGE**: só a data de `data_divulgacao` (horas inconsistentes); `tipo_id == 1`; chave (produto, fim do período): mensais usam início (fim = 0), trimestrais o fim; remarcação fica com a data mais tardia; item sem mês é ignorado.
- **Qualidade**: SIDRA com data oficial = `revisado` (valores atuais); sem data oficial = `aproximado` (prevalece); IPCA com data oficial = `original`.
- **`data_ref`** = dia (diárias) ou 1º dia do período (mês; trimestre; trimestre móvel começa 2 meses antes do `D3C`). Fontes filtram `data_ref >= desde`.
- **Tabelas novas**: `macro` (serie, data_ref), `focus` (indicador, data_coleta, data_referencia; só `baseCalculo` 0, o 1 repetiria a chave), `curva` (Tesouro: data, titulo, vencimento; taxas/PUs compra/venda/base), `ettj` (data, curva, vertice_du) e `ettj_svensson` (data, curva; Float64). Desvio da techspec documentado (ETTJ fora de `curva`).
- **Carga combinada** `fontes/macro.py`: `FontesMacro.criar(armazem, cal, desde=)` + `carregar_macro(fontes, raiz, ate) -> ResumoMacro`. Normaliza tudo antes de gravar; tabela de fonte que falhou (`ErroFormatoMacro`, `CalendarioIndisponivel`, `CalendarioIbgeAusente`, `OSError`) não é regravada (`PassoMacro.tabelas` de `FontesMacro.passos()`, registro único), senão `macro` perderia o SIDRA ao falhar o IBGE. Grava ano a ano.
- **ANBIMA**: mesma URL para todo Dt_Ref -> data no nome (`ettj/AAAA-MM-DD.csv`); `ItemDownload.formulario` (novo) faz POST de formulário em `baixar_item`. Corpo vazio num pregão da janela = falha de download (`ItemDownload(aceita_vazio=False)`); o dia continua pendente até sair da janela. `pendentes` só pregões em [ate − 21 d, ate − 1 d]. Arquivo fora do formato fica fora de `disponiveis` e o pregão é pedido de novo numa cópia datada (review 2).
- Números sem arredondar (`fontes/formato_macro.py`): polars arredonda em silêncio ao converter texto/Decimal para `pl.Decimal`; `decimal_exato`/`serie_decimal_virgula` recusam casas a mais.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); python-bcb 0.4.0 e polars 2.0.0 conferidos por introspecção/experimento.
- `armazem_falso`: `Servidor.formularios[(url, corpo)]` responde POST. Duas cargas no mesmo teste precisam de horários diferentes no relógio falso (PK do manifesto = url + instante; a ANBIMA repete a URL).
- `Calendario` sem feriados do ano levanta ao projetar: com o COTAHIST de 2024 da fixture, 31/12/2024 não é projetável (o `feriados.yaml` começa em 2025).

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/fontes/{bcb,ibge,tesouro,anbima_ettj,macro,copias,formato_macro}.py`, `tests/fixtures/macro/*` (+ LEIAME), `tests/fakes/macro_fixtures.py`, `tests/unit/fontes/test_{bcb,ibge,tesouro,anbima_ettj,copias,formato_macro}.py`, `tests/integracao/test_macro_pit.py`, `tests/rede/test_macro_rede.py`, `data/logs/carga_macro_task5.py` (fora do git).
- Alterados: `regras/liberacao.py`, `tabelas/{schemas,registro}.py`, `pit/base_em.py` (`macro`), `fontes/__init__.py` (`ItemDownload.formulario`), `pyproject.toml` (mypy `bcb`), `tests/fakes/armazem_falso.py` (POST), testes de registro/liberação/base_em, `docs/fontes-de-dados.md`, `techspec.md`.

## Erros e Correcoes
- Olinda HTTP 400 com `+` (só apareceu no `-m rede`): trocado por `%20`.
- 15º pregão por `pregoes_entre(mês inteiro)` exigia projetar o fim do mês; trocado por `proximo_pregao` 15 vezes.

## Pronto para Proxima Execucao
- 7.0 (gregas): taxa livre de risco = `BaseEm(D).macro(["cdi"])` (CDI diário em % ao dia, liberado no pregão seguinte ao `data_ref`; em D o último CDI visível é o de D−1).
- 9.0: `carregar_macro` já é o pipeline das 5 fontes (`FontesMacro.passos()` = rótulo, fonte, tabelas) (o "por fonte" genérico precisa agrupar tabelas compartilhadas como aqui). Precisa de `calendario_da_base`.
- `data/` real ainda **sem** as tabelas macro (carga validada só em cópia; comando em PENDENCIAS).

## Follow-up Notes
- Custo de disco das cópias datadas: Tesouro (~14 MB) + IBGE (~3,4 MB) + Focus aberto (~1 MB) por carga ≈ 19 MB/dia (~4,7 GB/ano). Para a 9.0: não regravar cópia datada idêntica à anterior (sha256 igual) ou compactar.
- Vintages do IBGE: hoje vale só a cópia mais recente (tudo `revisado`); com as cópias diárias acumuladas, dá para usar a primeira cópia que contém cada período e marcar `original` os divulgados depois do início da coleta.
- `ettj` só tem as ~3 semanas disponíveis na primeira carga; o histórico depende de rodar todo dia (PRD 6).
- Cópia de **ano fechado** (SGS ou Focus) registrada `ok` mas ilegível não tem alternativa (a janela aberta não cobre aquele ano): `copias_que_valem` a devolve como reserva, a normalização levanta, `bcb_sgs`/`bcb_focus` falham e `macro`/`focus` deixam de ser regravadas até alguém apagar `data/raw/bcb/<chave>/<ano>.json` (aí `pendentes` pede de novo). (O corpo vazio da ANBIMA foi resolvido na review: agora é falha e o dia é pedido de novo.) Ideias de check para a 8.0: cópia `ok` que não passa no parse; pregão recente sem linhas em `ettj`.
- (resolvido na review) `linhas_macro` saiu: as colunas comuns vêm de `tabelas.schemas.quadro`; o bcb depende do ibge só por `DivulgacoesIbge`.
- (resolvido na review) Corpo vazio da ANBIMA não fica mais `ok`: `ItemDownload(aceita_vazio=False)` vira falha e o dia continua pendente na janela.

## Review thermo-nuclear (pós-implementação) — o que mudou
- `fontes/copias.py`: `copias_que_valem(armazem, fonte, *, do_caminho, consultas, preferencia, valida, reserva=True) -> dict[consulta, (cópia, bruto)]` é a escolha única de cópia das 4 fontes macro. `Conferidor` virou `_Conferidor`, privado. BCB: `anos_que_valem` + `AnoDaConsulta(chave, ano)` (substitui `AnoDaCopia`), e a cópia volta pelo nome do bruto (`AnoDaConsulta.copia(bruto)`). IBGE: brutos `dict[pedido, bruto]` (`Fonte[str]`). Tesouro: `{NOME: bruto}` (`Fonte[str]`). ANBIMA: `{DiaEttj: bruto}`, `reserva=False`. Saíram `_recusar_repetidos`, o `Counter` do IBGE e o `len>1` do Tesouro: com o índice pela consulta, cópia repetida é impossível (e a escrita recusa chave duplicada).
- `fontes/macro.py`: `PassoMacro(rotulo, fonte, tabelas)` + `FontesMacro.passos()` são o registro único. `PassoMacro.normalizar()` recusa tabela não declarada. Saíram `TABELAS_POR_FONTE`, `por_rotulo` e `_Baixavel`.
- `BcbSgsFonte(..., divulgacoes: Callable[[], DivulgacoesIbge])` é obrigatório e só é chamado com IPCA nos brutos. `IbgeFonte.divulgacoes()` não recebe argumento e lê a cópia do calendário que vale no armazém. Sem calendário, `CalendarioIbgeAusente` (em `_ERROS_DE_FONTE`): `ibge` e `bcb_sgs` vão para `erros` e `macro` não é regravada (antes rebaixava tudo para `aproximado` em silêncio).
- `tabelas.schemas`: `quadro(schema, linhas, *, fonte, carga_id)`, que aceita tuplas ou DataFrame já tipado sem converter (`SchemaInvalido` se o tipo diverge). Também `CASAS_VALOR_MACRO`, `CASAS_TAXA` e `SERIES_MACRO`. `SerieSgs`/`SerieSidra` recusam nome fora de `SERIES_MACRO`, e `BaseEm.macro` levanta `ValueError` para nome desconhecido. O anti-lookahead sorteia `macro.serie` em `SERIES_MACRO[:4]` (`VOCABULARIO_DA_COLUNA`).
- `regras/liberacao.fim_do_mes` (saiu de `ibge.py`); `divulgacao_aproximada_ibge` usa a mesma função.
- `raw/http.Http.baixar(aceita_vazio=False)`: 2xx sem corpo vira `ErroHttp` permanente, sem repetir e sem deixar arquivo. `ItemDownload.aceita_vazio` chega até ele por `baixar_item` -> `Armazem.obter(**kwargs_http)`. `ler_ettj` trata corpo vazio como `ErroFormatoMacro`. O servidor falso aceita corpo `Callable` também em `formularios`.
- `formato_macro.cientifico_virgula` recusa NaN, sNaN, ±inf e overflow.
- Suíte: 1140 passed (offline); 5 passed com `-m rede` (macro).
- Fora do escopo, mas parecido: `b3_indices.disponiveis` (Tarefa 4.0) tem a própria escolha de cópia; dá para migrar para `copias_que_valem` se a review da 4.0 pedir.

## Review thermo-nuclear (rodada 2) — o que mudou
- ANBIMA: `pendentes` = pregões da janela sem arquivo **válido** (`disponiveis()`), não sem `ok`. Com um `ok` inválido (HTML, truncado), pede `datado=True` (`ettj/AAAA-MM-DD_<download>.csv`) e o ruim fica no disco. A cópia de hoje já pedida espera a próxima carga. Cópia = `CopiaEttj(dia: DiaEttj, baixado_em)` (a mais nova primeiro). Consulta/chave = `DiaEttj`.
- `ler_sgs`: `not {"data","valor"} <= set(linha)` (antes `<`, que deixava `{"erro":..}` virar KeyError e abortar a carga macro).
- `copias.Lidos[V]`: conteúdo interpretado por (caminho, sha256), sem guardar erro. `copias_que_valem(valida=)` recebe `(bruto, copia)`. Cada fonte macro tem `self._lidos` + `_ler`, usado na validação e em `normalizar` (Tesouro 1 parse/carga; calendário IBGE 1 parse, dividido por SIDRA e `divulgacoes()`). IBGE usa dois `Lidos` tipados (`_calendarios`, `_sidras`).
- `AnoDaConsulta(chave, ano, copia)` com `copia` `compare=False`. `anos_que_valem` monta a chave com a cópia vencedora. Saiu `.copia(bruto)`.
- `copias.pendentes_anuais(armazem, fonte, chaves, desde, ate, url(chave, janela))`, usado pelo SGS e pelo Focus.
- `DivulgacoesIbge` = dataclass frozen `(datas: Mapping)` + `liberacao()`. Saíram o `Mapping` e `data()`: use `.datas.get((produto, fim))`. `produto_id` não-int é ignorado.
- `ResumoMacro`: `erros_de_fonte`, `tabelas_nao_regravadas`, `anos_com_erro[tabela][ano]` e a propriedade `ok`. O campo `erros` saiu (a 8.0/9.0 lê os campos tipados).
- `tabelas.schemas.COLUNAS_DE_ORIGEM` é a fonte única de `fonte`/`carga_id` (em `COLUNAS_COMUNS` e `quadro`).
- Follow-up atualizado: um arquivo ANBIMA `ok` mas ilegível não perde mais o dia (enquanto estiver na janela). A cópia de ano fechado do BCB ilegível continua sem alternativa (nota acima).
- Suíte: 1156 passed (offline); 5 passed com `-m rede` (macro).

## Review thermo-nuclear (rodada 3) — o que mudou
- BCB (SGS e Focus): ano fechado com a cópia única `ok` mas ilegível não trava mais a fonte. `copias.pendentes_anuais(..., url, valida)` calcula as cópias válidas (`anos_que_valem(..., reserva=False)`) e, se o ano fechado tem `ok` mas nenhuma cópia **definitiva** válida, pede `Janela(ano, ano, aberta=True)` datada (`<chave>/<ano>-<ano>_AAAA-MM-DD.json`, mesma URL), uma por carga diária. `Copia.definitiva(ano)`: cópia do ano fechado, ou datada baixada depois de o ano fechar (`(dia − 60 dias).year > ano`); ela vale no lugar da ruim (que fica no disco). Ano fechado sem nenhum `ok` continua pedindo a cópia única (não basta uma aberta antiga válida). `anos_que_valem` ganhou `reserva=`. O follow-up "cópia de ano fechado ilegível sem alternativa" está resolvido.
- `copias.Lidos.ler` recusa bruto sem sha256 (`ValueError`); a chave é `tuple[Path, str]`.
- IBGE: saiu `IbgeFonte._ler` (união inútil); o `valida` de `_copias` é um despachante local para `_calendario`/`_sidra`.
- PENDENCIAS: item de correção apontando que `ResumoMacro.erros` virou `erros_de_fonte`/`tabelas_nao_regravadas`.
- Testes novos em `tests/unit/fontes/test_copias.py`: ano fechado ilegível -> datada -> resolvido; `Copia.definitiva`; `Lidos` sem sha256.
