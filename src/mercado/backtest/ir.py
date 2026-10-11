"""Apuração mensal do IR da Conta simulada (PRD RF-22 a RF-25; Lei 11.033/2004, IN RFB 1.585/2015, simplificada).

As regras (alíquotas, isenção, IRRF, compensação) vêm de `regras.tributacao` pela data: nada de número aqui. O motor
chama, no passo 9 de cada pregão t:

1. `classificar_pregao(t, execucoes_de_t, fracoes_de_t)`: separa as alienações do pregão em **comum** e **day
   trade** e calcula o IRRF do pregão (`PregaoIR`);
2. no último pregão do mês, `apurar_mes(t, pregoes_do_mes, prejuizos=, credito_irrf=)` (`ApuracaoMensal`) e
   `registrar_apuracao(conta, apuracao)` (prejuízos, crédito de IRRF e débitos a pagar na Conta);
3. em todo pregão, `pagar_ir(conta, t, ultimo_pregao_do_mes=)`: debita do caixa o que venceu.

**Custo médio e day trade.** O custo médio ponderado (com os custos de compra) é o da `Conta`, e o resultado de cada
venda sobre ele vem na `Execucao` (`resultado`). Day trade é compra e venda do mesmo ativo no mesmo pregão: as
compras e vendas de um ativo no pregão são pareadas em FIFO (na ordem de execução, em qualquer sentido: venda antes
da compra também pareia), e a quantidade pareada é day trade, com resultado = valor líquido da venda − custo da
compra do próprio pregão (preços unitários com os custos de cada operação). O que sobra da venda é operação comum,
com a parte proporcional do `resultado` sobre o custo médio. Hoje o motor só abre uma posição por ativo, então o day
trade é sempre a posição aberta no leilão e vendida no mesmo pregão (gatilho), e as duas contas coincidem; numa
venda de posição antiga com recompra no mesmo pregão, o custo médio da Conta (que soma a recompra) deixaria de ser
o fiscal (follow-up da Tarefa 5).

**Isenção.** O ganho das vendas em que `RegrasIR.isencao_aplica` vale (ações à vista: nem ETF, nem opções, nem day
trade, nem venda por exercício) é isento se a soma das vendas **dessas mesmas operações** no mês fica até
`isencao.limite_vendas_mes` (R$ 20 mil). Se o resultado líquido delas no mês é perda, ela fica na base comum e é
compensável (a isenção é do ganho). A fração de ação liquidada num evento corporativo e a liquidação de um
deslistado contam como venda à vista.

**IRRF.** Por pregão, ao centavo: `irrf.aliquota["comum"]` (0,005%) sobre o valor das vendas comuns à vista e sobre a
soma positiva dos prêmios de opções do pregão (vendas − compras, nas partes comuns: as que o FIFO não pareou);
`irrf.aliquota["day_trade"]` (1%) sobre o resultado positivo do day trade do pregão; nada na venda por exercício
(`irrf.incide_no_exercicio`). No mês, o total de cada categoria até `irrf.dispensa_ate` (R$ 1) não é retido. O
IRRF retido sai do caixa na apuração (simplificação: na vida real, na liquidação de cada venda) e é abatido do IR
devido do mês; o que sobra fica como crédito para os meses seguintes (`Conta.saldo_irrf`).

**Compensação.** Resultado negativo de uma categoria vira prejuízo dela, sem prazo; o ganho de uma categoria só usa
prejuízos das categorias que `RegrasIR.pode_compensar` permitir (hoje: comum com comum, day trade com day trade).

**DARF.** IR devido do mês − IRRF abatido, debitado no último pregão do mês seguinte (`DebitoIR` na Conta). Sem caixa
suficiente, paga-se o que der no vencimento e o resto fica em atraso, pago inteiro no primeiro pregão em que o caixa
cobrir o que falta (registrado). O débito que vence no pregão tem prioridade sobre um atrasado que o caixa não cobre
inteiro (`pagar_ir`).
Não há DARF mínimo nem multa/juros de atraso (simplificações registradas).

**Opções.** O titular realiza na venda da opção (ou no pó: venda a zero, `motivo_saida="po"`, com a perda). O
lançador abre com uma venda sem `resultado` (o prêmio recebido entra na soma dos prêmios do IRRF do pregão, mas nada
realiza ainda) e realiza no encerramento: a recompra, o pó (compra a zero, com o ganho do prêmio) ou o exercício,
uma compra com `resultado` (operação comum de valor de alienação zero). No exercício o prêmio vai para o custo ou o
preço do objeto (`valor_com_premio`, art. 60), a perna sai com resultado zero e a venda do objeto com `motivo_saida`
de exercício é `venda_por_exercicio` (fora da isenção e do IRRF).

`quadro_ir`/`gravar_ir` dão o registro mensal (`ir.parquet` da Rodada).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal, get_args

import polars as pl

from mercado.backtest.conta import ZERO, Conta, DebitoIR, ao_centavo
from mercado.backtest.eventos import AjusteCorporativo
from mercado.backtest.execucao import Execucao, Lado, MotivoSaida
from mercado.backtest.painel import CLASSE_OPCAO
from mercado.regras.tributacao import Categoria, ClasseIR, RegrasIR, regras_ir
from mercado.regras.vigencia import TabelaVigencias

CATEGORIAS: tuple[Categoria, ...] = get_args(Categoria)
MOTIVOS_EXERCICIO: frozenset[MotivoSaida] = frozenset({"exercicio", "exercicio_antecipado"})


def mes_de(d: date) -> date:
    """O mês de `d` (o primeiro dia dele)."""
    return d.replace(day=1)


def mes_seguinte(mes: date) -> date:
    return date(mes.year + mes.month // 12, mes.month % 12 + 1, 1)


# --- classificação do pregão ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class OperacaoIR:
    """Uma alienação (ou a parte dela de uma categoria) que entra na apuração do mês."""

    data: date
    ativo: str
    classe: ClasseIR
    categoria: Categoria
    quantidade: Decimal
    venda: Decimal
    """Valor de alienação da parte (financeiro bruto proporcional, sem arredondar)."""
    resultado: Decimal
    """Ganho (ou perda) líquido dos custos, sem arredondar."""
    venda_por_exercicio: bool = False


@dataclass(frozen=True)
class PregaoIR:
    """O que um pregão leva para a apuração do mês: as alienações classificadas e o IRRF calculado nele."""

    data: date
    operacoes: tuple[OperacaoIR, ...]
    irrf: Mapping[Categoria, Decimal]
    """IRRF do pregão por categoria (todas as de `CATEGORIAS`), ao centavo, antes da dispensa mensal."""


@dataclass
class _Perna:
    """Uma execução do pregão no pareamento FIFO: quanto ainda não foi pareado e o que a parte pareada rendeu."""

    execucao: Execucao
    livre: int
    pareada: int = 0
    resultado_pareado: Decimal = ZERO

    def valor(self, quantidade: int) -> Decimal:
        """Valor de `quantidade` unidades com os custos, proporcional: custo da compra (financeiro + custo) ou valor
        líquido da venda (financeiro − custo). Multiplica antes de dividir: a perna inteira dá o valor exato."""
        x = self.execucao
        return x.valor_liquido * quantidade / x.quantidade


def _parear(execucoes: Sequence[Execucao]) -> list[_Perna]:
    """Pareia em FIFO as compras e vendas de um ativo no pregão (na ordem dada); devolve todas as pernas, na mesma
    ordem (`livre` é o que ficou sem par: a parte comum). O que não foi negociado no pregão (`abertura` None: a
    entrega do objeto e o encerramento da opção no exercício, o pó, a liquidação pelo intrínseco e a deslistagem)
    não pareia: a negociação de um ativo e o exercício da opção sobre ele no mesmo dia não são day trade (IN 1.585,
    art. 65)."""
    filas: dict[Lado, list[_Perna]] = {"compra": [], "venda": []}
    pernas: list[_Perna] = []
    for execucao in execucoes:
        perna = _Perna(execucao, execucao.quantidade)
        pernas.append(perna)
        if execucao.abertura is None:
            continue
        oposta = filas["venda" if execucao.lado == "compra" else "compra"]
        while perna.livre > 0 and oposta:
            outra = oposta[0]
            q = min(perna.livre, outra.livre)
            venda, compra = (outra, perna) if execucao.lado == "compra" else (perna, outra)
            venda.pareada += q
            venda.resultado_pareado += venda.valor(q) - compra.valor(q)
            perna.livre -= q
            outra.livre -= q
            if outra.livre == 0:
                oposta.pop(0)
        if perna.livre > 0:
            filas[execucao.lado].append(perna)
    return pernas


def _operacoes_da_venda(perna: _Perna, t: date) -> list[OperacaoIR]:
    x = perna.execucao
    # `resultado` None numa venda só na abertura de uma opção vendida (ver `Execucao.resultado`).
    if x.resultado is None and x.classe != CLASSE_OPCAO:
        raise ValueError(f"venda de {x.ativo} em {x.data} sem resultado")
    por_exercicio = x.motivo_saida in MOTIVOS_EXERCICIO
    operacoes: list[OperacaoIR] = []
    if perna.pareada:
        operacoes.append(
            OperacaoIR(
                t,
                x.ativo,
                x.classe,
                "day_trade",
                Decimal(perna.pareada),
                x.financeiro * perna.pareada / x.quantidade,
                perna.resultado_pareado,
                por_exercicio,
            )
        )
    comum = x.quantidade - perna.pareada
    if comum and x.resultado is not None:  # a abertura de uma opção vendida só realiza no encerramento
        operacoes.append(
            OperacaoIR(
                t,
                x.ativo,
                x.classe,
                "comum",
                Decimal(comum),
                x.financeiro * comum / x.quantidade,
                x.resultado * comum / x.quantidade,
                por_exercicio,
            )
        )
    return operacoes


def _operacoes_do_encerramento(perna: _Perna, t: date) -> list[OperacaoIR]:
    """A recompra (ou o pó, ou o exercício) de uma opção vendida: o resultado do lançador realiza aqui, na parte
    comum; a parte pareada em day trade já entrou pela venda do mesmo pregão."""
    x = perna.execucao
    if x.resultado is None or perna.livre == 0:
        return []
    return [
        OperacaoIR(
            t,
            x.ativo,
            x.classe,
            "comum",
            Decimal(perna.livre),
            ZERO,
            x.resultado * perna.livre / x.quantidade,
            x.motivo_saida in MOTIVOS_EXERCICIO,
        )
    ]


def classificar_pregao(
    t: date,
    execucoes: Iterable[Execucao],
    fracoes: Iterable[OperacaoIR] = (),
    *,
    tabela: TabelaVigencias[RegrasIR] | None = None,
) -> PregaoIR:
    """As alienações do pregão `t` em comum e day trade e o IRRF do pregão (ver o módulo). `execucoes` são as do
    pregão, na ordem em que aconteceram; `fracoes`, as frações de ação liquidadas em eventos (`operacao_da_fracao`)."""
    por_ativo: dict[str, list[Execucao]] = defaultdict(list)
    for execucao in execucoes:
        if execucao.data != t:
            raise ValueError(f"execução de {execucao.data} classificada no pregão {t}")
        por_ativo[execucao.ativo].append(execucao)
    regras = regras_ir(t, tabela=tabela).irrf
    operacoes: list[OperacaoIR] = list(fracoes)
    base_comum = ZERO
    premios = ZERO
    for ativo in sorted(por_ativo):
        for perna in _parear(por_ativo[ativo]):
            x = perna.execucao
            if x.lado == "venda":
                operacoes.extend(_operacoes_da_venda(perna, t))
                if x.resultado is None:
                    # Abertura de opção vendida: o prêmio da parte comum entra na soma dos prêmios do pregão.
                    premios += x.financeiro * perna.livre / x.quantidade
                continue
            operacoes.extend(_operacoes_do_encerramento(perna, t))
            if x.classe == "opcao":
                # A parte comum (não pareada em day trade) da compra de opção sai da soma dos prêmios do pregão.
                premios -= x.financeiro * perna.livre / x.quantidade
    for op in operacoes:
        if op.categoria != "comum" or (op.venda_por_exercicio and not regras.incide_no_exercicio):
            continue
        if op.classe == "opcao":
            premios += op.venda
        else:
            base_comum += op.venda
    day_trade = sum((op.resultado for op in operacoes if op.categoria == "day_trade"), ZERO)
    bases = {"comum": base_comum + max(premios, ZERO), "day_trade": max(day_trade, ZERO)}
    irrf = {c: ao_centavo(bases[c] * regras.aliquota[c]) for c in CATEGORIAS}
    return PregaoIR(t, tuple(operacoes), irrf)


def operacao_da_fracao(ajuste: AjusteCorporativo) -> OperacaoIR | None:
    """A fração de ação liquidada em dinheiro num desdobramento/grupamento/bonificação, como alienação comum à vista
    da classe da posição ajustada (None se não houve fração)."""
    frac = ajuste.fracionamento
    if frac.fracao <= 0:
        return None
    return OperacaoIR(
        ajuste.data, frac.ativo, ajuste.classe, "comum", frac.fracao, frac.valor_fracao, frac.resultado_fracao
    )


# --- apuração mensal -----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ApuracaoCategoria:
    """A apuração de uma categoria no mês (valores ao centavo)."""

    categoria: Categoria
    resultado: Decimal
    """Resultado tributável do mês (sem o ganho isento): ganhos − perdas."""
    prejuizo_anterior: Decimal
    """Prejuízo acumulado desta categoria antes do mês."""
    prejuizo_usado: Decimal
    """Quanto do prejuízo desta categoria abateu ganhos no mês."""
    base: Decimal
    aliquota: Decimal
    imposto: Decimal
    prejuizo_acumulado: Decimal
    """Prejuízo desta categoria transportado para o mês seguinte."""
    irrf: Decimal
    """IRRF retido no mês (zero se o total ficou na dispensa)."""


@dataclass(frozen=True)
class ApuracaoMensal:
    """A apuração do IR de um mês (uma linha de `ir.parquet`)."""

    mes: date
    data_apuracao: date
    vendas_isencao: Decimal
    """Soma das vendas que contam para o limite da isenção (ações à vista comuns, sem exercício)."""
    limite_isencao: Decimal
    isento: bool
    ganho_isento: Decimal
    categorias: Mapping[Categoria, ApuracaoCategoria]
    """Uma por categoria, na ordem de `CATEGORIAS`."""
    irrf_credito_anterior: Decimal
    irrf_abatido: Decimal
    irrf_credito_final: Decimal
    darf: Decimal
    vencimento_darf: date
    """O mês do pagamento do DARF (primeiro dia; paga-se no último pregão dele)."""

    @property
    def imposto(self) -> Decimal:
        return sum((c.imposto for c in self.categorias.values()), ZERO)

    @property
    def irrf(self) -> Decimal:
        return sum((c.irrf for c in self.categorias.values()), ZERO)

    @property
    def houve_movimento(self) -> bool:
        """Se o mês teve alienações (tributáveis ou isentas) ou IRRF; um mês parado só repete o estado anterior."""
        return bool(
            self.vendas_isencao or self.ganho_isento or self.irrf or any(c.resultado for c in self.categorias.values())
        )


def apurar_mes(
    t: date,
    pregoes: Sequence[PregaoIR],
    *,
    prejuizos: Mapping[Categoria, Decimal],
    credito_irrf: Decimal,
    tabela: TabelaVigencias[RegrasIR] | None = None,
) -> ApuracaoMensal:
    """Apura o mês de `t` (o último pregão do mês) com os `pregoes` dele, os `prejuizos` acumulados por categoria e o
    crédito de IRRF de meses anteriores (ver o módulo)."""
    mes = mes_de(t)
    if any(mes_de(p.data) != mes or p.data > t for p in pregoes):
        raise ValueError(f"apuração de {mes:%Y-%m} com pregões de fora do mês ou depois de {t}")
    regras = regras_ir(t, tabela=tabela)
    operacoes = [op for p in pregoes for op in p.operacoes]

    elegiveis = [op for op in operacoes if _elegivel(op, regras)]
    vendas_isencao = ao_centavo(sum((op.venda for op in elegiveis), ZERO))
    isento = vendas_isencao <= regras.isencao.limite_vendas_mes
    ganho_elegiveis = sum((op.resultado for op in elegiveis), ZERO)
    excluir_isento = isento and ganho_elegiveis > 0
    ganho_isento = ao_centavo(ganho_elegiveis) if excluir_isento else ZERO
    tributaveis = [op for op in operacoes if not (excluir_isento and _elegivel(op, regras))]

    resultado = {
        c: ao_centavo(sum((op.resultado for op in tributaveis if op.categoria == c), ZERO)) for c in CATEGORIAS
    }
    saldo = {c: prejuizos[c] for c in CATEGORIAS}
    usado = dict.fromkeys(CATEGORIAS, ZERO)
    base = dict.fromkeys(CATEGORIAS, ZERO)
    for c in CATEGORIAS:
        if resultado[c] < 0:
            saldo[c] += -resultado[c]
    for c in CATEGORIAS:
        resta = max(resultado[c], ZERO)
        # Primeiro o prejuízo da própria categoria, depois o das outras que as regras deixarem.
        for origem in sorted(CATEGORIAS, key=lambda o: o != c):
            if resta == 0 or not regras.pode_compensar(origem, c):
                continue
            abate = min(saldo[origem], resta)
            saldo[origem] -= abate
            usado[origem] += abate
            resta -= abate
        base[c] = resta

    irrf_bruto = {c: sum((p.irrf[c] for p in pregoes), ZERO) for c in CATEGORIAS}
    irrf = {c: ZERO if irrf_bruto[c] <= regras.irrf.dispensa_ate else irrf_bruto[c] for c in CATEGORIAS}
    categorias = {
        c: ApuracaoCategoria(
            categoria=c,
            resultado=resultado[c],
            prejuizo_anterior=prejuizos[c],
            prejuizo_usado=usado[c],
            base=base[c],
            aliquota=regras.aliquota[c],
            imposto=ao_centavo(base[c] * regras.aliquota[c]),
            prejuizo_acumulado=saldo[c],
            irrf=irrf[c],
        )
        for c in CATEGORIAS
    }
    imposto = sum((c.imposto for c in categorias.values()), ZERO)
    credito = credito_irrf + sum(irrf.values(), ZERO)
    abatido = min(credito, imposto)
    return ApuracaoMensal(
        mes=mes,
        data_apuracao=t,
        vendas_isencao=vendas_isencao,
        limite_isencao=regras.isencao.limite_vendas_mes,
        isento=isento,
        ganho_isento=ganho_isento,
        categorias=categorias,
        irrf_credito_anterior=credito_irrf,
        irrf_abatido=abatido,
        irrf_credito_final=credito - abatido,
        darf=imposto - abatido,
        vencimento_darf=mes_seguinte(mes),
    )


def _elegivel(op: OperacaoIR, regras: RegrasIR) -> bool:
    """Se a venda pode ter o ganho isento (e por isso conta no limite das vendas do mês)."""
    return regras.isencao_aplica(
        op.classe,
        day_trade=op.categoria == "day_trade",
        venda_por_exercicio=op.venda_por_exercicio,
    )


# --- Conta: prejuízos, crédito de IRRF, débitos e pagamento ---------------------------------------------------------


def registrar_apuracao(conta: Conta, apuracao: ApuracaoMensal) -> None:
    """Leva a apuração para a Conta: prejuízos acumulados, crédito de IRRF e os débitos (IRRF retido, que vence no
    próprio mês, e DARF, no mês seguinte)."""
    conta.prejuizos = {c: cat.prejuizo_acumulado for c, cat in apuracao.categorias.items()}
    conta.saldo_irrf = apuracao.irrf_credito_final
    if apuracao.irrf > 0:
        conta.ir_pendente.append(DebitoIR(apuracao.mes, "irrf", apuracao.irrf, apuracao.mes))
    if apuracao.darf > 0:
        conta.ir_pendente.append(DebitoIR(apuracao.mes, "darf", apuracao.darf, apuracao.vencimento_darf))


@dataclass(frozen=True)
class PagamentoIR:
    """Um débito de IR no caixa (ou a tentativa, no vencimento, sem caixa)."""

    data: date
    tipo: Literal["irrf", "darf"]
    mes_apuracao: date
    pago: Decimal
    restante: Decimal
    em_atraso: bool
    """Pago (ou ainda devido) depois do mês do vencimento."""


def pagar_ir(conta: Conta, t: date, *, ultimo_pregao_do_mes: bool) -> list[PagamentoIR]:
    """Debita do caixa livre (o caixa reservado de puts cobertas e travas de crédito não paga IR) os débitos de IR
    vencidos em `t`, na ordem de `conta.ir_pendente`. No vencimento (último pregão do mês do débito,
    `ultimo_pregao_do_mes`), paga o que o caixa der e registra o pagamento, parcial ou total (ou a
    falta de caixa). Um débito atrasado (de mês anterior) é pago inteiro no primeiro pregão em que o caixa o cobre,
    sem pagamentos picados a cada pregão.

    Prioridade (simplificação): o débito que vence agora vem antes do atrasado. Um atrasado que o caixa não cobre é
    pulado (fica em atraso) e o que vence em `t` paga com o mesmo caixa o que der; o atrasado só sai quando o caixa
    cobrir o valor inteiro dele."""
    mes = mes_de(t)
    pagamentos: list[PagamentoIR] = []
    pendentes: list[DebitoIR] = []
    for debito in conta.ir_pendente:
        atrasado = debito.vencimento < mes
        if not (atrasado or (debito.vencimento == mes and ultimo_pregao_do_mes)):
            pendentes.append(debito)
            continue
        if atrasado and conta.caixa_livre < debito.valor:
            pendentes.append(debito)
            continue
        pago = min(debito.valor, max(conta.caixa_livre, ZERO))
        if pago > 0:
            conta.debitar(pago)
        restante = debito.valor - pago
        pagamentos.append(PagamentoIR(t, debito.tipo, debito.mes_apuracao, pago, restante, atrasado))
        if restante > 0:
            pendentes.append(DebitoIR(debito.mes_apuracao, debito.tipo, restante, debito.vencimento))
    conta.ir_pendente = pendentes
    return pagamentos


# --- opções: prêmio no exercício (gancho para a Tarefa 5) -----------------------------------------------------------


def valor_com_premio(lado: Lado, valor: Decimal, premio: Decimal) -> Decimal:
    """O valor da operação com o objeto no exercício, com o prêmio incorporado (IN 1.585, art. 60).

    `premio` é o que a posição na opção custou, com sinal: positivo se foi paga (titular), negativo se foi recebida
    (lançador). Na compra do objeto o prêmio soma ao custo; na venda, sai do preço: titular de call compra a
    strike + prêmio pago; lançador de call vende a strike + prêmio recebido; titular de put vende a strike − prêmio
    pago; lançador de put compra a strike − prêmio recebido."""
    return valor + premio if lado == "compra" else valor - premio


# --- registro mensal (`ir.parquet`) ---------------------------------------------------------------------------------

_DINHEIRO = pl.Decimal(18, 2)
_TAXA = pl.Decimal(10, 6)
_COLUNAS_CATEGORIA = (
    "resultado",
    "prejuizo_anterior",
    "prejuizo_usado",
    "base",
    "aliquota",
    "imposto",
    "prejuizo_acumulado",
    "irrf",
)


def _schema_ir() -> dict[str, pl.DataType]:
    schema: dict[str, pl.DataType] = {
        "mes": pl.Date(),
        "data_apuracao": pl.Date(),
        "vendas_isencao": _DINHEIRO,
        "limite_isencao": _DINHEIRO,
        "isento": pl.Boolean(),
        "ganho_isento": _DINHEIRO,
    }
    for c in CATEGORIAS:
        for coluna in _COLUNAS_CATEGORIA:
            schema[f"{coluna}_{c}"] = _TAXA if coluna == "aliquota" else _DINHEIRO
    schema |= {
        "irrf_credito_anterior": _DINHEIRO,
        "irrf_abatido": _DINHEIRO,
        "irrf_credito_final": _DINHEIRO,
        "darf": _DINHEIRO,
        "vencimento_darf": pl.Date(),
    }
    return schema


SCHEMA_IR = _schema_ir()
"""Colunas de `ir.parquet`: uma linha por mês apurado; as de categoria têm o sufixo `_comum` / `_day_trade`."""


def _linha(apuracao: ApuracaoMensal) -> dict[str, object]:
    linha: dict[str, object] = {
        "mes": apuracao.mes,
        "data_apuracao": apuracao.data_apuracao,
        "vendas_isencao": apuracao.vendas_isencao,
        "limite_isencao": apuracao.limite_isencao,
        "isento": apuracao.isento,
        "ganho_isento": apuracao.ganho_isento,
    }
    for cat in apuracao.categorias.values():
        for coluna in _COLUNAS_CATEGORIA:
            linha[f"{coluna}_{cat.categoria}"] = getattr(cat, coluna)
    linha |= {
        "irrf_credito_anterior": apuracao.irrf_credito_anterior,
        "irrf_abatido": apuracao.irrf_abatido,
        "irrf_credito_final": apuracao.irrf_credito_final,
        "darf": apuracao.darf,
        "vencimento_darf": apuracao.vencimento_darf,
    }
    return linha


def quadro_ir(apuracoes: Iterable[ApuracaoMensal]) -> pl.DataFrame:
    """O registro mensal do IR (uma linha por mês, no schema `SCHEMA_IR`)."""
    return pl.DataFrame([_linha(a) for a in apuracoes], schema=SCHEMA_IR)


def gravar_ir(apuracoes: Iterable[ApuracaoMensal], caminho: Path) -> Path:
    """Grava `ir.parquet` (o registro mensal) em `caminho` e devolve o caminho."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    quadro_ir(apuracoes).write_parquet(caminho)
    return caminho
