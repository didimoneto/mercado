"""Uma rodada de qualidade: checks, conferência com o Yahoo, relatório e `data/estado.json` (RF-33/34).

`executar_qualidade` não grava nada (devolve o `ResultadoQualidade`); `gravar_qualidade` escreve a lista dos brutos
usados `data/qualidade/<carga_id>-brutos.csv`, o relatório `data/qualidade/<carga_id>.md` e, por último, o estado,
cada um de forma atômica (`arquivos.gravar_atomico`).
`mercado dados qualidade` roda os dois; `carregar`/`atualizar` (Tarefa 9.0) devem terminar do mesmo jeito,
passando o manifesto do armazém aberto e os problemas que as fontes acharam durante a carga.

Passos de `executar_qualidade`:
1. confere o schema das partições de cada tabela (`checks.conferir_schemas`): tabela quebrada = crítico só dela;
2. abre `BaseEm(último pregão)` só com as tabelas válidas (`permitir_nao_apta`: o estado anterior não importa);
3. levanta cobertura, pregões por ano e marcações de qualidade; confere com o Yahoo (se pedido);
4. roda os checks de `checks.CHECKS` e mede o tempo de cada etapa e o de `BaseEm(D).precos()`.

O relógio (`agora`) e o cronômetro (`relogio`) entram por parâmetro: com os mesmos dados e os mesmos valores deles,
o relatório sai idêntico.
"""

from __future__ import annotations

import csv
import io
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import polars as pl

from mercado.arquivos import gravar_atomico
from mercado.config import Config
from mercado.fontes.yahoo_conferencia import ObterAjustados
from mercado.pit.base_em import BaseEm
from mercado.problemas import Problema, Severidade, tem_critico
from mercado.qualidade import checks, conferencia_yahoo
from mercado.qualidade.conferencia_yahoo import ResultadoConferencia, conferir_com_yahoo
from mercado.qualidade.estado import Estado, estado_da_qualidade, gravar_estado
from mercado.qualidade.relatorio import relatorio_markdown
from mercado.raw.armazem import LinhaManifesto, ManifestoIndisponivel, brutos_vigentes, ler_manifesto
from mercado.regras.calendario import Feriados, carregar_feriados
from mercado.tabelas.escrita import anos_gravados, caminho_particao
from mercado.tabelas.registro import REGISTRO, Registro, montar_registro

log = logging.getLogger(__name__)

TODA_A_BASE = date.max  # D quando a base não tem pregões: nada é escondido dos checks


@dataclass(frozen=True)
class ResultadoQualidade:
    carga_id: str
    gerado_em: datetime
    ultimo_pregao: date | None
    problemas: tuple[Problema, ...]
    cobertura: pl.DataFrame  # checks.SCHEMA_COBERTURA
    pregoes_por_ano: pl.DataFrame  # checks.SCHEMA_PREGOES_POR_ANO
    qualidade_por_tabela: pl.DataFrame  # checks.SCHEMA_QUALIDADE_POR_TABELA
    downloads: pl.DataFrame  # checks.SCHEMA_DOWNLOADS
    brutos: tuple[LinhaManifesto, ...]  # brutos vigentes (último `ok` de cada caminho)
    conferencia: ResultadoConferencia | None
    tamanhos: dict[str, int] = field(default_factory=dict)  # parte da base -> bytes
    tempos: dict[str, float] = field(default_factory=dict)  # etapa -> segundos

    @property
    def apta(self) -> bool:
        return not tem_critico(self.problemas)

    def contagem(self, severidade: Severidade) -> int:
        return sum(1 for p in self.problemas if p.severidade is severidade)

    def estado(self) -> Estado:
        return estado_da_qualidade(
            self.carga_id, self.problemas, ultimo_pregao=self.ultimo_pregao, agora=self.gerado_em
        )


