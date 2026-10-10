# Memoria da Tarefa: task_7.md

## Snapshot do Objetivo
Universo mensal (40 ações/ETFs + ~6 objetos de opções) e vol implícita/gregas por pregão das opções desses objetos,
materializados em `universo` e `opcoes_gregas` (liberados no pregão de referência), com `BaseEm(D).universo()` e
`BaseEm(D).opcoes(objeto, com_gregas=True)`.

## Decisoes Importantes
- **Leitura só por `BaseEm`**: Universo do mês = `BaseEm(pregão anterior ao 1º do mês, permitir_nao_apta=True)` (nada
  do próprio mês por construção); gregas de D = `BaseEm(D, permitir_nao_apta=True)` (derivados rodam antes da
  qualidade na carga). Exceção documentada: dias úteis contam com `calendario_da_base` (pregões ocorridos +
  `feriados.yaml`), porque `feriados.yaml` só cobre 2025–2027 e um `Calendario` só com pregões <= D não projeta anos
  antigos. Equivale ao calendário oficial divulgado com antecedência (PENDENCIAS).
- **Schema `universo`** (desvio da techspec, atualizada): chave (mes, ticker) com `classe` + dois booleanos
  (`acoes_etfs`, `objeto_opcoes`) em vez de `tipo`, porque PETR4 é ação do top 40 e objeto ao mesmo tempo. `mes` = 1º
  dia do mês; colunas `posicao`, `vol_medio` (Decimal 18,2 = soma ÷ pregões da janela, dia sem negócio = 0),
  `presenca`, `posicao_opcoes`, `vol_medio_opcoes`, `presenca_opcoes`. Ranking pela soma exata (desempate ticker).
  Classe e ISIN do último pregão negociado da janela; só lote padrão (TPMERC 010) e classes acao/etf.
- Objeto de opções: soma do `vol_financeiro` das opções por `objeto_ticker` na janela, elegível com opções negociadas
  em >= `presenca_minima` dos pregões e com negócio à vista na janela (senão não há spot). Na base real todos os ~6
  objetos estão no top 40 (40 linhas/mês).
- Meses sem `janela_pregoes` pregões antes do 1º pregão ficam sem Universo (fev–abr/2010); mês que começa antes do
  primeiro pregão conhecido (jan/2010) nem é mês de referência.
- **`BaseEm.universo()`** = Universo vigente (linhas do maior `mes` liberado); histórico pela relação `universo` em
  `sql()`. **`opcoes(com_gregas=True)`** = LEFT JOIN de `opcoes` com `opcoes_gregas` em (data, ticker), schema
  `OPCOES_COM_GREGAS` (colunas de opções + `COLUNAS_GREGAS` + comuns da opção); série sem linha em `opcoes_gregas`
  (objeto fora do Universo) fica com as colunas de gregas nulas.
- **`opcoes_gregas`**: uma linha por série negociada em D sobre os objetos do Universo vigente (COTAHIST só traz
  séries com negócio: série sem negócio não tem linha em D, nada é copiado de outro dia). `situacao` em
  `SITUACOES_GREGAS` (ordem de verificação: iliquida, sem_calendario, no_vencimento, sem_objeto, sem_taxa;
  depois calculada/sem_solucao). Insumos guardados: spot, du_venc, taxa, vp_dividendos, moneyness (= strike/spot).
- **Modelos** (`derivados/precificacao.py`): europeia e americana sem provento até o vencimento -> Black-Scholes
  sobre `S − VP`, IV pelo vollib (`implied_volatility`, "Let's be rational"; o vollib é **escalar**: `float(F)`
  quebra com vetor) e preço/gregas vetorizados em numpy+`scipy.special.ndtr` (conferidos contra o vollib). Americana
  com provento em (D, vencimento] -> QuantLib **`FdBlackScholesVanillaEngine(process, DividendVector, 50, 100)`**: o
  QuantLib 1.43 (Python) não tem binomial com dividendos (`BinomialCRRVanillaEngine(process, steps)` só). IV = Brent
  do QuantLib sobre o preço do mesmo motor (round-trip < 1e-4); vega por diferença central (±0,001); delta, gama,
  theta do motor. Linha do tempo sintética: `Business252(NullCalendar)`, referência 03/01/2000, vencimento =
  referência + du (1 dia = 1 dia útil, ano = 252); `evaluationDate` fixada na referência a cada preço.
