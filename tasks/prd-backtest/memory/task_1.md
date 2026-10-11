# Memoria da Tarefa: task_1.md

## Snapshot do Objetivo
Regras puras de custos (emolumentos) e tributação com vigência em `mercado.regras` + `config/regras/*.yaml`, e regra
de vencimento/exercício de opções por época em `regras/opcoes.py`, para o motor aplicar a regra válida em cada data.

## Decisoes Importantes
- Vigências validadas por um helper comum, `regras/vigencia.py` (`ModeloRegra`, `Vigencia`, `validar_vigencias`, `TabelaVigencias.em`,
  `INICIO_COBERTURA = 2010-01-01`, `DecimalTexto`, `Confianca`): ordem, contíguas (fim + 1 dia = início), sem
  sobreposição, desde 2010-01-01, só a última aberta (`fim: null`). "Até hoje" = vigência aberta, nunca `date.today()`.
- Números nos YAML como **texto** (`"0.0345"`): float do YAML é recusado na carga (Decimal exato).
- `custo(data, tipo, valor_financeiro, *, tabela=None) -> Decimal`: aceita `Decimal | int` (float → TypeError),
  arredonda ao centavo **ROUND_HALF_UP** por operação. Tipos: `vista`, `leilao`, `vista_day_trade`, `opcao`,
  `opcao_day_trade`, `exercicio` (= taxa `vista`; quem chama passa strike × qtd).
- custos.yaml tem **5** vigências (a tabela do doc esconde a mudança do leilão em 2013-12-02):
  2010-01-01..2013-03-31 (repete 2012, "?"), 2013-04-01..2013-12-01 (leilão = comum, inferência "?"),
  2013-12-02..2021-02-01, 2021-02-02..2025-07-31 ("?"), 2025-08-01..aberta ("V").
- tributacao.yaml: 2 vigências (só o JCP muda: 15% até 2025-12-31, 17,5% desde 2026-01-01); cada vigência é a foto
  completa. Consultas retornam **fração** (0,15; 0,00005). Isenção por `ClasseIR = Classe | "opcao"` (reusa
  `regras.classes.Classe`); `RegrasIR.isencao_aplica(classe, *, day_trade, venda_por_exercicio)` diz se o ganho da venda
  pode ser isento — **não** define o que entra no somatório dos R$ 20 mil (isso é da tarefa 4).
- Exercício no vencimento: limiar ≥ R$ 0,01 ITM nas duas épocas (PRD RF-14); a época só muda `automatico`
  (False = manual modelado, para o motor marcar nos eventos). Época pelo **mês** do vencimento: ≥ mai/2021 = sexta.
- Vencimento com feriado (conferido no DATVEN real): 3ª segunda sem pregão → pregão seguinte; 3ª sexta sem pregão →
  pregão anterior; carnaval na 3ª segunda = exceção da B3 (2010-02-08, 2012-02-13, 2015-02-09, 2021-02-22) numa tabela
  em código (`_VENCIMENTOS_EXCEPCIONAIS`), aplicada só quando a data nominal não é pregão no `cal` e a data da exceção é pregão no `cal` (senão vale a regra geral; calendários sintéticos não são contrariados). O DATVEN da série sempre prevalece.
- `ultimo_pregao_negociacao`: o próprio vencimento até mar/2013 e desde mai/2021; abr/2013–abr/2021 = pregão anterior
  (inferido do COTAHIST: nenhum negócio na data do DATVEN nesse intervalo).
- Exercício antecipado por dividendo **não** entrou (techspec lista em `regras/opcoes`, mas a tarefa 5.5 é dona).

## Aprendizados
- Context7 não está disponível nesta sessão (ToolSearch "context7" sem resultado); usei a API do pydantic 2 já
  usada no repo (`Annotated[Decimal, BeforeValidator]`, `model_validator`) e introspecção.
