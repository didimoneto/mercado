"""Listas de tópicos por área (RF-07): `knowledge/_config/topicos.yaml`.

Cada uma das 12 áreas do núcleo tem uma lista de tópicos que o usuário aprova **antes** do primeiro Lote de
curadoria da área; os Casos históricos têm uma lista própria, pedida num Lote separado (Tarefa 7.0). Um tópico é
uma nota futura: o nome (kebab-case, o nome da nota que o curador deve escrever), o tipo e uma linha de escopo.
Notas de regra que mudaram no tempo têm um tópico por versão (o modelo `_modelos/regra.md` pede uma nota por
versão, ligadas entre si). Formato:

    areas:
      tributacao:
        aprovada_por_usuario: false     # o rascunho pode vir do Claude; o Lote só roda depois da aprovação
        topicos:
          - nome: isencao-de-vendas-ate-vinte-mil
            tipo: regra                 # conceito | regra | setor
            escopo: "..."               # uma linha; sem ";" (separador de `--topicos`)
    casos:
      aprovada_por_usuario: false
      area_do_lote: macro               # o Lote é pedido nesta área; cada Caso vai para `casos/`
      topicos:
        - nome: ...
          area: macro                   # a área que o Caso ilustra (campo `area` da nota)
          data_conhecimento: AAAA-MM-DD # candidata: o curador confirma na fonte e o verificador confere
          escopo: "..."

A lista fica em `_config/`, que o leitor do Vault ignora e a cópia materializada nunca leva (o nome de um Caso
futuro não chega ao analista por aqui). `carregar_topicos` valida o formato (`ListasInvalidas`);
`ListasDeTopicos.pedidos()` dá as 13 listas (12 áreas + Casos) num tipo só, `PedidoDeLote` (uma lista pode gerar
vários Lotes de curadoria: o primeiro e os de lacunas), com os tópicos que ainda faltam no Vault (`pendentes`) e
o `uv run mercado vault lote <area> --topicos "..."` deles (`comando`). `checar_topicos` devolve `Problema`s:

- críticos: `area-ausente`; `quantidade-de-topicos` (menos de `MIN_TOPICOS` numa área, ou lista de Casos vazia);
  `area-sem-regra` (tributação e regras da B3 precisam de notas de regra com vigência); `topico-duplicado` (nome
  repetido em qualquer lista); `nome-reservado` (`00-mapa`, `mapa-*`); `ano-no-topico` / `ticker-no-topico` com as
  regex da integridade (`integridade.ANO`, `integridade.TICKER`) — no nome de conceito, regra e setor (o nome vai
  aos links de outras notas) e no escopo de conceito e setor; regra pode citar ano no escopo (lei, vigência), não
  ticker; Caso pode tudo; `ponto-e-virgula` (quebraria o `--topicos` do Lote);
- alertas: `lista-nao-aprovada` (o Lote da área ainda não pode rodar); `topicos-demais` (mais de `MAX_TOPICOS`
  numa área: o planejado é 8 a 20, mas os Lotes de lacunas acrescentam tópicos à lista, e isso não bloqueia).
"""

from __future__ import annotations

import shlex
from collections import Counter
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import Field, StringConstraints, ValidationError

from mercado.config import VAULT_PADRAO
from mercado.problemas import Problema, Severidade
from mercado.vault.integridade import ANO, TICKER
from mercado.vault.schema import AREAS, AreaNucleo, Kebab, ModeloFechado

ARQUIVO_TOPICOS = Path("_config") / "topicos.yaml"
"""Relativo à raiz do Vault (como `integridade.ARQUIVO_PERMITIDOS`)."""
MIN_TOPICOS = 8
MAX_TOPICOS = 20
"""Tópicos planejados por área (RF-07 e Tarefa 7.0: 8 a 20); abaixo do mínimo é crítico, acima é alerta."""
AREAS_COM_REGRA: tuple[str, ...] = ("tributacao", "b3-regras")
"""Áreas que precisam de ao menos um tópico de regra (regras que mudaram entre 2010 e hoje, com vigência)."""
LOTE_DE_CASOS = "casos"
"""Chave da lista de Casos em `ListasDeTopicos.pedidos()` e no `onde` dos problemas dela."""

