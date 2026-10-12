# Review: Task 5 - Orquestrador da Rodada amostrada com retomada (rodada de review 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-12
**Task file**: 5_task.md
**Status**: APPROVED

## Resumo

Quarta rodada de review. O problema maior da review 3 (M1) e os quatro menores (m1–m4) foram corrigidos. As
correções que mudam comportamento têm teste. Conferi item por item:

| Item da review 3 | Como foi corrigido | Evidência |
|---|---|---|
| M1: dois modelos idênticos para o código (`CodigoGravado` e `CodigoDecisao`) com conversão à mão | Ficou um só tipo, `backtest.persistencia.Codigo` (frozen, `extra="forbid"`), construído por `Codigo.atual(raiz)`. É o tipo de `ConfigRodada.codigo`, `ResumoDecisao.codigo`, `_Preparo.codigo` e `_Execucao.codigo`. Os dois tipos antigos e a conversão foram apagados. O formato em disco não mudou | `persistencia.py:126-140`, `modelos.py:105`, `chamar.py:316`, `orquestrador.py:302`, `:513`, `:649`, `isolada.py:181`; `grep CodigoGravado\|CodigoDecisao src tests` sem resultado |
| m1: `RegistroInvalido` escapava da política de invalidação | `_ler_registro` e `_contar` traduzem o erro para `RodadaDivergente("retomada divergente: ...")`. `_Execucao.abrir` roda dentro do `try` de `_executar`. Uma divergência na abertura cai em `_invalidar_na_abertura`, que grava `invalida`/`divergencia` e mantém a posição da parada anterior | `orquestrador.py:446-461`, `:501-518`, `:689-709`; `test_retomada_com_registro_de_decisao_corrompido_deixa_a_rodada_invalida[resultado.json\|uso.json]` |
| m2: o teste do código misto não exercitava o cenário misto | A Rodada pausa em `DATAS[2]` e retoma com `Codigo.atual` → `f*40`. O teste afirma que `DATAS[:2]` ficam com o código da criação e `DATAS[2:]` com o novo, que o `rodada.yaml` não muda e que o log registra a troca | `test_rodada_orquestrador.py:472-495` |
| m3: `_Execucao.conta_gravada` como opcional com três estados | `_Execucao.abrir(...)` carrega a Conta e a contagem. `conta_gravada`, `contagem` e `uso` são obrigatórios, o `__post_init__` saiu, e a única mutação restante é zerar `conta_gravada` na conferência | `orquestrador.py:477-518`, `:580` |
| m4: contrato e texto | `AvisoDecisao.status: Status`. O docstring de `rodada rodar` agora diz "pausada (limite de uso ou Vault alterado)" | `orquestrador.py:183`, `cli_rodada.py:136` |