- ruff com `UP047` exige generics PEP 695 (`def f[V: Base](...)`) no py312.
- Em zsh, `$VAR` com vários caminhos não sofre word splitting (passar os caminhos direto ao `ruff`).
- Conferência na base real (`data/parquet/opcoes`): `vencimento_padrao` bate com o vencimento principal de 216 meses
  (jan/2010–dez/2027); 2028 falha com `CalendarioIndisponivel` (sem feriados cadastrados) — esperado.

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/regras/{vigencia,custos,tributacao}.py`, `config/regras/{custos,tributacao}.yaml`,
  `tests/unit/regras/{test_vigencia,test_custos,test_tributacao}.py`, `tests/integracao/backtest/test_regras_configs_reais.py`.
- Modificados: `src/mercado/regras/opcoes.py` (vencimento/exercício por época), `src/mercado/regras/__init__.py`
  (docstring), `tests/unit/regras/test_regras_opcoes.py` (+25 testes).

## Erros e Correcoes
- Ordem de checagem em `validar_vigencias`: lista fora de ordem acusava "não cobre 2010"; agora a ordem é checada antes.
- Lint (E501, SIM300, UP047) e formatação corrigidos; mypy strict limpo.

## Pronto para Proxima Execucao
- Tarefa 2 (execução na abertura): use `custo(t, "leilao", financeiro)`; day trade fechado no mesmo pregão usa
  `vista_day_trade`/`opcao_day_trade` — decidir na tarefa 2/4 como reclassificar o custo de uma entrada no leilão que
  vira day trade (a tabela não tem "leilão day trade").
- Tarefa 3 (JCP): `regras_ir(data_pagamento).jcp` (fração) — decidir se a data que define a alíquota é a de pagamento ou a
  data-com (a vigência muda em 2026-01-01).
- Tarefa 4 (IR): `r = regras_ir(d)`; `r.aliquota[cat]`, `r.irrf.aliquota[cat]`, `r.irrf.dispensa_ate`,
  `r.irrf.incide_no_exercicio`, `r.isencao.limite_vendas_mes`, `r.isencao_aplica(classe, day_trade=, venda_por_exercicio=)`,
  `r.pode_compensar(prejuizo_de, ganho_de)`. Todas as taxas já são fração (ver "Correções da review").
- Tarefa 5 (opções): `exercicio_no_vencimento(tipo, strike, fechamento_objeto, vencimento)` → `DecisaoExercicio`
  (`exerce`, `intrinseco`, `automatico`); `ultimo_pregao_negociacao` para a regra "só com negócio ou no vencimento";
  custo do exercício = `custo(t, "exercicio", strike × qtd)`.
- Tarefa 7 (venda coberta): `vencimento_padrao(ano, mes, cal)` para "vencimento seguinte" quando faltar a série.

## Follow-up Notes
- Exercício antecipado por dividendo (techspec põe em `regras/opcoes`): fica para a tarefa 5.5.
- Faixas de ADTV da B3 desde 2025-08-01: só a faixa mais baixa está na tabela (PF pequena); se o motor quiser simular
  carteira grande, precisaria de taxas por faixa.
- Isenção: o que entra no somatório das vendas de R$ 20 mil (vendas por exercício entram no total?) é decisão da tarefa 4.
- Os "?" de custos pré-2025-08 continuam incertos (techspec prevê análise de sensibilidade +50% na sanidade, tarefa 7).

## Correções da review thermo-nuclear (2026-10-11)
API final (substitui as funções de módulo citadas acima):
- `regras/vigencia.py`: `TabelaVigencias[V: Vigencia]` (valida uma vez em `__init__`, guarda tupla, `em(d)` por
  busca linear com `LookupError`), `carregar_tabela(arquivo, modelo, nome)` (YAML `{vigencias: [...]}` só com essa
  chave → `TypeAdapter(list[modelo])` → `TabelaVigencias`; `ValueError` com o caminho para YAML, pydantic e cobertura).
  `Percentual` = texto em % no YAML → `Decimal` fração na carga (float recusado; 0 ≤ fração ≤ 1).
  `exigir_chaves(Literal)` = `AfterValidator` que exige todas as chaves de um `Mapping[Literal, ...]`.
  `vigente()` foi removida (dobrou em `TabelaVigencias.em`); `validar_vigencias` percorre os pares uma vez só.
- `regras/custos.py`: só `Taxa(fracao alias pct, confianca)`, `VigenciaCustos(fonte, taxas alias taxas_pct:
  Mapping[TipoTaxa, Taxa] completo)` com `taxa(tipo) -> fração`, `carregar_custos`, `tabela_custos_padrao`,
  `custo(...)`. `TipoTaxa` = 5 tipos com taxa no YAML; `TipoCusto = Literal[TipoTaxa, "exercicio"]`.
  Removidos `TabelaCustos`, `_ArquivoCustos`, `TaxasPct`, `Taxa.fracao` property, `_CEM`. Tipo desconhecido → `KeyError`
  (idem `Categoria` desconhecida em `regras.aliquota[...]`, `irrf.aliquota[...]` e `pode_compensar`; o teste
  `test_categoria_desconhecida` saiu: a tipagem `Literal` + mypy strict cobre).
- `regras/tributacao.py`: `regras_ir(d, *, tabela=None) -> RegrasIR`; `RegrasIR.aliquota: Mapping[Categoria, fração]`
  (YAML `aliquota_pct`), `irrf.aliquota` (YAML `irrf.aliquota_pct: {comum, day_trade}` — **formato do YAML mudou**:
  antes `comum_pct`/`day_trade_pct`), `jcp` (YAML `jcp_pct`), `compensacao: Mapping[Categoria, frozenset[Categoria]]`
  (completo e cada categoria compensa consigo), métodos `isencao_aplica` (valida a classe com `TypeAdapter(ClasseIR)`:
  classe errada levanta `ValueError` em vez de virar "não isento" em silêncio) e `pode_compensar`.
  Removidos `TabelaTributacao`, `_ArquivoTributacao`, `AliquotasPct`, `Compensacao`, `_fracao`, `_CEM`,
  `_CLASSES_IR`, `_exigir_categoria`, `irrf_de` e os wrappers `aliquota/irrf/dispensa_irrf/limite_isencao/
  isencao_aplica/ir_jcp/pode_compensar` de módulo.
- Aliases pydantic mantêm o YAML em % (`*_pct`) e o atributo Python em fração; mensagens de erro citam a chave do YAML.
- `regras/opcoes.py`: docstring de `regra_vencimento` explica que a época vem do mês-calendário da data passada.
- Testes: fixtures tipadas (`-> TabelaVigencias[...]`, `classe: ClasseIR`); exceção de carnaval 2012 coberta
  (2012-02-20/21 em `_SEM_PREGAO`); assert de `LIMIAR_EXERCICIO` em teste próprio; novos testes de `Percentual`,
  `exigir_chaves`, `carregar_tabela`, categorias faltando/estranhas, percentual > 100.
- Aprendizado: `TipoTaxa | Literal["exercicio"]` vira `Union` em runtime (`get_args` devolve os Literals);
  `Literal[TipoTaxa, "exercicio"]` achata. `TypeAdapter(list[modelo])` com `modelo: type[V]` precisa de
  `# type: ignore[valid-type]` no mypy.

