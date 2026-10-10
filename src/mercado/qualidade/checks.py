"""Checks de qualidade da base (RF-33/34): cada um devolve `Problema`s (`mercado.problemas`).

Severidade: **crítico** deixa a base não apta (`mercado.qualidade.estado`), **alerta** pede conferência e
**informativo** só descreve. `Problema.onde` = `fonte/tabela` (fontes da tabela unidas por `+`; `-` numa tabela sem
linhas), `contagem` = quantas ocorrências o problema resume e `trecho` = até `qualidade.exemplos` exemplos.

Os checks leem a base só por `BaseEm(D)` (D = último pregão, o que um consumidor vê nele), aberta só com as
tabelas cujo schema confere (`conferir_schemas`, rodado antes): um schema quebrado é crítico só para a tabela
afetada, e as demais continuam checadas. Cada `Check` declara as tabelas de que precisa; se uma delas não está
exposta, ele não roda (o problema da tabela já foi reportado). O manifesto do armazém, os feriados e a conferência
com o Yahoo chegam prontos no `Contexto`.

Dois tipos de check, todos listados na tupla `CHECKS` (a ordem em que rodam): `CheckPorConsulta`, declarativo, para
o problema que é "as linhas desta consulta" (nome, severidade, SQL, ordem e formato do exemplo), e `CheckPorFuncao`
para o que precisa de lógica em Python. Check novo: o primeiro sempre que der.

Severidades calibradas na base real (10/10/2026): preços zerados, opções sem ticker do objeto e falhas de
download recentes existem nos dados oficiais e são alerta; tabela sem linhas é alerta (a carga de cada fonte é da
Tarefa 9.0), exceto `pregoes`, sem a qual não há base.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from itertools import islice
from pathlib import Path
from typing import Any, Protocol

import polars as pl

from mercado.config import QualidadeConfig
from mercado.fontes.cvm_versoes import FONTE as FONTE_CVM_VERSOES
from mercado.pit.base_em import BaseEm, particoes_conferidas
from mercado.problemas import Problema, Severidade
from mercado.qualidade.conferencia_yahoo import ResultadoConferencia
from mercado.qualidade.formato import numero, percentual
from mercado.raw.armazem import LinhaManifesto, ManifestoIndisponivel, brutos_vigentes, falhas_pendentes, por_fonte
from mercado.regras.ajuste import TIPOS_EM_DINHEIRO
from mercado.regras.calendario import Feriados
from mercado.regras.classes import PADRAO_EMISSOR_DO_TICKER, TPMERC_LOTE
from mercado.tabelas.registro import SUFIXO_VERSOES, Registro, Tabela
from mercado.tabelas.schemas import QUALIDADES, SchemaInvalido

CRITICO, ALERTA, INFORMATIVO = Severidade.CRITICO, Severidade.ALERTA, Severidade.INFORMATIVO

SCHEMA_COBERTURA = pl.Schema({"tabela": pl.String(), "fonte": pl.String(), "ano": pl.Int32(), "linhas": pl.Int64()})
SCHEMA_PREGOES_POR_ANO = pl.Schema(
    {"ano": pl.Int32(), "pregoes": pl.Int64(), "primeiro": pl.Date(), "ultimo": pl.Date(), "completo": pl.Boolean()}
)
SCHEMA_QUALIDADE_POR_TABELA = pl.Schema(
    {"tabela": pl.String(), "linhas": pl.Int64(), **{q: pl.Int64() for q in QUALIDADES}}
)
SCHEMA_DOWNLOADS = pl.Schema(
    {
        "fonte": pl.String(),
        "brutos": pl.Int64(),
        "bytes": pl.Int64(),
        "falhas_pendentes": pl.Int64(),
        "ausentes": pl.Int64(),
    }
)

# Um ano é completo quando a base o cobre do início ao fim: o 1º pregão do ano cai até 04/01 (07/01 com folga) e
# o último a partir de 28/12 (27/12 com folga); os anos do meio são sempre completos.
_INICIO_DO_ANO = (1, 7)
_FIM_DO_ANO = (12, 27)
# Tabelas sem as quais não há base: vazias, a base não é apta.
_ESSENCIAIS = frozenset({"pregoes", "precos"})
# Emissor sem negócio nos últimos dias antes do último pregão conta como deslistado.
_DIAS_PARA_DESLISTADO = 30


# --- levantamentos (também vão para o relatório) ------------------------------------------------------------


def relacao_completa(tabela: Tabela) -> str:
    """A relação de `BaseEm` com todas as linhas da tabela (numa versionada, todas as versões liberadas)."""
    return tabela.nome + SUFIXO_VERSOES if tabela.versionamento is not None else tabela.nome


def _id(nome: str) -> str:
    return '"' + nome.replace('"', '""') + '"'


def cobertura(base: BaseEm, registro: Registro) -> pl.DataFrame:
    """Linhas por tabela, fonte e ano (da coluna de partição), no schema `SCHEMA_COBERTURA`."""
    partes = [
        base.sql(
            f"SELECT $tabela AS tabela, fonte, year({_id(t.particao)}) AS ano, count(*) AS linhas "
            f"FROM {_id(relacao_completa(t))} GROUP BY ALL",
            {"tabela": t.nome},
        ).cast(SCHEMA_COBERTURA)
        for t in registro.values()
    ]
    return pl.concat([pl.DataFrame(schema=SCHEMA_COBERTURA), *partes]).sort("tabela", "fonte", "ano")


def pregoes_por_ano(base: BaseEm) -> pl.DataFrame:
    """Pregões por ano e se o ano é completo (coberto do início ao fim), no schema `SCHEMA_PREGOES_POR_ANO`."""
    anos = base.sql(
        "SELECT year(data) AS ano, count(*) AS pregoes, min(data) AS primeiro, max(data) AS ultimo "
        "FROM pregoes GROUP BY 1 ORDER BY 1"
    )
    if anos.is_empty():
        return pl.DataFrame(schema=SCHEMA_PREGOES_POR_ANO)
    primeiro_ano, ultimo_ano = anos["ano"].min(), anos["ano"].max()
    completo = [
        (ano != primeiro_ano or (inicio.month, inicio.day) <= _INICIO_DO_ANO)
        and (ano != ultimo_ano or (fim.month, fim.day) >= _FIM_DO_ANO)
        for ano, inicio, fim in anos.select("ano", "primeiro", "ultimo").iter_rows()
    ]
    return anos.with_columns(completo=pl.Series(completo, dtype=pl.Boolean())).cast(SCHEMA_PREGOES_POR_ANO)


def qualidade_por_tabela(base: BaseEm, registro: Registro) -> pl.DataFrame:
    """Linhas por `qualidade` (original, revisado, aproximado) de cada tabela (`SCHEMA_QUALIDADE_POR_TABELA`)."""
    contagens = ", ".join(f"count(*) FILTER (WHERE qualidade = '{q}') AS {q}" for q in QUALIDADES)
    partes = [
        base.sql(
            f"SELECT $tabela AS tabela, count(*) AS linhas, {contagens} FROM {_id(relacao_completa(t))}",
            {"tabela": t.nome},
        ).cast(SCHEMA_QUALIDADE_POR_TABELA)
        for t in registro.values()
    ]
    return pl.concat([pl.DataFrame(schema=SCHEMA_QUALIDADE_POR_TABELA), *partes])


def downloads_por_fonte(
    manifesto: Sequence[LinhaManifesto], brutos: Sequence[LinhaManifesto], raw_dir: Path
) -> pl.DataFrame:
    """Brutos vigentes, bytes, falhas pendentes e brutos ausentes do disco por fonte; `brutos` são os vigentes do
    `manifesto` (`brutos_vigentes`, calculados uma vez por quem chama)."""
    vigentes = por_fonte(brutos)
    ausentes = por_fonte(brutos_ausentes(brutos, raw_dir))
    falhas = por_fonte(falhas_pendentes(manifesto))
    linhas = [
        {
            "fonte": fonte,
            "brutos": len(vigentes.get(fonte, [])),
            "bytes": sum(b.bytes or 0 for b in vigentes.get(fonte, [])),
            "falhas_pendentes": len(falhas.get(fonte, [])),
            "ausentes": len(ausentes.get(fonte, [])),
        }
        for fonte in sorted({*vigentes, *ausentes, *falhas})
    ]
    return pl.DataFrame(linhas, schema=SCHEMA_DOWNLOADS)


def brutos_ausentes(brutos: Iterable[LinhaManifesto], raw_dir: Path) -> list[LinhaManifesto]:
    """Dos brutos vigentes (`brutos_vigentes`), os que sumiram do disco ou mudaram de tamanho (conferência rápida,
    sem sha256)."""
    ausentes = []
    for bruto in brutos:
        caminho = raw_dir / bruto.caminho
        if not caminho.is_file() or (bruto.bytes is not None and caminho.stat().st_size != bruto.bytes):
            ausentes.append(bruto)
    return ausentes


def conferir_schemas(raiz: Path, registro: Registro) -> tuple[list[Tabela], list[Problema]]:
    """As tabelas cujas partições conferem com o schema canônico e um problema crítico para cada uma que não confere
    (mudança de schema numa fonte não documentada, Parquet ilegível): crítico só para a tabela afetada."""
    validas: list[Tabela] = []
    problemas: list[Problema] = []
    for tabela in registro.values():
        try:
            particoes_conferidas(raiz, tabela)
        except (SchemaInvalido, pl.exceptions.PolarsError, OSError) as erro:
            problemas.append(
                Problema(
                    CRITICO,
                    "schema_da_tabela",
                    f"-/{tabela.nome}",
                    "partição fora do schema canônico ou ilegível; a tabela não foi checada nem pode ser lida",
                    str(erro),
                    1,
                )
            )
        else:
            validas.append(tabela)
    return validas, problemas


# --- contexto e tipos de check ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Contexto:
    base: BaseEm  # BaseEm(último pregão), só com as tabelas de schema válido
    registro: Registro  # as tabelas expostas em `base`
    parametros: QualidadeConfig
    feriados: Feriados
    raw_dir: Path
    ultimo_pregao: date | None
    cobertura: pl.DataFrame  # SCHEMA_COBERTURA
    pregoes_por_ano: pl.DataFrame  # SCHEMA_PREGOES_POR_ANO
    qualidade_por_tabela: pl.DataFrame  # SCHEMA_QUALIDADE_POR_TABELA
    manifesto: Sequence[LinhaManifesto] | ManifestoIndisponivel  # o erro quando o manifesto não pôde ser lido
    conferencia: ResultadoConferencia | None  # None: conferência com o Yahoo não executada

    def onde(self, tabela: str) -> str:
        """`fonte/tabela` com as fontes que gravaram a tabela (`-` se ela não tem linhas)."""
        fontes = sorted(set(self.cobertura.filter(pl.col("tabela") == tabela)["fonte"].to_list()))
        return f"{'+'.join(fontes) or '-'}/{tabela}"

    def exemplos(self, itens: Iterable[str]) -> str | None:
        """Os primeiros `qualidade.exemplos` itens unidos por `; ` (consome só esses do iterável)."""
        lista = list(islice(itens, self.parametros.exemplos))
        return "; ".join(lista) if lista else None


class Check(Protocol):
    """Um check: nome, tabelas de que precisa (expostas em `Contexto.base`; senão não roda) e a execução."""

    @property
    def nome(self) -> str: ...

    @property
    def tabelas(self) -> tuple[str, ...]: ...

    def __call__(self, ctx: Contexto) -> list[Problema]: ...


@dataclass(frozen=True)
class CheckPorFuncao:
    """Check com lógica em Python (vários problemas, comparações fora do SQL)."""

    nome: str
    tabelas: tuple[str, ...]
    funcao: Callable[[Contexto], list[Problema]]

    def __call__(self, ctx: Contexto) -> list[Problema]:
        return self.funcao(ctx)


@dataclass(frozen=True)
class CheckPorConsulta:
    """Check declarativo de um problema só: cada linha de `consulta` é uma ocorrência. Sem linhas, nenhum
    problema; com linhas, um `Problema` de `severidade` em `ctx.onde(tabela)` com o total e as primeiras
    `qualidade.exemplos` linhas (na `ordem`) formatadas por `exemplo` (recebe a linha como dict coluna -> valor)."""

    nome: str
    tabelas: tuple[str, ...]
    severidade: Severidade
    tabela: str  # a do `onde` do problema
    descricao: str
    consulta: str
    ordem: str
    exemplo: Callable[[dict[str, Any]], str]
    parametros: Mapping[str, Any] = field(default_factory=dict)

    def __call__(self, ctx: Contexto) -> list[Problema]:
        total, exemplos = _contar(ctx, self.consulta, dict(self.parametros), self.ordem)
        if not total:
            return []
        return [
            Problema(
                self.severidade,
                self.nome,
                ctx.onde(self.tabela),
                self.descricao,
                ctx.exemplos(self.exemplo(linha) for linha in exemplos.iter_rows(named=True)),
                total,
            )
        ]


def rodar_checks(
    ctx: Contexto, checks: Sequence[Check] | None = None, *, relogio: Callable[[], float] = time.perf_counter
) -> tuple[list[Problema], dict[str, float]]:
    """Roda os checks (padrão: todos de `CHECKS`, na ordem da tupla) e devolve os problemas e o tempo de cada um.
    Um check cujas tabelas não estão expostas (schema quebrado) ou não têm linhas é pulado, sem tempo: o problema da
    tabela já foi reportado (`schema_da_tabela`, `tabela_vazia`) e o check só repetiria a falta dela."""
    problemas: list[Problema] = []
    tempos: dict[str, float] = {}
    com_linhas = set(ctx.cobertura["tabela"].to_list())
    for check in CHECKS if checks is None else checks:
        if not set(check.tabelas) <= set(ctx.registro) & com_linhas:
            continue
        inicio = relogio()
        problemas.extend(check(ctx))
        tempos[check.nome] = relogio() - inicio
    return problemas, tempos


def _contar(ctx: Contexto, consulta: str, parametros: dict[str, Any], ordem: str) -> tuple[int, pl.DataFrame]:
    """Total de linhas de `consulta` e as primeiras `exemplos` delas na `ordem`."""
    exemplos = ctx.base.sql(
        f"SELECT *, count(*) OVER () AS _total FROM ({consulta}) ORDER BY {ordem} LIMIT {ctx.parametros.exemplos}",
        parametros,
    )
    return (int(exemplos["_total"][0]) if exemplos.height else 0), exemplos.drop("_total")


def _reais(valor: float) -> str:
    return f"R$ {numero(round(valor))}"


def _valor(valor: Decimal | None) -> str:
    """Decimal sem expoente nem zeros à direita (0E-10 -> 0)."""
    return "nulo" if valor is None else format(valor.normalize(), "f")


def _anos(anos: Sequence[int]) -> str:
    return str(anos[0]) if anos[0] == anos[-1] else f"{anos[0]}–{anos[-1]}"


# --- checks: cobertura e calendário ------------------------------------------------------------------------


def tabela_vazia(ctx: Contexto) -> list[Problema]:
    """Tabela registrada sem nenhuma linha: crítico em `pregoes` e `precos` (sem calendário e preços não há base),
    alerta nas demais (a fonte ainda não foi carregada; a conferência com o Yahoo pega a falta de proventos)."""
    com_linhas = set(ctx.cobertura["tabela"].to_list())
    return [
        Problema(
            CRITICO if nome in _ESSENCIAIS else ALERTA,
            "tabela_vazia",
            ctx.onde(nome),
            "tabela sem nenhuma linha liberada até o último pregão (fonte ainda não carregada?)",
        )
        for nome in ctx.registro
        if nome not in com_linhas
    ]


def cobertura_com_buraco(ctx: Contexto) -> list[Problema]:
    """Ano sem nenhuma linha entre o primeiro e o último ano de uma tabela (alerta)."""
    problemas = []
    for (tabela,), linhas in ctx.cobertura.group_by("tabela", maintain_order=True):
        anos = set(linhas["ano"].to_list())
        faltando = [a for a in range(min(anos), max(anos) + 1) if a not in anos]
        if faltando:
            problemas.append(
                Problema(
                    ALERTA,
                    "cobertura_com_buraco",
                    ctx.onde(str(tabela)),
                    f"anos sem nenhuma linha entre {min(anos)} e {max(anos)}",
                    ctx.exemplos(str(a) for a in faltando),
                    len(faltando),
                )
            )
    return problemas


def pregoes_fora_da_faixa(ctx: Contexto) -> list[Problema]:
    """Ano completo com pregões fora da faixa `pregoes_por_ano_minimo..maximo` (crítico)."""
    p = ctx.parametros
    fora = ctx.pregoes_por_ano.filter(
        pl.col("completo") & ~pl.col("pregoes").is_between(p.pregoes_por_ano_minimo, p.pregoes_por_ano_maximo)
    )
    if fora.is_empty():
        return []
    return [
        Problema(
            CRITICO,
            "pregoes_por_ano",
            ctx.onde("pregoes"),
            f"anos completos com pregões fora de {p.pregoes_por_ano_minimo}–{p.pregoes_por_ano_maximo}",
            ctx.exemplos(f"{a}: {n}" for a, n in fora.select("ano", "pregoes").iter_rows()),
            fora.height,
        )
    ]


def _dias_de_semana(inicio: date, fim: date) -> list[date]:
    """Dias de segunda a sexta de `inicio` a `fim`, inclusive."""
    return [d for d in (inicio + timedelta(days=i) for i in range((fim - inicio).days + 1)) if d.weekday() < 5]


def pregoes_faltantes(ctx: Contexto) -> list[Problema]:
    """Pregões faltando (crítico): `dias_de_semana_sem_pregao` dias de semana seguidos sem pregão entre o primeiro e
    o último pregão; e, nos anos de `config/feriados.yaml`, todo dia de semana sem pregão que não é feriado. Um
    feriado cadastrado com pregão é alerta (o arquivo de feriados está errado)."""
    pregoes = sorted(ctx.base.sql("SELECT data FROM pregoes")["data"].to_list())
    if not pregoes:
        return []
    conjunto = set(pregoes)
    limite = ctx.parametros.dias_de_semana_sem_pregao
    buracos = []
    for anterior, seguinte in zip(pregoes, pregoes[1:], strict=False):
        sem_pregao = _dias_de_semana(anterior + timedelta(days=1), seguinte - timedelta(days=1))
        if len(sem_pregao) >= limite:
            buracos.append(f"{sem_pregao[0]} a {sem_pregao[-1]} ({len(sem_pregao)} dias de semana)")
    faltando: list[date] = []
    feriado_com_pregao: list[date] = []
    for ano in sorted(ctx.feriados.anos):
        inicio, fim = max(pregoes[0], date(ano, 1, 1)), min(pregoes[-1], date(ano, 12, 31))
        if inicio > fim:
            continue
        feriados = ctx.feriados.do_ano(ano)
        for dia in _dias_de_semana(inicio, fim):
            if dia in feriados and dia in conjunto:
                feriado_com_pregao.append(dia)
            elif dia not in feriados and dia not in conjunto:
                faltando.append(dia)
    problemas = []
    if buracos:
        problemas.append(
            Problema(
                CRITICO,
                "pregoes_faltantes",
                ctx.onde("pregoes"),
                f"{limite} ou mais dias de semana seguidos sem pregão",
                ctx.exemplos(buracos),
                len(buracos),
            )
        )
    if faltando:
        problemas.append(
            Problema(
                CRITICO,
                "pregoes_faltantes",
                ctx.onde("pregoes"),
                "dias de semana sem pregão que não são feriado em config/feriados.yaml",
                ctx.exemplos(str(d) for d in faltando),
                len(faltando),
            )
        )
    if feriado_com_pregao:
        problemas.append(
            Problema(
                ALERTA,
                "feriado_com_pregao",
                ctx.onde("pregoes"),
                "feriados de config/feriados.yaml que tiveram pregão (corrigir o arquivo)",
                ctx.exemplos(str(d) for d in feriado_com_pregao),
                len(feriado_com_pregao),
            )
        )
    return problemas


def _pregao_sem(tabela: str, severidade: Severidade) -> CheckPorConsulta:
    """Pregão sem nenhuma linha em `tabela`."""
    return CheckPorConsulta(
        nome=f"pregao_sem_{tabela}",
        tabelas=("pregoes", tabela),
        severidade=severidade,
        tabela=tabela,
        descricao=f"pregões sem nenhuma linha em {tabela}",
        consulta=f"SELECT data FROM pregoes ANTI JOIN (SELECT DISTINCT data FROM {_id(tabela)}) USING (data)",
        ordem="data",
        exemplo=lambda r: str(r["data"]),
    )


# Pregão sem nenhum preço à vista (crítico): o COTAHIST do dia faltou ou veio vazio.
pregao_sem_precos = _pregao_sem("precos", CRITICO)
# Pregão sem nenhuma opção negociada (alerta).
pregao_sem_opcoes = _pregao_sem("opcoes", ALERTA)


# --- checks: preços e opções -----------------------------------------------------------------------------

# Fechamento nulo, zero/negativo ou fora de [mínima, máxima] (alerta: o COTAHIST real tem preços zerados de ativos
# com cotação abaixo de um centavo).
precos_inconsistentes = CheckPorConsulta(
    nome="precos_inconsistentes",
    tabelas=("precos",),
    severidade=ALERTA,
    tabela="precos",
    descricao="linhas com fechamento nulo, zero ou fora de [mínima, máxima]",
    consulta="SELECT data, ticker, fechamento FROM precos WHERE fechamento IS NULL OR fechamento <= 0 "
    "OR fechamento > maxima OR fechamento < minima",
    ordem="data DESC, ticker",
    exemplo=lambda r: f"{r['data']} {r['ticker']}: {_valor(r['fechamento'])}",
)

# Opção negociada num pregão em que o ativo-objeto não tem preço (alerta: as gregas ficam `sem_objeto`).
ativos_sem_preco = CheckPorConsulta(
    nome="ativos_sem_preco",
    tabelas=("opcoes", "precos"),
    severidade=ALERTA,
    tabela="opcoes",
    descricao="séries de opção negociadas num pregão sem preço do ativo-objeto",
    consulta="SELECT o.data, o.ticker, o.objeto_ticker FROM opcoes o WHERE o.objeto_ticker IS NOT NULL "
    "AND NOT EXISTS (SELECT 1 FROM precos p WHERE p.data = o.data AND p.ticker = o.objeto_ticker)",
    ordem="data DESC, ticker",
    exemplo=lambda r: f"{r['data']} {r['ticker']} (objeto {r['objeto_ticker']})",
)

# Ticker do cadastro da CVM (FCA) que nunca negociou na base (informativo: classe sem liquidez ou código antigo).
empresas_sem_preco = CheckPorConsulta(
    nome="empresas_sem_preco",
    tabelas=("empresas", "precos"),
    severidade=INFORMATIVO,
    tabela="empresas",
    descricao="tickers do FCA sem nenhum preço na base",
    consulta="SELECT DISTINCT e.ticker, e.cnpj FROM empresas_versoes e ANTI JOIN (SELECT DISTINCT ticker FROM precos) "
    "USING (ticker)",
    ordem="ticker",
    exemplo=lambda r: f"{r['ticker']} ({r['cnpj']})",
)

# Opção sem ativo-objeto ligado (alerta: o ISIN do objeto não tinha lote padrão no COTAHIST até o pregão).
opcoes_sem_objeto = CheckPorConsulta(
    nome="opcoes_sem_objeto",
    tabelas=("opcoes",),
    severidade=ALERTA,
    tabela="opcoes",
    descricao="séries de opção sem ticker do ativo-objeto",
    consulta="SELECT data, ticker, objeto_isin FROM opcoes WHERE objeto_ticker IS NULL OR objeto_isin IS NULL",
    ordem="data DESC, ticker",
    exemplo=lambda r: f"{r['data']} {r['ticker']} (ISIN {r['objeto_isin']})",
)


def fundo_com_volume_alto(ctx: Contexto) -> list[Problema]:
    """Cota do CODBDI 14 classificada `fundo` com volume médio diário alto num ano (alerta): pode ser um ETF fora de
    `config/regras/etfs_b3.yaml` (ex.: ETFs deslistados antes de 2025-06-16, como ESGU11; tasks/PENDENCIAS.md)."""
    p = ctx.parametros
    cotas = ctx.base.sql(
        """
        SELECT ticker, isin, list(ano ORDER BY ano) AS anos, max(media) AS maior_media
        FROM (
            SELECT ticker, isin, year(data) AS ano, avg(vol_financeiro)::DOUBLE AS media, count(*) AS pregoes
            FROM precos WHERE classe = 'fundo' AND codbdi = '14' AND tpmerc = $tpmerc
            GROUP BY ALL
        )
        WHERE media >= $volume AND pregoes >= $pregoes
        GROUP BY ticker, isin
        ORDER BY maior_media DESC, ticker
        """,
        {"tpmerc": TPMERC_LOTE, "volume": p.fundo_volume_medio_alto, "pregoes": p.fundo_pregoes_minimos},
    )
    if cotas.is_empty():
        return []
    return [
        Problema(
            ALERTA,
            "fundo_com_volume_alto",
            ctx.onde("precos"),
            f"cotas do CODBDI 14 classificadas `fundo` com volume médio acima de {_reais(p.fundo_volume_medio_alto)}"
            f"/dia em {p.fundo_pregoes_minimos}+ pregões de um ano (ETF fora de config/regras/etfs_b3.yaml?)",
            ctx.exemplos(f"{t} ({i}) {_anos(a)}: até {_reais(m)}/dia" for t, i, a, m in cotas.iter_rows()),
            cotas.height,
        )
    ]


# --- checks: proventos ------------------------------------------------------------------------------------

# Provento que ficou público depois da data-com (alerta da techspec): o backtest não pode tê-lo previsto.
provento_liberado_apos_data_com = CheckPorConsulta(
    nome="provento_liberado_apos_data_com",
    tabelas=("proventos",),
    severidade=ALERTA,
    tabela="proventos",
    descricao="proventos liberados depois da data-com",
    consulta="SELECT ticker, tipo, data_com, liberado_em FROM proventos WHERE liberado_apos_data_com",
    ordem="data_com DESC, ticker",
    exemplo=lambda r: f"{r['ticker']} {r['tipo']} data-com {r['data_com']}, liberado {r['liberado_em']}",
)

# Provento em dinheiro sem fechamento do lote padrão do ISIN até a data-com (alerta): não ajusta o preço.
provento_sem_preco_referencia = CheckPorConsulta(
    nome="provento_sem_preco_referencia",
    tabelas=("proventos", "precos"),
    severidade=ALERTA,
    tabela="proventos",
    descricao="proventos em dinheiro sem fechamento de referência do ISIN até a data-com (não ajustam o preço)",
    consulta="""
        SELECT pr.ticker, pr.isin, pr.tipo, pr.data_com
        FROM proventos pr
        LEFT JOIN (
            SELECT isin, min(data) AS primeiro FROM precos WHERE tpmerc = $tpmerc AND fechamento > 0 GROUP BY isin
        ) p USING (isin)
        WHERE list_contains($tipos::VARCHAR[], pr.tipo) AND (p.primeiro IS NULL OR p.primeiro > pr.data_com)
    """,
    ordem="data_com DESC, isin",
    exemplo=lambda r: f"{r['ticker'] or '?'} ({r['isin']}) {r['tipo']} data-com {r['data_com']}",
    parametros={"tpmerc": TPMERC_LOTE, "tipos": list(TIPOS_EM_DINHEIRO)},
)


def emissores_sem_proventos(ctx: Contexto) -> list[Problema]:
    """Emissores de ações do COTAHIST sem nenhum provento na B3 (informativo, RF-10): em geral deslistados, cujo
    histórico a B3 não serve mais (techspec, `proventos_deslistados`). O emissor sai da mesma regra com que
    `fontes.b3_proventos` escolhe quem consultar (`regras.classes.PADRAO_EMISSOR_DO_TICKER`): ticker fora do lote
    padrão (SNSL3M, BPAC13) não tem emissor e não entra."""
    if ctx.ultimo_pregao is None:
        return []
    emissores = ctx.base.sql(
        """
        WITH acoes AS (
            SELECT regexp_extract(ticker, $padrao, 1) AS emissor, max(data) AS ultimo, max(ticker) AS ticker
            FROM precos WHERE classe = 'acao' AND tpmerc = $tpmerc AND regexp_matches(ticker, $padrao) GROUP BY 1
        )
        SELECT emissor, ticker, ultimo, ultimo < $limite AS deslistado
        FROM acoes ANTI JOIN (SELECT DISTINCT emissor FROM proventos) USING (emissor)
        ORDER BY deslistado DESC, ultimo DESC, emissor
        """,
        {
            "tpmerc": TPMERC_LOTE,
            "padrao": PADRAO_EMISSOR_DO_TICKER,
            "limite": ctx.ultimo_pregao - timedelta(days=_DIAS_PARA_DESLISTADO),
        },
    )
    if emissores.is_empty():
        return []
    deslistados = int(emissores["deslistado"].sum())
    return [
        Problema(
            INFORMATIVO,
            "emissores_sem_proventos",
            ctx.onde("proventos"),
            f"emissores de ações sem nenhum provento ({deslistados} deslistados, sem negócio nos últimos "
            f"{_DIAS_PARA_DESLISTADO} dias)",
            ctx.exemplos(
                f"{e} ({t}, último negócio {u}{', deslistado' if d else ''})" for e, t, u, d in emissores.iter_rows()
            ),
            emissores.height,
        )
    ]


# --- checks: CVM e marcações de qualidade -----------------------------------------------------------------


def versoes_cvm(ctx: Contexto) -> list[Problema]:
    """Versões anteriores das demonstrações (ADR 0006): recuperadas pelo ENET (informativo) e ausentes (alerta: não
    baixadas ou com download falho; a versão seguinte fica `revisado`).

    Supõe a numeração da CVM: as versões de um documento são 1, 2, ..., N (a reapresentação incrementa `versao`),
    então as ausentes são N − (versões distintas presentes). Uma versão que não começa em 1 conta as anteriores como
    ausentes, que é o que elas são na base."""
    documentos = ctx.base.sql(
        "SELECT cnpj, tipo, dt_refer, max(versao) AS ultima, count(DISTINCT versao) AS presentes "
        "FROM demonstracoes_versoes GROUP BY ALL ORDER BY dt_refer DESC, cnpj, tipo"
    )
    if documentos.is_empty():
        return []
    documentos = documentos.with_columns(ausentes=pl.col("ultima") - pl.col("presentes"))
    reapresentados = documentos.filter(pl.col("ultima") > 1)
    recuperadas = int((reapresentados["presentes"] - 1).sum())
    ausentes = documentos.filter(pl.col("ausentes") > 0)
    falhas_enet = (
        0
        if isinstance(ctx.manifesto, ManifestoIndisponivel)
        else sum(1 for f in falhas_pendentes(ctx.manifesto) if f.fonte == FONTE_CVM_VERSOES)
    )
    problemas = []
    if not reapresentados.is_empty():
        problemas.append(
            Problema(
                INFORMATIVO,
                "versoes_cvm",
                ctx.onde("demonstracoes"),
                f"{reapresentados.height} documentos reapresentados; {recuperadas} versões anteriores recuperadas "
                "pelo ENET",
                None,
                recuperadas,
            )
        )
    if not ausentes.is_empty():
        problemas.append(
            Problema(
                ALERTA,
                "versoes_cvm_ausentes",
                ctx.onde("demonstracoes"),
                f"versões anteriores sem linhas na base (não baixadas ou falharam; {falhas_enet} downloads do ENET "
                "com falha pendente): o documento só aparece na versão seguinte, `revisado`",
                ctx.exemplos(f"{c} {tp} {d}: {p} de {u} versões" for c, tp, d, u, p, _ in ausentes.iter_rows()),
                int(ausentes["ausentes"].sum()),
            )
        )
    return problemas


def dados_revisados_aproximados(ctx: Contexto) -> list[Problema]:
    """Linhas `revisado` ou `aproximado` por tabela (informativo, RF-32): o revisor não deve tirar Lições delas."""
    problemas = []
    for tabela, linhas, _, revisado, aproximado in ctx.qualidade_por_tabela.iter_rows():
        if revisado or aproximado:
            problemas.append(
                Problema(
                    INFORMATIVO,
                    "dados_revisados_aproximados",
                    ctx.onde(tabela),
                    f"{revisado} linhas `revisado` e {aproximado} `aproximado` de {linhas}",
                    None,
                    revisado + aproximado,
                )
            )
    return problemas


# --- checks: derivados ------------------------------------------------------------------------------------


def gregas(ctx: Contexto) -> list[Problema]:
    """Vol implícita abaixo da meta (alerta) e séries sem insumo para o cálculo (informativo: sem objeto, sem taxa,
    sem calendário)."""
    situacoes = dict(
        ctx.base.sql("SELECT situacao::VARCHAR AS situacao, count(*) AS n FROM opcoes_gregas GROUP BY 1").iter_rows()
    )
    problemas = []
    calculaveis = situacoes.get("calculada", 0) + situacoes.get("sem_solucao", 0)
    if calculaveis:
        fracao = situacoes.get("calculada", 0) / calculaveis
        if fracao < ctx.parametros.iv_fracao_minima:
            problemas.append(
                Problema(
                    ALERTA,
                    "gregas_iv_abaixo_da_meta",
                    ctx.onde("opcoes_gregas"),
                    f"{percentual(fracao)} das séries calculáveis com vol implícita "
                    f"(meta {percentual(ctx.parametros.iv_fracao_minima, 0)})",
                    None,
                    situacoes.get("sem_solucao", 0),
                )
            )
    for situacao in ("sem_objeto", "sem_taxa", "sem_calendario"):
        if situacoes.get(situacao):
            problemas.append(
                Problema(
                    INFORMATIVO,
                    f"gregas_{situacao}",
                    ctx.onde("opcoes_gregas"),
                    f"séries com situação `{situacao}` (sem vol implícita por falta de insumo)",
                    None,
                    situacoes[situacao],
                )
            )
    return problemas


def universo_meses_faltando(ctx: Contexto) -> list[Problema]:
    """Mês sem Universo depois do primeiro Universo calculado (alerta): o derivado não foi recalculado."""
    meses = set(ctx.base.sql("SELECT DISTINCT mes FROM universo")["mes"].to_list())
    if not meses or ctx.ultimo_pregao is None:
        return []
    esperado, faltando = min(meses), []
    fim = ctx.ultimo_pregao.replace(day=1)
    while esperado <= fim:
        if esperado not in meses:
            faltando.append(esperado)
        esperado = (esperado + timedelta(days=32)).replace(day=1)
    if not faltando:
        return []
    return [
        Problema(
            ALERTA,
            "universo_meses_faltando",
            ctx.onde("universo"),
            "meses sem Universo depois do primeiro calculado",
            ctx.exemplos(m.strftime("%Y-%m") for m in faltando),
            len(faltando),
        )
    ]


# --- checks: armazém e conferência externa ---------------------------------------------------------------


def downloads(ctx: Contexto) -> list[Problema]:
    """Falhas de download pendentes (a última tentativa falhou) e brutos vigentes ausentes do disco, por fonte
    (alerta: a fonte fica sem o dado até a próxima carga baixá-lo)."""
    if isinstance(ctx.manifesto, ManifestoIndisponivel):
        return [Problema(ALERTA, "manifesto_indisponivel", "armazem/downloads", str(ctx.manifesto))]
    problemas = []
    for fonte, falhas in por_fonte(falhas_pendentes(ctx.manifesto)).items():
        problemas.append(
            Problema(
                ALERTA,
                "downloads_com_falha",
                f"{fonte}/downloads",
                "downloads cuja última tentativa falhou",
                ctx.exemplos(f"{f.caminho}: {f.erro or 'sem detalhe'}" for f in falhas),
                len(falhas),
            )
        )
    for fonte, ausentes in por_fonte(brutos_ausentes(brutos_vigentes(ctx.manifesto), ctx.raw_dir)).items():
        problemas.append(
            Problema(
                ALERTA,
                "brutos_ausentes",
                f"{fonte}/downloads",
                "brutos do manifesto ausentes do disco ou com outro tamanho (a próxima carga baixa de novo)",
                ctx.exemplos(a.caminho for a in ausentes),
                len(ausentes),
            )
        )
    return problemas


def divergencia_yahoo(ctx: Contexto) -> list[Problema]:
    """Preço ajustado frente ao Yahoo (PRD: ≤ tolerância em ≥ fração mínima dos pontos). Abaixo da meta é crítico;
    Yahoo indisponível (rate limit, sem yfinance) é alerta; não executada ou tickers sem histórico, informativo."""
    conferencia = ctx.conferencia
    onde = f"yahoo/{ctx.onde('precos')}"
    if conferencia is None:
        return [Problema(INFORMATIVO, "divergencia_yahoo", onde, "conferência com o Yahoo não executada")]
    if conferencia.erro is not None:
        return [Problema(ALERTA, "conferencia_yahoo_indisponivel", onde, conferencia.erro)]
    problemas = []
    if conferencia.sem_dados:
        problemas.append(
            Problema(
                INFORMATIVO,
                "conferencia_yahoo_sem_dados",
                onde,
                "tickers sem pregões em comum com o Yahoo (fora da conferência)",
                ctx.exemplos(conferencia.sem_dados),
                len(conferencia.sem_dados),
            )
        )
    fracao = conferencia.fracao_dentro
    if fracao is None:
        problemas.append(Problema(ALERTA, "conferencia_yahoo_indisponivel", onde, "nenhum ponto conferido"))
    elif not conferencia.aprovada:
        piores, cfg = conferencia.piores(), conferencia.cfg
        problemas.append(
            Problema(
                CRITICO,
                "divergencia_yahoo",
                onde,
                f"{percentual(fracao)} dos pontos com divergência até {percentual(cfg.tolerancia)} frente ao "
                f"Yahoo (mínimo {percentual(cfg.fracao_minima, 0)})",
                ctx.exemplos(f"{t} {t1}→{t2}: {percentual(d, 2)}" for t, t1, t2, *_, d in piores.iter_rows()),
                piores.height - conferencia.dentro,
            )
        )
    return problemas


# --- registro --------------------------------------------------------------------------------------------


def _nomes_unicos(lista: Sequence[Check]) -> tuple[Check, ...]:
    """A lista como tupla; levanta `ValueError` se dois checks têm o mesmo nome (o tempo de um sumiria)."""
    vistos: set[str] = set()
    for check in lista:
        if check.nome in vistos:
            raise ValueError(f"check {check.nome} registrado duas vezes")
        vistos.add(check.nome)
    return tuple(lista)


# Todos os checks, na ordem em que rodam (dentro de cada severidade, a ordem dos problemas no relatório).
CHECKS: tuple[Check, ...] = _nomes_unicos(
    [
        CheckPorFuncao("tabela_vazia", (), tabela_vazia),
        CheckPorFuncao("cobertura_com_buraco", (), cobertura_com_buraco),
        CheckPorFuncao("pregoes_por_ano", ("pregoes",), pregoes_fora_da_faixa),
        CheckPorFuncao("pregoes_faltantes", ("pregoes",), pregoes_faltantes),
        pregao_sem_precos,
        pregao_sem_opcoes,
        precos_inconsistentes,
        ativos_sem_preco,
        empresas_sem_preco,
        opcoes_sem_objeto,
        CheckPorFuncao("fundo_com_volume_alto", ("precos",), fundo_com_volume_alto),
        provento_liberado_apos_data_com,
        provento_sem_preco_referencia,
        CheckPorFuncao("emissores_sem_proventos", ("proventos", "precos"), emissores_sem_proventos),
        CheckPorFuncao("versoes_cvm", ("demonstracoes",), versoes_cvm),
        CheckPorFuncao("dados_revisados_aproximados", (), dados_revisados_aproximados),
        CheckPorFuncao("gregas", ("opcoes_gregas",), gregas),
        CheckPorFuncao("universo_meses_faltando", ("universo",), universo_meses_faltando),
        CheckPorFuncao("downloads", (), downloads),
        CheckPorFuncao("divergencia_yahoo", ("precos",), divergencia_yahoo),
    ]
)
