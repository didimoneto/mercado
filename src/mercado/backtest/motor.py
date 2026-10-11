"""Laço do motor por pregão, na ordem fixa dos passos da techspec ("Ordem dos passos dentro do pregão t").

1. `painel.em(t)`;
2. eventos corporativos com data-ex = t (no-op explícito: entra com os eventos);
3. execução, no leilão de abertura de t, das Ordens aceitas em t−1;
4. gatilhos de stop/alvo sobre mínima e máxima de t (no-op explícito: entra com os gatilhos);
5. créditos de proventos (no-op explícito) e rendimento do CDI sobre o caixa do fechamento de t−1;
6. vencimentos e exercícios de opções (no-op explícito: entra com as opções);
7. prazos vencidos → saída agendada (no-op explícito: entra com os gatilhos);
8. marcação a mercado no fechamento de t e registro do patrimônio;
9. apuração e pagamento de IR (no-op explícito: entra com o IR mensal);
10. recebimento das Ordens com `data_decisao = t`: validação e dimensionamento (`risco.avaliar_ordem`), aberturas e
    fechamentos na fila para t+1 e ajustes de gatilhos aplicados já em t, depois de validados pelas Regras de risco
    (fechamentos e ajustes antes das aberturas, para a abertura contar com o caixa que o fechamento libera; no leilão
    de t+1 as vendas executam antes das compras).

Os passos são métodos `_passo_<nome>`: os 1–9, na ordem, em `Motor.PASSOS_ATE_FECHAMENTO` (todos `(motor, t)`) e o
10º é `_passo_ordens(t, ordens)`; `PASSOS` são os nomes dos 10. `processar_ate_fechamento(t)` roda os passos 1–9 e
`receber_ordens(t, ordens)` o passo 10 (as duas fases do ADR 0011). `rodar` encadeia as duas por todos os pregões
da Rodada. CDI: o caixa no fechamento de t−1 rende o CDI de t−1 (% ao dia, liberado em t), creditado no passo 5 de t
sem arredondar; no primeiro pregão da Rodada não há rendimento. Se o CDI de t−1 faltar na base, vale o último
liberado (registrado como `cdi_ausente`).

`resultado()` leva uma cópia da Conta (não muda quando o motor avança, como no Paper trading).

Retorno da Rodada: sobre `capital_inicial`, que é o de `cfg` numa Conta nova, o caixa de uma Conta recebida sem
posições ou, se a Conta recebida tem posições, o valor informado no construtor (obrigatório nesse caso).
"""

from __future__ import annotations

import copy
import logging
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import ClassVar, Literal

from mercado.backtest.config import CfgBacktest
from mercado.backtest.conta import ZERO, Conta
from mercado.backtest.execucao import Execucao, NaoExecutada, executar
from mercado.backtest.ordens import CONTRATO_ORDEM, Ordem
from mercado.backtest.painel import PainelPIT, VisaoPregao
from mercado.backtest.risco import Abertura, Ajuste, Comprometido, Fechamento, NaFila, Recusada, avaliar_ordem

log = logging.getLogger(__name__)

_CEM = Decimal(100)
_PRIORIDADE_NO_RECEBIMENTO = {"fechar": 0, "ajustar": 1, "abrir": 2}

TipoEvento = Literal[
    "ordem_recebida",
    "ordem_recusada",
    "ordem_aceita",
    "ordem_ajustada",
    "ajuste_gatilhos",
    "execucao",
    "nao_executada",
    "cdi_ausente",
]
"""Os tipos de fato da trilha de auditoria (as métricas filtram por eles); gatilhos, proventos, exercícios e IR entram
com as tarefas que os simulam."""


@dataclass(frozen=True)
class Evento:
    """Um fato da simulação (trilha de auditoria): Ordem recebida, recusada, aceita, ajustada, executada..."""

    data: date
    tipo: TipoEvento
    ativo: str | None
    id_tese: str | None
    detalhe: str


@dataclass(frozen=True)
class PatrimonioDia:
    data: date
    caixa: Decimal
    valor_posicoes: Decimal
    patrimonio: Decimal
    cdi: Decimal | None
    """Taxa (% ao dia) creditada no pregão sobre o caixa do fechamento anterior (None sem rendimento)."""
    rendimento_cdi: Decimal
    ibov: Decimal | None


