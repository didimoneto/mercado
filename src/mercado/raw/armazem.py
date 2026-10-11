"""Armazém de brutos: grava cada download em `data/raw/<fonte>/...` e registra no manifesto `downloads`.

O manifesto é a tabela `downloads` de `data/mercado.duckdb`: uma linha por tentativa de download
(`ok` ou `falha`), só recebe inserções e é o histórico auditável (RF-29). Ao lado dele, a tabela
`cache_disco` (uma linha por `caminho`, regravada com upsert) guarda o mtime do arquivo da última vez
que ele conferiu com o manifesto pelo sha256; é só um cache da conferência rápida, descartável.
Invariantes:

- Um `caminho` pertence a uma única URL. Pedir outra URL com um `nome` que já tem download `ok` de
  outra URL é erro (`ValueError`, antes de qualquer requisição): o bruto é imutável e cada linha `ok`
  do manifesto continua apontando para o conteúdo que ela registrou (RF-29). Use `nome` distinto.
- Um arquivo cuja última linha `ok` da mesma URL confere com o disco não é baixado de novo. A
  conferência rápida compara tamanho (manifesto) e mtime (`cache_disco`); o sha256 completo só é
  recalculado quando eles divergem, e `conferir_integridade` recalcula tudo (verificação manual; o relatório
  `mercado dados qualidade` faz só a rápida, existência + tamanho, para não ler GBs de brutos a cada carga).
  `tem_ok` usa a mesma conferência, então um bruto apagado ou alterado no disco volta
  a ser pendente.

Fontes que se sobrescrevem usam `datado=True`: o nome ganha a data local (fuso da B3) do download e
cada dia vira um arquivo novo, o que dá vintages exatos daqui em diante.
"""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Any, Literal, NamedTuple
from urllib.parse import urlsplit

import duckdb

from mercado.config import Config
from mercado.raw.extracao import extrair_zip, ler_do_zip, listar_zip, regravar_zip_sem
from mercado.raw.http import ErroHttp, Http
from mercado.regras import FUSO_B3

log = logging.getLogger(__name__)

_FONTE_VALIDA = re.compile(r"^[a-z0-9_]+$")

Status = Literal["ok", "falha"]

_DDL = """
CREATE TABLE IF NOT EXISTS downloads (
    url        VARCHAR     NOT NULL,
    baixado_em TIMESTAMP   NOT NULL,  -- UTC
    fonte      VARCHAR     NOT NULL,
    caminho    VARCHAR     NOT NULL,  -- relativo a data/raw
    sha256     VARCHAR,
    status     VARCHAR     NOT NULL CHECK (status IN ('ok', 'falha')),
    bytes      BIGINT,
    erro       VARCHAR,
    carga_id   VARCHAR     NOT NULL,
    PRIMARY KEY (url, baixado_em)
);
CREATE TABLE IF NOT EXISTS cache_disco (
    caminho    VARCHAR     PRIMARY KEY,  -- relativo a data/raw
    mtime_ns   BIGINT      NOT NULL      -- mtime do arquivo quando conferiu com o manifesto (o tamanho
                                         -- vem de downloads.bytes)
);
-- Conferência de um bruto (`_linhas_do_caminho`: `_ultimo_ok`, chamada por `tem_ok`/`ok_conferido` milhares de
-- vezes por carga, e `_dono_do_caminho`). O DuckDB só usa o índice com igualdade numa coluna e sem outros
-- filtros; o resto é escolhido em Python.
CREATE INDEX IF NOT EXISTS downloads_caminho ON downloads (caminho);
"""

_COLUNAS = "url, baixado_em, fonte, caminho, sha256, status, bytes, erro, carga_id"


@dataclass(frozen=True)
class ResultadoDownload:
    """Resultado de `Armazem.obter`.

    `baixado_agora` é True só quando o arquivo foi baixado e gravado nesta chamada; é False quando o
    bruto já estava no armazém e quando o download falhou. `carga_id` é a carga que gravou a linha do
    manifesto deste resultado: num bruto que já estava no armazém, a carga que o baixou (não a atual).
    É o `carga_id` das linhas normalizadas a partir do bruto, o que deixa a normalização determinística
    (mesmo bruto -> mesmo Parquet em qualquer carga) e liga cada linha ao manifesto.
    """

    fonte: str
    url: str
    caminho: Path
    status: Status
    carga_id: str
    sha256: str | None = None
    bytes: int | None = None
    erro: str | None = None
    baixado_agora: bool = False
    status_http: int | None = None  # da falha (`ErroHttp.status`), só em memória: não vai ao manifesto

    @property
    def ok(self) -> bool:
        return self.status == "ok"


