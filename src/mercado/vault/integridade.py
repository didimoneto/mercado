"""Verificação de integridade do Vault (RF-20, RF-21): checks estruturais e temporais.

Cada check devolve `Problema`s (`mercado.problemas`), todos com severidade crítica: qualquer problema impede
aprovar um Lote de curadoria e congelar uma Versão. `onde` é o caminho da nota relativo à raiz do Vault e
`trecho` é o trecho exato (o link, a linha, o campo do frontmatter).

Checks (`Problema.check`):

- `frontmatter`: frontmatter ausente, ilegível ou fora do schema do tipo (`schema.validar_nota`);
- `sem-fonte`: conceito, caso, regra, setor ou fonte sem `fontes` (moc, licao e diario são dispensados);
- `caso-sem-data`: Caso sem `data_conhecimento`;
- `nome-duplicado`: duas notas com o mesmo nome (o Obsidian não distingue os wikilinks para elas);
- `link-quebrado`: wikilink (do corpo ou de um campo do frontmatter, como `conceitos` da Lição) para nota ou
  anexo que não existe;
- `aprovada-linka-nao-aprovada`: nota aprovada com link para nota em rascunho ou verificada;
- `orfa`: nota sem nenhum link de entrada vindo de outra nota (mapas e Diários são dispensados: o mapa raiz
  é a entrada do Vault e o Diário não entra na navegação);
- `ano-em-nota-atemporal`, `ticker-em-nota-atemporal`: conceito, setor e licao não citam anos nem códigos de
  negociação; regra pode citar anos (vigência, números de lei), mas não códigos de negociação.
- `permitido-sem-nota`: entrada de `_config/permitidos.yaml` restrita a uma nota que não existe (renomeada ou
  apagada); a exceção morta voltaria a valer se o nome fosse reutilizado.

`sem-fonte` e `caso-sem-data` vêm dos erros do schema (`fontes` ausente, em branco ou vazio; `data_conhecimento`
ausente ou em branco), classificados por `(campo, tipo do erro)`; os demais erros do schema saem como
`frontmatter`.

Os checks temporais procuram `ANO` (`\\b(19|20)\\d{2}\\b`) e `TICKER` (`\\b[A-Z]{4}(3|4|5|6|11)\\b`) no corpo
da nota, ignorando: o frontmatter; blocos e trechos de código; na seção `## Fontes` (do cabeçalho até o próximo
cabeçalho ou o fim), as URLs e a data de consulta (`consultado em AAAA-MM-DD`, como no modelo de nota); nos links
para Casos, só o nome do Caso (`[[nome-do-caso`: o nome de um Caso pode ter ano, e a cópia do analista remove o
link enquanto o Caso não é visível), porque a seção e o alias aparecem no texto (o Obsidian mostra a seção quando
não há alias); e os trechos de `_config/permitidos.yaml`.
Todo o resto do corpo conta, inclusive URLs fora de `## Fontes` e comentários, porque o analista lê o arquivo
inteiro.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mercado.problemas import Problema, Severidade
from mercado.vault.nota import Link, Nota, extrair_links, listar_notas, mascarar_codigo, no_vault
from mercado.vault.schema import ErroDeCampo, FrontmatterInvalido, StatusNota, validar_nota

ARQUIVO_PERMITIDOS = Path("_config") / "permitidos.yaml"

TIPOS_SEM_ANOS = frozenset({"conceito", "setor", "licao"})
TIPOS_SEM_TICKERS = TIPOS_SEM_ANOS | {"regra"}
TIPOS_SEM_ENTRADA = frozenset({"moc", "diario"})
"""Tipos dispensados do check de nota órfã."""

_NAO_APROVADA = frozenset(get_args(StatusNota)) - {"aprovada"}

ANO = re.compile(r"\b(19|20)\d{2}\b")
"""Ano de 1900 a 2099 (checks temporais; o Banco de perguntas também rejeita anos)."""
TICKER = re.compile(r"\b[A-Z]{4}(3|4|5|6|11)\b")
"""Código de negociação da B3 (ações ON/PN/PNA/PNB e units)."""

_URL = re.compile(r"https?://\S+")
_DATA_DE_CONSULTA = re.compile(r"consultad[oa] em \d{4}-\d{2}-\d{2}", re.I)
_SECAO_FONTES = re.compile(r"^##[ \t]+Fontes[ \t]*$", re.M)
_CABECALHO = re.compile(r"^#{1,6}[ \t]", re.M)


@dataclass(frozen=True)
class RegraTemporal:
    """Um check temporal: `regex` não pode aparecer no corpo das notas dos `tipos`."""

    check: str
    regex: re.Pattern[str]
    rotulo: str
    tipos: frozenset[str]


REGRAS_TEMPORAIS = (
    RegraTemporal("ano-em-nota-atemporal", ANO, "ano", TIPOS_SEM_ANOS),
    RegraTemporal("ticker-em-nota-atemporal", TICKER, "código de negociação", TIPOS_SEM_TICKERS),
)

_SEM_FONTE = ("sem-fonte", "nota de {tipo} sem fonte (`fontes` ausente ou vazio)")
_CHECK_DO_ERRO: Mapping[tuple[str, str], tuple[str, str]] = {
    ("fontes", "missing"): _SEM_FONTE,
    ("fontes", "too_short"): _SEM_FONTE,
    ("data_conhecimento", "missing"): ("caso-sem-data", "Caso sem `data_conhecimento`"),
}
"""Erros do schema por `(campo, tipo)` que têm check próprio: (check, descrição com `{tipo}` da nota).

