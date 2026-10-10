"""Progresso do núcleo v1 do Vault (PRD, "Objetivos"; Tarefa 7.0): ~150 notas aprovadas, cada área com ao menos
`MIN_NOTAS_POR_AREA` notas e um mapa de conteúdo que linka todas elas.

`progresso(vault)` conta, no Vault aprovado (sem o staging), as notas `aprovada` por área (conceito, regra e
setor com o campo `area`), os Casos e o total (toda nota aprovada que não é mapa, Lição nem Diário) e aponta o que
falta: área abaixo do mínimo, mapa ausente (de uma área ou o `mapa-casos`), nota aprovada que o mapa da área (ou o
`mapa-casos`) não linka, nota fora do staging sem `status: aprovada` e frontmatter inválido. A integridade
(`mercado vault integridade`) e o Banco de perguntas são conferidos à parte; esta função só mede a cobertura.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from mercado.vault.incorporar import PASTA_DO_TIPO
from mercado.vault.nota import Nota
from mercado.vault.schema import AREAS, Caso, Conceito, FrontmatterInvalido, ModeloNota, Regra, Setor, validar_nota

META_NOTAS = 150
"""Notas aprovadas do núcleo v1 (PRD: "~150 notas aprovadas")."""
MIN_NOTAS_POR_AREA = 8
"""Notas aprovadas exigidas em cada uma das 12 áreas."""

_DE_AREA = (Conceito, Regra, Setor)
_NAO_CONTAM = ("moc", "licao", "diario")
PASTA_CASOS = PASTA_DO_TIPO["caso"]
"""Pasta dos Casos; o mapa deles é o `mapa-casos`."""


@dataclass(frozen=True)
class ProgressoArea:
    """Uma área do núcleo (ou os Casos): notas aprovadas, o mapa de conteúdo e o que falta."""

    area: str
    """A área do núcleo, ou `PASTA_CASOS`."""
    rotulo: str
    """Como a lista aparece nas faltas (`área <area>` ou `casos`)."""
    notas: tuple[str, ...]
    """Notas aprovadas da área (conceito, regra e setor com esta `area`; ou os Casos), em ordem alfabética."""
    fora_do_mapa: tuple[str, ...]
    """Notas de `notas` que o `mapa-<area>` não linka (todas, se o mapa não existe)."""
    tem_mapa: bool
    minimo: int
    """Notas aprovadas exigidas (`MIN_NOTAS_POR_AREA` nas áreas; os Casos não têm mínimo próprio)."""

    @property
    def mapa(self) -> str:
        return f"mapa-{self.area}"

    def faltas(self) -> list[str]:
        """O que falta nesta lista, uma linha por falta (vazio = completa)."""
        faltas: list[str] = []
        if not self.tem_mapa:
            faltas.append(f"{self.rotulo}: sem {self.mapa}")
        if len(self.notas) < self.minimo:
            faltas.append(f"{self.rotulo}: {len(self.notas)} de {self.minimo} notas aprovadas")
        if self.tem_mapa and self.fora_do_mapa:
            faltas.append(f"{self.rotulo}: fora do {self.mapa}: {', '.join(self.fora_do_mapa)}")
        return faltas

    @property
    def completa(self) -> bool:
        return not self.faltas()


@dataclass(frozen=True)
class Progresso:
    areas: tuple[ProgressoArea, ...]
    casos: ProgressoArea
    total: int
    """Notas aprovadas que contam para a meta (todas menos mapas, Lições e Diários)."""
    nao_aprovadas: tuple[str, ...]
    """Notas fora do staging com status diferente de `aprovada` (não deveriam existir depois do `aprovar`)."""
    invalidas: tuple[str, ...]

    def faltas(self) -> list[str]:
        """O que ainda separa o Vault da meta do núcleo v1, uma linha por falta (vazio = meta atingida)."""
        faltas: list[str] = []
        if self.total < META_NOTAS:
            faltas.append(f"{self.total} de {META_NOTAS} notas aprovadas")
        for lista in (*self.areas, self.casos):
            faltas.extend(lista.faltas())
        if self.nao_aprovadas:
            faltas.append(f"notas fora do staging sem status aprovada: {', '.join(self.nao_aprovadas)}")
        if self.invalidas:
            faltas.append(f"notas com frontmatter inválido: {', '.join(self.invalidas)}")
        return faltas

    @property
    def meta_atingida(self) -> bool:
        return not self.faltas()


def _medir(vault: Mapping[str, Nota], area: str, rotulo: str, notas: tuple[str, ...], minimo: int) -> ProgressoArea:
    mapa = vault.get(f"mapa-{area}")
    linkadas = set() if mapa is None else {lk.nome for lk in mapa.links}
    fora = tuple(n for n in notas if n not in linkadas)
    return ProgressoArea(area, rotulo, notas, fora, mapa is not None, minimo)


def progresso(vault: Mapping[str, Nota]) -> Progresso:
    """Mede o Vault (de `carregar_vault`, sem staging) contra a meta do núcleo v1."""
    metas: dict[str, ModeloNota] = {}
    invalidas: list[str] = []
    for nome, nota in vault.items():
        try:
            metas[nome] = validar_nota(nota)
        except FrontmatterInvalido:
            invalidas.append(nome)
    aprovadas = {n: m for n, m in metas.items() if m.status == "aprovada"}
    nao_aprovadas = sorted(n for n, m in metas.items() if m.status != "aprovada" and m.tipo != "diario")
    areas = tuple(
        _medir(
            vault,
            area,
            f"área {area}",
            tuple(sorted(n for n, m in aprovadas.items() if isinstance(m, _DE_AREA) and m.area == area)),
            MIN_NOTAS_POR_AREA,
        )
        for area in AREAS
    )
    casos = tuple(sorted(n for n, m in aprovadas.items() if isinstance(m, Caso)))
    return Progresso(
        areas=areas,
        casos=_medir(vault, PASTA_CASOS, PASTA_CASOS, casos, 0),
        total=sum(1 for m in aprovadas.values() if m.tipo not in _NAO_CONTAM),
        nao_aprovadas=tuple(nao_aprovadas),
        invalidas=tuple(sorted(invalidas)),
    )
