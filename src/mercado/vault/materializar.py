"""Cópia filtrada do Vault como visto em D (ADR 0009): o que o analista e o respondedor leem.

`materializar(raiz, d, politica_licoes, destino)` grava em `destino/<hash>/` só as notas visíveis em D
(`temporal.visivel_em`), com as mesmas pastas do Vault, e devolve o caminho da cópia. Na cópia:

- **o que cita uma nota oculta sai inteiro**: a unidade vem dos blocos do Markdown (CommonMark com tabelas, o que o
  Obsidian mostra): na prosa, o parágrafo (todas as linhas dele, inclusive as quebradas e as continuações
  preguiçosas); num título, a seção (até o próximo título de nível igual ou maior no mesmo bloco pai: dentro de
  uma citação, a seção não passa dela); no item de lista, o item com os
  subitens e continuações; na tabela, a linha (ou a tabela inteira, se o link está no cabeçalho); no callout
  (`> [!note]`), o callout inteiro, com o título. Tirar só o link deixaria o resto da frase ("— quebrou em 2023",
  "Sucedida por") contando o que o link escondia. Vale para links e embeds de notas ocultas e também para links
  quebrados (alvo que não é nota visível nem anexo copiado). No frontmatter, o texto que cita nota oculta sai
  inteiro (item de lista ou campo, como `conceitos` das Lições). Um título cuja seção ficou vazia sai também, com
  os subtítulos que sobraram nela, e a remoção não deixa linhas em branco dobradas. Por isso o curador cita Casos
  em parágrafo, item ou seção próprios: um parágrafo que cita um Caso futuro some todo enquanto o Caso está
  oculto. E deixa uma linha em branco antes de `---`: um parágrafo colado a `---` é título (setext) no CommonMark
  e no Obsidian, e a seção dele (o resto da nota) sairia junto;
- **frontmatter sem curadoria**: `lote`, `status` e `confianca` saem de toda nota; `rodada`, `split` e
  `periodo_evidencia` saem das Lições (evidência; CONTEXT.md e `knowledge/licoes/README.md`);
- **regras**: `vigencia.fim` posterior a D (ou nulo) sai, porque o fim futuro é informação futura; com
  `fim <= D` a nota ganha `revogada: true` e um aviso no topo do corpo;
- **cópia sem Casos** (`copia=SEM_CASOS`, a `PoliticaCopia` do modo anonimizado): além de não ter Casos, não leva
  a vigência das Regras (só `revogada: true` e um aviso sem datas), nem o `consultado_em` das fontes. A prosa das
  notas fica como está (pode citar leis e anos: vazamento de época aceito e registrado);
- **anexos** (`![[payoff.png]]`) só entram se uma nota visível ainda os linka.

Nunca entram: notas ocultas, staging (`_lotes/`), `_modelos/`, `_config/`, `licoes/_evidencia/`, pastas
ocultas e `README.md` (o leitor do Vault já os ignora).

**Guarda contra vazamento**: antes de gravar, o nome e os `aliases` (Properties do Obsidian) de toda nota fora da
cópia (oculta em D, inclusive as do staging) são procurados (sem diferenciar maiúsculas, como palavra ou frase
inteira entre hifens) nos caminhos e no texto da cópia, inclusive nos anexos de texto (`.canvas`, `.csv`, `.svg`;
anexo binário conta pelo caminho). Qualquer ocorrência que a reescrita não alcança, como uma menção em texto puro ou
um link dentro de bloco de código, interrompe com
`VazamentoNaCopia` sem gravar nada: ler o nome de um Caso futuro já é contaminação. Os Diários ficam fora da
guarda porque o nome deles é a data do pregão, que aparece legitimamente nas datas de consulta das fontes; os
`_modelos/` também, porque o nome de um modelo é o próprio `tipo` (`conceito`, `caso`), que toda nota da cópia traz.

**`.origem.json`** (fora do hash): `hash` do conteúdo, `commit` (`git rev-parse HEAD:<raiz>`, a árvore de
`knowledge/` no commit atual; nulo fora do git), `alterado` (se `knowledge/` tem mudanças fora de `_lotes/`
que o commit não descreve; nulo fora do git), `d`, `notas` e `anexos` (caminhos relativos). O arquivo descreve
o **conteúdo** da cópia, que é compartilhada por todas as materializações que o geram: `commit`/`alterado` são
os da primeira Versão que gerou esse conteúdo e `d` é a menor D (techspec, "Versões"). Quem precisa do commit
da Versão de uma Rodada específica o registra no próprio manifesto.

**Anexos**: o nome do arquivo identifica o anexo (como o wikilink); dois anexos com o mesmo nome em pastas
diferentes levantam `NomeDuplicado`. Arquivos ocultos (`.gitkeep`) não são anexos. Entram os anexos linkados
pelo texto já reescrito das notas visíveis, no corpo ou no frontmatter.

**Cache**: a pasta da cópia é o hash do conteúdo, então o mesmo conjunto visível (inclusive em outra D)
reaproveita a mesma cópia sem regravar. `d` guarda a **menor** D que gerou ou reaproveitou a cópia: as notas
são as mesmas em todas essas Ds, e guardar uma D posterior revelaria ao analista que nada novo ficou visível
até ela. `commit` e `alterado` ficam os da primeira materialização (que gerou exatamente esse conteúdo).
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from bisect import bisect_right
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from itertools import accumulate
from pathlib import Path

import yaml
from markdown_it import MarkdownIt
from pydantic import ValidationError

from mercado.arquivos import gravar_atomico
from mercado.config import COPIAS_VAULT_PADRAO
from mercado.regras.calendario import Calendario, DataNaoEPregao
from mercado.vault.nota import (
    PASTA_STAGING,
    Link,
    Nota,
    anexos_por_nome,
    carregar_vault,
    extrair_links,
    listar_notas,
)
from mercado.vault.schema import FrontmatterInvalido, Licao, ModeloFechado, ModeloNota, Regra, validar_nota
from mercado.vault.temporal import PoliticaLicoes, licoes_ocultas, modelo_visivel_em

ARQUIVO_ORIGEM = ".origem.json"
CAMPOS_DE_CURADORIA = ("lote", "status", "confianca")
CAMPOS_DE_EVIDENCIA = ("rodada", "split", "periodo_evidencia")
"""Campos da Lição que descrevem a evidência (Rodada, Split, período): nunca chegam ao analista."""

_MARKDOWN = MarkdownIt("commonmark").enable("table")
"""Parser CommonMark (com tabelas, como o Obsidian): dá os blocos e as linhas de cada um (`Token.map`)."""
_TITULO_DE_CALLOUT = re.compile(r"\[![^\]\n]+\]")
_FOLHAS = frozenset({"paragraph", "heading", "tr", "fence", "code_block", "html_block"})
"""Blocos que guardam texto (onde um link pode estar); os outros só agrupam blocos."""
_REMOVIDO = object()
"""Marca de valor do frontmatter que sai inteiro da cópia (texto que citava nota oculta)."""


@dataclass(frozen=True)
class PoliticaCopia:
    """O que a cópia leva, decidido uma vez pelo modo de quem materializa (`COM_CASOS` ou `SEM_CASOS`)."""

    casos: bool
    """Os Casos visíveis em D entram (senão nenhum entra e todos contam como ocultos)."""
    datas: bool
    """As datas que o materializador escreve ou que são campo de frontmatter entram (vigência das Regras, aviso de
    revogada com as datas, `consultado_em` das fontes; ver `_renderizar`)."""


COM_CASOS = PoliticaCopia(casos=True, datas=True)
"""A cópia de sempre (o modo nomeado)."""
SEM_CASOS = PoliticaCopia(casos=False, datas=False)
"""A cópia do modo anonimizado do PRD `analista` (RF-07): sem Casos e sem as datas acima."""


class VazamentoNaCopia(RuntimeError):
    """A cópia mencionaria uma nota oculta fora de um link (texto puro, bloco de código, nome de arquivo)."""

    def __init__(self, ocorrencias: list[tuple[str, str]]) -> None:
        self.ocorrencias = ocorrencias
        lista = "; ".join(f"{arquivo}: '{nome}'" for arquivo, nome in ocorrencias)
        super().__init__(f"a cópia do Vault mencionaria notas ocultas em D: {lista}")


class CacheInvalido(RuntimeError):
    """A pasta da cópia já existe, mas o `.origem.json` dela falta ou não confere com o conteúdo."""


class Origem(ModeloFechado):
    """Contrato do `.origem.json` de uma cópia (ver o módulo): gravado por `materializar`, lido por `ler_origem`."""

    hash: str
    """Hash do conteúdo da cópia (o nome da pasta é o prefixo dele)."""
    commit: str | None
    """Árvore de `knowledge/` no `HEAD` da materialização que gerou este conteúdo; None fora do git."""
    alterado: bool | None
    """`knowledge/` tinha mudanças fora do staging que `commit` não descreve; None fora do git."""
    d: date
    """A menor Data de decisão que gerou ou reaproveitou esta cópia."""
    notas: tuple[str, ...]
    anexos: tuple[str, ...]


def ler_origem(copia: Path) -> Origem:
    """Lê e valida o `.origem.json` de `copia`; levanta `CacheInvalido` se ele falta, é ilegível ou fora do contrato."""
    try:
        return Origem.model_validate_json((copia / ARQUIVO_ORIGEM).read_bytes())
    except OSError as e:
        raise CacheInvalido(f"{copia}: {ARQUIVO_ORIGEM} ausente ou ilegível; apague a pasta para regerar") from e
    except ValidationError as e:
        raise CacheInvalido(f"{copia}: {ARQUIVO_ORIGEM} não confere com o contrato; apague a pasta para regerar") from e


@dataclass(frozen=True)
class _Bloco:
    """Bloco do Markdown com as linhas [inicio, fim) que ocupa no texto; `pai` é o bloco que o contém."""

    tipo: str
    inicio: int
    fim: int
    pai: _Bloco | None
    nivel: int = 0
    """Nível do título (1 a 6); 0 nos outros blocos."""
    callout: bool = False
    """Citação que abre com `[!tipo]` (callout do Obsidian)."""


def _blocos(texto: str) -> list[_Bloco]:
    """Todos os blocos de `texto` em ordem, com o bloco pai (células de tabela não viram bloco: a linha é a unidade)."""
    tokens = _MARKDOWN.parse(texto)
    blocos: list[_Bloco] = []
    pilha: list[_Bloco | None] = [None]
    for i, token in enumerate(tokens):
        if token.nesting == -1:
            pilha.pop()
            continue
        if token.map is None or token.type == "inline":
            if token.nesting == 1:
                pilha.append(pilha[-1])
            continue
        tipo = token.type.removesuffix("_open")
        callout = (
            tipo == "blockquote"
            and tokens[i + 1].type == "paragraph_open"
            and _TITULO_DE_CALLOUT.match(tokens[i + 2].content) is not None
        )
        nivel = int(token.tag[1:]) if tipo == "heading" else 0
        bloco = _Bloco(tipo, token.map[0], token.map[1], pilha[-1], nivel, callout)
        blocos.append(bloco)
        if token.nesting == 1:
            pilha.append(bloco)
    return blocos


def _ancestrais(bloco: _Bloco) -> list[_Bloco]:
    """`bloco` e os blocos que o contêm, do mais interno ao mais externo."""
    cadeia = [bloco]
    while (pai := cadeia[-1].pai) is not None:
        cadeia.append(pai)
    return cadeia


def _fim_da_secao(titulo: _Bloco, blocos: list[_Bloco], n_linhas: int) -> int:
    """Linha onde acaba a seção do `titulo`: o próximo título de nível igual ou maior no mesmo bloco pai (a raiz,
    uma citação, um item), ou o fim do pai (o fim do texto, na raiz). A seção são os blocos que dividem o pai com o
    título: um título dentro de uma citação leva o resto da citação que está sob ele, e não passa dela."""
    limite = titulo.pai.fim if titulo.pai is not None else n_linhas
    seguintes = (
        b.inicio
        for b in blocos
        if b.tipo == "heading" and b.pai is titulo.pai and titulo.inicio < b.inicio < limite and b.nivel <= titulo.nivel
    )
    return min(seguintes, default=limite)


def _unidade(linha: int, blocos: list[_Bloco], linhas: list[str]) -> range:
    """Linhas que saem com o link na `linha`: o menor bloco do Markdown que o contém, ampliado para o que ainda
    contaria o que o link esconde. No callout, o callout inteiro (o título costuma resumir o conteúdo); na
    linha do cabeçalho de uma tabela, a tabela; noutra linha de tabela, a linha; no item de lista, o item com os
    subitens e continuações; num título, a seção (até o próximo título de nível igual ou maior no mesmo bloco pai,
    `_fim_da_secao`); na prosa, o parágrafo."""
    folha = next((b for b in blocos if b.tipo in _FOLHAS and b.inicio <= linha < b.fim), None)
    if folha is None:
        return range(linha, linha + 1)
    cadeia = _ancestrais(folha)
    callouts = [b for b in cadeia if b.tipo == "blockquote" and b.callout]
    if callouts:
        unidade = callouts[-1]
    elif folha.tipo == "tr" and folha.pai is not None and folha.pai.tipo == "thead" and folha.pai.pai is not None:
        unidade = folha.pai.pai
    elif folha.pai is not None and folha.pai.tipo == "list_item":
        unidade = folha.pai
    elif folha.tipo == "heading":
        return _sem_brancos_no_fim(range(folha.inicio, _fim_da_secao(folha, blocos, len(linhas))), linhas)
    else:
        unidade = folha
    return _sem_brancos_no_fim(range(unidade.inicio, unidade.fim), linhas)


def _sem_brancos_no_fim(linhas_da_unidade: range, linhas: list[str]) -> range:
    """A unidade sem as linhas em branco do fim: a linha que separa a unidade do bloco seguinte fica."""
    fim = linhas_da_unidade.stop
    while fim > linhas_da_unidade.start + 1 and not linhas[fim - 1].strip():
        fim -= 1
    return range(linhas_da_unidade.start, fim)


def _titulos_esvaziados(blocos: list[_Bloco], linhas: list[str], apagar: set[int]) -> set[int]:
    """Linhas das seções que perderam linhas e ficaram sem nada além de títulos e linhas em branco: um título
    vazio contaria ao analista que havia algo ali. Sai a seção inteira (o título e os subtítulos que ficaram nela,
    mesmo os que já eram vazios no original), para nenhum subtítulo órfão passar para a seção anterior."""
    titulos = [b for b in blocos if b.tipo == "heading"]
    linhas_de_titulo = {i for t in titulos for i in range(t.inicio, t.fim)}
    esvaziados: set[int] = set()
    for titulo in titulos:
        if titulo.inicio in apagar or titulo.inicio in esvaziados:
            continue
        fim = _fim_da_secao(titulo, blocos, len(linhas))
        secao = range(titulo.fim, fim)
        perdeu = any(i in apagar for i in secao)
        sobrou = any(i not in apagar and i not in linhas_de_titulo and not _vazia(linhas[i]) for i in secao)
        if perdeu and not sobrou:
            esvaziados.update(range(titulo.inicio, fim))
    return esvaziados


def reescrever_corpo(corpo: str, links: Iterable[Link], alvos: Collection[str]) -> str:
    """`corpo` sem os blocos que citam nota fora de `alvos` (notas visíveis e anexos copiados).

    `links` são os de `extrair_links(corpo)` (posições em `corpo`; links em código não entram). A unidade removida
    vem dos blocos do Markdown (CommonMark com tabelas, `_unidade`): na prosa, o parágrafo; num título, a seção;
    no item de lista, o item com os subitens; na tabela, a linha (ou a tabela, se o link está no cabeçalho); no
    callout, o callout inteiro. Tirar só o link deixaria o resto da frase ("quebrou em 2023", "Sucedida por")
    contando o que o link escondia. Títulos cuja seção ficou vazia também saem, e a remoção não deixa duas linhas
    em branco seguidas no lugar.
    """
    remover = [lk for lk in links if lk.nome not in alvos]
    if not remover:
        return corpo
    linhas = corpo.split("\n")
    inicios = list(accumulate((len(linha) + 1 for linha in linhas), initial=0))
    blocos = _blocos(corpo)
    apagar: set[int] = set()
    for lk in remover:
        apagar.update(_unidade(bisect_right(inicios, lk.inicio) - 1, blocos, linhas))
    apagar |= _titulos_esvaziados(blocos, linhas, apagar)
    return _juntar(linhas, apagar)


def _vazia(linha: str) -> bool:
    """Linha em branco, inclusive a de citação (`>`), que só separa parágrafos dentro da citação."""
    return not linha.strip(" \t>")


def _juntar(linhas: list[str], apagar: set[int]) -> str:
    """As linhas fora de `apagar`, sem deixar duas linhas vazias seguidas onde algo saiu nem uma linha `>` solta
    na borda de uma citação que perdeu o começo ou o fim."""
    saida: list[str] = []
    apagou = False
    for i, linha in enumerate(linhas):
        if i in apagar:
            apagou = True
            continue
        if _vazia(linha):
            if apagou and (not saida or _vazia(saida[-1])):
                continue
        else:
            if apagou and saida and _vazia(saida[-1]) and not linha.lstrip().startswith(">"):
                saida[-1] = ""  # a citação acabou no que saiu: a linha `>` vira a linha em branco que separa
            apagou = False
        saida.append(linha)
    while saida and _vazia(saida[-1]):
        saida.pop()
    return "\n".join(saida).strip("\n")


def _limpar_links(valor: object, alvos: Collection[str]) -> object:
    """Cópia de `valor` (frontmatter bruto) sem os textos que citam nota fora de `alvos` (`_REMOVIDO` se o próprio
    `valor` sai); itens de lista e campos que saem não deixam vaga.

    Listas e mapeamentos são sempre recriados, então a cópia nunca compartilha estado com `Nota.meta`.
    """
    if isinstance(valor, str):
        limpo = reescrever_corpo(valor, extrair_links(valor), alvos)
        return _REMOVIDO if valor and not limpo else limpo
    if isinstance(valor, list):
        itens = (_limpar_links(item, alvos) for item in valor)
        return [item for item in itens if item is not _REMOVIDO]
    if isinstance(valor, dict):
        return _limpar_mapa(valor, alvos)
    return valor


def _limpar_mapa(valor: Mapping[str, object], alvos: Collection[str]) -> dict[str, object]:
    limpos = ((chave, _limpar_links(item, alvos)) for chave, item in valor.items())
    return {chave: item for chave, item in limpos if item is not _REMOVIDO}


AVISO_REVOGADA_SEM_DATAS = "> **Revogada**: esta versão da regra não vale mais."
"""O aviso de Regra revogada na cópia sem Casos (modo anonimizado: sem as datas da vigência)."""


def _aviso_de_revogada(inicio: date, fim: date) -> str:
    return f"> **Revogada**: esta versão da regra vigorou de {inicio.isoformat()} a {fim.isoformat()} e não vale mais."


def _sem_data_de_consulta(fontes: object) -> object:
    """`fontes` sem o `consultado_em` de cada fonte (a cópia sem Casos não leva datas que o curador escreveu)."""
    if not isinstance(fontes, list):
        return fontes
    return [{k: v for k, v in f.items() if k != "consultado_em"} if isinstance(f, dict) else f for f in fontes]


def _renderizar(nota: Nota, modelo: ModeloNota, d: date, alvos: Collection[str], *, datas: bool = True) -> str:
    """Texto da nota na cópia: frontmatter limpo e corpo reescrito (docstring do módulo). Sem `datas` (a cópia sem
    Casos do modo anonimizado), a vigência das Regras (o início dela limitaria D por baixo), o aviso de revogada com
    as datas e o `consultado_em` das fontes ficam de fora; a prosa das notas não é tocada."""
    retirar = CAMPOS_DE_CURADORIA + (CAMPOS_DE_EVIDENCIA if isinstance(modelo, Licao) else ())
    meta = _limpar_mapa({campo: valor for campo, valor in nota.meta.items() if campo not in retirar}, alvos)
    corpo = reescrever_corpo(nota.corpo, nota.links, alvos)
    if not datas and "fontes" in meta:
        meta["fontes"] = _sem_data_de_consulta(meta["fontes"])
    if isinstance(modelo, Regra):
        inicio, fim = modelo.vigencia.inicio, modelo.vigencia.fim
        if fim is None or fim > d:
            meta["vigencia"] = {"inicio": inicio}
        else:
            meta["vigencia"] = {"inicio": inicio, "fim": fim}
            meta["revogada"] = True
            aviso = _aviso_de_revogada(inicio, fim) if datas else AVISO_REVOGADA_SEM_DATAS
            corpo = f"{aviso}\n\n{corpo}".rstrip("\n")
        if not datas:
            del meta["vigencia"]
    bruto = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, default_flow_style=False)
    return f"---\n{bruto}---\n\n{corpo}\n" if corpo else f"---\n{bruto}---\n"


def _termos_proibidos(nota: Nota) -> set[str]:
    """Nome e `aliases` (Properties do Obsidian) de uma nota oculta: ler qualquer um deles já é contaminação."""
    aliases = nota.meta.get("aliases")
    if isinstance(aliases, str):
        aliases = [aliases]
    extras = {a.strip() for a in aliases if isinstance(a, str) and a.strip()} if isinstance(aliases, list) else set()
    return {nota.nome} | extras


def _vazamentos(arquivos: dict[str, bytes], proibidos: Iterable[str]) -> list[tuple[str, str]]:
    """(arquivo, termo) para cada termo proibido que aparece no caminho ou no texto de um arquivo da cópia.

    Anexos de texto (`.canvas`, `.csv`, `.svg`) são lidos como as notas; anexo binário conta só pelo caminho.
    """
    termos = sorted(set(proibidos), key=lambda termo: (-len(termo), termo))
    if not termos:
        return []
    padrao = re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, termos)) + r")(?![\w-])", re.IGNORECASE)
    minusculos = {termo.lower(): termo for termo in termos}
    ocorrencias: set[tuple[str, str]] = set()
    for relativo, conteudo in arquivos.items():
        try:
            texto = f"{relativo}\n{conteudo.decode('utf-8')}"
        except UnicodeDecodeError:
            texto = relativo
        ocorrencias |= {(relativo, minusculos[m.group(0).lower()]) for m in padrao.finditer(texto)}
    return sorted(ocorrencias)


def _hash(arquivos: dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for relativo in sorted(arquivos):
        conteudo = arquivos[relativo]
        h.update(f"{relativo}\0{len(conteudo)}\0".encode())
        h.update(conteudo)
    return h.hexdigest()


def _git(raiz: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=raiz, capture_output=True, text=True, check=True).stdout


def _origem_no_git(raiz: Path) -> tuple[str | None, bool | None]:
    """(árvore de `raiz` em HEAD, se `raiz` tem mudanças fora do staging); (None, None) fora do git."""
    try:
        commit = _git(raiz, "rev-parse", "HEAD:./").strip()
        mudancas = _git(raiz, "status", "--porcelain", "--", ".", f":(exclude){PASTA_STAGING}")
    except (OSError, subprocess.CalledProcessError):
        return None, None
    return commit, bool(mudancas.strip())


def _json(origem: Origem) -> str:
    return json.dumps(origem.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _reaproveitar(copia: Path, digest: str, d: date) -> Path:
    """Devolve a cópia já gravada para o mesmo conteúdo, baixando `d` no `.origem.json` se esta D for menor.

    A leitura e a regravação acontecem com a pasta da cópia travada (`flock`): duas materializações simultâneas
    com Ds diferentes não perdem a menor. A trava é na pasta, não no arquivo, porque o arquivo é substituído.
    """
    arquivo = copia / ARQUIVO_ORIGEM
    pasta = os.open(copia, os.O_RDONLY)
    try:
        fcntl.flock(pasta, fcntl.LOCK_EX)
        origem = ler_origem(copia)
        if origem.hash != digest:
            raise CacheInvalido(f"{copia}: {ARQUIVO_ORIGEM} não confere com o conteúdo; apague a pasta para regerar")
        if d < origem.d:
            gravar_atomico(arquivo, _json(origem.model_copy(update={"d": d})))
    finally:
        os.close(pasta)  # fechar solta a trava
    return copia


def _gravar(destino: Path, d: date, digest: str, arquivos: dict[str, bytes], origem: Origem) -> Path:
    """Grava a cópia numa pasta temporária em `destino` e a renomeia para `destino/<hash>` (atômico)."""
    final = destino / digest[:16]
    destino.mkdir(parents=True, exist_ok=True)
    temporaria = Path(tempfile.mkdtemp(prefix=f".{digest[:16]}-", dir=destino))
    try:
        for relativo, conteudo in arquivos.items():
            caminho = temporaria / relativo
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_bytes(conteudo)
        (temporaria / ARQUIVO_ORIGEM).write_text(_json(origem), encoding="utf-8")
        temporaria.rename(final)
    except BaseException as erro:
        shutil.rmtree(temporaria, ignore_errors=True)
        if isinstance(erro, OSError) and final.is_dir():  # outra materialização gravou o mesmo conteúdo antes
            return _reaproveitar(final, digest, d)
        raise
    return final


def _visiveis(
    raiz: Path, d: date, politica_licoes: PoliticaLicoes, *, casos: bool = True
) -> dict[str, tuple[Nota, ModeloNota]]:
    """As notas do Vault visíveis em `d` (nome → nota e modelo validado); frontmatter inválido não entra. `casos=False`:
    nenhum Caso (modo anonimizado)."""
    visiveis: dict[str, tuple[Nota, ModeloNota]] = {}
    for nome, nota in carregar_vault(raiz).items():
        try:
            modelo = validar_nota(nota)
        except FrontmatterInvalido:
            continue
        if modelo_visivel_em(nota, modelo, d, politica_licoes, casos=casos):
            visiveis[nome] = (nota, modelo)
    return visiveis


def _proibidos(raiz: Path, visiveis: Collection[str]) -> set[str]:
    """Nome e aliases de toda nota fora da cópia, inclusive as do staging (que `carregar_vault` não lê): uma nota em
    revisão pode ter o mesmo nome de uma visível, por isso o filtro é pelo nome e não pela lista de notas. Os Diários
    ficam de fora (o nome deles é a data do pregão; ver o módulo)."""
    return {
        termo
        for nota in listar_notas(raiz, incluir_staging=True)
        if nota.nome not in visiveis and nota.meta.get("tipo") != "diario"
        for termo in _termos_proibidos(nota)
    }


def termos_ocultos(
    raiz: Path, d: date, politica_licoes: PoliticaLicoes = licoes_ocultas, *, copia: PoliticaCopia = COM_CASOS
) -> frozenset[str]:
    """Nomes e aliases das notas ocultas em `d` (as que a cópia de `d` com a política `copia` não traz): a lista que a
    guarda da cópia usa e que o scanner de vazamento do Snapshot procura (`snapshot.vazamento`). Com `SEM_CASOS`, todo
    Caso conta como oculto."""
    return frozenset(_proibidos(raiz, _visiveis(raiz, d, politica_licoes, casos=copia.casos).keys()))


def materializar(
    raiz: Path,
    d: date,
    politica_licoes: PoliticaLicoes = licoes_ocultas,
    destino: Path = COPIAS_VAULT_PADRAO,
    *,
    calendario: Calendario | None,
    copia: PoliticaCopia = COM_CASOS,
) -> Path:
    """Grava (ou reaproveita) a cópia do Vault em `raiz` como visto em `d` dentro de `destino` e devolve o caminho.

    `d` é um pregão (`temporal`); com `calendario`, uma `d` que não é pregão levanta `DataNaoEPregao`.
    `calendario` não tem padrão: pular a conferência (`calendario=None`, base sem pregões) é escolha explícita de
    quem chama (`regras.calendario.calendario_da_base`). Levanta
    também `NomeDuplicado` (nomes repetidos de notas ou de anexos), `VazamentoNaCopia` (nome ou alias de nota
    oculta que a reescrita não alcança), `CacheInvalido` (pasta da cópia corrompida), `CalendarioIndisponivel`
    (`d` fora do calendário) e `FileNotFoundError` (Vault inexistente).

    `copia=SEM_CASOS` (modo anonimizado do PRD `analista`, RF-07): nenhum Caso entra, todos contam como ocultos (o
    que os cita sai da cópia, e a guarda procura os nomes deles), e as datas que o materializador escreve ou que são
    campo de frontmatter saem (vigência das Regras, aviso de revogada, `consultado_em` das fontes; ver
    `_renderizar`). O cache separa as duas cópias pelo conteúdo.
    """
    if calendario is not None and not calendario.eh_pregao(d):
        raise DataNaoEPregao(f"{d.isoformat()} não é pregão: a Data de decisão D é o fechamento de um pregão")
    visiveis = _visiveis(raiz, d, politica_licoes, casos=copia.casos)
    anexos = anexos_por_nome(raiz)
    alvos = visiveis.keys() | anexos.keys()

    arquivos: dict[str, bytes] = {}
    linkados: set[str] = set()
    for nota, modelo in visiveis.values():
        texto = _renderizar(nota, modelo, d, alvos, datas=copia.datas)
        arquivos[nota.caminho.relative_to(raiz).as_posix()] = texto.encode("utf-8")
        # Links que sobreviveram à reescrita, do corpo e do frontmatter: só esses anexos entram na cópia.
        linkados |= {lk.nome for lk in extrair_links(texto) if lk.nome in anexos and lk.nome not in visiveis}
    notas_copiadas = sorted(arquivos)
    copiados = sorted(anexos[nome].relative_to(raiz).as_posix() for nome in linkados)
    for relativo in copiados:
        arquivos[relativo] = (raiz / relativo).read_bytes()

    if vazamentos := _vazamentos(arquivos, _proibidos(raiz, visiveis.keys())):
        raise VazamentoNaCopia(vazamentos)

    digest = _hash(arquivos)
    final = destino / digest[:16]
    if final.exists():
        return _reaproveitar(final, digest, d)
    commit, alterado = _origem_no_git(raiz)
    origem = Origem(
        hash=digest, commit=commit, alterado=alterado, d=d, notas=tuple(notas_copiadas), anexos=tuple(copiados)
    )
    return _gravar(destino, d, digest, arquivos, origem)