Não há problema crítico nem maior. Ficaram três menores, nenhum deles bloqueante: um rótulo impreciso, um
`recontar` final fora do `try` e uma linha antiga no artefato de verificação.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/rodada/orquestrador.py` (743 linhas) | ✅ | m1, m2 |
| `src/mercado/rodada/modelos.py` (233) | ✅ | — |
| `src/mercado/rodada/registro.py` (100) | ✅ | — |
| `src/mercado/rodada/datas.py`, `src/mercado/rodada/compactar.py` | ✅ | — |
| `src/mercado/cli_rodada.py` (218) | ✅ | — |
| `src/mercado/analista/chamar.py` (706) | ✅ | — |
| `src/mercado/analista/isolada.py` (183) | ✅ | — |
| `src/mercado/backtest/persistencia.py` (482) | ✅ | (observação sobre `Procedencia` abaixo) |
| `src/mercado/backtest/rodada.py` (325), `painel.py` (871), `avanco.py`, `sanidade.py` | ✅ | — |
| `src/mercado/arquivos.py` | ✅ | — |
| `src/mercado/cli.py`, `src/mercado/cli_analista.py` | ✅ | — |
| `.gitignore`, `pyproject.toml`, `uv.lock` | ✅ | — |
| `tests/fakes/claude_fake.py`, `tests/fixtures/rodada_analista.py` | ✅ | — |
| `tests/unit/rodada/*`, `tests/integracao/rodada/*` | ✅ | — |
| `tests/unit/test_arquivos.py`, `tests/unit/analista/test_analista_chamar.py`, `tests/unit/backtest/test_sanidade.py`, `tests/integracao/backtest/test_backtest_dashboard.py` | ✅ | — |
| `tasks/prd-analista/5_task_verification.md` | ⚠️ | m3 |
| `tasks/PENDENCIAS.md` | ✅ | (só acréscimos) |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **m1. `_contar` rotula como "retomada divergente" um registro inválido encontrado no meio de uma execução normal**
  - Onde: `orquestrador.py:456-461`, usado por `recontar()` (`:547-548`) depois de cada `decidir` e em `_invalida`
    (`:669`).
  - Na abertura, o rótulo está certo. Mas `recontar()` também roda numa execução que não é retomada (uma `rodar`
    nova, logo depois de `decidir` gravar o registro). Se o registro sair fora do formato ali, a mensagem
    "retomada divergente" engana. Isso contradiz a regra da review 2 de que o prefixo só aparece nas origens que
    são retomada.
  - Correção: dar a `_contar` um parâmetro de prefixo, ou deixar a mensagem neutra (`f"registro de Decisão fora do
    formato: {erro}"`) e acrescentar "retomada divergente" só em `abrir`.
- **m2. O `execucao.recontar()` final está fora do `try` e é redundante**
  - Onde: `orquestrador.py:727`.
  - A contagem já está em dia: `abrir` conta tudo o que está em disco e `_decidir` reconta depois de cada Decisão
    tomada.
  - Se essa releitura levantar `RodadaDivergente`, a exceção sai sem `parar`, e o `estado.json` fica `rodando`
    ("interrompida"), justamente a assimetria que a m1 da review 3 eliminou nos outros caminhos.
  - Correção: apagar a linha. Se for mantida como defesa, levá-la para dentro do `try`, antes do `except
    RodadaDivergente`.
- **m3. Linha desatualizada no artefato de verificação**
  - Onde: `5_task_verification.md:106`.
  - A linha ainda cita `ResumoDecisao.codigo` (`CodigoDecisao`), tipo que a M1 apagou. A linha 131 do mesmo arquivo
    já registra a troca.
  - Correção: trocar para `Codigo`, ou marcar a linha como histórica.

Observação, sem ação nesta tarefa: `persistencia.Procedencia` (o `config.json` do backtest) continua guardando o
mesmo dado como `commit`/`codigo_diff`, e `backtest/rodada.py:256` desempacota a tupla de `procedencia_do_codigo()`.
Agora que `Codigo` mora no mesmo módulo, `Procedencia` poderia conter um `Codigo`. Isso mudaria o formato do
`config.json` e o nome das Rodadas do backtest (`nome_da_rodada` faz hash do config), então fica fora do escopo. Vale
considerar na Tarefa 7, se o relatório for comparar o código do backtest com o das Decisões.

## ✅ Pontos positivos

- A M1 foi resolvida como pedido, apagando complexidade: um tipo e uma conversão a menos, e duas montagens viraram
  `Codigo.atual()`. Agora `ConfigRodada.codigo == ResumoDecisao.codigo` compara por valor, o que a Tarefa 7 precisa.
- `_Execucao.abrir` é um construtor de verdade. O estado em disco é carregado num só lugar, dentro do `try`. Os
  campos não são mais opcionais, não há `__post_init__`, e a única transição mutável está documentada.
- A política de divergência ficou uniforme. Conta corrompida, Conta editada, Ordens editadas, registro truncado e
  Decisão a refazer antes de X levam todos a `invalida`/`divergencia`, e a 2ª `retomar` recusa. Cada caso tem teste,
  e os testes afirmam que o analista não é chamado.
- `_invalidar_na_abertura` preserva a posição da parada anterior (`fase`/`decisao_em`), e o teste confere isso.
- O teste do código misto agora prova o cenário que motivou a mudança: Decisões de duas execuções com códigos
  diferentes, na mesma Rodada.
- Integridade: o scanner roda em toda Decisão, o Vault é reconferido antes de cada `materializar`, o Teste fica
  travado sem `--incluir-teste` e a Conta é conferida byte a byte na retomada.
- Nenhum arquivo passa de 1k linhas. O maior arquivo novo, `orquestrador.py` (743), está dividido em seções coesas.
- `ruff`, `ruff format` e `mypy` estão limpos.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ (ADR 0011; desvios registrados em PENDENCIAS) |
| Qualidade estrutural (thermo-nuclear) | ✅ (sem regressão estrutural, sem duplicação canônica pendente; Approval Bar atendida) |
| Qualidade do código Python | ✅ (m1, m2 menores) |
| Segurança | ✅ (tar com `filter="data"`, id por regex, agente restrito, sem credenciais) |
| Testes | ✅ |

## Verificações executadas

- `uv run ruff check src tests` → `All checks passed!`
- `uv run ruff format --check src tests` → `377 files already formatted`
- `uv run mypy src` → `Success: no issues found in 162 source files`
- `grep -rn "CodigoGravado\|CodigoDecisao" src tests` → nenhum resultado.
- Leitura completa de `rodada/orquestrador.py` e `rodada/registro.py`, do trecho de `Codigo` em
  `backtest/persistencia.py` e do diff dela, dos usos de `codigo` em `analista/{chamar,isolada}.py` e
  `rodada/modelos.py`, do `cli_rodada.py`, dos testes novos da review 3 e do diff de `tasks/PENDENCIAS.md` (só
  acréscimos).
- `uv run pytest -q -p no:cacheprovider`: resultado na seção abaixo.

## Recomendações

1. m2: apagar o `recontar()` final, ou levá-lo para dentro do `try`.
2. m1: deixar neutra a mensagem de `_contar` fora da abertura.
3. m3: atualizar a linha 106 do artefato de verificação.
4. Na Tarefa 7, avaliar se `Procedencia` deve passar a conter um `Codigo`.

## Veredito

**APPROVED.** Não há problema crítico nem maior. Todos os itens da review 3 foram corrigidos, e os que mudam
comportamento têm teste. A Approval Bar thermo-nuclear está atendida:

- nenhuma regressão estrutural;
- nenhuma duplicação de contrato restante;
- nenhum arquivo passa de 1k linhas;
- nenhum ramo ad hoc novo.

Os três menores podem ser tratados depois.

## Resultado da suíte

`uv run pytest -q -p no:cacheprovider` terminou com `6 failed, 2990 passed, 38 deselected in 690.54s`.

As 6 falhas são as mesmas que já existiam no Vault real, da baseline da Tarefa 4 (pendência `[prd-analista #4]`, Lote
`risco-001`) e fora do escopo desta tarefa:

- `tests/integracao/vault/test_vault_materializar_temporal.py`: `test_propriedade_copia_nao_menciona_nota_oculta` e
  `test_vault_real_materializa`;
- `tests/integracao/vault/test_vault_nucleo_real.py`: `test_vault_real_em_cada_data_sem_caso_futuro`, nas datas
  2012-06-15, 2015-06-15, 2020-06-15 e 2026-10-12.

Nenhuma falha em `tests/unit/rodada`, `tests/integracao/rodada`, `tests/unit/analista` ou nos testes do backtest tocados
pela tarefa. São 3 testes passando a mais que na review 3, os novos testes de regressão.
