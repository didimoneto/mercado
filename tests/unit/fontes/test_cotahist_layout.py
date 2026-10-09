from datetime import date
from pathlib import Path

import polars as pl
import pytest

from mercado.fontes.cotahist_layout import CAMPOS, ErroLayout, ler_cotahist

FIXTURES = Path(__file__).parents[2] / "fixtures" / "cotahist"
ANUAL = FIXTURES / "COTAHIST_A2024.TXT"
DIARIO = FIXTURES / "COTAHIST_D08102026.TXT"


def _linhas(arquivo: Path) -> list[str]:
    return arquivo.read_text(encoding="ascii").splitlines()


def _gravar(tmp_path: Path, linhas: list[str], nome: str = "COTAHIST_X.TXT") -> Path:
    caminho = tmp_path / nome
    caminho.write_text("\r\n".join(linhas) + "\r\n", encoding="ascii")
    return caminho


def _trailer(linhas: list[str], total: int) -> str:
    return linhas[-1][:31] + f"{total:011d}" + linhas[-1][42:]


def test_layout_tem_245_posicoes_contiguas() -> None:
    fim_anterior = 0
    for _nome, inicio, fim in CAMPOS:
        assert inicio == fim_anterior + 1
        fim_anterior = fim
    assert fim_anterior == 245


def test_le_100_por_cento_das_linhas_e_confere_com_o_trailer_do_anual() -> None:
    arquivo = ler_cotahist(ANUAL)
    corpo = _linhas(ANUAL)[1:-1]
    assert arquivo.registros.height == len(corpo)
    assert arquivo.total_trailer == len(corpo) + 2
    assert arquivo.convencao_trailer == "com_cabecalho_e_trailer"
    assert arquivo.nome_arquivo == "COTAHIST.2024"
    assert arquivo.data_geracao == date(2024, 12, 31)


def test_trailer_do_diario_conta_so_as_cotacoes() -> None:
    # Arquivos diários reais de out/2026 trazem no trailer só os registros 01 (o layout manda contar
    # também cabeçalho e trailer, como no anual); as duas convenções são aceitas.
    arquivo = ler_cotahist(DIARIO)
    assert arquivo.registros.height == len(_linhas(DIARIO)) - 2
    assert arquivo.total_trailer == arquivo.registros.height
    assert arquivo.convencao_trailer == "so_cotacoes"


def test_campos_de_uma_acao_lidos_campo_a_campo() -> None:
    registros = ler_cotahist(ANUAL).registros
    petr4 = registros.filter((pl.col("codneg") == "PETR4") & (pl.col("data") == date(2024, 1, 2))).row(0, named=True)
    assert petr4 == {
        "data": date(2024, 1, 2),
        "codbdi": "02",
        "codneg": "PETR4",
        "tpmerc": "010",
        "nomres": "PETROBRAS",
        "especi": "PN      N2",
        "prazot": None,
        "modref": "R$",
        "preabe": 3744,
        "premax": 3789,
        "premin": 3740,
        "premed": 3766,
        "preult": 3778,
        "preofc": 3775,
        "preofv": 3778,
        "totneg": 39280,
        "quatot": 24043800,
        "voltot": 90551383800,
        "preexe": 0,
        "indopc": 0,
        "datven": date(9999, 12, 31),
        "fatcot": 1,
        "ptoexe": 0,
        "codisi": "BRPETRACNPR6",
        "dismes": 209,
    }


def test_campos_de_uma_opcao_lidos_campo_a_campo() -> None:
    registros = ler_cotahist(ANUAL).registros
    opcao = registros.filter((pl.col("codneg") == "PETRC385") & (pl.col("data") == date(2024, 2, 28))).row(
        0, named=True
    )
    assert opcao["codbdi"] == "78"
    assert opcao["tpmerc"] == "070"
    assert opcao["nomres"] == "PETR"
    assert opcao["especi"] == "ON      N2"
    assert opcao["prazot"] == "000"
    assert (opcao["preabe"], opcao["premax"], opcao["premin"], opcao["premed"], opcao["preult"]) == (
        493,
        493,
        473,
        483,
        473,
    )
    assert (opcao["preofc"], opcao["preofv"]) == (0, 0)
    assert (opcao["totneg"], opcao["quatot"], opcao["voltot"]) == (3, 300, 144900)
    assert opcao["preexe"] == 3726
    assert opcao["datven"] == date(2024, 3, 15)
    assert opcao["fatcot"] == 1
    assert opcao["codisi"] == "BRPETRACNOR9"


def test_fatcot_1000_lido_como_no_arquivo() -> None:
    registros = ler_cotahist(ANUAL).registros
    fnam = registros.filter(pl.col("codneg") == "FNAM11").sort("data").row(0, named=True)
    assert (fnam["fatcot"], fnam["premed"], fnam["quatot"], fnam["voltot"]) == (1000, 33, 715000, 24221)


def test_tipos_das_colunas() -> None:
    schema = ler_cotahist(DIARIO).registros.schema
    assert schema["data"] == pl.Date
    assert schema["datven"] == pl.Date
    assert schema["preult"] == pl.Int64
    assert schema["codneg"] == pl.String


