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
"""

from __future__ import annotations

from datetime import date

from pydantic import ValidationError

from mercado.analista.decisao import DecisaoInvalida, ErroDecisao, OperacaoNova, RevisaoPosicao, em_reais
from mercado.analista.regras import Validacao
from mercado.backtest.ordens import CONTRATO_ORDEM, Ordem, motivo_de_validacao
from mercado.snapshot.conta import PosicaoView


def id_tese_nova(d: date, indice: int, ativo: str) -> str:
    """O id da Tese da `indice`-ésima operação nova (a partir de 1) da Decisão de `d`."""
    return f"{d.isoformat()}-{indice}-{ativo}"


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