@dataclass(frozen=True)
class LinhaManifesto:
    """Uma tentativa de download registrada no manifesto; `baixado_em` em UTC sem fuso."""

    url: str
    baixado_em: datetime
    fonte: str
    caminho: str  # relativo a data/raw, com `/`
    sha256: str | None
    status: Status
    bytes: int | None
    erro: str | None
    carga_id: str

    @property
    def ok(self) -> bool:
        return self.status == "ok"


class Conferencia(Enum):
    """Como o arquivo no disco foi comparado com a linha `ok` do manifesto."""

    DIVERGE = "diverge"  # ausente, outro tamanho ou outro sha256
    CACHE = "cache"  # tamanho do manifesto + mtime de `cache_disco`: conferido sem ler o arquivo
    SHA256 = "sha256"  # sha256 completo conferiu; o mtime atual ainda não está no cache


class _ResultadoConferencia(NamedTuple):
    estado: Conferencia
    mtime_ns: int | None  # mtime lido no stat da conferência (None se o arquivo não existe)


class Armazem:
    """Porta única de gravação de brutos. Use como context manager ou chame `fechar()`."""

    def __init__(
        self,
        cfg: Config,
        http: Http,
        *,
        carga_id: str,
        agora: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._cfg = cfg
        self._http = http
        self._carga_id = carga_id
        self._agora = agora
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        self._db = duckdb.connect(str(cfg.duckdb_path))
        self._db.execute(_DDL)

    def __enter__(self) -> Armazem:
        return self

    def __exit__(self, *_: object) -> None:
        self.fechar()

    def fechar(self) -> None:
        self._db.close()

    def obter(
        self,
        fonte: str,
        url: str,
        nome: str | None = None,
        *,
        datado: bool = False,
        metodo: str = "GET",
        preparar: Callable[[Path], object] | None = None,
        **kwargs_http: Any,
    ) -> ResultadoDownload:
        """Garante o bruto de `url` em `raw/<fonte>/<nome>`; baixa só se ainda não estiver ok no armazém.

        `nome` (padrão: último segmento do caminho da URL) pode ter subpastas, mas não sair de
        `raw/<fonte>/`, e não pode ser um caminho que já pertence a outra URL. Erros de uso viram
        `ValueError` antes de qualquer requisição. Uma falha definitiva de rede vira linha `falha` no
        manifesto e um resultado com `ok=False`; nunca levanta.

        `preparar` transforma o arquivo recém-baixado antes de ele ser registrado (ex.: tirar o PDF dos
        documentos da CVM, `raw.extracao.regravar_zip_sem`): o sha256 e o tamanho do manifesto são os do
        arquivo preparado, o único que fica no disco. Se `preparar` recusar o conteúdo (`ValueError`, como
        `ZipRecusado` de um corpo que não é ZIP), o arquivo é apagado e o download vira linha `falha`.
        """
        momento = self._momento()
        relativo = _caminho_relativo(fonte, url, nome)
        if datado:
            relativo = _datar(relativo, momento)
        dono = self._dono_do_caminho(relativo, outra_que=url)
        if dono is not None:
            raise ValueError(f"{relativo} já pertence a {dono}; use `nome` distinto")
        caminho = self._cfg.raw_dir / relativo

        existente = self._resultado_conferido(url, relativo)
        if existente is not None:
            log.debug("já no armazém: %s", relativo)
            return existente

        try:
            tamanho = self._http.baixar(url, caminho, metodo=metodo, **kwargs_http)
        except ErroHttp as erro:
            log.error("falha ao baixar %s (%s): %s", url, fonte, erro.motivo)
            resultado = ResultadoDownload(
                fonte, url, caminho, "falha", self._carga_id, erro=str(erro), status_http=erro.status
            )
            self._registrar(resultado, momento)
            return resultado
        if preparar is not None:
            try:
                preparar(caminho)
            except ValueError as erro:
                caminho.unlink(missing_ok=True)
                log.error("bruto recusado ao preparar %s (%s): %s", url, fonte, erro)
                resultado = ResultadoDownload(
                    fonte, url, caminho, "falha", self._carga_id, erro=f"bruto recusado ao preparar: {erro}"
                )
                self._registrar(resultado, momento)
                return resultado
            tamanho = caminho.stat().st_size

        resultado = ResultadoDownload(
            fonte, url, caminho, "ok", self._carga_id, _sha256(caminho), tamanho, baixado_agora=True
        )
        self._registrar(resultado, momento)
        log.info("baixado %s -> %s (%d bytes)", url, relativo, tamanho)
        return resultado

    def _momento(self) -> datetime:
        """O agora do relógio do armazém; recusa relógio sem fuso (o dia da cópia datada depende dele)."""
        momento = self._agora()
        if momento.tzinfo is None:
            raise ValueError("o relógio do armazém precisa devolver datetime com fuso")
        return momento

    def extrair(self, resultado: ResultadoDownload) -> list[Path]:
        """Extrai um ZIP do armazém em `data/extraido/<fonte>/<nome sem .zip>/` (refeito a cada chamada)."""
        if not resultado.ok:
            raise ValueError(f"não é possível extrair um download com falha: {resultado.url}")
        return extrair_zip(resultado.caminho, self._destino_extracao(resultado), self._cfg.zip)

    def listar_zip(self, resultado: ResultadoDownload, *caminho: str) -> list[str]:
        """Entradas do ZIP do armazém (ou do ZIP interno em `caminho`), sem extrair (`extracao.listar_zip`)."""
        return listar_zip(self._exigir_ok(resultado), caminho, self._cfg.zip)

    def ler_do_zip(self, resultado: ResultadoDownload, *caminho: str) -> bytes:
        """Uma entrada do ZIP do armazém, em memória e com os limites de `extrair` (`extracao.ler_do_zip`).

        Para ler poucos arquivos de um ZIP grande (ex.: o índice e as demonstrações de um ZIP da CVM, sem as
        DMPL) ou um arquivo dentro de um ZIP interno (`ler_do_zip(r, "x.itr", "InfoFinaDFin.xml")`).
        """
        return ler_do_zip(self._exigir_ok(resultado), caminho, self._cfg.zip)

    def regravar_zip_sem(self, caminho: Path, descartar: Callable[[str], bool]) -> list[str]:
        """`extracao.regravar_zip_sem` com os limites do armazém; para usar como `preparar` de `obter`."""
        return regravar_zip_sem(caminho, descartar, self._cfg.zip)

    @staticmethod
    def _exigir_ok(resultado: ResultadoDownload) -> Path:
        if not resultado.ok:
            raise ValueError(f"não é possível ler um download com falha: {resultado.url}")
        return resultado.caminho

    def descartar_extracao(self, resultado: ResultadoDownload) -> None:
        """Apaga o que `extrair(resultado)` gravou em `data/extraido/` (descartável; o bruto fica)."""
        shutil.rmtree(self._destino_extracao(resultado), ignore_errors=True)

    def _destino_extracao(self, resultado: ResultadoDownload) -> Path:
        relativo = resultado.caminho.relative_to(self._cfg.raw_dir)
        return (self._cfg.extraido_dir / relativo).with_suffix("")

    def manifesto(self, fonte: str | None = None) -> list[LinhaManifesto]:
        """Linhas do manifesto em ordem de download (auditoria e relatório de qualidade)."""
        consulta = f"SELECT {_COLUNAS} FROM downloads"
        parametros: list[Any] = []
        if fonte is not None:
            consulta += " WHERE fonte = ?"
            parametros.append(fonte)
        return self._linhas(consulta + " ORDER BY baixado_em, url", parametros)

    def ok_conferido(
        self, fonte: str, url: str, nome: str | None = None, *, datado: bool = False
    ) -> ResultadoDownload | None:
        """O resultado que `obter(fonte, url, nome)` devolveria sem baixar, ou None se precisaria baixar.

        Recebe os mesmos argumentos de `obter` e monta o caminho pela mesma regra; com `datado=True`, o
        da cópia de hoje (o dia local do relógio do armazém, como em `obter`). Faz a mesma conferência
        de `obter` (tamanho + mtime, sha256 se divergirem; pode renovar `cache_disco`), então um bruto
        apagado ou alterado no disco volta a ser pendente para `Fonte.pendentes`. Nunca baixa.
        Argumentos inválidos levantam `ValueError`, como em `obter`.
        """
        relativo = _caminho_relativo(fonte, url, nome)
        if datado:
            relativo = _datar(relativo, self._momento())
        return self._resultado_conferido(url, relativo)

    def conferir(self, linha: LinhaManifesto) -> ResultadoDownload | None:
        """O bruto do caminho de `linha` (uma linha do `manifesto`), conferido com o disco; None se não vale.

        Usa a última linha `ok` da mesma URL no mesmo caminho (não necessariamente `linha`: um bruto
        baixado de novo depois de apagado tem uma linha mais recente) e faz a mesma conferência de
        `obter`. É como uma fonte confere um bruto que achou no manifesto (ex.: a cópia datada de um dia
        anterior) sem refazer a regra de nome do armazém. Nunca baixa.
        """
        return self._resultado_conferido(linha.url, linha.caminho)

    def ultimos_ok(self, fonte: str | None = None, *, prefixo: str | None = None) -> list[LinhaManifesto]:
        """A última linha `ok` de cada caminho (de `fonte`, e só os caminhos que começam por `prefixo`), em ordem de
        download. Filtra no DuckDB: uma fonte com cópias datadas acumula centenas de milhares de linhas por ano.
        Ainda não conferidas com o disco (use `conferir`)."""
        filtros, parametros = ["status = 'ok'"], []
        if fonte is not None:
            filtros.append("fonte = ?")
            parametros.append(fonte)
        if prefixo is not None:
            filtros.append("starts_with(caminho, ?)")
            parametros.append(prefixo)
        return self._linhas(
            f"SELECT {_COLUNAS} FROM downloads WHERE {' AND '.join(filtros)}"
            " QUALIFY row_number() OVER (PARTITION BY caminho ORDER BY baixado_em DESC) = 1"
            " ORDER BY baixado_em, url",
            parametros,
        )

    def tem_ok(self, fonte: str, url: str, nome: str | None = None, *, datado: bool = False) -> bool:
        """Se `obter(fonte, url, nome, datado=datado)` devolveria o bruto sem baixar (ver `ok_conferido`)."""
        return self.ok_conferido(fonte, url, nome, datado=datado) is not None

    def conferir_integridade(self, fonte: str | None = None) -> list[LinhaManifesto]:
        """Recalcula o sha256 de todo bruto ok e devolve as últimas linhas `ok` que não conferem com o disco.

        Uma linha por caminho (o último download ok dele); arquivo ausente também conta como divergente.
        É a verificação completa que a conferência rápida de `obter` (tamanho + mtime) não faz.
        """
        divergentes = []
        for linha in sorted(self.ultimos_ok(fonte), key=lambda linha: linha.caminho):
            caminho = self._cfg.raw_dir / linha.caminho
            if not caminho.is_file() or _sha256(caminho) != linha.sha256:
                divergentes.append(linha)
        return divergentes

    def _linhas(self, consulta: str, parametros: list[Any]) -> list[LinhaManifesto]:
        return [LinhaManifesto(*linha) for linha in self._db.execute(consulta, parametros).fetchall()]

    def _linhas_do_caminho(self, relativo: str) -> list[LinhaManifesto]:
        """Todas as tentativas registradas em `relativo`. Só `caminho = ?`: o DuckDB só usa o índice ART
        `downloads_caminho` com igualdade numa coluna e sem outros filtros, então quem chama filtra em Python."""
        return self._linhas(f"SELECT {_COLUNAS} FROM downloads WHERE caminho = ?", [relativo])

    def _ultimo_ok(self, url: str, relativo: str) -> LinhaManifesto | None:
        """Último download ok desta URL neste caminho; ainda precisa conferir com o disco."""
        linhas = self._linhas_do_caminho(relativo)
        oks = [linha for linha in linhas if linha.url == url and linha.ok]
        return max(oks, key=lambda linha: linha.baixado_em) if oks else None

    def _resultado_conferido(self, url: str, relativo: str) -> ResultadoDownload | None:
        """O último download ok de `url` em `relativo`, se ainda confere com o disco; senão None.

        É a conferência comum de `obter`, `ok_conferido` e `conferir`. Um bruto registrado que sumiu ou
        mudou no disco gera um aviso (ele volta a ser pendente e é baixado de novo por `obter`).
        """
        linha = self._ultimo_ok(url, relativo)
        if linha is None:
            return None
        if not self._vale_no_disco(linha):
            log.warning("bruto ausente ou alterado no disco: %s", relativo)
            return None
        return ResultadoDownload(
            linha.fonte, url, self._cfg.raw_dir / relativo, "ok", linha.carga_id, linha.sha256, linha.bytes
        )

    def _dono_do_caminho(self, relativo: str, *, outra_que: str) -> str | None:
        """URL diferente de `outra_que` que já tem download ok em `relativo`, se houver."""
        linhas = self._linhas_do_caminho(relativo)
        return next((linha.url for linha in linhas if linha.ok and linha.url != outra_que), None)

    def _vale_no_disco(self, linha: LinhaManifesto) -> bool:
        """Se o arquivo de `linha` confere com o disco; quando conferiu pelo sha256, renova o cache.

        Renovar o cache faz a próxima conferência voltar a ser rápida depois de um mtime novo com o
        mesmo conteúdo (ex.: `data/` copiado para outro disco).
        """
        estado, mtime_ns = self._conferir_com_disco(linha)
        if estado is Conferencia.SHA256 and mtime_ns is not None:
            self._guardar_no_cache(linha.caminho, mtime_ns)
        return estado is not Conferencia.DIVERGE

    def _conferir_com_disco(self, linha: LinhaManifesto) -> _ResultadoConferencia:
        """Compara o arquivo de `linha` com o que ela registrou (só lê; não altera manifesto nem cache).

        Tamanho igual ao manifesto + mtime igual ao de `cache_disco` bastam (`CACHE`); senão decide
        pelo sha256 completo (`SHA256` ou `DIVERGE`). O stat é feito antes de ler o conteúdo: se o
        arquivo mudar durante a leitura, o mtime guardado não casa e a próxima conferência relê.
        """
        caminho = self._cfg.raw_dir / linha.caminho
        try:
            info = caminho.stat()
        except FileNotFoundError:
            return _ResultadoConferencia(Conferencia.DIVERGE, None)
        if not caminho.is_file() or info.st_size != linha.bytes:
            return _ResultadoConferencia(Conferencia.DIVERGE, info.st_mtime_ns)
        cache = self._db.execute("SELECT mtime_ns FROM cache_disco WHERE caminho = ?", [linha.caminho]).fetchone()
        if cache is not None and cache[0] == info.st_mtime_ns:
            return _ResultadoConferencia(Conferencia.CACHE, info.st_mtime_ns)
        estado = Conferencia.SHA256 if _sha256(caminho) == linha.sha256 else Conferencia.DIVERGE
        return _ResultadoConferencia(estado, info.st_mtime_ns)

    def _guardar_no_cache(self, relativo: str, mtime_ns: int) -> None:
        """Upsert do mtime de `relativo` em `cache_disco`."""
        self._db.execute("INSERT OR REPLACE INTO cache_disco (caminho, mtime_ns) VALUES (?, ?)", [relativo, mtime_ns])

    def _registrar(self, resultado: ResultadoDownload, momento: datetime) -> None:
        """Grava `resultado` como linha do manifesto e, se ok, o mtime do arquivo no cache."""
        relativo = resultado.caminho.relative_to(self._cfg.raw_dir).as_posix()
        self._db.execute(
            f"INSERT INTO downloads ({_COLUNAS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                resultado.url,
                momento.astimezone(UTC).replace(tzinfo=None),
                resultado.fonte,
                relativo,
                resultado.sha256,
                resultado.status,
                resultado.bytes,
                resultado.erro,
                resultado.carga_id,
            ],
        )
        if resultado.ok:
            self._guardar_no_cache(relativo, resultado.caminho.stat().st_mtime_ns)


