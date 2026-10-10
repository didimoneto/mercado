# Review: Task 5 - Macro — BCB (SGS e Focus), IBGE, Tesouro Direto e ANBIMA (rodada 4)

**Reviewer**: AI Code Reviewer
**Date**: 2026-10-10
**Task file**: 5_task.md
**Status**: APPROVED

## Resumo

A rodada 3 aprovou com quatro menores (m1–m4). Conferi as correções no código e nos testes e reli o contexto
completo dos módulos novos da task (`copias.py`, `bcb.py`, `ibge.py`, `anbima_ettj.py`) e das alterações em
`fontes/__init__.py`, `raw/http.py`, `regras/liberacao.py`, `pit/base_em.py`:

- **m1 (pendência desatualizada)**: resolvido. `tasks/PENDENCIAS.md` ganhou um item de correção (append) que
  aponta `ResumoMacro.erros_de_fonte` / `tabelas_nao_regravadas` e descreve a regra nova do ano fechado do BCB.
- **m2 (`IbgeFonte._ler` com união)**: resolvido. `_ler` saiu; o `valida` de `_copias` é um despachante local
  para `_calendario` / `_sidra`, ambos tipados.
- **m3 (`Lidos` com `sha256 None`)**: resolvido. `Lidos.ler` levanta `ValueError` sem sha256 e a chave é
  `tuple[Path, str]`; teste `test_lidos_recusa_bruto_sem_sha256`.
- **m4 (ano fechado do BCB `ok` e ilegível)**: resolvido pela mesma regra da ANBIMA. `pendentes_anuais` calcula
  as cópias válidas (`anos_que_valem(..., reserva=False)`) e, se o ano fechado tem `ok` mas nenhuma cópia
  **definitiva** válida, pede `<chave>/<ano>-<ano>_AAAA-MM-DD.json` (mesma URL), uma por carga diária.
  `Copia.definitiva(ano)` (`dia is None or (dia − JANELA_RELEITURA).year > ano`) é exatamente a regra de
  fechamento de `janelas`, por isso as cópias abertas antigas com o mesmo formato de nome (de quando o ano ainda
  estava aberto) nunca contam como definitivas — conferi esse caso à mão. A ruim fica no disco; a datada vale
  no lugar dela em `disponiveis`.

Suíte verde (1159 passed), ruff e mypy limpos, nenhum módulo acima de 1000 linhas (maior da task: `ibge.py`,
357; `bcb.py`, 353). A integridade ponto-no-tempo segue correta. Não há problema crítico nem maior; ficam dois
menores locais em `pendentes_anuais`. A Approval Bar thermo-nuclear está atendida: a correção de m4 reaproveitou
`anos_que_valem`/`copias_que_valem` (escolha única de cópia) em vez de criar outro caminho de validação, e a
regra "definitiva" se apoia na mesma constante (`JANELA_RELEITURA`) que define o fechamento do ano.

## Arquivos revisados

| Arquivo | Status | Problemas |
|---|---|---|
| `src/mercado/fontes/copias.py` (novo, 283) | ✅ | m1, m2 |
| `src/mercado/fontes/bcb.py` (novo, 353) | ✅ | — |
| `src/mercado/fontes/ibge.py` (novo, 357) | ✅ | — |
| `src/mercado/fontes/tesouro.py` (novo, 150) | ✅ | — |
| `src/mercado/fontes/anbima_ettj.py` (novo, 246) | ✅ | — |
| `src/mercado/fontes/macro.py` (novo, 156) | ✅ | — |
| `src/mercado/fontes/formato_macro.py` (novo, 109) | ✅ | — |
| `src/mercado/fontes/__init__.py`, `src/mercado/raw/http.py` | ✅ | — |
| `src/mercado/regras/liberacao.py`, `src/mercado/pit/base_em.py` | ✅ | — |
| `src/mercado/tabelas/{schemas,registro}.py` | ✅ | — |
| `tests/fakes/{armazem_falso,macro_fixtures}.py` | ✅ | — |
| `tests/unit/fontes/test_*.py`, `tests/unit/{raw,pit,regras,tabelas}/…`, `tests/integracao/test_{macro_pit,anti_lookahead}.py`, `tests/rede/test_macro_rede.py` | ✅ | m2 |
| `docs/fontes-de-dados.md`, `techspec.md`, `pyproject.toml`, `tasks/PENDENCIAS.md` | ✅ | — |

## Problemas encontrados

### 🔴 Críticos

Nenhum.

### 🟡 Maiores

Nenhum.

### 🟢 Menores

