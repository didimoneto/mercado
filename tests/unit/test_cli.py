import logging
from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from mercado.carga import log_da_carga, novo_carga_id
from mercado.cli import app
from mercado.config import carregar_config

runner = CliRunner()


@pytest.fixture(autouse=True)
def dados_temporarios(monkeypatch, tmp_path):
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path))
    return tmp_path


def test_help_lista_o_grupo_dados():
    r = runner.invoke(app, ["--help"])
    assert r.exit_code == 0
    assert "dados" in r.output


def test_dados_help_lista_os_subcomandos():
    r = runner.invoke(app, ["dados", "--help"])
    assert r.exit_code == 0
    for sub in ("carregar", "atualizar", "qualidade", "consultar"):
        assert sub in r.output


@pytest.mark.parametrize(
    "args",
    [
        ["dados", "carregar"],
        ["dados", "carregar", "--desde", "2015-01-01", "--fontes", "cotahist"],
        ["dados", "atualizar"],
        ["dados", "qualidade"],
        ["dados", "consultar", "--em", "2020-01-02", "SELECT 1"],
    ],
)
def test_subcomandos_vazios_avisam_e_saem_com_erro(args):
    r = runner.invoke(app, args)
    assert r.exit_code == 1
    assert "ainda não implementado" in r.output


def test_consultar_exige_data():
    r = runner.invoke(app, ["dados", "consultar", "SELECT 1"])
    assert r.exit_code == 2


def test_data_invalida_e_recusada():
    r = runner.invoke(app, ["dados", "carregar", "--desde", "09/10/2026"])
    assert r.exit_code == 2


def test_carregar_escreve_log_da_carga(dados_temporarios):
    r = runner.invoke(app, ["dados", "carregar"])
    logs = list((dados_temporarios / "logs").iterdir())
    assert len(logs) == 1
    texto = logs[0].read_text()
    assert logs[0].stem in r.output  # carga_id informado ao usuário
    assert "carregar" in texto and "ainda não implementado" in texto
    assert "2010-01-01" in texto  # parâmetros registrados


def test_novo_carga_id_e_ordenavel_e_em_utc():
    assert novo_carga_id(datetime(2026, 10, 9, 21, 30, 5, tzinfo=UTC)) == "20261009T213005Z"
    with pytest.raises(ValueError, match="fuso"):
        novo_carga_id(datetime(2026, 10, 9))


def test_log_da_carga_grava_debug_do_pacote_e_remove_o_handler(tmp_path):
    cfg = carregar_config(data_dir=tmp_path)
    with log_da_carga(cfg, "c1") as caminho:
        logging.getLogger("mercado.raw.http").debug("requisicao X")
        logging.getLogger("outro.pacote").warning("nao deve entrar")
    logging.getLogger("mercado.raw.http").info("depois do fim")
    texto = caminho.read_text()
    assert caminho == tmp_path / "logs" / "c1.log"
    assert "requisicao X" in texto
    assert "nao deve entrar" not in texto and "depois do fim" not in texto
