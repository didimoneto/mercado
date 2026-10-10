# Verification Report — Task 5

## Etapa 0 — Conflitos PRD/TechSpec
Nenhum conflito detectado (PRD, techspec, ADRs 0006 — IBGE com data de divulgação original e marca "revisado" — e
0007 — `BaseEm` como porta única —, e os termos de `CONTEXT.md`: Pregão, Data de publicação). Duas ambiguidades já resolvidas pela techspec e por `regras/liberacao.py` (Tarefa 3.0):
o PRD diz "Focus: data de coleta" e a techspec libera no 1º pregão da semana seguinte à coleta (8h30); o RF-17
diz "meta Selic indexada pela data da decisão do Copom" e a techspec usa a data de vigência, descartando datas
futuras. Dependência (Tarefa 3.0) está `completed`.

Desvios deliberados da techspec (atualizada nesta tarefa):
- ETTJ da ANBIMA em tabelas próprias (`ettj`, `ettj_svensson`) em vez de `curva`: vértices são prazos em dias
  úteis (até ~40 anos, além de qualquer calendário de pregões) e os parâmetros Svensson não têm vencimento.
- python-bcb: o HTTP é do `Armazem` (RF-29, limite de taxa, servidor falso dos testes); do python-bcb vêm a URL do
  SGS (`bcb.sgs._get_url_and_payload`, coberto por `test_url_sgs_vem_do_python_bcb`) e a base do Olinda. As
  funções de download do python-bcb usam um cliente httpx global próprio, por fora do armazém.
- Defasagem fixa da PNAD trimestral = 70 dias (não os 45 do exemplo do RF-18a): o calendário 2017–2027 mostra
  divulgações até 69 dias depois do trimestre; o teste `test_defasagem_fixa_e_conservadora_em_todo_o_calendario_da_fixture`
  garante que a data aproximada nunca antecipa a oficial.

## Pre-Change Signal
- git diff --stat baseline: árvore limpa (só `tasks/prd-dados-b3/5_task.md` com o frontmatter `in_progress`).
- Test baseline: 1006 tests, 1006 passing, 0 failing (7 deselected: rede/llm), `uv run pytest -q` em 116 s.