def executar_qualidade(
    cfg: Config,
    carga_id: str,
    *,
    agora: datetime,
    problemas_da_carga: Sequence[Problema] = (),
    manifesto: Sequence[LinhaManifesto] | None = None,
    obter_yahoo: ObterAjustados | None = None,
    feriados: Feriados | None = None,
    registro: Registro = REGISTRO,
    relogio: Callable[[], float] = time.perf_counter,
) -> ResultadoQualidade:
    """Roda os checks sobre a base de `cfg` (ver o docstring do módulo).

    `problemas_da_carga`: o que as fontes acharam durante a carga (entram como estão). `manifesto`: o do armazém
    aberto pela carga; None lê `data/mercado.duckdb` só para leitura (indisponível = alerta). `obter_yahoo`: quem
    busca os ajustados do Yahoo (`yahoo_conferencia.obter_yahoo`); None não confere (informativo).
    """
    tempos: dict[str, float] = {}
    inicio_total = relogio()
    validas, problemas_de_schema = checks.conferir_schemas(cfg.parquet_dir, registro)
    expostas = montar_registro(*validas)
    ultimo = _ultimo_pregao(cfg, expostas)
    lido = _manifesto(cfg, manifesto)
    linhas: Sequence[LinhaManifesto] = () if isinstance(lido, ManifestoIndisponivel) else lido
    brutos = tuple(brutos_vigentes(linhas))
    with BaseEm(ultimo or TODA_A_BASE, permitir_nao_apta=True, cfg=cfg, registro=expostas) as base:
        inicio = relogio()
        cobertura = checks.cobertura(base, expostas)
        por_ano = (
            checks.pregoes_por_ano(base)
            if "pregoes" in expostas
            else pl.DataFrame(schema=checks.SCHEMA_PREGOES_POR_ANO)
        )
        marcados = checks.qualidade_por_tabela(base, expostas)
        tempos["levantamentos"] = relogio() - inicio
        conferencia = _conferencia(base, cfg, obter_yahoo, expostas, tempos, relogio)
        if "precos" in expostas:
            inicio = relogio()
            base.precos()
            tempos["BaseEm(D).precos()"] = relogio() - inicio
        ctx = checks.Contexto(
            base=base,
            registro=expostas,
            parametros=cfg.qualidade,
            feriados=feriados if feriados is not None else carregar_feriados(),
            raw_dir=cfg.raw_dir,
            ultimo_pregao=ultimo,
            cobertura=cobertura,
            pregoes_por_ano=por_ano,
            qualidade_por_tabela=marcados,
            manifesto=lido,
            conferencia=conferencia,
        )
        problemas, tempos_checks = checks.rodar_checks(ctx, relogio=relogio)
    tempos.update({f"check {nome}": t for nome, t in tempos_checks.items()})
    tempos["total"] = relogio() - inicio_total
    todos = (*problemas_da_carga, *problemas_de_schema, *problemas)
    resultado = ResultadoQualidade(
        carga_id=carga_id,
        gerado_em=agora,
        ultimo_pregao=ultimo,
        problemas=tuple(sorted(todos, key=_ordem_de_severidade)),
        cobertura=cobertura,
        pregoes_por_ano=por_ano,
        qualidade_por_tabela=marcados,
        downloads=checks.downloads_por_fonte(linhas, brutos, cfg.raw_dir),
        brutos=brutos,
        conferencia=conferencia,
        tamanhos=tamanhos_da_base(cfg, registro),
        tempos=tempos,
    )
    log.info(
        "qualidade da carga %s: %s (%d críticos, %d alertas, %d informativos)",
        carga_id,
        "apta" if resultado.apta else "não apta",
        resultado.contagem(Severidade.CRITICO),
        resultado.contagem(Severidade.ALERTA),
        resultado.contagem(Severidade.INFORMATIVO),
    )
    return resultado


def _manifesto(
    cfg: Config, manifesto: Sequence[LinhaManifesto] | None
) -> Sequence[LinhaManifesto] | ManifestoIndisponivel:
    """O manifesto passado pela carga ou, sem ele, o de `data/mercado.duckdb` (só leitura); indisponível vira o
    próprio erro, que vira o alerta `manifesto_indisponivel`."""
    if manifesto is not None:
        return manifesto
    try:
        return ler_manifesto(cfg)
    except ManifestoIndisponivel as erro:
        return erro


