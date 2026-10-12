# Memoria Compartilhada do Workflow

Manter apenas contexto duravel e cross-task. Nao duplicar fatos obvios do repositorio, PRD ou git.

## Estado Atual
- Tarefa 1.0 concluída (2026-10-11): `mercado.snapshot.{tecnicos,conta,formato,gerar,vazamento,isolado}`, base
  sintética `tests/fixtures/base_sintetica/` (com `com_canarios`), CLI `mercado analista snapshot`,
  `vault.materializar.termos_ocultos`. Base real ainda não apta: Snapshots reais só com `--permitir-nao-apta`.

## Decisoes Compartilhadas
- Snapshot: `gerar_snapshot(d, BaseEm(d), ContaView, "1", destino) -> Manifesto` (destino novo ou vazio; gravação
  atômica). Datas > D só as conhecidas em D, listadas em `Manifesto.datas_futuras`; o scanner as recebe em
  `datas_permitidas`. Nada da carga (id, datas da carga) entra no Snapshot.
- `ContaView` é a única forma da Conta chegar ao Snapshot: `conta_view(conta, d, precos_fechamento, cfg, pregoes=,
  teses={id_tese: texto})`; `id_posicao` = `id_tese` (é o id que a Decisão revisa).
- Números no Snapshot com ponto decimal e sem milhar; datas ISO; tokens ≈ chars/3 (orçamento resumo 8000, detalhe 3000).

## Aprendizados Compartilhados
- Base sintética do PRD: `from fixtures import base_sintetica as s` (`s.quadros()`, `s.gravar(dir, tabelas)`,
  `s.com_canarios(quadros, depois_de=D)`, `s.CANARIOS`, `s.PREGOES` = 2011 + brinquedo). Textos/ids de teste não podem
  conter "canario". Canários bons: o Snapshot de D sobre a base com canários é byte a byte igual ao da base limpa.
- Base real: `empresas` (FCA) só desde 2018 → antes disso, sem setor, fundamentos e Eventos no Snapshot.
- Context7 indisponível nas sessões autônomas: APIs conferidas por introspecção.

## Riscos Abertos

## Handoffs
- Tarefa 1 → 2: opções entram como `opcoes/<objeto>.md` em `snapshot.gerar._renderizar` (+ vencimentos das séries
  mostradas em `_datas_futuras`, mesmo orçamento de 3000 tokens).
- Tarefa 1 → 4/5: scanner da Rodada = `escanear(ws/snapshot, d, notas_ocultas=termos_ocultos(vault, d),
  datas_permitidas=[x.data for x in manifesto.datas_futuras])`; ocorrência → Rodada `invalida`.
- Tarefa 1 → 6: `Manifesto.modo` só aceita "nomeado"; o anonimizado não pode usar `datas_futuras` (qualquer data
  absoluta é vazamento lá).