- **m1 — `pendentes_anuais` reatribui `nome`/`datado` no meio do laço e finge uma janela aberta.**
  `src/mercado/fontes/copias.py:133-140`: o ramo do ano fechado ilegível troca `nome, datado` e monta
  `Janela(janela.inicio, janela.fim, aberta=True)` só para obter o nome, e o `if` final passa a servir a três
  casos diferentes (fechado sem `ok`, fechado ilegível, janela aberta). Funciona, mas é mais difícil de ler que
  a versão da ANBIMA (`anbima_ettj.py:194-206`), que implementa a **mesma** política ("sem cópia válida: pede
  de novo como datada, uma por dia") com uma flag `de_novo` explícita. *Correção*: escrever o laço como a
  ANBIMA, sem mutação:

  ```python
  for janela in janelas(desde, ate):
      endereco, nome = url(chave, janela), janela.nome(chave)
      if janela.aberta:
          de_novo = True
      elif (chave, janela.inicio) in definitivos:
          continue
      else:
          de_novo = armazem.tem_ok(fonte, endereco, nome)
          if de_novo:
              nome = Janela.nome_substituta(chave, janela.inicio)  # `<chave>/<ano>-<ano>.json`
      if not armazem.tem_ok(fonte, endereco, nome, datado=de_novo):
          itens.append(ItemDownload(fonte, endereco, nome, datado=de_novo))
  ```

  ou, melhor, extrair para `copias.py` um helper único `pedido_de_novo(armazem, fonte, url, nome, nome_datado)`
  usado pelo BCB e pela ANBIMA, para que a política de repetição viva num lugar só.

- **m2 — Falta o teste "a datada de hoje também é ilegível".** `tests/unit/fontes/test_copias.py:186`
  cobre ruim → datada boa → resolvido, mas não o caso em que a cópia de reposição de hoje também vem ruim: ela
  não deve ser pedida de novo no mesmo dia (`tem_ok(..., datado=True)`) e deve voltar a ser pedida no dia
  seguinte. É a garantia de "uma por carga diária" que a docstring e a pendência prometem. *Correção*: no mesmo
  teste (ou num novo), baixar a datada com `b"ruim"`, conferir `pendentes(m) == []` no mesmo dia e
  `("a/2024-2024.json", True)` de volta após avançar o relógio um dia.

## ✅ Pontos positivos

- m4 foi resolvido pela regra certa ("pendente = sem cópia definitiva válida"), sem novo caminho de validação:
  `pendentes_anuais` reusa `anos_que_valem(reserva=False)` e o `Lidos` da instância evita parse duplo entre
  `pendentes`, `disponiveis` e `normalizar`.
- `Copia.definitiva` reaproveita `JANELA_RELEITURA`: a regra de "valor que não muda mais" e a de "ano
  fechado" são a mesma expressão, então não há janela de inconsistência entre elas.
- Ano fechado sem nenhum `ok` continua pedindo a cópia única (uma aberta antiga válida não basta), e a cópia
  ruim fica no disco para análise.
- `Lidos` agora tem invariante explícito (sha256 obrigatório) e o IBGE perdeu a união sem tipo útil.
- Integridade: liberação só por `regras/liberacao.py`, meta Selic cortada pelo dia da cópia (a reposição de
  ano fechado não afeta, pois `ler_sgs` recusa datas fora do ano), IPCA pelo calendário do IBGE,
  `BaseEm.macro` pela porta única; anti-lookahead cobre as tabelas macro.

## Conformidade

| Critério | Status |
|---|---|
| Integridade da avaliação (ponto-no-tempo, Splits) | ✅ |
| Techspec e ADRs | ✅ (desvios documentados e registrados em PENDENCIAS; techspec atualizada com a reposição do ano fechado) |
| Qualidade estrutural (thermo-nuclear) | ✅ (m1 menor, local) |
| Qualidade do código Python | ✅ |
| Segurança | ✅ |
| Testes | ✅ (m2 menor) |

## Verificações executadas

- `uv run pytest -q` → `1159 passed, 12 deselected in 140.86s`
- `uv run ruff check .` → `All checks passed!`
- `uv run mypy src` → `Success: no issues found in 47 source files`
- `wc -l src/mercado/fontes/*.py`: nenhum acima de 1000 linhas.
- Leitura completa de `copias.py`, `bcb.py`, trechos de `ibge.py` (`_copias`, `_calendario`, `_sidra`) e de
  `anbima_ettj.pendentes`; `Armazem.tem_ok`/`_datar`; testes novos de `test_copias.py`; diff de
  `tasks/PENDENCIAS.md` e da techspec.
- Conferência manual de `Copia.definitiva` contra cópias abertas antigas com o nome `<ano>-<ano>_<dia>`
  (todas têm `(dia − 60 d).year ≤ ano`, logo não definitivas).
- `-m llm` não executado; `-m rede` não reexecutado (a verificação da task registra 5 passed).

## Recomendações

1. m1: alinhar `pendentes_anuais` à forma da ANBIMA (ou extrair o helper comum de "pedido de novo").
2. m2: acrescentar o teste da reposição ilegível no mesmo dia / dia seguinte.
3. Na 8.0, manter o check "cópia `ok` que não passa no parse" (já registrado em PENDENCIAS).

## Veredito

**APPROVED.** Os quatro menores da rodada 3 foram corrigidos e testados, a suíte está verde, a integridade
ponto-no-tempo está preservada e a Approval Bar thermo-nuclear está atendida. Restam dois menores locais, sem
impacto estrutural nem de comportamento.