## Execution Checklist
- [x] 5.1 Fixtures reais pequenas: `tests/fixtures/macro/` (SGS 12/11/1/433/432, Focus, SIDRA 5932/1621/4099/6381, calendário IBGE recortado, recorte do CSV do Tesouro, CSV da ANBIMA) + `LEIAME.md`.
- [x] 5.2 BCB SGS + meta Selic: blocos anuais (≤ 10 anos) com servidor falso (`test_pendentes_em_blocos_anuais_e_janela_aberta_datada`, `test_pendentes_com_mock_de_dez_anos_sem_internet`, `test_ano_fechado_baixado_uma_vez_e_janela_aberta_relida_a_cada_dia`); releitura dos últimos 60 dias (`test_ano_anterior_so_fecha_60_dias_depois_do_fim_do_ano`); descarte de data futura (`test_meta_selic_descarta_vigencia_futura_pelo_dia_da_copia`, `test_corte_da_meta_selic_segue_o_dia_da_copia_e_nao_o_relogio`).
- [x] 5.3 Focus com liberação, inclusive segunda-feira feriado (`test_focus_liberado_no_primeiro_pregao_da_semana_seguinte_inclusive_segunda_de_carnaval`: coletas de 05–09/02/2024 liberadas em 14/02, Carnaval 12–13).
- [x] 5.4 IBGE: calendário (`test_calendario_*`), defasagem fixa antes de 2017 e marca `aproximado` (`test_normalizar_antes_de_2017_usa_a_defasagem_fixa_e_marca_aproximado`), `revisado` com data oficial (`test_normalizar_com_calendario_marca_revisado_e_libera_no_pregao_da_divulgacao`), cópia datada por carga (`test_pendentes_cada_consulta_com_copia_datada_por_carga`).
- [x] 5.5 Tesouro e ANBIMA com testes de parse (`test_tesouro.py`, `test_anbima_ettj.py`, inclusive corpo vazio da ANBIMA e POST por Dt_Ref).
- [x] 5.6 Integração: `BaseEm(D).macro()` na véspera (07/02/2024: sem IPCA de janeiro) e no dia da divulgação (08/02/2024: IPCA 0,42) — `tests/integracao/test_macro_pit.py`.
- [x] 5.7 Todos os testes: 1121 passed (offline), 5 passed (`-m rede`, macro).
- [x] Critério: IPCA de um mês só aparece a partir do pregão da divulgação (integração + base real: `BaseEm(2024-02-07)` último IPCA = 12/2023; `BaseEm(2024-02-08)` = 01/2024; 2017-01-10 → 11/2016, 2017-01-11 → 12/2016).
- [x] Critério: Focus de uma semana só no 1º pregão da seguinte (integração e unidade; base real em D=2026-10-09: última coleta 02/10, a semana de 05–09/10 só sai em 13/10, depois do feriado de 12/10).
- [x] Critério: nenhuma meta Selic com data futura (fixture real até 04/11/2026 cortada no dia da cópia; base real: max(data_ref)=dia da cópia).
- [x] Critério: dados pré-2017 do IBGE marcados `aproximado` (unidade + rede + base real).
- [x] Testes de unidade: parse e liberação de cada fonte (`test_bcb.py`, `test_ibge.py`, `test_tesouro.py`, `test_anbima_ettj.py`, `test_formato_macro.py`, `test_copias.py`, `test_liberacao.py`).
- [x] Testes de integração: `BaseEm(D).macro()` em datas de divulgação; anti-lookahead cobrindo `macro`, `focus` e `curva` (property test do registro, que agora inclui as 5 tabelas novas, + `test_anti_lookahead_em_macro_focus_e_curva` na mini-base de ponta a ponta).
- [x] Requirement: fonte `bcb` usando python-bcb (ver desvio acima), SGS 12/11/432/1/433, blocos ≤ 10 anos, relê 60 dias.
- [x] Requirement: meta Selic descarta data > hoje (hoje = dia da cópia, determinístico).
- [x] Requirement: Focus IPCA/Selic/PIB/câmbio, `publicado_em` = 1º pregão da semana seguinte, 8h30.
- [x] Requirement: `ibge` SIDRA 5932/1621/4099/6381 + calendário filtrado por produto (9256/9300/9171/9173) e `tipo_id`; antes de 2017 defasagem fixa `aproximado`; atuais `revisado`; cópia datada.
- [x] Requirement: IPCA com a data do calendário do IBGE (`DivulgacoesIbge` passada ao SGS).
- [x] Requirement: `tesouro` CSV `;`/vírgula -> `curva`, cópia datada.
- [x] Requirement: `anbima_ettj` POST por Dt_Ref, janela ~3 semanas, Svensson + vértices (tabelas `ettj_svensson`/`ettj`).
- [x] Requirement: toda regra de liberação em `regras/liberacao.py` (`ProdutoIbge`, `divulgacao_aproximada_ibge`, `liberado_ibge`, além de `publicacao_focus`, `liberado_meta_selic`, `liberado_em` + `FIM_DO_DIA`/`HORA_FOCUS`).

## Etapa 4b — Integridade e segurança
- [x] Leitura só por `BaseEm(D)`: `BaseEm.macro(series)`; `focus`, `curva`, `ettj`, `ettj_svensson` como relações filtradas de `sql()`.
- [x] Nenhum dado com `liberado_em > D`: property test do registro + integração + base real (8 datas, 2010–2026, todas `ok`).
- [x] Arquivos baixados não confiáveis: JSON/CSV lidos com validação estrita; nenhum número arredondado em silêncio (`decimal_exato`, `serie_decimal_virgula`); nada executado.
- [x] Sem credenciais; sem corretora; regras só em `mercado.regras`; valores em `Decimal`; meta Selic e janelas sem relógio do sistema nos artefatos (dia da cópia vem do nome do bruto).

## Carga real (cópia em scratchpad; `data/` intocada)
`uv run python data/logs/carga_macro_task5.py <scratch>/base_macro 2010-01-01 2026-10-10` (só `parquet/pregoes` copiado de `data/`):
123 brutos, 0 falhas, 0 erros, 129 s; linhas: macro 19.330 (9 séries), focus 84.153, curva 135.089, ettj 1.695
(14 dias), ettj_svensson 30. Segunda execução no mesmo dia: 0 downloads, 53 Parquets com sha256 idênticos (5 s).
Brutos: ~37 MB (Tesouro 14 MB + IBGE 3,4 MB por cópia diária).

