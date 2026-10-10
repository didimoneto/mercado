"""Partes comuns das fontes da CVM: ZIPs anuais com cópia datada e leitura dos CSVs (latin-1, `;`, sem aspas)."""

import io
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import pytest
from fakes.armazem_falso import armazem_falso
from fakes.cvm_fixtures import bytes_anual

from mercado.fontes.cvm_comum import (
    ArquivoAnual,
    Conjunto,
    ErroFormatoCvm,
    ZipsAnuaisCvm,
    ano_recente,
    conferir_cnpjs,
    ler_csv_cvm,
)
from mercado.tabelas.schemas import cnpj_sem_pontuacao

FONTE = "cvm_teste"
DFP = Conjunto("DFP", 2023, FONTE)
ITR = Conjunto("ITR", 2024, FONTE)


def _zip(entradas: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, conteudo in entradas.items():
            z.writestr(nome, conteudo)
    return buf.getvalue()


def test_arquivo_anual_url_nome_e_caminho_de_volta() -> None:
    arquivo = ArquivoAnual("DFP", 2025)
    assert arquivo.url == "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/dfp_cia_aberta_2025.zip"
    assert arquivo.nome == "DFP/dfp_cia_aberta_2025.zip"
    assert ArquivoAnual.do_caminho("cvm_demonstracoes", "cvm_demonstracoes/DFP/dfp_cia_aberta_2025.zip") == arquivo
    assert ArquivoAnual.do_caminho("cvm_demonstracoes", "cvm_demonstracoes/ITR/itr_cia_aberta_2024_2026-10-09.zip") == (
        ArquivoAnual("ITR", 2024, date(2026, 10, 9))
    )
    assert ArquivoAnual.do_caminho("cvm_ipe", "cvm_demonstracoes/DFP/dfp_cia_aberta_2025.zip") is None  # outra fonte
    assert ArquivoAnual.do_caminho("cvm_demonstracoes", "cvm_demonstracoes/DFP/itr_cia_aberta_2025.zip") is None
    assert Conjunto("ITR", 2011, "x").csv(2025, "DRE_con") == "itr_cia_aberta_DRE_con_2025.csv"


def test_ano_recente_e_o_de_ate_e_o_anterior() -> None:
    ate = date(2026, 3, 10)
    assert ano_recente(2026, ate) and ano_recente(2025, ate)
    assert not ano_recente(2024, ate)


def test_pendentes_ano_antigo_uma_vez_e_ano_recente_datado_por_carga(tmp_path: Path) -> None:
    conteudo = {
        ArquivoAnual(c, a).url: _zip({f"{c.lower()}_cia_aberta_{a}.csv": b"x"})
        for c in ("DFP", "ITR")
        for a in range(2023, 2027)
    }
    with armazem_falso(tmp_path, conteudo) as m:
        zips = ZipsAnuaisCvm(m.armazem, FONTE, (DFP, ITR))
        ate = date(2026, 10, 10)
        itens = zips.pendentes(ate)
        assert [(i.url.rsplit("_", 1)[1], i.datado) for i in itens] == [
            ("2023.zip", False), ("2024.zip", False), ("2025.zip", True), ("2026.zip", True),  # DFP desde 2023
            ("2024.zip", False), ("2025.zip", True), ("2026.zip", True),  # ITR desde 2024
        ]  # fmt: skip
        for item in itens:
            assert zips.baixar(item).ok
        assert zips.pendentes(ate) == []
        m.relogio.atual = datetime(2026, 10, 11, 15, tzinfo=UTC)  # outro dia: só os anos recentes de novo
        assert sorted((i.url.rsplit("/", 1)[1], i.datado) for i in zips.pendentes(date(2026, 10, 11))) == [
            ("dfp_cia_aberta_2025.zip", True), ("dfp_cia_aberta_2026.zip", True),
            ("itr_cia_aberta_2025.zip", True), ("itr_cia_aberta_2026.zip", True),
        ]  # fmt: skip


def test_disponiveis_prefere_a_copia_sem_data_e_depois_a_datada_mais_nova_valida(tmp_path: Path) -> None:
    url = ArquivoAnual("DFP", 2024).url
    bom = _zip({"dfp_cia_aberta_2024.csv": b"x"})
    with armazem_falso(tmp_path, {url: bom}) as m:
        zips = ZipsAnuaisCvm(m.armazem, FONTE, (DFP,))
        nome = ArquivoAnual("DFP", 2024).nome
        m.armazem.obter(FONTE, url, nome, datado=True)  # cópia de 09/10
        m.relogio.atual = datetime(2026, 10, 10, 15, tzinfo=UTC)
        m.servidor.respostas[url] = b"<html>manutencao</html>"
        m.armazem.obter(FONTE, url, nome, datado=True)  # cópia de 10/10 inválida (não é o ZIP esperado)
        assert list(zips.disponiveis()) == [ArquivoAnual("DFP", 2024, date(2026, 10, 9))]
        m.servidor.respostas[url] = bom
        m.armazem.obter(FONTE, url, nome)  # a cópia sem data (ano já antigo) passa a valer
        assert list(zips.disponiveis()) == [ArquivoAnual("DFP", 2024)]


def test_disponiveis_ignora_anos_antes_do_inicio_do_conjunto_e_de_desde(tmp_path: Path) -> None:
    urls = {ArquivoAnual("ITR", a).url: _zip({f"itr_cia_aberta_{a}.csv": b"x"}) for a in (2023, 2024, 2025)}
    with armazem_falso(tmp_path, urls) as m:
        for a in (2023, 2024, 2025):
            m.armazem.obter(FONTE, ArquivoAnual("ITR", a).url, ArquivoAnual("ITR", a).nome)
        assert [a.ano for a in ZipsAnuaisCvm(m.armazem, FONTE, (ITR,)).disponiveis()] == [2024, 2025]
        assert [a.ano for a in ZipsAnuaisCvm(m.armazem, FONTE, (ITR,), desde=2025).disponiveis()] == [2025]


def test_ler_csv_le_latin1_sem_tratar_aspas_e_tira_linhas_repetidas() -> None:
    texto = 'A;B;C\r\nÚLTIMO;"aspas soltas;x\r\nÚLTIMO;"aspas soltas;x\r\n;vazio;\r\n'.encode("latin-1")
    df = ler_csv_cvm(texto, ["A", "B"], "t.csv")
    assert df.to_dicts() == [{"A": "ÚLTIMO", "B": '"aspas soltas'}, {"A": None, "B": "vazio"}]
    with pytest.raises(ErroFormatoCvm, match="faltam as colunas"):
        ler_csv_cvm(texto, ["A", "D"], "t.csv")


def test_csv_real_do_zip_da_cvm(tmp_path: Path) -> None:
    url = ArquivoAnual("DFP", 2025).url
    with armazem_falso(tmp_path, {url: bytes_anual("DFP", 2025)}) as m:
        zips = ZipsAnuaisCvm(m.armazem, FONTE, (Conjunto("DFP", 2025, FONTE),))
        bruto = m.armazem.obter(FONTE, url, ArquivoAnual("DFP", 2025).nome)
        df = zips.ler_csv(bruto, "dfp_cia_aberta_DRE_con_2025.csv", ["ORDEM_EXERC", "DS_CONTA"])
        assert set(df["ORDEM_EXERC"]) == {"ÚLTIMO", "PENÚLTIMO"}
        assert "Receita de Venda de Bens e/ou Serviços" in df["DS_CONTA"].to_list()
        assert zips.tem_csv(bruto, "dfp_cia_aberta_composicao_capital_2025.csv")
        with pytest.raises(ErroFormatoCvm, match="sem a entrada"):
            zips.ler_csv(bruto, "dfp_cia_aberta_DMPL_con_2025.csv", ["X"])


def test_cnpj_so_com_digitos_e_validado() -> None:
    assert cnpj_sem_pontuacao("00.864.214/0001-06") == "00864214000106"
    df = pl.DataFrame({"c": ["00.864.214/0001-06", "12.345"]}).select(cnpj_sem_pontuacao(pl.col("c")).alias("cnpj"))
    assert df["cnpj"].to_list() == ["00864214000106", "12345"]
    with pytest.raises(ErroFormatoCvm, match="1 CNPJ"):
        conferir_cnpjs(df, "cnpj", "t")
