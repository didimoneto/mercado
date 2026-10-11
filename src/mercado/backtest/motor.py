"""Laço do motor por pregão, na ordem fixa dos passos da techspec ("Ordem dos passos dentro do pregão t").

1. `painel.em(t)`;
2. eventos corporativos que ficam aplicáveis em t (data-ex = t, ou liberados depois do data-ex): direitos a
   proventos de quem tinha a posição no fechamento da data-com, desdobramentos/grupamentos/bonificações (quantidade,
   custo médio, gatilhos e fração em dinheiro), cancelamento das compras na fila decididas antes do data-ex de um
   desdobramento/grupamento/bonificação (como a B3 cancela as ofertas em aberto) e deslistagem (`backtest.eventos`,
   que decide e devolve os fatos; o motor só os registra);
3. execução, no leilão de abertura de t, das saídas agendadas (prazo, sobra de gatilho) e das Ordens aceitas em
   t−1 (vendas antes das compras);
4. gatilhos de stop/alvo sobre mínima e máxima de t, em todas as posições, inclusive as abertas no passo 3 (que
   viram day trade se saírem em t) (`backtest.gatilhos`);
5. créditos de proventos com data de crédito até t e rendimento do CDI sobre o caixa do fechamento de t−1;
6. opções (`backtest.exercicio`, via `motor_opcoes`): vencimento das estruturas cujo DATVEN chegou (exercício ou
   pó, pela regra da época) e, na data-com de um provento em dinheiro do objeto, o exercício antecipado das calls
   americanas das vendas cobertas quando o provento supera o valor extrínseco;
7. prazos vencidos → saída agendada para a abertura de t+1;
8. marcação a mercado no fechamento de t: o preço de fechamento de cada posição, o de cada perna de opção
   (`backtest.marcacao`: o negócio do pregão ou o modelo com a vol implícita do último negócio) e o registro da
   quantidade de cada posição (a posição da data-com dos proventos);
9. IR (`backtest.ir`): as alienações do pregão classificadas em comum e day trade (FIFO intradiário) com o IRRF do
   pregão; no último pregão do mês (ou no `fim` da Rodada), a apuração (isenção, compensação de prejuízos por
   categoria, IRRF abatido); no último pregão do mês, o débito do IRRF retido; no último pregão do mês seguinte, o
   DARF (sem caixa, paga-se o que der e o resto fica em atraso, pago no primeiro pregão com caixa);
10. recebimento das Ordens com `data_decisao = t`: validação e dimensionamento (`risco.avaliar_ordem`), aberturas e
    fechamentos na fila para t+1 e ajustes de gatilhos aplicados já em t, depois de validados pelas Regras de risco
    (fechamentos e ajustes antes das aberturas, para a abertura contar com o caixa que o fechamento libera; no leilão
    de t+1 as vendas executam antes das compras).

Os passos são métodos `_passo_<nome>`: os 1–9, na ordem, em `Motor.PASSOS_ATE_FECHAMENTO` (todos `(motor, t)`) e o
10º é `_passo_ordens(t, ordens)`; `PASSOS` são os nomes dos 10. `processar_ate_fechamento(t)` roda os passos 1–9 e
`receber_ordens(t, ordens)` o passo 10 (as duas fases do ADR 0011). O registro do patrimônio do fechamento de t
(caixa + posições pelos preços do passo 8) e do caixa que rende o CDI em t+1 é escrito uma única vez, no fim da
primeira fase, depois dos passos 1–9: todo movimento de caixa da fase (débitos de IR do passo 9 inclusive) já está
nele. `rodar` encadeia as duas por todos os pregões
da Rodada; no fim, as Ordens que ficaram na fila viram `NaoExecutada` e as saídas que ficaram agendadas são
registradas como `saida_adiada` (a Rodada terminou antes do leilão de execução). CDI: o caixa no fechamento de t−1
rende o CDI de t−1 (% ao dia, liberado em t), creditado no passo 5 de t sem arredondar; no primeiro pregão da Rodada
não há rendimento. Se o CDI de t−1 faltar na base, vale o último liberado (registrado como `cdi_ausente`).

`resultado()` leva uma cópia da Conta (não muda quando o motor avança, como no Paper trading).

Estado: o que passa de um pregão ao outro é um objeto só, o `backtest.estado.EstadoMotor` (Conta, fila, saídas,
marcos das fases, contadores), que o motor muda no lugar e divide com o orquestrador de opções; o que só vive dentro
do pregão fica em `_Pregao` (zerado no passo 1); o histórico (`patrimonio`, `execucoes`, `eventos`...) é do motor.

Paper trading (RF-38): `avancar(t, ordens)` é o atalho das duas fases para o pregão `t` (só a que falta, se o
fechamento de `t` já foi processado), idempotente no mesmo pregão com as mesmas Ordens; quais fases rodar é
`estado.plano` (a mesma máquina da Conta persistida), executado por `executar`. `estado()` é uma cópia do
`EstadoMotor` (serializável em JSON) e `Motor.retomar(painel, estado)` continua de uma cópia dele com outro painel,
então uma Conta persistida avança um pregão por processo (`backtest.avanco`).
Avançar pregão a pregão dá o mesmo que `rodar` no mesmo período; a diferença é só o fechamento da Rodada no `fim`
(a apuração do mês do `fim` quando ele não é o último pregão do mês e as Ordens e saídas pendentes registradas como
não executadas/adiadas), que o Paper trading não tem.

Log (`motor.log` da Rodada, `backtest.persistencia`): uma linha DEBUG por pregão no fechamento (patrimônio, caixa,
posições, pernas, execuções) e, no fim de `rodar`, o resumo da Rodada em INFO (período, pregões, patrimônio,
execuções, Ordens recebidas/recusadas/não executadas, marcações por modelo); nenhuma das duas usa o relógio. Os tipos
do resultado (`ResultadoRodada`, `PatrimonioDia`, `PosicaoDia`, `Evento`) ficam em `backtest.resultado`.

IR no passo 9, dois critérios separados. O último pregão do mês (`ultimo_pregao_do_mes`; por padrão, o pregão
seguinte a t no calendário da B3 do painel, `painel.calendario`, é de outro mês: o fim do painel não é fim de mês; se
o calendário não sabe o pregão seguinte, t não vence nada e o motor avisa no log) apura o mês
**e** vence os débitos do mês (IRRF retido do mês, DARF do mês anterior). O `fim` pedido a `rodar` também apura o
mês dele, mas não vence nada: numa Rodada que termina no meio do mês, o DARF do mês anterior que venceria no fim do
mês e o IRRF retido do mês apurado ficam em `conta.ir_pendente` (`conta.ir_a_pagar`) no `resultado()`, sem
pagamento. O DARF do último mês apurado vence no mês seguinte (RF-24), fora da Rodada, e também fica a pagar. Quem
avança pregão a pregão (Paper trading) passa outro critério em `ultimo_pregao_do_mes`. Um `Motor` roda uma Rodada
só: um segundo `rodar` (ou `rodar` depois de pregões processados à mão) é recusado.

Opções (`backtest.estruturas`): cada passo delega as estruturas a `Motor.opcoes` (`motor_opcoes.OrquestradorOpcoes`,
um método por passo: encerramentos agendados até haver negócio em todas as pernas, gatilhos e prazos, vencimento e
exercício, deslistagem e razão do objeto, marcação das pernas, ajuste de gatilhos aceito no passo 10 como
`risco.AjusteEstrutura`): o motor não tem caso especial por instrumento. As invariantes de cobertura
(`estruturas.verificar_cobertura`) são conferidas no fechamento de todo pregão, junto com o caixa.

Retorno da Rodada: sobre `capital_inicial`, que é o de `cfg` numa Conta nova, o caixa de uma Conta recebida sem
posições ou, se a Conta recebida tem posições, o valor informado no construtor (obrigatório nesse caso).
"""