## Verification
VERIFICATION REPORT
-------------------
Claim: Tarefa 5.0 implementada (fontes bcb SGS/Focus, ibge, tesouro, anbima_ettj, carga macro, BaseEm.macro) sem regressão.
Command: `uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy`; `uv run pytest -q -p no:cacheprovider > full.txt 2>&1; echo $?`; `uv run pytest -q -m rede tests/rede/test_macro_rede.py`
Exit code: 0 (capturado com `echo $?` na suíte completa; ruff/format/mypy encadeados com `&&`)
Output summary: "All checks passed!"; "135 files already formatted"; "Success: no issues found in 47 source files"; suíte: "1121 passed, 12 deselected in 137.03s" / "exit 0"; rede: "5 passed in 19.15s"; testes da tarefa: "217 passed in 63.76s".
Verdict: PASS

## Correções da review thermo-nuclear (rodada pós-implementação)
Todas as 9 correções foram aplicadas:
1. **Escolha de cópia única** — `fontes/copias.py:copias_que_valem(armazem, fonte, *, do_caminho, consultas, preferencia, valida, reserva=True) -> dict[consulta, (cópia, bruto)]`, usada por BCB (`anos_que_valem`, consulta = `AnoDaConsulta(chave, ano)`), IBGE (consulta = pedido), Tesouro (consulta única `NOME`) e ANBIMA (consulta = `DiaEttj`, `reserva=False`). Os brutos de `disponiveis` agora são indexados pela consulta: cópia repetida é impossível por construção. Saíram `_recusar_repetidos`, o `Counter` do IBGE e o `len>1` do Tesouro (e os testes deles). `Conferidor` virou `_Conferidor`, privado. O BCB recupera a cópia (anos e dia, para validar o SGS e cortar a meta Selic) pelo nome do bruto (`AnoDaConsulta.copia(bruto)`). Mesmo que alguém monte brutos repetidos à mão, `escrever_tabelas` recusa chave duplicada (`ParticaoInvalida`).
2. **`PassoMacro(rotulo, fonte, tabelas)`** e `FontesMacro.passos()` como registro único. Download, normalização e tabelas que falharam percorrem a mesma tupla. `TABELAS_POR_FONTE`, `por_rotulo` e `_Baixavel` saíram. `PassoMacro.normalizar()` recusa tabela não declarada (`ValueError`), coberto por `test_cada_passo_devolve_so_as_tabelas_que_declara`. Simplificação em relação à proposta: com o item 5, toda fonte normaliza com `fonte.normalizar(fonte.disponiveis())`, então `normalizar` virou método e não um campo `Callable`.
3. **ANBIMA com corpo vazio** — o item é `ItemDownload(aceita_vazio=False)`, e `Http.baixar(aceita_vazio=False)` transforma 2xx sem corpo em `ErroHttp` permanente: o manifesto registra `falha`, nada fica no disco e o pregão volta a ser pendente a cada carga enquanto estiver na janela. Um `ok` vazio ou fora do formato fica fora de `disponiveis`. Testes: `test_pregao_que_volta_vazio_e_pedido_de_novo_e_entra_quando_a_curva_sai`, `test_baixar_sem_corpo_e_falha_definitiva_so_quando_pedido`.
4. **`tabelas.schemas.quadro(schema, linhas, *, fonte, carga_id)`**, usado no SGS, Focus, IBGE, Tesouro (DataFrame já tipado, conferido sem conversão) e ANBIMA. `linhas_macro` e `_quadro` saíram. `fim_do_mes` foi para `regras/liberacao.py` e também valida `divulgacao_aproximada_ibge`. Agora o bcb importa do ibge só `DivulgacoesIbge`.
5. **`BcbSgsFonte(..., divulgacoes: Callable[[], DivulgacoesIbge])`** é obrigatório no construtor e só é chamado se houver IPCA nos brutos. `normalizar` ficou uma `Fonte` pura e o `ValueError` saiu.
6. **`cientifico_virgula`** recusa NaN, sNaN, ±Infinity e overflow (`1E+999`) com `ErroFormatoMacro`.
7. **`SERIES_MACRO`** em `tabelas/schemas.py`. `BaseEm.macro` levanta `ValueError` para nome desconhecido, e `SerieSgs`/`SerieSidra` recusam nome fora dela. Um teste confere que SGS ∪ SIDRA == `SERIES_MACRO`. O teste anti-lookahead sorteia `macro.serie` dentro da constante.
8. **IBGE sem calendário** — `CalendarioIbgeAusente` entrou em `_ERROS_DE_FONTE`. `ibge` e `bcb_sgs` vão para `ResumoMacro.erros` e `macro` não é regravada (`test_sem_calendario_do_ibge_macro_nao_e_regravada_toda_aproximada`). O check da 8.0 ficou registrado em PENDENCIAS.
9. **`CASAS_VALOR_MACRO` e `CASAS_TAXA`** em `tabelas/schemas.py`. Os três `# type: ignore[attr-defined]` saíram.

