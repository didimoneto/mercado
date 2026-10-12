"""Artefatos de uma Rodada em `runs/backtest/<rodada>/` (RF-34, techspec "Fluxo de dados" e "Reprodutibilidade").

- `config.json`: Split, período, contrato de Ordem, hash (sha256) de `ordens.jsonl`, `carga_id` da base, versão e
  conteúdo da configuração do backtest (com o hash), hash de cada arquivo de `config/regras/`, o commit do código e o
  sha256 das mudanças locais nele (`codigo.diff_sha256`);
- `ordens.jsonl`: as Ordens recebidas (contrato v1), na ordem de entrada;
- `execucoes.parquet` (com a Ordem de origem e a entrega de exercício a valor econômico, que os trades usam),
  `posicoes.parquet`, `trades.parquet`, `eventos.parquet`, `ir.parquet`, `patrimonio.parquet`:
  schemas explícitos (uma Rodada sem trades grava as colunas mesmo assim); dinheiro e preços em `Decimal(38, 10)`
  (arredondados a 10 casas, meio para o par: o caixa leva o CDI sem arredondar), razões em `Float64`;
- `metricas.json` (o contrato `backtest.metricas.Metricas`) e `motor.log` (o log do motor, sem data/hora: DEBUG por
  pregão e o resumo da Rodada em INFO);
- `dashboard.html`: o dashboard interativo autocontido (`backtest.relatorio.dashboard`), montado dos artefatos acima
  (regravado pela sanidade quando a `suspeita` muda);
- `revisor/`: a visão do revisor por Split (`backtest.relatorio.revisor`; o dashboard nunca entra nela).

Reprodutibilidade (techspec): nada nos artefatos vem do relógio do sistema nem de aleatoriedade não declarada; JSON
com chaves em ordem fixa, Decimal como texto e floats pelo `repr`; o nome da Rodada é o Split + um hash das entradas
(Ordens, configuração, regras, `carga_id`, commit e o hash das mudanças locais do código), então a mesma
entrada regrava os mesmos bytes no mesmo lugar.
A gravação é atômica por diretório (`gravacao_atomica`): tudo vai para um diretório temporário ao lado
(`.<rodada>.gravando-*`); no fim, a
gravação anterior da mesma Rodada (se houver) é afastada (`.antigo-<rodada>`), o temporário toma o lugar dela e só
então a anterior é apagada. São dois `rename` seguidos, então entre eles há um instante sem `<rodada>/` (nunca uma
gravação pela metade no lugar dela); se a troca falha, a anterior volta para o lugar e o temporário é apagado. A
mesma gravação grava a Conta do Paper trading (`backtest.avanco`), que, na leitura seguinte, põe de
volta no lugar uma `.antigo-<conta>` deixada por uma troca interrompida entre os dois `rename`.
"""

from __future__ import annotations

import hashlib
import io
import logging
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, fields
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Any

import polars as pl
from pydantic import BaseModel, ConfigDict

from mercado.arquivos import texto_json
from mercado.backtest import ir
from mercado.backtest.execucao import Execucao
from mercado.backtest.metricas import Metricas
from mercado.backtest.ordens import Ordem, linha_jsonl
from mercado.backtest.relatorio.dashboard import ARQUIVO_DASHBOARD, gerar_dashboard
from mercado.backtest.relatorio.revisor import gravar_visao_revisor
from mercado.backtest.resultado import Evento, PatrimonioDia, PosicaoDia, ResultadoRodada
from mercado.backtest.splits import NomeSplit
from mercado.backtest.trades import Trade
from mercado.config import RAIZ_PROJETO, RUNS_PADRAO

