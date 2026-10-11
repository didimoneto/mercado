"""Cliente HTTP educado com as fontes: timeout, retry com backoff exponencial + jitter e limite por host.

Falhas transitórias (timeout, erro de rede, quebra de protocolo do servidor, 408, 429, 5xx) são
repetidas até `tentativas`. Qualquer outra resposta não-2xx e os erros de programação/configuração
(protocolo não suportado, requisição malformada, proxy) são permanentes e falham na hora. Toda falha
final vira `ErroHttp`.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from mercado.config import HttpConfig

log = logging.getLogger(__name__)

_STATUS_TRANSITORIOS = frozenset({408, 429})
_TAMANHO_BLOCO = 1024 * 1024


class ErroHttp(Exception):
    """Falha definitiva de uma requisição (permanente, ou transitória depois de esgotar as tentativas)."""

    def __init__(self, url: str, motivo: str, status: int | None = None):
        super().__init__(f"{url}: {motivo}")
        self.url = url
        self.motivo = motivo
        self.status = status


class _RespostaTransitoria(Exception):
    def __init__(self, status: int):
        super().__init__(f"HTTP {status}")
        self.status = status


_ERROS_TRANSITORIOS = (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError, _RespostaTransitoria)


def resposta_definitiva(status: int | None) -> bool:
    """Se uma falha com este status HTTP (`ErroHttp.status`) foi uma resposta definitiva do servidor (4xx fora de
    408/429, ou 2xx sem corpo): o servidor respondeu que o arquivo não está lá. None (rede, timeout), 5xx, 408 e 429
    são falhas sem resposta: não dá para saber se o arquivo existe."""
    return status is not None and status < 500 and status not in _STATUS_TRANSITORIOS


def _transitoria(erro: BaseException) -> bool:
    return isinstance(erro, _ERROS_TRANSITORIOS)


class LimitadorPorHost:
    """Garante um intervalo mínimo entre requisições ao mesmo host (seguro entre threads).

    A trava só protege a reserva do horário; a espera acontece fora dela, então quem aguarda um host
    lento não bloqueia requisições a outros hosts.
    """

    def __init__(
        self,
        intervalo_para: Callable[[str], float],
        *,
        relogio: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
    ):
        self._intervalo_para = intervalo_para
        self._relogio = relogio
        self._dormir = dormir
        self._proxima: dict[str, float] = {}
        self._trava = threading.Lock()

    def aguardar(self, host: str) -> None:
        with self._trava:
            agora = self._relogio()
            inicio = max(agora, self._proxima.get(host, agora))
            self._proxima[host] = inicio + self._intervalo_para(host)
        if inicio > agora:
            self._dormir(inicio - agora)


class Http:
    """Cliente único para todas as fontes. Use como context manager ou chame `fechar()`."""

    def __init__(
        self,
        cfg: HttpConfig,
        *,
        transporte: httpx.BaseTransport | None = None,
        dormir: Callable[[float], None] = time.sleep,
        relogio: Callable[[], float] = time.monotonic,
    ):
        self._cfg = cfg
        self._dormir = dormir
        self._limitador = LimitadorPorHost(cfg.intervalo_para, relogio=relogio, dormir=dormir)
        self._cliente = httpx.Client(
            timeout=cfg.timeout_s,
            headers={"User-Agent": cfg.user_agent},
            follow_redirects=True,
            transport=transporte,
        )

    def __enter__(self) -> Http:
        return self

    def __exit__(self, *_: object) -> None:
        self.fechar()

    def fechar(self) -> None:
        self._cliente.close()

    def requisitar(self, metodo: str, url: str, **kwargs: Any) -> httpx.Response:
        """Faz a requisição com retry e devolve a resposta 2xx com o corpo já lido."""

        def tentativa() -> httpx.Response:
            resposta = self._cliente.request(metodo, url, **kwargs)
            self._verificar_status(url, resposta)
            return resposta

        return self._com_retry(url, tentativa)

    def baixar(self, url: str, destino: Path, *, metodo: str = "GET", aceita_vazio: bool = True, **kwargs: Any) -> int:
        """Grava o corpo em `destino` de forma atômica (arquivo `.parcial` + rename) e devolve os bytes.

        Cada tentativa recomeça do zero; em falha definitiva nada fica em `destino`. Com
        `aceita_vazio=False`, um 2xx sem corpo é falha definitiva (a fonte sabe que ali sempre há conteúdo).
        """
        destino.parent.mkdir(parents=True, exist_ok=True)
        parcial = destino.with_name(destino.name + ".parcial")

        def tentativa() -> int:
            with self._cliente.stream(metodo, url, **kwargs) as resposta:
                self._verificar_status(url, resposta)
                total = 0
                with parcial.open("wb") as arquivo:
                    for bloco in resposta.iter_bytes(_TAMANHO_BLOCO):
                        arquivo.write(bloco)
                        total += len(bloco)
            if not total and not aceita_vazio:
                raise ErroHttp(url, "resposta sem corpo (permanente)", resposta.status_code)
            os.replace(parcial, destino)
            return total

        try:
            return self._com_retry(url, tentativa)
        finally:
            parcial.unlink(missing_ok=True)

    def _com_retry[T](self, url: str, tentativa: Callable[[], T]) -> T:
        host = urlsplit(url).hostname or ""
        retentador = Retrying(
            stop=stop_after_attempt(self._cfg.tentativas),
            wait=wait_exponential_jitter(
                multiplier=self._cfg.backoff_base_s,
                max=self._cfg.backoff_max_s,
                jitter=self._cfg.backoff_base_s,
            ),
            retry=retry_if_exception(_transitoria),
            sleep=self._dormir,
            before_sleep=lambda estado: log.warning(
                "tentativa %d falhou para %s: %s",
                estado.attempt_number,
                url,
                estado.outcome.exception() if estado.outcome else None,
            ),
            reraise=True,
        )

        def passo() -> T:
            self._limitador.aguardar(host)
            log.debug("%s (tentativa %d)", url, retentador.statistics["attempt_number"])
            return tentativa()

        try:
            return retentador(passo)
        except _RespostaTransitoria as erro:
            raise ErroHttp(url, f"HTTP {erro.status} após {self._cfg.tentativas} tentativas", erro.status) from erro
        except httpx.RequestError as erro:
            feitas = retentador.statistics["attempt_number"]
            raise ErroHttp(url, f"{type(erro).__name__}: {erro} após {feitas} tentativa(s)") from erro

    @staticmethod
    def _verificar_status(url: str, resposta: httpx.Response) -> None:
        status = resposta.status_code
        if 200 <= status < 300:
            return
        if status >= 500 or status in _STATUS_TRANSITORIOS:
            raise _RespostaTransitoria(status)
        raise ErroHttp(url, f"HTTP {status} (permanente)", status)
