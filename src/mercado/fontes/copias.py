"""Qual cópia do armazém vale: `copias_que_valem` (genérico) e as consultas anuais com releitura do BCB.

`copias_que_valem` escolhe, para cada consulta lógica de uma fonte, a primeira cópia (numa ordem de
preferência) que está no disco e é válida. É a escolha única das fontes macro: BCB (consulta = chave e
ano), IBGE (consulta = pedido), Tesouro (uma consulta só) e ANBIMA (consulta = Dt_Ref).

Consultas anuais com releitura (BCB SGS e Focus): anos fechados numa cópia só, janela aberta datada.

A techspec pede que as séries do BCB sejam relidas nos últimos 60 dias a cada atualização (o BCB corrige
valores recentes e o IPCA de dezembro sai em janeiro). Cada consulta da fonte (uma série SGS, um endpoint
do Focus) é dividida por ano:

- ano fechado: anterior ao ano de `ate − JANELA_RELEITURA`; uma cópia só, sem data, imutável
  (`<chave>/<ano>.json`). Nenhum valor dele muda depois de 60 dias do fim do ano;
- janela aberta: do ano de `ate − JANELA_RELEITURA` até o ano de `ate` (no máximo dois anos, dentro do
  limite de 10 anos do SGS para séries diárias); cópia datada a cada carga
  (`<chave>/<inicio>-<fim>_AAAA-MM-DD.json`).

De cada (chave, ano) vale a cópia do ano fechado; sem ela, a cópia aberta mais recente que cobre o ano.
Cópia que sumiu do disco ou está fora do formato é pulada; sem nenhuma válida, vale a primeira no disco
(a normalização registra o erro e a carga não regrava a tabela).

Ano fechado com a cópia única `ok` mas fora do formato (HTML, truncada) é pedido de novo como cópia datada
(`<chave>/<ano>-<ano>_AAAA-MM-DD.json`, a mesma regra da ANBIMA): a ruim fica no disco, e a datada, baixada
depois de o ano fechar, vale no lugar dela (`Copia.definitiva`). Uma por carga diária: a de hoje já pedida
espera a próxima carga.
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from collections.abc import Callable, Collection, Hashable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from mercado.fontes import ItemDownload
from mercado.fontes.formato_macro import ErroFormatoMacro
from mercado.raw.armazem import Armazem, LinhaManifesto, ResultadoDownload

log = logging.getLogger(__name__)

JANELA_RELEITURA = timedelta(days=60)


@dataclass(frozen=True)
class Janela:
    """Anos `inicio..fim` de uma consulta: fechada (um ano, cópia única) ou aberta (cópia datada)."""

    inicio: int
    fim: int
    aberta: bool

    def nome(self, chave: str) -> str:
        """Nome pedido ao armazém (a cópia aberta ganha a data no nome pelo próprio armazém)."""
        return f"{chave}/{self.inicio}-{self.fim}.json" if self.aberta else f"{chave}/{self.inicio}.json"


def janelas(desde: date, ate: date) -> list[Janela]:
    """Anos fechados de `desde` até antes do corte e a janela aberta do corte até o ano de `ate`."""
    if ate < desde:
        raise ValueError(f"ate ({ate}) antes de desde ({desde})")
    corte = max((ate - JANELA_RELEITURA).year, desde.year)
    return [Janela(ano, ano, aberta=False) for ano in range(desde.year, corte)] + [Janela(corte, ate.year, aberta=True)]


@dataclass(frozen=True, order=True)
class Copia:
    """Uma cópia no armazém: a de um ano fechado (`dia` None) ou a da janela aberta baixada em `dia`."""

    chave: str
    inicio: int
    fim: int
    dia: date | None = None

    def cobre(self, ano: int) -> bool:
        return self.inicio <= ano <= self.fim

    def definitiva(self, ano: int) -> bool:
        """Se os valores de `ano` nesta cópia não mudam mais: a do ano fechado, ou uma datada baixada depois
        de `ano` fechar (`janelas`), como a que repõe um ano fechado ilegível."""
        return self.dia is None or (self.dia - JANELA_RELEITURA).year > ano

    @property
    def prioridade(self) -> tuple[bool, int]:
        """Ordem de preferência: a do ano fechado primeiro, depois as abertas da mais nova para a mais antiga."""
        return (self.dia is not None, -(self.dia or date.min).toordinal())

    @classmethod
    def do_caminho(cls, fonte: str, caminho: str) -> Copia | None:
        """`bcb/sgs/12/2024.json` -> (sgs/12, 2024); `.../2025-2026_2026-02-01.json` -> cópia aberta de 01/02."""
        casamento = re.fullmatch(
            rf"{re.escape(fonte)}/(.+)/(\d{{4}})(?:-(\d{{4}})_(\d{{4}}-\d{{2}}-\d{{2}}))?\.json", caminho
        )
        if casamento is None:
            return None
        chave, inicio, fim, dia = casamento.groups()
        if (fim is None) != (dia is None):
            return None
        return cls(chave, int(inicio), int(fim or inicio), date.fromisoformat(dia) if dia else None)


@dataclass(frozen=True, order=True)
class AnoDaConsulta:
    """Um ano de uma consulta anual (`sgs/12`, 2024) e a cópia que vale para ele (a fonte normaliza essa
    cópia). Igualdade, hash e ordem só por (chave, ano): a cópia é o valor escolhido, não a identidade."""

    chave: str
    ano: int
    copia: Copia = field(compare=False)


def pendentes_anuais(
    armazem: Armazem,
    fonte: str,
    chaves: Collection[str],
    desde: date,
    ate: date,
    url: Callable[[str, Janela], str],
    valida: Callable[[ResultadoDownload, Copia], object],
) -> list[ItemDownload]:
    """O que baixar de cada chave (`url(chave, janela)`): ano fechado sem cópia, ano fechado sem cópia
    definitiva válida (a única é ilegível: cópia datada, uma por dia) e a janela aberta sem a cópia de hoje.
    `valida` é a mesma de `anos_que_valem`."""
    validos = anos_que_valem(armazem, fonte, chaves, desde, valida, reserva=False)
    definitivos = {(c.chave, c.ano) for c in validos if c.copia.definitiva(c.ano)}
    itens = []
    for chave in chaves:
        for janela in janelas(desde, ate):
            endereco, nome, datado = url(chave, janela), janela.nome(chave), janela.aberta
            if not datado and armazem.tem_ok(fonte, endereco, nome):
                if (chave, janela.inicio) in definitivos:
                    continue
                # ok mas ilegível: cópia datada do ano fechado (`<chave>/<ano>-<ano>_<dia>.json`)
                nome, datado = Janela(janela.inicio, janela.fim, aberta=True).nome(chave), True
            if not armazem.tem_ok(fonte, endereco, nome, datado=datado):
                itens.append(ItemDownload(fonte, endereco, nome, datado=datado))
    return itens


def anos_que_valem(
    armazem: Armazem,
    fonte: str,
    chaves: Collection[str],
    desde: date,
    valida: Callable[[ResultadoDownload, Copia], object],
    *,
    reserva: bool = True,
) -> dict[AnoDaConsulta, ResultadoDownload]:
    """A cópia que vale de cada (chave, ano) com cópias no manifesto de `fonte`, desde o ano de `desde`; a
    mesma cópia aberta pode valer para os dois anos que cobre. A chave do resultado leva a cópia escolhida.
    `reserva` como em `copias_que_valem` (sem ela, só cópias válidas)."""

    def consultas(copia: Copia) -> list[tuple[str, int]]:
        if copia.chave not in chaves:
            return []
        return [(copia.chave, ano) for ano in range(max(copia.inicio, desde.year), copia.fim + 1)]

    escolhidas = copias_que_valem(
        armazem,
        fonte,
        do_caminho=lambda caminho: Copia.do_caminho(fonte, caminho),
        consultas=consultas,
        preferencia=lambda copia: copia.prioridade,
        valida=valida,
        reserva=reserva,
    )
    return {AnoDaConsulta(chave, ano, copia): bruto for (chave, ano), (copia, bruto) in escolhidas.items()}


# --- conteúdo lido uma vez -------------------------------------------------------------------------


class Lidos[V]:
    """O conteúdo já interpretado de cada bruto, por (caminho, sha256): a validação de `copias_que_valem`
    interpreta, e a normalização reusa em vez de ler e interpretar o arquivo de novo (o CSV do Tesouro tem
    ~15 MB; o calendário do IBGE é usado pelo SIDRA e pelo IPCA do SGS). Só guarda o que foi interpretado
    sem erro: a cópia de reserva (inválida) volta a levantar na normalização. Um bruto alterado no disco
    tem outro sha256 (o armazém confere antes) e é interpretado de novo; por isso só aceita bruto com
    sha256 (todo bruto ok conferido tem). Vive o tempo da instância da fonte
    (hoje um `FontesMacro` por carga); uma instância longa acumularia uma entrada por cópia validada."""

    def __init__(self) -> None:
        self._por_bruto: dict[tuple[Path, str], V] = {}

    def ler(self, bruto: ResultadoDownload, interpretar: Callable[[bytes], V]) -> V:
        if bruto.sha256 is None:
            raise ValueError(f"bruto sem sha256 (não é um ok conferido): {bruto.caminho}")
        chave = (bruto.caminho, bruto.sha256)
        if chave not in self._por_bruto:
            self._por_bruto[chave] = interpretar(bruto.caminho.read_bytes())
        return self._por_bruto[chave]


# --- cópia que vale (genérico) ---------------------------------------------------------------------


def copias_que_valem[K: Hashable, C: Hashable](
    armazem: Armazem,
    fonte: str,
    *,
    do_caminho: Callable[[str], K | None],
    consultas: Callable[[K], Iterable[C]],
    preferencia: Callable[[K], Any],
    valida: Callable[[ResultadoDownload, K], object],
    reserva: bool = True,
) -> dict[C, tuple[K, ResultadoDownload]]:
    """A cópia que vale de cada consulta lógica de `fonte`, com o bruto conferido com o disco.

    Cada linha ok do manifesto vira uma cópia `K` (`do_caminho`; None = não é desta fonte/consulta), que
    concorre em cada consulta `C` que cobre (`consultas`; uma cópia pode cobrir várias, ou nenhuma). Vale a
    primeira na ordem de `preferencia` (menor primeiro) que está no disco e passa em `valida` (recebe o bruto
    já conferido, levanta `ErroFormatoMacro` e pode guardar o que interpretou em `Lidos`); cada cópia é
    conferida e validada uma vez só, e só até achar a boa. Sem nenhuma válida, com `reserva`, vale a
    primeira no disco (a normalização registra o erro e a carga não regrava a tabela); sem `reserva`, a
    consulta fica de fora. Indexado pela consulta: uma cópia por consulta.
    """
    linhas: dict[K, LinhaManifesto] = {}
    por_consulta: dict[C, list[K]] = defaultdict(list)
    for linha in armazem.manifesto(fonte):
        copia = do_caminho(linha.caminho) if linha.ok else None
        if copia is None or copia in linhas:
            continue  # `conferir` usa a última linha ok do caminho: uma linha por cópia basta
        linhas[copia] = linha
        for consulta in consultas(copia):
            por_consulta[consulta].append(copia)
    conferidor = _Conferidor(armazem, fonte, linhas, valida, reserva=reserva)
    escolhidas: dict[C, tuple[K, ResultadoDownload]] = {}
    for consulta, copias in por_consulta.items():
        escolhida = conferidor.primeira_valida(sorted(copias, key=preferencia))
        if escolhida is not None:
            escolhidas[consulta] = escolhida
    return escolhidas


class _Conferidor[K: Hashable]:
    """Escolhe, entre cópias do manifesto, a primeira no disco e válida; cada cópia é conferida e validada
    uma vez só (a mesma cópia pode concorrer em várias consultas)."""

    def __init__(
        self,
        armazem: Armazem,
        fonte: str,
        linhas: Mapping[K, LinhaManifesto],
        valida: Callable[[ResultadoDownload, K], object],
        *,
        reserva: bool,
    ):
        self._armazem = armazem
        self._fonte = fonte
        self._linhas = linhas
        self._valida = valida
        self._reserva = reserva
        self._avaliadas: dict[K, tuple[ResultadoDownload | None, bool]] = {}

    def primeira_valida(self, ordem: Iterable[K]) -> tuple[K, ResultadoDownload] | None:
        """A primeira cópia de `ordem` no disco e válida; sem nenhuma válida, a primeira no disco (se
        `reserva`); None se nenhuma serve."""
        reserva: tuple[K, ResultadoDownload] | None = None
        for copia in ordem:
            bruto, valida = self._avaliar(copia)
            if bruto is None:
                continue  # o armazém já avisou que o bruto sumiu ou mudou no disco
            if valida:
                return copia, bruto
            reserva = reserva or (copia, bruto)
        return reserva if self._reserva else None

    def _avaliar(self, copia: K) -> tuple[ResultadoDownload | None, bool]:
        if copia not in self._avaliadas:
            bruto = self._armazem.conferir(self._linhas[copia])
            valida = False
            if bruto is not None:
                try:
                    self._valida(bruto, copia)
                    valida = True
                except ErroFormatoMacro as erro:
                    log.warning("%s: cópia inválida pulada: %s", self._fonte, erro)
            self._avaliadas[copia] = (bruto, valida)
        return self._avaliadas[copia]
