"""Orquestrador da Rodada do analista (techspec "Fluxo por pregão", "Modelos de Dados"; ADR 0011): o motor e o
analista se alternam pregão a pregão sobre um Split, com persistência, retomada, pausa por limite de uso e trava.
Os arquivos da Rodada estão em `rodada.modelos` (`rodada.yaml`, `estado.json`, trava) e `rodada.registro` (contagem
e arquivamento das Decisões).

`rodar(PedidoRodada(versao, split, tipo), Ambiente(...))` cria `runs/<id>/` (id = `<versão>-<split>-<tipo>-<n>`, o
primeiro `n` livre) e roda o Split inteiro com `backtest.rodada.rodar_decisor_e_gravar`: o motor de sempre
(`Motor.rodar`, PainelPIT de `BaseEm(fim do Split)`, ADR 0010), com o analista como decisor. No fechamento de todo
pregão t (depois dos passos 1–9 do motor):

1. a Conta no fechamento de t é gravada em `conta/` (`estado.json` + `ordens.jsonl`, o formato da Conta do Paper
   trading que `analista decidir --rodada <id>` e `snapshot.isolado` leem; o histórico fica nos artefatos do motor);
2. se t é Data de decisão (`rodada.datas`): `estado.json` na fase `decisao` → o Vault de novo conferido contra o
   `vault_commit` da Versão (um commit em `knowledge/` no meio da Rodada a **pausa**: as Decisões já tomadas usaram o
   Vault certo; `retomar` recusa até o Vault voltar) → cópia do Vault em t (`materializar`; `VazamentoNaCopia` =
   vazamento) → workspace `ws/<t>/` → Snapshot com a Conta em t, contexto de validação pela visão do PainelPIT em t e
   scanner de vazamento (`analista.isolada.contexto_de_d`, o mesmo da Decisão isolada) → `decisoes/<t>/vazamento.json`
   e `decisoes/<t>/snapshot.tar.zst` → `analista.chamar.decidir` com o registro em `decisoes/<t>/` → as Ordens válidas
   (lidas de volta do `ordens.jsonl` gravado, como numa retomada) voltam ao motor, que as recebe no passo 10;
3. `estado.json` da Rodada é regravado (último pregão, fase `motor`, contagens, uso acumulado).

Desfechos: todas as Datas decididas → o motor fecha a Rodada e grava os artefatos (trades, métricas, dashboard,
visão do revisor) em `backtest/`, as Decisões que o Split deixa o revisor ver entram em `backtest/revisor/`
(`rodada.decisoes.exportar_ao_revisor`; um registro fora do formato aí é divergência: `invalida`), status
`concluida`. Toda execução que termina (concluída, pausada ou inválida) grava o `relatorio.md` (`rodada.fechamento`;
na concluída, com as Estratégias de referência no mesmo Split); `fechamento.relatorio(id, amb)` o regenera. Limite de
uso (`pausa` da Decisão) ou Vault divergente → status `pausada`, sem artefatos; `retomar` refaz aquela Decisão (o
registro pausado vai para `decisoes/<t>/pausa-<n>/`).
Vazamento (no Snapshot ou na cópia do Vault), violação da guarda de escrita ou divergência da retomada → status
`invalida` e parada (RF-26; `retomar` recusa). O `estado.json` diz a `causa` (`limite_de_uso`, `vault_divergente`,
`vazamento`, `violacao`, `divergencia`): uma divergência da retomada não é contaminação. Uma Decisão "sem novas
posições" (inválida 2×, timeout) não para nada: o motor segue com as posições abertas.

**Retomada** (`retomar(id)`): o motor é determinístico e rápido sem o LLM, então a Rodada é refeita do primeiro
pregão do Split com as Decisões já gravadas (`decisoes/<t>/resultado.json` válido → o `ordens.jsonl` dela; sem novas
posições → nenhuma Ordem; a regra única é `registro.ordens_da_decisao`) e o analista só é chamado a partir da
primeira Data sem Decisão concluída. Isso dá exatamente o resultado da execução contínua (inclusive a visão do
revisor: os agregados das Decisões não trazem uso, durações nem pausas) e reaproveita o fechamento da Rodada do
motor. Perde-se no máximo a Decisão em andamento (o registro incompleto vai para `decisoes/<t>/interrompida-<n>/`).
Conferências:

- antes de refazer, a configuração é montada de novo como em `rodar` (a mesma Versão congelada, o mesmo `vault_commit`,
  modelo, esforço, schema, base, pregões e Datas; a base primeiro, por `divergencia_da_base`) e tem de ser igual ao
  `rodada.yaml`, menos o `codigo`: um commit novo entre a pausa e a retomada é aceito (pausas por limite de uso duram
  dias) e só fica no `rodada.log`, porque o que importa do código é conferido no caminho:
- `conta/` fica com o último fechamento gravado (X) até o motor refeito chegar a X: lá a Conta refeita (`estado.json`
  e `ordens.jsonl`) tem de ser byte a byte a gravada, e só então `conta/` volta a ser regravada. Uma divergência (motor
  mudou, Conta editada por fora ou corrompida), um registro de Decisão fora do formato (`resultado.json` ou
  `uso.json` truncado) ou uma Decisão a refazer antes de X deixa a Rodada `invalida` com `causa: divergencia` (o
  `estado.json` guarda o motivo, então uma segunda `retomar` também recusa);
- cada Decisão tomada grava em `resultado.json` o `codigo` (commit + mudanças locais) da execução que a tomou: uma
  Rodada retomada com outro código mostra, Decisão a Decisão, de qual código veio cada uma.

**Recusas** (antes de criar qualquer coisa): Versão rascunho (`RodadaRecusada`: Rodadas exigem Versão congelada),
Versão alterada ou Vault divergente do `vault_commit`, Vault com problema crítico de integridade
(`VaultComProblemas`), base não apta (`BaseNaoApta`), Teste sem `incluir_teste` (`SplitTravado`), semente sem modo
anonimizado (em `rodar`; em `rodada.par.rodar_par`, a semente é a da anonimizada).

**Modo** (`snapshot.modo`): a Rodada carrega um `Modo` (`Nomeado` ou `Anonimizado`), montado uma vez na preparação
a partir da semente; o caminho da Decisão não pergunta em que modo está (a cópia do Vault com ou sem Casos, o
Snapshot, os dois scanners, o mapa de D, o rótulo de D e o `Desanonimizador` vêm do `Modo` e do Snapshot de D).

**Modo anonimizado** (PRD F2, RF-06 a RF-08; id `<versão>-<split>-<tipo>-anon-<n>`): o `Anonimizador` da Rodada
(códigos de todo ticker de Universo do Split pela `semente` do `rodada.yaml`, sorteada na criação; os mesmos na
retomada) gera em cada Data o Snapshot anonimizado e o `MapaAnonimo` de D, gravado em `decisoes/<t>/anonimizacao.json`
(fora do `ws/`). A cópia do Vault é a sem Casos (`materializar(..., copia=SEM_CASOS)`, que também tira a vigência das
Regras e as datas de consulta das fontes). O scanner do anonimizado roda no Snapshot (notas ocultas, nenhuma data
absoluta, nenhum ticker ou denominação real) e na cópia do Vault (tickers e denominações; **datas não**: a prosa das
notas cita leis e anos, e conferir datas nela invalidaria toda Rodada anonimizada; é um vazamento de época aceito e
registrado, como o da macro, `tasks/PENDENCIAS.md` `[prd-analista #6]`); qualquer ocorrência invalida a Rodada. O
analista recebe "Data de decisão: P0." e a Decisão volta aos ativos e preços reais por
`analista.conversao.Desanonimizacao` antes das regras e das Ordens (a nova tentativa recebe os erros sem nada real).

**API de montagem de Rodada** (pública, usada por `rodar`, `retomar` e `rodada.par.rodar_par`): `preparar(pedido,
amb)` confere o pedido e monta o `Preparo` (sem criar nada; `Preparo.anonimizado` dá o par anonimizado com as mesmas
Datas), `proximo_diretorio(runs, prefixo)` reserva a pasta, `Preparo.config` faz o `rodada.yaml`, `criar` grava a
Rodada nova e `executar` roda o Split (as duas últimas dentro da `trava_da_rodada`). `RECUSAS` são as exceções que
recusam uma Rodada sem tocar no estado dela (a CLI sai com 2; o par as registra no `rodada.log` da anonimizada).

**Par completo** (`rodada.par.rodar_par`, RF-19, que monta o par com essa API): a nomeada e a anonimizada da mesma
Rodada completa, com as mesmas Datas, ligadas pelo `par` do `rodada.yaml`. A Rodada do par que conclui por último
grava o indicador de contaminação (`rodada.contaminacao.registrar_ao_concluir`: Δ da Métrica-alvo e da taxa de acerto
das Teses) na **própria** pasta, dentro da trava dela, na transição para `concluida` (a pasta do par só é lida; um
par ilegível ou sumido fica no `rodada.log`, sem indicador); `retomar` de uma concluída só lê o gravado.

**Trava**: uma execução por Rodada (`runs/.<id>.lock`, `flock`; outra → `RodadaEmUso`, sem esperar). Rodadas
diferentes (Splits, Versões, tipos) rodam em paralelo, cada uma com o seu processo.

Artefatos sem relógio: `rodada.yaml`, `estado.json` e `rodada.log` não têm data/hora; as durações vêm do uso medido
das chamadas (`uso.json` de cada Decisão).
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from pathlib import Path

from mercado.analista.chamar import (
    RegistroDecisao,
    RegistroInvalido,
    Status,
    decidir,
    ler_registro,
)
from mercado.analista.isolada import contexto_de_d
from mercado.analista.versao import (
    VaultComProblemas,
    VaultDivergente,
    VersaoAlterada,
    VersaoAnalista,
    VersaoInvalida,
    carregar_versao,
    conferir_congelada,
    conferir_vault_da_versao,
)
from mercado.analista.workspace import criar_workspace
from mercado.arquivos import gravacao_atomica, gravar_atomico, recuperar_troca, texto_json
from mercado.backtest.avanco import ARQUIVO_ESTADO as ARQUIVO_ESTADO_CONTA
from mercado.backtest.avanco import ARQUIVO_ORDENS, EstadoConta
from mercado.backtest.conta import Conta
from mercado.backtest.estado import EstadoInvalido, de_json, para_json
from mercado.backtest.motor import Decisor, Motor
from mercado.backtest.ordens import CONTRATO_ORDEM, Ordem, linha_jsonl
from mercado.backtest.painel import SemPregoes, pregoes_entre
from mercado.backtest.persistencia import Codigo
from mercado.backtest.rodada import AberturaDaRodada, RodadaGravada, rodar_decisor_e_gravar
from mercado.backtest.rodada import PedidoRodada as PedidoBacktest
from mercado.backtest.splits import Split, SplitDesconhecido, SplitTravado, split_da_rodada
from mercado.config import Config
from mercado.pit.base_em import BaseEm, BaseNaoApta
from mercado.problemas import Severidade
from mercado.regras.calendario import calendario_da_base
from mercado.rodada.ambiente import Ambiente
from mercado.rodada.compactar import compactar
from mercado.rodada.contaminacao import Contaminacao, ler_contaminacao, registrar_ao_concluir
from mercado.rodada.datas import TipoRodada, datas_de_decisao, hash_das_datas, validar_tipo
from mercado.rodada.decisoes import exportar_ao_revisor
from mercado.rodada.fechamento import gravar_relatorio
from mercado.rodada.modelos import (
    ARQUIVO_ANONIMIZACAO,
    ARQUIVO_RODADA,
    ARQUIVO_SNAPSHOT,
    ARQUIVO_VAZAMENTO,
    PASTA_BACKTEST,
    PASTA_CONTA,
    PASTA_DECISOES,
    PASTA_WS,
    CausaParada,
    ConfigRodada,
    ContagemDecisoes,
    DatasGravadas,
    EstadoRodada,
    FaseRodada,
    RodadaDivergente,
    RodadaEmUso,
    RodadaInexistente,
    RodadaRecusada,
    StatusRodada,
    UsoRodada,
    anotar_log,
    diretorio_da_rodada,
    gravar_estado,
    ler_config,
    ler_estado,
    trava_da_rodada,
)
from mercado.rodada.registro import arquivar, contar, ordens_da_decisao, tem_registro_parcial
from mercado.snapshot.anonimizar import tickers_de_universo
from mercado.snapshot.gerar import SCHEMA_SNAPSHOT
from mercado.snapshot.modo import Modo, SementeSemAnonimizado, modo_de, semente_do_pedido
from mercado.snapshot.vazamento import Ocorrencia
from mercado.vault.integridade import checar_vault
from mercado.vault.materializar import VazamentoNaCopia, materializar, termos_ocultos

RECUSAS: tuple[type[Exception], ...] = (
    RodadaRecusada, RodadaInexistente, RodadaEmUso, VersaoInvalida, VersaoAlterada, VaultDivergente,
    VaultComProblemas, SplitTravado, SplitDesconhecido, BaseNaoApta,
)  # fmt: skip
"""As recusas de `rodar` e `retomar` (ver o módulo): nada é criado nem muda de estado."""

# --- pedido, ambiente, desfecho ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PedidoRodada:
    versao: str
    split: str
    tipo: TipoRodada
    anonimizado: bool = False
    incluir_teste: bool = False
    semente: int | None = None
    """A semente dos códigos do modo anonimizado (nula: sorteada na criação e gravada no `rodada.yaml`); só vale
    com `anonimizado`."""

    def semente_do_modo(self) -> int | None:
        """A semente do modo da Rodada (`snapshot.modo.semente_do_pedido`): nula na nomeada; na anonimizada, a do
        pedido ou uma sorteada agora. `RodadaRecusada` para semente sem modo anonimizado."""
        try:
            return semente_do_pedido(self.anonimizado, self.semente)
        except SementeSemAnonimizado as erro:
            raise RodadaRecusada(str(erro)) from erro

    @classmethod
    def da_config(cls, config: ConfigRodada) -> PedidoRodada:
        """O pedido que criou a Rodada (para montá-la de novo na retomada, com a mesma semente)."""
        return cls(config.versao, config.split, config.tipo, config.anonimizado, config.incluir_teste, config.semente)


@dataclass(frozen=True)
class AvisoDecisao:
    """O que `ao_decidir` recebe a cada Decisão tomada nesta execução (não nas reaproveitadas)."""

    d: date
    status: Status
    ordens: int
    estado: EstadoRodada


@dataclass(frozen=True)
class DesfechoRodada:
    diretorio: Path
    config: ConfigRodada
    estado: EstadoRodada
    gravada: RodadaGravada | None = None
    """Os artefatos do motor (só quando a Rodada termina nesta execução)."""
    contaminacao: Contaminacao | None = None
    """O indicador de contaminação do par completo, quando esta Rodada e o par dela estão concluídas."""
    relatorio: Path | None = None
    """O `relatorio.md` gravado no fim desta execução (None se não pôde ser gerado: ver o `rodada.log`)."""


AoDecidir = Callable[[AvisoDecisao], None]


# --- preparação (a mesma em rodar e retomar) --------------------------------------------------------------------------


def _versao_da_rodada(versao_id: str, amb: Ambiente) -> tuple[VersaoAnalista, str]:
    """A Versão congelada e íntegra (pasta = tag, Vault = `vault_commit`, sem problema crítico no Vault) e o
    `vault_commit` dela."""
    versao = carregar_versao(versao_id, amb.versoes)
    if not versao.congelada:
        raise RodadaRecusada(
            f"Versão {versao.id} é rascunho: Rodadas exigem Versão congelada (mercado analista versao congelar)"
        )
    vault_commit = versao.dados.vault_commit
    if vault_commit is None:
        raise VersaoInvalida(f"Versão {versao.id} congelada sem vault_commit")
    conferir_congelada(versao)
    conferir_vault_da_versao(versao, amb.vault)
    if versao.dados.schema_snapshot != SCHEMA_SNAPSHOT:
        raise VersaoInvalida(f"Versão {versao.id} pede o schema do Snapshot {versao.dados.schema_snapshot}")
    if versao.dados.contrato_ordem != CONTRATO_ORDEM:
        raise VersaoInvalida(f"Versão {versao.id} pede o contrato de Ordens {versao.dados.contrato_ordem}")
    criticos = [p for p in checar_vault(amb.vault) if p.severidade is Severidade.CRITICO]
    if criticos:
        raise VaultComProblemas(criticos)
    return versao, vault_commit


def pregoes_do_split(split: Split, cfg_dados: Config) -> tuple[str | None, tuple[date, ...], tuple[str, ...]]:
    """`carga_id`, pregões do Split na base apta (`BaseNaoApta`; `SemPregoes` se a base não cobre o Split) e os
    tickers de todo Universo do Split (a lista dos códigos do modo anonimizado: com a mesma semente, os mesmos códigos
    na retomada, que confere o `carga_id`), numa abertura só da base."""
    with BaseEm(split.fim, cfg=cfg_dados) as base:
        carga_id = None if base.estado is None else base.estado.carga_id
        pregoes = tuple(pregoes_entre(base, split.inicio, split.fim))  # a mesma consulta do painel do motor
        tickers = tickers_de_universo(base, split.inicio)
    if not pregoes:
        raise SemPregoes(f"a base não tem pregões no Split {split.nome} ({split.inicio} a {split.fim})")
    return carga_id, pregoes, tickers


@dataclass(frozen=True)
class Preparo:
    """A Rodada montada a partir do pedido, da Versão e da base, antes de criar ou retomar a pasta."""

    pedido: PedidoRodada
    tipo: TipoRodada
    versao: VersaoAnalista
    vault_commit: str
    split: Split
    carga_id: str | None
    pregoes: tuple[date, ...]
    datas: tuple[date, ...]
    codigo: Codigo
    tickers: tuple[str, ...]
    """Os tickers de todo Universo do Split (`pregoes_do_split`)."""
    modo: Modo

    @property
    def contagem_inicial(self) -> ContagemDecisoes:
        """A contagem das Decisões de uma Rodada recém-criada (nenhuma tomada)."""
        return ContagemDecisoes(total=len(self.datas))

    @property
    def prefixo(self) -> str:
        return f"{self.versao.id}-{self.split.nome}-{self.tipo}{self.modo.sufixo}"

    def anonimizado(self, semente: int | None) -> Preparo:
        """A mesma Rodada no modo anonimizado (o par da nomeada: as mesmas Versão, base, pregões, Datas e código, por
        construção), com `semente` (nula: sorteada agora)."""
        pedido = replace(self.pedido, anonimizado=True, semente=semente)
        return replace(self, pedido=pedido, modo=modo_de(pedido.semente_do_modo(), self.tickers))

    def config(self, rodada_id: str, *, par: str | None = None) -> ConfigRodada:
        d = self.versao.dados
        return ConfigRodada(
            id=rodada_id,
            versao=self.versao.id,
            versao_tag=self.versao.tag,
            vault_commit=self.vault_commit,
            modelo=d.modelo,
            esforco=d.esforco,
            schema_snapshot=d.schema_snapshot,
            contrato_ordem=d.contrato_ordem,
            split=self.split.nome,
            incluir_teste=self.pedido.incluir_teste,
            tipo=self.tipo,
            anonimizado=self.modo.anonimizado,
            semente=self.modo.semente,
            inicio=self.pregoes[0],
            fim=self.pregoes[-1],
            pregoes=len(self.pregoes),
            pregoes_sha256=hash_das_datas(self.pregoes),
            datas_de_decisao=DatasGravadas(
                quantidade=len(self.datas),
                sha256=hash_das_datas(self.datas),
                primeira=self.datas[0] if self.datas else None,
                ultima=self.datas[-1] if self.datas else None,
            ),
            carga_id=self.carga_id,
            codigo=self.codigo,
            par=par,
        )


def preparar(pedido: PedidoRodada, amb: Ambiente) -> Preparo:
    """Confere o pedido, a Versão e a base, sem criar nada (as recusas de `rodar`)."""
    semente = pedido.semente_do_modo()
    split = split_da_rodada(pedido.split, incluir_teste=pedido.incluir_teste)
    tipo = validar_tipo(pedido.tipo)
    versao, vault_commit = _versao_da_rodada(pedido.versao, amb)
    carga_id, pregoes, tickers = pregoes_do_split(split, amb.dados())
    return Preparo(
        pedido=pedido,
        tipo=tipo,
        versao=versao,
        vault_commit=vault_commit,
        split=split,
        carga_id=carga_id,
        pregoes=pregoes,
        datas=datas_de_decisao(pregoes, tipo),
        codigo=Codigo.atual(),
        tickers=tickers,
        modo=modo_de(semente, tickers),
    )


def divergencia_da_base(
    gravada: ConfigRodada, carga_id: str | None, pregoes: Sequence[date], datas: Sequence[date]
) -> str | None:
    """Por que a base de agora (`pregoes_do_split` + `datas_de_decisao`) não é a da Rodada `gravada` (carga, pregões
    do Split e Datas de Decisão); None se é a mesma. A conferência única da base: a retomada (`_conferir_config`) e o
    reuso das Decisões (`rodada.reuso`) passam por aqui, e um campo novo da base no `rodada.yaml` entra só aqui."""
    if carga_id != gravada.carga_id:
        return f"carga {carga_id} ≠ {gravada.carga_id}"
    if hash_das_datas(pregoes) != gravada.pregoes_sha256:
        return f"outros pregões no Split {gravada.split}"
    if hash_das_datas(datas) != gravada.datas_de_decisao.sha256:
        return "outras Datas de Decisão"
    return None


def _conferir_config(gravada: ConfigRodada, preparo: Preparo) -> None:
    """A configuração refeita na retomada tem de ser a gravada, menos o `codigo` (ver o módulo); a base, primeiro,
    por `divergencia_da_base`."""
    motivo = divergencia_da_base(gravada, preparo.carga_id, preparo.pregoes, preparo.datas)
    if motivo is not None:
        raise RodadaDivergente(f"a base mudou desde a criação da Rodada ({motivo})")
    refeita = preparo.config(gravada.id, par=gravada.par)
    antes, agora = gravada.model_dump(exclude={"codigo"}), refeita.model_dump(exclude={"codigo"})
    diferentes = [campo for campo in antes if antes[campo] != agora[campo]]
    if diferentes:
        detalhes = "; ".join(f"{c}: {antes[c]!r} → {agora[c]!r}" for c in diferentes)
        raise RodadaDivergente(f"a Rodada refeita difere do {ARQUIVO_RODADA} ({detalhes})")


# --- rodar / retomar -----------------------------------------------------------------------------------------------


def proximo_diretorio(runs: Path, prefixo: str) -> Path:
    """Cria e devolve `runs/<prefixo>-<n>` com o primeiro `n` livre (`mkdir` exclusivo: dois `rodar` ao mesmo tempo
    nunca pegam o mesmo)."""
    runs.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        candidato = runs / f"{prefixo}-{n}"
        try:
            candidato.mkdir()
        except FileExistsError:
            n += 1
            continue
        return candidato


def criar(diretorio: Path, config: ConfigRodada, preparo: Preparo, estado: EstadoRodada) -> None:
    """Grava o `rodada.yaml`, o primeiro `estado.json` e a primeira linha do `rodada.log` (dentro da trava)."""
    gravar_atomico(diretorio / ARQUIVO_RODADA, config.yaml())
    gravar_estado(diretorio, estado)
    modo = f", anonimizada (semente {config.semente})" if config.anonimizado else ""
    par = f", par {config.par}" if config.par else ""
    anotar_log(
        diretorio,
        f"rodar {config.id}: Versão {config.versao} ({config.modelo}/{config.esforco}), Split {config.split} "
        f"{config.inicio}..{config.fim}, {config.pregoes} pregões, {len(preparo.datas)} Datas de decisão "
        f"({config.tipo}{modo}{par})",
    )


def rodar(pedido: PedidoRodada, amb: Ambiente | None = None, *, ao_decidir: AoDecidir | None = None) -> DesfechoRodada:
    """Cria e roda uma Rodada (ver o módulo). Recusas: `RodadaRecusada`, `VersaoInvalida`, `VersaoAlterada`,
    `VaultDivergente`, `VaultComProblemas`, `SplitTravado`, `SplitDesconhecido`, `BaseNaoApta`, `SemPregoes`,
    `ValueError` (tipo desconhecido); nada é criado. Pausa e Rodada inválida voltam no `estado` do desfecho."""
    amb = amb or Ambiente()
    preparo = preparar(pedido, amb)
    diretorio = proximo_diretorio(amb.runs, preparo.prefixo)
    config = preparo.config(diretorio.name)
    with trava_da_rodada(diretorio):
        criar(diretorio, config, preparo, EstadoRodada(status="rodando", decisoes=preparo.contagem_inicial))
        return executar(diretorio, config, preparo, amb, ao_decidir)


def retomar(rodada_id: str, amb: Ambiente | None = None, *, ao_decidir: AoDecidir | None = None) -> DesfechoRodada:
    """Retoma (ver o módulo) a Rodada `rodada_id` pausada (inclusive a anonimizada agendada de um par) ou
    interrompida; uma concluída volta como está, sem gravar nada (com a contaminação gravada na pasta dela, se há).
    `RodadaInexistente`, `RodadaEmUso`, `RodadaRecusada` (inválida), `RodadaDivergente` e as recusas de `rodar`."""
    amb = amb or Ambiente()
    diretorio = diretorio_da_rodada(amb.runs, rodada_id)
    config = ler_config(diretorio)
    with trava_da_rodada(diretorio):
        estado = ler_estado(diretorio)
        if estado.status == "concluida":
            return DesfechoRodada(diretorio, config, estado, contaminacao=ler_contaminacao(diretorio))
        if estado.status == "invalida":
            raise RodadaRecusada(f"a Rodada {rodada_id} é inválida e não pode ser retomada: {estado.motivo}")
        preparo = preparar(PedidoRodada.da_config(config), amb)
        _conferir_config(config, preparo)
        anotar_log(diretorio, f"retomar {rodada_id} (status {estado.status}): o motor recomeça em {config.inicio}")
        if preparo.codigo != config.codigo:
            anotar_log(
                diretorio,
                f"código diferente do da criação (commit {config.codigo.commit} → {preparo.codigo.commit}, mudanças "
                f"locais {config.codigo.diff_sha256} → {preparo.codigo.diff_sha256}): aceito; a Conta refeita confere "
                "o motor",
            )
        return executar(diretorio, config, preparo, amb, ao_decidir)


# --- execução ------------------------------------------------------------------------------------------------------


class _Parada(Exception):
    """Interrompe o `Motor.rodar` de dentro do decisor: Rodada pausada ou inválida."""

    def __init__(self, status: StatusRodada, motivo: str, causa: CausaParada) -> None:
        super().__init__(motivo)
        self.status: StatusRodada = status
        self.motivo = motivo
        self.causa: CausaParada = causa


def _texto_ordens(ordens: Sequence[Ordem]) -> str:
    return "".join(linha_jsonl(o) + "\n" for o in ordens)


def _gravar_conta(pasta: Path, texto_estado: str, texto_ordens: str) -> None:
    """A Conta no fechamento (formato do Paper trading: `estado.json` + `ordens.jsonl`), numa troca atômica."""
    with gravacao_atomica(pasta) as temporario:
        (temporario / ARQUIVO_ESTADO_CONTA).write_text(texto_estado, encoding="utf-8")
        (temporario / ARQUIVO_ORDENS).write_text(texto_ordens, encoding="utf-8")


@dataclass(frozen=True)
class _ContaGravada:
    """O último fechamento gravado em `conta/` antes desta execução: a data e o texto dos dois arquivos (`ordens` None
    se o `ordens.jsonl` sumiu, o que nunca confere)."""

    fechamento: date
    estado: str
    ordens: str | None


def _conta_gravada(pasta: Path, pregoes: Sequence[date]) -> _ContaGravada | None:
    """O último fechamento gravado em `conta/`, se houver. Um `estado.json` que não é uma Conta (corrompido) ou de um
    fechamento fora dos pregões do Split é `RodadaDivergente`, como uma Conta editada: as duas deixam a Rodada
    `invalida`, e não presa num erro que se repete a cada `retomar`."""
    recuperar_troca(pasta)
    arquivo = pasta / ARQUIVO_ESTADO_CONTA
    if not arquivo.is_file():
        return None
    texto = arquivo.read_text(encoding="utf-8")
    try:
        fechamento = de_json(EstadoConta, texto).motor.ultimo_fechamento
    except EstadoInvalido as erro:
        raise RodadaDivergente(f"retomada divergente: {arquivo} não é uma Conta legível: {erro}") from erro
    if fechamento is None:
        return None
    if fechamento not in pregoes:
        raise RodadaDivergente(
            f"retomada divergente: a Conta gravada é do fechamento de {fechamento}, fora dos pregões do Split"
        )
    ordens = pasta / ARQUIVO_ORDENS
    return _ContaGravada(fechamento, texto, ordens.read_text(encoding="utf-8") if ordens.is_file() else None)


def _ler_registro(registro: Path) -> RegistroDecisao | None:
    """`ler_registro` de uma Decisão da Rodada: um registro fora do formato (um `resultado.json` ou `uso.json`
    truncado) é `RodadaDivergente`, como uma Conta corrompida (`_conta_gravada`), e não um `RegistroInvalido` que se
    repete a cada `retomar`."""
    try:
        return ler_registro(registro)
    except RegistroInvalido as erro:
        raise RodadaDivergente(f"retomada divergente: {erro}", em_decisao=True) from erro


def _contar(diretorio: Path, total: int) -> tuple[ContagemDecisoes, UsoRodada]:
    """`registro.contar`, com um registro fora do formato como divergência (ver `_ler_registro`)."""
    try:
        return contar(diretorio, total)
    except RegistroInvalido as erro:
        raise RodadaDivergente(f"retomada divergente: {erro}") from erro


def _no_vault(ocorrencias: Sequence[Ocorrencia]) -> list[Ocorrencia]:
    """As ocorrências da cópia do Vault do workspace, com o caminho a partir do `ws/` (`vault/...`)."""
    return [replace(o, arquivo=f"vault/{o.arquivo}") for o in ocorrencias]


def _apagar_ws(pasta: Path) -> None:
    if pasta.exists():
        shutil.rmtree(pasta)


@dataclass
class _Execucao:
    """O que vive durante uma execução de `executar` (uma chamada de `rodar` ou `retomar`)."""

    diretorio: Path
    versao: VersaoAnalista
    pregoes: tuple[date, ...]
    datas: frozenset[date]
    amb: Ambiente
    cfg_dados: Config
    codigo: Codigo
    """O código desta execução, gravado no `resultado.json` de cada Decisão tomada nela."""
    modo: Modo
    ao_decidir: AoDecidir | None
    conta_gravada: _ContaGravada | None
    """O último fechamento gravado em `conta/` antes desta execução (None se não há): `conta/` não é regravada antes
    de o motor chegar a ele, e lá a Conta refeita tem de ser essa (ver o módulo). A única mutação é a da conferência,
    que o zera."""
    contagem: ContagemDecisoes
    uso: UsoRodada
    """Contagem e uso das Decisões em disco (`recontar` depois de cada Decisão tomada)."""
    recebidas: list[Ordem] = field(default_factory=list)
    ultimo: date | None = None
    """Último fechamento processado nesta execução."""

    @classmethod
    def abrir(cls, diretorio: Path, preparo: Preparo, amb: Ambiente, ao_decidir: AoDecidir | None) -> _Execucao:
        """A execução sobre o que está em disco: a Conta gravada e a contagem das Decisões. `RodadaDivergente` se o
        disco não é o que a Rodada gravou (Conta ou registro de Decisão corrompidos, Conta fora do Split)."""
        contagem, uso = _contar(diretorio, len(preparo.datas))
        return cls(
            diretorio=diretorio,
            versao=preparo.versao,
            pregoes=preparo.pregoes,
            datas=frozenset(preparo.datas),
            amb=amb,
            cfg_dados=amb.dados(),
            codigo=preparo.codigo,
            modo=preparo.modo,
            ao_decidir=ao_decidir,
            conta_gravada=_conta_gravada(diretorio / PASTA_CONTA, preparo.pregoes),
            contagem=contagem,
            uso=uso,
        )

    @property
    def conta(self) -> Path:
        return self.diretorio / PASTA_CONTA

    def estado(
        self,
        status: StatusRodada,
        ultimo: date | None,
        *,
        motivo: str | None = None,
        causa: CausaParada | None = None,
        fase: FaseRodada = "motor",
        decisao_em: date | None = None,
    ) -> EstadoRodada:
        processados = 0 if ultimo is None else self.pregoes.index(ultimo) + 1
        return EstadoRodada(
            status=status,
            motivo=motivo,
            causa=causa,
            ultimo_pregao=ultimo,
            fase=fase,
            decisao_em=decisao_em,
            pregoes_processados=processados,
            decisoes=self.contagem,
            uso=self.uso,
        )

    def recontar(self) -> None:
        self.contagem, self.uso = _contar(self.diretorio, len(self.datas))

    def fabrica(self, abertura: AberturaDaRodada) -> Decisor:
        motor = abertura.motor
        if motor.painel.pregoes != self.pregoes:
            raise RodadaDivergente("o painel do motor não tem os pregões do Split gravados na Rodada")

        def decisor(t: date, conta: Conta) -> list[Ordem]:
            del conta  # a Conta vem do estado do motor (com os preços do fechamento)
            self.ultimo = t
            self._gravar_fechamento(motor, t)
            ordens = self._decisao(t) if t in self.datas else []
            self.recebidas.extend(ordens)
            gravar_estado(self.diretorio, self.estado("rodando", t))
            return ordens

        return decisor

    def _gravar_fechamento(self, motor: Motor, t: date) -> None:
        estado = EstadoConta(
            inicio=self.pregoes[0], patrimonio_anterior=motor.patrimonio[-1].patrimonio, motor=motor.estado()
        )
        texto, ordens = para_json(EstadoConta, estado), _texto_ordens(self.recebidas)
        gravada = self.conta_gravada
        if gravada is not None:
            if t < gravada.fechamento:
                return  # refazendo: `conta/` fica com o fechamento gravado até o motor chegar a ele
            if t > gravada.fechamento or (texto, ordens) != (gravada.estado, gravada.ordens):
                raise RodadaDivergente(
                    f"retomada divergente: a Conta refeita no fechamento de {gravada.fechamento} difere da gravada em "
                    f"{self.conta} ({ARQUIVO_ESTADO_CONTA} + {ARQUIVO_ORDENS})"
                )
            self.conta_gravada = None
        _gravar_conta(self.conta, texto, ordens)

    def _decisao(self, t: date) -> list[Ordem]:
        registro = self.diretorio / PASTA_DECISOES / t.isoformat()
        ws_dir = self.diretorio / PASTA_WS / t.isoformat()
        lido = _ler_registro(registro)
        if lido is not None and lido.concluida:
            _apagar_ws(ws_dir)  # sobra de uma execução morta depois da Decisão
            return ordens_da_decisao(registro, lido.resumo.status)
        if lido is not None and lido.resumo.status == "violacao":
            raise _Parada(
                "invalida", f"a Decisão de {t} violou a guarda de escrita (registro em {registro})", "violacao"
            )
        if self.conta_gravada is not None:
            raise RodadaDivergente(
                f"retomada divergente: a Decisão de {t} não está concluída, mas a Conta gravada já é do fechamento de "
                f"{self.conta_gravada.fechamento} (posterior)",
                em_decisao=True,
            )
        if lido is not None:  # pausa
            arquivar(registro, "pausa")
        elif tem_registro_parcial(registro):
            arquivar(registro, "interrompida")
        _apagar_ws(ws_dir)
        gravar_estado(self.diretorio, self.estado("rodando", t, fase="decisao", decisao_em=t))
        return self._decidir(t, registro, ws_dir)

    def _decidir(self, t: date, registro: Path, ws_dir: Path) -> list[Ordem]:
        amb, versao = self.amb, self.versao
        try:
            conferir_vault_da_versao(versao, amb.vault)
        except VaultDivergente as erro:
            raise _Parada(
                "pausada",
                f"o Vault mudou no meio da Rodada (antes da Decisão de {t}): {erro}; volte o Vault e retome",
                "vault_divergente",
            ) from erro
        registro.mkdir(parents=True, exist_ok=True)
        calendario = calendario_da_base(self.cfg_dados.parquet_dir)
        politica = self.modo.copia  # RF-07: a cópia do anonimizado não tem Casos nem datas do materializador
        try:
            copia = materializar(amb.vault, t, destino=amb.copias, calendario=calendario, copia=politica)
        except VazamentoNaCopia as erro:
            na_copia = [{"arquivo": f"vault/{a}", "tipo": "nota_oculta", "trecho": n} for a, n in erro.ocorrencias]
            gravar_atomico(registro / ARQUIVO_VAZAMENTO, texto_json(na_copia))
            raise self._invalida(f"vazamento na cópia do Vault em {t}: {erro}", "vazamento") from erro
        ws = criar_workspace(ws_dir, copia)
        contexto = contexto_de_d(
            t, ws, versao, conta=self.conta, cfg_dados=self.cfg_dados, permitir_nao_apta=False, modo=self.modo
        )
        snapshot = contexto.snapshot
        snapshot.gravar_mapa(registro / ARQUIVO_ANONIMIZACAO)  # fora do ws/ (nada no nomeado)
        ocultas = termos_ocultos(amb.vault, t, copia=politica)
        ocorrencias = snapshot.escanear(ws.snapshot, notas_ocultas=ocultas)
        ocorrencias += _no_vault(snapshot.escanear_vault(ws.vault))
        gravar_atomico(registro / ARQUIVO_VAZAMENTO, texto_json([asdict(o) for o in ocorrencias]))
        compactar(ws.snapshot, registro / ARQUIVO_SNAPSHOT)
        if ocorrencias:
            _apagar_ws(ws_dir)
            primeira = ocorrencias[0]
            raise self._invalida(
                f"vazamento no Snapshot ou na cópia do Vault de {t}: {len(ocorrencias)} ocorrência(s), a 1ª {primeira}",
                "vazamento",
            )
        r = decidir(
            versao,
            ws,
            contexto.ctx,
            registro=registro,
            rotulo_data=snapshot.rotulo_d,
            anon=contexto.desanonimizador(),
            timeout_s=amb.timeout_s,
            repo=amb.repo,
            codigo=self.codigo,
        )
        _apagar_ws(ws_dir)
        self.recontar()
        ordens = ordens_da_decisao(registro, r.status)
        uso = r.uso()
        anotar_log(
            self.diretorio,
            f"{t}: {r.status} ({len(ordens)} Ordens, {uso.tentativas} tentativa(s), {uso.duracao_s:.1f} s, "
            f"US$ {uso.custo_usd:.4f}){'' if r.status == 'valida' else ': ' + r.motivo}",
        )
        if self.ao_decidir is not None:
            self.ao_decidir(AvisoDecisao(t, r.status, len(ordens), self.estado("rodando", t)))
        if r.status == "pausa":
            raise _Parada("pausada", f"limite de uso na Decisão de {t}: {r.motivo}", "limite_de_uso")
        if r.status == "violacao":
            raise self._invalida(f"violação da guarda de escrita na Decisão de {t}: {r.motivo}", "violacao")
        return ordens

    def _invalida(self, motivo: str, causa: CausaParada) -> _Parada:
        self.recontar()
        return _Parada("invalida", motivo, causa)

    def parar(self, status: StatusRodada, motivo: str, *, causa: CausaParada, em_decisao: bool) -> EstadoRodada:
        """Grava e devolve o `estado.json` de uma parada no pregão corrente (`em_decisao`: a Decisão dele ficou
        pendente)."""
        decisao_em = self.ultimo if em_decisao else None
        estado = self.estado(
            status,
            self.ultimo,
            motivo=motivo,
            causa=causa,
            fase="decisao" if em_decisao else "motor",
            decisao_em=decisao_em,
        )
        gravar_estado(self.diretorio, estado)
        anotar_log(self.diretorio, f"{status}: {motivo}")
        return estado


def _invalidar_na_abertura(diretorio: Path, motivo: str) -> None:
    """Grava `invalida` (causa `divergencia`) no `estado.json` como está (a posição da parada anterior)."""
    estado = ler_estado(diretorio).model_copy(update={"status": "invalida", "motivo": motivo, "causa": "divergencia"})
    gravar_estado(diretorio, estado)
    anotar_log(diretorio, f"invalida: {motivo}")


def executar(
    diretorio: Path,
    config: ConfigRodada,
    preparo: Preparo,
    amb: Ambiente,
    ao_decidir: AoDecidir | None,
) -> DesfechoRodada:
    """Roda o Split inteiro (dentro da trava), refazendo com as Decisões gravadas o que já foi decidido."""
    try:
        execucao = _Execucao.abrir(diretorio, preparo, amb, ao_decidir)
    except RodadaDivergente as erro:
        # o disco já diverge antes de o motor andar: a Rodada fica inválida onde parou
        _invalidar_na_abertura(diretorio, str(erro))
        raise
    gravar_estado(diretorio, execucao.estado("rodando", None))
    try:
        gravada = rodar_decisor_e_gravar(
            execucao.fabrica,
            PedidoBacktest(config.split, incluir_teste=config.incluir_teste),
            preparo.versao.cfg(),
            runs=amb.runs_backtest,
            destino=diretorio / PASTA_BACKTEST,
            cfg_dados=execucao.cfg_dados,
        )
        # as Decisões que o Split deixa o revisor ver, junto da visão do motor (antes de a Rodada constar concluída;
        # um registro fora do formato é `RodadaDivergente`: a Rodada fica inválida, não presa em `rodando`)
        exportar_ao_revisor(diretorio, config, gravada.diretorio)
    except _Parada as parada:
        # toda `_Parada` sai da Decisão do pregão corrente (uma Data)
        estado = execucao.parar(parada.status, parada.motivo, causa=parada.causa, em_decisao=True)
        return DesfechoRodada(diretorio, config, estado, relatorio=gravar_relatorio(diretorio, amb))
    except RodadaDivergente as erro:
        execucao.parar("invalida", str(erro), causa="divergencia", em_decisao=erro.em_decisao)
        gravar_relatorio(diretorio, amb)
        raise
    execucao.recontar()
    alvo = gravada.metricas.metrica_alvo
    estado = execucao.estado("concluida", preparo.pregoes[-1]).model_copy(
        update={
            "backtest": PASTA_BACKTEST,
            "metrica_alvo": alvo.valor,
            "violacao_drawdown": alvo.violacao_drawdown,
        }
    )
    gravar_estado(diretorio, estado)
    sharpe = "n/d" if alvo.valor is None else f"{alvo.valor:.2f}"
    anotar_log(
        diretorio,
        f"concluída: {estado.decisoes.valida} válidas, {estado.decisoes.sem_novas_posicoes} sem novas posições, "
        f"{len(gravada.ordens)} Ordens; Sharpe sobre o CDI {sharpe}; artefatos em {PASTA_BACKTEST}/",
    )
    contaminacao = registrar_ao_concluir(diretorio, config, amb.runs)
    return DesfechoRodada(diretorio, config, estado, gravada, contaminacao, gravar_relatorio(diretorio, amb))