Texto = Annotated[str, StringConstraints(pattern=r"\S")]


class ListasInvalidas(ValueError):
    """`topicos.yaml` ausente, ilegível ou fora do formato."""


class Topico(ModeloFechado):
    nome: Kebab
    tipo: Literal["conceito", "regra", "setor"]
    escopo: Texto

    def texto(self) -> str:
        """O item do pedido do Lote: nome da nota, tipo e escopo."""
        return f"{self.nome} ({self.tipo}): {self.escopo}"

    def campos_atemporais(self) -> Iterator[tuple[str, str, bool]]:
        """(campo, texto, ano proibido) que não podem citar ticker. O nome vai aos links de outras notas: nunca
        ano. Regra pode citar ano no escopo (lei, vigência)."""
        yield "nome", self.nome, True
        yield "escopo", self.escopo, self.tipo != "regra"


class TopicoCaso(ModeloFechado):
    nome: Kebab
    area: AreaNucleo
    data_conhecimento: date
    escopo: Texto

    def texto(self) -> str:
        """O item do pedido do Lote: o Caso leva a área e a data candidata, que o curador confirma na fonte."""
        quando = self.data_conhecimento.isoformat()
        return f"{self.nome} (caso de {self.area}, conhecido em {quando} — confirmar): {self.escopo}"

    def campos_atemporais(self) -> Iterator[tuple[str, str, bool]]:
        """Nenhum: Caso pode citar ano e ticker."""
        yield from ()


@dataclass(frozen=True)
class PedidoDeLote:
    """Uma lista de tópicos pronta para pedir Lotes de curadoria: a de uma área ou a dos Casos. Não é o Lote
    (`lote.py`): a mesma lista gera o primeiro Lote da área e, com os `pendentes`, os Lotes de lacunas."""

    chave: str
    """A área, ou `LOTE_DE_CASOS`."""
    area_do_lote: AreaNucleo
    """Onde o `mercado vault lote` é pedido (a própria área; para os Casos, `casos.area_do_lote`)."""
    aprovada: bool
    topicos: tuple[Topico | TopicoCaso, ...]

    def pendentes(self, feitos: Collection[str]) -> tuple[Topico | TopicoCaso, ...]:
        """Os tópicos cujo nome não está em `feitos` (ex.: os nomes das notas já aprovadas no Vault)."""
        return tuple(t for t in self.topicos if t.nome not in feitos)

    def comando(self, feitos: Collection[str] = ()) -> str:
        """`uv run mercado vault lote <area> --topicos "..."` com os tópicos da lista (menos os `feitos`)."""
        topicos = "; ".join(t.texto() for t in self.pendentes(feitos))
        return f"uv run mercado vault lote {self.area_do_lote} --topicos {shlex.quote(topicos)}"


class ListaDaArea(ModeloFechado):
    aprovada_por_usuario: bool
    topicos: tuple[Topico, ...]


class ListaDeCasos(ModeloFechado):
    aprovada_por_usuario: bool
    area_do_lote: AreaNucleo
    topicos: tuple[TopicoCaso, ...]


class ListasDeTopicos(ModeloFechado):
    areas: dict[AreaNucleo, ListaDaArea] = Field(description="Uma lista por área do núcleo, na ordem do arquivo.")
    casos: ListaDeCasos

    def pedidos(self) -> tuple[PedidoDeLote, ...]:
        """As listas das áreas (na ordem do arquivo) e, por último, a dos Casos."""
        c = self.casos
        return (
            *(PedidoDeLote(a, a, x.aprovada_por_usuario, x.topicos) for a, x in self.areas.items()),
            PedidoDeLote(LOTE_DE_CASOS, c.area_do_lote, c.aprovada_por_usuario, c.topicos),
        )