RUNS_BACKTEST = RUNS_PADRAO / "backtest"
DIR_REGRAS = RAIZ_PROJETO / "config" / "regras"
ARQUIVOS = (
    "config.json",
    "ordens.jsonl",
    "execucoes.parquet",
    "posicoes.parquet",
    "trades.parquet",
    "eventos.parquet",
    "ir.parquet",
    "patrimonio.parquet",
    "metricas.json",
    "motor.log",
    ARQUIVO_DASHBOARD,
)
"""Os artefatos de toda Rodada (fora `revisor/`, que depende do Split)."""
LOGGER_MOTOR = "mercado.backtest"
FORMATO_LOG = "%(levelname)s %(name)s: %(message)s"

_DEC = pl.Decimal(38, 10)
_CASAS = Decimal(1).scaleb(-10)


@dataclass(frozen=True)
class Procedencia:
    """De onde a Rodada veio, além das Ordens e da configuração: Split pedido, base e código."""

    split: NomeSplit
    incluir_teste: bool
    carga_id: str | None
    commit: str | None
    """`git rev-parse HEAD` (None fora de um repositório git)."""
    codigo_diff: str | None
    """sha256 das mudanças não commitadas em `src/`, `config/` e `schemas/` (`git diff HEAD` mais os arquivos não
    rastreados); None com a árvore limpa ou sem git. Entra no nome da Rodada: duas Rodadas sobre o mesmo commit com
    mudanças locais diferentes têm nomes diferentes."""


# --- código e regras -------------------------------------------------------------------------------------------------


def procedencia_do_codigo(raiz: Path = RAIZ_PROJETO) -> tuple[str | None, str | None]:
    """O commit do código e o sha256 das mudanças locais em `src/`, `config/` e `schemas/` (`git diff HEAD` mais o
    caminho e o conteúdo de cada arquivo não rastreado; None com a árvore limpa). (None, None) sem git ou fora de um
    repositório."""
    pastas = ("src", "config", "schemas")

    def git(*args: str) -> bytes:
        return subprocess.run(["git", *args], cwd=raiz, capture_output=True, check=True, timeout=30).stdout

    try:
        commit = git("rev-parse", "HEAD").decode().strip()
        diff = git("diff", "HEAD", "--binary", "--", *pastas)
        nao_rastreados = sorted(
            n for n in git("ls-files", "--others", "--exclude-standard", "-z", "--", *pastas).decode().split("\0") if n
        )
        h = hashlib.sha256(diff)
        for nome in nao_rastreados:
            h.update(b"\0" + nome.encode() + b"\0" + (raiz / nome).read_bytes())
    except (OSError, subprocess.SubprocessError):
        return None, None
    if not commit:
        return None, None
    return commit, (h.hexdigest() if diff or nao_rastreados else None)


