"""Relatório de qualidade em markdown: snapshot do texto (8.4) e as contagens de cada seção.

Para regenerar o snapshot depois de mudar o relatório de propósito: `ATUALIZAR_SNAPSHOT=1 uv run pytest
tests/unit/qualidade/test_relatorio.py` e revisar o diff de `tests/fixtures/qualidade/relatorio_esperado.md`.
"""

from __future__ import annotations

import os
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl

from mercado.config import ConferenciaConfig
from mercado.problemas import Problema, Severidade
from mercado.qualidade import checks
from mercado.qualidade.conferencia_yahoo import SCHEMA_PONTOS, ResultadoConferencia
from mercado.qualidade.execucao import ResultadoQualidade
from mercado.qualidade.formato import numero, percentual, segundos, tamanho
from mercado.qualidade.relatorio import digest_dos_brutos, relatorio_markdown
from mercado.raw.armazem import LinhaManifesto

SNAPSHOT = Path(__file__).parents[2] / "fixtures" / "qualidade" / "relatorio_esperado.md"


def _bruto(caminho: str, fonte: str, sha: str, nbytes: int) -> LinhaManifesto:
    return LinhaManifesto(
        f"https://x/{caminho}", datetime(2026, 10, 9, 22, 0), fonte, caminho, sha, "ok", nbytes, None, "c0"
    )


def resultado() -> ResultadoQualidade:
    problemas = (
        Problema(
            Severidade.CRITICO, "pregoes_faltantes", "cotahist/pregoes", "dias de semana sem pregão", "2025-07-15", 1
        ),
        Problema(
            Severidade.ALERTA, "precos_inconsistentes", "cotahist/precos", "fechamento zero", "2026-09-23 X|Y: 0", 308
        ),
        Problema(Severidade.ALERTA, "tabela_vazia", "-/indices", "tabela sem nenhuma linha"),
        Problema(Severidade.INFORMATIVO, "versoes_cvm", "cvm_demonstracoes/demonstracoes", "1 reapresentado", None, 1),
    )
    cobertura = pl.DataFrame(
        [("pregoes", "cotahist", 2025, 250), ("pregoes", "cotahist", 2026, 193), ("precos", "cotahist", 2026, 1500)],
        schema=checks.SCHEMA_COBERTURA,
        orient="row",
    )
    por_ano = pl.DataFrame(
        [
            (2025, 250, date(2025, 1, 2), date(2025, 12, 30), True),
            (2026, 193, date(2026, 1, 2), date(2026, 10, 8), False),
        ],
        schema=checks.SCHEMA_PREGOES_POR_ANO,
        orient="row",
    )
    marcados = pl.DataFrame(
        [("pregoes", 443, 443, 0, 0), ("macro", 10, 6, 3, 1), ("indices", 0, 0, 0, 0)],
        schema=checks.SCHEMA_QUALIDADE_POR_TABELA,
        orient="row",
    )
    downloads = pl.DataFrame(
        [("bcb", 1, 2_000, 0, 0), ("cotahist", 2, 633_700_000, 1, 1)], schema=checks.SCHEMA_DOWNLOADS, orient="row"
    )
    brutos = (
        _bruto("bcb/cdi.json", "bcb", "aa" * 32, 2_000),
        _bruto("cotahist/A2025.ZIP", "cotahist", "bb" * 32, 600_000_000),
        _bruto("cotahist/D08102026.ZIP", "cotahist", "cc" * 32, 33_700_000),
    )
    pontos = pl.DataFrame(
        [
            ("PETR4", date(2025, 3, 3), date(2025, 6, 2), 1.02, 1.0, 0.02),
            ("PETR4", date(2025, 6, 2), date(2026, 10, 8), 0.9, 0.9, 0.0),
            ("VALE3", date(2025, 3, 3), date(2026, 10, 8), 1.1, 1.1, 0.0),
            ("VALE3", date(2024, 1, 2), date(2025, 3, 3), 0.8, 0.8, 0.001),
        ],
        schema=SCHEMA_PONTOS,
        orient="row",
    )
    conferencia = ResultadoConferencia(("PETR4", "VALE3", "XPTO3"), ConferenciaConfig(), pontos, ("XPTO3",))
    return ResultadoQualidade(
        carga_id="20261010T220000Z",
        gerado_em=datetime(2026, 10, 10, 22, 5, tzinfo=UTC),
        ultimo_pregao=date(2026, 10, 8),
        problemas=problemas,
        cobertura=cobertura,
        pregoes_por_ano=por_ano,
        qualidade_por_tabela=marcados,
        downloads=downloads,
        brutos=brutos,
        conferencia=conferencia,
        tamanhos={"parquet/pregoes": 83_700, "parquet/indices": 0, "raw": 633_702_000, "total": 633_785_700},
        tempos={"levantamentos": 0.5, "conferencia_yahoo": 17.06, "check pregoes_faltantes": 0.0175, "total": 24.2},
    )


