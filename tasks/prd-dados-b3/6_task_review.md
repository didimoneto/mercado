# Review: Task 6 - CVM — cadastro, demonstrações com versões originais, Eventos, capital e indicadores (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-10
**Task file**: 6_task.md
**Status**: APPROVED WITH OBSERVATIONS

## Resumo

A rodada 4 confere as correções dos quatro menores da rodada 3. Os quatro foram resolvidos como proposto:

- No `indicadores.sql`, o CTE `capital_escalado` decide a herança no join (`h` só casa quando `u.escala_qtd IS NULL`). Os `CASE` repetidos sumiram.
- Uma escala herdada leva a qualidade do indicador a `aproximado`, e há teste para isso.
- A techspec descreve a herança da escala.
- O diagnóstico de um ano (`DiagnosticoDemonstracoes`) só soma no resumo depois que a partição é gravada. Um teste de regressão força a falha da escrita.

Suíte, ruff e mypy estão limpos. Não há problema crítico nem maior, e a Approval Bar thermo-nuclear está atendida. Restam três observações menores.

## Itens da rodada 3

| # | Item | Situação |
|---|---|---|
| 1 | 🟢 O CTE `acoes` repetia `coalesce`/`CASE` | ✅ `capital_escalado` (`indicadores.sql` 155–169) com o join condicionado e `greatest`/`coalesce`; `acoes` (171–177) só multiplica |
| 2 | 🟢 Uma escala herdada não aparecia na qualidade | ✅ `codigo_qualidade = greatest(u, CASE WHEN h.cnpj IS NOT NULL THEN 'aproximado')`; asserts em `test_escala_desconhecida_herda_a_do_capital_liberado_da_companhia` e `test_escala_herdada_so_depois_da_liberacao_do_documento_que_a_informa`; nota em PENDENCIAS |
| 3 | 🟢 A techspec não citava a herança | ✅ `techspec.md`, item "Indicadores" (linha 149) |
| 4 | 🟢 Os contadores eram somados antes da gravação | ✅ `DiagnosticoDemonstracoes` + `ResumoDemonstracoes.somar`; `_regravar_ano` devolve `bool`; `test_cvm_pit.py::test_ano_que_falha_na_escrita_nao_entra_nos_contadores` |

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| src/mercado/fontes/cvm.py | novo (alterado nesta rodada) | 🟢 item 1 |
| src/mercado/derivados/indicadores.sql | novo (alterado nesta rodada) | 🟢 item 2 |
| tests/unit/pit/test_indicadores.py, tests/integracao/test_cvm_pit.py | novos (alterados nesta rodada) | ok |
| tasks/prd-dados-b3/techspec.md | alterado | ok |
| tasks/PENDENCIAS.md | alterado | 🟢 item 3 |
| demais arquivos da task (fontes/cvm_*.py, regras/{fundamentos,liberacao}.py, pit/base_em.py, tabelas/*, raw/*, fixtures, testes) | sem mudança desde a rodada 3 | ok (revisados nas rodadas 1–3) |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

1. **O formato do diagnóstico está declarado duas vezes, e `somar` conhece os campos internos dos sub-resumos** (`src/mercado/fontes/cvm.py`, 57–86). `ResumoDemonstracoes` repete os três campos de `DiagnosticoDemonstracoes` (`versoes`, `csv`, `versoes_revisadas`), com o mesmo comentário. `somar` percorre à mão os campos de `ResumoVersoes` (`lidas`, `erros`, `contas_repetidas`) e de `ResumoCsvCvm` (`sem_indice`, `contas_repetidas`). Se alguém incluir um contador novo em `ResumoVersoes` ou `ResumoCsvCvm`, ele nunca chega ao resumo da carga, e nenhum erro aparece. Correção: declarar os campos uma vez só e deixar cada resumo somar a si mesmo.
   ```python
   @dataclass
   class ResumoVersoes:
       ...
       def somar(self, outro: ResumoVersoes) -> None:
           self.lidas += outro.lidas
           self.erros.update(outro.erros)
           self.contas_repetidas += outro.contas_repetidas

   # ResumoCsvCvm.somar idem; DiagnosticoDemonstracoes.somar(outro) chama os dois e soma versoes_revisadas

   @dataclass
   class ResumoDemonstracoes(ResumoCargaCvm, DiagnosticoDemonstracoes):
       falhas_versoes: list[ResultadoDownload] = field(default_factory=list)
       baixadas_versoes: int = 0
   ```
   Assim `resumo.somar(diagnostico)` é herdado, e a API da 8.0 continua a mesma (`resumo.versoes`, `resumo.csv`, `resumo.versoes_revisadas`).

2. **Um literal de qualidade no SQL pode desligar a marca sem nenhum erro** (`indicadores.sql`, 165). O código usa `list_position($qualidades, 'aproximado')`, mas o resto do SQL recebe os valores de domínio como parâmetro. Se o valor mudar em `QUALIDADES`, `list_position` devolve NULL. O `greatest` ignora o NULL, e a herança volta a sair `original`. Hoje há teste que pegaria isso, mas o casamento com `QUALIDADES` deve ser estrutural, e não depender desse teste. Correção, uma de duas:
   - usar o pior código, `len($qualidades)` (a ordem de `QUALIDADES` já é da melhor para a pior);
   - criar `qualidade_inferida = QUALIDADES[-1]` em `parametros_indicadores()` (`test_parametros_sao_exatamente_os_que_o_sql_usa` já cobre o casamento).

3. **Os números do item do capital em PENDENCIAS estão superados** (`tasks/PENDENCIAS.md`, item "Composição do capital só nos ZIPs…"). O texto principal ainda diz que a escala é "herdada do documento anterior da companhia; ainda ficam 10% sem escala". As notas explicam o mecanismo novo, mas o número ficou para trás: a memória da task diz que ~27% do capital real não tem escala própria e herda na consulta, saindo `aproximado`. O usuário vai decidir FRE × ENET com esse número. Correção: acrescentar à nota da 3ª review "na base real ~27% do capital fica sem escala própria (herda na consulta, `aproximado`); a fração que fica sem nenhuma escala liberada até D não foi medida".

## ✅ Pontos positivos

- `capital_escalado` resolve a herança com um único join condicionado: `coalesce`/`greatest` não precisam de ramos. A qualidade, as datas e a escala saem da mesma decisão.
- O diagnóstico do ano só entra no resumo depois que a partição é gravada, e `_regravar_ano` ficou com um único caminho de sucesso e de erro. O teste de regressão usa o mesmo `OSError` que o caminho real.
- Os dois testes de escala conferem a qualidade `aproximado` e as datas do documento doador, inclusive no cenário da reapresentação tardia.
- Nenhum arquivo passa de 1.000 linhas (o maior é `cvm_versoes.py`, com 650; `cvm.py` tem 230). As regras de mercado continuam em `mercado.regras`.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ |
| Qualidade estrutural (thermo-nuclear) | ✅ (itens 1 e 2, menores) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ✅ |

## Verificações executadas

- `uv run pytest -q` → **1274 passed, 13 deselected** em 202 s
- `uv run ruff check .` → All checks passed!
- `uv run mypy src` → Success: no issues found in 54 source files
- DuckDB: `greatest(1, CASE WHEN false THEN 3 END)` = 1 e `greatest(NULL, NULL)` = NULL. Isso confirma o comportamento do `codigo_qualidade` sem herança e o risco do item 2.
- Testes `-m llm`/`-m rede` não rodados.

## Recomendações

1. Os itens 1 e 2 são baratos e tiram duas fontes de erro silencioso: fazer já.
2. Item 3: atualizar o número na pendência do capital antes de o usuário decidir FRE × ENET.

## Veredito

**APPROVED WITH OBSERVATIONS.** Os quatro menores da rodada 3 foram corrigidos e têm teste. Não há problemas críticos nem maiores, e a Approval Bar thermo-nuclear está atendida. Restam três observações menores.
