# Verification Report — Task 2

## Pre-Change Signal
- Etapa 0: Nenhum conflito detectado entre PRD, techspec e ADRs (o exemplo de `permitidos.yaml` em nota de regra é redundante, não contraditório: o `2_task.md` fixa regra = só tickers). Dependência 1.0 está `completed`.
- git diff --stat baseline: árvore limpa (`git status --short` vazio; HEAD `b74012e`, Tarefa 1.0).
- Test baseline: 563 tests, 563 passing, 0 failing (1 deselected, marcador `rede`).

## Execution Checklist
- [x] 2.1 Estrutura `Problema` compartilhada — `src/mercado/problemas.py` (`Severidade` crítico/alerta/informativo como no `dados-b3`, `Problema(severidade, check, onde, descricao, trecho)`, `tem_critico`, `formatar_texto`, `formatar_markdown`)
- [x] 2.2 Um teste por check (Vault mínimo defeituoso e limpo) + implementação — `tests/unit/vault/test_vault_integridade.py` (68 testes), `src/mercado/vault/integridade.py`
- [x] 2.3 Lista de permitidos com testes (exceção respeitada; fora da lista continua erro; restrição por nota; arquivo inválido) — `knowledge/_config/permitidos.yaml`
- [x] 2.4 Comando CLI e relatório com testes — `mercado vault integridade [--incluir-staging] [--vault] [--relatorio]`, `tests/integracao/vault/test_vault_integridade_cli.py`
- [x] 2.5 Teste de integração: Vault real da tarefa 1 passa sem erros (`test_vault_real_esta_integro`, `test_cli_no_vault_real_sai_com_0`)
- [x] 2.6 Rodar todos os testes (653 passed)
- [x] Critério: cada problema do RF-20 detectado com o trecho correto (`test_fixture_defeituosa_acha_cada_problema_com_o_trecho`: 11 problemas plantados, todos com `onde/check/trecho` exatos)
- [x] Critério: conceito com "em 2015" é erro (`test_ano_em_nota_atemporal`); regra com "Lei 11.033/2004" não é (`test_regra_pode_ter_anos`, fixture `limpo/tributacao/aliquota-swing-trade.md`)
- [x] Critério: Vault real limpo retorna código 0 (`uv run mercado vault integridade` → `nenhum problema`, exit 0)
- [x] Testes de unidade: cada check e a lista de permitidos
- [x] Testes de integração: comando sobre fixture defeituosa (exit 1) e sobre o Vault real (exit 0)
- [x] Req: `Problema(severidade, nota, descricao, trecho)` em módulo compartilhado (campo `onde` = caminho da nota; `check` acrescentado)
- [x] Req: links quebrados; frontmatter ausente/inválido; órfãs (exceto mapas); duplicados; sem fonte (exceto moc, diario, licao); aprovada→não aprovada; caso sem `data_conhecimento`
- [x] Req: temporais — conceito, setor e lição sem anos nem tickers; regra sem tickers; ignora código e frontmatter; exceções em `knowledge/_config/permitidos.yaml`
- [x] Req: relatório no terminal (e markdown opcional via `--relatorio`) com o trecho exato
- [x] Req: `mercado vault integridade [--incluir-staging]` — 0 sem erros, 1 com erros
- [x] Etapa 4b: sem acesso a dados de mercado, sem rede, sem credenciais, sem relógio do sistema nos artefatos (relatório determinístico)
- [x] Qualidade: `uv run ruff check src tests` (All checks passed), `uv run mypy` (Success: no issues found in 30 source files)

## Verification
VERIFICATION REPORT
-------------------
Claim: Integridade do Vault (RF-20/RF-21) implementada com testes; suíte inteira verde; Vault real íntegro.
Command: `uv run pytest -q` ; `uv run mercado vault integridade` ; `uv run mercado vault integridade --vault tests/fixtures/vault/defeituoso`
Exit code: 0 ; 0 ; 1 (esperado: fixture defeituosa)
Output summary: `653 passed, 1 deselected in 80.07s` (baseline 563 → +90 testes, 0 falhas) ; `nenhum problema` ; 11 problemas críticos listados com trecho
Verdict: PASS

---

# Verification Report — Task 2 (correções da review thermo-nuclear, 2026-10-09)