def test_relatorio_igual_ao_snapshot() -> None:
    texto = relatorio_markdown(resultado(), "20261010T220000Z-brutos.csv")
    if os.environ.get("ATUALIZAR_SNAPSHOT"):
        SNAPSHOT.write_text(texto, encoding="utf-8")
    assert texto == SNAPSHOT.read_text(encoding="utf-8")


def test_relatorio_tem_as_secoes_e_as_contagens() -> None:
    texto = relatorio_markdown(resultado(), "lista.csv")
    titulos = [linha for linha in texto.splitlines() if linha.startswith("#")]
    assert titulos == [
        "# Qualidade da base — carga 20261010T220000Z",
        "## Resumo",
        "## Problemas críticos (1)",
        "## Alertas (2)",
        "## Informativos (1)",
        "## Cobertura por fonte e ano",
        "## Pregões por ano",
        "## Dados revisados e aproximados",
        "## Conferência com o Yahoo",
        "## Downloads e brutos usados",
        "## Tamanho da base",
        "## Tempos",
    ]
    assert texto.startswith("---\ntipo: relatorio-qualidade\ncarga_id: 20261010T220000Z\napta: false\n")
    assert "- Base apta: **não** (1 problema crítico)" in texto
    assert "aprovada: 3 de 4 pontos (75,0%)" not in texto and "**reprovada**: 3 de 4 pontos (75,0%)" in texto
    assert "| pregoes | cotahist | 250 | 193 | 443 |" in texto
    assert "| precos | cotahist | – | 1.500 | 1.500 |" in texto
    assert (
        "| macro | 10 | 6 | 3 | 1 |" in texto
        and "| indices |" not in texto.split("## Dados revisados")[1].split("##")[0]
    )
    assert "2026-09-23 X\\|Y: 0" not in texto  # o trecho vai como código inline, sem escapar o pipe
    assert f"`{digest_dos_brutos(resultado().brutos)}`" in texto
    assert "[lista.csv](lista.csv)" in texto
    assert "- Sem pregões em comum com o Yahoo: XPTO3" in texto


def test_relatorio_de_base_apta_sem_conferencia() -> None:
    limpo = resultado()
    limpo = ResultadoQualidade(
        **{**limpo.__dict__, "problemas": (), "conferencia": None}  # type: ignore[arg-type]
    )
    texto = relatorio_markdown(limpo, "l.csv")
    assert "apta: true" in texto and "- Base apta: **sim**" in texto
    assert "## Problemas críticos (0)\n\nNenhum." in texto
    assert "Resultado: não executada." in texto


def test_formatos_pt_br() -> None:
    assert (numero(1234567), percentual(0.98), percentual(0.005), segundos(1.234)) == (
        "1.234.567",
        "98,0%",
        "0,5%",
        "1,23 s",
    )
    assert (tamanho(999), tamanho(83_700), tamanho(633_700_000), tamanho(1_100_000_000)) == (
        "999 B",
        "83,7 KB",
        "633,7 MB",
        "1,1 GB",
    )


def test_resumo_pluraliza_os_problemas_criticos() -> None:
    um = resultado()
    criticos = tuple(p for p in um.problemas if p.severidade is Severidade.CRITICO)
    dois = ResultadoQualidade(**{**um.__dict__, "problemas": (*criticos, *um.problemas)})  # type: ignore[arg-type]
    assert "- Base apta: **não** (2 problemas críticos)" in relatorio_markdown(dois, "l.csv")
