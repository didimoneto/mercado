"""Armazém real sobre um servidor HTTP falso (respostas fixas por URL), para testar fontes sem rede."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from mercado.config import Config, HttpConfig, carregar_config
from mercado.raw.armazem import Armazem
from mercado.raw.http import Http


class Relogio:
    """Relógio do armazém: avança 1 s a cada leitura; `atual` pode ser mudado pelo teste (ex.: outro dia)."""

    def __init__(self, inicio: datetime = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)) -> None:
        self.atual = inicio

    def __call__(self) -> datetime:
        self.atual += timedelta(seconds=1)
        return self.atual


@dataclass
class Servidor:
    """Responde 200 com o corpo cadastrado para a URL (404 se não houver); `pedidos` guarda as URLs pedidas.

    POST de formulário: o corpo vem de `formularios[(url, corpo do formulário)]` (ex.: `Dt_Ref=...`), e
    `pedidos` guarda `"<url> <corpo>"`.
    """

    respostas: dict[str, bytes | Callable[[], bytes]] = field(default_factory=dict)
    pedidos: list[str] = field(default_factory=list)
    formularios: dict[tuple[str, str], bytes | Callable[[], bytes]] = field(default_factory=dict)

    def __call__(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if req.method == "POST":
            formulario = req.read().decode()
            self.pedidos.append(f"{url} {formulario}")
            corpo_post = self.formularios.get((url, formulario))
            if corpo_post is None:
                return httpx.Response(404)
            return httpx.Response(200, content=corpo_post() if callable(corpo_post) else corpo_post)
        self.pedidos.append(url)
        corpo = self.respostas.get(url)
        if corpo is None:
            return httpx.Response(404)
        return httpx.Response(200, content=corpo() if callable(corpo) else corpo)


@dataclass
class Montado:
    armazem: Armazem
    servidor: Servidor
    relogio: Relogio
    cfg: Config


@contextmanager
def armazem_falso(
    data_dir: Path, respostas: Mapping[str, bytes | Callable[[], bytes]] | None = None, *, carga_id: str = "c1"
) -> Iterator[Montado]:
    servidor = Servidor(dict(respostas or {}))
    relogio = Relogio()
    cfg = carregar_config(data_dir=data_dir)
    http = Http(
        HttpConfig(tentativas=1, backoff_base_s=0, backoff_max_s=0, intervalo_padrao_s=0),
        transporte=httpx.MockTransport(servidor),
        dormir=lambda s: None,
    )
    armazem = Armazem(cfg, http, carga_id=carga_id, agora=relogio)
    try:
        yield Montado(armazem, servidor, relogio, cfg)
    finally:
        armazem.fechar()
        http.fechar()
