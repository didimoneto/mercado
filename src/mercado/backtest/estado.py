"""Estado do motor entre pregões (`EstadoMotor`), as fases do pregão (`plano`) e o JSON do estado, para o Paper
trading avançar uma Conta simulada persistida um pregão por vez (RF-38; `Motor.estado()` / `Motor.retomar(...)`,
`backtest.avanco`).

`EstadoMotor` é tudo o que um pregão lê do anterior: a Conta (caixa, posições, estruturas, direitos a proventos, IR a
pagar, crédito de IRRF e prejuízos), as Ordens aceitas na fila do leilão seguinte, as saídas agendadas (ações por
ativo, estruturas por Tese), o último negócio de cada ativo com posição (deslistagem), a quantidade de cada posição
no fechamento de cada pregão (data-com dos proventos), o caixa do fechamento anterior (CDI), os pregões do mês ainda
não apurados no IR, os preços do último fechamento, os dois marcos das fases do pregão (ADR 0011) e os contadores. A
configuração do backtest vai junto: a Conta segue com as Regras com que foi criada (o revisor não mexe no Paper
trading, ADR 0014). É o próprio estado que o `Motor` muda pregão a pregão (um objeto só: `Motor.estado()` é uma cópia
dele e `Motor.retomar` o assume). O que só vive dentro de um pregão (visão do painel, execuções e frações do pregão,
extremos do dia, CDI creditado no dia: `motor._Pregao`) não entra; o histórico (execuções, posições, eventos, IR,
patrimônio) também não: vai para os Parquets da Conta.

Fases (ADR 0011): `EstadoMotor.fase` diz onde o motor parou — `nova` (nenhum pregão), `no_fechamento` (o último
pregão processado até o fechamento, esperando as Ordens dele) ou `completa`. `plano(estado, ordens, pregao, seguinte)`
é a única máquina das fases: diz o que um avanço faz (o pregão inteiro, só até o fechamento, só as Ordens do
fechamento à espera, ou nada — o avanço repetido) ou recusa (`PregaoForaDeOrdem`, `OrdensDivergentes`,
`OrdensDeVariosPregoes`). `Motor.avancar` e `avanco.avancar_conta` usam os dois.

JSON (`para_json` / `de_json`, genéricos para quem embrulha o estado num dataclass próprio, como a Conta do Paper
trading): `pydantic.TypeAdapter` sobre os dataclasses, num envelope `{"versao": ..., "estado": ...}`. `Decimal` vira o
texto exato (`str`, inclusive expoente: o caixa leva o CDI sem arredondar), datas em ISO, dicionários na ordem de
inserção, a fila com a etiqueta `tipo` de cada membro (`risco.Abertura.tipo`...: `Fechamento` e
`FechamentoEstrutura` têm os mesmos campos). A leitura é estrita (`CONFIG_ESTADO`: tipos sem conversão, campo
sobrando recusado em todo dataclass aninhado; campo faltando recusado no `EstadoMotor`, que não tem valor padrão — nos
dataclasses aninhados com padrão, como `Conta.estruturas`, vale o padrão) e recusa número com casas decimais (um
`Decimal` passaria por `float`); qualquer recusa é `EstadoInvalido`. Voltar do JSON dá um estado igual (`==`) ao
gravado.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field, TypeAdapter, ValidationError

from mercado.backtest.config import CfgBacktest
from mercado.backtest.conta import Conta
from mercado.backtest.execucao import Saida
from mercado.backtest.ir import PregaoIR
from mercado.backtest.motor_opcoes import EncerramentoAgendado
from mercado.backtest.ordens import Ordem
from mercado.backtest.risco import NaFila

VERSAO_ESTADO = 2
"""Versão do formato de `estado.json` (muda quando um campo do estado muda). 2: codec pydantic, fila etiquetada por
`tipo`."""
CONFIG_ESTADO = ConfigDict(strict=True, extra="forbid")
"""A leitura do estado (vale para os dataclasses aninhados): sem conversão de tipos, sem campo a mais."""


class EstadoInvalido(ValueError):
    """O JSON não é um estado do motor desta versão (campo faltando ou sobrando, tipo errado, versão diferente)."""


class PregaoForaDeOrdem(ValueError):
    """O pregão pedido não é o que falta: já processado, pula um pregão, ou com as Ordens do anterior pendentes."""


class OrdensDivergentes(ValueError):
    """Avanço repetido num pregão já completo com Ordens diferentes das recebidas nele."""


class OrdensDeVariosPregoes(ValueError):
    """As Ordens de um avanço têm Datas de decisão diferentes (um avanço é um pregão)."""


Fase = Literal["nova", "no_fechamento", "completa"]
"""Onde o motor parou: nenhum pregão; o último só até o fechamento (esperando as Ordens dele); o último completo."""
Feito = Literal["pregao", "fechamento", "ordens", "nada"]
"""O que um avanço faz: o pregão inteiro, só até o fechamento (esperando as Ordens), só as Ordens de um pregão já no
fechamento, ou nada (o avanço repetido)."""


@dataclass
class EstadoMotor:
    """O que um pregão do motor lê do anterior (ver o módulo), mudado pelo `Motor` pregão a pregão. Sem valores
    padrão: um campo faltando no JSON é recusado (`EstadoMotor.inicial` monta o estado de antes do primeiro pregão)."""

    __pydantic_config__ = CONFIG_ESTADO

    cfg: CfgBacktest
    capital_inicial: Decimal
    conta: Conta
    fila: list[Annotated[NaFila, Field(discriminator="tipo")]]
    """As Ordens aceitas no passo 10, para o leilão do pregão seguinte."""
    saidas: dict[str, Saida]
    """A saída agendada de cada ativo para o próximo leilão de abertura (no máximo uma; fica até executar ou até a
    posição sair: as sem posição são descartadas no fim do passo 3). Uma saída que só encontra ações cobertas por
    venda coberta continua agendada (`saida_adiada` a cada pregão) até a cobertura acabar ou o exercício levar as
    ações: uma saída não se perde."""
    encerramentos_opcoes: dict[str, EncerramentoAgendado]
    """O encerramento agendado de cada estrutura (por Tese) para o próximo leilão com negócio em todas as pernas
    (`motor_opcoes.OrquestradorOpcoes`, que o muda no lugar)."""
    ultimo_negocio: dict[str, date]
    """Pregão do último negócio de cada ativo com posição (marcação), para a deslistagem."""
    fechamentos: list[date]
    quantidades: list[dict[str, int]]
    """Quantidade de cada posição no fechamento de cada pregão de `fechamentos` (a posição da data-com)."""
    quantidades_iniciais: dict[str, int]
    """As da Conta recebida pelo primeiro motor (antes do primeiro fechamento)."""
    caixa_fechamento_anterior: Decimal | None
    pregoes_ir_do_mes: list[PregaoIR]
    """Os pregões já classificados do mês ainda não apurado."""
    precos_fechamento: dict[str, Decimal]
    ultimo_fechamento: date | None
    ultimo_recebimento: date | None
    ordens_do_ultimo_recebimento: str | None
    """sha256 das Ordens recebidas no `ultimo_recebimento` (`hash_das_ordens`: o avanço repetido as confere)."""
    ordens_recebidas: int
    marcacoes_por_modelo: int
    """Marcações de pernas sem negócio no pregão (`motor_opcoes.OrquestradorOpcoes.marcacoes_por_modelo`)."""

    @classmethod
    def inicial(
        cls, cfg: CfgBacktest, conta: Conta | None = None, capital_inicial: Decimal | None = None
    ) -> EstadoMotor:
        """O estado antes do primeiro pregão: a `conta` recebida (padrão: nova, com o capital inicial de `cfg`) e o
        `capital_inicial` (padrão: o de `cfg`), nada processado. `EstadoMotor.inicial(cfg) == Motor.novo(painel,
        cfg).estado()`, sem precisar de painel (a criação de uma Conta do Paper trading)."""
        conta = conta if conta is not None else Conta.nova(cfg.capital_inicial)
        return cls(
            cfg=cfg,
            capital_inicial=cfg.capital_inicial if capital_inicial is None else capital_inicial,
            conta=conta,
            fila=[],
            saidas={},
            encerramentos_opcoes={},
            ultimo_negocio={},
            fechamentos=[],
            quantidades=[],
            quantidades_iniciais={a: p.quantidade for a, p in conta.posicoes.items()},
            caixa_fechamento_anterior=None,
            pregoes_ir_do_mes=[],
            precos_fechamento={},
            ultimo_fechamento=None,
            ultimo_recebimento=None,
            ordens_do_ultimo_recebimento=None,
            ordens_recebidas=0,
            marcacoes_por_modelo=0,
        )

    @property
    def fase(self) -> Fase:
        if self.ultimo_fechamento is None:
            return "nova"
        return "completa" if self.ultimo_recebimento == self.ultimo_fechamento else "no_fechamento"


@dataclass(frozen=True)
class Plano:
    """O que um avanço faz no `pregao` (ver `plano`)."""

    pregao: date
    feito: Feito


def plano(
    estado: EstadoMotor,
    ordens: Sequence[Ordem] | None,
    pregao: date | None = None,
    seguinte: Callable[[], date] | None = None,
) -> Plano:
    """O que um avanço do motor em `estado` faz (as fases do ADR 0011, num lugar só), ou a recusa.

    - `ordens=None`: só até o fechamento do pregão seguinte; com o motor já no fechamento de `pregao` (ou de um
      pregão qualquer, sem `pregao`), nada.
    - Ordens: o `pregao` delas é o pedido, ou a Data de decisão delas (todas a mesma: `OrdensDeVariosPregoes`), ou,
      sem nenhuma (a lista vazia não tem data), o último fechamento — Ordens sem data nunca abrem um pregão novo: para
      o pregão seguinte inteiro sem Ordens, peça o `pregao`. No fechamento à espera, recebe-as; num pregão completo, as
      mesmas Ordens não fazem nada e outras levantam `OrdensDivergentes`; no pregão seguinte, o pregão inteiro.
    - Um pregão já passado, ou adiante com as Ordens do fechamento pendentes, é `PregaoForaDeOrdem`; o pregão novo
      precisa ser `seguinte()` (lido só quando precisa; sem `seguinte`, quem executa confere: `Motor` pelo painel).
    """
    if pregao is None and ordens:
        datas = {o.data_decisao for o in ordens}
        if len(datas) > 1:
            raise OrdensDeVariosPregoes(f"Ordens de {len(datas)} Datas de decisão: {sorted(map(str, datas))}")
        (pregao,) = datas
    fechado, fase = estado.ultimo_fechamento, estado.fase
    if pregao is None and (ordens is not None or fase == "no_fechamento"):
        if fechado is None:
            raise PregaoForaDeOrdem("nenhuma Ordem e nenhum pregão processado: informe o pregão")
        pregao = fechado
    if fechado is not None and pregao is not None and pregao <= fechado:
        if pregao < fechado:
            raise PregaoForaDeOrdem(f"o pregão {pregao} já foi processado (último: {fechado})")
        if ordens is None:
            return Plano(pregao, "nada")
        if fase == "no_fechamento":
            return Plano(pregao, "ordens")
        if hash_das_ordens(ordens) != estado.ordens_do_ultimo_recebimento:
            raise OrdensDivergentes(f"o pregão {pregao} já recebeu outras Ordens: avançar de novo não as troca")
        return Plano(pregao, "nada")
    if fase == "no_fechamento":
        raise PregaoForaDeOrdem(f"receba as Ordens de {fechado} (a Conta parou no fechamento dele) antes de avançar")
    if seguinte is not None:
        esperado = seguinte()
        if pregao is not None and pregao != esperado:
            raise PregaoForaDeOrdem(f"o pregão a processar é {esperado}, não {pregao}")
        pregao = esperado
    if pregao is None:
        raise PregaoForaDeOrdem("sem o pregão a processar")
    return Plano(pregao, "fechamento" if ordens is None else "pregao")


def hash_das_ordens(ordens: Iterable[Ordem]) -> str:
    """sha256 das Ordens na ordem recebida (o JSON de cada uma, uma por linha): o que o avanço repetido confere."""
    return hashlib.sha256("".join(o.model_dump_json() + "\n" for o in ordens).encode()).hexdigest()


# --- JSON ------------------------------------------------------------------------------------------------------------


def estado_para_json(estado: EstadoMotor) -> str:
    """O estado como JSON (texto determinístico: mesma entrada, mesmos bytes)."""
    return para_json(EstadoMotor, estado)


def estado_de_json(texto: str) -> EstadoMotor:
    """O estado gravado por `estado_para_json` (`EstadoInvalido` se não for um estado desta versão)."""
    return de_json(EstadoMotor, texto)


_ADAPTADORES: dict[type[Any], TypeAdapter[Any]] = {}


def _adaptador[T](tipo: type[T]) -> TypeAdapter[T]:
    """O `TypeAdapter` de `tipo`, montado uma vez (na primeira gravação ou leitura, com os módulos já carregados)."""
    if tipo not in _ADAPTADORES:
        _ADAPTADORES[tipo] = TypeAdapter(tipo)
    adaptador: TypeAdapter[T] = _ADAPTADORES[tipo]
    return adaptador


def para_json[T](tipo: type[T], valor: T) -> str:
    """`valor` (um dataclass do tipo `tipo` feito dos tipos do estado) como JSON `{"versao": ..., "estado": ...}`."""
    dados = {"versao": VERSAO_ESTADO, "estado": _adaptador(tipo).dump_python(valor, mode="json")}
    return json.dumps(dados, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _sem_casas(texto: str) -> object:
    raise EstadoInvalido(f"número com casas decimais no estado ({texto}): Decimal vai como texto")


def de_json[T](tipo: type[T], texto: str) -> T:
    """O valor gravado por `para_json(tipo, ...)` (`EstadoInvalido` se não for um `tipo` desta versão)."""
    try:
        dados = json.loads(texto, parse_float=_sem_casas)
    except json.JSONDecodeError as erro:
        raise EstadoInvalido(f"estado não é JSON: {erro}") from erro
    if not isinstance(dados, dict) or set(dados) != {"versao", "estado"}:
        raise EstadoInvalido("o JSON do estado precisa de exatamente `versao` e `estado`")
    if dados["versao"] != VERSAO_ESTADO:
        raise EstadoInvalido(f"estado na versão {dados['versao']!r}; esta é a {VERSAO_ESTADO}")
    # Pelo texto JSON (não pelo objeto Python): no modo estrito, data ISO e Decimal só vêm como texto do JSON.
    try:
        return _adaptador(tipo).validate_json(json.dumps(dados["estado"]))
    except ValidationError as erro:
        raise EstadoInvalido(f"{tipo.__name__} inválido\n{erro}") from erro