- Convenções: t = du/252; taxa = `252·ln(1 + CDI/100)` do **último CDI liberado até D** (o de D sai em D+1);
  theta por dia útil; vega por 1 p.p.; delta/gama em relação ao spot bruto. Theta do escrowed ignora a variação do VP.
- Proventos: tipos em dinheiro (`regras.ajuste.TIPOS_EM_DINHEIRO`), ligados pelo ISIN do objeto no pregão, data-ex em
  (D, vencimento] (`regras.opcoes.dividendo_ate_vencimento`), somados por data-ex, valor bruto (JCP sem IR).
- Americana sem provento = europeia mesmo para put (literal da techspec); 2025 real: 0 puts americanas líquidas.
- Determinismo: `carga_id` = da linha de opção (gregas) / maior `carga_id` dos preços da janela (Universo); `fonte`
  = `derivados`; `qualidade` das gregas = pior entre opção, spot, CDI e proventos usados. Recalcular dá os mesmos bytes.
- Multiprocessamento: `ProcessPoolExecutor` com contexto **spawn** (polars usa threads; fork pode travar),
  `gregas.processos` (0 = CPUs), initializer silencia o aviso de base não apta nos filhos. **Script que chama
  `carregar_gregas` precisa do guard `if __name__ == "__main__"`** (o spawn reexecuta o módulo principal).
- `carregar_universo`/`carregar_gregas(cfg, cal, desde, ate)` refazem anos inteiros (a partição é o ano) e só pregões
  já ocorridos (`ate` limitado ao último pregão do calendário). Ordem: Universo antes das gregas.
- Config nova: `universo` (janela_pregoes 63, presenca_minima 0.90, acoes_etfs 40, objetos_opcoes 6) e `gregas`
  (negocios_minimos 10, passos_tempo 50, passos_preco 100, processos 0) em `config/dados.yaml` + `UniversoConfig`/
  `GregasConfig`. Regras novas em `regras/opcoes.py`: `DIAS_UTEIS_ANO`, `anos_uteis`, `taxa_do_cdi`,
  `dividendo_ate_vencimento`, `moneyness`.
- Dependências declaradas: `numpy`, `scipy` (já vinham pelo vollib); overrides do mypy para QuantLib, vollib,
  py_lets_be_rational e scipy. As exceções de IV vêm de `py_lets_be_rational.exceptions` (distribuição
  `lets-be-rational`) e `vollib.helpers.exceptions`.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado): vollib 1.0.11, QuantLib 1.43, numpy 2.5.3 e scipy
  1.18.1 conferidos por introspecção/experimento (assinaturas SWIG, `__doc__`, benchmarks no scratchpad).
- **Limite de desempenho**: um ano de gregas da fixture < 60 s (`LIMITE_UM_ANO_S`, ~12 s medidos). Real (8 CPUs):
  2025 = 543 s; 2010–2026 = 4.383 s (73 min), 4.566.121 linhas, 98 MB; Universo 2010–2026 = 38 s.
- QuantLib FD 50×100: ~8 ms por preço; IV americana ~10–14 preços. vollib IV ~24 mil/s.
- Dados reais 2010–2026: 92,9% das séries calculáveis com IV (1.911.849 / 145.703 sem solução). 2025 (negócios >= 10): 89,1% das séries calculáveis têm IV (238.426 calculadas, 29.041 sem solução).
  As falhas são ITM com fechamento abaixo do limite de não arbitragem (mediana 0,16% do spot nas calls, 0,38% nas
  puts: fechamentos assíncronos) e **puts com provento**: 20% de falha contra 7% sem provento, e 4.342 de 5.471 dessas
  falhas somem se o provento for ignorado — o mercado precifica como se o strike fosse protegido (a B3 ajusta o strike
  por proventos em dinheiro). Decisão do usuário (PENDENCIAS).
