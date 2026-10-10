"""Gera os recortes desta pasta a partir dos arquivos reais da CVM (ver LEIAME.md).

Uso: `uv run python tests/fixtures/cvm/gerar_recortes.py <pasta com os originais> tests/fixtures/cvm`, com os
originais em `<pasta>/{dfp,itr,fca,ipe}/<conjunto>_<ano>.zip` e `<pasta>/enet/doc_<ID_DOC>.bin` (baixados de
`dados.cvm.gov.br` e do ENET). Os originais são confiáveis só no sentido de que fomos nós que os baixamos para
gerar fixtures: este script não roda na base, só na manutenção das fixtures.
"""

from __future__ import annotations

import io
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from pathlib import Path

ENERGISA, BRADESCO, AXIA, BB = "00.864.214/0001-06", "60.746.948/0001-12", "00.001.180/0001-26", "00.000.000/0001-91"
DEMONSTRACOES = re.compile(r"_(BPA|BPP|DRE|DFC_MI|DFC_MD|DVA)_(ind|con)_|_composicao_capital_|_cia_aberta_\d{4}\.csv$")
FCA = re.compile(r"_(valor_mobiliario|geral)_|_cia_aberta_\d{4}\.csv$")
XML_NOVO = re.compile(r"^\d{6}(DFP|ITR).*\.xml$")
PDF_FALSO = b"%PDF-1.4\n% recorte: o PDF real (ate ~10 MB) foi trocado por este marcador\n"


def _linhas(conteudo: bytes) -> tuple[bytes, list[bytes]]:
    todas = conteudo.split(b"\r\n")
    return todas[0], [linha for linha in todas[1:] if linha]


def _csv(cabecalho: bytes, linhas: list[bytes]) -> bytes:
    return b"\r\n".join([cabecalho, *linhas]) + b"\r\n"


def zip_anual(origem: Path, destino: Path, cnpjs: list[str], quais: Callable[[str], bool]) -> None:
    """Os CSVs escolhidos do ZIP anual, só com as linhas das companhias de `cnpjs`."""
    with zipfile.ZipFile(origem) as z, zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as saida:
        for nome in z.namelist():
            if quais(nome):
                cabecalho, linhas = _linhas(z.read(nome))
                saida.writestr(
                    nome, _csv(cabecalho, [x for x in linhas if any(x.startswith(c.encode()) for c in cnpjs)])
                )
    print(destino, destino.stat().st_size)


def ipe(origem: Path, destino: Path) -> None:
    """Energisa, calendários do Bradesco, uma linha repetida da INTER e um relatório de proventos sem protocolo."""
    with zipfile.ZipFile(origem) as z:
        cabecalho, linhas = _linhas(z.read("ipe_cia_aberta_2025.csv"))
    escolhidas = [x for x in linhas if x.startswith(ENERGISA.encode())][:40]
    escolhidas += [x for x in linhas if b"numSequencia=847362&" in x]  # duas linhas idênticas
    escolhidas += [x for x in linhas if x.startswith(BB.encode()) and b";Relat" in x and b";;1;" in x][:1]
    escolhidas += [x for x in linhas if x.startswith(BRADESCO.encode()) and b"Calend" in x][:2]
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as saida:
        saida.writestr("ipe_cia_aberta_2025.csv", _csv(cabecalho, escolhidas))


def _sem_filhos(raiz: ET.Element, pai: str, tags: set[str]) -> None:
    for elemento in raiz.iter(pai):
        for filho in list(elemento):
            if filho.tag in tags:
                elemento.remove(filho)


def _xml(raiz: ET.Element) -> bytes:
    return ET.tostring(raiz, encoding="utf-8", xml_declaration=True)


def enxugar_novo(conteudo: bytes, contas_vazias: int = 2) -> bytes:
    """Sem anexos, pareceres, DMPL e contas sem descrição além de `contas_vazias` por seção."""
    raiz = ET.fromstring(conteudo)
    for pai in list(raiz.iter()):
        for filho in list(pai):
            if filho.tag in ("AnexosDocumento", "PareceresDeclaracoes"):
                pai.remove(filho)
    for secao in raiz.iter():
        vazias = [c for c in secao.findall("Conta") if not (c.findtext("DescricaoConta") or "").strip()]
        for conta in vazias[contas_vazias:]:
            secao.remove(conta)
    for dmpl in raiz.iter("DemonstracaoMutacoesPatrimonioLiquido"):
        for filho in list(dmpl):
            dmpl.remove(filho)
    return _xml(raiz)