def carregar_topicos(arquivo: Path | None = None, *, raiz: Path = VAULT_PADRAO) -> ListasDeTopicos:
    """Lê `arquivo` (padrão: `<raiz>/_config/topicos.yaml`)."""
    caminho = arquivo if arquivo is not None else raiz / ARQUIVO_TOPICOS
    if not caminho.is_file():
        raise ListasInvalidas(f"{caminho}: listas de tópicos não encontradas")
    try:
        bruto = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as erro:
        raise ListasInvalidas(f"{caminho}: YAML ilegível: {erro}") from erro
    if not isinstance(bruto, dict):
        raise ListasInvalidas(f"{caminho}: esperado um mapeamento com `areas` e `casos` no topo")
    try:
        return ListasDeTopicos.model_validate(bruto, strict=False)
    except ValidationError as erro:
        raise ListasInvalidas(f"{caminho}: listas de tópicos fora do formato\n{erro}") from erro


def _critico(check: str, onde: str, descricao: str, trecho: str | None = None) -> Problema:
    return Problema(Severidade.CRITICO, check, onde, descricao, trecho)


def _checar_topico(chave: str, t: Topico | TopicoCaso) -> Iterator[Problema]:
    onde = f"{chave}/{t.nome}"
    if t.nome == "00-mapa" or t.nome.startswith("mapa-"):
        yield _critico("nome-reservado", onde, "nome reservado aos mapas de conteúdo do Vault", t.nome)
    if ";" in t.escopo:
        yield _critico("ponto-e-virgula", onde, '";" separa os tópicos no `--topicos` do Lote', t.escopo)
    for campo, texto, ano_proibido in t.campos_atemporais():
        if ano_proibido and (achado := ANO.search(texto)):
            yield _critico("ano-no-topico", onde, f"ano em `{campo}` de tópico atemporal", achado.group())
        if achado := TICKER.search(texto):
            yield _critico("ticker-no-topico", onde, f"ticker em `{campo}` de tópico atemporal", achado.group())


def checar_topicos(listas: ListasDeTopicos) -> list[Problema]:
    problemas: list[Problema] = []
    for area in AREAS:
        if area not in listas.areas:
            problemas.append(_critico("area-ausente", area, "área do núcleo sem lista de tópicos"))
    for area, lista in listas.areas.items():
        n = len(lista.topicos)
        if n < MIN_TOPICOS:
            problemas.append(_critico("quantidade-de-topicos", area, f"{n} tópicos (mínimo {MIN_TOPICOS})"))
        elif n > MAX_TOPICOS:
            problemas.append(
                Problema(Severidade.ALERTA, "topicos-demais", area, f"{n} tópicos (planejado até {MAX_TOPICOS})")
            )
        if area in AREAS_COM_REGRA and not any(t.tipo == "regra" for t in lista.topicos):
            problemas.append(_critico("area-sem-regra", area, "a área precisa de notas de regra com vigência"))
    if not listas.casos.topicos:
        problemas.append(_critico("quantidade-de-topicos", LOTE_DE_CASOS, "lista de Casos vazia"))
    pedidos = listas.pedidos()
    repetidos = Counter(t.nome for pedido in pedidos for t in pedido.topicos)
    for nome, n in repetidos.items():
        if n > 1:
            problemas.append(_critico("topico-duplicado", nome, f"nome usado por {n} tópicos"))
    for pedido in pedidos:
        for t in pedido.topicos:
            problemas.extend(_checar_topico(pedido.chave, t))
    for pedido in pedidos:
        if not pedido.aprovada:
            problemas.append(
                Problema(Severidade.ALERTA, "lista-nao-aprovada", pedido.chave, "lista ainda não aprovada")
            )
    return problemas