Os demais erros saem como `frontmatter`. `fontes` só é obrigatório em conceito, caso, regra, setor e fonte, e
`data_conhecimento` só existe no Caso, então o próprio schema já restringe esses checks aos tipos certos.
"""


class _Imutavel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Permitido(_Imutavel):
    """Trecho aceito pelos checks temporais mesmo contendo ano ou ticker (ex.: um número de lei)."""

    trecho: str = Field(min_length=1)
    motivo: str = Field(min_length=1)
    notas: tuple[str, ...] = ()
    """Nomes das notas em que o trecho é aceito; vazio = em qualquer nota."""

    def vale_para(self, nome: str) -> bool:
        return not self.notas or nome in self.notas


class _ArquivoPermitidos(_Imutavel):
    permitidos: tuple[Permitido, ...] = ()


class PermitidosInvalido(ValueError):
    """`_config/permitidos.yaml` ilegível ou fora do formato."""


def carregar_permitidos(raiz: Path) -> tuple[Permitido, ...]:
    """Lista de permitidos do Vault em `raiz` (vazia se o arquivo não existe)."""
    caminho = raiz / ARQUIVO_PERMITIDOS
    if not caminho.is_file():
        return ()
    try:
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8"))
        return _ArquivoPermitidos.model_validate(dados or {}).permitidos
    except (yaml.YAMLError, ValidationError) as e:
        raise PermitidosInvalido(f"{caminho.as_posix()}: {e}") from e


def _problema(check: str, onde: str, descricao: str, trecho: str | None = None) -> Problema:
    return Problema(Severidade.CRITICO, check, onde, descricao, trecho)


def _texto_do_campo(nota: Nota, campo: str) -> str | None:
    """Campo do frontmatter bruto quando é texto (frontmatter ruim já sai no check `frontmatter`)."""
    valor = nota.meta.get(campo)
    return valor if isinstance(valor, str) else None


def _tipo(nota: Nota) -> str | None:
    return _texto_do_campo(nota, "tipo")


def _valor_do_campo(meta: Mapping[str, object], campo: str) -> str | None:
    """`campo: valor` do frontmatter bruto para um campo do schema como `fontes.0.url` (None se não existe)."""
    valor: object = meta
    for parte in campo.split("."):
        if isinstance(valor, Mapping) and parte in valor:
            valor = valor[parte]
        elif isinstance(valor, list) and parte.isdigit() and int(parte) < len(valor):
            valor = valor[int(parte)]
        else:
            return None
    return f"{campo}: {valor}"


def _checar_frontmatter(nota: Nota, onde: str) -> list[Problema]:
    if nota.erro is not None:
        return [_problema("frontmatter", onde, f"frontmatter ilegível: {nota.erro}")]
    if not nota.meta:
        return [_problema("frontmatter", onde, "frontmatter ausente")]
    try:
        validar_nota(nota)
    except FrontmatterInvalido as e:
        return [_problema_do_schema(nota, onde, erro) for erro in e.erros]
    return []


def _problema_do_schema(nota: Nota, onde: str, erro: ErroDeCampo) -> Problema:
    dono = _CHECK_DO_ERRO.get((erro.campo, erro.tipo))
    if dono is not None:
        check, descricao = dono
        return _problema(check, onde, descricao.format(tipo=_tipo(nota)))
    descricao = f"frontmatter inválido: {erro.campo}: {erro.mensagem}"
    return _problema("frontmatter", onde, descricao, _valor_do_campo(nota.meta, erro.campo))


def _links_do_frontmatter(valor: object) -> Iterator[Link]:
    """Wikilinks em qualquer texto do frontmatter (o Obsidian aceita links nas Properties)."""
    if isinstance(valor, str):
        yield from extrair_links(valor)
    elif isinstance(valor, Mapping):
        for item in valor.values():
            yield from _links_do_frontmatter(item)
    elif isinstance(valor, list):
        for item in valor:
            yield from _links_do_frontmatter(item)


def _todos_os_links(nota: Nota) -> list[Link]:
    return [*nota.links, *_links_do_frontmatter(nota.meta)]


def listar_anexos(raiz: Path, *, incluir_staging: bool = False) -> frozenset[str]:
    """Nomes dos arquivos que não são notas (anexos como `![[payoff.png]]`) nas pastas do Vault (`nota.no_vault`),
    com a mesma regra de staging de `listar_notas`."""
    return frozenset(
        c.name
        for c in raiz.rglob("*")
        if c.is_file() and c.suffix != ".md" and no_vault(c.relative_to(raiz), incluir_staging=incluir_staging)
    )


def _linha(texto: str, posicao: int) -> str:
    inicio = texto.rfind("\n", 0, posicao) + 1
    fim = texto.find("\n", posicao)
    return texto[inicio : fim if fim != -1 else len(texto)].strip()


def _apagar(texto: str, inicio: int, fim: int) -> str:
    return texto[:inicio] + re.sub(r"[^\n]", " ", texto[inicio:fim]) + texto[fim:]


def _apagar_regex(texto: str, regex: re.Pattern[str], inicio: int = 0, fim: int | None = None) -> str:
    for m in regex.finditer(texto, inicio, len(texto) if fim is None else fim):
        texto = _apagar(texto, m.start(), m.end())
    return texto


def _secoes_de_fontes(texto: str) -> Iterator[tuple[int, int]]:
    """(início, fim) de cada seção `## Fontes`: do cabeçalho até o próximo cabeçalho ou o fim do texto."""
    for m in _SECAO_FONTES.finditer(texto):
        proximo = _CABECALHO.search(texto, m.end())
        yield m.end(), proximo.start() if proximo else len(texto)


def _fim_do_nome(link: Link) -> int:
    """Posição em `link.texto` em que o nome (`[[nome`) termina: o `#` da seção, o `|` do alias ou o fim do link."""
    return min((i for i in (link.texto.find("#"), link.texto.find("|")) if i != -1), default=len(link.texto))


def _texto_temporal(nota: Nota, por_nome: Mapping[str, Sequence[Nota]], permitidos: Sequence[Permitido]) -> str:
    """Corpo da nota com os trechos ignorados pelos checks temporais trocados por espaços (mesmas posições)."""
    texto = mascarar_codigo(nota.corpo)
    for link in nota.links:
        if any(_tipo(alvo) == "caso" for alvo in por_nome.get(link.nome, ())):
            texto = _apagar(texto, link.inicio, link.inicio + _fim_do_nome(link))
    for inicio, fim in list(_secoes_de_fontes(texto)):
        texto = _apagar_regex(_apagar_regex(texto, _URL, inicio, fim), _DATA_DE_CONSULTA, inicio, fim)
    for permitido in permitidos:
        if permitido.vale_para(nota.nome):
            texto = _apagar_regex(texto, re.compile(re.escape(permitido.trecho)))
    return texto


def _checar_temporal(
    nota: Nota, onde: str, por_nome: Mapping[str, Sequence[Nota]], permitidos: Sequence[Permitido]
) -> list[Problema]:
    tipo = _tipo(nota)
    regras = [r for r in REGRAS_TEMPORAIS if tipo in r.tipos]
    if not regras:
        return []
    texto = _texto_temporal(nota, por_nome, permitidos)
    return [
        _problema(r.check, onde, f"{r.rotulo} '{m.group()}' em nota de {tipo}", _linha(nota.corpo, m.start()))
        for r in regras
        for m in r.regex.finditer(texto)
    ]


def _checar_permitidos(permitidos: Sequence[Permitido], nomes: Mapping[str, object]) -> list[Problema]:
    """`permitido-sem-nota`: uma por nome citado em `Permitido.notas` que não é nota do Vault."""
    onde = ARQUIVO_PERMITIDOS.as_posix()
    return [
        _problema("permitido-sem-nota", onde, f"permitido '{p.trecho}' restrito à nota '{nome}', que não existe", nome)
        for p in permitidos
        for nome in p.notas
        if nome not in nomes
    ]


def _checar_links(
    nota: Nota, onde: str, links: Sequence[Link], por_nome: Mapping[str, Sequence[Nota]], anexos: frozenset[str]
) -> list[Problema]:
    """`link-quebrado` e `aprovada-linka-nao-aprovada`, um problema por ocorrência do link."""
    problemas: list[Problema] = []
    aprovada = _texto_do_campo(nota, "status") == "aprovada"
    for lk in links:
        alvos = por_nome.get(lk.nome, ())
        if not alvos and lk.nome not in anexos:
            problemas.append(_problema("link-quebrado", onde, f"link para '{lk.nome}', que não existe", lk.texto))
        nao_aprovadas = sorted(
            {status for a in alvos if (status := _texto_do_campo(a, "status")) is not None and status in _NAO_APROVADA}
        )
        if aprovada and nao_aprovadas:
            descricao = f"nota aprovada linka '{lk.nome}', com status {', '.join(nao_aprovadas)}"
            problemas.append(_problema("aprovada-linka-nao-aprovada", onde, descricao, lk.texto))
    return problemas


def checar(
    notas: Sequence[Nota], *, raiz: Path, anexos: frozenset[str], permitidos: Sequence[Permitido] = ()
) -> list[Problema]:
    """Roda todos os checks sobre `notas` (de `listar_notas`) e os `anexos` aceitos como alvo de link (de
    `listar_anexos`), ordenando os problemas por nota. A decisão de staging fica com quem lista as notas e os
    anexos (`checar_vault`)."""
    por_nome: defaultdict[str, list[Nota]] = defaultdict(list)
    for nota in notas:
        por_nome[nota.nome].append(nota)
    links = {nota.caminho: _todos_os_links(nota) for nota in notas}
    com_entrada = {lk.nome for nota in notas for lk in links[nota.caminho] if lk.nome != nota.nome}

    def relativo(nota: Nota) -> str:
        return nota.caminho.relative_to(raiz).as_posix()

    problemas = _checar_permitidos(permitidos, por_nome)
    for nota in notas:
        onde = relativo(nota)
        problemas += _checar_frontmatter(nota, onde)
        repetidas = por_nome[nota.nome]
        if len(repetidas) > 1:
            lista = ", ".join(relativo(n) for n in repetidas)
            problemas.append(
                _problema("nome-duplicado", onde, f"nome '{nota.nome}' repetido em {len(repetidas)} notas", lista)
            )
        problemas += _checar_links(nota, onde, links[nota.caminho], por_nome, anexos)
        if _tipo(nota) not in TIPOS_SEM_ENTRADA and nota.nome not in com_entrada:
            problemas.append(_problema("orfa", onde, "nota órfã: nenhuma outra nota tem link para ela"))
        problemas += _checar_temporal(nota, onde, por_nome, permitidos)
    return sorted(problemas, key=lambda p: p.onde)


def checar_vault(raiz: Path, *, incluir_staging: bool = False) -> list[Problema]:
    """Lê o Vault em `raiz` (e `_lotes/` se `incluir_staging`) e roda os checks com a lista de permitidos dele."""
    return checar(
        listar_notas(raiz, incluir_staging=incluir_staging),
        raiz=raiz,
        anexos=listar_anexos(raiz, incluir_staging=incluir_staging),
        permitidos=carregar_permitidos(raiz),
    )
