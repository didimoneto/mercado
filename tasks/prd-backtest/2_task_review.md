# Review: Task 2 - Motor mínimo — PainelPIT, Conta, Ordens, risco, execução de ações e benchmarks

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-11
**Task file**: 2_task.md
**Rodada de review**: 4
**Status**: APPROVED

## Resumo

Nesta rodada 4 conferi as correções da rodada 3 e revisei de novo todo o working tree da tarefa: `src/mercado/backtest/*`
(10 módulos), o grupo `backtest` do `cli.py`, `config/backtest*.yaml`, `schemas/ordem.v1.json`, o mercado de
brinquedo, os testes de unidade e de integração e os artefatos de tarefa (`PENDENCIAS.md`, `MEMORY.md`, `tasks.md`).
Li cada arquivo de código inteiro, não só o diff.

Todos os itens da rodada 3 foram tratados, com teste:

- **Constantes de saída** (menor 1): `backtest rodar` usa `SAIDA_NAO_APTA` (config inválida) e `SAIDA_ERRO`
  (Ordens ilegíveis). Não sobrou nenhum literal.
- **Faixa de convicção única** (menor 2): `ordens.CONVICCOES = range(1, 6)` e `Conviccao = Annotated[int, Field(ge=…,
  le=…)]`, derivados do range. `Ordem.conviccao`, `Posicao.__post_init__` e `CfgRisco.fator` usam essa fonte. Teste
  novo: `test_fator_fora_da_faixa_de_conviccao` (0 e 6).
- **Base sem versão** (menor 3): `_ler_com_base` levanta `ValueError("<base>: configuração base sem versao")`, e a
  versão composta é sempre `<própria>+<base>`. Teste novo: `test_base_sem_versao_e_recusada`.
- **`Compra` NamedTuple** (nit 4), **duas linhas em `execucao`** (nit 5) e **docstring do pacote** (nit 6).

