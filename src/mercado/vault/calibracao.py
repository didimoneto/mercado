"""Calibração do juiz da avaliação do Vault (`mercado vault calibrar`): lê as marcas do usuário na amostra cega
(`avaliacao/amostra-<rótulo>.md`, gerada por `relatorio_avaliacao.texto_amostra`), compara com o veredito do juiz
gravado no resultado e grava `resultados/<rótulo>-calibracao.json`. Abaixo de `CONCORDANCIA_MINIMA`, revisar o
prompt do juiz (techspec, "Riscos Conhecidos").

A amostra é lida como nota (`nota.ler_nota`: BOM e CRLF de editores são tolerados). Em cada seção `## <id>`, as
caixas `- [x] correta|incorreta`: as duas marcadas = inválida; nenhuma (ou seção apagada) = pendente; id fora da
amostra ou seção repetida → `AmostraInvalida`.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import ValidationError

from mercado.vault.nota import ler_nota
from mercado.vault.relatorio_avaliacao import pct
from mercado.vault.resultado_avaliacao import ItemJulgado, ResultadoAvaliacao
from mercado.vault.schema import ModeloFechado

CONCORDANCIA_MINIMA = 0.9
"""Concordância usuário × juiz abaixo disso → revisar o prompt do juiz (techspec, "Riscos Conhecidos")."""

_SECAO = re.compile(r"^## (\S+)[ \t]*$", re.M)
_MARCA = re.compile(r"^- \[([ xX])\] (correta|incorreta)[ \t]*$", re.M)


class AmostraInvalida(ValueError):
    """Amostra ausente, sem frontmatter, com resultado inexistente, com pergunta que não é da amostra ou com seção
    repetida."""


class Calibracao(ModeloFechado):
    rotulo: str
    amostra: str
    resultado: str
    marcadas: int
    pendentes: tuple[str, ...]
    """Perguntas da amostra sem marca (ou cuja seção foi apagada do arquivo)."""
    invalidas: tuple[str, ...]
    """Perguntas com as duas opções marcadas (não contam)."""
    ambos_correta: int
    ambos_incorreta: int
    so_juiz_correta: int
    """O juiz deu correta e o usuário, incorreta (juiz complacente)."""
    so_usuario_correta: int
    divergencias: tuple[str, ...]
    concordancia: float | None

    @property
    def abaixo_da_meta(self) -> bool:
        return self.concordancia is not None and self.concordancia < CONCORDANCIA_MINIMA


def _ler_resultado(amostra: Path) -> tuple[ResultadoAvaliacao, Path, str]:
    """(resultado, caminho dele, corpo da amostra) a partir do frontmatter `resultado:` da amostra."""
    if not amostra.is_file():
        raise AmostraInvalida(f"{amostra}: amostra não encontrada")
    nota = ler_nota(amostra)
    if nota.erro is not None:
        raise AmostraInvalida(f"{amostra}: {nota.erro}")
    relativo = nota.meta.get("resultado")
    if not isinstance(relativo, str):
        raise AmostraInvalida(f"{amostra}: sem frontmatter com `resultado` (o arquivo foi gerado por `avaliar`?)")
    caminho = amostra.parent / relativo
    if not caminho.is_file():
        raise AmostraInvalida(f"{amostra}: resultado {relativo} não encontrado")
    try:
        resultado = ResultadoAvaliacao.model_validate_json(caminho.read_text(encoding="utf-8"))
    except ValidationError as erro:
        raise AmostraInvalida(f"{caminho}: resultado fora do formato\n{erro}") from erro
    return resultado, caminho, nota.corpo


def calibrar(amostra: Path) -> tuple[Calibracao, Path]:
    """Lê as marcas do usuário na amostra, compara com o juiz e grava `resultados/<rótulo>-calibracao.json`."""
    resultado, caminho_resultado, corpo = _ler_resultado(amostra)
    # Veredito do juiz em cada pergunta da amostra (a amostra só tem itens julgados pelo juiz).
    juiz = {
        i.id: i.julgamento.correta for i in resultado.itens if isinstance(i, ItemJulgado) and i.id in resultado.amostra
    }
    secoes = list(_SECAO.finditer(corpo))
    marcas: dict[str, bool] = {}
    invalidas: list[str] = []
    vistos: set[str] = set()
    for k, secao in enumerate(secoes):
        id_ = secao.group(1)
        if id_ not in juiz:
            raise AmostraInvalida(f"{amostra}: `{id_}` não está na amostra de {caminho_resultado.name}")
        if id_ in vistos:
            raise AmostraInvalida(f"{amostra}: seção `{id_}` repetida")
        vistos.add(id_)
        fim = secoes[k + 1].start() if k + 1 < len(secoes) else len(corpo)
        marcadas = {opcao for caixa, opcao in _MARCA.findall(corpo[secao.end() : fim]) if caixa in "xX"}
        if len(marcadas) > 1:
            invalidas.append(id_)
        elif marcadas:
            marcas[id_] = marcadas == {"correta"}
    pendentes = tuple(i for i in resultado.amostra if i not in marcas and i not in invalidas)
    pares = [(id_, usuario, juiz[id_]) for id_, usuario in marcas.items()]
    calibracao = Calibracao(
        rotulo=resultado.rotulo,
        amostra=str(amostra),
        resultado=str(caminho_resultado),
        marcadas=len(pares),
        pendentes=pendentes,
        invalidas=tuple(invalidas),
        ambos_correta=sum(u and j for _, u, j in pares),
        ambos_incorreta=sum(not u and not j for _, u, j in pares),
        so_juiz_correta=sum(j and not u for _, u, j in pares),
        so_usuario_correta=sum(u and not j for _, u, j in pares),
        divergencias=tuple(id_ for id_, u, j in pares if u != j),
        concordancia=sum(u == j for _, u, j in pares) / len(pares) if pares else None,
    )
    destino = caminho_resultado.with_name(f"{resultado.rotulo}-calibracao.json")
    destino.write_text(calibracao.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return calibracao, destino


def texto_calibracao(c: Calibracao) -> str:
    """Resumo da calibração para o terminal."""
    linhas = [
        f"calibração {c.rotulo}: {c.marcadas} marcadas, {len(c.pendentes)} sem marca, {len(c.invalidas)} inválidas",
        f"concordância usuário × juiz: {pct(c.concordancia)} (mínimo {CONCORDANCIA_MINIMA:.0%})",
        f"juiz correta / usuário correta: {c.ambos_correta} · juiz incorreta / usuário incorreta: {c.ambos_incorreta}"
        f" · juiz correta / usuário incorreta: {c.so_juiz_correta}"
        f" · juiz incorreta / usuário correta: {c.so_usuario_correta}",
    ]
    if c.divergencias:
        linhas.append("divergências: " + ", ".join(c.divergencias))
    if c.invalidas:
        linhas.append("marcadas as duas opções (não contam): " + ", ".join(c.invalidas))
    if c.abaixo_da_meta:
        linhas.append("aviso: concordância abaixo do mínimo — revisar o prompt do juiz (prompts/vault/juiz.md)")
    return "\n".join(linhas) + "\n"