class ManifestoIndisponivel(RuntimeError):
    """O manifesto não pôde ser aberto só para leitura (ex.: uma carga em andamento segura o lock)."""


def ler_manifesto(cfg: Config) -> list[LinhaManifesto]:
    """O manifesto inteiro, em ordem de download, lido sem abrir um `Armazem` (conexão só de leitura).

    É como o relatório de qualidade lê o manifesto fora de uma carga; dentro dela, use `Armazem.manifesto()`
    (a carga já segura o lock de escrita). Sem `mercado.duckdb` ou sem a tabela, a lista é vazia. Arquivo travado
    por outro processo levanta `ManifestoIndisponivel`.
    """
    if not cfg.duckdb_path.is_file():
        return []
    try:
        con = duckdb.connect(str(cfg.duckdb_path), read_only=True)
    except duckdb.Error as erro:
        raise ManifestoIndisponivel(f"{cfg.duckdb_path}: manifesto indisponível para leitura ({erro})") from erro
    try:
        existe = con.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = 'downloads'").fetchone()
        if not existe or not existe[0]:
            return []
        consulta = f"SELECT {_COLUNAS} FROM downloads ORDER BY baixado_em, url"
        return [LinhaManifesto(*linha) for linha in con.execute(consulta).fetchall()]
    finally:
        con.close()


