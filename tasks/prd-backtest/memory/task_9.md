# Memoria da Tarefa: task_9.md

## Snapshot do Objetivo
O mesmo motor avança uma Conta simulada persistida um pregão por vez (RF-38, Paper trading), com as duas fases
públicas do ADR 0011, idempotente no mesmo pregão e com artefatos idênticos aos de uma Rodada contínua.

## Decisoes Importantes
(Desenho atual, rodada 2 da review; o histórico da rodada 1 ficou só em "Correções da review" abaixo.)
- **`Motor.avancar(t, ordens)`** (assinatura com `t` explícito, como a 9_task; techspec reconciliada) =
  `executar(plano(estado, ordens, t, ...))`. As fases ficam num lugar só: `estado.plano(estado, ordens, pregao,
  seguinte) -> Plano(pregao, feito)` sobre `EstadoMotor.fase` (derivada de `ultimo_fechamento`/
  `ultimo_recebimento`). Idempotente: `t` completo + mesmas Ordens = "nada"; outras → `OrdensDivergentes`. O hash
  das Ordens recebidas fica em `EstadoMotor.ordens_do_ultimo_recebimento` (`estado.hash_das_ordens`).
  `PregaoForaDeOrdem`, `OrdensDivergentes`, `OrdensDeVariosPregoes`, `Feito`, `Plano` moram em `backtest/estado.py`.
- **`backtest/estado.py`**: `EstadoMotor` **mutável e compartilhado**: é o objeto que o `Motor` (em `_estado`, com
  propriedades `cfg`/`conta`/`capital_inicial`/`ordens_recebidas`) e o `OrquestradorOpcoes(estado, ...)` mudam no
  lugar (`estado.encerramentos_opcoes`, `marcacoes_por_modelo`); o que só vive dentro de um pregão fica em
  `motor._Pregao` (transitório). Sem valores padrão (campo faltando no JSON é recusado); `EstadoMotor.inicial(cfg,
  conta, capital_inicial)`. O estado é a entrada canônica do motor: `Motor(painel, estado)` o assume (o
  mesmo objeto); `Motor.novo(painel, cfg, conta, capital_inicial=)` parte de `EstadoMotor.inicial`; `Motor.retomar(painel, estado)` =
  `Motor(painel, deepcopy(estado))`; `Motor.estado()` = deepcopy. O teste `test_estado_do_motor_e_um_objeto_so`
  quebra se aparecer atributo novo no motor/orquestrador/`_Pregao` fora do estado.
- **JSON por `pydantic.TypeAdapter` estrito** (`__pydantic_config__ = CONFIG_ESTADO`, `extra="forbid"`, propaga aos
  aninhados); a fila (`NaFila`) é uma união etiquetada por `tipo: Literal[...]` (kw_only) nos 4 membros; Decimal só
  como texto (`parse_float` recusa número com casas). `VERSAO_ESTADO = 2`. `para_json(tipo, valor)`/`de_json(tipo,
  texto)` (envelope `{"versao", "estado"}`) servem também ao `EstadoConta`. Erro de leitura → `EstadoInvalido`.
- **`backtest/avanco.py`**: `<conta>/` = `estado.json` (`EstadoConta(inicio, patrimonio_anterior, motor)`),
  `ordens.jsonl`, `execucoes/posicoes/eventos/ir/patrimonio.parquet` (schemas da Rodada, `HISTORICO`), `motor.log`
  (`ARQUIVOS_CONTA`). `criar_conta(dir, cfg, inicio)`; `avancar_conta(dir, ordens | None, *, pregao, cfg_dados,
  calendario, criar=cfg)`: `None` = só até o fechamento; `[]` sem pregão = Ordens do último fechamento (nunca abre
  pregão novo); `criar=cfg` cria e processa o primeiro pregão numa gravação só (avanço recusado não deixa Conta).
  Recusas: `ContaInexistente`, `ContaJaExiste` (Conta existente **ou diretório não vazio**), `ContaEmUso`,
  `PregaoForaDeOrdem`, `OrdensDivergentes`, `OrdensDeVariosPregoes`, `BaseNaoApta`, `PregaoAusente`.
- **Gravação**: `persistencia.gravacao_atomica` (cópia em `.<destino>.gravando-*` + `trocar_diretorio`, que afasta
  o anterior para `.antigo-<conta>` e apaga) serve a Conta e `gravar_rodada`; `persistencia.recuperar_troca` desfaz uma
  troca interrompida — só dentro da trava (`_conta_nova`, `avancar_conta`); o nome `.antigo-<x>` só em
  `persistencia.diretorio_afastado`. `ler_conta` só lê (sem a trava; sem `<conta>`, lê de `.antigo-<conta>`). **Trava** `.<conta>.lock` ao lado (`fcntl.flock` não bloqueante →
  `ContaEmUso`): fora dela, `avancar_conta` só confere a existência (`_tem_conta`: `estado.json` ou `.antigo-*`).