from __future__ import annotations

import bisect
import copy
import logging
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import ClassVar

from mercado.backtest import eventos as ev
from mercado.backtest import ir
from mercado.backtest.config import CfgBacktest
from mercado.backtest.conta import ZERO, Conta, Posicao
from mercado.backtest.estado import EstadoMotor, Plano, PregaoForaDeOrdem, hash_das_ordens, plano
from mercado.backtest.estruturas import verificar_cobertura
from mercado.backtest.eventos import AjusteCorporativo, Credito
from mercado.backtest.execucao import (
    Execucao,
    MotivoSaida,
    NaoExecutada,
    Saida,
    SaidaAdiada,
    executar,
    executar_gatilho,
    executar_saida,
    liquidar_deslistado,
)
from mercado.backtest.gatilhos import prazo_vencido, verificar
from mercado.backtest.motor_opcoes import OrquestradorOpcoes
from mercado.backtest.ordens import CONTRATO_ORDEM, Gatilhos, Ordem
from mercado.backtest.painel import ATIVO_REFERENCIA, PainelPIT, VisaoPregao
from mercado.backtest.resultado import (
    Evento,
    PatrimonioDia,
    PosicaoDia,
    ResultadoRodada,
    TipoEvento,
    posicoes_do_fechamento,
)
from mercado.backtest.risco import (
    Abertura,
    AberturaEstrutura,
    Ajuste,
    AjusteEstrutura,
    Comprometido,
    Fechamento,
    FechamentoEstrutura,
    NaFila,
    Recusada,
    avaliar_ordem,
)
from mercado.regras.calendario import CalendarioIndisponivel

log = logging.getLogger(__name__)

_CEM = Decimal(100)
Decisor = Callable[[date, Conta], Sequence[Ordem]]
"""Quem decide Ordens no fechamento de cada pregão com a Conta de lá (`Motor.rodar(decisor=...)`)."""
_PRIORIDADE_NO_RECEBIMENTO = {"fechar": 0, "ajustar": 1, "abrir": 2}


@dataclass
class _Pregao:
    """O que só vive dentro de um pregão (zerado no passo 1; fora do `EstadoMotor`, que o pregão seguinte lê)."""

    execucoes_antes: int = 0
    """Índice, em `Motor.execucoes`, da primeira execução do pregão corrente (as do pregão vão para o IR)."""
    fracoes: list[ir.OperacaoIR] = field(default_factory=list)
    """Frações de ação liquidadas em eventos no pregão corrente (alienações para o IR)."""
    extremos: dict[str, tuple[Decimal, Decimal]] = field(default_factory=dict)
    """(mínima, máxima) de t de cada ação com posição que negociou em t (marcação)."""
    cdi: Decimal | None = None
    rendimento: Decimal = ZERO


