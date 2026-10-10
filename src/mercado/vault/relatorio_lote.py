"""`relatorio.md` de um Lote de curadoria: situação, notas com pendências primeiro (cada pendência com o link da
fonte), notas sem pendências, integridade simulada, ações negadas aos agentes, uso e próximos passos."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from mercado.problemas import linha_de_problema
from mercado.vault.estado_lote import ARQUIVO_USO, Analise, Estado, SituacaoNota
from mercado.vault.nota import ARQUIVO_NOTAS_DO_CURADOR, ARQUIVO_RELATORIO
from mercado.vault.verificacao import VerificacaoNota

logger = logging.getLogger(__name__)


def custo(staging: Path) -> tuple[int, float]:
    """(tentativas, custo estimado em US$) somando as linhas de `uso.jsonl` (uma por tentativa).

    Linha ilegível não conta (aviso no log): o relatório sai mesmo assim, com o custo das outras.
    """
    caminho = staging / ARQUIVO_USO
    if not caminho.is_file():
        return 0, 0.0
    tentativas, total = 0, 0.0
    for numero, linha in enumerate(caminho.read_text(encoding="utf-8").splitlines(), start=1):
        if not linha.strip():
            continue
        try:
            registro = json.loads(linha)
        except json.JSONDecodeError as erro:
            logger.warning("%s:%d: linha de uso ilegível, fora do custo do relatório: %s", caminho, numero, erro)
            continue
        if not isinstance(registro, dict):
            logger.warning("%s:%d: linha de uso não é um objeto, fora do custo do relatório", caminho, numero)
            continue
        tentativas += 1
        valor = (registro.get("uso") or {}).get("total_cost_usd")
        if isinstance(valor, int | float):
            total += float(valor)
    return tentativas, total


def _bloco_da_nota(sit: SituacaoNota) -> list[str]:
    v = sit.verificacao
    linhas = [f"### [[{sit.nome}]] — {v.recomendacao if v else 'sem verificação'}", ""]
    # O comentário do verificador já vai na pendência da recomendação quando ela não é "aprovar".
    if v is not None and v.comentario and not any(p.tipo == "recomendacao" for p in sit.pendencias):
        linhas += [v.comentario, ""]
    itens = [f"- {p.linha()}" for p in sit.pendencias]
    if v is not None:
        confirmadas = sum(a.classificacao == "confirmada" for a in v.afirmacoes)
        itens.append(f"- {confirmadas} de {len(v.afirmacoes)} afirmações confirmadas")
    return [*linhas, *itens, ""]


def _linha_limpa(nome: str, v: VerificacaoNota) -> str:
    comentario = f" — {v.comentario}" if v.comentario else ""
    return f"- [[{nome}]] — {v.recomendacao}; {len(v.afirmacoes)} afirmações confirmadas{comentario}"


def texto_relatorio(estado: Estado, analise: Analise, staging: Path) -> str:
    pendentes = [s for s in analise.notas if s.pendente]
    limpas = [s for s in analise.notas if not s.pendente]
    tentativas, total = custo(staging)
    correcao = estado.etapas.get("correcao")
    if estado.situacao == "concluido":
        situacao = "concluído — pronto para revisão"
    elif estado.situacao == "abortado":
        situacao = f"abortado — {estado.erro}"
    else:
        situacao = f"parado — {estado.erro}; retome com `mercado vault lote --retomar {estado.lote}`"
    integridade = "sem problemas" if not analise.problemas else f"{len(analise.problemas)} problema(s)"
    texto_correcao = {
        None: "não chegou a rodar",
        "ok": "feita (1 ciclo)",
        "pulada": "não foi necessária (ou desligada)",
        "falhou": f"falhou ({correcao.erro if correcao else ''})",
    }[correcao.situacao if correcao else None]
    linhas = [
        f"# Relatório do Lote {estado.lote}",
        "",
        f"- Área: {estado.area} · pedido em {estado.hoje.isoformat()} · tópicos: {'; '.join(estado.topicos)}",
        f"- Situação: {situacao}",
        f"- Notas: {len(analise.notas)} ({len(pendentes)} com pendências, {len(limpas)} sem pendências)",
        f"- Integridade do Vault depois da aprovação (simulada): {integridade}",
        f"- Correção pelo curador: {texto_correcao}",
        f"- Uso: {tentativas} chamada(s) ao Claude Code, custo estimado US$ {total:.2f}",
        f"- Notas do curador: [{ARQUIVO_NOTAS_DO_CURADOR}]({ARQUIVO_NOTAS_DO_CURADOR})",
        "",
    ]
    falhas = [f"- `{e}`: {s.erro}" for e, s in estado.etapas.items() if s.situacao == "falhou"]
    if falhas:
        linhas += ["## Etapas que falharam", "", *falhas, ""]
    linhas += ["## Notas com pendências", ""]
    if pendentes:
        for sit in pendentes:
            linhas += _bloco_da_nota(sit)
    else:
        linhas += ["Nenhuma.", ""]
    linhas += ["## Notas sem pendências (status: verificada)", ""]
    # Nota sem verificação sempre tem a pendência `nao_verificada` (`analisar`): toda nota limpa tem verificação.
    linhas += [_linha_limpa(s.nome, s.verificacao) for s in limpas if s.verificacao is not None] or ["Nenhuma."]
    linhas += ["", "## Integridade", ""]
    if analise.problemas:
        linhas += [f"- {linha_de_problema(p)}" for p in analise.problemas]
    else:
        linhas.append("Nenhum problema no Vault como ficaria com todas as notas do Lote aprovadas.")
    negadas = [f"- `{e}`: {n}" for e, s in estado.etapas.items() for n in s.permissoes_negadas]
    if negadas:
        linhas += ["", "## Ações negadas aos agentes", "", *negadas]
    linhas += [
        "",
        "## Próximos passos",
        "",
        "Revise as notas no Obsidian (as com pendências primeiro), edite o que quiser direto no staging e aprove:",
        "",
        f"    mercado vault aprovar {estado.lote} [--rejeitar nota-a,nota-b]",
        "",
    ]
    return "\n".join(linhas)


def escrever_relatorio(staging: Path, estado: Estado, analise: Analise) -> Path:
    caminho = staging / ARQUIVO_RELATORIO
    caminho.write_text(texto_relatorio(estado, analise, staging), encoding="utf-8")
    return caminho