@dataclass(frozen=True)
class ResultadoRodada:
    inicio: date
    fim: date
    contrato_ordem: int
    cfg: CfgBacktest
    capital_inicial: Decimal
    patrimonio: tuple[PatrimonioDia, ...]
    execucoes: tuple[Execucao, ...]
    nao_executadas: tuple[NaoExecutada, ...]
    recusadas: tuple[Recusada, ...]
    eventos: tuple[Evento, ...]
    conta: Conta
    """Cópia da Conta no último pregão processado (não acompanha o motor depois de `resultado()`)."""
    acessos_painel: int

    @property
    def patrimonio_final(self) -> Decimal:
        return self.patrimonio[-1].patrimonio

    @property
    def retorno(self) -> Decimal:
        return self.patrimonio_final / self.capital_inicial - 1


@dataclass
class _Estado:
    fila: list[NaFila] = field(default_factory=list)
    caixa_fechamento_anterior: Decimal | None = None
    ultimo_fechamento: date | None = None
    ultimo_recebimento: date | None = None
    precos_fechamento: dict[str, Decimal] = field(default_factory=dict)
    cdi_do_dia: Decimal | None = None
    rendimento_do_dia: Decimal = ZERO


class Motor:
    """Simula a Conta sobre o `painel` com as Regras de `cfg` (Conta nova com o capital inicial, se não vier uma)."""

    def __init__(
        self,
        painel: PainelPIT,
        cfg: CfgBacktest,
        conta: Conta | None = None,
        *,
        capital_inicial: Decimal | None = None,
    ):
        self.painel = painel
        self.cfg = cfg
        self.conta = conta if conta is not None else Conta.nova(cfg.capital_inicial)
        self.capital_inicial = _capital_inicial(conta, cfg, capital_inicial)
        self.patrimonio: list[PatrimonioDia] = []
        self.execucoes: list[Execucao] = []
        self.nao_executadas: list[NaoExecutada] = []
        self.recusadas: list[Recusada] = []
        self.eventos: list[Evento] = []
        self._estado = _Estado()
        self._visao: VisaoPregao | None = None

    # --- Rodada -------------------------------------------------------------------------------------------------

    def rodar(self, ordens: Iterable[Ordem], inicio: date | None = None, fim: date | None = None) -> ResultadoRodada:
        """Simula de `inicio` a `fim` (padrão: o período do painel) com as Ordens dadas (de qualquer data)."""
        inicio = inicio or self.painel.inicio
        fim = fim or self.painel.fim
        pregoes = [t for t in self.painel.pregoes if inicio <= t <= fim]
        if not pregoes or pregoes[0] != inicio or pregoes[-1] != fim:
            raise ValueError(f"início ({inicio}) e fim ({fim}) precisam ser pregões do painel")
        por_data: dict[date, list[Ordem]] = defaultdict(list)
        dentro = set(pregoes)
        for ordem in ordens:
            if ordem.data_decisao in dentro:
                por_data[ordem.data_decisao].append(ordem)
            else:
                # O evento fica datado no início: a trilha não sai do intervalo da Rodada.
                self._recusar(ordem, f"data de decisão {ordem.data_decisao} fora dos pregões da Rodada", inicio)
        for t in pregoes:
            self.processar_ate_fechamento(t)
            self.receber_ordens(t, por_data.get(t, []))
        for pendente in self._estado.fila:
            self._nao_executar(
                NaoExecutada(fim, pendente.ordem, pendente.quantidade, "a Rodada terminou antes do pregão de execução")
            )
        self._estado.fila = []
        return self.resultado()

    def resultado(self) -> ResultadoRodada:
        """O que a simulação produziu até o último pregão processado."""
        if not self.patrimonio:
            raise ValueError("nenhum pregão processado")
        return ResultadoRodada(
            inicio=self.patrimonio[0].data,
            fim=self.patrimonio[-1].data,
            contrato_ordem=CONTRATO_ORDEM,
            cfg=self.cfg,
            capital_inicial=self.capital_inicial,
            patrimonio=tuple(self.patrimonio),
            execucoes=tuple(self.execucoes),
            nao_executadas=tuple(self.nao_executadas),
            recusadas=tuple(self.recusadas),
            eventos=tuple(self.eventos),
            conta=copy.deepcopy(self.conta),
            acessos_painel=self.painel.acessos,
        )

    # --- as duas fases do pregão (ADR 0011) ---------------------------------------------------------------------

    def processar_ate_fechamento(self, t: date) -> Conta:
        """Passos 1–9 do pregão `t`; devolve a Conta no fechamento de `t`."""
        if self._estado.ultimo_fechamento is not None and t <= self._estado.ultimo_fechamento:
            raise ValueError(f"o pregão {t} já foi processado (último: {self._estado.ultimo_fechamento})")
        if (
            self._estado.ultimo_fechamento is not None
            and self._estado.ultimo_recebimento != self._estado.ultimo_fechamento
        ):
            raise ValueError(f"receba as Ordens de {self._estado.ultimo_fechamento} antes de processar {t}")
        for passo in self.PASSOS_ATE_FECHAMENTO:
            passo(self, t)
        self._estado.ultimo_fechamento = t
        return self.conta

    def receber_ordens(self, t: date, ordens: Iterable[Ordem]) -> None:
        """Passo 10 do pregão `t`: valida e dimensiona as Ordens decididas no fechamento de `t` (fila para t+1)."""
        if self._estado.ultimo_fechamento != t or self._estado.ultimo_recebimento == t:
            raise ValueError(f"receber_ordens({t}) só depois de processar_ate_fechamento({t}) e uma vez por pregão")
        self._passo_ordens(t, list(ordens))
        self._estado.ultimo_recebimento = t

    # --- passos -------------------------------------------------------------------------------------------------

    def _passo_painel(self, t: date) -> None:
        self._visao = self.painel.em(t)
        self._estado.cdi_do_dia = None
        self._estado.rendimento_do_dia = ZERO

    def _passo_eventos_corporativos(self, t: date) -> None:
        log.debug("%s passo 2 (eventos corporativos): ainda não simulado", t)

    def _passo_execucao(self, t: date) -> None:
        fila, self._estado.fila = self._estado.fila, []
        visao = self._visao_de(t)
        # Vendas antes das compras: o caixa da venda paga a compra do mesmo leilão.
        for aceita in sorted(fila, key=lambda a: not isinstance(a, Fechamento)):
            resultado = executar(aceita, visao, self.conta, self.cfg)
            if isinstance(resultado, NaoExecutada):
                self._nao_executar(resultado)
                continue
            self.execucoes.append(resultado)
            detalhe = (
                f"{resultado.lado} {resultado.quantidade} a {resultado.preco} "
                f"(abertura {resultado.abertura.normalize():f}, {resultado.slippage_bps} bps), custo {resultado.custo}"
            )
            if resultado.motivo_parcial:
                detalhe += f"; parcial: {resultado.motivo_parcial}"
            self._registrar(t, "execucao", aceita.ordem, detalhe)

    def _passo_gatilhos(self, t: date) -> None:
        log.debug("%s passo 4 (gatilhos de stop/alvo): ainda não simulado", t)

    def _passo_proventos_e_cdi(self, t: date) -> None:
        anterior = self._estado.caixa_fechamento_anterior
        data_anterior = self._estado.ultimo_fechamento
        if anterior is None or data_anterior is None:
            return
        visao = self._visao_de(t)
        taxa = visao.cdi(data_anterior)
        if taxa is None:
            ultimo = visao.ultimo_cdi()
            if ultimo is None:
                self.eventos.append(Evento(t, "cdi_ausente", None, None, "nenhum CDI liberado: caixa sem rendimento"))
                return
            data_ultimo, taxa = ultimo
            self.eventos.append(
                Evento(t, "cdi_ausente", None, None, f"sem CDI de {data_anterior}; usado o de {data_ultimo}")
            )
        rendimento = anterior * taxa / _CEM
        self.conta.creditar(rendimento)
        self._estado.cdi_do_dia = taxa
        self._estado.rendimento_do_dia = rendimento

    def _passo_vencimentos(self, t: date) -> None:
        log.debug("%s passo 6 (vencimentos e exercícios): ainda não simulado", t)

    def _passo_prazos(self, t: date) -> None:
        log.debug("%s passo 7 (prazos vencidos): ainda não simulado", t)

    def _passo_marcacao(self, t: date) -> None:
        visao = self._visao_de(t)
        precos: dict[str, Decimal] = {}
        for ativo in self.conta.posicoes:
            barra = visao.ultima_barra(ativo)
            if barra is None:
                raise RuntimeError(f"posição em {ativo} sem nenhum preço até {t}")
            precos[ativo] = barra.fechamento
        valor = self.conta.valor_posicoes(precos)
        if self.conta.caixa < 0:
            raise RuntimeError(f"{t}: invariante da Conta quebrada (caixa {self.conta.caixa} negativo)")
        patrimonio = self.conta.caixa + valor
        self._estado.precos_fechamento = precos
        self._estado.caixa_fechamento_anterior = self.conta.caixa
        self.patrimonio.append(
            PatrimonioDia(
                data=t,
                caixa=self.conta.caixa,
                valor_posicoes=valor,
                patrimonio=patrimonio,
                cdi=self._estado.cdi_do_dia,
                rendimento_cdi=self._estado.rendimento_do_dia,
                ibov=visao.ibov(),
            )
        )

    def _passo_ir(self, t: date) -> None:
        log.debug("%s passo 9 (apuração de IR): ainda não simulado", t)

    def _passo_ordens(self, t: date, ordens: list[Ordem]) -> None:
        visao = self._visao_de(t)
        comprometido = Comprometido()
        # Fechamentos e ajustes antes das aberturas: o caixa que um fechamento libera vale para a abertura do dia.
        for ordem in sorted(ordens, key=lambda o: _PRIORIDADE_NO_RECEBIMENTO[o.acao]):
            self._registrar(t, "ordem_recebida", ordem, f"{ordem.acao} {ordem.instrumento} {ordem.ativo}")
            if ordem.data_decisao != t:
                self._recusar(ordem, f"data de decisão {ordem.data_decisao} recebida no pregão {t}", t)
                continue
            avaliacao = avaliar_ordem(
                ordem, visao, self.conta, self.cfg, precos=self._estado.precos_fechamento, comprometido=comprometido
            )
            match avaliacao:
                case Recusada(motivo=motivo):
                    self._recusar(ordem, motivo, t)
                case Ajuste(gatilhos=gatilhos):
                    self.conta.ajustar_gatilhos(ordem.ativo, gatilhos)
                    self._registrar(
                        t,
                        "ajuste_gatilhos",
                        ordem,
                        f"stop {gatilhos.stop}, alvo {gatilhos.alvo}, prazo {gatilhos.prazo_pregoes}",
                    )
                case Abertura(ajustes=ajustes):
                    for ajuste in ajustes:
                        self._registrar(t, "ordem_ajustada", ordem, ajuste)
                    self._enfileirar(t, avaliacao)
                case Fechamento():
                    self._enfileirar(t, avaliacao)

    def _enfileirar(self, t: date, aceita: NaFila) -> None:
        self._registrar(t, "ordem_aceita", aceita.ordem, f"quantidade {aceita.quantidade} para o pregão seguinte")
        self._estado.fila.append(aceita)

    PASSOS_ATE_FECHAMENTO: ClassVar[tuple[Callable[[Motor, date], None], ...]] = (
        _passo_painel,
        _passo_eventos_corporativos,
        _passo_execucao,
        _passo_gatilhos,
        _passo_proventos_e_cdi,
        _passo_vencimentos,
        _passo_prazos,
        _passo_marcacao,
        _passo_ir,
    )
    """Os passos 1–9 de cada pregão, na ordem (a fase `processar_ate_fechamento`; o 10º, `_passo_ordens`, é a fase
    `receber_ordens`)."""

    # --- registro -----------------------------------------------------------------------------------------------

    def _visao_de(self, t: date) -> VisaoPregao:
        if self._visao is None or self._visao.t != t:
            raise RuntimeError(f"passo do pregão {t} fora de ordem: o painel não está em {t}")
        return self._visao

    def _registrar(self, t: date, tipo: TipoEvento, ordem: Ordem, detalhe: str) -> None:
        self.eventos.append(Evento(t, tipo, ordem.ativo, ordem.id_tese, detalhe))

    def _recusar(self, ordem: Ordem, motivo: str, t: date) -> None:
        self.recusadas.append(Recusada(ordem, motivo))
        self._registrar(t, "ordem_recusada", ordem, motivo)

    def _nao_executar(self, nao: NaoExecutada) -> None:
        self.nao_executadas.append(nao)
        self._registrar(nao.data, "nao_executada", nao.ordem, nao.motivo)


PASSOS: tuple[str, ...] = (
    *(p.__name__.removeprefix("_passo_") for p in Motor.PASSOS_ATE_FECHAMENTO),
    Motor._passo_ordens.__name__.removeprefix("_passo_"),
)
"""Os nomes dos 10 passos de cada pregão, na ordem (o 10º, `ordens`, é a fase `receber_ordens`)."""


def _capital_inicial(conta: Conta | None, cfg: CfgBacktest, informado: Decimal | None) -> Decimal:
    if informado is not None:
        return informado
    if conta is None:
        return cfg.capital_inicial
    if not conta.posicoes:
        return conta.caixa
    raise ValueError("Conta recebida com posições: informe capital_inicial (base do retorno da Rodada)")
