"""Os passos do motor para as estruturas de opções (`backtest.estruturas`), um método por passo do pregão.

O `Motor` chama cada método no passo dele (ver `backtest.motor`) e é dono da trilha: o `OrquestradorOpcoes` só
decide e registra pelos callbacks recebidos (`fato`, `execucao`, `nao_executada`). O estado das opções que passa de um
pregão ao outro — a Conta (`Conta.estruturas`), o encerramento agendado de cada estrutura
(`estado.encerramentos_opcoes`, por Tese) e o contador de pernas marcadas sem negócio (`marcacoes_por_modelo`) — é o
do motor (`backtest.estado.EstadoMotor`, recebido no construtor e mudado no lugar: o que o Paper trading persiste); só
os fatos de opções (`fatos`, histórico) ficam aqui.

- abertura e encerramento só no leilão de um pregão com negócio em todas as pernas
  (`execucao_opcoes.abrir_estrutura`, `execucao_opcoes.fechar_estrutura`); o que não executa fica agendado por Tese
  para o leilão seguinte, até haver negócio em todas as pernas (o vencimento resolve o que sobrar);
- gatilhos (pelo objeto ou pelo prêmio, no sentido de `estruturas.alta_do_gatilho`; nas travas, o prêmio líquido
  pela abertura e pelo fechamento das pernas, só com negócio em todas) e prazo vencido agendam o encerramento para o
  leilão seguinte (não executam no pregão do disparo);
- vencimento e exercício antecipado por `backtest.exercicio`; a deslistagem do objeto liquida as estruturas dele
  pelo intrínseco; um evento de razão do objeto multiplica a quantidade das pernas (o strike vem da série na base);
- marcação de cada perna (`backtest.marcacao`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from mercado.backtest import exercicio
from mercado.backtest.config import CfgBacktest
from mercado.backtest.conta import Conta
from mercado.backtest.estruturas import Estrutura, alta_do_gatilho, quantidade_pela_razao, sinal_do_premio
from mercado.backtest.eventos import GrupoEventos
from mercado.backtest.execucao import Execucao, MotivoSaida, NaoExecutada
from mercado.backtest.execucao_opcoes import abrir_estrutura, fechar_estrutura
from mercado.backtest.exercicio import FatoOpcao
from mercado.backtest.gatilhos import prazo_vencido, verificar
from mercado.backtest.marcacao import marcar
from mercado.backtest.ordens import Gatilhos, Ordem
from mercado.backtest.painel import Barra, VisaoPregao
from mercado.backtest.risco import AberturaEstrutura, FechamentoEstrutura

if TYPE_CHECKING:
    from mercado.backtest.estado import EstadoMotor
    from mercado.backtest.resultado import TipoEvento

RegistrarFato = Callable[[date, "TipoEvento", str, str | None, str], None]


def _num(valor: Decimal | None) -> str:
    """Decimal sem os zeros à direita da escala da base; "—" para um gatilho ausente."""
    return "—" if valor is None else f"{valor.normalize():f}"


@dataclass(frozen=True)
class EncerramentoAgendado:
    """Encerramento da estrutura inteira da Tese agendado para o próximo leilão com negócio em todas as pernas
    (gatilho, prazo ou Ordem de fechamento sem negócio), mantido até executar."""

    objeto: str
    id_tese: str
    motivo: MotivoSaida
    agendada_em: date
    ordem: Ordem | None = None
    """A Ordem de fechamento que virou encerramento agendado (None no gatilho e no prazo)."""


@dataclass
class OrquestradorOpcoes:
    """Os passos das estruturas de opções da `conta` (ver o módulo)."""

    estado: EstadoMotor
    """O estado do motor (o mesmo objeto: as mudanças daqui são as do motor)."""
    fato: RegistrarFato
    execucao: Callable[[Execucao], None]
    nao_executada: Callable[[NaoExecutada], None]
    contar_pregoes: Callable[[str, str], Callable[[date, date], int]]
    """`Motor._contar_pregoes_carregados` (para, ativo) → contagem de pregões do painel."""
    fatos: list[FatoOpcao] = field(default_factory=list)
    """Vencimentos, exercícios antecipados e liquidações."""

    @property
    def conta(self) -> Conta:
        return self.estado.conta

    @property
    def cfg(self) -> CfgBacktest:
        return self.estado.cfg

    @property
    def marcacoes_por_modelo(self) -> int:
        """Marcações de pernas sem negócio no pregão (modelo, intrínseco no vencimento ou último negócio)."""
        return self.estado.marcacoes_por_modelo

    def _estruturas(self) -> list[Estrutura]:
        return [e for _, e in sorted(self.conta.estruturas.items())]

    # --- passo 2: eventos do objeto -------------------------------------------------------------------------------

    def ajustar(self, t: date, grupo: GrupoEventos) -> None:
        """Desdobramento/grupamento/bonificação do objeto: as pernas das estruturas abertas até a data-com multiplicam
        a quantidade pela razão (para baixo; o prêmio médio e a reserva por unidade dividem), como a B3 ajusta as
        posições em opções; o strike novo vem da própria série na base."""
        razao = grupo.razao_total
        if razao is None:
            return
        for e in self._estruturas():
            if e.objeto != grupo.ticker or e.aberta_em > grupo.data_com:
                continue
            quantidade = quantidade_pela_razao(e.quantidade, razao)
            if quantidade <= 0:
                raise RuntimeError(f"{grupo.ticker}: razão {razao} zera a estrutura da Tese {e.id_tese}")
            nova = replace(
                e,
                quantidade=quantidade,
                pernas=tuple(replace(p, premio_medio=p.premio_medio / razao) for p in e.pernas),
                reserva_unitaria=e.reserva_unitaria / razao,
            )
            self.conta.substituir_estrutura(nova)
            self.fato(
                t,
                "estrutura_ajustada",
                e.objeto,
                e.id_tese,
                f"{'+'.join(p.tipo for p in grupo.razao)} (razão {_num(razao)}): pernas {e.quantidade} → {quantidade}",
            )

    # --- passo 10: ajuste de gatilhos ------------------------------------------------------------------------------

    def ajustar_gatilhos(self, id_tese: str, gatilhos: Gatilhos) -> None:
        """Os gatilhos da estrutura da Tese depois de um `ajustar` aceito (`risco.AjusteEstrutura`), já em D."""
        self.conta.substituir_estrutura(replace(self.conta.estruturas[id_tese], gatilhos=gatilhos))

    def objetos(self) -> set[str]:
        """Os objetos das estruturas abertas (a deslistagem também olha para eles)."""
        return {e.objeto for e in self.conta.estruturas.values()}

    def deslistar(self, t: date, objeto: str, preco: Decimal, detalhe: str) -> None:
        """Objeto deslistado: as estruturas dele são liquidadas pelo intrínseco a `preco` (antes das ações)."""
        for e in self._estruturas():
            if e.objeto == objeto:
                self.estado.encerramentos_opcoes.pop(e.id_tese, None)
                self._registrar(t, exercicio.liquidar_estrutura(e, preco, t, self.conta, detalhe))

    # --- passo 3: leilão ------------------------------------------------------------------------------------------

    def executar_saidas(self, t: date, visao: VisaoPregao) -> None:
        """Os encerramentos agendados, antes da fila (os de estruturas que já saíram são descartados)."""
        for id_tese, saida in list(self.estado.encerramentos_opcoes.items()):
            estrutura = self.conta.estruturas.get(id_tese)
            if estrutura is None:
                del self.estado.encerramentos_opcoes[id_tese]
                continue
            self._encerrar(t, estrutura, saida.motivo, visao, ordem=saida.ordem)

    def fechar(self, t: date, aceita: FechamentoEstrutura, visao: VisaoPregao) -> None:
        estrutura = self.conta.estruturas.get(aceita.ordem.id_tese)
        if estrutura is None:
            self.nao_executada(NaoExecutada(t, aceita.ordem, aceita.quantidade, "a estrutura já saiu antes do leilão"))
        elif (agendada := self.estado.encerramentos_opcoes.get(estrutura.id_tese)) is not None:
            self.nao_executada(
                NaoExecutada(
                    t,
                    aceita.ordem,
                    aceita.quantidade,
                    f"já há encerramento da estrutura agendado por {agendada.motivo} (em {agendada.agendada_em})",
                )
            )
        else:
            self._encerrar(t, estrutura, "fechamento", visao, ordem=aceita.ordem)

    def abrir(self, aceita: AberturaEstrutura, visao: VisaoPregao) -> None:
        feitas = abrir_estrutura(aceita, visao, self.conta, self.cfg)
        if isinstance(feitas, NaoExecutada):
            self.nao_executada(feitas)
            return
        for x in feitas:
            self.execucao(x)

    def _encerrar(
        self, t: date, estrutura: Estrutura, motivo: MotivoSaida, visao: VisaoPregao, *, ordem: Ordem | None = None
    ) -> None:
        """Encerra a estrutura no leilão de `t`; o que não executar (sem negócio, participação, caixa) fica agendado
        para o leilão seguinte (uma saída por Tese)."""
        feitas = fechar_estrutura(estrutura, visao, self.conta, self.cfg, motivo, ordem=ordem)
        if isinstance(feitas, str):
            espera: str | None = feitas
        else:
            for x in feitas:
                self.execucao(x)
            espera = None if estrutura.id_tese not in self.conta.estruturas else "encerramento parcial"
        if espera is None:
            self.estado.encerramentos_opcoes.pop(estrutura.id_tese, None)
        elif estrutura.id_tese in self.estado.encerramentos_opcoes:
            self.fato(
                t,
                "saida_adiada",
                estrutura.objeto,
                estrutura.id_tese,
                f"encerramento da estrutura por {motivo}: {espera}",
            )
        else:
            self._agendar(t, estrutura, motivo, espera, ordem=ordem)

    def _agendar(
        self, t: date, estrutura: Estrutura, motivo: MotivoSaida, detalhe: str, *, ordem: Ordem | None = None
    ) -> None:
        self.estado.encerramentos_opcoes[estrutura.id_tese] = EncerramentoAgendado(
            estrutura.objeto, estrutura.id_tese, motivo, t, ordem
        )
        self.fato(
            t,
            "saida_agendada",
            estrutura.objeto,
            estrutura.id_tese,
            f"encerramento da estrutura ({estrutura.instrumento}) por {motivo} no leilão seguinte: {detalhe}",
        )

    # --- passo 4: gatilhos ----------------------------------------------------------------------------------------

    def gatilhos(self, t: date, visao: VisaoPregao) -> None:
        for e in self._estruturas():
            if e.id_tese in self.estado.encerramentos_opcoes:
                continue
            referencia = barra_de_referencia(e, visao)
            if referencia is None:
                continue
            g = e.gatilhos
            alta = alta_do_gatilho(e.instrumento, g.referencia_gatilho, e.pernas[0].serie.tipo)
            disparo = verificar(g, referencia, alta=alta, entrou_no_pregao=e.aberta_em == t)
            if disparo is None:
                continue
            lugar = "na abertura (gap)" if disparo.na_abertura else "no pregão"
            self.fato(
                t,
                "gatilho",
                e.objeto,
                e.id_tese,
                f"{disparo.motivo} pelo {g.referencia_gatilho} atingido {lugar} a {_num(disparo.preco)}",
            )
            self._agendar(t, e, disparo.motivo, "gatilho de estrutura de opções")

    # --- passo 6: vencimento e exercício antecipado ---------------------------------------------------------------

    def vencimentos(self, t: date, visao: VisaoPregao) -> None:
        for e in self._estruturas():
            if e.vencimento <= t:
                self.estado.encerramentos_opcoes.pop(e.id_tese, None)
                self._registrar(t, exercicio.vencer(e, visao, self.conta, self.cfg))
        for e in self._estruturas():
            if e.instrumento != "venda_coberta":
                continue
            provento = exercicio.provento_na_data_com(visao.proventos_na_data_com(e.objeto))
            if provento <= 0:
                continue
            fato = exercicio.exercer_antecipado(e, visao, self.conta, self.cfg, provento)
            if fato is not None:
                self.estado.encerramentos_opcoes.pop(e.id_tese, None)
                self._registrar(t, fato)

    def _registrar(self, t: date, fato: FatoOpcao) -> None:
        self.fatos.append(fato)
        for x in fato.execucoes:
            self.execucao(x)
        e = fato.estrutura
        partes = [
            f"{perna.serie.ticker} ({'comprada' if perna.comprada else 'vendida'}, strike {_num(perna.serie.strike)}): "
            f"{desfecho}" + ("" if decisao.automatico else " (exercício manual da época, modelado)")
            for perna, decisao, desfecho in fato.desfechos
        ]
        detalhe = f"{e.instrumento} × {e.quantidade}, objeto a {_num(fato.fechamento_objeto)}: " + "; ".join(partes)
        if fato.detalhe:
            detalhe += f" ({fato.detalhe})"
        self.fato(t, fato.tipo, e.objeto, e.id_tese, detalhe)

    # --- passo 7: prazos ------------------------------------------------------------------------------------------

    def prazos(self, t: date) -> None:
        for e in self._estruturas():
            if e.gatilhos.prazo_pregoes is None or e.id_tese in self.estado.encerramentos_opcoes:
                continue
            pregoes = self.contar_pregoes("prazo", e.objeto)(e.aberta_em, t)
            if prazo_vencido(e.gatilhos, pregoes):
                self.fato(
                    t,
                    "prazo_vencido",
                    e.objeto,
                    e.id_tese,
                    f"prazo de {e.gatilhos.prazo_pregoes} pregões vencido (aberta em {e.aberta_em})",
                )
                self._agendar(t, e, "prazo", f"{pregoes} pregões na estrutura")

    # --- passo 8: marcação ----------------------------------------------------------------------------------------

    def marcar(self, t: date, visao: VisaoPregao, precos: dict[str, Decimal], ultimo_negocio: dict[str, date]) -> None:
        """Acrescenta a `precos` o fechamento do objeto e a marcação de cada perna (e o último negócio do objeto,
        para a deslistagem)."""
        for e in self._estruturas():
            objeto = visao.ultima_barra(e.objeto)
            if objeto is not None:
                precos.setdefault(e.objeto, objeto.fechamento)
                ultimo_negocio[e.objeto] = objeto.data
            for perna in e.pernas:
                if perna.chave in precos:
                    continue
                marcacao = marcar(perna.serie, visao, self.cfg.opcoes)
                precos[perna.chave] = marcacao.preco
                if marcacao.origem != "negocio":
                    self.estado.marcacoes_por_modelo += 1
                    iv = "" if marcacao.iv is None else f", iv {marcacao.iv:.4f}"
                    self.fato(
                        t,
                        "marcacao_modelo",
                        e.objeto,
                        e.id_tese,
                        f"{perna.serie.ticker} sem negócio: {marcacao.preco} ({marcacao.origem}{iv})",
                    )

    # --- fim da Rodada --------------------------------------------------------------------------------------------

    def pendentes_no_fim(self, fim: date) -> None:
        """Os encerramentos que ficaram agendados viram `saida_adiada` (a Rodada terminou antes do leilão)."""
        for saida in self.estado.encerramentos_opcoes.values():
            self.fato(
                fim,
                "saida_adiada",
                saida.objeto,
                saida.id_tese,
                f"encerramento da estrutura por {saida.motivo}: a Rodada terminou antes do leilão de execução",
            )
        self.estado.encerramentos_opcoes.clear()


def barra_de_referencia(estrutura: Estrutura, visao: VisaoPregao) -> Barra | None:
    """A negociação de `visao.t` que os gatilhos da estrutura olham: a do objeto, a da perna (a vendida, na venda
    coberta e na put coberta) ou, nas travas, o prêmio líquido no sentido de `estruturas.sinal_do_premio` (o débito,
    ou o custo de recompra na trava de crédito) pela abertura e pelo fechamento das pernas (sem a mínima e a máxima de
    cada uma, que não se somam); None sem negócio."""
    if estrutura.gatilhos.referencia_gatilho == "objeto":
        barra = visao.barra(estrutura.objeto)
        return barra if barra is not None and barra.negocios > 0 else None
    barras: list[Barra] = [b for p in estrutura.pernas if (b := visao.barra(p.chave)) is not None and b.negocios > 0]
    if len(barras) < len(estrutura.pernas):
        return None
    if len(barras) == 1:
        return barras[0]
    sentido = sinal_do_premio(estrutura.instrumento, estrutura.pernas[0].serie.tipo)
    pares = list(zip(estrutura.pernas, barras, strict=True))
    abertura = sentido * sum((p.sinal * b.abertura for p, b in pares), Decimal(0))
    fechamento = sentido * sum((p.sinal * b.fechamento for p, b in pares), Decimal(0))
    return replace(
        barras[0],
        abertura=abertura,
        fechamento=fechamento,
        maxima=max(abertura, fechamento),
        minima=min(abertura, fechamento),
    )