def _conferencia(
    base: BaseEm,
    cfg: Config,
    obter_yahoo: ObterAjustados | None,
    expostas: Registro,
    tempos: dict[str, float],
    relogio: Callable[[], float],
) -> ResultadoConferencia | None:
    """Confere com o Yahoo; None se não pedido (o check diz "não executada"). Com tabelas da conferência fora da base,
    não roda e o resultado diz a causa em `erro` (em vez de "não executada", que é o caso do --no-conferir-yahoo)."""
    if obter_yahoo is None:
        return None
    fora = [t for t in conferencia_yahoo.TABELAS if t not in expostas]
    if fora:
        motivo = f"tabelas fora da base (schema inválido): {', '.join(fora)}"
        return ResultadoConferencia((), cfg.qualidade.conferencia, erro=motivo)
    inicio = relogio()
    conferencia = conferir_com_yahoo(base, cfg.qualidade.conferencia, obter_yahoo)
    tempos["conferencia_yahoo"] = relogio() - inicio
    return conferencia


_ORDEM = {s: i for i, s in enumerate(Severidade)}


def _ordem_de_severidade(problema: Problema) -> int:
    """Crítico, alerta, informativo; dentro de cada severidade a ordem dos checks (sort estável)."""
    return _ORDEM[problema.severidade]


def _ultimo_pregao(cfg: Config, expostas: Registro) -> date | None:
    if "pregoes" not in expostas:
        return None
    so_pregoes = montar_registro(expostas["pregoes"])
    with BaseEm(TODA_A_BASE, permitir_nao_apta=True, cfg=cfg, registro=so_pregoes) as base:
        ultimo = base.sql("SELECT max(data) AS ultimo FROM pregoes")["ultimo"][0]
    return ultimo if isinstance(ultimo, date) else None


def tamanhos_da_base(cfg: Config, registro: Registro = REGISTRO) -> dict[str, int]:
    """Bytes de cada tabela Parquet, dos brutos, do manifesto e o total (`total`)."""
    tamanhos = {
        f"parquet/{nome}": sum(
            caminho_particao(cfg.parquet_dir, nome, ano).stat().st_size for ano in anos_gravados(cfg.parquet_dir, nome)
        )
        for nome in registro
    }
    tamanhos["raw"] = _tamanho_da_pasta(cfg.raw_dir)
    tamanhos["mercado.duckdb"] = cfg.duckdb_path.stat().st_size if cfg.duckdb_path.is_file() else 0
    tamanhos["total"] = sum(tamanhos.values())
    return tamanhos


def _tamanho_da_pasta(pasta: Path) -> int:
    return sum(c.stat().st_size for c in pasta.rglob("*") if c.is_file()) if pasta.is_dir() else 0


def caminhos_do_relatorio(cfg: Config, carga_id: str) -> tuple[Path, Path]:
    """O relatório markdown e a lista dos brutos usados de uma carga."""
    return cfg.qualidade_dir / f"{carga_id}.md", cfg.qualidade_dir / f"{carga_id}-brutos.csv"


def gravar_qualidade(cfg: Config, resultado: ResultadoQualidade) -> tuple[Path, Estado]:
    """Grava a lista dos brutos, o relatório e `data/estado.json`; devolve o caminho do relatório e o estado.

    Cada arquivo é gravado de forma atômica (nunca fica truncado) e o estado vai por último: uma falha no meio deixa
    `data/estado.json` como estava (o da carga anterior), no máximo com a lista e o relatório desta carga gravados.
    """
    relatorio, lista = caminhos_do_relatorio(cfg, resultado.carga_id)
    gravar_atomico(lista, _lista_de_brutos(resultado.brutos), newline="")
    gravar_atomico(relatorio, relatorio_markdown(resultado, lista.name))
    estado = resultado.estado()
    gravar_estado(cfg, estado)
    return relatorio, estado


def _lista_de_brutos(brutos: Sequence[LinhaManifesto]) -> str:
    """O CSV dos brutos usados (fonte, caminho, sha256, bytes, data do download, carga, url)."""
    saida = io.StringIO()
    escritor = csv.writer(saida)
    escritor.writerow(["fonte", "caminho", "sha256", "bytes", "baixado_em", "carga_id", "url"])
    for b in brutos:
        escritor.writerow([b.fonte, b.caminho, b.sha256, b.bytes, b.baixado_em.isoformat(), b.carga_id, b.url])
    return saida.getvalue()