class Motor:
    """Simula a Conta sobre o `painel` a partir de um `EstadoMotor` (a entrada canônica: o objeto que o motor muda
    pregão a pregão; ver `backtest.estado`). `Motor.novo` parte das Regras (`EstadoMotor.inicial`); `Motor.retomar`,
    de uma cópia de um estado gravado."""

    def __init__(
        self,
        painel: PainelPIT,
        estado: EstadoMotor,
        *,
        ultimo_pregao_do_mes: Callable[[date], bool] | None = None,
    ):
        """Assume `estado` como está (o mesmo objeto, não uma cópia)."""
        self.painel = painel
        self.ultimo_pregao_do_mes = ultimo_pregao_do_mes or self._ultimo_pregao_do_mes_no_calendario
        self._estado = estado
        self.patrimonio: list[PatrimonioDia] = []
        self.execucoes: list[Execucao] = []
        self.nao_executadas: list[NaoExecutada] = []
        self.recusadas: list[Recusada] = []
        self.eventos: list[Evento] = []
        self.creditos: list[Credito] = []
        self.ajustes_corporativos: list[AjusteCorporativo] = []
        self.apuracoes_ir: list[ir.ApuracaoMensal] = []
        self.pagamentos_ir: list[ir.PagamentoIR] = []
        self.posicoes: list[PosicaoDia] = []
        self.opcoes = OrquestradorOpcoes(
            estado,
            fato=self._fato,
            execucao=self._registrar_execucao,
            nao_executada=self._nao_executar,
            contar_pregoes=self._contar_pregoes_carregados,
        )
        """Os passos das estruturas de opções (sobre o mesmo `estado`)."""
        self._pregao = _Pregao()
        self._fim_da_rodada: date | None = None
        """Último pregão pedido a `rodar` (apura o mês dele no IR, sem vencer débitos); definido uma vez (um `rodar`
        por Motor)."""
        self._visao: VisaoPregao | None = None
        if (fechado := estado.ultimo_fechamento) is not None and estado.fase == "no_fechamento":
            self._visao = painel.em(fechado)  # retomado parado no fechamento: falta `receber_ordens` nele

    @property
    def cfg(self) -> CfgBacktest:
        return self._estado.cfg

    @property
    def conta(self) -> Conta:
        return self._estado.conta

    @property
    def capital_inicial(self) -> Decimal:
        return self._estado.capital_inicial

    @property
    def ordens_recebidas(self) -> int:
        return self._estado.ordens_recebidas

    # --- Rodada -------------------------------------------------------------------------------------------------

    def rodar(
        self,
        ordens: Iterable[Ordem],
        inicio: date | None = None,
        fim: date | None = None,
        *,
        decisor: Decisor | None = None,
    ) -> ResultadoRodada:
        """Simula de `inicio` a `fim` (padrão: o período do painel) com as Ordens dadas (de qualquer data). Uma vez por
        Motor, num Motor sem pregões processados.

        `decisor(t, conta)`, se vier, é chamado no fechamento de cada pregão `t` (depois dos passos 1–9, com a Conta
        de `t`) e devolve as Ordens decididas em `t`, recebidas no passo 10 junto com as do arquivo (as Estratégias de
        referência decidem assim, como o analista no Paper trading). Ele não pode mudar a Conta."""
        if self._fim_da_rodada is not None or self._estado.ultimo_fechamento is not None:
            raise ValueError("rodar só uma vez, num Motor sem pregões processados (crie um Motor por Rodada)")
        inicio = inicio or self.painel.inicio
        fim = fim or self.painel.fim
        pregoes = [t for t in self.painel.pregoes if inicio <= t <= fim]
        if not pregoes or pregoes[0] != inicio or pregoes[-1] != fim:
            raise ValueError(f"início ({inicio}) e fim ({fim}) precisam ser pregões do painel")
        self._fim_da_rodada = fim
        por_data: dict[date, list[Ordem]] = defaultdict(list)
        dentro = set(pregoes)
        for ordem in ordens:
            if ordem.data_decisao in dentro:
                por_data[ordem.data_decisao].append(ordem)
            else:
                # O evento fica datado no início: a trilha não sai do intervalo da Rodada.
                self._receber(ordem)
                self._recusar(ordem, f"data de decisão {ordem.data_decisao} fora dos pregões da Rodada", inicio)
        for t in pregoes:
            conta = self.processar_ate_fechamento(t)
            do_dia = por_data.get(t, [])
            if decisor is not None:
                do_dia = [*do_dia, *decisor(t, conta)]
            self.receber_ordens(t, do_dia)
        for pendente in self._estado.fila:
            self._nao_executar(
                NaoExecutada(fim, pendente.ordem, pendente.quantidade, "a Rodada terminou antes do pregão de execução")
            )
        self._estado.fila = []
        for saida in self._estado.saidas.values():
            self._fato(
                fim,
                "saida_adiada",
                saida.ativo,
                saida.id_tese,
                f"saída por {saida.motivo}: a Rodada terminou antes do leilão de execução",
            )
        self._estado.saidas = {}
        self.opcoes.pendentes_no_fim(fim)
        resultado = self.resultado()
        log.info(
            "Rodada de %s a %s: %d pregões, patrimônio %s -> %s; %d execuções; Ordens: %d entregues ao motor, "
            "%d recusadas pelo motor, %d não executadas; %d marcações de opções por modelo",
            resultado.inicio,
            resultado.fim,
            len(resultado.patrimonio),
            f"{resultado.capital_inicial:.2f}",
            f"{resultado.patrimonio_final:.2f}",
            len(resultado.execucoes),
            resultado.ordens_recebidas,
            len(resultado.recusadas),
            len(resultado.nao_executadas),
            resultado.marcacoes_por_modelo,
        )
        return resultado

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
            creditos=tuple(self.creditos),
            ajustes_corporativos=tuple(self.ajustes_corporativos),
            apuracoes_ir=tuple(self.apuracoes_ir),
            pagamentos_ir=tuple(self.pagamentos_ir),
            conta=copy.deepcopy(self.conta),
            acessos_painel=self.painel.acessos,
            fatos_opcoes=tuple(self.opcoes.fatos),
            marcacoes_por_modelo=self.opcoes.marcacoes_por_modelo,
            posicoes=tuple(self.posicoes),
            ordens_recebidas=self.ordens_recebidas,
        )

    # --- as duas fases do pregão (ADR 0011) ---------------------------------------------------------------------

    def processar_ate_fechamento(self, t: date) -> Conta:
        """Passos 1–9 do pregão `t` e o registro do fechamento; devolve a Conta no fechamento de `t`. `t` precisa ser
        o pregão seguinte ao último processado no painel (`PregaoForaDeOrdem`: nenhum pregão é pulado)."""
        # Invariantes das fases (quem avança passa antes por `estado.plano`, que recusa com a mesma razão).
        anterior = self._estado.ultimo_fechamento
        if anterior is not None and t <= anterior:
            raise PregaoForaDeOrdem(f"o pregão {t} já foi processado (último: {anterior})")
        if self._estado.fase == "no_fechamento":
            raise PregaoForaDeOrdem(f"receba as Ordens de {anterior} antes de processar {t}")
        if anterior is not None and self.painel.contar_pregoes(anterior, t) != 2:
            raise PregaoForaDeOrdem(f"{t} não é o pregão seguinte a {anterior} no painel (nenhum pregão é pulado)")
        for passo in self.PASSOS_ATE_FECHAMENTO:
            passo(self, t)
        self._registrar_fechamento(t)
        self._estado.ultimo_fechamento = t
        return self.conta

    def receber_ordens(self, t: date, ordens: Iterable[Ordem]) -> None:
        """Passo 10 do pregão `t`: valida e dimensiona as Ordens decididas no fechamento de `t` (fila para t+1)."""
        if self._estado.ultimo_fechamento != t or self._estado.ultimo_recebimento == t:
            raise ValueError(f"receber_ordens({t}) só depois de processar_ate_fechamento({t}) e uma vez por pregão")
        do_dia = list(ordens)
        self._passo_ordens(t, do_dia)
        self._estado.ultimo_recebimento = t
        self._estado.ordens_do_ultimo_recebimento = hash_das_ordens(do_dia)

    def avancar(self, t: date, ordens: Iterable[Ordem]) -> Conta:
        """Paper trading (RF-38): o pregão `t` inteiro — `processar_ate_fechamento(t)` e `receber_ordens(t, ordens)` —
        ou só a fase que falta (o fechamento de `t` já processado espera as Ordens). Devolve a Conta no fim do pregão.

        As fases são as de `estado.plano`: com `t` já completo e as mesmas Ordens, não muda nada (a mesma Conta,
        nenhum fato novo); outras Ordens para um pregão já completo levantam `OrdensDivergentes`; um pregão anterior
        ao último, adiante com as Ordens pendentes ou que pula um pregão do painel é `PregaoForaDeOrdem`. `rodar` é
        este mesmo encadeamento por todos os pregões, mais o fechamento da Rodada no `fim` (ver o módulo)."""
        do_dia = list(ordens)
        return self.executar(plano(self._estado, do_dia, t), do_dia)

    def executar(self, feito: Plano, ordens: Sequence[Ordem] | None) -> Conta:
        """Executa o `estado.plano` de um avanço (com as mesmas `ordens`): as fases que ele pede, nenhuma em `nada`."""
        if feito.feito in ("pregao", "fechamento"):
            self.processar_ate_fechamento(feito.pregao)
        if feito.feito in ("pregao", "ordens"):
            self.receber_ordens(feito.pregao, () if ordens is None else ordens)
        return self.conta

    # --- estado entre pregões (Paper trading) -------------------------------------------------------------------

    def estado(self) -> EstadoMotor:
        """O que o próximo pregão lê deste motor (`backtest.estado`; cópia: não acompanha o motor depois)."""
        return copy.deepcopy(self._estado)

    @classmethod
    def novo(
        cls,
        painel: PainelPIT,
        cfg: CfgBacktest,
        conta: Conta | None = None,
        *,
        capital_inicial: Decimal | None = None,
        ultimo_pregao_do_mes: Callable[[date], bool] | None = None,
    ) -> Motor:
        """Um motor que parte das Regras de `cfg`: a `conta` recebida (padrão: nova, com o capital inicial de `cfg`) e
        o `capital_inicial` (base do retorno; obrigatório se `conta` vem com posições, senão o caixa dela ou o de
        `cfg`), nada processado (`EstadoMotor.inicial`)."""
        estado = EstadoMotor.inicial(cfg, conta, _capital_inicial(conta, cfg, capital_inicial))
        return cls(painel, estado, ultimo_pregao_do_mes=ultimo_pregao_do_mes)

    @classmethod
    def retomar(
        cls,
        painel: PainelPIT,
        estado: EstadoMotor,
        *,
        ultimo_pregao_do_mes: Callable[[date], bool] | None = None,
    ) -> Motor:
        """Um motor que continua de (uma cópia de) `estado` sobre `painel` (que precisa ter o pregão seguinte e o
        histórico que as posições usam: abertura, último negócio). Se o estado parou no fechamento de um pregão, a
        visão volta para ele e falta `receber_ordens`. O histórico (`patrimonio`, `execucoes`, `eventos`...) e
        `resultado()` cobrem só os pregões processados por este motor."""
        return cls(painel, copy.deepcopy(estado), ultimo_pregao_do_mes=ultimo_pregao_do_mes)

    # --- passos -------------------------------------------------------------------------------------------------

    def _passo_painel(self, t: date) -> None:
        self._visao = self.painel.em(t)
        self._pregao = _Pregao(execucoes_antes=len(self.execucoes))

    def _passo_eventos_corporativos(self, t: date) -> None:
        visao = self._visao_de(t)
        # Cada evento uma vez: os que ficaram aplicáveis depois do pregão anterior (no 1º pregão, o anterior
        # carregado: um evento de antes da Rodada não se aplica a uma Conta recebida).
        anterior = self._estado.ultimo_fechamento
        if anterior is None:
            antes = self.painel.pregoes_antes(t, 1)
            anterior = antes[0] if antes else t - timedelta(days=1)
        for grupo in ev.agrupar(visao.proventos_efetivos(anterior)):
            self._cancelar_aberturas(t, grupo)
            self._aplicar_grupo(t, visao, grupo)
            self.opcoes.ajustar(t, grupo)
        self._deslistar(t)

    def _cancelar_aberturas(self, t: date, grupo: ev.GrupoEventos) -> None:
        fica: list[NaFila] = []
        canceladas: list[Abertura | AberturaEstrutura] = []
        for aceita in self._estado.fila:
            if (
                isinstance(aceita, Abertura | AberturaEstrutura)
                and aceita.ordem.ativo == grupo.ticker
                and ev.cancela_abertura(grupo, aceita.ordem.data_decisao)
            ):
                canceladas.append(aceita)
            else:
                fica.append(aceita)
        self._estado.fila = fica
        tipos = "+".join(p.tipo for p in grupo.razao)
        for aceita in canceladas:
            motivo = f"evento corporativo no pregão de execução: {tipos} com data-ex {grupo.data_ex} (oferta cancelada)"
            self._nao_executar(NaoExecutada(t, aceita.ordem, aceita.quantidade, motivo))

    def _aplicar_grupo(self, t: date, visao: VisaoPregao, grupo: ev.GrupoEventos) -> None:
        ativo = grupo.ticker
        posicao = self.conta.posicoes.get(ativo)
        id_tese = None if posicao is None else posicao.id_tese
        fatos = ev.aplicar_grupo(
            self.conta,
            grupo,
            na_data_com=self._quantidade_no_fechamento(ativo, grupo.data_com),
            preco_data_com=lambda: _fechamento_ate(visao, ativo, grupo.data_com),
            t=t,
        )
        tardio = f" (liberado em {t}, depois do data-ex {grupo.data_ex})" if grupo.data_ex < t else ""
        for fato in fatos:
            match fato:
                case ev.DireitoCriado(provento=provento, direito=direito):
                    pagamento = (
                        f"pagamento em {direito.data_pagamento}"
                        if direito.data_pagamento is not None
                        else "sem data de pagamento na base: crédito no data-ex"
                    )
                    self._fato(
                        t,
                        "provento_direito",
                        ativo,
                        id_tese,
                        f"{provento.tipo} de {_num(direito.valor_por_acao)} por ação × {direito.quantidade} "
                        f"(data-com {provento.data_com}); {pagamento}; crédito em {direito.data_credito}{tardio}",
                    )
                case ev.SemDireito(provento=provento):
                    self._fato(
                        t,
                        "provento_sem_direito",
                        ativo,
                        id_tese,
                        f"{provento.tipo} com data-com {provento.data_com}: sem posição no fechamento da data-com"
                        f"{tardio}",
                    )
                case ev.SubscricaoIgnorada(provento=provento):
                    self._fato(
                        t,
                        "subscricao_ignorada",
                        ativo,
                        id_tese,
                        f"{provento.tipo} com data-com {provento.data_com}: direito não exercido pelo motor{tardio}",
                    )
                case ev.SemEfeito(tipos=tipos, data_ex=data_ex, motivo=motivo):
                    por_que = (
                        "a posição da data-com já saiu, nada a ajustar"
                        if motivo == "posicao_saiu"
                        else "posição aberta depois da data-com"
                    )
                    self._fato(
                        t,
                        "evento_sem_efeito",
                        ativo,
                        id_tese,
                        f"{'+'.join(tipos)} com data-ex {data_ex}: {por_que}{tardio}",
                    )
                case ev.AjusteAplicado(ajuste=ajuste):
                    self.ajustes_corporativos.append(ajuste)
                    if (fracao := ir.operacao_da_fracao(ajuste)) is not None:
                        self._pregao.fracoes.append(fracao)
                    self._fato(t, "evento_corporativo", ativo, id_tese, _detalhe_do_ajuste(ajuste) + tardio)

    def _quantidade_no_fechamento(self, ativo: str, d: date) -> int:
        """Quantidade da posição em `ativo` no fechamento do último pregão processado até `d` (antes do 1º, a da
        Conta recebida)."""
        i = bisect.bisect_right(self._estado.fechamentos, d) - 1
        if i < 0:
            return self._estado.quantidades_iniciais.get(ativo, 0)
        return self._estado.quantidades[i].get(ativo, 0)

    def _deslistar(self, t: date) -> None:
        limite = self.cfg.eventos.deslistagem_pregoes_sem_negocio
        for ativo in sorted(set(self.conta.posicoes) | self.opcoes.objetos()):
            ultimo = self._estado.ultimo_negocio.get(ativo)
            if ultimo is None:
                continue
            sem_negocio = ev.deslistagem(
                ultimo, t, contar_pregoes=self._contar_pregoes_carregados("deslistagem", ativo), limite=limite
            )
            if sem_negocio is None:
                continue
            self.opcoes.deslistar(
                t,
                ativo,
                self._estado.precos_fechamento[ativo],
                f"objeto deslistado ({sem_negocio} pregões sem negócio desde {ultimo})",
            )
            if ativo not in self.conta.posicoes:
                continue
            posicao = self.conta.posicoes[ativo]
            execucao = liquidar_deslistado(posicao, self._estado.precos_fechamento[ativo], t, self.conta)
            self.execucoes.append(execucao)
            self._fato(
                t,
                "deslistagem",
                ativo,
                posicao.id_tese,
                f"{sem_negocio} pregões sem negócio desde {ultimo}: {execucao.quantidade} liquidadas pelo último preço "
                f"negociado {execucao.preco}, resultado {execucao.resultado:.2f}",
            )

    def _contar_pregoes_carregados(self, para: str, ativo: str) -> Callable[[date, date], int]:
        """`painel.contar_pregoes` que falha se o início da contagem cai antes do histórico carregado (a contagem sairia
        menor: Conta recebida com posição aberta, ou último negócio, antes dos pregões do painel)."""

        def contar(de: date, ate: date) -> int:
            if de < self.painel.primeiro_pregao:
                raise RuntimeError(
                    f"{para} de {ativo}: {de} é antes do primeiro pregão carregado ({self.painel.primeiro_pregao}); "
                    "carregue o painel com histórico desde essa data"
                )
            return self.painel.contar_pregoes(de, ate)

        return contar

    def _passo_execucao(self, t: date) -> None:
        visao = self._visao_de(t)
        for saida in list(self._estado.saidas.values()):
            feita = executar_saida(saida, visao, self.conta, self.cfg)
            if isinstance(feita, SaidaAdiada):
                self._fato(t, "saida_adiada", saida.ativo, saida.id_tese, f"saída por {saida.motivo}: {feita.motivo}")
            elif feita is not None:
                self._registrar_execucao(feita)
        # O único ponto de limpeza das saídas, antes das compras: fica a de quem ainda tem posição (adiada, cortada
        # pela participação ou esperando ações cobertas por venda coberta). Uma posição que saiu por outro caminho
        # (evento, gatilho, deslistagem, fechamento, exercício) deixa a saída sem efeito até aqui; como posições só
        # abrem nas compras abaixo, a saída velha nunca alcança uma posição nova do mesmo ativo.
        self._estado.saidas = {a: s for a, s in self._estado.saidas.items() if a in self.conta.posicoes}
        self.opcoes.executar_saidas(t, visao)
        fila, self._estado.fila = self._estado.fila, []
        # Vendas antes das compras: o caixa da venda paga a compra do mesmo leilão.
        for aceita in sorted(fila, key=lambda a: not isinstance(a, Fechamento | FechamentoEstrutura)):
            match aceita:
                case FechamentoEstrutura():
                    self.opcoes.fechar(t, aceita, visao)
                case AberturaEstrutura():
                    self.opcoes.abrir(aceita, visao)
                case Abertura() | Fechamento():
                    resultado = executar(aceita, visao, self.conta, self.cfg)
                    if isinstance(resultado, NaoExecutada):
                        self._nao_executar(resultado)
                    else:
                        self._registrar_execucao(resultado)

    def _passo_gatilhos(self, t: date) -> None:
        visao = self._visao_de(t)
        for ativo in sorted(self.conta.posicoes):
            posicao = self.conta.posicoes[ativo]
            barra = visao.barra(ativo)
            if barra is None or barra.negocios <= 0:
                continue
            if self.conta.acoes_livres(ativo) <= 0 and ativo in self._estado.saidas:
                continue  # a saída já agendada espera a cobertura acabar (registrada como adiada a cada pregão)
            # Ação: o gatilho é sempre pelo objeto (a própria ação) e a posição ganha com a alta.
            disparo = verificar(posicao.gatilhos, barra, alta=True, entrou_no_pregao=posicao.aberta_em == t)
            if disparo is None:
                continue
            lugar = "na abertura (gap)" if disparo.na_abertura else "no pregão"
            self._fato(
                t, "gatilho", ativo, posicao.id_tese, f"{disparo.motivo} atingido {lugar} a {_num(disparo.preco)}"
            )
            cobertas = self.conta.acoes_cobertas(ativo)  # antes da venda: as cobertas não saem por gatilho
            execucao, resta = executar_gatilho(posicao, disparo, barra, visao, self.conta, self.cfg)
            if execucao is not None:
                self._registrar_execucao(execucao)
            if resta > 0 and ativo not in self._estado.saidas:
                # O resto (cortado pela participação ou coberto) fica agendado, sem se perder.
                detalhe = f"{resta} sem execução no pregão do gatilho"
                if cobertas > 0:
                    detalhe += f"; as {cobertas} ações cobrem venda coberta e a saída espera a cobertura acabar"
                self._agendar_saida(t, posicao, disparo.motivo, detalhe)

        self.opcoes.gatilhos(t, visao)

    def _agendar_saida(self, t: date, posicao: Posicao, motivo: MotivoSaida, detalhe: str) -> None:
        """Agenda a saída da posição (quem chama confere que o ativo ainda não tem saída agendada)."""
        self._estado.saidas[posicao.ativo] = Saida(posicao.ativo, posicao.id_tese, motivo, t)
        self._fato(
            t, "saida_agendada", posicao.ativo, posicao.id_tese, f"saída por {motivo} na abertura seguinte: {detalhe}"
        )

    def _passo_proventos_e_cdi(self, t: date) -> None:
        for credito in ev.creditar_direitos(self.conta, t):
            self.creditos.append(credito)
            posicao = self.conta.posicoes.get(credito.ativo)
            ir = f", IR retido {credito.ir_retido}" if credito.tipo == "jcp" else ""
            self._fato(
                t,
                "provento_credito",
                credito.ativo,
                None if posicao is None else posicao.id_tese,
                f"{credito.tipo} (data-com {credito.data_com}): {credito.quantidade} × "
                f"{_num(credito.valor_por_acao)} = {credito.bruto}{ir}, líquido {credito.liquido}",
            )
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
        self._pregao.cdi = taxa
        self._pregao.rendimento = rendimento

    def _passo_vencimentos(self, t: date) -> None:
        self.opcoes.vencimentos(t, self._visao_de(t))

    def _passo_prazos(self, t: date) -> None:
        for ativo in sorted(self.conta.posicoes):
            posicao = self.conta.posicoes[ativo]
            # Com a saída já agendada (adiada sem negócio ou por ações cobertas, ou sobra de gatilho), o prazo não se
            # registra de novo. Ações cobertas não impedem o prazo: a saída agendada espera a cobertura acabar.
            if posicao.gatilhos.prazo_pregoes is None or ativo in self._estado.saidas:
                continue
            pregoes = self._contar_pregoes_carregados("prazo", ativo)(posicao.aberta_em, t)
            if prazo_vencido(posicao.gatilhos, pregoes):
                self._fato(
                    t,
                    "prazo_vencido",
                    ativo,
                    posicao.id_tese,
                    f"prazo de {posicao.gatilhos.prazo_pregoes} pregões vencido (aberta em {posicao.aberta_em})",
                )
                self._agendar_saida(t, posicao, "prazo", f"{pregoes} pregões na posição")
        self.opcoes.prazos(t)

    def _passo_marcacao(self, t: date) -> None:
        visao = self._visao_de(t)
        precos: dict[str, Decimal] = {}
        extremos: dict[str, tuple[Decimal, Decimal]] = {}
        for ativo in self.conta.posicoes:
            barra = visao.ultima_barra(ativo)
            if barra is None:
                raise RuntimeError(f"posição em {ativo} sem nenhum preço até {t}")
            precos[ativo] = barra.fechamento
            if barra.data == t:
                extremos[ativo] = (barra.minima, barra.maxima)
            self._estado.ultimo_negocio[ativo] = barra.data
        self.opcoes.marcar(t, visao, precos, self._estado.ultimo_negocio)
        self._estado.fechamentos.append(t)
        self._estado.quantidades.append({a: p.quantidade for a, p in self.conta.posicoes.items()})
        self._estado.precos_fechamento = precos
        self._pregao.extremos = extremos

    def _passo_ir(self, t: date) -> None:
        estado = self._estado
        do_pregao = self.execucoes[self._pregao.execucoes_antes :]
        estado.pregoes_ir_do_mes.append(ir.classificar_pregao(t, do_pregao, self._pregao.fracoes))
        # Dois critérios: o último pregão do mês (calendário) apura o mês e vence os débitos do mês; o último pregão
        # da Rodada só apura (um `fim` no meio do mês não antecipa o vencimento de nada: RF-24).
        vence = self.ultimo_pregao_do_mes(t)
        if vence or t == self._fim_da_rodada:
            apuracao = ir.apurar_mes(
                t, estado.pregoes_ir_do_mes, prejuizos=self.conta.prejuizos, credito_irrf=self.conta.saldo_irrf
            )
            estado.pregoes_ir_do_mes = []
            ir.registrar_apuracao(self.conta, apuracao)
            self.apuracoes_ir.append(apuracao)
            if apuracao.houve_movimento:
                self.eventos.append(Evento(t, "ir_apuracao", None, None, _detalhe_da_apuracao(apuracao)))
        for pagamento in ir.pagar_ir(self.conta, t, ultimo_pregao_do_mes=vence):
            self.pagamentos_ir.append(pagamento)
            self.eventos.append(_evento_do_pagamento(pagamento))

    def _registrar_fechamento(self, t: date) -> None:
        """O fechamento de `t`, escrito uma vez depois dos passos 1–9: o patrimônio (caixa + posições pelos preços do
        passo 8) e o caixa que rende o CDI em t+1."""
        caixa = self.conta.caixa
        if caixa < 0:
            raise RuntimeError(f"{t}: invariante da Conta quebrada (caixa {caixa} negativo)")
        verificar_cobertura(self.conta)
        valor = self.conta.valor_posicoes(self._estado.precos_fechamento)
        self._estado.caixa_fechamento_anterior = caixa
        visao = self._visao_de(t)
        referencia = visao.ultima_barra(ATIVO_REFERENCIA)
        self.posicoes += posicoes_do_fechamento(t, self.conta, self._estado.precos_fechamento, self._pregao.extremos)
        self.patrimonio.append(
            PatrimonioDia(
                data=t,
                caixa=caixa,
                valor_posicoes=valor,
                patrimonio=caixa + valor,
                cdi=self._pregao.cdi,
                rendimento_cdi=self._pregao.rendimento,
                ibov=visao.ibov(),
                bova11=None if referencia is None else referencia.fechamento,
            )
        )
        log.debug(
            "%s: patrimônio %s, caixa %s, %d posições, %d pernas, %d execuções no pregão",
            t,
            _num(caixa + valor),
            _num(caixa),
            len(self.conta.posicoes),
            sum(len(e.pernas) for e in self.conta.estruturas.values()),
            len(self.execucoes) - self._pregao.execucoes_antes,
        )

    def _ultimo_pregao_do_mes_no_calendario(self, t: date) -> bool:
        """Se o pregão seguinte a `t` no calendário da B3 (`painel.calendario`) é de outro mês. Só o calendário, nunca
        o fim do painel nem o `fim` pedido a `rodar` (este apura o mês em `_passo_ir`, sem vencer nada). Se o
        calendário não sabe o pregão seguinte (ano sem feriados cadastrados e sem pregões gravados depois de `t`),
        `t` não é tratado como fim de mês: os débitos que venceriam ficam em `conta.ir_pendente`, com aviso no log."""
        try:
            return self.painel.calendario.proximo_pregao(t).month != t.month
        except CalendarioIndisponivel as erro:
            log.warning("%s: não dá para saber se é o último pregão do mês (%s); nada vence nele", t, erro)
            return False

    def _passo_ordens(self, t: date, ordens: list[Ordem]) -> None:
        visao = self._visao_de(t)
        comprometido = Comprometido()
        # Fechamentos e ajustes antes das aberturas: o caixa que um fechamento libera vale para a abertura do dia.
        for ordem in sorted(ordens, key=lambda o: _PRIORIDADE_NO_RECEBIMENTO[o.acao]):
            self._receber(ordem)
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
                    self._registrar_ajuste(t, ordem, gatilhos)
                case AjusteEstrutura(gatilhos=gatilhos):
                    self.opcoes.ajustar_gatilhos(ordem.id_tese, gatilhos)
                    self._registrar_ajuste(t, ordem, gatilhos)
                case Abertura(ajustes=ajustes) | AberturaEstrutura(ajustes=ajustes):
                    for ajuste in ajustes:
                        self._registrar(t, "ordem_ajustada", ordem, ajuste)
                    self._enfileirar(t, avaliacao)
                case Fechamento() | FechamentoEstrutura():
                    self._enfileirar(t, avaliacao)

    def _registrar_ajuste(self, t: date, ordem: Ordem, gatilhos: Gatilhos) -> None:
        detalhe = f"stop {gatilhos.stop}, alvo {gatilhos.alvo}, prazo {gatilhos.prazo_pregoes}"
        self._registrar(t, "ajuste_gatilhos", ordem, detalhe)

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
    """Os passos 1–9 de cada pregão, na ordem (a fase `processar_ate_fechamento`, que termina com
    `_registrar_fechamento`; o 10º, `_passo_ordens`, é a fase `receber_ordens`)."""

    # --- registro -----------------------------------------------------------------------------------------------

    def _visao_de(self, t: date) -> VisaoPregao:
        if self._visao is None or self._visao.t != t:
            raise RuntimeError(f"passo do pregão {t} fora de ordem: o painel não está em {t}")
        return self._visao

    def _registrar(self, t: date, tipo: TipoEvento, ordem: Ordem, detalhe: str) -> None:
        self.eventos.append(Evento(t, tipo, ordem.ativo, ordem.id_tese, detalhe))

    def _fato(self, t: date, tipo: TipoEvento, ativo: str, id_tese: str | None, detalhe: str) -> None:
        """Registra um fato que não vem de uma Ordem (gatilho, provento, evento corporativo, deslistagem)."""
        self.eventos.append(Evento(t, tipo, ativo, id_tese, detalhe))

    def _registrar_execucao(self, execucao: Execucao) -> None:
        self.execucoes.append(execucao)
        abertura = "" if execucao.abertura is None else f"abertura {execucao.abertura.normalize():f}, "
        detalhe = (
            f"{execucao.lado} {execucao.quantidade} a {execucao.preco} "
            f"({abertura}{execucao.slippage_bps} bps), custo {execucao.custo}"
        )
        if execucao.motivo_saida is not None:
            detalhe += f"; saída por {execucao.motivo_saida}"
        if execucao.day_trade:
            detalhe += " (day trade)"
        if execucao.motivo_parcial:
            detalhe += f"; parcial: {execucao.motivo_parcial}"
        self._fato(execucao.data, "execucao", execucao.ativo, execucao.id_tese, detalhe)

    def _receber(self, ordem: Ordem) -> None:
        """Conta uma Ordem entregue ao motor (o único ponto da contagem: no passo 10 ou, fora dos pregões da Rodada,
        em `rodar`, que a recusa)."""
        self._estado.ordens_recebidas += 1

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


