# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída (2026-10-11): `mercado.snapshot.{tecnicos,conta,formato,gerar,vazamento,isolado}`, base
  sintética `tests/fixtures/base_sintetica/` (com `com_canarios`), CLI `mercado analista snapshot`,
  `vault.materializar.termos_ocultos`. Base real ainda não apta: Snapshots reais só com `--permitir-nao-apta`.
- Tarefa 2.0 concluída (2026-10-11): `snapshot.opcoes` (análise pura), `snapshot.opcoes_md` (render),
  `leitura.ler_opcoes` → `Dados.opcoes`; `opcoes/<OBJETO>.md` para todo objeto de opções do Universo e `## Opções` no
  resumo.
- Tarefa 3.0 concluída (2026-10-12): `mercado.analista.{decisao,regras,conversao,render}`, `schemas/decisao.v1.json`
  (regenerar com `uv run python -m mercado.analista.decisao`).

## Decisoes Compartilhadas
- Snapshot: `gerar_snapshot(d, BaseEm(d), ContaView, "1", destino) -> Manifesto` (destino novo ou vazio; gravação
  atômica). Datas > D só as conhecidas em D, listadas em `Manifesto.datas_futuras`; o scanner as recebe em
  `datas_permitidas`. Nada da carga (id, datas da carga) entra no Snapshot.
- `ContaView` é a única forma da Conta chegar ao Snapshot: `conta_view(conta, d, precos_fechamento, cfg, pregoes=,
  teses={id_tese: texto})`; `id_posicao` = `id_tese` (é o id que a Decisão revisa).
- Números no Snapshot com ponto decimal e sem milhar; datas ISO; tokens ≈ chars/3 (orçamento resumo 8000, detalhe 3000).

- Decisão: `v = validar(bruto, ctx, anon)` (porta única em `analista.regras`: schema → `Desanonimizador.desfazer`
  do modo anonimizado → regras de D; `v.decisao` é a Decisão real, `v.ctx` o contexto usado, `v.mensagem()` os erros
  para a nova tentativa) e `ordens = para_ordens(v)` (`analista.conversao`; converte no `v.ctx`, sem revalidar; tudo
  ou nada, `DecisaoInvalida`). `ContextoDecisao` (Conta + Universo + preço/série/prêmio de D + `cfg`) e
  `contexto_do_pregao` ficam em `analista.regras`; na Rodada, `contexto_do_pregao(motor.painel.em(t),
  conta_view(...), cfg)` (o mesmo `CfgBacktest` da Versão; o contexto recusa `ContaView` de outras Regras,
  `RiscoView.das_regras`). As regras usam as funções do motor (`risco`, `risco_opcoes`, `estruturas`) e as ações
  travadas por venda coberta vêm de `Conta.acoes_cobertas` (gravadas em `PosicaoView.acoes_cobertas`): mudar uma
  regra do motor muda a validação junto.
- `id_tese` das novas = `f"{D}-{n}-{ativo}"` (determinístico; leva data e ticker: remapear no anonimizado). Revisões
  usam `id_tese = id_posicao`; o texto da Ordem é a Tese (nova) ou a justificativa (revisão).

## Aprendizados Compartilhados
- Base sintética do PRD: `from fixtures import base_sintetica as s` (`s.quadros()`, `s.gravar(dir, tabelas)`,
  `s.com_canarios(quadros, depois_de=D)`, `s.CANARIOS`, `s.PREGOES` = 2011 + brinquedo). Textos/ids de teste não podem
  conter "canario". Canários bons: o Snapshot de D sobre a base com canários é byte a byte igual ao da base limpa.
- Base real: `empresas` (FCA) só desde 2018 → antes disso, sem setor, fundamentos e Eventos no Snapshot.
- Context7 indisponível nas sessões autônomas: APIs conferidas por introspecção.
- Sem calendário futuro no Snapshot: `config/feriados.yaml` só cobre 2025–2027, então `Calendario` não projeta datas
  históricas. Prazos de opções em pregões vêm de `opcoes_gregas.du_venc` (do pregão do cálculo) menos os pregões até D.
- Base sintética com opções ricas: `s.com_cadeia_ampla(s.quadros())`, `s.D_CADEIA`; o teste de canários roda sobre ela
  (canário de opção `s.CANARIO_SERIE`). Basenames de teste precisam ser únicos entre `unit/` e `integracao/`.

## Riscos Abertos
- Scanner trata nomes de notas em staging (`knowledge/_lotes/`) como ocultos em toda D: palavras genéricas (delta,
  gama, theta, vega, rho...) em qualquer texto do Snapshot invalidam a Rodada. O Snapshot evita (Δ Γ Θ ν); pendência
  com o usuário sobre restringir a Casos (PRD RF-26).

## Handoffs
- Tarefa 3 → 4/5/6: ver `memory/task_3.md` "Pronto para Proxima Execucao" (mensagem da nova tentativa =
  `Validacao.mensagem()`; gancho `Desanonimizador.desfazer(Decisao)`; validar fora do motor ainda sem construtor de
  contexto a partir do Snapshot/BaseEm).
- Tarefa 2 → 3/4: as séries citáveis na Decisão são as de `opcoes/<OBJ>.md`; locais novos do scanner:
  `resumo.md`/`## Opções` (vencimentos) e `opcoes/<TICKER>.md`/`secoes.DIVIDENDOS_OPCOES` (proventos).
- Tarefa 2 → 6: `OpcoesObjeto`/`Vencimento` já trazem prazo em pregões e moneyness; o anonimizado precisa trocar as
  datas absolutas (vencimentos, data-com/ex, data do fechamento) e os preços/strikes absolutos de `opcoes/<OBJ>.md`.
- Tarefa 1 → 2: opções entram como `opcoes/<objeto>.md` em `snapshot.gerar._renderizar` (+ vencimentos das séries
  mostradas em `_datas_futuras`, mesmo orçamento de 3000 tokens).
- Tarefa 1 → 4/5: scanner da Rodada = `escanear(ws/snapshot, d, notas_ocultas=termos_ocultos(vault, d),
  datas_permitidas=[x.data for x in manifesto.datas_futuras])`; ocorrência → Rodada `invalida`.
- Tarefa 1 → 6: `Manifesto.modo` só aceita "nomeado"; o anonimizado não pode usar `datas_futuras` (qualquer data
  absoluta é vazamento lá).