## Itens aplicados
- [x] (major) Alias de link para Caso conta nos temporais; só o alvo `[[caso#seção` é isento — `test_link_para_caso_isenta_so_o_nome_e_o_alias_conta`, `test_ticker_no_alias_de_link_para_caso_conta` (4 tipos), `test_nome_e_secao_do_caso_sem_alias_sao_ignorados`
- [x] URLs e data de consulta isentas só em `## Fontes` — `test_temporal_ignora_codigo_frontmatter_e_urls_e_data_de_consulta_na_secao_fontes`, `test_url_e_data_de_consulta_fora_da_secao_fontes_contam`, `test_secao_fontes_dentro_de_codigo_nao_abre_secao`
- [x] Erros do schema com tipo (`ErroDeCampo`) e classificação por tabela; removidos pré-check, `campos_com_dono` e `TIPOS_COM_FONTES`; `fontes:` em branco em moc/licao vira `()` (`FontesOpcionais`), sem falso `sem-fonte` — `test_tipos_dispensados_de_fonte[*-em-branco]`, `test_fontes_obrigatorio_so_nos_tipos_com_fontes`, `test_tipo_do_erro_distingue_campo_em_branco_de_valor_errado`, `test_erro_de_leitura_tem_tipo_leitura`, `test_caso_com_data_de_conhecimento_em_branco_gera_um_problema`, `test_caso_com_data_de_conhecimento_invalida_e_problema_de_frontmatter`
- [x] `_anexos` usa `nota.no_vault` com `incluir_staging` — `test_anexo_do_staging_so_vale_com_incluir_staging`, `test_arquivo_fora_do_vault_nao_e_anexo` (4 pastas)
- [x] `VAULT_PADRAO` movido para `mercado.config`
- [x] `RegraTemporal`/`REGRAS_TEMPORAIS` no módulo; `ANO` e `TICKER` públicos
- [x] Check `permitido-sem-nota` — `test_permitido_restrito_a_nota_inexistente`, `test_permitido_de_nota_do_staging_so_vale_com_incluir_staging`
- [x] CLI captura `OSError` — `test_cli_nota_sem_permissao_de_leitura_sai_com_1`
- [x] Docstrings de `integridade.py`/`schema.py`/`nota.py` e comentários de `knowledge/_modelos/*.md` atualizados

## Verification
VERIFICATION REPORT
-------------------
Claim: Todas as 8 correções da review aplicadas com testes; suíte inteira verde; Vault real íntegro; fixture defeituosa inalterada.
Command: `uv run ruff check src tests` ; `uv run mypy` ; `uv run pytest -q` ; `uv run mercado vault integridade` ; `uv run mercado vault integridade --vault tests/fixtures/vault/defeituoso`
Exit code: 0 ; 0 ; 0 ; 0 ; 1 (esperado)
Output summary: `All checks passed!` ; `Success: no issues found in 30 source files` ; `682 passed, 1 deselected in 117.23s` (653 → 682, 0 falhas) ; `nenhum problema` ; `11 problemas: 11 critico`
Verdict: PASS

---

# Verification Report — Task 2 (correções da 2ª review thermo-nuclear, 2026-10-09)

## Itens aplicados
- [x] (minor) `--relatorio` que não pode ser gravado sai com `erro: ...` (sem traceback), código 1 — `test_cli_relatorio_que_nao_pode_ser_gravado_sai_com_1_e_erro`; reproduzido manualmente com `--relatorio /proc/x/r.md` → `erro: [Errno 2] ...`, exit 1
- [x] (minor) Só o nome do Caso (`[[nome`) é isento; a seção conta como o alias (`_fim_do_nome`) — `test_secao_do_caso_sem_alias_conta`, `test_ticker_na_secao_de_link_para_caso_conta` (4 tipos), `test_nome_do_caso_e_ignorado_com_secao_e_embed`; docstring e `_modelos/*.md` atualizados
- [x] (minor) `checar` recebe `anexos: frozenset[str]` (de `listar_anexos`, público) em vez de `incluir_staging` — `test_checar_aceita_so_os_anexos_recebidos`; testes de staging de anexos seguem verdes via `checar_vault`/`rodar`

## Verification
VERIFICATION REPORT
-------------------
Claim: As 3 correções da 2ª review aplicadas com testes; suíte inteira verde; Vault real íntegro.
Command: `uv run ruff check src tests` ; `uv run mypy` ; `uv run pytest -q` ; `uv run mercado vault integridade` ; `uv run mercado vault integridade --relatorio /proc/x/r.md`
Exit code: 0 ; 0 ; 0 ; 0 ; 1 (esperado)
Output summary: `All checks passed!` ; `Success: no issues found in 30 source files` ; `689 passed, 1 deselected in 115.65s` (682 → 689, 0 falhas) ; `nenhum problema` ; `erro: [Errno 2] No such file or directory: '/proc/x'`
Verdict: PASS

---

# Verification Report — Task 2 (correções da 3ª review thermo-nuclear, 2026-10-09)

## Itens aplicados
- [x] (minor) `checar(notas, *, raiz, anexos: frozenset[str], permitidos=())`: `anexos` virou keyword obrigatório (sem default), para que quem chama `checar` direto (ex.: Tarefa 5.0) não ganhe `link-quebrado` falso em todo embed por esquecer o argumento — `test_checar_aceita_so_os_anexos_recebidos` agora passa `anexos=frozenset()` explicitamente
- [x] (minor) Docstring do módulo `integridade.py`: removida a linha em branco antes de `- permitido-sem-nota`; os nove checks formam uma lista só

## Verification
VERIFICATION REPORT
-------------------
Claim: As 2 correções da 3ª review aplicadas; suíte inteira verde; Vault real íntegro.
Command: `uv run ruff check src tests` ; `uv run ruff format --check src/mercado/vault tests/unit/vault` ; `uv run mypy` ; `uv run pytest -q` ; `uv run mercado vault integridade`
Exit code: 0 ; 0 ; 0 ; 0 ; 0
Output summary: `All checks passed!` ; `7 files already formatted` ; `Success: no issues found in 30 source files` ; `689 passed, 1 deselected in 117.05s` (689 → 689, 0 falhas) ; `nenhum problema`
Verdict: PASS