def _num(valor: Decimal | None) -> str:
    """Decimal sem os zeros à direita da escala da base (0.500000000000 → 0.5); "—" para um gatilho ausente."""
    return "—" if valor is None else f"{valor.normalize():f}"


def _fechamento_ate(visao: VisaoPregao, ativo: str, data_com: date) -> Decimal:
    """O último fechamento de `ativo` até a `data_com` (o preço da fração no evento de razão)."""
    barra = visao.ultima_barra(ativo, ate=data_com)
    if barra is None:
        raise RuntimeError(f"{ativo} sem nenhum preço até a data-com {data_com}: sem preço para a fração do evento")
    return barra.fechamento


def _detalhe_do_ajuste(ajuste: AjusteCorporativo) -> str:
    frac = ajuste.fracionamento
    antes, depois = ajuste.gatilhos_antes, ajuste.gatilhos_depois
    detalhe = (
        f"{'+'.join(ajuste.tipos)} (razão {_num(frac.razao)}): {frac.quantidade_antes} → {frac.quantidade_depois}; "
        f"stop {_num(antes.stop)} → {_num(depois.stop)}, alvo {_num(antes.alvo)} → {_num(depois.alvo)}"
    )
    if frac.fracao > 0:
        detalhe += f"; fração {_num(frac.fracao)} em dinheiro: {frac.valor_fracao}"
    return detalhe