## Verification (pós-review)
VERIFICATION REPORT
-------------------
Claim: As 9 correções da review thermo-nuclear da Tarefa 5.0 foram aplicadas sem regressão.
Command: `uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy`; `uv run pytest -q -p no:cacheprovider > full.txt 2>&1; echo "exit $?"`; `uv run pytest -q -m rede tests/rede/test_macro_rede.py`
Exit code: 0 em todos (suíte completa capturada com `echo "exit $?"`)
Output summary: "All checks passed!"; "135 files already formatted"; "Success: no issues found in 47 source files"; suíte: "1140 passed, 12 deselected in 139.76s" / "exit 0"; rede: "5 passed in 18.91s".
Verdict: PASS

## Correções da review thermo-nuclear (rodada 2)
Todas as 8 correções foram aplicadas:
1. **(major) ANBIMA: 200 inválido não perde o dia** — `AnbimaEttjFonte.pendentes` considera pendente o pregão da janela sem arquivo **válido** (`validos = self.disponiveis()`). Se já existe um `ok` inválido, pede uma cópia datada (`ItemDownload(datado=True)`, `ettj/AAAA-MM-DD_<download>.csv`) e o arquivo ruim fica no armazém. Se a cópia de hoje já foi pedida, espera a próxima carga. A cópia virou um tipo próprio, `CopiaEttj(dia: DiaEttj, baixado_em)`, com regex que aceita o sufixo datado e preferência da mais nova para a mais antiga (o primeiro download fica por último). `DiaEttj` continua sendo a consulta, a chave de `disponiveis`. Desvio pequeno: o review pedia que `DiaEttj.do_caminho` aceitasse o sufixo, mas assim as duas cópias do dia teriam a mesma identidade e `copias_que_valem` (que deduplica por cópia) descartaria uma delas, por isso a cópia é outro tipo. Testes: `test_html_de_erro_e_depois_a_curva_o_dia_entra_e_o_arquivo_ruim_fica` (HTML no 1º POST e curva no 2º: o dia volta, entra no `normalizar`, e o HTML continua no disco), `test_arquivo_fora_do_formato_nao_entra_nos_disponiveis_e_o_dia_e_pedido_de_novo`, `test_pedido_datado_ja_feito_hoje_espera_a_proxima_carga` e `test_copia_datada_mais_nova_vem_antes`.
2. **(major) `ler_sgs`** — `not {"data", "valor"} <= set(linha)`. Linhas como `{"erro":…}` ou `{"data":…, "x":…}` agora dão `ErroFormatoMacro`, e não `KeyError`. Casos novos no parametrizado, mais `test_copia_aberta_com_linha_sem_data_valor_cai_para_a_anterior`: a cópia mais nova com essa forma é pulada e vale a anterior.
3. **Parse único** — `copias.Lidos[V]` guarda o conteúdo já interpretado por (caminho, sha256). Erros não ficam guardados, então a reserva inválida volta a levantar. `copias_que_valem(valida=)` recebe o bruto conferido. Cada fonte tem seu `Lidos` e um `_ler`, que é usado tanto na validação quanto em `normalizar`. Com isso o CSV do Tesouro é lido 1 vez por carga, em vez de 2, e o calendário do IBGE 1 vez, em vez de 4 (validação, SIDRA e `divulgacoes()` para o IPCA). Testes: `test_csv_interpretado_uma_vez_por_carga`, `test_calendario_interpretado_uma_vez_para_sidra_e_ipca` e `test_lidos_interpreta_cada_bruto_uma_vez_e_nao_guarda_erro`.
4. **`AnoDaConsulta(chave, ano, copia)`**, com `copia = field(compare=False)` (igualdade, hash e ordem só por chave e ano). `anos_que_valem` monta a chave com a cópia **vencedora**. Saiu `AnoDaConsulta.copia(bruto)`, que relia o nome do arquivo.
5. **`copias.pendentes_anuais(armazem, fonte, chaves, desde, ate, url)`**, usado pelo SGS e pelo Focus. Os dois `disponiveis` são `anos_que_valem(..., self._ler)`.
6. **`DivulgacoesIbge`** virou uma dataclass frozen `(datas: Mapping)` com `liberacao()`. Saíram o protocolo `Mapping` e `data()`. Em `_divulgacao`, `produto_id` que não é `int` (lista, objeto, texto ou bool) é ignorado sem `TypeError`, e o `type: ignore` saiu (`test_item_com_produto_id_que_nao_e_inteiro_e_ignorado`).
7. **`ResumoMacro`** tem `erros_de_fonte: dict[str,str]`, `tabelas_nao_regravadas: dict[str,str]` (o motivo cita as fontes que falharam) e `anos_com_erro: dict[str, dict[int,str]]`, mais a propriedade `ok`. Atualizados `test_macro_pit.py` e `data/logs/carga_macro_task5.py`.
8. **`COLUNAS_DE_ORIGEM`** em `tabelas/schemas.py`: entra em `COLUNAS_COMUNS`, e `quadro` filtra e acrescenta as colunas por ela. `_ORIGEM` saiu.

