"""Mini-base limpa de 2025 para os testes da qualidade (`mercado.qualidade`): nenhum check dispara nela.

- `pregoes`: todos os pregões de 2025 (dias de semana menos os feriados confirmados de `config/feriados.yaml`: 250);
- `precos`: PETR4, VALE3 e ITUB4 (ações ON do lote padrão) em todos os pregões;
- `opcoes`/`opcoes_gregas`: uma call de PETR4 por pregão, com gregas `calculada`;
- `proventos`: um dividendo por emissor, aprovado antes da data-com;
- `empresas`, `demonstracoes` (um documento só com a v1) e `universo` (um mês por mês de 2025).

`tabelas_limpas()` devolve os quadros (para os testes estragarem um deles); `gravar` grava a base sem estado;
`manifesto_limpo` grava um bruto e devolve a linha `ok` dele; `yahoo_igual` é um Yahoo falso que devolve o ajuste
da própria base (os testes o distorcem para simular divergência).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl
from fakes import linhas_canonicas as lc

from mercado.config import Config, carregar_config
from mercado.fontes.yahoo_conferencia import SCHEMA_AJUSTADOS, ObterAjustados
from mercado.pit.base_em import BaseEm
from mercado.raw.armazem import LinhaManifesto
from mercado.regras.calendario import carregar_feriados
from mercado.tabelas.escrita import escrever_tabelas
from mercado.tabelas.registro import REGISTRO, Registro, montar_registro

FERIADOS_2025 = carregar_feriados().do_ano(2025)
PREGOES_2025 = [
    d for d in (date(2025, 1, 1) + timedelta(days=i) for i in range(365)) if d.weekday() < 5 and d not in FERIADOS_2025
]
ULTIMO_PREGAO = PREGOES_2025[-1]
TICKERS = ("PETR4", "VALE3", "ITUB4")
OPCAO = "PETRA30"
CNPJ = "33000167000101"

TABELAS_DA_BASE = ("pregoes", "precos", "opcoes", "proventos", "empresas", "demonstracoes", "universo", "opcoes_gregas")
REGISTRO_LIMPO: Registro = montar_registro(*(REGISTRO[t] for t in TABELAS_DA_BASE))


def _padrao(tipo: pl.DataType) -> Any:
    if isinstance(tipo, pl.Enum):
        return tipo.categories[0]
    if isinstance(tipo, pl.Decimal):
        return Decimal("1")
    if tipo == pl.Date():
        return date(2025, 1, 2)
    if tipo == pl.Boolean():
        return False
    if tipo.is_integer():
        return 1
    if tipo.is_float():
        return 1.0
    return "x"


def linha(tabela: str, *, publicado: date, liberado: date | None = None, **valores: Any) -> dict[str, Any]:
    """Uma linha de `tabela` com `valores` e as demais colunas num valor padrão do tipo."""
    schema = REGISTRO[tabela].schema
    base = {c: _padrao(t) for c, t in schema.items()}
    comuns = {"publicado_em": publicado, "liberado_em": liberado or publicado, "fonte": "teste", "carga_id": "c1"}
    return {**base, "qualidade": "original", **comuns, **valores}


def quadro(tabela: str, linhas: Sequence[Mapping[str, Any]]) -> pl.DataFrame:
    schema = REGISTRO[tabela].schema
    return pl.DataFrame([{c: r.get(c) for c in schema} for r in linhas], schema=schema)


def _preco(ticker: str, indice: int) -> Decimal:
    """Preços que variam um pouco por pregão (o ajuste tem algo a conferir)."""
    base = {"PETR4": Decimal("30"), "VALE3": Decimal("60"), "ITUB4": Decimal("25")}[ticker]
    return base + Decimal(indice % 7) / 10


def tabelas_limpas() -> dict[str, pl.DataFrame]:
    precos = [lc.preco(d, t, _preco(t, i), vol="1000000.00") for i, d in enumerate(PREGOES_2025) for t in TICKERS]
    opcoes = [lc.opcao(d, OPCAO, "PETR4", vencimento=date(2026, 1, 16)) for d in PREGOES_2025]
    gregas = [
        linha("opcoes_gregas", publicado=d, data=d, ticker=OPCAO, objeto_ticker="PETR4", situacao="calculada")
        for d in PREGOES_2025
    ]
    proventos = [
        lc.dividendo(t, date(2025, 5, 2), date(2025, 6, 2), date(2025, 6, 3), "0.50", liberado=date(2025, 5, 5))
        for t in TICKERS
    ]
    meses = sorted({d.replace(day=1) for d in PREGOES_2025})
    primeiro_do_mes = {m: min(d for d in PREGOES_2025 if d.replace(day=1) == m) for m in meses}
    universo = [
        linha("universo", publicado=primeiro_do_mes[m], mes=m, ticker="PETR4", isin="BRPETRACNOR0", classe="acao")
        for m in meses
    ]
    empresas = [
        linha(
            "empresas",
            publicado=date(2025, 5, 30),
            liberado=date(2025, 6, 2),
            cnpj=CNPJ,
            ticker="PETR4",
            id_documento=1,
            dt_refer=date(2025, 1, 1),
        )
    ]
    demonstracoes = [demonstracao(versao=1)]
    return {
        "pregoes": lc.pregoes(PREGOES_2025),
        "precos": lc.precos(precos),
        "opcoes": lc.opcoes(opcoes),
        "opcoes_gregas": quadro("opcoes_gregas", gregas),
        "proventos": lc.proventos(proventos),
        "universo": quadro("universo", universo),
        "empresas": quadro("empresas", empresas),
        "demonstracoes": quadro("demonstracoes", demonstracoes),
    }


def demonstracao(*, versao: int, dt_refer: date = date(2024, 12, 31)) -> dict[str, Any]:
    """Uma conta da DFP de `dt_refer` na `versao` (entregue em março de 2025 + versão em dias)."""
    entrega = date(2025, 3, 3) + timedelta(days=versao)
    return linha(
        "demonstracoes",
        publicado=entrega,
        liberado=entrega + timedelta(days=1),
        cnpj=CNPJ,
        tipo="DFP",
        dt_refer=dt_refer,
        versao=versao,
        demonstracao="DRE",
        cd_conta="3.01",
        periodo="acumulado",
        id_doc=versao,
    )


def gravar(data_dir: Path, tabelas: Mapping[str, pl.DataFrame]) -> Config:
    """Grava as tabelas em `data_dir` (sem estado) e devolve a configuração dessa base."""
    cfg = carregar_config(data_dir=data_dir)
    escrever_tabelas(dict(tabelas), cfg.parquet_dir)
    return cfg


def manifesto_limpo(cfg: Config) -> list[LinhaManifesto]:
    """Um bruto do COTAHIST no disco e a linha `ok` dele no manifesto."""
    caminho = cfg.raw_dir / "cotahist" / "COTAHIST_A2025.ZIP"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(b"conteudo")
    return [linha_manifesto("cotahist/COTAHIST_A2025.ZIP", "ok", bytes_=8)]


def linha_manifesto(
    caminho: str,
    status: str,
    *,
    quando: datetime = datetime(2026, 1, 5, 21, 0),
    bytes_: int | None = None,
    fonte: str = "cotahist",
    erro: str | None = None,
) -> LinhaManifesto:
    url = f"https://exemplo/{caminho}"
    sha = "ab" * 32 if status == "ok" else None
    return LinhaManifesto(url, quando, fonte, caminho, sha, status, bytes_, erro, "c1")  # type: ignore[arg-type]


def yahoo_igual(cfg: Config) -> ObterAjustados:
    """Yahoo falso que concorda com a base: o fechamento ajustado da própria base em D (último pregão)."""

    def obter(tickers: Sequence[str], inicio: date, fim: date) -> pl.DataFrame:
        with BaseEm(ULTIMO_PREGAO, permitir_nao_apta=True, cfg=cfg) as base:
            precos = base.precos(list(tickers), ajustado=True)
        ajustados = precos.select("ticker", "data", pl.col("fechamento").cast(pl.Float64()).alias("ajustado"))
        return ajustados.filter(pl.col("data").is_between(inicio, fim)).cast(SCHEMA_AJUSTADOS)

    return obter