def brutos_vigentes(linhas: Iterable[LinhaManifesto]) -> list[LinhaManifesto]:
    """O último download `ok` de cada caminho (o bruto que as tabelas usam), ordenado por caminho."""
    vigentes: dict[str, LinhaManifesto] = {}
    for linha in linhas:
        if linha.ok:
            atual = vigentes.get(linha.caminho)
            if atual is None or (linha.baixado_em, linha.url) >= (atual.baixado_em, atual.url):
                vigentes[linha.caminho] = linha
    return [vigentes[c] for c in sorted(vigentes)]


def por_fonte(linhas: Iterable[LinhaManifesto]) -> dict[str, list[LinhaManifesto]]:
    """As linhas agrupadas por fonte (fontes em ordem alfabética; dentro de cada uma, a ordem de entrada)."""
    grupos: dict[str, list[LinhaManifesto]] = {}
    for linha in linhas:
        grupos.setdefault(linha.fonte, []).append(linha)
    return dict(sorted(grupos.items()))


def falhas_pendentes(linhas: Iterable[LinhaManifesto]) -> list[LinhaManifesto]:
    """A última tentativa de cada (url, caminho) quando ela falhou: o que ainda não tem bruto (um `ok` depois
    resolve a falha). Ordenadas por (fonte, caminho)."""
    ultimas: dict[tuple[str, str], LinhaManifesto] = {}
    for linha in linhas:
        chave = (linha.url, linha.caminho)
        atual = ultimas.get(chave)
        if atual is None or linha.baixado_em >= atual.baixado_em:
            ultimas[chave] = linha
    return sorted((u for u in ultimas.values() if not u.ok), key=lambda u: (u.fonte, u.caminho, u.url))


