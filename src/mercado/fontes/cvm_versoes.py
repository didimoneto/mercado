"""Fonte `cvm_versoes`: as versões de DFP/ITR que os CSVs da CVM já perderam (ADR 0006).

O índice de cada ZIP DFP/ITR tem uma linha por versão entregue; os CSVs só trazem a última. Toda versão menor
que a última de um documento é baixada pelo documento do ENET (o LINK_DOC do índice, montado aqui a partir do
ID_DOC e em https: o http do LINK_DOC tem a conexão derrubada). O ENET gera um ZIP na hora com o PDF (até
~10 MB, o grosso do download), que é descartado antes de o armazém registrar o bruto
(`raw.extracao.regravar_zip_sem` como `preparar`), e os dados estruturados em um de dois formatos:

- **novo** (`<CDCVM><DFP|ITR><dd-mm-aaaa>v<N>.xml`, raiz `XmlDemonstracoesFinanceiras` na DFP e
  `XmlInformacoesTrimestraisFinanceiras` no ITR): `DadosDFP`/`DadosITR`
  com as datas dos períodos, `EscalaMoeda` e `EscalaQtdAcoes` (1 = unidade, 2 = mil), a composição do capital
  e as demonstrações em `DfIndividuais`/`DfConsolidadas`, cada conta em `<Conta>` com valores em texto pt-BR
  (`33.042.568`, `-1.234`, `0,95`; às vezes sem milhar). Contas com descrição vazia são posições não usadas do
  plano (ficam de fora, como no CSV); valor vazio numa conta descrita é zero (o CSV traz 0).
- **antigo** (até ~2011): um ZIP interno `.itr`/`.dfp` com `InfoFinaDFin.xml` (uma linha por conta:
  `CodigoTipoDemonstracaoFinanceira` 2 BPA, 3 BPP, 4 DRE, 5 DRA, 6 DFC_MD, 7 DFC_MI, 8 DMPL, 9 DVA;
  `CodigoTipoInformacaoFinanceira` 1 individual, 2 consolidado; `ValorConta1..12`), `PeriodoDemonstracao
  Financeira.xml` e `Documento.xml` (escalas). **`ValorContaN` é o valor do período com
  `NumeroIdentificacaoPeriodo` = N** (conferido conta a conta contra o CSV nas fixtures da Energisa: ITR 3T2011
  e DFP 2010). Do documento valem os períodos que terminam na data de referência: no balanço, o de menor
  número (no ITR, o do trimestre; o acumulado vem zerado); nas demais, o que começa no início do exercício
  (`acumulado`) e, só na DRE, o do trimestre (`trimestre`), quando diferentes (DFC e DVA do ITR só têm o
  acumulado, como no CSV).

Os dois formatos são lidos com `defusedxml` e viram as mesmas linhas de `demonstracoes` e `capital`, com a
versão, o ID_DOC e o DT_RECEB do índice (`publicado_em`; `liberado_em` = o pregão seguinte). A última versão
lida do XML reproduz o CSV conta a conta (valor, período, datas, descrição e escala; `comparar_com_csv`); só a
marca de conta fixa diverge nas contas 3.99 (lucro por ação), fixas no XML e livres no CSV.

Quem chama passa o índice (todas as versões de cada documento; `CvmDemonstracoesFonte.indice`) a `pendentes` e a
`normalizar`: a carga combinada (`fontes.cvm.carregar_demonstracoes`) o lê uma vez para a fila e usa o índice de
cada ano ao normalizar o ano.

A fila (`pendentes`) é retomável pelo manifesto (versão com bruto ok não volta), começa pelas companhias
prioritárias (as que já estiveram no Universo, quando a Tarefa 7.0 existir; até lá quem chama passa os CNPJs) e
pode ser limitada por carga (`maximo`). Respeita o limite de 0,5 req/s do host (`config/dados.yaml`).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import partial
from pathlib import PurePosixPath
from xml.etree.ElementTree import Element

import polars as pl
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from mercado.fontes import ItemDownload, baixar_item
from mercado.fontes.cvm_comum import (
    COM_TRIMESTRE,
    SALDOS,
    SCHEMA_CAPITAL_DOCUMENTO,
    SCHEMA_CONTAS,
    ErroFormatoCvm,
    finalizar_cvm,
    juntar,
    uma_linha_por_conta,
)
from mercado.raw.armazem import Armazem, ResultadoDownload
from mercado.raw.extracao import ZipRecusado
from mercado.regras.calendario import Calendario
from mercado.regras.fundamentos import MULTIPLICADOR_ESCALA
from mercado.tabelas.registro import REGISTRO

log = logging.getLogger(__name__)

FONTE = "cvm_versoes"
URL_DOCUMENTO = (
    "https://www.rad.cvm.gov.br/ENETCONSULTA/frmDownloadDocumento.aspx"
    "?CodigoInstituicao=1&NumeroSequencialDocumento={id_doc}"
)
TABELA_DEMONSTRACOES = REGISTRO["demonstracoes"]
TABELA_CAPITAL = REGISTRO["capital"]

_ESCALAS = {"1": "UNIDADE", "2": "MIL"}  # EscalaMoeda/EscalaQtdAcoes (novo), CodigoEscala* (antigo)
_XML_NOVO = re.compile(r"^\d{6}(DFP|ITR)\d{2}-\d{2}-\d{4}v\d+\.xml$", re.IGNORECASE)
_INTERNO_ANTIGO = re.compile(r"^[^/]+\.(itr|dfp)$", re.IGNORECASE)
_CAMINHO = re.compile(rf"^{FONTE}/(DFP|ITR)/(\d{{4}})/(\d+)\.zip$")
_NUMERO_BR = re.compile(r"^-?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$")

# Formato novo: seção -> demonstração (a DFC se divide pelo `Metodo`); DRA e DMPL não são carregadas.
_SECOES_NOVO = {
    "BalancoPatrimonialAtivo": "BPA",
    "BalancoPatrimonialPassivo": "BPP",
    "DemonstracaoResultado": "DRE",
    "DemonstracaoFluxoCaixa": "DFC",
    "DemonstracaoValorAdicionado": "DVA",
}
_METODOS_DFC = {"Indireto": "DFC_MI", "Direto": "DFC_MD"}
_RAIZ_NOVO = {"DFP": "XmlDemonstracoesFinanceiras", "ITR": "XmlInformacoesTrimestraisFinanceiras"}
_GRUPOS_NOVO = {"DfIndividuais": False, "DfConsolidadas": True}
# Formato antigo: CodigoTipoDemonstracaoFinanceira -> demonstração; CodigoTipoInformacaoFinanceira -> consolidado.
_DEMONSTRACOES_ANTIGO = {"2": "BPA", "3": "BPP", "4": "DRE", "6": "DFC_MD", "7": "DFC_MI", "9": "DVA"}
_INFORMACOES_ANTIGO = {"1": False, "2": True}
_IGNORADAS_ANTIGO = {"5", "8"}  # DRA, DMPL


@dataclass(frozen=True, order=True)
class VersaoDocumento:
    """Uma versão de um documento DFP/ITR no índice, identificada pelo ID_DOC do ENET."""

    tipo: str
    ano: int  # ano da data de referência (pasta do bruto)
    id_doc: int

    @property
    def url(self) -> str:
        return URL_DOCUMENTO.format(id_doc=self.id_doc)

    @property
    def nome(self) -> str:
        return f"{self.tipo}/{self.ano}/{self.id_doc}.zip"

    @classmethod
    def do_caminho(cls, caminho: str) -> VersaoDocumento | None:
        casamento = _CAMINHO.fullmatch(caminho)
        if casamento is None:
            return None
        tipo, ano, id_doc = casamento.groups()
        return cls(tipo, int(ano), int(id_doc))


@dataclass(frozen=True)
class ContextoDocumento:
    """O que o índice diz da versão (o XML é conferido contra isso)."""

    cnpj: str
    tipo: str
    dt_refer: date
    versao: int
    id_doc: int
    dt_receb: date


@dataclass(frozen=True)
class CapitalXml:
    escala_qtd: str
    qtd_on: int
    qtd_pn: int
    qtd_total: int
    tesouraria_on: int
    tesouraria_pn: int
    tesouraria_total: int


@dataclass(frozen=True)
class DocumentoXml:
    """Contas (colunas próprias de `demonstracoes` sem `id_doc`) e composição do capital de um documento."""

    formato: str  # `novo` ou `antigo`
    contas: pl.DataFrame
    capital: CapitalXml | None


@dataclass
class ResumoVersoes:
    """Diagnóstico das versões (log e, na Tarefa 8.0, relatório de qualidade)."""

    lidas: int = 0
    erros: dict[int, str] = field(default_factory=dict)  # id_doc -> motivo (versão fica indisponível)
    contas_repetidas: int = 0


def eh_pdf(nome: str) -> bool:
    return PurePosixPath(nome).suffix.lower() == ".pdf"


def versoes_anteriores(indice: pl.DataFrame) -> pl.DataFrame:
    """As linhas do índice com versão menor que a última do documento (as que os CSVs não trazem)."""
    ultima = pl.col("versao").max().over("cnpj", "tipo", "dt_refer")
    return indice.filter(pl.col("versao") < ultima)


class CvmVersoesFonte:
    """Versões anteriores de DFP/ITR (ENET): pendentes -> baixar (sem o PDF) -> disponíveis -> normalizar.

    `pendentes` e `normalizar` recebem o índice (todas as versões; ver `CvmDemonstracoesFonte.indice`).
    `prioritarios` (CNPJs com 14 dígitos) vêm primeiro na fila; `maximo` limita os itens por chamada de `pendentes`.
    """

    nome = FONTE

    def __init__(
        self,
        armazem: Armazem,
        cal: Calendario,
        *,
        prioritarios: Collection[str] = (),
        maximo: int | None = None,
    ):
        self._armazem = armazem
        self._cal = cal
        self._prioritarios = frozenset(prioritarios)
        self._maximo = maximo
        self._sem_pdf = partial(armazem.regravar_zip_sem, descartar=eh_pdf)

    def item(self, versao: VersaoDocumento) -> ItemDownload:
        return ItemDownload(FONTE, versao.url, versao.nome, preparar=self._sem_pdf)

    def pendentes(self, ate: date, indice: pl.DataFrame) -> list[ItemDownload]:
        """Versões do `indice` anteriores à última, com data de referência até `ate`, ainda sem bruto ok;
        prioritárias primeiro, depois da data de referência mais recente para a mais antiga."""
        anteriores = versoes_anteriores(indice).filter(pl.col("dt_refer") <= ate)
        ordem = anteriores.with_columns(pl.col("cnpj").is_in(list(self._prioritarios)).alias("_prioritario")).sort(
            ["_prioritario", "dt_refer", "id_doc"], descending=[True, True, False]
        )
        itens: list[ItemDownload] = []
        for linha in ordem.iter_rows(named=True):
            versao = VersaoDocumento(linha["tipo"], linha["dt_refer"].year, linha["id_doc"])
            if self._armazem.tem_ok(FONTE, versao.url, versao.nome):
                continue
            itens.append(self.item(versao))
            if self._maximo is not None and len(itens) >= self._maximo:
                break
        return itens

    def baixar(self, item: ItemDownload) -> ResultadoDownload:
        return baixar_item(self._armazem, item)

    def disponiveis(self) -> dict[VersaoDocumento, ResultadoDownload]:
        """Brutos ok conferidos com o disco (um por ID_DOC)."""
        brutos: dict[VersaoDocumento, ResultadoDownload] = {}
        for linha in self._armazem.manifesto(FONTE):
            if not linha.ok:
                continue
            versao = VersaoDocumento.do_caminho(linha.caminho)
            if versao is None:
                log.warning("%s: bruto com nome inesperado ignorado: %s", FONTE, linha.caminho)
                continue
            if versao in brutos:
                continue
            bruto = self._armazem.conferir(linha)
            if bruto is not None:
                brutos[versao] = bruto
        return brutos

    def normalizar(
        self,
        brutos: Mapping[VersaoDocumento, ResultadoDownload],
        indice: pl.DataFrame,
        *,
        resumo: ResumoVersoes | None = None,
    ) -> dict[str, pl.DataFrame]:
        """`demonstracoes` e `capital` das versões recebidas que estão no `indice` e são lidas sem erro.

        Um documento fora do formato não interrompe os outros: o motivo vai para `resumo.erros` e a versão
        fica indisponível (na carga combinada, a versão disponível seguinte fica `revisado`).
        """
        resumo = resumo if resumo is not None else ResumoVersoes()
        contextos = _contextos(indice)
        demonstracoes, capitais = [], []
        for versao, bruto in sorted(brutos.items()):
            contexto = contextos.get(versao.id_doc)
            if contexto is None:
                resumo.erros[versao.id_doc] = "ID_DOC fora do índice atual"
                continue
            try:
                documento = ler_documento(self._armazem, bruto, contexto)
            except ErroFormatoCvm as erro:
                log.error("%s: versão %d ilegível: %s", FONTE, versao.id_doc, erro)
                resumo.erros[versao.id_doc] = str(erro)
                continue
            resumo.lidas += 1
            contas, repetidas = uma_linha_por_conta(documento.contas)
            resumo.contas_repetidas += repetidas
            demonstracoes.append(self._linhas(contas, contexto, bruto, TABELA_DEMONSTRACOES.schema))
            if documento.capital is not None:
                capitais.append(
                    self._linhas(_capital_df(documento.capital, contexto), contexto, bruto, TABELA_CAPITAL.schema)
                )
        return {
            TABELA_DEMONSTRACOES.nome: juntar(demonstracoes, TABELA_DEMONSTRACOES.schema),
            TABELA_CAPITAL.nome: juntar(capitais, TABELA_CAPITAL.schema),
        }

    def _linhas(
        self, linhas: pl.DataFrame, contexto: ContextoDocumento, bruto: ResultadoDownload, schema: pl.Schema
    ) -> pl.DataFrame:
        df = linhas.with_columns(
            pl.lit(contexto.id_doc, schema["id_doc"]).alias("id_doc"),
            pl.lit(contexto.dt_receb, schema["publicado_em"]).alias("publicado_em"),
        )
        return finalizar_cvm(schema, df, fonte=FONTE, carga_id=bruto.carga_id, cal=self._cal)


def _contextos(indice: pl.DataFrame) -> dict[int, ContextoDocumento]:
    return {
        linha["id_doc"]: ContextoDocumento(
            linha["cnpj"], linha["tipo"], linha["dt_refer"], linha["versao"], linha["id_doc"], linha["dt_receb"]
        )
        for linha in indice.iter_rows(named=True)
    }


def _capital_df(capital: CapitalXml, contexto: ContextoDocumento) -> pl.DataFrame:
    identificacao = {
        "cnpj": contexto.cnpj,
        "tipo": contexto.tipo,
        "dt_refer": contexto.dt_refer,
        "versao": contexto.versao,
    }
    return pl.DataFrame([{**identificacao, **asdict(capital)}], schema=SCHEMA_CAPITAL_DOCUMENTO)


# --- leitura dos documentos ------------------------------------------------------------------------------


def ler_documento(armazem: Armazem, bruto: ResultadoDownload, contexto: ContextoDocumento) -> DocumentoXml:
    """Lê a versão (formato novo ou antigo, pelo conteúdo do ZIP). Qualquer problema vira `ErroFormatoCvm`."""
    try:
        nomes = armazem.listar_zip(bruto)
        novos = [n for n in nomes if _XML_NOVO.fullmatch(n)]
        antigos = [n for n in nomes if _INTERNO_ANTIGO.fullmatch(n)]
        if len(novos) == 1 and not antigos:
            return ler_xml_novo(armazem.ler_do_zip(bruto, novos[0]), contexto)
        if len(antigos) == 1 and not novos:
            interno = antigos[0]

            def ler(nome: str) -> bytes:
                return armazem.ler_do_zip(bruto, interno, nome)

            return ler_xml_antigo(ler, contexto)
    except ZipRecusado as erro:
        raise ErroFormatoCvm(f"documento {contexto.id_doc}: {erro}") from erro
    raise ErroFormatoCvm(f"documento {contexto.id_doc}: formato não reconhecido (entradas {nomes})")


def _raiz(conteudo: bytes, onde: str) -> Element:
    try:
        raiz: Element = ElementTree.fromstring(conteudo)
    except (ElementTree.ParseError, DefusedXmlException) as erro:
        raise ErroFormatoCvm(f"{onde}: XML inválido ({erro})") from erro
    return raiz


def _texto(elemento: Element | None, caminho: str, onde: str) -> str:
    if elemento is None or (achado := elemento.find(caminho)) is None:
        raise ErroFormatoCvm(f"{onde}: sem {caminho}")
    return (achado.text or "").strip()


def numero_br(texto: str, onde: str) -> Decimal:
    """`33.042.568` / `-1.234` / `0,95` / `32399315` -> Decimal (vazio = zero)."""
    texto = texto.strip()
    if not texto:
        return Decimal(0)
    if not _NUMERO_BR.fullmatch(texto):
        raise ErroFormatoCvm(f"{onde}: número fora do formato pt-BR: {texto!r}")
    return Decimal(texto.replace(".", "").replace(",", "."))


def _data_br(texto: str, onde: str) -> date:
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date()
    except ValueError as erro:
        raise ErroFormatoCvm(f"{onde}: data fora do formato dd/mm/aaaa: {texto!r}") from erro


def _escala(codigo: str, onde: str) -> str:
    escala = _ESCALAS.get(codigo)
    if escala is None:
        raise ErroFormatoCvm(f"{onde}: escala desconhecida {codigo!r}")
    return escala


def _inteiro(texto: str, onde: str) -> int:
    valor = numero_br(texto, onde)
    if valor != valor.to_integral_value():
        raise ErroFormatoCvm(f"{onde}: quantidade de ações não inteira: {texto!r}")
    return int(valor)


def _capital(escala_qtd: str, textos: Iterable[str], onde: str) -> CapitalXml:
    """Composição do capital a partir dos seis textos (ON, PN, total; tesouraria ON, PN, total)."""
    valores = [_inteiro(t, onde) for t in textos]
    if len(valores) != 6:
        raise ErroFormatoCvm(f"{onde}: composição do capital incompleta")
    return CapitalXml(escala_qtd, *valores)


@dataclass(frozen=True)
class _Periodo:
    """Um período lido do documento: o nome em `demonstracoes` e as datas."""

    periodo: str  # `saldo`, `acumulado`, `trimestre`
    inicio: date | None
    fim: date


def _linhas_contas(
    registros: Iterable[tuple[str, bool, str, str, bool, _Periodo, Decimal]],
    contexto: ContextoDocumento,
    escala: str,
    onde: str,
) -> pl.DataFrame:
    """(demonstração, consolidado, código, descrição, conta fixa, período, valor) -> DataFrame de contas."""
    linhas = [
        {
            "cnpj": contexto.cnpj,
            "tipo": contexto.tipo,
            "dt_refer": contexto.dt_refer,
            "versao": contexto.versao,
            "demonstracao": demonstracao,
            "consolidado": consolidado,
            "cd_conta": codigo,
            "dt_ini_exerc": periodo.inicio,
            "dt_fim_exerc": periodo.fim,
            "ds_conta": descricao,
            "vl_conta": valor,
            "escala": escala,
            "conta_fixa": fixa,
            "periodo": periodo.periodo,
        }
        for demonstracao, consolidado, codigo, descricao, fixa, periodo, valor in registros
    ]
    try:
        return pl.DataFrame(linhas, schema=SCHEMA_CONTAS)
    except (pl.exceptions.PolarsError, InvalidOperation, OverflowError) as erro:
        raise ErroFormatoCvm(f"{onde}: valor fora do tipo das contas ({erro})") from erro


def ler_xml_novo(conteudo: bytes, contexto: ContextoDocumento) -> DocumentoXml:
    """Formato novo (`XmlDemonstracoesFinanceiras`): ver o docstring do módulo."""
    onde = f"documento {contexto.id_doc}"
    raiz = _raiz(conteudo, onde)
    if raiz.tag != _RAIZ_NOVO[contexto.tipo]:
        raise ErroFormatoCvm(f"{onde}: raiz {raiz.tag} inesperada para {contexto.tipo}")
    dados = raiz.find(f"Dados{contexto.tipo}")
    if dados is None:
        raise ErroFormatoCvm(f"{onde}: sem Dados{contexto.tipo}")
    referencia = _data_br(_texto(dados, "DataReferencia", onde), onde)
    versao = _texto(raiz, "Documento/VersaoDocumento", onde)
    if referencia != contexto.dt_refer or versao != str(contexto.versao):
        raise ErroFormatoCvm(
            f"{onde}: XML de {referencia} v{versao}, índice diz {contexto.dt_refer} v{contexto.versao}"
        )
    escala = _escala(_texto(dados, "EscalaMoeda", onde), onde)
    periodos = _periodos_novo(dados, contexto.tipo, referencia, onde)
    formulario = dados.find("Formulario")
    if formulario is None:
        raise ErroFormatoCvm(f"{onde}: sem Formulario")
    registros = []
    for grupo, consolidado in _GRUPOS_NOVO.items():
        elemento_grupo = formulario.find(grupo)
        if elemento_grupo is None:
            continue
        for secao, demonstracao in _SECOES_NOVO.items():
            elemento = elemento_grupo.find(secao)
            if elemento is None:
                continue
            for conta in elemento.findall("Conta"):
                descricao = _texto(conta, "DescricaoConta", onde)
                if not descricao:
                    continue  # posição do plano não usada pela companhia (não está no CSV)
                nome = demonstracao
                if demonstracao == "DFC":
                    metodo = _texto(conta, "Metodo", onde)
                    if metodo not in _METODOS_DFC:
                        raise ErroFormatoCvm(f"{onde}: método da DFC desconhecido {metodo!r}")
                    nome = _METODOS_DFC[metodo]
                codigo = _texto(conta, "CodigoConta", onde)
                fixa = _texto(conta, "ContaFixa", onde).lower() == "true"
                for campo in conta:
                    periodo = periodos.get((campo.tag, demonstracao in SALDOS))
                    if periodo is not None:
                        registros.append(
                            (nome, consolidado, codigo, descricao, fixa, periodo, numero_br(campo.text or "", onde))
                        )
    contas = _linhas_contas(registros, contexto, escala, onde)
    capital = None
    composicao = formulario.find("DadosEmpresa/ComposicaoCapital")
    if composicao is not None:
        escala_qtd = _escala(_texto(dados, "EscalaQtdAcoes", onde), onde)
        capital = _capital(
            escala_qtd,
            (
                _texto(composicao, c, onde)
                for c in (
                    "CaptalIntegralizado/Ordinarias",
                    "CaptalIntegralizado/Preferenciais",
                    "CaptalIntegralizado/QtdeTotalAcoes",
                    "Tesouraria/Ordinarias",
                    "Tesouraria/Preferenciais",
                    "Tesouraria/QtdeTotalAcoes",
                )
            ),  # fmt: skip
            onde=onde,
        )
    return DocumentoXml("novo", contas, capital)


def _periodos_novo(dados: Element, tipo: str, referencia: date, onde: str) -> dict[tuple[str, bool], _Periodo]:
    """(elemento do valor, é balanço) -> período, só os do próprio documento (o comparativo fica de fora)."""
    if tipo == "DFP":
        inicio = _data_br(_texto(dados, "DtInicioUltimoExercicioSocial", onde), onde)
        fim = _data_br(_texto(dados, "DtFimUltimoExercicioSocial", onde), onde)
        return {
            ("UltimoExercicio", True): _Periodo("saldo", None, fim),
            ("UltimoExercicio", False): _Periodo("acumulado", inicio, fim),
        }
    inicio_trimestre = _data_br(_texto(dados, "DtInicioTrimestreAtual", onde), onde)
    fim_trimestre = _data_br(_texto(dados, "DtFimTrimestreAtual", onde), onde)
    inicio_exercicio = _data_br(_texto(dados, "DtInicioExercicioSocialCurso", onde), onde)
    if fim_trimestre != referencia:
        raise ErroFormatoCvm(f"{onde}: trimestre termina em {fim_trimestre}, referência {referencia}")
    acumulado = _Periodo("acumulado", inicio_exercicio, fim_trimestre)
    periodos = {
        ("TrimestreAtual", True): _Periodo("saldo", None, fim_trimestre),
        ("AcumuladoExercicioAtual", False): acumulado,  # DRE e DRA
        ("AcumuladoAtualExercicio", False): acumulado,  # DFC e DVA
    }
    if inicio_trimestre != inicio_exercicio:  # no 1º trimestre o trimestre é o próprio acumulado
        periodos[("TrimestreAtual", False)] = _Periodo("trimestre", inicio_trimestre, fim_trimestre)
    return periodos


def ler_xml_antigo(ler: Callable[[str], bytes], contexto: ContextoDocumento) -> DocumentoXml:
    """Formato antigo (ZIP interno `.itr`/`.dfp`): ver o docstring do módulo. `ler(nome)` devolve uma entrada
    do ZIP interno."""
    onde = f"documento {contexto.id_doc}"
    documento = _raiz(ler("Documento.xml"), onde)
    escala = _escala(_primeiro_texto(documento, "CodigoEscalaMoeda", onde), onde)
    escala_qtd = _escala(_primeiro_texto(documento, "CodigoEscalaQuantidade", onde), onde)
    periodos = _periodos_antigo(_raiz(ler("PeriodoDemonstracaoFinanceira.xml"), onde), contexto.dt_refer, onde)
    registros = []
    for info in _raiz(ler("InfoFinaDFin.xml"), onde).findall("InfoFinaDFin"):
        plano = info.find("PlanoConta")
        versao_plano = plano.find("VersaoPlanoConta") if plano is not None else None
        tipo_demonstracao = _texto(versao_plano, "CodigoTipoDemonstracaoFinanceira", onde)
        if tipo_demonstracao in _IGNORADAS_ANTIGO:
            continue
        demonstracao = _DEMONSTRACOES_ANTIGO.get(tipo_demonstracao)
        consolidado = _INFORMACOES_ANTIGO.get(_texto(versao_plano, "CodigoTipoInformacaoFinanceira", onde))
        if demonstracao is None or consolidado is None:
            raise ErroFormatoCvm(f"{onde}: demonstração/informação desconhecida {tipo_demonstracao!r}")
        descricao = _texto(info, "DescricaoConta1", onde)
        if not descricao:
            continue
        codigo = _texto(plano, "NumeroConta", onde)
        fixa = _texto(plano, "IndicadorContaFixa", onde).lower() == "true"
        for numero, periodo in periodos[demonstracao in SALDOS]:
            if periodo.periodo == "trimestre" and demonstracao not in COM_TRIMESTRE:
                continue  # DFC e DVA do ITR só têm o acumulado (o período do trimestre vem zerado)
            texto = _texto(info, f"ValorConta{numero}", onde)
            try:
                valor = Decimal(texto) if texto else Decimal(0)
            except InvalidOperation as erro:
                raise ErroFormatoCvm(f"{onde}: valor fora do formato {texto!r}") from erro
            registros.append((demonstracao, consolidado, codigo, descricao, fixa, periodo, valor))
    contas = _linhas_contas(registros, contexto, escala, onde)
    capital = None
    composicoes = _raiz(ler("ComposicaoCapitalSocialDemonstracaoFinanceiraNegocios.xml"), onde).findall(
        "ComposicaoCapitalSocialDemonstracaoFinanceira"
    )
    if len(composicoes) == 1:
        c = composicoes[0]
        capital = _capital(
            escala_qtd,
            (
                _texto(c, f"Quantidade{campo}", onde)
                for campo in (
                    "AcaoOrdinariaCapitalIntegralizado",
                    "AcaoPreferencialCapitalIntegralizado",
                    "TotalAcaoCapitalIntegralizado",
                    "AcaoOrdinariaTesouraria",
                    "AcaoPreferencialTesouraria",
                    "TotalAcaoTesouraria",
                )
            ),  # fmt: skip
            onde=onde,
        )
    elif composicoes:
        raise ErroFormatoCvm(f"{onde}: {len(composicoes)} composições do capital")
    return DocumentoXml("antigo", contas, capital)


def _primeiro_texto(raiz: Element, tag: str, onde: str) -> str:
    for elemento in raiz.iter(tag):
        return (elemento.text or "").strip()
    raise ErroFormatoCvm(f"{onde}: sem {tag}")


def _periodos_antigo(raiz: Element, referencia: date, onde: str) -> dict[bool, list[tuple[int, _Periodo]]]:
    """É balanço -> [(N de ValorContaN, período)]: os períodos que terminam na data de referência.

    Balanço: o de menor número (o do trimestre, no ITR). Demais: um por início, o de menor número de cada
    início; o que começa antes é o `acumulado`, o outro o `trimestre`.
    """
    atuais: list[tuple[int, date]] = []
    for periodo in raiz.findall("PeriodoDemonstracaoFinanceira"):
        numero = int(_texto(periodo, "NumeroIdentificacaoPeriodo", onde))
        inicio = _data_hora(_texto(periodo, "DataInicioPeriodo", onde), onde)
        fim = _data_hora(_texto(periodo, "DataFimPeriodo", onde), onde)
        if fim == referencia:
            atuais.append((numero, inicio))
    if not atuais or any(not 1 <= n <= 12 for n, _ in atuais):
        raise ErroFormatoCvm(f"{onde}: nenhum período válido termina em {referencia}")
    atuais.sort()
    por_inicio: dict[date, int] = {}
    for numero, inicio in atuais:
        por_inicio.setdefault(inicio, numero)
    inicios = sorted(por_inicio)
    if len(inicios) > 2:
        raise ErroFormatoCvm(f"{onde}: mais de dois períodos terminam em {referencia}")
    fluxos = [
        (por_inicio[inicio], _Periodo("acumulado" if inicio == inicios[0] else "trimestre", inicio, referencia))
        for inicio in inicios
    ]
    return {True: [(atuais[0][0], _Periodo("saldo", None, referencia))], False: fluxos}


def _data_hora(texto: str, onde: str) -> date:
    try:
        return datetime.fromisoformat(texto).date()
    except ValueError as erro:
        raise ErroFormatoCvm(f"{onde}: data fora do formato: {texto!r}") from erro


# --- validação cruzada ------------------------------------------------------------------------------------


def comparar_com_csv(xml: pl.DataFrame, csv: pl.DataFrame) -> list[str]:
    """Diferenças entre as contas de um documento lidas do XML e do CSV oficial (vazia = batem).

    Compara (demonstração, consolidado, conta, período) -> valor em reais. Serve para conferir que a última
    versão lida do XML reproduz o CSV (fixtures; e, na Tarefa 8.0, amostras da base real).
    """
    chave = ["demonstracao", "consolidado", "cd_conta", "periodo"]
    multiplicador = pl.col("escala").replace_strict(MULTIPLICADOR_ESCALA, return_dtype=pl.Int64)

    def reais(df: pl.DataFrame) -> pl.DataFrame:
        return df.select(*chave, (pl.col("vl_conta").cast(pl.Decimal(38, 10)) * multiplicador).alias("reais"))

    juntas = reais(xml).join(reais(csv), on=chave, how="full", suffix="_csv", coalesce=True)
    diferencas = []
    for linha in juntas.sort(chave).iter_rows(named=True):
        grupo = "consolidado" if linha["consolidado"] else "individual"
        onde = f"{linha['demonstracao']} {grupo} {linha['cd_conta']} ({linha['periodo']})"
        if linha["reais"] is None or linha["reais_csv"] is None:
            diferencas.append(f"{onde}: só no {'CSV' if linha['reais'] is None else 'XML'}")
        elif linha["reais"] != linha["reais_csv"]:
            diferencas.append(f"{onde}: XML {linha['reais']} x CSV {linha['reais_csv']}")
    return diferencas
