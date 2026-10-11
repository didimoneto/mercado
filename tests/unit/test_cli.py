import logging
from datetime import UTC, date, datetime

import polars as pl
import pytest
from typer.testing import CliRunner

from mercado import orquestrador
from mercado.carga import log_da_carga, novo_carga_id
from mercado.cli import app
from mercado.config import carregar_config
from mercado.fontes import yahoo_conferencia
from mercado.qualidade.estado import Estado, gravar_estado
from mercado.tabelas.escrita import escrever_tabelas
from mercado.tabelas.schemas import TIPO_QUALIDADE

runner = CliRunner()


@pytest.fixture(autouse=True)
def dados_temporarios(monkeypatch, tmp_path):
    """Base vazia em `MERCADO_DATA`; `carregar`/`atualizar` sem etapas e sem Yahoo (nada vai para a rede)."""
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path))
    monkeypatch.setattr(orquestrador, "ETAPAS", ())

    def sem_yahoo(*_):
        raise yahoo_conferencia.ConferenciaIndisponivel("teste offline")

    monkeypatch.setattr(yahoo_conferencia, "obter_yahoo", sem_yahoo)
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


@pytest.mark.parametrize("args", [["dados", "carregar"], ["dados", "atualizar"]])
def test_carga_numa_base_vazia_termina_na_qualidade_e_sai_nao_apta(args):
    r = runner.invoke(app, args)
    assert r.exit_code == 2, r.output
    assert "tabela_vazia" in r.output and "base NÃO apta (último pregão nenhum)" in r.output


def test_fonte_desconhecida_sai_com_uso_invalido():
    r = runner.invoke(app, ["dados", "carregar", "--desde", "2015-01-01", "--fontes", "cotahist"])
    assert r.exit_code == 2
    assert "fontes desconhecidas: ['cotahist']" in r.output  # nenhuma etapa neste teste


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
    assert "início de 'carregar'" in texto
    assert "desde=2010-01-01" in texto  # parâmetros registrados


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


# --- consultar ---------------------------------------------------------------------------------


def _pregoes(dados_temporarios, apta: bool | None = True) -> None:
    datas = [date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6)]
    df = pl.DataFrame({"data": datas}).with_columns(
        publicado_em=pl.col("data"),
        liberado_em=pl.col("data"),
        qualidade=pl.lit("original", dtype=TIPO_QUALIDADE),
        fonte=pl.lit("cotahist"),
        carga_id=pl.lit("c1"),
    )
    cfg = carregar_config(data_dir=dados_temporarios)
    escrever_tabelas({"pregoes": df}, cfg.parquet_dir)
    if apta is not None:
        gravar_estado(
            cfg, Estado(apta=apta, carga_id="c1", ultima_carga=datetime(2020, 1, 7, tzinfo=UTC), ultimo_pregao=None)
        )


def test_consultar_mostra_so_o_liberado_ate_d(dados_temporarios):
    _pregoes(dados_temporarios)
    r = runner.invoke(
        app, ["dados", "consultar", "--em", "2020-01-03", "SELECT count(*) AS n, max(data) AS m FROM pregoes"]
    )
    assert r.exit_code == 0, r.output
    assert "2020-01-03" in r.output and "2020-01-06" not in r.output
    assert "│ 2 " in r.output


def test_consultar_em_csv(dados_temporarios):
    _pregoes(dados_temporarios)
    r = runner.invoke(
        app, ["dados", "consultar", "--em", "2020-01-03", "--csv", "SELECT data FROM pregoes ORDER BY data"]
    )
    assert r.exit_code == 0, r.output
    assert r.stdout.splitlines() == ["data", "2020-01-02", "2020-01-03"]


def test_consultar_recusa_base_nao_apta_com_codigo_2(dados_temporarios):
    _pregoes(dados_temporarios, apta=False)
    r = runner.invoke(app, ["dados", "consultar", "--em", "2020-01-03", "SELECT 1"])
    assert r.exit_code == 2
    assert "não apta" in r.output


def test_consultar_sem_estado_aceita_permitir_nao_apta(dados_temporarios):
    _pregoes(dados_temporarios, apta=None)
    assert runner.invoke(app, ["dados", "consultar", "--em", "2020-01-03", "SELECT 1"]).exit_code == 2
    r = runner.invoke(
        app, ["dados", "consultar", "--em", "2020-01-03", "--permitir-nao-apta", "SELECT count(*) AS n FROM pregoes"]
    )
    assert r.exit_code == 0, r.output
    assert "não apta" in r.output  # aviso no stderr
    assert "estado.json não existe" in r.output  # com o motivo, não um aviso genérico
    assert "│ 2 " in r.output


def test_consultar_com_estado_invalido_mostra_o_motivo(dados_temporarios):
    _pregoes(dados_temporarios, apta=None)
    carregar_config(data_dir=dados_temporarios).estado_path.write_text("{}")
    r = runner.invoke(app, ["dados", "consultar", "--em", "2020-01-03", "--permitir-nao-apta", "SELECT 1 AS um"])
    assert r.exit_code == 0, r.output
    assert "inválido" in r.output


@pytest.mark.parametrize("sql", ["SELECT * FROM nao_existe", "SELECT * FROM read_parquet('/etc/hostname')"])
def test_consultar_sql_invalido_sai_com_erro(dados_temporarios, sql):
    _pregoes(dados_temporarios)
    r = runner.invoke(app, ["dados", "consultar", "--em", "2020-01-03", sql])
    assert r.exit_code == 1
    assert "erro" in r.output.lower()
