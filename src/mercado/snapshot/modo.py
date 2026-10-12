"""O modo do Snapshot (PRD F2): nomeado ou anonimizado, escolhido uma vez (por Rodada ou por Snapshot isolado) e
carregado como um objeto, para que os caminhos compartilhados (a Decisão da Rodada, `analista.isolada.contexto_de_d`,
`snapshot.isolado.snapshot_isolado`) não perguntem em que modo estão.

Duas camadas, como em `snapshot.anonimizar`:

- `Modo` (`Nomeado` ou `Anonimizado`, um por Rodada): `copia` (a `vault.materializar.PoliticaCopia`: a cópia do
  Vault do anonimizado não tem Casos nem as datas do materializador, RF-07), o `sufixo` do id da Rodada, a
  `semente` gravada no `rodada.yaml` e `gerar(d, base, conta, schema, destino)`, que grava o Snapshot de D e devolve
  o `SnapshotDeD`;
- `SnapshotDeD` (`SnapshotNomeado` ou `SnapshotAnonimizado`, um por Data de decisão): o manifesto e o que depende
  do modo depois de gerado: o scanner do Snapshot (`escanear`: no nomeado, as datas conhecidas em D, calculadas com a
  base ainda aberta; no anonimizado, nenhuma data absoluta, ticker ou denominação real) e o da cópia do Vault do
  workspace (`escanear_vault`: no nomeado nada, porque a guarda de `vault.materializar` já confere as notas ocultas;
  no anonimizado, tickers e denominações, sem as datas: ver `vault.materializar`), a Data de decisão como o analista
  a lê (`rotulo_d`: a data ou `P0`), o mapa de D gravado fora do workspace (`gravar_mapa`: nada no nomeado) e
  `com_mapa(fabrica)`, que aplica `fabrica` ao `MapaAnonimo` de D (nulo no nomeado): é por aí que a camada do
  analista monta o `Desanonimizador` sem que este pacote dependa dela.

`modo_de(semente, tickers)` é o único lugar que decide o modo a partir de uma semente (nula = nomeado), e
`semente_do_pedido(anonimizado, semente)` o único que vai de um pedido (Rodada ou `mercado analista snapshot`) à
semente: nula no nomeado (`SementeSemAnonimizado` se veio uma), a dada ou uma sorteada no anonimizado.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import ClassVar, TypeVar

from mercado.arquivos import gravar_atomico, texto_json
from mercado.pit.base_em import BaseEm
from mercado.snapshot.anonimizar import Anonimizador, MapaAnonimo, sortear_semente
from mercado.snapshot.conhecidas import datas_conhecidas_em_d
from mercado.snapshot.conta import ContaView
from mercado.snapshot.gerar import gerar_snapshot, gerar_snapshot_anonimizado
from mercado.snapshot.manifesto import Manifesto
from mercado.snapshot.vazamento import SEM_DATAS, DataFutura, DatasFuturas, Ocorrencia, escanear
from mercado.vault.materializar import COM_CASOS, SEM_CASOS, PoliticaCopia

ROTULO_D_ANONIMIZADO = "P0"
"""A Data de decisão no prompt do analista no modo anonimizado (o Snapshot conta os pregões a partir dela)."""

T = TypeVar("T")


@dataclass(frozen=True)
class SnapshotNomeado:
    """O Snapshot nomeado de D já gravado (ver o módulo)."""

    d: date
    manifesto: Manifesto
    conhecidas: tuple[DataFutura, ...]
    """As datas posteriores a D conhecidas em D (as que o scanner aceita, nos locais delas)."""

    @property
    def rotulo_d(self) -> str:
        return self.d.isoformat()

    def escanear(self, pasta: Path, *, notas_ocultas: Iterable[str]) -> list[Ocorrencia]:
        return escanear(pasta, self.d, notas_ocultas=notas_ocultas, datas=DatasFuturas(self.conhecidas))

    def escanear_vault(self, pasta: Path) -> list[Ocorrencia]:
        del pasta  # a guarda de `materializar` já confere a cópia nomeada (notas ocultas)
        return []

    def gravar_mapa(self, arquivo: Path) -> Path | None:
        del arquivo
        return None

    def com_mapa(self, fabrica: Callable[[MapaAnonimo], T]) -> T | None:
        del fabrica
        return None


@dataclass(frozen=True)
class SnapshotAnonimizado:
    """O Snapshot anonimizado de D já gravado e o `MapaAnonimo` de D (que fica fora do workspace)."""

    d: date
    manifesto: Manifesto
    mapa: MapaAnonimo

    rotulo_d: ClassVar[str] = ROTULO_D_ANONIMIZADO

    def escanear(self, pasta: Path, *, notas_ocultas: Iterable[str]) -> list[Ocorrencia]:
        return escanear(pasta, self.d, notas_ocultas=notas_ocultas, datas=self.mapa.proibidos())

    def escanear_vault(self, pasta: Path) -> list[Ocorrencia]:
        """Tickers e denominações reais na cópia do Vault; as datas ficam fora (ver `vault.materializar` e a
        pendência do vazamento de época pela cópia)."""
        return escanear(pasta, self.d, datas=self.mapa.proibidos(datas=SEM_DATAS))

    def gravar_mapa(self, arquivo: Path) -> Path | None:
        gravar_atomico(arquivo, texto_json(self.mapa.para_json()))
        return arquivo

    def com_mapa(self, fabrica: Callable[[MapaAnonimo], T]) -> T | None:
        return fabrica(self.mapa)


SnapshotDeD = SnapshotNomeado | SnapshotAnonimizado


@dataclass(frozen=True)
class Nomeado:
    """O modo nomeado (ver o módulo)."""

    anonimizado: ClassVar[bool] = False
    copia: ClassVar[PoliticaCopia] = COM_CASOS
    sufixo: ClassVar[str] = ""
    semente: ClassVar[None] = None

    def gerar(self, d: date, base: BaseEm, conta: ContaView, schema: str, destino: Path) -> SnapshotNomeado:
        """`snapshot.gerar.gerar_snapshot` e as datas conhecidas em D (com a mesma `base`, ainda aberta)."""
        manifesto = gerar_snapshot(d, base, conta, schema, destino)
        return SnapshotNomeado(d, manifesto, tuple(datas_conhecidas_em_d(base, d)))


@dataclass(frozen=True)
class Anonimizado:
    """O modo anonimizado, com os códigos estáveis da Rodada (ver o módulo)."""

    anon: Anonimizador

    anonimizado: ClassVar[bool] = True
    copia: ClassVar[PoliticaCopia] = SEM_CASOS
    sufixo: ClassVar[str] = "-anon"

    @property
    def semente(self) -> int:
        return self.anon.semente

    def gerar(self, d: date, base: BaseEm, conta: ContaView, schema: str, destino: Path) -> SnapshotAnonimizado:
        """`snapshot.gerar.gerar_snapshot_anonimizado` com o `Anonimizador` da Rodada."""
        manifesto, mapa = gerar_snapshot_anonimizado(d, base, conta, schema, destino, self.anon)
        return SnapshotAnonimizado(d, manifesto, mapa)


Modo = Nomeado | Anonimizado
NOMEADO = Nomeado()


def modo_de(semente: int | None, tickers: Sequence[str]) -> Modo:
    """O modo de uma semente: nula, o nomeado; senão, o anonimizado com os códigos de `tickers` pela semente."""
    return NOMEADO if semente is None else Anonimizado(Anonimizador(semente, tuple(tickers)))


class SementeSemAnonimizado(ValueError):
    """Uma semente pedida fora do modo anonimizado (os códigos só existem lá)."""


def semente_do_pedido(anonimizado: bool, semente: int | None) -> int | None:
    """A semente do modo de um pedido (ver o módulo): nula no nomeado; no anonimizado, `semente` ou uma sorteada
    agora. `SementeSemAnonimizado` para `semente` sem `anonimizado`."""
    if not anonimizado:
        if semente is not None:
            raise SementeSemAnonimizado("semente só vale no modo anonimizado")
        return None
    return semente if semente is not None else sortear_semente()