class Codigo(BaseModel):
    """O código em execução (`procedencia_do_codigo`), no formato gravado em disco: o do `rodada.yaml` da Rodada do
    analista (na criação) e o do `resultado.json` de cada Decisão (o da execução que a tomou). Um só tipo, para que
    os dois se comparem direto (código misto numa Rodada retomada)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    commit: str | None
    diff_sha256: str | None

    @classmethod
    def atual(cls, raiz: Path = RAIZ_PROJETO) -> Codigo:
        commit, diff = procedencia_do_codigo(raiz)
        return cls(commit=commit, diff_sha256=diff)


def hash_das_regras(diretorio: Path = DIR_REGRAS) -> dict[str, str]:
    """sha256 de cada YAML de `config/regras/` (as regras de mercado não têm versão própria), por nome."""
    return {a.name: _sha256(a.read_bytes()) for a in sorted(diretorio.glob("*.yaml"))}


# --- log do motor ----------------------------------------------------------------------------------------------------


@contextmanager
def capturar_log_do_motor() -> Iterator[io.StringIO]:
    """Captura o log de `mercado.backtest` (DEBUG por pregão, resumo em INFO, avisos) num buffer, sem data/hora,
    durante o bloco. A propagação continua: os avisos (WARNING) ainda chegam aos handlers de cima (o stderr da CLI);
    o DEBUG e o INFO não aparecem no terminal porque nenhum handler de cima os mostra (sem handler, o `lastResort` do
    logging só mostra WARNING ou acima)."""
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(logging.Formatter(FORMATO_LOG))
    handler.setLevel(logging.DEBUG)
    logger = logging.getLogger(LOGGER_MOTOR)
    nivel = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield buffer
    finally:
        logger.removeHandler(handler)
        logger.setLevel(nivel)


# --- quadros ---------------------------------------------------------------------------------------------------------

SCHEMA_EXECUCOES: dict[str, pl.DataType] = {
    "data": pl.Date(),
    "ativo": pl.String(),
    "id_tese": pl.String(),
    "lado": pl.String(),
    "classe": pl.String(),
    "quantidade_pedida": pl.Int64(),
    "quantidade": pl.Int64(),
    "preco": _DEC,
    "abertura": _DEC,
    "slippage_bps": _DEC,
    "financeiro": _DEC,
    "custo": _DEC,
    "tipo_custo": pl.String(),
    "resultado": _DEC,
    "motivo_saida": pl.String(),
    "day_trade": pl.Boolean(),
    "motivo_parcial": pl.String(),
    "data_decisao": pl.Date(),
    "acao_ordem": pl.String(),
    "instrumento_ordem": pl.String(),
    "entrega_id_tese": pl.String(),
    "entrega_preco_referencia": _DEC,
}
SCHEMA_POSICOES: dict[str, pl.DataType] = {
    "data": pl.Date(),
    "ativo": pl.String(),
    "id_tese": pl.String(),
    "classe": pl.String(),
    "objeto": pl.String(),
    "quantidade": pl.Int64(),
    "custo_medio": _DEC,
    "preco": _DEC,
    "minima": _DEC,
    "maxima": _DEC,
    "valor": _DEC,
}
SCHEMA_TRADES: dict[str, pl.DataType] = {
    "id_tese": pl.String(),
    "tese": pl.String(),
    "instrumento": pl.String(),
    "ativo": pl.String(),
    "pernas": pl.String(),
    "conviccao": pl.Int64(),
    "stop": _DEC,
    "alvo": _DEC,
    "referencia_gatilho": pl.String(),
    "data_entrada": pl.Date(),
    "quantidade": pl.Int64(),
    "preco_entrada": _DEC,
    "data_saida": pl.Date(),
    "preco_saida": _DEC,
    "motivo_saida": pl.String(),
    "aberto": pl.Boolean(),
    "day_trade": pl.Boolean(),
    "pregoes": pl.Int64(),
    "valor_entrada": _DEC,
    "pnl_bruto": _DEC,
    "custos": _DEC,
    "proventos": _DEC,
    "pnl_liquido": _DEC,
    "retorno": pl.Float64(),
    "mfe": pl.Float64(),
    "mae": pl.Float64(),
    "alvo_antes_do_stop": pl.Boolean(),
}
SCHEMA_EVENTOS: dict[str, pl.DataType] = {
    "data": pl.Date(),
    "tipo": pl.String(),
    "ativo": pl.String(),
    "id_tese": pl.String(),
    "detalhe": pl.String(),
}
SCHEMA_PATRIMONIO: dict[str, pl.DataType] = {
    "data": pl.Date(),
    "caixa": _DEC,
    "valor_posicoes": _DEC,
    "patrimonio": _DEC,
    "retorno": pl.Float64(),
    "cdi": _DEC,
    "rendimento_cdi": _DEC,
    "ibov": _DEC,
    "bova11": _DEC,
}

Extras = Mapping[str, Callable[[Any], object]]
"""Colunas que não são campos do objeto: nome → como tirar o valor dele."""
_EXTRAS_EXECUCOES: Extras = {
    "data_decisao": lambda x: None if x.ordem is None else x.ordem.data_decisao,
    "acao_ordem": lambda x: None if x.ordem is None else x.ordem.acao,
    "instrumento_ordem": lambda x: None if x.ordem is None else x.ordem.instrumento,
    "entrega_id_tese": lambda x: None if x.entrega_exercicio is None else x.entrega_exercicio.id_tese,
    "entrega_preco_referencia": lambda x: None if x.entrega_exercicio is None else x.entrega_exercicio.preco_referencia,
}


def _conferir_schema(tipo: type, schema: Mapping[str, pl.DataType], extras: Iterable[str], fora: Iterable[str]) -> None:
    """Guarda de import: o schema tem exatamente os campos do tipo (menos os `fora`) e as colunas `extras`."""
    campos = [f.name for f in fields(tipo) if f.name not in set(fora)]
    if set(schema) != set(campos) | set(extras):
        raise RuntimeError(
            f"schema fora de sincronia com {tipo.__name__}: {sorted(set(schema) ^ (set(campos) | set(extras)))}"
        )


_conferir_schema(Execucao, SCHEMA_EXECUCOES, _EXTRAS_EXECUCOES, fora=("ordem", "entrega_exercicio"))
_conferir_schema(PosicaoDia, SCHEMA_POSICOES, ("valor",), fora=())
_conferir_schema(Trade, SCHEMA_TRADES, (), fora=())
_conferir_schema(Evento, SCHEMA_EVENTOS, (), fora=())
_conferir_schema(PatrimonioDia, SCHEMA_PATRIMONIO, ("retorno",), fora=())


def _quadro_de(
    objetos: Iterable[object], schema: Mapping[str, pl.DataType], extras: Extras | None = None
) -> pl.DataFrame:
    """Uma linha por objeto com as colunas do `schema`: o atributo de mesmo nome ou, nas `extras`, a função dela."""
    extras = extras or {}
    linhas = [{c: extras[c](o) if c in extras else getattr(o, c) for c in schema} for o in objetos]
    return _quadro(linhas, schema)


def quadro_execucoes(execucoes: Iterable[Execucao]) -> pl.DataFrame:
    return _quadro_de(execucoes, SCHEMA_EXECUCOES, _EXTRAS_EXECUCOES)


def quadro_posicoes(posicoes: Iterable[PosicaoDia]) -> pl.DataFrame:
    return _quadro_de(posicoes, SCHEMA_POSICOES)


def quadro_trades(trades: Sequence[Trade]) -> pl.DataFrame:
    return _quadro_de(trades, SCHEMA_TRADES)


def quadro_eventos(eventos: Iterable[Evento]) -> pl.DataFrame:
    return _quadro_de(eventos, SCHEMA_EVENTOS)


def quadro_patrimonio(dias: Sequence[PatrimonioDia], *, anterior: Decimal | None = None) -> pl.DataFrame:
    """Com o `retorno` do dia sobre o patrimônio do pregão anterior: o dia anterior da lista ou, no primeiro, o
    patrimônio `anterior` (o do último fechamento já gravado, no Paper trading); None no primeiro sem `anterior`."""
    anteriores = [anterior, *(d.patrimonio for d in dias)]
    retornos = {
        d.data: None if a is None else float(d.patrimonio / a - 1) for a, d in zip(anteriores, dias, strict=False)
    }
    return _quadro_de(dias, SCHEMA_PATRIMONIO, {"retorno": lambda d: retornos[d.data]})


def _quadro(linhas: Sequence[Mapping[str, Any]], schema: Mapping[str, pl.DataType]) -> pl.DataFrame:
    """Linhas no schema explícito (cópias: as recebidas não mudam); Decimals arredondados à escala da coluna (o polars
    truncaria em silêncio)."""
    decimais = {c for c, tipo in schema.items() if tipo == _DEC}
    arredondadas = [
        {c: _na_escala(v) if c in decimais and v is not None else v for c, v in linha.items()} for linha in linhas
    ]
    return pl.DataFrame(arredondadas, schema=dict(schema))


def _na_escala(valor: Decimal | int) -> Decimal:
    return Decimal(valor).quantize(_CASAS, rounding=ROUND_HALF_EVEN)


# --- gravação --------------------------------------------------------------------------------------------------------


def nome_da_rodada(config: Mapping[str, Any]) -> str:
    """`<split>-<12 hex>`: o hash das entradas da Rodada (o `config.json` sem o próprio nome)."""
    entradas = {k: v for k, v in config.items() if k != "rodada"}
    return f"{config['split']}-{_sha256(texto_json(entradas).encode())[:12]}"


def montar_config(
    resultado: ResultadoRodada, procedencia: Procedencia, *, hash_ordens: str, quantidade_ordens: int
) -> dict[str, Any]:
    """O `config.json` (com o nome da Rodada, derivado do resto)."""
    conteudo = resultado.cfg.model_dump(mode="json")
    config: dict[str, Any] = {
        "rodada": None,
        "split": procedencia.split,
        "incluir_teste": procedencia.incluir_teste,
        "inicio": resultado.inicio.isoformat(),
        "fim": resultado.fim.isoformat(),
        "capital_inicial": f"{resultado.capital_inicial:f}",
        "contrato_ordem": resultado.contrato_ordem,
        "ordens": {"arquivo": "ordens.jsonl", "sha256": hash_ordens, "quantidade": quantidade_ordens},
        "base": {"carga_id": procedencia.carga_id},
        "codigo": {
            "commit": procedencia.commit,
            "alterado": None if procedencia.commit is None else procedencia.codigo_diff is not None,
            "diff_sha256": procedencia.codigo_diff,
        },
        "config_backtest": {
            "versao": resultado.cfg.versao,
            "sha256": _sha256(texto_json(conteudo).encode()),
            "conteudo": conteudo,
        },
        "regras": hash_das_regras(),
    }
    config["rodada"] = nome_da_rodada(config)
    return config


def gravar_rodada(
    runs: Path,
    resultado: ResultadoRodada,
    *,
    ordens: Sequence[Ordem],
    trades: Sequence[Trade],
    metricas: Metricas,
    procedencia: Procedencia,
    log_motor: str,
    destino: Path | None = None,
) -> Path:
    """Grava os artefatos da Rodada em `runs/backtest/<rodada>/` (ou em `destino`, como os `backtest/` das Rodadas do
    analista; substitui uma gravação anterior no mesmo lugar, ver o módulo) e devolve o diretório."""
    texto_ordens = "".join(linha_jsonl(o) + "\n" for o in ordens)
    hash_ordens = _sha256(texto_ordens.encode("utf-8"))
    config = montar_config(resultado, procedencia, hash_ordens=hash_ordens, quantidade_ordens=len(ordens))
    destino = destino if destino is not None else runs / str(config["rodada"])
    with gravacao_atomica(destino) as temporario:
        (temporario / "ordens.jsonl").write_text(texto_ordens, encoding="utf-8")
        (temporario / "config.json").write_text(texto_json(config), encoding="utf-8")
        quadro_execucoes(resultado.execucoes).write_parquet(temporario / "execucoes.parquet")
        quadro_posicoes(resultado.posicoes).write_parquet(temporario / "posicoes.parquet")
        quadro_trades(trades).write_parquet(temporario / "trades.parquet")
        quadro_eventos(resultado.eventos).write_parquet(temporario / "eventos.parquet")
        ir.gravar_ir(resultado.apuracoes_ir, temporario / "ir.parquet")
        quadro_patrimonio(resultado.patrimonio).write_parquet(temporario / "patrimonio.parquet")
        (temporario / "metricas.json").write_text(texto_json(metricas.model_dump(mode="json")), encoding="utf-8")
        (temporario / "motor.log").write_text(log_motor, encoding="utf-8")
        gerar_dashboard(temporario)  # lê os artefatos acima: por último
        gravar_visao_revisor(temporario, procedencia.split)
    return destino


@contextmanager
def gravacao_atomica(destino: Path, *, copiar_atual: bool = False) -> Iterator[Path]:
    """Gravação atômica do diretório `destino`: dá um temporário ao lado dele (`.<nome>.gravando-*`; com
    `copiar_atual`, começando pela cópia do `destino` atual) que, sem erro, toma o lugar de `destino`
    (`trocar_diretorio`); com erro (qualquer um, inclusive interrupção), é apagado e `destino` fica como estava."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = Path(tempfile.mkdtemp(dir=destino.parent, prefix=f".{destino.name}.gravando-"))
    try:
        if copiar_atual and destino.exists():
            shutil.copytree(destino, temporario, dirs_exist_ok=True)
        yield temporario
    except BaseException:
        shutil.rmtree(temporario, ignore_errors=True)
        raise
    trocar_diretorio(temporario, destino)