Docs: docstring da `anbima_ettj` e techspec (tabela de downloads, ANBIMA) atualizadas.

## Verification (review rodada 2)
VERIFICATION REPORT
-------------------
Claim: As 8 correções da 2ª review thermo-nuclear da Tarefa 5.0 foram aplicadas sem regressão.
Command: `uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy; echo "exit $?"`; `uv run pytest -q`; `uv run pytest -q -m rede tests/rede/test_macro_rede.py`
Exit code: 0 (estáticos, capturado com `echo`); a suíte e a rede terminaram sem falhas
Output summary: "All checks passed!"; "135 files already formatted"; "Success: no issues found in 47 source files"; suíte: "1156 passed, 12 deselected in 135.36s"; rede: "5 passed in 20.20s".
Verdict: PASS

## Correções da review thermo-nuclear (rodada 3)
Todas as 4 correções foram aplicadas:
1. **PENDENCIAS**: acrescentei um item de correção. `ResumoMacro.erros` foi trocado por `erros_de_fonte` (onde vão `ibge`/`bcb_sgs`) e `tabelas_nao_regravadas` (onde vai `macro`).
2. **IBGE**: `IbgeFonte._ler` saiu. O `valida` de `_copias` agora é um despachante local que chama `_calendario`/`_sidra`, ambos tipados.
3. **`Lidos.ler`**: recusa bruto com `sha256 is None` (`ValueError`), e a chave passou a ser `tuple[Path, str]`. Teste: `test_lidos_recusa_bruto_sem_sha256`.
4. **BCB, ano fechado `ok` mas ilegível** (mesma regra da ANBIMA): `copias.pendentes_anuais(..., url, valida)` calcula as cópias válidas com `anos_que_valem(..., reserva=False)`, que ganhou o parâmetro `reserva=`. Quando o ano fechado tem `ok` mas nenhuma cópia válida **definitiva**, pede uma cópia datada do ano, `Janela(ano, ano, aberta=True)` → `<chave>/<ano>-<ano>_AAAA-MM-DD.json`, na mesma URL, no máximo uma por carga diária. A cópia ruim fica no disco. `Copia.definitiva(ano)` é verdadeiro para a cópia do ano fechado ou para uma cópia datada baixada depois que o ano fechou (`(dia − 60 dias).year > ano`), e é essa que vale. Ano fechado sem nenhum `ok` continua pedindo a cópia única, porque uma cópia aberta antiga ainda válida não tem os valores finais. SGS e Focus passam `self._ler`. A techspec (tabela de downloads, BCB) foi atualizada. Testes: `test_ano_fechado_ok_mas_ilegivel_e_pedido_de_novo_como_copia_datada` e `test_copia_definitiva`.

## Verification (review rodada 3)
VERIFICATION REPORT
-------------------
Claim: As 4 correções da 3ª review thermo-nuclear da Tarefa 5.0 foram aplicadas sem regressão.
Command: `uv run ruff check src tests`; `uv run ruff format --check src tests`; `uv run mypy src`; `uv run pytest -q`
Exit code: 0 em todos
Output summary: "All checks passed!"; "135 files already formatted"; "Success: no issues found in 47 source files"; suíte: "1159 passed, 12 deselected in 137.62s" (exit 0).
Verdict: PASS
