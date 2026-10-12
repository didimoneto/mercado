"""Indicador de contaminação do par completo (PRD RF-19, "Contaminação do LLM"; techspec "Integridade da
Avaliação"): a mesma Versão, no mesmo Split, com as mesmas Datas de decisão, nomeada e anonimizada. A diferença mede
quanto do desempenho pode vir de o modelo reconhecer as companhias e a época (o "lembrar a história").

`medir(nomeada, anonimizada)` lê as duas Rodadas concluídas (`rodada.yaml`, `estado.json` e o `metricas.json` do motor
em `backtest/`) e devolve a `Contaminacao`: a Métrica-alvo (Sharpe sobre o CDI) e a taxa de acerto das Teses (o hit
rate dos trades fechados: cada trade é uma Tese, um trade a zero não é acerto) de cada uma e os Δ = nomeada −
anonimizada (positivo: a nomeada foi melhor, o que é compatível com contaminação; o Paper trading continua sendo a
medida honesta). Recusa (`ParIncompativel`) pares que não são comparáveis: Rodadas não concluídas, Versão, Split,
tipo ou Datas de decisão diferentes, as duas no mesmo modo.

`gravar_contaminacao(pasta, c)` grava `contaminacao.json` e `contaminacao.md` (com o aviso de simulação) na pasta
de **uma** Rodada (quem grava tem a trava dela); `ler_contaminacao(pasta)` lê o gravado (nulo se não há).
`registrar_ao_concluir(pasta, config, runs)` é o que o orquestrador chama na transição para `concluida` (dentro da
trava desta Rodada): mede e grava só na própria pasta, se a Rodada tem par e o par também concluiu (a pasta do par só
é lida); um par sumido, ilegível (inclusive sem `backtest/metricas.json` legível) ou incomparável fica numa linha do
`rodada.log`, sem indicador. Num par que roda em sequência, só a Rodada que conclui por último tem o arquivo; a outra
chega a ele pelo `par` do `rodada.yaml`. Nada do relógio: o mesmo par dá os mesmos bytes.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from mercado.arquivos import gravar_atomico
from mercado.backtest.metricas import Metricas
from mercado.backtest.relatorio.pagina import AVISO as AVISO_SIMULACAO
from mercado.rodada.modelos import (
    PASTA_BACKTEST,
    ConfigRodada,
    EstadoRodada,
    RodadaDivergente,
    RodadaInexistente,
    anotar_log,
    diretorio_da_rodada,
    ler_config,
    ler_estado,
)

ARQUIVO_CONTAMINACAO = "contaminacao.json"
ARQUIVO_CONTAMINACAO_MD = "contaminacao.md"
ARQUIVO_METRICAS = "metricas.json"


class ParIncompativel(ValueError):
    """As duas Rodadas não formam um par comparável (ver o módulo)."""


class LadoDoPar(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    rodada: str
    metrica_alvo: float | None
    """Sharpe sobre o CDI (nulo sem desvio do excesso)."""
    violacao_drawdown: bool | None
    taxa_acerto: float | None
    """Hit rate dos trades fechados (nulo sem trade fechado)."""
    trades_fechados: int


class Contaminacao(BaseModel):
    """O `contaminacao.json` de um par completo."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    versao: str
    split: str
    datas_de_decisao: int
    datas_sha256: str
    nomeada: LadoDoPar
    anonimizada: LadoDoPar
    delta_metrica_alvo: float | None
    """Métrica-alvo da nomeada − a da anonimizada (nulo se alguma é nula)."""
    delta_taxa_acerto: float | None

    def resumo(self) -> str:
        return f"Δ Métrica-alvo {_num(self.delta_metrica_alvo)}, Δ taxa de acerto {_pp(self.delta_taxa_acerto)}"


def _num(valor: float | None) -> str:
    return "n/d" if valor is None else f"{valor:+.2f}"


def _pct(valor: float | None) -> str:
    return "n/d" if valor is None else f"{valor * 100:.1f}%"


def _pp(valor: float | None) -> str:
    return "n/d" if valor is None else f"{valor * 100:+.1f} p.p."