- **Painel da Conta** (`_painel_da_conta`): `inicio = min(t, ultimo_fechamento, aberta_em de posições e estruturas,
  ultimo_negocio)`, `fim=t`, extras = BOVA11 + posições + objetos das estruturas, `objetos_extras=` para as cadeias
  de opções fora do Universo; `painel.fim != t` → `PregaoAusente` (`painel_da_base` corta o `fim` em silêncio).
- **Histórico**: `persistencia.quadro_*` recebem sequências; `quadro_patrimonio(dias, anterior=)`; anexar =
  `pl.concat([read_parquet, novas]).write_parquet` (byte a byte igual a gravar tudo de uma vez, polars 2.0.0).
- **CLI** `mercado backtest avancar --conta DIR [--ordens JSONL] [--pregao D] [--criar [--config X]]`: 0 processado
  ou "nada a fazer", 2 recusado (inclui `--criar` sem `--pregao`, diretório não vazio, JSONL com linha inválida,
  `ContaEmUso`), 1 erro. `--criar` é atômico (usa `avancar_conta(..., criar=cfg)`): base não apta não deixa Conta.

## Aprendizados
- Context7 indisponível (ToolSearch "context7" sem resultado); polars 2.0.0/pydantic conferidos por introspecção e
  experimento (concat+write determinístico; `CfgBacktest.model_validate(model_dump(mode="json"))` == original).
- A equivalência sai exata com o motor atual: nenhum estado do motor depende do painel além do pregão corrente e do
  histórico coberto pelo painel da Conta.
- O baseline da suíte rodou com edições concorrentes em `src/`: os 2 testes da sanidade em
  `test_backtest_referencia.py` falham assim (a chave da sanidade inclui o hash do `git diff`, que mudou no meio).
  Rodar a suíte final sem editar `src/config/schemas` durante a execução.

## Arquivos e Superficies Afetadas
- Criados: `src/mercado/backtest/{estado,avanco}.py`, `tests/unit/backtest/{test_estado_motor,test_motor_avancar}.py`,
  `tests/integracao/backtest/test_backtest_avanco.py`.
- Modificados: `src/mercado/backtest/{motor,persistencia,painel,__init__}.py`, `src/mercado/cli.py`,
  `tasks/prd-backtest/techspec.md` (tabela de componentes, interfaces do Motor, linha do CLI `avancar`).

## Erros e Correcoes
- União de `Literal` (`Execucao.classe`/`ClasseIR`) quebrava o codec → achatada num `Literal` só.
- `quadro_patrimonio` sem dias (fase só de Ordens) quebrava o `zip(strict=True)` → `strict=False` sobre a lista com o
  anterior.

## Pronto para Proxima Execucao
- PRD analista/modo-ao-vivo: loop do dia = `avancar_conta(dir, None)` (fechamento de t) → Snapshot com
  `ler_conta(dir).motor.conta` → analista → `avancar_conta(dir, ordens_de_t)`. Ou `--ordens` direto no CLI.
- Trades/métricas/dashboard da Conta não são gerados (só o histórico em Parquet); remontar `ResultadoRodada` a partir
  dos Parquets exigiria ler `Execucao` de volta (as colunas `entrega_*` já existem).

## Follow-up Notes
- O painel da Conta carrega desde a abertura mais antiga das posições: uma posição de anos faz cada pregão ler anos de
  preços do Universo (desempenho do Paper trading com carteira antiga; medir no PRD 6).
- `acessos_painel` não é acumulado no estado (cada pregão tem o seu painel); a Conta não grava `metricas.json`.
- Linhas inválidas do `--ordens` só aparecem no stderr (como no `rodar`), não ficam registradas na Conta.
- O fechamento da Rodada (apuração do mês do `fim` no meio do mês, pendentes → não executadas/adiadas) não tem
  equivalente no Paper trading; um "encerrar Conta" ficaria para o PRD 6, se preciso.

## Correções da review thermo-nuclear (2026-10-11)
- **Fases num lugar só**: `estado.plano(estado, ordens, pregao, seguinte) -> Plano(pregao, feito)` + `EstadoMotor.fase`
  (derivada de `ultimo_fechamento`/`ultimo_recebimento`); `Motor.avancar` = `executar(plano(...))`; `avanco` usa o
  mesmo. `PregaoForaDeOrdem`, `OrdensDivergentes`, `OrdensDeVariosPregoes`, `hash_das_ordens`, `Feito` foram para
  `backtest/estado.py` (importe de lá; `motor` não os reexporta).
- **`[]` sem pregão = Ordens do último fechamento** (nunca abre pregão novo; Conta nova → recusa). Pregão seguinte
  inteiro sem Ordens: `avancar_conta(dir, [], pregao=t)` / `--pregao`. `None` continua = só até o fechamento.