def trocar_diretorio(temporario: Path, destino: Path) -> None:
    """Põe `temporario` no lugar de `destino` sem nunca deixar uma gravação pela metade em `destino`: a anterior é
    afastada, o temporário entra e só então a anterior é apagada. São dois `rename` seguidos: só no instante entre
    eles `destino` não existe. Se o temporário não entra, a anterior volta e o temporário é apagado."""
    antigo = diretorio_afastado(destino)
    if antigo.exists():
        # Sobra de uma troca interrompida entre os dois `rename` (o `destino` já está no lugar, ou será restaurado
        # abaixo). Numa Rodada, apagá-la não perde nada: o nome da Rodada é o hash das entradas (Split, Ordens,
        # configuração, regras, `carga_id`, commit e o hash das mudanças locais do código), então o `temporario` que
        # vai entrar agora tem o mesmo conteúdo que ela. Na Conta do Paper trading (`backtest.avanco`), o `temporario`
        # parte da cópia do `destino` atual.
        shutil.rmtree(antigo)
    try:
        if destino.exists():
            destino.rename(antigo)
        temporario.rename(destino)
    except BaseException:
        if antigo.exists() and not destino.exists():
            antigo.rename(destino)
        shutil.rmtree(temporario, ignore_errors=True)
        raise
    shutil.rmtree(antigo, ignore_errors=True)