def _caminho_relativo(fonte: str, url: str, nome: str | None) -> str:
    """`<fonte>/<nome>` relativo a `data/raw`; `nome` padrão é o último segmento do caminho da URL."""
    if not _FONTE_VALIDA.fullmatch(fonte):
        raise ValueError(f"fonte inválida {fonte!r}: use só [a-z0-9_]")
    if nome is None:
        nome = PurePosixPath(urlsplit(url).path).name
        if not nome:
            raise ValueError(f"a URL {url} não tem nome de arquivo; informe `nome`")
    partes = PurePosixPath(nome).parts
    if not nome or "\\" in nome or nome.startswith("/") or ".." in partes:
        raise ValueError(f"nome inválido {nome!r}: precisa ficar dentro de raw/{fonte}/")
    return f"{fonte}/{nome}"


def _datar(relativo: str, momento: datetime) -> str:
    """Acrescenta ao nome do arquivo a data local (fuso da B3) de `momento`: `x.csv` -> `x_AAAA-MM-DD.csv`."""
    arquivo = PurePosixPath(relativo)
    dia = momento.astimezone(FUSO_B3).date().isoformat()
    return str(arquivo.with_name(f"{arquivo.stem}_{dia}{arquivo.suffix}"))


def _sha256(caminho: Path) -> str:
    with caminho.open("rb") as arquivo:
        return hashlib.file_digest(arquivo, "sha256").hexdigest()