Os arquivos de `painel.py`, `motor.py`, `conta.py` e `rodada.py` não mudaram desde a rodada 3. O maior arquivo é
`painel.py`, com 425 linhas. `cli.py` tem 590. Nenhum arquivo chega perto de 1.000 linhas. Não encontrei regressão
estrutural, nem ramificação ad hoc, nem uma simplificação dramática que tenha ficado de fora. A Approval Bar
thermo-nuclear está atendida. Sobram só observações menores, não bloqueantes.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/backtest/painel.py` (425) | ✅ | menor (pares de leitura guardada duplicados; `proventos()` sem consumidor nem teste) |
| `src/mercado/backtest/motor.py` (386) | ✅ | — |
| `src/mercado/backtest/risco.py` (269) | ✅ | — |
| `src/mercado/backtest/ordens.py` (188) | ✅ | — |
| `src/mercado/backtest/conta.py` (188) | ✅ | nit (texto "1 a 5" fixo) |
| `src/mercado/backtest/config.py` (165) | ✅ | nit (texto "1 a 5" fixo; `assert` para estreitar tipo) |
| `src/mercado/backtest/execucao.py` (160) | ✅ | — |
| `src/mercado/backtest/splits.py` (49), `rodada.py` (38), `__init__.py` (11) | ✅ | — |
| `src/mercado/cli.py` (grupo `backtest`) | ✅ | — |
| `config/backtest.yaml`, `config/backtest_benchmark.yaml` | ✅ | — |
| `schemas/ordem.v1.json` | ✅ | — |
| `tests/fixtures/mercado_brinquedo/*` | ✅ | — |
| `tests/unit/backtest/*`, `tests/integracao/backtest/*` | ✅ | — |
| `tasks/prd-backtest/memory/MEMORY.md` | ⚠️ | menor (cita `abrir_painel`, removida na rodada 2) |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum. Os maiores da rodada 1 continuam corrigidos, e as correções da rodada 3 não trouxeram regressão.

### 🟢 Menores

1. **A memória compartilhada do PRD ainda cita `abrir_painel`** (`tasks/prd-backtest/memory/MEMORY.md:14`). A linha
   diz "Motor lê dados só pelo `PainelPIT` (`abrir_painel`/`painel_da_base` via `BaseEm(fim)`)", mas `abrir_painel`
   foi removida na rodada 2. A Tarefa 3 lê esse arquivo primeiro, e pode procurar uma função que não existe. A
   rodada 3 registrou que o grep por nomes antigos não achou nada. Esse grep não incluiu `memory/`. Correção:
   "Motor lê dados só pelo `PainelPIT` (`painel_da_base(base, ...)` de uma `BaseEm(fim)`, aberta por
   `rodada.executar_rodada`)".
2. **Duas leituras guardadas existem em pares quase idênticos** (`painel.py`, `_barra` × `_valor_datado` e
   `_ultima_barra` × `_ultimo_datado`). A série de preços já é um `_Datado[Barra]`. Os dois pares repetem o mesmo
   algoritmo (exigir, contar, bisect, conferir a liberação, `_entregue`), e a única diferença é a busca do ticker.
   É a parte mais sensível à integridade. Uma correção futura na guarda teria de ser feita duas vezes. O código não
   mudou desde a rodada 3 e não é regressão. Mesmo assim, é uma limpeza barata. Correção:
   ```python
   def _barra(self, t: date, ticker: str, d: date) -> Barra | None:
       serie = self._series.get(ticker)
       if serie is None:
           self._exigir_ate(t, d)
           self.acessos += 1
           return None
       return self._valor_datado(t, serie, d)

   def _ultima_barra(self, t: date, ticker: str) -> Barra | None:
       serie = self._series.get(ticker)
       ultimo = None if serie is None else self._ultimo_datado(t, serie)
       return None if ultimo is None else ultimo[1]
   ```
   Outra saída: um `_SERIE_VAZIA = _Datado((), (), ())` como padrão do `get`, e os dois métodos viram uma linha
   cada.
3. **`VisaoPregao.proventos()` não tem consumidor nem teste** (`painel.py`, `_proventos_visiveis`). Os proventos
   são carregados por `painel_da_base` e expostos, mas nenhum código do motor os lê, e `test_painel.py` não exercita
   a guarda deles. Essa guarda confere só `liberado_em`. Uma linha com data-com futura, já anunciada, aparece. Isso
   é legítimo (anúncio público), mas contradiz a docstring do módulo ("Toda leitura da visão devolve só linhas com
   `data <= t` **e** `liberado_em <= t`"). Na rodada 2, API sem consumidor foi removida por esse critério
   (`pregao_anterior`, `Split.contem`). Correção, uma das duas: (a) acrescentar um teste (provento com
   `liberado_em > t` invisível em `t` e visível depois) e anotar na docstring a exceção do anúncio; ou (b) remover
   `proventos` do painel e deixar a carga para a Tarefa 3, que tem o consumidor.
4. Nit: a mensagem "fora de 1 a 5" está fixa em `Posicao.__post_init__` (`conta.py:66`) e em `CfgRisco.fator`
   (`config.py`). A faixa já vem de `CONVICCOES`. Correção:
   `f"... fora de {CONVICCOES.start} a {CONVICCOES.stop - 1}"`. Outra saída: um `ValueError` comum em `ordens`.
5. Nit: `assert isinstance(mesclada, dict)` (`config.py`, `_ler_com_base`) só existe para o mypy, e `python -O`
   apaga o assert. Correção: tipar `_mesclar` para dicionários (`def _mesclar(base: dict[str, object], sobre:
   dict[str, object]) -> dict[str, object]`, com a recursão só quando os dois valores são `dict`). Assim o assert sai.
6. Observação mantida (não é problema da implementação): `tasks/prd-analista/5_task.md:19` ainda cita
   `pregoes_do_split[3::10]`. A memória da tarefa 2 já registra a troca por `painel.pregoes`. Convém corrigir o
   texto da task do analista quando ela for executada.

## ✅ Pontos positivos

- A faixa de convicção tem agora uma única fonte (`CONVICCOES`), da qual o `Annotated` do pydantic é derivado. O
  schema JSON ficou igual (minimum 1, maximum 5).
- A composição de configuração é simétrica e explícita: a sobreposição e a base precisam declarar `versao`, o ciclo é
  erro, e a versão registrada na Rodada mostra a cadeia inteira (`benchmark-1+padrao-1`).
- A fronteira risco → motor continua limpa: `Abertura | Fechamento | Ajuste | Recusada`, um `match` de 4 braços,
  `NaFila` tipada até a execução e `Compra` nomeada no `Comprometido`.
- A integridade da avaliação está bem defendida. A guarda tem duas camadas (`_exigir_ate` e `_entregue`), e um
  teste de propriedade com hypothesis confere `maior_data_lida` a cada fase. A adulteração em disco passa pelo
  caminho de produção (`executar_rodada` → `BaseEm(fim)` → painel → motor).
- Dinheiro em `Decimal`, custos de `mercado.regras.custos`, nada de relógio do sistema. 100% CDI bate com o CDI
  acumulado.
- As decisões que cabem ao usuário estão registradas em `tasks/PENDENCIAS.md`: exceção do benchmark ao RF-30,
  semântica do `ajustar`, convicção da abertura, simplificações de execução e versão composta.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ (desvios justificados e registrados: `Decimal` no stop e no alvo; exceção do benchmark ao RF-30, pendente do usuário) |
| Qualidade estrutural (thermo-nuclear) | ✅ (Approval Bar atendida; menor 2 é limpeza local) |
| Qualidade do código Python | ✅ (nits 4–5) |
| Segurança | ✅ |
| Testes | ✅ (184 testes do backtest; menor 3: `proventos()` sem teste) |

## Verificações executadas

- `uv run pytest -q` (suíte completa) → `5 failed, 2004 passed, 35 deselected in 374.47s`. As 5 falhas são os testes
  do Vault real (`test_vault_real_materializa` e `test_vault_real_em_cada_data_sem_caso_futuro[*]`), que levantam
  `VazamentoNaCopia: 00-mapa.md/risco/mapa-risco.md: 'drawdown'`. A causa é o Lote `risco-001` em staging, que já
  existia antes desta tarefa e está registrado em `tasks/PENDENCIAS.md` como [backtest #1]. Nenhuma falha vem do
  backtest.
- `uv run pytest -q tests/unit/backtest tests/integracao/backtest` → `184 passed in 11.27s`
- `uv run ruff check .` → `All checks passed!`; `uv run ruff format --check src tests` → `247 files already formatted`
- `uv run mypy src` → `Success: no issues found in 95 source files`
- `grep` por nomes antigos (`abrir_painel`, `PASSOS_DO_PREGAO`, `pregoes_do_split`) em `src`, `tests`, `tasks` e
  `docs`: nada no código. Sobra em `memory/MEMORY.md` (menor 1) e em `prd-analista/5_task.md` (observação 6).
- Li inteiros todos os arquivos novos e modificados e conferi cada item da rodada 3.

## Recomendações

1. Na mesma passada, porque é barato: menor 1 (MEMORY.md) e nits 4–5.
2. Antes da Tarefa 3: menor 2 (juntar as leituras guardadas) e menor 3 (testar ou adiar `proventos()`). A Tarefa 3
   é a primeira consumidora dos proventos.

## Veredito

**APPROVED.** Não há problema crítico nem maior. As observações da rodada 3 foram aplicadas com testes, e a Approval
Bar thermo-nuclear está atendida. Os menores acima são recomendações e não bloqueiam.