def diretorio_afastado(destino: Path) -> Path:
    """Onde `trocar_diretorio` afasta o `destino` anterior durante a troca (`.antigo-<nome>`, ao lado)."""
    return destino.with_name(f".antigo-{destino.name}")


def recuperar_troca(destino: Path) -> None:
    """Desfaz uma troca interrompida entre os dois `rename` de `trocar_diretorio`: sem `destino` e com o anterior
    afastado (`diretorio_afastado`), o anterior volta. Renomeia: só com a gravação de `destino` excluída (quem chama
    garante que nenhuma troca está em curso, como a trava da Conta do Paper trading)."""
    antigo = diretorio_afastado(destino)
    if not destino.exists() and antigo.is_dir():
        antigo.rename(destino)


def diretorios_de_rodadas(runs: Path, *, ignorar: Iterable[str] = ()) -> list[Path]:
    """Os diretórios de Rodada gravados em `runs` (os que têm `config.json`), em ordem de nome. Ficam de fora os nomes
    iniciados por "." (sobras `.<rodada>.gravando-*` e `.antigo-*` de `gravar_rodada`, que podem estar pela metade) e
    os de `ignorar` (subdiretórios que não são Rodada, como o da sanidade)."""
    fora = set(ignorar)
    if not runs.is_dir():
        return []
    return sorted(
        d
        for d in runs.iterdir()
        if d.is_dir() and not d.name.startswith(".") and d.name not in fora and (d / "config.json").is_file()
    )


def hashes_dos_artefatos(diretorio: Path) -> dict[str, str]:
    """sha256 de cada arquivo da Rodada (caminho relativo → hash), para conferir a reprodutibilidade."""
    return {str(a.relative_to(diretorio)): _sha256(a.read_bytes()) for a in sorted(diretorio.rglob("*")) if a.is_file()}


def _sha256(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()
