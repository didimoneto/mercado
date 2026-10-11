"""Brutos da fonte `b3_proventos`: consultas à B3, nomes no armazém e leitura/validação dos JSON.

Serviços `listedCompaniesProxy/CompanyCall` da B3 (não documentados; docs/fontes-de-dados.md), com os
parâmetros em base64:

- `GetInitialCompanies`: lista de empresas listadas (código de 4 caracteres e nome de pregão), paginada.
- `GetListedCashDividends`: dividendos, JCP e rendimentos desde ~1996, por **nome de pregão** exato
  (`tradingName`, sem diferenciar maiúsculas nem pontuação: "AMBEV S.A.", "AMBEV SA" e "AMBEV S A" dão os
  mesmos 40 registros), paginado (no máximo 120 por página). A barra é a exceção: o nome de pregão "AMBEV S/A",
  como a própria lista da B3 o informa, volta com 0 registros; por isso a consulta usa `nome_para_consulta`
  ("S/A" -> "SA"). Cada linha traz a espécie (`typeStock` ON/PN/PNA...), não o ticker nem o ISIN, e não
  traz a data de pagamento.
- `GetListedSupplementCompany`: desdobramentos, grupamentos, bonificações e subscrições por ISIN, mais
  os proventos em dinheiro recentes com data de pagamento (só para preencher `data_pagamento`). Emissor
  desconhecido volta com corpo vazio.

Brutos (`raw/b3_proventos/`, cópia datada a cada carga, um arquivo por página):
`empresas/p001_AAAA-MM-DD.json`, `dinheiro/<EMISSOR>/<NOME>/p001_AAAA-MM-DD.json` (o slug do nome
consultado, `nome_para_consulta`, entra no caminho: "AMBEV S/A" -> `AMBEV_SA`; cópias antigas em `AMBEV_S_A`
continuam no armazém como outra consulta do mesmo emissor) e `eventos/<EMISSOR>_AAAA-MM-DD.json`. Uma
**consulta** é (endpoint, emissor, nome); uma **cópia** é o conjunto de páginas de uma consulta num dia. A
normalização fica em `mercado.fontes.b3_proventos`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Literal, NamedTuple

from mercado.fontes import ItemDownload
from mercado.fontes.b3_json import ErroFormatoB3, ler_json, parametros_b3, url_b3
from mercado.raw.armazem import ResultadoDownload

FONTE = "b3_proventos"
_PROXY = "listedCompaniesProxy/CompanyCall"
SERVICO_EMPRESAS = f"{_PROXY}/GetInitialCompanies"
SERVICO_DINHEIRO = f"{_PROXY}/GetListedCashDividends"
SERVICO_EVENTOS = f"{_PROXY}/GetListedSupplementCompany"

_EMISSOR = re.compile(r"^[A-Z0-9]{4}$")
_CAMINHO = re.compile(
    rf"^{FONTE}/(?:empresas/p(?P<pe>\d{{3}})|dinheiro/(?P<ed>[A-Z0-9]{{4}})/(?P<nome>[A-Z0-9_]+)/p(?P<pd>\d{{3}})"
    r"|eventos/(?P<ee>[A-Z0-9]{4}))_(?P<dia>\d{4}-\d{2}-\d{2})\.json$"
)
_PAGINA_1 = "p001.json"

Endpoint = Literal["empresas", "dinheiro", "eventos"]


class Consulta(NamedTuple):
    """Uma consulta paginada: o endpoint, o emissor ("" na lista de empresas) e o slug do nome de pregão
    ("" fora de `dinheiro`). As páginas de uma cópia datada compartilham a mesma consulta."""

    endpoint: Endpoint
    emissor: str
    nome: str


@dataclass(frozen=True, order=True)
class Emissor:
    """Um emissor a consultar: código de 4 caracteres e o nome de pregão (da lista da B3 ou o NOMRES do COTAHIST;
    o GetListedCashDividends recebe `nome_para_consulta` dele)."""

    codigo: str
    nome_pregao: str

    def __post_init__(self) -> None:
        if not _EMISSOR.fullmatch(self.codigo) or not _slug(self.nome_pregao):
            raise ValueError(f"emissor inválido: {self.codigo!r} / {self.nome_pregao!r}")


_S_BARRA_A = re.compile(r"\bS/A\b")


def nome_para_consulta(nome_pregao: str) -> str:
    """O `tradingName` que o GetListedCashDividends reconhece: "S/A" vira "SA" (com a barra a B3 devolve 0
    registros; conferido em 10/10/2026 com os nomes "S/A" da lista: AMBEV, KLABIN, CURY, OUROFINO, LIGHT, IMC e
    EMBPAR passam de 0 para 4–219 registros, os mesmos de "S.A."). "SA" e não "S.A." para o slug do caminho do
    bruto mudar junto com a URL (o armazém recusa outra URL no mesmo caminho)."""
    return _S_BARRA_A.sub("SA", nome_pregao)


def _slug(nome: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", nome.upper()).strip("_")


@dataclass(frozen=True, order=True)
class BrutoProvento:
    """Uma página de uma cópia datada: a lista de empresas, os proventos em dinheiro ou os eventos."""

    endpoint: Endpoint
    emissor: str  # "" na lista de empresas
    nome: str  # slug do nome de pregão consultado (só em `dinheiro`)
    pagina: int
    dia: date

    @property
    def consulta(self) -> Consulta:
        return Consulta(self.endpoint, self.emissor, self.nome)

    @classmethod
    def do_caminho(cls, caminho: str) -> BrutoProvento | None:
        """A página pelo `caminho` do manifesto (`b3_proventos/eventos/PETR_2026-10-09.json`); None se não casa."""
        casamento = _CAMINHO.fullmatch(caminho)
        if casamento is None:
            return None
        g = casamento.groupdict()
        try:
            dia = date.fromisoformat(g["dia"])
        except ValueError:
            return None
        if g["pe"] is not None:
            return cls("empresas", "", "", int(g["pe"]), dia)
        if g["ed"] is not None:
            return cls("dinheiro", g["ed"], g["nome"], int(g["pd"]), dia)
        return cls("eventos", g["ee"], "", 1, dia)


def item_empresas(pagina: int, tamanho: int) -> ItemDownload:
    parametros = {"language": "pt-br", "pageNumber": pagina, "pageSize": tamanho}
    return ItemDownload(FONTE, url_b3(SERVICO_EMPRESAS, parametros), f"empresas/p{pagina:03d}.json", datado=True)


def item_dinheiro(emissor: Emissor, pagina: int, tamanho: int) -> ItemDownload:
    consultado = nome_para_consulta(emissor.nome_pregao)
    parametros = {"language": "pt-br", "pageNumber": pagina, "pageSize": tamanho, "tradingName": consultado}
    nome = f"dinheiro/{emissor.codigo}/{_slug(consultado)}/p{pagina:03d}.json"
    return ItemDownload(FONTE, url_b3(SERVICO_DINHEIRO, parametros), nome, datado=True)


def item_eventos(emissor: Emissor) -> ItemDownload:
    parametros = {"issuingCompany": emissor.codigo, "language": "pt-br"}
    return ItemDownload(FONTE, url_b3(SERVICO_EVENTOS, parametros), f"eventos/{emissor.codigo}.json", datado=True)


def eh_pagina_1(item: ItemDownload) -> bool:
    """Se `item` é a página 1 de uma consulta paginada (empresas ou dinheiro)."""
    return item.nome is not None and item.nome.endswith(_PAGINA_1)


def outra_pagina(item: ItemDownload, pagina: int) -> ItemDownload:
    """A mesma consulta paginada de `item` (uma página 1), na página `pagina`."""
    if item.nome is None or not item.nome.endswith(_PAGINA_1):
        raise ValueError(f"{item.url}: não é a página 1 de uma consulta paginada")
    servico, parametros = parametros_b3(item.url)
    nome = item.nome.removesuffix(_PAGINA_1) + f"p{pagina:03d}.json"
    return replace(item, url=url_b3(servico, {**parametros, "pageNumber": pagina}), nome=nome)


# --- leitura dos JSON --------------------------------------------------------------------------


@dataclass(frozen=True)
class Pagina:
    total_registros: int
    total_paginas: int
    resultados: list[dict[str, Any]]


def ler_pagina(conteudo: bytes, onde: str) -> Pagina:
    """Uma página de `GetInitialCompanies`/`GetListedCashDividends`. `totalRecords` nulo (o que a B3
    devolve, por exemplo, com pageSize acima do limite) é erro, nunca "zero proventos"."""
    dados = ler_json(conteudo, onde)
    pagina = dados.get("page") if isinstance(dados, dict) else None
    if not isinstance(pagina, dict) or not isinstance(dados.get("results"), list):
        raise ErroFormatoB3(f"{onde}: esperado um objeto com 'page' e 'results'")
    total, paginas = pagina.get("totalRecords"), pagina.get("totalPages")
    if not isinstance(total, int) or not isinstance(paginas, int) or total < 0 or paginas < 0:
        raise ErroFormatoB3(f"{onde}: totalRecords/totalPages inválidos ({total!r}, {paginas!r})")
    if (total == 0) != (paginas == 0):
        raise ErroFormatoB3(f"{onde}: {total} registros em {paginas} páginas")
    resultados = dados["results"]
    if not all(isinstance(r, dict) for r in resultados):
        raise ErroFormatoB3(f"{onde}: 'results' com item que não é objeto")
    return Pagina(total, paginas, resultados)


def juntar_paginas(paginas: Mapping[int, Pagina], onde: str) -> list[dict[str, Any]]:
    """Resultados de uma consulta completa (páginas 1..totalPages do mesmo dia, somando o total)."""
    if 1 not in paginas:
        raise ErroFormatoB3(f"{onde}: falta a página 1")
    primeira = paginas[1]
    esperadas = set(range(1, max(primeira.total_paginas, 1) + 1))
    if set(paginas) != esperadas:
        raise ErroFormatoB3(f"{onde}: páginas {sorted(paginas)} em vez de {sorted(esperadas)}")
    resultados = [r for n in sorted(paginas) for r in paginas[n].resultados]
    if any(p.total_registros != primeira.total_registros for p in paginas.values()):
        raise ErroFormatoB3(f"{onde}: o total de registros muda entre as páginas")
    if len(resultados) != primeira.total_registros:
        raise ErroFormatoB3(f"{onde}: {len(resultados)} registros em vez de {primeira.total_registros}")
    return resultados


def ler_eventos(conteudo: bytes, onde: str) -> dict[str, list[dict[str, Any]]]:
    """`stockDividends`, `subscriptions` e `cashDividends` do GetListedSupplementCompany (vazios se o
    emissor é desconhecido: corpo vazio ou lista vazia)."""
    dados = ler_json(conteudo, onde)
    vazio: dict[str, list[dict[str, Any]]] = {"stockDividends": [], "subscriptions": [], "cashDividends": []}
    if dados is None or dados == []:
        return vazio
    if not isinstance(dados, list) or len(dados) != 1 or not isinstance(dados[0], dict):
        raise ErroFormatoB3(f"{onde}: esperado uma lista com um objeto")
    listas = {}
    for chave in vazio:
        valor = dados[0].get(chave)
        if valor is None:
            valor = []
        if not isinstance(valor, list) or not all(isinstance(v, dict) for v in valor):
            raise ErroFormatoB3(f"{onde}: '{chave}' não é lista de objetos")
        listas[chave] = valor
    return listas


def ler_copia_paginada(paginas: Mapping[int, ResultadoDownload], onde: str) -> list[dict[str, Any]]:
    """Resultados de uma cópia de empresas ou de dinheiro (páginas do armazém de um mesmo dia)."""
    lidas = {n: ler_pagina(r.caminho.read_bytes(), f"{onde} p{n}") for n, r in paginas.items()}
    return juntar_paginas(lidas, onde)


def ler_copia_eventos(paginas: Mapping[int, ResultadoDownload], onde: str) -> dict[str, list[dict[str, Any]]]:
    """As listas de uma cópia de eventos (um arquivo só)."""
    if set(paginas) != {1}:
        raise ErroFormatoB3(f"{onde}: eventos com páginas {sorted(paginas)}")
    return ler_eventos(paginas[1].caminho.read_bytes(), onde)


def validar_copia(endpoint: Endpoint, paginas: Mapping[int, ResultadoDownload], onde: str) -> None:
    """Levanta `ErroFormatoB3` se a cópia está incompleta ou fora do formato."""
    if endpoint == "eventos":
        ler_copia_eventos(paginas, onde)
    else:
        ler_copia_paginada(paginas, onde)
