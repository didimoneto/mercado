"""Decisão → Ordens v1 do motor (PRD RF-16; techspec `analista/conversao.py`).

- `manter` → nada;
- `ajustar` → Ordem `ajustar` com o `novo_stop`/`novo_alvo` (nulo mantém o atual; prazo nulo mantém o prazo);
- `fechar` → Ordem `fechar` (a posição inteira; numa estrutura, todas as pernas; ações que cobrem venda coberta
  não passam pelas regras, porque o motor só venderia as livres);
- operação nova → Ordem `abrir`.

Nas revisões, `id_tese` = `id_posicao` (o id da Tese que abriu a posição, `ContaView`), e instrumento, ativo,
convicção e referência do gatilho vêm da posição (a Ordem confere stop e alvo no eixo da referência dela, que
precisa ser o da posição); o texto da Ordem é a justificativa da revisão. Nas novas, `id_tese` =
`id_tese_nova(D, n, ativo)` (determinístico, sem relógio; único na Rodada porque D é único) e o texto é a Tese; a
invalidação fica na Decisão (`decisao.json`/`decisao.md`), que a Rodada usa para mostrar as Teses na carteira.

`para_ordens` converte a `Validacao` de `regras.validar` (a porta única: schema, `Desanonimizador` do modo
anonimizado e regras de D, que rodam uma vez só) no contexto de D que a própria `Validacao` guarda (não há como
converter contra outra Conta ou outro D) e monta as Ordens, todas ou nenhuma (`DecisaoInvalida`, com os erros
da validação se ela não passou). Uma Ordem que o contrato recusasse mesmo depois das regras também vira
`DecisaoInvalida` (rede de segurança: nunca uma conversão parcial).
Ordem das Ordens: as revisões na ordem da Decisão (fechamentos liberam margem antes das aberturas no passo 10) e
depois as novas.

**Modo anonimizado** (RF-08): `Desanonimizacao(mapa)` é o `regras.Desanonimizador` de D, que `validar` aplica entre
o schema e as regras, antes de qualquer Ordem: códigos de ativo e de objeto (`A07`/`O07`), séries (`O07-…`) e Teses
(`T-…`) voltam aos reais pelo `snapshot.anonimizar.MapaAnonimo` de D, e stop, alvo, `novo_stop` e `novo_alvo` voltam
da escala base 100 do ativo/objeto aos reais (× referência / 100, ao centavo: a mesma escala vale para a referência
pelo objeto e pelo prêmio, que está em % do objeto). Um ativo ou série que não é código do Snapshot de D (inclusive
um ticker real que o analista tenha adivinhado) é violação: a Ordem nunca sai num ativo que o analista não viu.
As mensagens de erro que voltam ao analista na nova tentativa passam por `anonimizar_erros`: a limpeza de texto do
mapa (códigos no lugar de tickers, séries e Teses; datas fora) e os números com casas decimais (preços, prêmios e
valores reais das regras) trocados por `[valor]`; se o scanner do anonimizado ainda achar algo, só o aviso genérico
`ERROS_OMITIDOS` volta.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import NamedTuple

from pydantic import ValidationError

from mercado.analista.decisao import (
    Decisao,
    DecisaoInvalida,
    ErroDecisao,
    OperacaoNova,
    RevisaoPosicao,
    em_reais,
)
from mercado.analista.regras import Validacao
from mercado.backtest.ordens import CONTRATO_ORDEM, Ordem, motivo_de_validacao
from mercado.snapshot.anonimizar import MapaAnonimo
from mercado.snapshot.conta import PosicaoView
from mercado.snapshot.vazamento import escanear_texto

VALOR_OMITIDO = "[valor]"
ERROS_OMITIDOS = (
    "- a Decisão foi recusada pelas regras de D (detalhes omitidos no modo anonimizado); confira cada operação "
    "contra o Snapshot: códigos de ativos e séries, lado do stop e do alvo na escala base 100, uma revisão por "
    "posição aberta"
)
_DECIMAL = re.compile(r"(?<![\w.])-?\d+\.\d+(?![\w.])")


_ID_TESE_NOVA = re.compile(r"(?P<d>\d{4}-\d{2}-\d{2})-(?P<indice>\d+)-(?P<ativo>.+)")


class IdTeseNova(NamedTuple):
    """As partes de um `id_tese_nova`."""

    d: date
    indice: int
    ativo: str


def id_tese_nova(d: date, indice: int, ativo: str) -> str:
    """O id da Tese da `indice`-ésima operação nova (a partir de 1) da Decisão de `d` (lido por `ler_id_tese_nova`)."""
    return f"{d.isoformat()}-{indice}-{ativo}"


def ler_id_tese_nova(id_tese: str) -> IdTeseNova | None:
    """O inverso de `id_tese_nova`: a Data, o índice e o ativo; None se `id_tese` não tem esse formato."""
    casado = _ID_TESE_NOVA.fullmatch(id_tese)
    if casado is None:
        return None
    try:
        d = date.fromisoformat(casado["d"])
    except ValueError:
        return None
    return IdTeseNova(d, int(casado["indice"]), casado["ativo"])


def _ordem_revisao(r: RevisaoPosicao, p: PosicaoView, d: date) -> Ordem:
    acao = "fechar" if r.acao == "fechar" else "ajustar"
    return Ordem.model_validate(
        {
            "versao": CONTRATO_ORDEM,
            "data_decisao": d,
            "id_tese": p.id_posicao,
            "tese": r.justificativa,
            "acao": acao,
            "instrumento": p.instrumento,
            "ativo": p.ativo,
            "stop": None if r.novo_stop is None else em_reais(r.novo_stop),
            "alvo": None if r.novo_alvo is None else em_reais(r.novo_alvo),
            "referencia_gatilho": p.referencia_gatilho,
            "conviccao": p.conviccao,
            "prazo_pregoes": None,
        }
    )


def _ordem_nova(op: OperacaoNova, d: date, indice: int) -> Ordem:
    return Ordem.model_validate(
        {
            "versao": CONTRATO_ORDEM,
            "data_decisao": d,
            "id_tese": id_tese_nova(d, indice, op.ativo),
            "tese": op.tese,
            "acao": "abrir",
            "instrumento": op.instrumento,
            "ativo": op.ativo,
            "series": op.series,
            "stop": em_reais(op.stop),
            "alvo": em_reais(op.alvo),
            "referencia_gatilho": op.referencia_gatilho,
            "conviccao": op.conviccao,
            "prazo_pregoes": op.prazo_pregoes,
        }
    )


def para_ordens(validacao: Validacao) -> list[Ordem]:
    """As Ordens v1 da Decisão de `validar(bruto, ctx, anon)`, no `ctx` da validação (ver o módulo);
    `DecisaoInvalida` com os erros da validação se ela não passou."""
    dec = validacao.exigir()
    ctx = validacao.ctx
    posicoes = {p.id_posicao: p for p in ctx.conta.posicoes}
    ordens: list[Ordem] = []
    falhas: list[ErroDecisao] = []
    for i, r in enumerate(dec.revisao):
        if r.acao == "manter":
            continue
        try:
            ordens.append(_ordem_revisao(r, posicoes[r.id_posicao], ctx.d))
        except ValidationError as erro:
            falhas.append(ErroDecisao(f"revisao[{i}]", f"Ordem fora do contrato v1: {motivo_de_validacao(erro)}"))
    for i, op in enumerate(dec.novas):
        try:
            ordens.append(_ordem_nova(op, ctx.d, i + 1))
        except ValidationError as erro:
            falhas.append(ErroDecisao(f"novas[{i}]", f"Ordem fora do contrato v1: {motivo_de_validacao(erro)}"))
    if falhas:
        raise DecisaoInvalida(falhas)
    return ordens


# --- modo anonimizado ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Desanonimizacao:
    """O `regras.Desanonimizador` de uma Data de decisão do modo anonimizado (ver o módulo)."""

    mapa: MapaAnonimo

    def desfazer(self, decisao: Decisao) -> Decisao:
        erros: list[ErroDecisao] = []
        revisao = tuple(self._revisao(r, f"revisao[{i}]", erros) for i, r in enumerate(decisao.revisao))
        novas = tuple(self._nova(op, f"novas[{i}]", erros) for i, op in enumerate(decisao.novas))
        if erros:
            raise DecisaoInvalida(erros)
        return decisao.model_copy(update={"revisao": revisao, "novas": novas})

    def _revisao(self, r: RevisaoPosicao, local: str, erros: list[ErroDecisao]) -> RevisaoPosicao:
        real = self.mapa.tese_real(r.id_posicao)
        if real is None:
            erros.append(ErroDecisao(f"{local}.id_posicao", "não é o id de uma posição aberta do Snapshot (T-…)"))
            return r
        ativo = self.mapa.posicoes[real]
        return r.model_copy(
            update={
                "id_posicao": real,
                "novo_stop": self._preco_real(ativo, r.novo_stop, f"{local}.novo_stop", erros),
                "novo_alvo": self._preco_real(ativo, r.novo_alvo, f"{local}.novo_alvo", erros),
            }
        )

    def _nova(self, op: OperacaoNova, local: str, erros: list[ErroDecisao]) -> OperacaoNova:
        ativo = self.mapa.ativo_real(op.ativo)
        if ativo is None:
            erros.append(ErroDecisao(f"{local}.ativo", "não é código de ativo (A…) ou objeto (O…) deste Snapshot"))
            return op
        series: list[str] = []
        for j, codigo in enumerate(op.series):
            serie = self.mapa.serie_real(codigo)
            if serie is None:
                erros.append(ErroDecisao(f"{local}.series[{j}]", "não é código de série deste Snapshot (O…-…)"))
            series.append(serie or codigo)
        return op.model_copy(
            update={
                "ativo": ativo,
                "series": tuple(series),
                "stop": self._preco_real(ativo, op.stop, f"{local}.stop", erros),
                "alvo": self._preco_real(ativo, op.alvo, f"{local}.alvo", erros),
            }
        )

    def _preco_real(self, ativo: str, valor: float | None, local: str, erros: list[ErroDecisao]) -> float | None:
        """`MapaAnonimo.para_real`, com um valor que vira zero no centavo (pequeno demais na escala base 100 de um
        ativo barato) como erro da Decisão: o `model_copy` não valida de novo, e a Ordem sairia com stop ou alvo 0."""
        real = self.mapa.para_real(ativo, valor)
        if valor is not None and valor > 0 and real is not None and real <= 0:
            erros.append(
                ErroDecisao(local, "pequeno demais na escala base 100: fica abaixo de um centavo no preço real")
            )
        return real

    def _limpo(self, texto: str) -> bool:
        return not escanear_texto(texto, self.mapa.d, datas=self.mapa.proibidos())

    def anonimizar_erros(self, texto: str) -> str:
        limpo = _DECIMAL.sub(VALOR_OMITIDO, self.mapa.texto(texto) or "")
        return limpo if self._limpo(limpo) else ERROS_OMITIDOS

    def anonimizar_texto(self, texto: str) -> str:
        limpo = self.mapa.texto(texto) or ""
        return limpo if self._limpo(limpo) else "(omitido no modo anonimizado)"
