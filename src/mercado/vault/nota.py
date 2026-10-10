"""Leitura de notas do Vault: frontmatter YAML (`python-frontmatter`), corpo e wikilinks.

Uma `Nota` guarda o frontmatter **bruto** (`meta`), sem validar: a validação por tipo fica em
`mercado.vault.schema.validar_nota`, para que a integridade (Tarefa 2.0) consiga *reportar* notas com
frontmatter ausente ou inválido em vez de parar na primeira. Problemas que impedem ler o frontmatter
(arquivo fora de UTF-8, YAML ilegível, frontmatter que não é um mapeamento, falta do `---` de fechamento)
viram `Nota.erro`, com `meta` vazia.

Wikilinks reconhecidos (sintaxe do Obsidian): `[[x]]`, `[[x|alias]]`, `[[x#seção]]`, `[[x#^bloco]]`,
`[[x#seção|alias]]`, os mesmos como embed (`![[x]]`), `[[pasta/x]]`, `[[x.md]]` e o pipe escapado de
tabelas (`[[x\\|alias]]`). Links dentro de blocos de código e de código inline são ignorados, como no
Obsidian, e links só para uma seção da própria nota (`[[#seção]]`) também, porque não apontam para outra
nota. Nomes de nota e alvos de link são normalizados em NFC (o macOS grava nomes de arquivo em NFD).

`carregar_vault` lê as notas de `knowledge/` e devolve um dicionário por nome. Ficam de fora: `_modelos/`
(templates do Obsidian), `_config/`, `licoes/_evidencia/` (evidência das Lições, nunca é nota), pastas
ocultas (`.obsidian/`, `.trash/`), arquivos `README.md` (documentação das pastas), os documentos da raiz de
cada Lote (`ARQUIVOS_DO_LOTE`: pedido, relatório, notas do curador) e, salvo `incluir_staging=True`, os Lotes
de curadoria em `_lotes/`.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

import yaml
from frontmatter.default_handlers import YAMLHandler

Frontmatter = Mapping[str, object]
"""Frontmatter bruto de uma nota, como lido do YAML (datas já chegam como `datetime.date`)."""

PASTA_STAGING = "_lotes"
PASTAS_IGNORADAS = frozenset({"_modelos", "_config", "_evidencia"})
ARQUIVOS_IGNORADOS = frozenset({"readme.md"})
ARQUIVO_PEDIDO = "pedido.md"
ARQUIVO_RELATORIO = "relatorio.md"
ARQUIVO_NOTAS_DO_CURADOR = "notas-do-curador.md"
ARQUIVOS_DO_LOTE = frozenset({ARQUIVO_PEDIDO, ARQUIVO_RELATORIO, ARQUIVO_NOTAS_DO_CURADOR})
"""Documentos da raiz de um Lote de curadoria (`_lotes/<lote>/`): pedido, relatório do verificador e notas do
curador. Não são notas do Vault (nem com `incluir_staging`), senão a integridade os acusaria e a guarda da cópia
em D proibiria as palavras "pedido" e "relatorio" no Vault inteiro enquanto o Lote estivesse em revisão."""

_YAML = YAMLHandler()

_BOM = "\ufeff"
"""Marca de ordem de bytes que alguns editores gravam no início de arquivos UTF-8."""

# `![[alvo#secao|alias]]`: o alvo não tem `[ ] | #` nem quebra de linha; seção e alias são opcionais.
_WIKILINK = re.compile(
    r"(?P<embed>!)?\[\[(?P<alvo>[^\[\]|#\n]*)(?:#(?P<secao>[^\[\]|\n]*))?(?:\|(?P<alias>[^\[\]\n]*))?\]\]"
)
# A cerca de fechamento usa o mesmo caractere e tem pelo menos o comprimento da de abertura (CommonMark).
_BLOCO_CODIGO = re.compile(
    r"^[ \t]{0,3}(?P<cerca>(?P<c>[`~])(?P=c){2,})[^\n]*\n.*?(?:^[ \t]{0,3}(?P=cerca)(?P=c)*[ \t]*$|\Z)",
    re.M | re.S,
)
_CODIGO_INLINE = re.compile(r"(?P<crases>`+)[^\n]+?(?P=crases)")


@dataclass(frozen=True)
class Link:
    """Um wikilink no corpo de uma nota. `inicio`/`fim` são posições em `Nota.corpo` (`corpo[inicio:fim] == texto`)."""

    alvo: str
    secao: str | None
    alias: str | None
    embed: bool
    inicio: int
    fim: int
    texto: str

    @property
    def nome(self) -> str:
        """Nome da nota apontada: o Obsidian resolve `[[pasta/x]]` pelo nome base `x`."""
        return self.alvo.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class Nota:
    """Nota lida do disco: `meta` bruto (validar com `schema.validar_nota`), `erro` se a leitura falhou."""

    caminho: Path
    nome: str
    meta: Frontmatter
    corpo: str
    links: tuple[Link, ...]
    erro: str | None = None


class NomeDuplicado(ValueError):
    """Duas notas (ou dois anexos) com o mesmo nome: o Obsidian não distinguiria os wikilinks para eles."""

    def __init__(self, nome: str, caminhos: list[Path], *, oque: str = "nota") -> None:
        self.nome = nome
        self.caminhos = caminhos
        lista = ", ".join(c.as_posix() for c in caminhos)
        super().__init__(f"nome de {oque} duplicado '{nome}': {lista}")


def _nfc(texto: str) -> str:
    return unicodedata.normalize("NFC", texto)


def nome_de_nota(referencia: str) -> str:
    """Nome de nota a partir de uma referência textual (`x`, `x.md`, `./x.md`, `pasta/x.md`), como `Nota.nome`:
    nome base, sem `.md`, em NFC (usado para casar a resposta do verificador com as notas do staging)."""
    return _nfc(referencia.strip().replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".md"))


def mascarar_codigo(texto: str) -> str:
    """Troca blocos e trechos de código por espaços do mesmo tamanho (preserva as posições)."""

    def branco(m: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", m.group(0))

    return _CODIGO_INLINE.sub(branco, _BLOCO_CODIGO.sub(branco, texto))


def _limpar(parte: str | None) -> str | None:
    if parte is None:
        return None
    # `\|` dentro de tabelas: a barra invertida fica grudada no fim do alvo ou da seção.
    limpo = _nfc(parte.removesuffix("\\").strip())
    return limpo or None


def extrair_links(corpo: str) -> list[Link]:
    """Wikilinks de `corpo`, na ordem em que aparecem, fora de código."""
    links: list[Link] = []
    for m in _WIKILINK.finditer(mascarar_codigo(corpo)):
        alvo = _limpar(m.group("alvo"))
        alvo = alvo.removesuffix(".md") if alvo else None
        if not alvo:  # `[[#seção]]` (própria nota), `[[ ]]` ou `[[.md]]`
            continue
        links.append(
            Link(
                alvo=alvo,
                secao=_limpar(m.group("secao")),
                alias=_limpar(m.group("alias")),
                embed=m.group("embed") is not None,
                inicio=m.start(),
                fim=m.end(),
                texto=corpo[m.start() : m.end()],
            )
        )
    return links


def alvo_de_referencia(referencia: str) -> str:
    """Nome de nota de uma referência textual (como `nome_de_nota`) que pode ser um wikilink inteiro
    (`[[pasta/x#seção|alias]]` → `x`); `""` se não aponta para nota nenhuma (`""`, `[[ ]]`, `[[#seção]]`)."""
    texto = referencia.strip()
    if achado := _WIKILINK.fullmatch(texto):
        texto = _limpar(achado.group("alvo")) or ""
    return nome_de_nota(texto) if texto else ""


def links_do_frontmatter(valor: object) -> Iterator[Link]:
    """Wikilinks em qualquer texto do frontmatter bruto (o Obsidian aceita links nas Properties).

    As posições de cada `Link` são relativas ao texto do campo em que ele aparece, não ao corpo.
    """
    if isinstance(valor, str):
        yield from extrair_links(valor)
    elif isinstance(valor, Mapping):
        for item in valor.values():
            yield from links_do_frontmatter(item)
    elif isinstance(valor, list):
        for item in valor:
            yield from links_do_frontmatter(item)


def _separar_frontmatter(texto: str) -> tuple[dict[str, object], str, str | None]:
    """(meta, corpo, erro). Só YAML entre `---` no início do arquivo conta como frontmatter."""
    if not _YAML.detect(texto):
        return {}, texto.strip(), None
    try:
        bruto, corpo = _YAML.split(texto)
    except ValueError:
        return {}, texto.strip(), "frontmatter sem a linha '---' de fechamento"
    try:
        meta = _YAML.load(bruto)
    except yaml.YAMLError as e:
        return {}, corpo.strip(), f"frontmatter com YAML ilegível: {e}"
    if meta is None:
        return {}, corpo.strip(), None
    if not isinstance(meta, dict) or not all(isinstance(k, str) for k in meta):
        return {}, corpo.strip(), "frontmatter não é um mapeamento de campos (chave: valor)"
    return meta, corpo.strip(), None


def ler_nota(caminho: Path) -> Nota:
    """Lê uma nota. Nunca falha por conteúdo ruim: o problema vai para `Nota.erro`."""
    nome = _nfc(caminho.stem)
    try:
        texto = caminho.read_bytes().decode("utf-8")
    except UnicodeDecodeError as e:
        return Nota(caminho, nome, MappingProxyType({}), "", (), f"arquivo não está em UTF-8: {e}")
    texto = texto.removeprefix(_BOM).replace("\r\n", "\n")
    meta, corpo, erro = _separar_frontmatter(texto)
    return Nota(caminho, nome, MappingProxyType(meta), corpo, tuple(extrair_links(corpo)), erro)


def no_vault(relativo: Path, *, incluir_staging: bool) -> bool:
    """Se o arquivo em `relativo` (caminho relativo à raiz) está fora das pastas que não fazem parte do Vault.

    Vale para notas e anexos: pastas ocultas, `_modelos/`, `_config/`, `_evidencia/` e, salvo `incluir_staging`,
    `_lotes/` ficam de fora.
    """
    pastas = relativo.parts[:-1]
    if any(p.startswith(".") or p in PASTAS_IGNORADAS for p in pastas):
        return False
    return incluir_staging or PASTA_STAGING not in pastas


def _e_documento_do_lote(relativo: Path) -> bool:
    partes = relativo.parts
    return len(partes) == 3 and partes[0] == PASTA_STAGING and partes[2].lower() in ARQUIVOS_DO_LOTE


def _e_nota(relativo: Path, *, incluir_staging: bool) -> bool:
    return (
        no_vault(relativo, incluir_staging=incluir_staging)
        and relativo.name.lower() not in ARQUIVOS_IGNORADOS
        and not _e_documento_do_lote(relativo)
    )


def caminhos_de_anexos(raiz: Path, *, incluir_staging: bool = False) -> list[Path]:
    """Arquivos do Vault que não são notas (anexos como `![[payoff.png]]`), ordenados, com o filtro de `no_vault`.

    Arquivos ocultos (`.gitkeep`, `.DS_Store`) não são anexos: o Obsidian também os ignora.
    """
    return sorted(
        c
        for c in raiz.rglob("*")
        if c.is_file()
        and c.suffix != ".md"
        and not c.name.startswith(".")
        and no_vault(c.relative_to(raiz), incluir_staging=incluir_staging)
    )


def anexos_por_nome(raiz: Path, *, incluir_staging: bool = False) -> dict[str, Path]:
    """Anexos do Vault por nome de arquivo. Nomes repetidos levantam `NomeDuplicado` (o link seria ambíguo)."""
    por_nome: defaultdict[str, list[Path]] = defaultdict(list)
    for caminho in caminhos_de_anexos(raiz, incluir_staging=incluir_staging):
        por_nome[caminho.name].append(caminho)
    for nome, caminhos in por_nome.items():
        if len(caminhos) > 1:
            raise NomeDuplicado(nome, [c.relative_to(raiz) for c in caminhos], oque="anexo")
    return {nome: caminhos[0] for nome, caminhos in por_nome.items()}


def listar_notas(raiz: Path, *, incluir_staging: bool = False) -> list[Nota]:
    """Todas as notas do Vault em `raiz`, ordenadas por caminho, inclusive as de nome repetido."""
    if not raiz.is_dir():
        raise FileNotFoundError(f"Vault não encontrado: {raiz}")
    caminhos = sorted(
        c for c in raiz.rglob("*.md") if c.is_file() and _e_nota(c.relative_to(raiz), incluir_staging=incluir_staging)
    )
    return [ler_nota(c) for c in caminhos]


def carregar_vault(raiz: Path, *, incluir_staging: bool = False) -> dict[str, Nota]:
    """Notas do Vault por nome. Nomes repetidos levantam `NomeDuplicado` (use `listar_notas` para inspecionar)."""
    por_nome: defaultdict[str, list[Nota]] = defaultdict(list)
    for nota in listar_notas(raiz, incluir_staging=incluir_staging):
        por_nome[nota.nome].append(nota)
    for nome, notas in por_nome.items():
        if len(notas) > 1:
            raise NomeDuplicado(nome, [n.caminho.relative_to(raiz) for n in notas])
    return {nome: notas[0] for nome, notas in por_nome.items()}
