"""Incorporar notas de um Lote de curadoria ao Vault: destino, status, mapa da área e integridade pós-movimento.

O mesmo plano (`planejar`) serve a dois momentos:

- no Lote (`mercado vault lote`), `simular` mostra no relatório como ficaria a integridade se todas as notas
  fossem aprovadas;
- no `aprovar`, `simular` roda antes de tocar o Vault real (falha = nada muda) e `aplicar` grava o mesmo plano.

`simular` copia o Vault (sem `_lotes/` nem pastas ocultas) para uma pasta temporária, aplica o plano e roda
`integridade.checar_vault` sobre a cópia. Assim a integridade vê o estado **depois** do movimento: notas novas
já linkadas pelo mapa da área (não ficam órfãs) e sem a nota rejeitada (um link para ela é `link-quebrado`).
Rodar sobre o staging (`--incluir-staging`) acusaria toda nota nova como órfã e qualquer cópia de nota aprovada
no staging como nome duplicado.

Destino por tipo: `caso` → `casos/`, `fonte` → `fontes/`, `conceito`/`regra`/`setor` → pasta da `area` (uma das
12 do núcleo). O mapa atualizado é o da pasta (`mapa-casos`, `mapa-fontes`, `mapa-<area>`): cada nota ganha um
item próprio na seção `## Notas` (`- [[nome|Título]]`; Casos sem alias, porque o título de um Caso costuma ter
ano e o mapa é atemporal). Mapas, Lições e Diários não vêm de Lotes de curadoria.

Campos do frontmatter mudam por substituição da linha (`definir_campo`), sem reescrever o YAML: a formatação e
as edições do usuário no staging ficam como estão.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from mercado.problemas import Problema
from mercado.vault.integridade import checar_vault
from mercado.vault.nota import PASTA_STAGING, Nota, listar_notas
from mercado.vault.schema import AREAS

PASTA_DO_TIPO = {"caso": "casos", "fonte": "fontes"}
TIPOS_DE_AREA = frozenset({"conceito", "regra", "setor"})
SECAO_NOTAS = "## Notas"
_MARCADOR_VAZIO = re.compile(r"^_Nenhuma nota aprovada ainda.*_\s*$")
_TITULO = re.compile(r"^#[ \t]+(?P<titulo>.+?)[ \t#]*$", re.M)
_CABECALHO_DE_SECAO = re.compile(r"^#{1,2}[ \t]")


class DestinoInvalido(ValueError):
    """Notas do Lote que não podem ir para o Vault (tipo, área, nome repetido, mapa ausente). `erros` por nota."""

    def __init__(self, erros: dict[str, str]) -> None:
        self.erros = dict(erros)
        super().__init__("; ".join(f"{nome}: {erro}" for nome, erro in sorted(self.erros.items())))


@dataclass(frozen=True)
class Movimento:
    """Uma nota do staging a gravar no Vault: destino e mapa relativos à raiz do Vault, texto final e item do mapa."""

    nome: str
    origem: Path
    destino: Path
    texto: str
    mapa: Path
    entrada: str


def definir_campo(texto: str, campo: str, valor: str) -> str:
    """Troca (ou acrescenta no fim) a linha `campo: valor` de primeiro nível do frontmatter; sem frontmatter, nada."""
    linhas = texto.split("\n")
    if not linhas or linhas[0].rstrip() != "---":
        return texto
    fim = next((i for i in range(1, len(linhas)) if linhas[i].rstrip() == "---"), None)
    if fim is None:
        return texto
    regex = re.compile(rf"^{re.escape(campo)}:(?:[ \t]|$)")
    linha = f"{campo}: {valor}"
    for i in range(1, fim):
        if regex.match(linhas[i]):
            linhas[i] = linha
            break
    else:
        linhas.insert(fim, linha)
    return "\n".join(linhas)


def _texto(nota: Nota, campo: str) -> str | None:
    valor = nota.meta.get(campo)
    return valor if isinstance(valor, str) else None


def pasta_de_destino(nota: Nota) -> str:
    """Pasta do Vault (relativa à raiz) para onde a nota vai; `ValueError` se a nota não pode vir de um Lote."""
    if nota.erro is not None:
        raise ValueError(f"frontmatter ilegível ({nota.erro})")
    tipo = _texto(nota, "tipo")
    if tipo in PASTA_DO_TIPO:
        return PASTA_DO_TIPO[tipo]
    if tipo in TIPOS_DE_AREA:
        area = _texto(nota, "area")
        if area not in AREAS:
            raise ValueError(f"nota de {tipo} com área {area!r}, fora das 12 áreas do núcleo")
        return area
    raise ValueError(f"tipo {tipo!r} não vem de Lote de curadoria (só conceito, regra, setor, caso e fonte)")


def _entrada(nota: Nota) -> str:
    titulo = _TITULO.search(nota.corpo)
    if _texto(nota, "tipo") == "caso" or titulo is None or titulo.group("titulo") == nota.nome:
        return f"- [[{nota.nome}]]"
    return f"- [[{nota.nome}|{titulo.group('titulo').replace('|', '-').replace(']]', '')}]]"


def planejar(raiz: Path, notas: Sequence[Nota], lote: str) -> list[Movimento]:
    """Plano para gravar `notas` (do staging) no Vault em `raiz`; `DestinoInvalido` com todos os erros de uma vez."""
    existentes = {n.nome: n.caminho for n in listar_notas(raiz)}
    vistas: dict[str, Path] = {}
    erros: dict[str, str] = {}
    movimentos: list[Movimento] = []
    for nota in notas:
        if nota.nome in vistas:
            erros[nota.nome] = f"nome repetido no Lote ({vistas[nota.nome].name} e {nota.caminho.name})"
            continue
        vistas[nota.nome] = nota.caminho
        if nota.nome in existentes:
            erros[nota.nome] = f"já existe nota com esse nome no Vault ({existentes[nota.nome].relative_to(raiz)})"
            continue
        try:
            pasta = pasta_de_destino(nota)
        except ValueError as erro:
            erros[nota.nome] = str(erro)
            continue
        mapa = Path(pasta) / f"mapa-{pasta}.md"
        if not (raiz / mapa).is_file():
            erros[nota.nome] = f"mapa da pasta não encontrado: {mapa.as_posix()}"
            continue
        texto = nota.caminho.read_text(encoding="utf-8")
        texto = definir_campo(definir_campo(texto, "status", "aprovada"), "lote", lote)
        movimentos.append(
            Movimento(nota.nome, nota.caminho, Path(pasta) / nota.caminho.name, texto, mapa, _entrada(nota))
        )
    if erros:
        raise DestinoInvalido(erros)
    return movimentos


def acrescentar_ao_mapa(texto: str, entradas: Sequence[str]) -> str:
    """Acrescenta `entradas` (itens de lista) ao fim da seção `## Notas` do mapa, tirando o aviso de mapa vazio.

    Entradas já presentes na seção não se repetem. Sem a seção, ela é criada no fim do mapa.
    """
    linhas = texto.split("\n")
    try:
        inicio = next(i for i, linha in enumerate(linhas) if linha.strip() == SECAO_NOTAS)
    except StopIteration:
        return texto.rstrip("\n") + f"\n\n{SECAO_NOTAS}\n\n" + "\n".join(entradas) + "\n"
    fim = next((i for i in range(inicio + 1, len(linhas)) if _CABECALHO_DE_SECAO.match(linhas[i])), len(linhas))
    secao = [linha for linha in linhas[inicio + 1 : fim] if not _MARCADOR_VAZIO.match(linha)]
    while secao and not secao[-1].strip():
        secao.pop()
    while secao and not secao[0].strip():
        secao.pop(0)
    presentes = set(secao)
    secao += [e for e in entradas if e not in presentes]
    depois = linhas[fim:]
    resto = ["", *depois] if depois else [""]
    return "\n".join([*linhas[: inicio + 1], "", *secao, *resto])


def aplicar(raiz: Path, movimentos: Sequence[Movimento]) -> list[Path]:
    """Grava o plano no Vault em `raiz` (notas e mapas); devolve os caminhos gravados, relativos à raiz.

    Não apaga nada do staging: quem chama decide (o `aprovar` só apaga depois do commit).
    """
    gravados: list[Path] = []
    por_mapa: dict[Path, list[str]] = {}
    for mov in movimentos:
        destino = raiz / mov.destino
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(mov.texto, encoding="utf-8")
        gravados.append(mov.destino)
        por_mapa.setdefault(mov.mapa, []).append(mov.entrada)
    for mapa, entradas in sorted(por_mapa.items()):
        caminho = raiz / mapa
        caminho.write_text(acrescentar_ao_mapa(caminho.read_text(encoding="utf-8"), entradas), encoding="utf-8")
        gravados.append(mapa)
    return gravados


def _ignorar_na_copia(raiz: Path) -> Callable[[str, list[str]], set[str]]:
    def ignorar(pasta: str, nomes: list[str]) -> set[str]:
        fora = {n for n in nomes if n.startswith(".")}
        if Path(pasta) == raiz:
            fora.add(PASTA_STAGING)
        return fora

    return ignorar


def simular(raiz: Path, movimentos: Sequence[Movimento]) -> list[Problema]:
    """Integridade do Vault como ficaria depois de `aplicar(movimentos)`, sem tocar `raiz`.

    `Problema.onde` sai relativo à raiz do Vault, como numa integridade normal (o destino de cada nota).
    """
    with tempfile.TemporaryDirectory(prefix="vault-simulado-") as tmp:
        copia = Path(tmp) / "knowledge"
        shutil.copytree(raiz, copia, ignore=_ignorar_na_copia(raiz), symlinks=True)
        aplicar(copia, movimentos)
        return checar_vault(copia)