def _detalhe_da_apuracao(apuracao: ir.ApuracaoMensal) -> str:
    partes = [
        f"IR de {apuracao.mes:%Y-%m}: vendas para a isenção {apuracao.vendas_isencao}"
        + (f" (isento: ganho de {apuracao.ganho_isento})" if apuracao.isento else " (sem isenção)")
    ]
    for cat in apuracao.categorias.values():
        partes.append(
            f"{cat.categoria}: resultado {cat.resultado}, prejuízo usado {cat.prejuizo_usado}, base {cat.base}, "
            f"imposto {cat.imposto}, prejuízo acumulado {cat.prejuizo_acumulado}, IRRF {cat.irrf}"
        )
    partes.append(f"IRRF abatido {apuracao.irrf_abatido}; DARF {apuracao.darf} em {apuracao.vencimento_darf:%Y-%m}")
    return "; ".join(partes)


def _evento_do_pagamento(pagamento: ir.PagamentoIR) -> Evento:
    o_que = f"{pagamento.tipo.upper()} de {pagamento.mes_apuracao:%Y-%m}"
    if pagamento.restante > 0:
        detalhe = f"{o_que}: pago {pagamento.pago}, faltam {pagamento.restante} (caixa insuficiente)"
        return Evento(pagamento.data, "ir_em_atraso", None, None, detalhe)
    atraso = " (em atraso)" if pagamento.em_atraso else ""
    return Evento(pagamento.data, "ir_pagamento", None, None, f"{o_que}: pago {pagamento.pago}{atraso}")


def _capital_inicial(conta: Conta | None, cfg: CfgBacktest, informado: Decimal | None) -> Decimal:
    if informado is not None:
        return informado
    if conta is None:
        return cfg.capital_inicial
    if not conta.posicoes:
        return conta.caixa
    raise ValueError("Conta recebida com posições: informe capital_inicial (base do retorno da Rodada)")