def _delta(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else a - b


def _lado(pasta: Path, estado: EstadoRodada) -> LadoDoPar:
    arquivo = pasta / (estado.backtest or PASTA_BACKTEST) / ARQUIVO_METRICAS
    try:
        metricas = Metricas.model_validate_json(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as erro:
        raise ParIncompativel(f"a Rodada {pasta.name} não tem um {ARQUIVO_METRICAS} legível ({erro})") from erro
    return LadoDoPar(
        rodada=pasta.name,
        metrica_alvo=metricas.metrica_alvo.valor,
        violacao_drawdown=metricas.metrica_alvo.violacao_drawdown,
        taxa_acerto=metricas.trades.hit_rate,
        trades_fechados=metricas.trades.fechados,
    )


def _conferir(nomeada: ConfigRodada, anonimizada: ConfigRodada) -> None:
    if nomeada.anonimizado or not anonimizada.anonimizado:
        raise ParIncompativel(f"{nomeada.id} precisa ser a nomeada e {anonimizada.id} a anonimizada")
    campos = ("versao", "split", "tipo", "datas_de_decisao", "pregoes_sha256", "carga_id")
    diferentes = [c for c in campos if getattr(nomeada, c) != getattr(anonimizada, c)]
    if diferentes:
        raise ParIncompativel(f"{nomeada.id} e {anonimizada.id} diferem em {', '.join(diferentes)}")


def medir(nomeada: Path, anonimizada: Path) -> Contaminacao:
    """O indicador de contaminação do par (ver o módulo)."""
    config_n, config_a = ler_config(nomeada), ler_config(anonimizada)
    _conferir(config_n, config_a)
    estados = {p: ler_estado(p) for p in (nomeada, anonimizada)}
    for pasta, estado in estados.items():
        if estado.status != "concluida":
            raise ParIncompativel(f"a Rodada {pasta.name} não está concluída ({estado.status})")
    n, a = _lado(nomeada, estados[nomeada]), _lado(anonimizada, estados[anonimizada])
    return Contaminacao(
        versao=config_n.versao,
        split=config_n.split,
        datas_de_decisao=config_n.datas_de_decisao.quantidade,
        datas_sha256=config_n.datas_de_decisao.sha256,
        nomeada=n,
        anonimizada=a,
        delta_metrica_alvo=_delta(n.metrica_alvo, a.metrica_alvo),
        delta_taxa_acerto=_delta(n.taxa_acerto, a.taxa_acerto),
    )


def contaminacao_md(c: Contaminacao) -> str:
    """O `contaminacao.md` do par (legível no Obsidian)."""
    linhas = [
        f"# Contaminação: {c.nomeada.rodada} × {c.anonimizada.rodada}",
        "",
        AVISO_SIMULACAO,
        "",
        f"Versão {c.versao}, Split {c.split}, {c.datas_de_decisao} Datas de decisão (as mesmas nas duas Rodadas; "
        f"sha256 {c.datas_sha256[:12]}…).",
        "",
        "| | Nomeada | Anonimizada | Δ (nomeada − anonimizada) |",
        "|---|---|---|---|",
        f"| Métrica-alvo (Sharpe sobre o CDI) | {_num(c.nomeada.metrica_alvo)} | {_num(c.anonimizada.metrica_alvo)} "
        f"| {_num(c.delta_metrica_alvo)} |",
        f"| Taxa de acerto das Teses | {_pct(c.nomeada.taxa_acerto)} | {_pct(c.anonimizada.taxa_acerto)} "
        f"| {_pp(c.delta_taxa_acerto)} |",
        f"| Trades fechados | {c.nomeada.trades_fechados} | {c.anonimizada.trades_fechados} | |",
        "",
        "Δ positivo: a Rodada nomeada foi melhor, compatível com o modelo reconhecer companhias e época. Resultados de "
        "2012–2025 só comparam Versões entre si (ADR 0002); a medida absoluta é o Paper trading. No anonimizado, os "
        "níveis macro (juros, inflação, câmbio, Focus, curva) continuam visíveis (vazamento de época aceito, RF-06), "
        "e o texto das notas da cópia do Vault (sem Casos) pode citar datas e anos (leis, exemplos, fontes): a "
        "vigência das Regras e as datas de consulta das fontes saem, mas o resto da prosa não é conferido por datas.",
        "",
    ]
    return "\n".join(linhas)


def gravar_contaminacao(pasta: Path, c: Contaminacao) -> Contaminacao:
    """Grava `contaminacao.json` e `contaminacao.md` em `pasta` (uma das duas Rodadas do par, com a trava dela)."""
    gravar_atomico(pasta / ARQUIVO_CONTAMINACAO, c.model_dump_json(indent=2) + "\n")
    gravar_atomico(pasta / ARQUIVO_CONTAMINACAO_MD, contaminacao_md(c))
    return c


def ler_contaminacao(pasta: Path) -> Contaminacao | None:
    """O `contaminacao.json` gravado em `pasta` (nulo se não há)."""
    arquivo = pasta / ARQUIVO_CONTAMINACAO
    if not arquivo.is_file():
        return None
    return Contaminacao.model_validate_json(arquivo.read_text(encoding="utf-8"))


def registrar_ao_concluir(pasta: Path, config: ConfigRodada, runs: Path) -> Contaminacao | None:
    """Na transição de `pasta` para `concluida` (dentro da trava dela): o indicador do par, gravado só em `pasta`,
    quando a Rodada tem par e o par também concluiu (ver o módulo). Nulo sem par, com o par ainda não concluído ou
    com um par que não pôde ser medido (uma linha no `rodada.log`; a Rodada continua concluída)."""
    if config.par is None:
        return None
    try:
        par = diretorio_da_rodada(runs, config.par)
        if ler_estado(par).status != "concluida":
            return None
        nomeada, anonimizada = (par, pasta) if config.anonimizado else (pasta, par)
        contaminacao = gravar_contaminacao(pasta, medir(nomeada, anonimizada))
    except (RodadaInexistente, RodadaDivergente, ParIncompativel) as erro:
        anotar_log(pasta, f"contaminação não medida: o par {config.par} não pôde ser lido como par concluído ({erro})")
        return None
    anotar_log(pasta, f"contaminação do par {nomeada.name} × {anonimizada.name}: {contaminacao.resumo()}")
    return contaminacao