## Correções da review thermo-nuclear, rodada 3 (2026-10-11)
- `vigencia.py`: `ModeloRegra(BaseModel)` público com `frozen=True, extra="forbid"`; `Vigencia`, `Taxa`, `Isencao` e
  `Irrf` herdam dele (`_Modelo` de tributacao.py e os `ConfigDict` repetidos saíram).
- `exigir_chaves(chaves: object) -> ChavesExigidas`: `TypeError("exigir_chaves espera um Literal")` se `get_args`
  vier vazio; o metadado (dataclass com `__get_pydantic_core_schema__`) valida as chaves, guarda o mapa como
  `MappingProxyType` (antes o pydantic deixava `dict` mutável num modelo frozen: `regras_ir(d).aliquota[...] = x`
  alterava a tabela em `@cache` do processo) e serializa como `dict` via wrap serializer (o pydantic não serializa
  `mappingproxy`: `model_dump` quebrava com `AfterValidator(MappingProxyType)` puro). `hash(RegrasIR)` continua
  levantando TypeError (mappingproxy não é hashable) — ninguém faz hash das regras; fora do escopo do item.
- `opcoes.vencimento_padrao`: exceção de carnaval só vale se `cal.eh_pregao(excecao)`; senão regra da época.
- Testes: saíram `test_limiar_de_exercicio_e_um_centavo`, `test_inicio_da_cobertura` e
  `test_todos_os_tipos_estao_cobertos`; entrou `test_cada_tipo_cobre_todos_os_tipos_de_custo` (lista
  `CUSTO_POR_TIPO` do parametrize = `get_args(TipoCusto)`), `test_exigir_chaves_devolve_mapa_so_leitura` (inclui
  dump python/json), `test_exigir_chaves_recusa_o_que_nao_e_literal`, `test_mapas_das_regras_sao_so_leitura`,
  `test_excecao_de_carnaval_sem_pregao_segue_a_regra_geral`.