- COTAHIST real: nenhuma opção com vencimento antes do pregão; 206.714 linhas no próprio vencimento (`no_vencimento`);
  2026 já tem vencimentos de 2028 (`sem_calendario` até `feriados.yaml` ganhar 2028).

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/derivados/{universo,opcoes_gregas,precificacao}.py`, `tests/unit/derivados/test_{universo,
  precificacao_europeia,precificacao_americana,gregas_pipeline}.py`, `tests/integracao/test_universo_gregas_pit.py`,
  `tests/fakes/linhas_canonicas.py`, `data/logs/derivados_task7.py` (fora do git).
- Alterados: `config.py` + `config/dados.yaml`, `regras/opcoes.py`, `tabelas/{schemas,registro}.py` (`UNIVERSO`,
  `OPCOES_GREGAS`, `SITUACOES_GREGAS`, `MODELOS_GREGAS`, `COLUNAS_GREGAS`, `OPCOES_COM_GREGAS`), `pit/base_em.py`,
  `pyproject.toml`/`uv.lock` (numpy, scipy, mypy), testes de config/registro/regras/base_em, `techspec.md`.

## Erros e Correcoes
- QuantLib devolvia NPV 0: `evaluationDate` padrão é hoje (depois do vencimento sintético de 2000) -> fixada.
- `pregoes_de_referencia` projetava dezembro de 2024 sem feriados -> limitado ao último pregão conhecido.
- Script com spawn sem guard reexecutava o Universo nos filhos -> `main()` + guard.

## Pronto para Proxima Execucao
- 8.0: checks naturais: fração `sem_solucao` por objeto/ano, meses sem Universo (`ResumoUniverso.sem_janela`),
  pregões com objetos do Universo sem spot (`sem_objeto`) ou sem CDI (`sem_taxa`), `sem_calendario` (falta ano em
  `feriados.yaml`). Payoff no vencimento (PRD) pode usar `opcoes_gregas.spot` + `no_vencimento`.
- 9.0: `carregar_universo` (~40 s para 2010–2026) e `carregar_gregas` (~9 min para 2025 com 8 processos) recalculam
  anos inteiros; a atualização diária precisa de um modo incremental (só os pregões novos, mesclados na partição do
  ano). Rodar Universo antes das gregas; script/CLI com guard de `__main__` por causa do spawn.
- PRD 4 (Snapshot): `opcoes(objeto)` devolve o histórico inteiro até D (com gregas); filtrar `data = D` para a cadeia.

## Follow-up Notes
- Incremental das gregas/Universo (ver 9.0 acima).
- Proteção de strike por proventos da B3 (ver Aprendizados/PENDENCIAS): se confirmada, a precificação deveria ignorar
  o provento (ou ajustar o strike) em vez de `S − VP`/dividendos discretos.
- `calendario_da_base` lê `pregoes` direto do Parquet (fora do `BaseEm`); ok para dias úteis, mas é a única leitura
  fora da porta única nos derivados.
- Handoff da 6.0 não feito aqui: os CNPJs do Universo como `prioritarios` de `CvmVersoesFonte` dependem da
  orquestração da carga (9.0) e do vínculo ticker -> CNPJ (`empresas`, só desde 2018).

## Review thermo-nuclear da 7.0 aplicada (2026-10-10)
- `calcular_gregas` reestruturado: `_preparar(...) -> _Precificavel | Situacao` (série pronta + qualidades dos
  proventos usados, ou a situação pré-cálculo; sem `assert`); qualidade calculada uma vez, dos insumos usados (opção,
  spot e CDI quando há; proventos só nas séries precificadas); cada modelo devolve colunas por ticker
  (`_colunas_do_calculo`) e a tabela final é um join `ticker` (left, `maintain_order="left"`) dos insumos com o cálculo.
  Vetorização opcional em polars das colunas sem precificação **não** feita (duplicaria `regras.opcoes.moneyness`/dias
  úteis fora de `regras`; o custo está na precificação).
- `_quadro`: polars 2.0 constrói lista de dicts direto num `pl.Enum` trocando valor desconhecido por **nulo** em
  silêncio; por isso as linhas são montadas como texto e depois `cast` (valor fora do vocabulário = erro).
- `schemas.py`: `Situacao`/`Modelo` = `Literal` (definição única; `SITUACOES_GREGAS`/`MODELOS_GREGAS` = `get_args`),
  colunas `situacao`/`modelo` = `pl.Enum`. `MODELO_EUROPEIA`/`MODELO_AMERICANA` removidos (literais tipados por
  `Modelo`). `COLUNAS_GREGAS` virou mapa saída -> coluna de `opcoes_gregas` com `qualidade_gregas` <- `qualidade`;
  `OPCOES_COM_GREGAS` ganha `qualidade_gregas` (antes a qualidade das gregas sumia em `BaseEm.opcoes`).
- `BaseEm.opcoes(com_gregas=True)`: SELECT montado explicitamente de `OPCOES` (sem comuns), `COLUNAS_GREGAS` (com
  alias) e `COLUNAS_COMUNS`. `universo()`: `ORDER BY ticker`; não confere o mês (D pode não ser pregão); as gregas
  (`ler_insumos`, D é pregão) avisam no log quando o Universo vigente não é o do mês de D (fev–abr/2010 avisam todo
  pregão: meses sem janela, comportamento correto).
- CDI: `ler_insumos` lê só a última linha (`ORDER BY data_ref DESC LIMIT 1`); `Taxa.data_ref` agora é usado:
  `gregas.cdi_defasagem_maxima` (padrão 5 pregões, `GregasConfig` + `config/dados.yaml`) -> `sem_taxa`, `taxa` nula e
  qualidade sem o CDI (PENDENCIAS: confirmar o valor).
- `precificacao.Americana.gregas`: `vol_abaixo` calculado uma vez.
- `derivados/gravacao.py` novo: `gravar_por_ano(cfg, tabela, anos, calcular_ano)`, usado por `carregar_universo` e
  `carregar_gregas` (o incremental da 9.0 deve reaproveitar). `pregoes_de_referencia` via `pairwise` (o 1º pregão
  conhecido nunca é referência, mesmo no dia 1).
- **Não aplicado**: put americana sem provento -> QuantLib (contradiz a techspec, escolha do usuário: americana =
  europeia sem dividendo). PENDENCIAS.
- Parquets de `opcoes_gregas` antigos (scratchpad) ficam fora do schema (Enum): recalcular.
- Testes novos: qualidade só com proventos de séries precificadas; CDI no limite (5 calcula, 6 `sem_taxa`); CDI antes
  do primeiro pregão; valor fora do vocabulário é erro; aviso de Universo de outro mês; `qualidade_gregas` em
  `BaseEm.opcoes`; 1º pregão conhecido no dia 1 não é referência; `cdi_defasagem_maxima` no teste de config.
- Verificação pós-review (2026-10-10): todos os itens conferidos no código; `uv run pytest -q` = 1325 passed, 13
  deselected; ruff/format/mypy limpos. Novo VERIFICATION REPORT (PASS) em `7_task_verification.md`.

## 2ª review thermo-nuclear da 7.0 aplicada (2026-10-10)
- `tabelas.schemas.pior_qualidade(qualidades)` = regra única do "pior insumo" (ao lado de `QUALIDADES`); em polars a
  mesma regra é `max` em coluna `TIPO_QUALIDADE` (o Enum ordena como `QUALIDADES`; `max_horizontal` também respeita).
- Universo: `ler_janela` lê `qualidade::VARCHAR` de `precos` e `opcoes`; `Janela.precos/opcoes` ganham `qualidade`;
  `qualidade` da linha = pior entre as linhas de preço do ticker na janela e as das opções sobre ele (antes fixo
  `original`). Fakes `lc.preco`/`lc.opcao` aceitam `qualidade=`.
- Gregas: `_LinhaDoCalculo` (TypedDict, `ticker`/`situacao` Required) tipa as linhas da precificação; `_quadro` aceita
  `Sequence[Mapping[str, object]]`; qualidade = `pior_qualidade((opção, spot/taxa presentes, proventos se precificada))`.
- `modelo` agora preenchido em `sem_solucao` (o modelo tentado), nulo só sem tentativa; schema comentado. Na 8.0 dá
  para separar falhas do QuantLib das do Black-Scholes por `modelo`. Parquets de `opcoes_gregas`/`universo` já
  gravados no scratchpad ficam desatualizados (recalcular).
- Testes: caso de qualidade em `test_universo_calculado_a_mao`; `test_sem_solucao_no_quantlib_registra_o_modelo_tentado`;
  `test_series_sem_vol_implicita_dizem_por_que` espera `black_scholes` em `sem_solucao`. Suíte: 1326 passed.

## 3ª review thermo-nuclear da 7.0 aplicada (2026-10-10)
- `opcoes_gregas._LinhaDosInsumos` (TypedDict, total) tipa as linhas de `dos_insumos` (colunas de `_SCHEMA_DOS_INSUMOS`);
  par com `_LinhaDoCalculo`. `opcao` em `_preparar` continua `dict[str, Any]` (linha do polars).
- Teste `test_linhas_tipadas_tem_as_colunas_dos_schemas` amarra os TypedDicts aos schemas (se uma coluna entrar em
  `OPCOES_GREGAS`, o teste obriga a atualizar o TypedDict). Suíte: 1327 passed.