def test_trailer_com_total_errado_e_recusado(tmp_path: Path) -> None:
    linhas = _linhas(DIARIO)
    linhas[-1] = _trailer(linhas, len(linhas) + 5)
    with pytest.raises(ErroLayout, match="trailer"):
        ler_cotahist(_gravar(tmp_path, linhas))


def test_linha_com_tamanho_errado_e_recusada(tmp_path: Path) -> None:
    linhas = _linhas(DIARIO)
    linhas[3] = linhas[3][:-1]
    with pytest.raises(ErroLayout, match="245"):
        ler_cotahist(_gravar(tmp_path, linhas))


def test_tipo_de_registro_desconhecido_e_recusado(tmp_path: Path) -> None:
    linhas = _linhas(DIARIO)
    linhas[3] = "02" + linhas[3][2:]
    with pytest.raises(ErroLayout, match="tipo de registro"):
        ler_cotahist(_gravar(tmp_path, linhas))


def test_sem_trailer_e_recusado(tmp_path: Path) -> None:
    with pytest.raises(ErroLayout, match="trailer"):
        ler_cotahist(_gravar(tmp_path, _linhas(DIARIO)[:-1]))


def test_sem_cabecalho_e_recusado(tmp_path: Path) -> None:
    with pytest.raises(ErroLayout, match="cabeçalho"):
        ler_cotahist(_gravar(tmp_path, _linhas(DIARIO)[1:]))


def test_campo_numerico_invalido_e_recusado(tmp_path: Path) -> None:
    linhas = _linhas(DIARIO)
    linhas[2] = linhas[2][:60] + "X" + linhas[2][61:]
    with pytest.raises(ErroLayout, match="numérico"):
        ler_cotahist(_gravar(tmp_path, linhas))


def test_arquivo_vazio_e_recusado(tmp_path: Path) -> None:
    caminho = tmp_path / "vazio.TXT"
    caminho.write_bytes(b"")
    with pytest.raises(ErroLayout, match="vazio"):
        ler_cotahist(caminho)


def _gravar_bytes(tmp_path: Path, linhas: list[bytes]) -> Path:
    caminho = tmp_path / "COTAHIST_X.TXT"
    caminho.write_bytes(b"\r\n".join(linhas) + b"\r\n")
    return caminho


def test_byte_latin1_no_corpo_e_lido_na_posicao_certa(tmp_path: Path) -> None:
    # Caso real: o anual de 2012 traz "JOA\xc7ABA" (latin-1) no NOMRES de JOAG6L.
    linhas = [linha.encode("ascii") for linha in _linhas(DIARIO)]
    linhas[2] = linhas[2][:30] + b"\xc7" + linhas[2][31:]  # dentro do NOMRES (posições 28–39)
    esperado = ler_cotahist(DIARIO).registros
    lido = ler_cotahist(_gravar_bytes(tmp_path, linhas)).registros
    assert lido["nomres"][1] == esperado["nomres"][1][:3] + "\u00c7" + esperado["nomres"][1][4:]
    assert lido.drop("nomres").equals(esperado.drop("nomres"))
    assert lido["nomres"].slice(2).equals(esperado["nomres"].slice(2))
    assert list(tmp_path.iterdir()) == [tmp_path / "COTAHIST_X.TXT"]  # o temporário UTF-8 foi apagado


def test_utf8_multibyte_e_lido_como_latin1_e_desloca_a_linha(tmp_path: Path) -> None:
    # "é" em UTF-8 são 2 bytes: em latin-1 viram 2 posições e a linha fica com 246.
    linhas = [linha.encode("ascii") for linha in _linhas(DIARIO)]
    linhas[2] = linhas[2][:30] + "é".encode() + linhas[2][31:]
    with pytest.raises(ErroLayout, match="1 linha\\(s\\) sem 245 posições"):
        ler_cotahist(_gravar_bytes(tmp_path, linhas))


def test_byte_latin1_no_cabecalho_e_lido_como_texto(tmp_path: Path) -> None:
    linhas = [linha.encode("ascii") for linha in _linhas(DIARIO)]
    linhas[0] = linhas[0][:5] + b"\xe9" + linhas[0][6:]  # dentro do NOMARQ
    with pytest.raises(ErroLayout, match="cabeçalho inesperado"):
        ler_cotahist(_gravar_bytes(tmp_path, linhas))


def test_arquivo_ascii_e_lido_direto_sem_pasta_utf8(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from mercado.fontes import cotahist_layout

    criadas: list[str] = []
    original = cotahist_layout.tempfile.TemporaryDirectory

    def espiao(*args, **kwargs):  # type: ignore[no-untyped-def]
        criadas.append(kwargs.get("prefix", ""))
        return original(*args, **kwargs)

    monkeypatch.setattr(cotahist_layout.tempfile, "TemporaryDirectory", espiao)
    caminho = _gravar(tmp_path, _linhas(DIARIO))
    assert ler_cotahist(caminho).registros.equals(ler_cotahist(DIARIO).registros)
    assert criadas == []
    assert list(tmp_path.iterdir()) == [caminho]
