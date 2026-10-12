"""`decisao.md`: a Decisão em markdown legível (PRD RF-15), aberta no Obsidian junto com a Rodada.

Começa pelo aviso de simulação (o mesmo do Snapshot, `snapshot.formato.AVISO`) e traz o cenário, a revisão de cada
posição aberta (com stop/alvo atuais e novos e a justificativa), as operações novas com Tese e gatilho de
invalidação e as notas do Vault citadas (como links do Obsidian). Determinístico: mesma Decisão, mesmo D e mesma
Conta → mesmos bytes; números com ponto decimal e datas ISO, como no Snapshot. Uma revisão de posição que não está
na Conta (Decisão inválida guardada para auditoria) aparece marcada, sem quebrar o render.
"""

from __future__ import annotations

from datetime import date

from mercado.analista.decisao import Decisao, OperacaoNova, RevisaoPosicao
from mercado.snapshot import formato as f
from mercado.snapshot.conta import ContaView, PosicaoView

ROTULO_ACAO = {"manter": "Manter", "ajustar": "Ajustar", "fechar": "Fechar"}
ROTULO_REFERENCIA = {"objeto": "preço do objeto/ativo", "premio": "prêmio da opção"}


def _paragrafo(texto: str) -> list[str]:
    """Texto livre do analista como parágrafos (linhas em branco normalizadas)."""
    blocos = [" ".join(b.split()) for b in texto.strip().split("\n\n")]
    saida: list[str] = []
    for bloco in blocos:
        if bloco:
            saida += [bloco, ""]
    return saida or [f.AUSENTE, ""]


def _revisao(r: RevisaoPosicao, p: PosicaoView | None) -> list[str]:
    if p is None:
        linhas = [f"### {r.id_posicao} (não está na carteira de D)", ""]
    else:
        series = f" ({', '.join(p.pernas)})" if p.pernas else ""
        linhas = [f"### {p.id_posicao}: {p.instrumento} {p.ativo}{series}", ""]
    linhas.append(f"- **Decisão:** {ROTULO_ACAO[r.acao]}")
    if p is not None:
        linhas.append(
            f"- Atual: stop {f.num(p.stop)}, alvo {f.num(p.alvo)} "
            f"(pelo {ROTULO_REFERENCIA[p.referencia_gatilho]}), "
            f"P&L {f.pct_sinal(p.resultado_pct)}, {p.dias_em_aberto} pregões em aberto"
        )
    if r.acao == "ajustar":
        linhas.append(f"- Novo stop: {f.num(r.novo_stop) if r.novo_stop is not None else 'mantido'}")
        linhas.append(f"- Novo alvo: {f.num(r.novo_alvo) if r.novo_alvo is not None else 'mantido'}")
    linhas += ["", "**Justificativa.**", "", *_paragrafo(r.justificativa)]
    return linhas


def _nova(n: int, op: OperacaoNova) -> list[str]:
    series = f" ({', '.join(op.series)})" if op.series else ""
    tabela = f.tabela(
        ["Stop", "Alvo", "Gatilho pelo", "Convicção", "Prazo (pregões)"],
        [[f.num(op.stop), f.num(op.alvo), ROTULO_REFERENCIA[op.referencia_gatilho], str(op.conviccao),
          str(op.prazo_pregoes)]],
    )  # fmt: skip
    return [
        f"### {n}. {op.instrumento} {op.ativo}{series}",
        "",
        tabela,
        "",
        "**Tese.**",
        "",
        *_paragrafo(op.tese),
        "**Invalidação.**",
        "",
        *_paragrafo(op.invalidacao),
    ]


def _nota(nome: str) -> str:
    limpo = nome.strip().removesuffix(".md")
    return f"- [[{limpo}]]"


def decisao_md(dec: Decisao, d: date, conta: ContaView) -> str:
    """O markdown da Decisão de `d` sobre a `conta` de D (a que o analista revisou)."""
    linhas = f.cabecalho(f"Decisão em {f.data(d)}", d)
    linhas += ["## Cenário", "", *_paragrafo(dec.cenario)]
    linhas += ["## Revisão da carteira", ""]
    posicoes = {p.id_posicao: p for p in conta.posicoes}
    if not dec.revisao:
        linhas += ["Sem posições abertas para revisar." if not posicoes else "Nenhuma revisão.", ""]
    for r in dec.revisao:
        linhas += _revisao(r, posicoes.get(r.id_posicao))
    linhas += ["## Operações novas", ""]
    if not dec.novas:
        linhas += ["Nenhuma operação nova.", ""]
    for n, op in enumerate(dec.novas, start=1):
        linhas += _nova(n, op)
    linhas += ["## Notas do Vault consultadas", ""]
    linhas += [_nota(n) for n in dec.notas_vault] if dec.notas_vault else ["Nenhuma."]
    return f.documento(linhas)