## Correções da review thermo-nuclear, rodada 4 (2026-10-11)
- `Percentual` agora serializa de volta em % (texto): `PlainSerializer(_percentual_de_fracao)` com
  `format((f * 100).normalize(), "f")` — não `str(normalize())`, que daria "1E+2" para 100%. `ModeloRegra` ganhou
  `serialize_by_alias=True`: o dump escreve `jcp_pct: "15"`, `taxas_pct.vista.pct: "0.0325"` e recarregar o dump
  devolve regras iguais (antes saía fração sob chave `*_pct` e a recarga dividia por 100 de novo, sem erro).
  Testes: `test_percentual_volta_em_percentual_no_dump`, `test_dump_volta_em_percentual_sob_as_chaves_do_yaml`,
  `test_dump_e_carga_devolvem_as_mesmas_regras`/`..._taxas` (python e json, tabela de teste + tabela padrão).
- `exigir_chaves(Literal)` → `MapaCompleto()` sem argumento: lê as chaves de `get_args(origem)[0]` no
  `__get_pydantic_core_schema__`; `TypeError` na montagem do schema se a chave não for `Literal`. Chamadores:
  `custos.py` (`taxas`), `tributacao.py` (`PorCategoria`, `compensacao`), testes. `ChavesExigidas` removido.
- `_fracao_de_percentual` levanta `ValueError("percentual precisa ser texto, veio <tipo>")` para bool/None/lista e
  devolve `Decimal` (antes devolvia o valor e deixava o validador de Decimal recusar).
- `carregar_tabela`: sem `TypeAdapter(list[modelo])` e sem `# type: ignore`; checa que `vigencias` é lista e valida
  item a item com `modelo.model_validate` (`_validar_item`), que prefixa o erro com `vigencias[i]` (o pydantic,
  validando item a item, perderia o índice da lista na mensagem). **Retrata o aprendizado da rodada 2**: o
  `# type: ignore[valid-type]` não é mais necessário — não reintroduzir `TypeAdapter(list[modelo])`.
- `opcoes.regra_vencimento`: `mes = vencimento.replace(day=1)` uma vez;
  `negocia_no_vencimento = not (INICIO_SEM_NEGOCIO_NO_VENCIMENTO <= mes < INICIO_VENCIMENTO_SEXTA)`;
  `_epoca(mes: date)` (qualquer dia do mês serve).
- Suíte inteira: 1822 passed, 5 failed (1827 coletados). As 5 falhas são do Vault real (`VazamentoNaCopia` por
  'drawdown') causadas pelo Lote `knowledge/_lotes/risco-001` em staging, gravado por um run de curadoria
  concorrente depois da rodada 3; externo à Tarefa 1 (pendência registrada em `tasks/PENDENCIAS.md`).