- **Estado único**: `EstadoMotor` mutável, sem valores padrão (campo faltando no JSON é recusado), listas em vez de
  tuplas; o `Motor` o guarda em `_estado` (propriedades `cfg`, `conta`, `capital_inicial`, `ordens_recebidas`) e o
  `OrquestradorOpcoes(estado, ...)` o divide; transitório em `motor._Pregao`. `estado()` = deepcopy; `retomar` =
  `_ligar` sobre uma cópia. Novo estado entre pregões → campo do `EstadoMotor` (o teste
  `test_estado_do_motor_e_um_objeto_so` quebra se aparecer atributo novo no motor/orquestrador/`_Pregao`).
- **JSON por `pydantic.TypeAdapter`** (estrito + `extra="forbid"` via `__pydantic_config__`, propaga aos
  aninhados); a fila tem `tipo: Literal[...]` (kw_only) nos 4 membros de `NaFila`; `parse_float` recusa número com casas
  (Decimal só como texto; inteiro aceito, é exato). `VERSAO_ESTADO = 2`. Limite: dataclasses aninhados com padrão
  (`Conta.estruturas`...) aceitam o campo faltando (vale o padrão). `conta.py` importa `Estrutura` em runtime.
- `persistencia.gravacao_atomica` (temporário `.<destino>.gravando-*`) serve a Conta e `gravar_rodada`.
- Trava `.<conta>.lock` (`flock` não bloqueante → `ContaEmUso`, saída 2); o arquivo da trava fica ao lado da Conta.
- `avancar_conta(..., criar=cfg)` cria + primeiro pregão numa gravação; CLI `--criar` usa isso.
- CLI `avancar`: JSONL com linha inválida → saída 2 sem gravar.

## Correções da review thermo-nuclear, rodada 3 (2026-10-11)
- **Crítico**: criar Conta num diretório não vazio apagava o conteúdo (a gravação troca o diretório inteiro).
  `_conta_nova` (dentro da trava) recusa com `ContaJaExiste("... não está vazio ...")`; vale para `criar_conta`,
  `avancar_conta(criar=)` e CLI `--criar` (saída 2). Testes: arquivos estranhos continuam intactos nos três caminhos.
  Não aplicado (opcional): `trocar_diretorio` recusar destino com arquivos fora do esperado — `gravar_rodada`
  substitui a Rodada inteira de propósito; a guarda na criação cobre o caso.
- `avancar_conta` não chama mais `ler_conta` fora da trava: só `_tem_conta` (sem recuperar troca nem ler JSON);
  recuperação + leitura só dentro da trava (teste: com a trava de outro processo e `.antigo-*` no lugar, a troca não
  é desfeita).
- `OrquestradorOpcoes.saidas` (apelido) removido: usa `self.estado.encerramentos_opcoes`.
- `Motor.retomar` sem `__new__`/`_ligar`: o `__init__` aceita `EstadoMotor` (entrada canônica); `retomar` =
  `cls(painel, deepcopy(estado), ...)`. `conta`/`capital_inicial` junto com um estado → `ValueError`.
- Esta memória: Decisões Importantes reescritas para o desenho atual.

## Correções da review thermo-nuclear, rodada 4 (2026-10-11)
- `Motor.__init__(painel, estado: EstadoMotor, *, ultimo_pregao_do_mes=None)`: o estado é o único construtor;
  `@classmethod Motor.novo(painel, cfg, conta=None, *, capital_inicial=None, ultimo_pregao_do_mes=None)` monta
  `EstadoMotor.inicial(...)` (a validação de `_capital_inicial` fica nele). Sem o despacho por `isinstance` nem o
  `ValueError` de "conta/capital_inicial já estão no EstadoMotor" (o teste dele saiu). Chamadas `Motor(painel, cfg...)`
  → `Motor.novo(...)` (rodada.py e testes; mecânico). Techspec atualizada.
- `ler_conta` só lê: sem `<conta>` lê `estado.json` de `.antigo-<conta>` (e relê `<conta>`, se a troca terminou no
  meio), sem `rename`. Antes, uma leitura do modo ao vivo entre os dois `rename` de um avanço em curso trazia a cópia
  afastada de volta e o `rename` do temporário falhava (avanço perdido). `recuperar_troca` só em `_conta_nova` e
  `avancar_conta`, dentro da trava. Testes: `test_ler_conta_no_meio_da_troca_so_le` (trava tomada, `.antigo-*` no
  lugar: lê o estado, o diretório continua ausente) e `test_troca_interrompida_e_desfeita_no_proximo_avanco`.
- `persistencia.diretorio_afastado(destino)` + `persistencia.recuperar_troca(destino)` ao lado de `trocar_diretorio`
  (antes a regra `.antigo-<nome>` estava em `avanco._antigo` e em `trocar_diretorio`); `avanco._antigo`/
  `_recuperar_troca` removidos. Teste unitário: `trocar_diretorio` afasta para `diretorio_afastado` e
  `recuperar_troca` o traz de volta (idempotente).