def documento_novo(pasta: Path, destino: Path, id_doc: int) -> None:
    with (
        zipfile.ZipFile(pasta / f"doc_{id_doc}.bin") as z,
        zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as saida,
    ):
        for nome in z.namelist():
            if nome.endswith(".pdf"):
                saida.writestr(nome, PDF_FALSO)
            elif XML_NOVO.match(nome):
                saida.writestr(nome, enxugar_novo(z.read(nome)))
            elif nome.startswith("Formulario"):
                saida.writestr(nome, z.read(nome))
    print(destino, destino.stat().st_size)


def documento_antigo(pasta: Path, destino: Path, id_doc: int) -> None:
    with zipfile.ZipFile(pasta / f"doc_{id_doc}.bin") as z:
        interno = next(n for n in z.namelist() if re.search(r"\.(itr|dfp)$", n))
        original = zipfile.ZipFile(io.BytesIO(z.read(interno)))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as novo:
            info = ET.fromstring(original.read("InfoFinaDFin.xml"))
            _sem_filhos(info, "InfoFinaDFin", {"PeriodoDemonstracaoFinanceira"})
            _sem_filhos(info, "PlanoConta", {"Formulas"})
            novo.writestr("InfoFinaDFin.xml", _xml(info))
            periodos = ET.fromstring(original.read("PeriodoDemonstracaoFinanceira.xml"))
            _sem_filhos(periodos, "PeriodoDemonstracaoFinanceira", {"FormularioDemonstracaoFinanceira"})
            novo.writestr("PeriodoDemonstracaoFinanceira.xml", _xml(periodos))
            novo.writestr("Documento.xml", original.read("Documento.xml"))
            nome_capital = "ComposicaoCapitalSocialDemonstracaoFinanceiraNegocios.xml"
            capital = ET.fromstring(original.read(nome_capital))
            _sem_filhos(
                capital,
                "ComposicaoCapitalSocialDemonstracaoFinanceira",
                {"PeriodoDemonstracaoFinanceira", "FormularioDemonstracaoFinanceira"},
            )
            novo.writestr(nome_capital, _xml(capital))
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as saida:
            saida.writestr(interno, buf.getvalue())
            for nome in z.namelist():
                if nome.endswith(".pdf"):
                    saida.writestr(nome, PDF_FALSO)
                elif nome.startswith("Formulario"):
                    saida.writestr(nome, z.read(nome))
    print(destino, destino.stat().st_size)


def main(origem: Path, destino: Path) -> None:
    def demonstracoes(nome: str) -> bool:
        return bool(DEMONSTRACOES.search(nome))

    zip_anual(origem / "dfp/dfp_2025.zip", destino / "dfp_cia_aberta_2025.zip", [ENERGISA, BRADESCO], demonstracoes)
    zip_anual(origem / "dfp/dfp_2010.zip", destino / "dfp_cia_aberta_2010.zip", [ENERGISA], demonstracoes)
    zip_anual(origem / "itr/itr_2011.zip", destino / "itr_cia_aberta_2011.zip", [ENERGISA], demonstracoes)
    zip_anual(origem / "itr/itr_2025.zip", destino / "itr_cia_aberta_2025.zip", [ENERGISA], demonstracoes)
    for ano in (2025, 2026):
        zip_anual(
            origem / f"fca/fca_{ano}.zip",
            destino / f"fca_cia_aberta_{ano}.zip",
            [ENERGISA, BRADESCO, AXIA],
            lambda nome: bool(FCA.search(nome)),
        )
    ipe(origem / "ipe/ipe_2025.zip", destino / "ipe_cia_aberta_2025.zip")
    for id_doc in (155325, 155361, 152753):
        documento_novo(origem / "enet", destino / f"enet_{id_doc}.zip", id_doc)
    for id_doc in (12474, 14440, 5374):
        documento_antigo(origem / "enet", destino / f"enet_{id_doc}.zip", id_doc)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
