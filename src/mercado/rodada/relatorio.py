"""Relatório da Rodada do analista (`runs/<id>/relatorio.md`; techspec "Monitoramento e Observabilidade").

`gerar_relatorio(pasta, ...)` escreve o `relatorio.md` a partir do que está em disco, sem chamar o LLM e sem relógio (o
mesmo disco dá os mesmos bytes):

- **Métrica-alvo** (Sharpe sobre o CDI, drawdown máximo e o limite, ADR 0003) e as **métricas do motor** do
  `backtest/metricas.json` (só numa Rodada concluída: as outras não têm artefatos do motor);
- **comparação com as Estratégias de referência** no mesmo Split, com as mesmas Regras de cada uma
  (`rodada.referencias`: CDI, buy & hold de BOVA11, momentum, venda coberta e a aleatória, que entra pela média das
  sementes; resumo em `referencias.json` na pasta da Rodada);
- **taxa de validade** (lida por `rodada.decisoes`, como os erros e os códigos): Decisões válidas na 1ª tentativa,
  na 2ª, "sem novas posições", pausas e violações (meta do PRD: ≥ 98% válidas na 1ª ou na 2ª), e as falhas das
  tentativas por categoria;
- **uso e tempo** (`estado.json` e os `uso.json`: chamadas, duração, custo, tokens, modelos que responderam, tempo
  médio e máximo por Decisão);
- **métricas por convicção** (trades do motor agrupados pela convicção da Ordem de abertura);
- **erros de validação mais frequentes** (os `erros_validacao` das tentativas, agrupados pelo local com os índices
  trocados por `[*]`: `novas[*].ativo`);
- **contaminação**, se a Rodada é de um par completo (o `contaminacao.json` desta pasta ou o do par: num par em
  sequência ele fica só na Rodada que conclui por último);
- avisos: Decisões tomadas por códigos diferentes (commit/mudanças locais, `ResumoDecisao.codigo`) e uma Rodada
  inválida (vazamento ou violação invalidam os resultados; `divergencia` é retomada que não reproduziu o gravado, não
  contaminação).

Fora do Treino (Validação e Teste, ADR 0002), o relatório não mostra nada de uma Decisão individual: os erros de
validação vão sem a mensagem de exemplo (que cita ativo e data) e a seção de código, sem as Datas.

A exportação das Decisões ao revisor fica em `rodada.decisoes.exportar_ao_revisor`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
from pydantic import ValidationError

from mercado.arquivos import gravar_atomico
from mercado.backtest.metricas import Metricas
from mercado.backtest.relatorio.pagina import AVISO as AVISO_SIMULACAO
from mercado.config import Config
from mercado.rodada.contaminacao import ARQUIVO_METRICAS, Contaminacao, ler_contaminacao
from mercado.rodada.decisoes import (
    ErroFrequente,
    Validade,
    codigos_das_decisoes,
    decisoes_gravadas,
    falhas_e_erros,
    validade,
)
from mercado.rodada.modelos import (
    PASTA_BACKTEST,
    ConfigRodada,
    EstadoRodada,
    ModeloRodada,
    RodadaDivergente,
    RodadaInexistente,
    diretorio_da_rodada,
    ler_config,
    ler_estado,
)
from mercado.rodada.referencias import Referencias, media, referencias_da_rodada, semeada
from mercado.snapshot import formato as f

ARQUIVO_RELATORIO = "relatorio.md"
META_VALIDADE = 0.98
"""PRD "Objetivos": ≥ 98% das Decisões válidas na 1ª ou na 2ª tentativa."""


class LinhaConviccao(ModeloRodada):
    conviccao: int | None
    trades: int
    fechados: int
    hit_rate: float | None
    retorno_medio: float | None
    """Retorno médio dos trades fechados."""
    pnl_liquido: Decimal
    """P&L líquido somado (fechados e abertos no fim)."""


def por_conviccao(trades: pl.DataFrame) -> list[LinhaConviccao]:
    """Os trades do motor agrupados pela convicção da Ordem de abertura (sem convicção por último)."""
    linhas: list[LinhaConviccao] = []
    valores = sorted({c for c in trades["conviccao"].to_list() if c is not None})
    grupos: list[int | None] = [*valores, *([None] if trades["conviccao"].null_count() else [])]
    for c in grupos:
        grupo = trades.filter(pl.col("conviccao").is_null() if c is None else pl.col("conviccao") == c)
        fechados = grupo.filter(~pl.col("aberto"))
        ganhos = fechados.filter(pl.col("pnl_liquido") > 0).height
        retornos = [r for r in fechados["retorno"].to_list() if r is not None]
        linhas.append(
            LinhaConviccao(
                conviccao=c,
                trades=grupo.height,
                fechados=fechados.height,
                hit_rate=None if fechados.height == 0 else ganhos / fechados.height,
                retorno_medio=None if not retornos else sum(retornos) / len(retornos),
                pnl_liquido=sum((Decimal(v) for v in grupo["pnl_liquido"].to_list()), Decimal(0)),
            )
        )
    return linhas


@dataclass(frozen=True)
class DadosRelatorio:
    """Tudo o que o `relatorio.md` mostra, lido do disco."""

    config: ConfigRodada
    estado: EstadoRodada
    metricas: Metricas | None
    conviccao: list[LinhaConviccao]
    validade: Validade
    falhas: dict[str, int]
    erros: list[ErroFrequente]
    codigos: dict[str, list[date]]
    duracao_max_s: float | None
    referencias: Referencias | None
    contaminacao: Contaminacao | None
    situacao_par: str | None
    """Por que não há contaminação num par (par não concluído, sumido, ilegível); None sem par ou com ela."""


def _metricas(pasta: Path, estado: EstadoRodada) -> tuple[Metricas | None, pl.DataFrame | None]:
    if estado.status != "concluida":
        return None, None
    backtest = pasta / (estado.backtest or PASTA_BACKTEST)
    metricas = Metricas.model_validate_json((backtest / ARQUIVO_METRICAS).read_text(encoding="utf-8"))
    return metricas, pl.read_parquet(backtest / "trades.parquet")


def _contaminacao(pasta: Path, config: ConfigRodada, runs: Path) -> tuple[Contaminacao | None, str | None]:
    if config.par is None:
        return None, None
    propria = ler_contaminacao(pasta)
    if propria is not None:
        return propria, None
    try:
        par = diretorio_da_rodada(runs, config.par)
        do_par = ler_contaminacao(par)
        if do_par is not None:
            return do_par, None
        estado_par = ler_estado(par)
    except (RodadaInexistente, RodadaDivergente, ValidationError) as erro:
        return None, f"o par {config.par} não pôde ser lido ({erro})"
    if estado_par.status != "concluida":
        return None, f"o par {config.par} ainda não concluiu ({estado_par.status})"
    return None, (
        f"o par {config.par} concluiu, mas a contaminação não foi medida (ver o `rodada.log` das duas Rodadas); "
        f"regenere com `mercado rodada relatorio {config.id}`"
    )


def montar(
    pasta: Path, config: ConfigRodada, estado: EstadoRodada, *, runs: Path, referencias: Referencias | None
) -> DadosRelatorio:
    """Lê o que o relatório mostra, a partir do `rodada.yaml` e do `estado.json` já lidos por quem chama (uma leitura
    só: o relatório não mistura dois estados). `RegistroInvalido` se algum registro de Decisão está fora do formato."""
    metricas, trades = _metricas(pasta, estado)
    decisoes = decisoes_gravadas(pasta)
    falhas, erros = falhas_e_erros(decisoes)
    duracoes = [x.registro.uso.total.duracao_s for x in decisoes if x.registro is not None and x.registro.concluida]
    contaminacao, situacao = _contaminacao(pasta, config, runs)
    return DadosRelatorio(
        config=config,
        estado=estado,
        metricas=metricas,
        conviccao=[] if trades is None else por_conviccao(trades),
        validade=validade(decisoes, config.datas_de_decisao.quantidade),
        falhas=falhas,
        erros=erros,
        codigos=codigos_das_decisoes(decisoes),
        duracao_max_s=max(duracoes) if duracoes else None,
        referencias=referencias,
        contaminacao=contaminacao,
        situacao_par=situacao,
    )


def _sharpe(valor: float | None) -> str:
    return f.num(valor, 2)


def _secao_identificacao(r: DadosRelatorio) -> list[str]:
    c, e = r.config, r.estado
    modo = f"anonimizado (semente {c.semente})" if c.anonimizado else "nomeado"
    situacao = e.status if e.causa is None else f"{e.status} ({e.causa})"
    linhas = [
        f.tabela(
            ["Campo", "Valor"],
            [
                ["Versão", f"{c.versao} ({c.modelo}/{c.esforco or 'padrão'})"],
                ["Split", f"{c.split}: {f.data(c.inicio)} a {f.data(c.fim)} ({c.pregoes} pregões)"],
                ["Tipo e modo", f"{c.tipo}, {modo}"],
                ["Datas de decisão", f"{c.datas_de_decisao.quantidade} (sha256 {c.datas_de_decisao.sha256[:12]}…)"],
                ["Base", c.carga_id or "n/d"],
                ["Situação", f.texto(situacao + (f": {e.motivo}" if e.motivo else ""))],
                ["Par completo", c.par or "—"],
            ],
        ),
        "",
    ]
    if e.status == "invalida":
        if e.causa in ("vazamento", "violacao"):
            linhas += [
                f"**Rodada inválida por {e.causa}** (RF-26): nenhum resultado desta Rodada vale para comparar Versões.",
                "",
            ]
        elif e.causa == "divergencia":
            linhas += [
                "**Rodada inválida por divergência da retomada**: a Rodada refeita não reproduziu o gravado (motor, "
                "Conta ou Decisões mudaram). Não é contaminação nem vazamento; refaça a Rodada.",
                "",
            ]
    return linhas


def _secao_metricas(r: DadosRelatorio) -> list[str]:
    m = r.metricas
    if m is None:
        return [
            "## Métrica-alvo e métricas do motor",
            "",
            f"Rodada {r.estado.status}: as métricas do motor só existem na Rodada concluída.",
            "",
        ]
    a, cart, b, t, ci, o = m.metrica_alvo, m.carteira, m.benchmarks, m.trades, m.custos_ir, m.ordens
    violacao = "**viola o limite**" if a.violacao_drawdown else "dentro do limite"
    linhas = [
        "## Métrica-alvo",
        "",
        f"Sharpe sobre o CDI: **{_sharpe(a.valor)}**; drawdown máximo {f.pct(a.drawdown_maximo)} "
        f"(limite {f.pct(a.limite_drawdown, 0)}: {violacao}).",
        "",
    ]
    if m.suspeita:
        linhas += [f"**Rodada suspeita**: {m.suspeita}", ""]
    linhas += [
        "## Métricas do motor",
        "",
        f.tabela(
            ["Métrica", "Valor"],
            [
                ["Retorno total", f.pct(cart.retorno_total, 2)],
                ["Retorno anualizado", f.pct(cart.retorno_anualizado, 2)],
                ["Volatilidade anualizada", f.pct(cart.volatilidade, 2)],
                ["Sortino", f.num(cart.sortino)],
                ["Duração do drawdown máximo (pregões)", str(cart.drawdown_duracao_pregoes)],
                ["CDI acumulado / excesso", f"{f.pct(b.cdi_acumulado, 2)} / {f.pct_sinal(b.vs_cdi, 2)}"],
                ["IBOV / excesso", f"{f.pct(b.ibov, 2)} / {f.pct_sinal(b.vs_ibov, 2)}"],
                ["Exposição média", f.pct(cart.exposicao_media)],
                ["Turnover anual", f.num(cart.turnover_anual)],
                ["Trades fechados (abertos no fim)", f"{t.fechados} ({t.abertos_no_fim})"],
                ["Hit rate / payoff", f"{f.pct(t.hit_rate)} / {f.num(t.payoff)}"],
                ["Alvo antes do stop", f.pct(t.alvo_antes_do_stop)],
                ["Custos / IR pago", f"{f.reais(ci.custos)} / {f.reais(ci.ir_pago)}"],
                ["Retorno total líquido de IR", f.pct(ci.retorno_total_liquido_ir, 2)],
                [
                    "Ordens recebidas / recusadas / não executadas",
                    f"{o.recebidas} / {o.recusadas} / {o.nao_executadas}",
                ],
            ],
        ),
        "",
    ]
    return linhas


def _secao_referencias(r: DadosRelatorio) -> list[str]:
    linhas = ["## Comparação com as Estratégias de referência (mesmo Split)", ""]
    if r.metricas is None:
        return [*linhas, "Só na Rodada concluída.", ""]
    refs = r.referencias
    if refs is None:
        return [*linhas, "Referências não medidas (regenere com `mercado rodada relatorio`).", ""]
    alvo = r.metricas.metrica_alvo.valor

    def delta(valor: float | None) -> str:
        return "n/d" if alvo is None or valor is None else f"{alvo - valor:+.2f}"

    m = r.metricas
    tabela = [
        [
            f"**analista {r.config.versao}**",
            _sharpe(alvo),
            "",
            f.pct(m.metrica_alvo.drawdown_maximo),
            "sim" if m.metrica_alvo.violacao_drawdown else "não",
            f.pct(m.carteira.retorno_total, 2),
            f.pct(m.trades.hit_rate),
            str(m.trades.fechados),
            r.config.id,
        ]
    ]
    alvos = refs.metrica_alvo_por_estrategia()
    for nome, lados in refs.por_estrategia().items():
        if semeada(lados):
            valores = [x.metrica_alvo for x in lados if x.metrica_alvo is not None]
            faixa = f" ({f.num(min(valores), 2)} a {f.num(max(valores), 2)})" if valores else ""
            tabela.append(
                [
                    refs.rotulo(nome),
                    _sharpe(alvos[nome]) + faixa,
                    delta(alvos[nome]),
                    f.pct(media([x.drawdown_maximo for x in lados])),
                    f"{sum(x.violacao_drawdown for x in lados)}/{len(lados)}",
                    f.pct(media([x.retorno_total for x in lados]), 2),
                    f.pct(media([x.hit_rate for x in lados])),
                    f.num(media([float(x.trades_fechados) for x in lados]), 1),
                    f"{len(lados)} Rodadas",
                ]
            )
            continue
        [x] = lados
        tabela.append(
            [
                refs.rotulo(nome),
                _sharpe(x.metrica_alvo),
                delta(x.metrica_alvo),
                f.pct(x.drawdown_maximo),
                "sim" if x.violacao_drawdown else "não",
                f.pct(x.retorno_total, 2),
                f.pct(x.hit_rate),
                str(x.trades_fechados),
                x.rodada,
            ]
        )
    linhas += [
        f.tabela(
            [
                "Estratégia",
                "Métrica-alvo",
                "Analista − referência",
                "Drawdown máx.",
                "Viola o limite",
                "Retorno total",
                "Hit rate",
                "Trades fechados",
                "Rodada",
            ],
            tabela,
        ),
        "",
        "Cada referência roda com as Regras de risco que ela declara (`config/estrategias.yaml`); o analista, com as "
        "da Versão. As Rodadas de referência estão em `runs/backtest/`.",
        "",
    ]
    linhas += [f"- {nome}: não entrou na comparação ({motivo})" for nome, motivo in sorted(refs.erros.items())]
    return [*linhas, ""] if refs.erros else linhas


def _secao_validade(r: DadosRelatorio) -> list[str]:
    v = r.validade
    taxa = v.taxa
    meta = "n/d" if taxa is None else ("atinge" if taxa >= META_VALIDADE else "**abaixo da**")
    linhas = [
        "## Validade das Decisões",
        "",
        f.tabela(
            ["Desfecho", "Decisões"],
            [
                ["Datas de decisão", str(v.total)],
                ["Feitas", str(v.feitas)],
                ["Válidas na 1ª tentativa", str(v.valida_1a)],
                ["Válidas na 2ª tentativa", str(v.valida_2a)],
                ["Sem novas posições (inválidas 2×, timeout)", str(v.sem_novas_posicoes)],
                ["Pausas (limite de uso)", str(r.estado.decisoes.pausas)],
                ["Violações da guarda", str(v.violacoes)],
            ],
        ),
        "",
        f"Taxa de validade (válidas na 1ª ou na 2ª / feitas): **{f.pct(taxa)}** ({meta} meta de "
        f"{f.pct(META_VALIDADE, 0)} do PRD).",
        "",
    ]
    if r.falhas:
        falhas = ", ".join(f"{k} {n}" for k, n in r.falhas.items())
        linhas += [f"Tentativas com falha, por categoria: {falhas}.", ""]
    return linhas


def _secao_uso(r: DadosRelatorio) -> list[str]:
    e, u = r.estado, r.estado.uso
    tokens = ", ".join(f"{k} {v}" for k, v in u.tokens.items()) or "n/d"
    custo_medio = None if e.decisoes.feitas == 0 else u.custo_usd / e.decisoes.feitas
    return [
        "## Uso e tempo",
        "",
        f.tabela(
            ["Item", "Valor"],
            [
                ["Chamadas ao analista (tentativas)", str(u.tentativas)],
                ["Duração somada", f"{f.num(u.duracao_s / 60, 1)} min"],
                ["Tempo médio por Decisão feita", f"{f.num(e.tempo_medio_s, 1)} s"],
                ["Decisão mais longa", f"{f.num(r.duracao_max_s, 1)} s"],
                ["Custo (US$, pelo JSON do Claude Code)", f"{u.custo_usd:.4f}"],
                ["Custo médio por Decisão feita (US$)", "n/d" if custo_medio is None else f"{custo_medio:.4f}"],
                ["Tokens", tokens],
                ["Modelos que responderam", ", ".join(u.modelos) or "n/d"],
            ],
        ),
        "",
    ]


def _secao_conviccao(r: DadosRelatorio) -> list[str]:
    linhas = ["## Métricas por convicção", ""]
    if r.metricas is None:
        return [*linhas, "Só na Rodada concluída.", ""]
    if not r.conviccao:
        return [*linhas, "Nenhum trade.", ""]
    tabela = [
        [
            "sem convicção" if x.conviccao is None else str(x.conviccao),
            str(x.trades),
            str(x.fechados),
            f.pct(x.hit_rate),
            f.pct(x.retorno_medio, 2),
            f.reais(x.pnl_liquido),
        ]
        for x in r.conviccao
    ]
    return [
        *linhas,
        f.tabela(["Convicção", "Trades", "Fechados", "Hit rate", "Retorno médio", "P&L líquido"], tabela),
        "",
    ]


def _individuais(r: DadosRelatorio) -> bool:
    """Se o relatório mostra o que é de uma Decisão individual (exemplos de erro, Datas): só no Treino (ver o
    módulo)."""
    return r.config.split == "treino"


def _secao_erros(r: DadosRelatorio) -> list[str]:
    linhas = ["## Erros de validação mais frequentes", ""]
    if not r.erros:
        return [*linhas, "Nenhum.", ""]
    if not _individuais(r):
        tabela = [[f"`{x.local}`", str(x.ocorrencias), str(x.decisoes)] for x in r.erros]
        nota = f"Sem as mensagens de exemplo (Split {r.config.split}: nada de uma Decisão individual, ADR 0002)."
        return [*linhas, f.tabela(["Local", "Ocorrências", "Decisões"], tabela), "", nota, ""]
    tabela = [[f"`{x.local}`", str(x.ocorrencias), str(x.decisoes), f.texto(x.exemplo, 160)] for x in r.erros]
    return [*linhas, f.tabela(["Local", "Ocorrências", "Decisões", "Exemplo"], tabela), ""]


def _secao_contaminacao(r: DadosRelatorio) -> list[str]:
    if r.config.par is None:
        return []
    linhas = ["## Contaminação (par completo)", ""]
    c = r.contaminacao
    if c is None:
        return [*linhas, f"Ainda não medida: {r.situacao_par}.", ""]
    return [
        *linhas,
        f"{c.nomeada.rodada} (nomeada) × {c.anonimizada.rodada} (anonimizada): {c.resumo()} (nomeada − "
        "anonimizada; positivo é compatível com o modelo reconhecer companhias e época). Detalhes em "
        "`contaminacao.md` da Rodada que concluiu por último.",
        "",
    ]


def _secao_codigo(r: DadosRelatorio) -> list[str]:
    if len(r.codigos) <= 1:
        return []
    linhas = [
        "## Código",
        "",
        "**Decisões tomadas por códigos diferentes** (a Rodada foi retomada depois de mudar o código): confira se a "
        "mudança afeta o Snapshot, a validação ou a conversão em Ordens.",
        "",
    ]
    for rotulo, datas in r.codigos.items():
        periodo = f" ({f.data(datas[0])} a {f.data(datas[-1])})" if _individuais(r) else ""
        linhas.append(f"- {rotulo}: {len(datas)} Decisões{periodo}")
    return [*linhas, ""]


def relatorio_md(r: DadosRelatorio) -> str:
    """O `relatorio.md` (legível no Obsidian; determinístico)."""
    linhas = [f"# Relatório da Rodada {r.config.id}", "", AVISO_SIMULACAO, ""]
    for secao in (
        _secao_identificacao,
        _secao_metricas,
        _secao_referencias,
        _secao_validade,
        _secao_uso,
        _secao_conviccao,
        _secao_erros,
        _secao_contaminacao,
        _secao_codigo,
    ):
        linhas += secao(r)
    return f.documento(linhas)


def gerar_relatorio(
    pasta: Path,
    *,
    runs: Path,
    runs_backtest: Path,
    cfg_dados: Config,
    sementes: int | None = None,
    refazer_referencias: bool = False,
) -> Path:
    """Escreve `pasta/relatorio.md` (ver o módulo; as referências só numa Rodada concluída; `sementes` da aleatória,
    padrão `referencias.sementes_aleatoria()`) e devolve o caminho.
    `RegistroInvalido` se algum registro de Decisão está fora do formato; `RodadaInexistente`/`RodadaDivergente` se a
    pasta não é uma Rodada legível."""
    config, estado = ler_config(pasta), ler_estado(pasta)
    referencias = None
    if estado.status == "concluida":
        referencias = referencias_da_rodada(
            pasta,
            config,
            runs=runs,
            runs_backtest=runs_backtest,
            cfg_dados=cfg_dados,
            sementes=sementes,
            refazer=refazer_referencias,
        )
    texto = relatorio_md(montar(pasta, config, estado, runs=runs, referencias=referencias))
    return gravar_atomico(pasta / ARQUIVO_RELATORIO, texto)
