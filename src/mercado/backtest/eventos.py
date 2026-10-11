"""Eventos corporativos, proventos e deslistagem na Conta simulada (PRD RF-18 a RF-20; techspec, passos 2 e 5).

Só eventos já liberados chegam aqui: o motor os pede ao `PainelPIT` (`VisaoPregao.proventos_efetivos`), que entrega
cada um no pregão em que ele fica aplicável, `efetivo_em` = max(data-ex, liberação). Quase sempre é o data-ex; um
evento liberado depois do data-ex (a base marca `liberado_apos_data_com`) é aplicado no pregão da liberação, com o
registro de "tardio", usando a posição do fechamento da data-com (o motor guarda a quantidade de cada posição em
cada fechamento).

- **Direito a provento** (dividendo, JCP, rendimento): quem tinha a posição no fechamento da data-com tem direito a
  quantidade × valor bruto por ação. Crédito no primeiro pregão a partir da data de pagamento informada pela B3;
  sem data de pagamento (a B3 só a informa nos eventos recentes: ~94% do histórico vem sem), o crédito é no pregão em
  que o direito nasce (o data-ex), com o registro. JCP é creditado líquido do IR retido vigente **na data do
  crédito** (`regras.tributacao`: 15% até 2025, 17,5% desde 2026; o IRRF incide no pagamento ou crédito). Dividendo
  e rendimento entram brutos (isentos para a pessoa física).
- **Desdobramento, grupamento e bonificação**: a razão do evento (coluna `fator` da base: ações depois ÷ antes;
  vários eventos no mesmo data-ex multiplicam as razões, como em `regras.ajuste`) multiplica a quantidade e divide o
  custo médio e os gatilhos de preço (stop e alvo, ao centavo); a fração de ação é vendida ao fechamento da data-com
  dividido pela razão (o preço equivalente depois do evento) e creditada em dinheiro, sem custo. A bonificação usa o
  mesmo custo total (o custo atribuído pela companhia não está na base: simplificação registrada).
  O preço da data-com é o último fechamento até ela (se o ativo não negociou na data-com, o do último pregão com
  negócio antes dela: nunca um preço já na escala de depois do evento).
- **Compra na fila no data-ex**: uma Abertura decidida antes do data-ex de um desdobramento, grupamento ou
  bonificação (quantidade, stop e alvo na escala de antes) é cancelada no data-ex, como a B3 cancela as ofertas em
  aberto (`cancela_abertura`; o motor registra a não execução). O fechamento por Ordem não precisa: vende a posição
  inteira do pregão da execução, já ajustada.
- **Subscrição**: não ajusta a posição (o direito é negociado à parte e o motor não o exerce); fica só registrada.
- **Deslistagem**: a base não traz a data de deslistagem, e saber no pregão t que um ativo não volta a negociar
  seria olhar o futuro. A posição é dada como deslistada depois de `eventos.deslistagem_pregoes_sem_negocio`
  pregões seguidos sem negócio (`config/backtest.yaml`) e liquidada pelo último preço negociado, sem custo, no
  pregão em que isso é detectado (`deslistagem`).

Vencimento, exercício e liquidação das opções ficam em `backtest.exercicio`.

`aplicar_grupo` reúne a política de um grupo (direito ou não, subscrição, ajuste ou evento sem efeito) e devolve
fatos tipados (`FatoEvento`) que o motor só registra na trilha. Quem decide o direito em dinheiro é a quantidade no
fechamento da data-com; quem decide se a razão se aplica à posição atual é a data em que ela foi aberta (`aberta_em`
até a data-com: é a mesma posição, porque o risco não abre uma segunda posição no mesmo ativo). Uma posição vendida
depois do data-ex e reaberta antes da liberação de um evento tardio já nasceu na escala de depois do evento e não é
ajustada.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from mercado.backtest.conta import ZERO, Conta, Direito, Fracionamento, ao_centavo
from mercado.backtest.ordens import Gatilhos
from mercado.backtest.painel import Provento
from mercado.regras.ajuste import TIPOS_DE_RAZAO, TIPOS_EM_DINHEIRO, TIPOS_SEM_AJUSTE
from mercado.regras.custos import CENTAVO
from mercado.regras.tributacao import ClasseIR, RegrasIR, classe_ir, regras_ir
from mercado.regras.vigencia import TabelaVigencias


@dataclass(frozen=True)
class GrupoEventos:
    """Os proventos e eventos de um ativo com o mesmo data-ex, entregues no mesmo pregão."""

    ticker: str
    data_ex: date
    dinheiro: tuple[Provento, ...]
    razao: tuple[Provento, ...]
    sem_ajuste: tuple[Provento, ...]

    @property
    def data_com(self) -> date:
        """A data-com do grupo (a mais antiga, se a base trouxer mais de uma para o mesmo data-ex)."""
        return min(p.data_com for p in (*self.dinheiro, *self.razao, *self.sem_ajuste))

    @property
    def razao_total(self) -> Decimal | None:
        """Produto das razões dos eventos do grupo (None se não há desdobramento, grupamento nem bonificação)."""
        if not self.razao:
            return None
        total = Decimal(1)
        for provento in self.razao:
            if provento.fator is None or provento.fator <= 0:
                raise ValueError(f"{provento.tipo} de {provento.ticker} em {provento.data_ex} sem razão positiva")
            total *= provento.fator
        return total


def agrupar(proventos: Iterable[Provento]) -> Iterator[GrupoEventos]:
    """Agrupa por (ticker, data-ex), na ordem em que os grupos aparecem; tipo desconhecido é erro."""
    grupos: dict[tuple[str, date], list[Provento]] = {}
    for provento in proventos:
        if provento.tipo not in (*TIPOS_EM_DINHEIRO, *TIPOS_DE_RAZAO, *TIPOS_SEM_AJUSTE):
            raise ValueError(f"tipo de provento desconhecido: {provento.tipo!r}")
        grupos.setdefault((provento.ticker, provento.data_ex), []).append(provento)
    for (ticker, data_ex), lista in grupos.items():
        yield GrupoEventos(
            ticker=ticker,
            data_ex=data_ex,
            dinheiro=tuple(p for p in lista if p.tipo in TIPOS_EM_DINHEIRO),
            razao=tuple(p for p in lista if p.tipo in TIPOS_DE_RAZAO),
            sem_ajuste=tuple(p for p in lista if p.tipo in TIPOS_SEM_AJUSTE),
        )


# --- direitos e créditos -------------------------------------------------------------------------------------------


def criar_direito(provento: Provento, quantidade: int, t: date) -> Direito:
    """O direito de quem tinha `quantidade` no fechamento da data-com, nascido no pregão `t` (data-ex ou pregão da
    liberação tardia). Crédito no pagamento informado; sem ele, ou se ele já passou, em `t`."""
    if provento.tipo not in TIPOS_EM_DINHEIRO or provento.valor is None:
        raise ValueError(f"{provento.tipo} de {provento.ticker} não é provento em dinheiro com valor")
    if quantidade <= 0:
        raise ValueError(f"direito a {provento.tipo} de {provento.ticker} com quantidade {quantidade}")
    pagamento = provento.data_pagamento
    return Direito(
        ativo=provento.ticker,
        tipo=provento.tipo,
        data_com=provento.data_com,
        data_pagamento=pagamento,
        data_credito=pagamento if pagamento is not None and pagamento >= t else t,
        quantidade=quantidade,
        valor_por_acao=provento.valor,
    )


@dataclass(frozen=True)
class Credito:
    """Um provento creditado no caixa: o bruto, o IR retido (só no JCP) e o líquido."""

    data: date
    ativo: str
    tipo: str
    data_com: date
    quantidade: int
    valor_por_acao: Decimal
    bruto: Decimal
    ir_retido: Decimal
    liquido: Decimal
    pagamento_informado: bool


def valor_do_credito(direito: Direito, t: date, *, tabela: TabelaVigencias[RegrasIR] | None = None) -> Credito:
    """O crédito do `direito` no pregão `t`: bruto ao centavo; no JCP, IR retido à alíquota vigente em `t`, ao
    centavo (meio para cima)."""
    bruto = ao_centavo(direito.quantidade * direito.valor_por_acao)
    ir = ao_centavo(bruto * regras_ir(t, tabela=tabela).jcp) if direito.tipo == "jcp" else ZERO
    return Credito(
        data=t,
        ativo=direito.ativo,
        tipo=direito.tipo,
        data_com=direito.data_com,
        quantidade=direito.quantidade,
        valor_por_acao=direito.valor_por_acao,
        bruto=bruto,
        ir_retido=ir,
        liquido=bruto - ir,
        pagamento_informado=direito.data_pagamento is not None,
    )


def creditar_direitos(conta: Conta, t: date, *, tabela: TabelaVigencias[RegrasIR] | None = None) -> list[Credito]:
    """Credita no caixa os direitos com `data_credito <= t` e os tira da Conta (na ordem em que nasceram)."""
    creditos: list[Credito] = []
    pendentes: list[Direito] = []
    for direito in conta.direitos:
        if direito.data_credito > t:
            pendentes.append(direito)
            continue
        credito = valor_do_credito(direito, t, tabela=tabela)
        conta.creditar(credito.liquido)
        creditos.append(credito)
    conta.direitos = pendentes
    return creditos


# --- desdobramento, grupamento e bonificação -----------------------------------------------------------------------


@dataclass(frozen=True)
class AjusteCorporativo:
    """Um desdobramento, grupamento ou bonificação aplicado a uma posição (para a trilha de auditoria e o IR)."""

    data: date
    data_ex: date
    tipos: tuple[str, ...]
    gatilhos_antes: Gatilhos
    gatilhos_depois: Gatilhos
    fracionamento: Fracionamento
    classe: ClasseIR
    """A classe da posição ajustada (a fração liquidada em dinheiro é uma alienação dessa classe no IR)."""


def _preco_dividido(preco: Decimal | None, razao: Decimal) -> Decimal | None:
    return None if preco is None else (preco / razao).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def gatilhos_pela_razao(gatilhos: Gatilhos, razao: Decimal) -> Gatilhos:
    """Stop e alvo (preços por ação) divididos pela razão do evento, ao centavo; o prazo não muda."""
    return replace(gatilhos, stop=_preco_dividido(gatilhos.stop, razao), alvo=_preco_dividido(gatilhos.alvo, razao))


def aplicar_razao(conta: Conta, grupo: GrupoEventos, preco_data_com: Decimal, t: date) -> AjusteCorporativo:
    """Aplica a razão do `grupo` à posição em `grupo.ticker` no pregão `t` (ver o módulo)."""
    razao = grupo.razao_total
    if razao is None:
        raise ValueError(f"grupo de {grupo.ticker} em {grupo.data_ex} sem desdobramento, grupamento nem bonificação")
    posicao = conta.posicoes[grupo.ticker]
    classe = classe_ir(posicao.classe)  # valida antes de mexer na Conta
    depois = gatilhos_pela_razao(posicao.gatilhos, razao)
    fracionamento = conta.aplicar_razao(grupo.ticker, razao, preco_data_com / razao, depois)
    return AjusteCorporativo(
        data=t,
        data_ex=grupo.data_ex,
        tipos=tuple(p.tipo for p in grupo.razao),
        gatilhos_antes=posicao.gatilhos,
        gatilhos_depois=depois,
        fracionamento=fracionamento,
        classe=classe,
    )


# --- política do grupo no pregão em que ele fica aplicável ---------------------------------------------------------


@dataclass(frozen=True)
class DireitoCriado:
    """Quem tinha a posição no fechamento da data-com ganhou o direito ao provento (já está em `conta.direitos`)."""

    provento: Provento
    direito: Direito


@dataclass(frozen=True)
class SemDireito:
    """Provento em dinheiro sem posição no fechamento da data-com."""

    provento: Provento


@dataclass(frozen=True)
class SubscricaoIgnorada:
    """Direito de subscrição: só registrado (o motor não o exerce)."""

    provento: Provento


@dataclass(frozen=True)
class AjusteAplicado:
    """Desdobramento, grupamento ou bonificação aplicado à posição (com a fração em dinheiro)."""

    ajuste: AjusteCorporativo


@dataclass(frozen=True)
class SemEfeito:
    """Evento de razão sem posição a ajustar: a da data-com já saiu, ou a atual foi aberta depois da data-com."""

    tipos: tuple[str, ...]
    data_ex: date
    motivo: Literal["posicao_saiu", "aberta_depois_da_data_com"]


FatoEvento = DireitoCriado | SemDireito | SubscricaoIgnorada | AjusteAplicado | SemEfeito


def aplicar_grupo(
    conta: Conta, grupo: GrupoEventos, *, na_data_com: int, preco_data_com: Callable[[], Decimal], t: date
) -> list[FatoEvento]:
    """Aplica à `conta`, no pregão `t`, os eventos do `grupo` e devolve os fatos para a trilha, na ordem: direitos
    (dinheiro), subscrições, razão (ver o módulo).

    `na_data_com` é a quantidade da posição no fechamento da data-com (quem decide o direito em dinheiro); a razão se
    aplica à posição atual só se ela foi aberta até a data-com (`aberta_em`: uma reaberta depois, mesmo antes da
    liberação de um evento tardio, já está na escala de depois do evento); `preco_data_com` dá o último fechamento
    até a data-com (o preço da fração), pedido só quando há razão a aplicar.
    Sem posição agora nem na data-com, o grupo não diz respeito à Conta (nenhum fato)."""
    posicao = conta.posicoes.get(grupo.ticker)
    if posicao is None and na_data_com == 0:
        return []
    fatos: list[FatoEvento] = []
    for provento in grupo.dinheiro:
        if na_data_com == 0:
            fatos.append(SemDireito(provento))
            continue
        direito = criar_direito(provento, na_data_com, t)
        conta.direitos.append(direito)
        fatos.append(DireitoCriado(provento, direito))
    fatos.extend(SubscricaoIgnorada(p) for p in grupo.sem_ajuste)
    if not grupo.razao:
        return fatos
    tipos = tuple(p.tipo for p in grupo.razao)
    if posicao is None:
        fatos.append(SemEfeito(tipos, grupo.data_ex, "posicao_saiu"))
    elif posicao.aberta_em > grupo.data_com:
        fatos.append(SemEfeito(tipos, grupo.data_ex, "aberta_depois_da_data_com"))
    else:
        fatos.append(AjusteAplicado(aplicar_razao(conta, grupo, preco_data_com(), t)))
    return fatos


def cancela_abertura(grupo: GrupoEventos, data_decisao: date) -> bool:
    """Uma compra decidida antes do data-ex de um evento de razão do `grupo` é cancelada no data-ex (como a B3 faz com
    as ofertas em aberto): quantidade, stop e alvo foram decididos na escala de antes do evento. Uma decidida depois
    do data-ex (evento tardio) já viu os preços ajustados e segue."""
    return bool(grupo.razao) and data_decisao < grupo.data_ex


# --- deslistagem ---------------------------------------------------------------------------------------------------


def deslistagem(
    ultimo_negocio: date, t: date, *, contar_pregoes: Callable[[date, date], int], limite: int
) -> int | None:
    """Os pregões sem negócio desde `ultimo_negocio` (exclusive) até `t` (exclusive: no passo 2, `t` ainda não
    negociou), se já são `limite` ou mais (a posição é dada como deslistada em `t`, ver o módulo); senão None.
    `contar_pregoes(de, ate)` conta os pregões dos dois extremos, inclusive (que precisam estar no calendário)."""
    if ultimo_negocio >= t:
        raise ValueError(f"último negócio ({ultimo_negocio}) precisa ser antes do pregão {t}")
    sem_negocio = contar_pregoes(ultimo_negocio, t) - 2
    return sem_negocio if sem_negocio >= limite else None
