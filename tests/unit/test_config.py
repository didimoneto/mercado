from pathlib import Path

import pytest
from pydantic import ValidationError

from mercado.config import Config, carregar_config


def test_usa_data_do_projeto_por_padrao(monkeypatch):
    monkeypatch.delenv("MERCADO_DATA", raising=False)
    cfg = carregar_config()
    assert cfg.data_dir == Path(__file__).resolve().parents[2] / "data"


def test_respeita_variavel_mercado_data(monkeypatch, tmp_path):
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path))
    cfg = carregar_config()
    assert cfg.data_dir == tmp_path
    assert cfg.raw_dir == tmp_path / "raw"
    assert cfg.logs_dir == tmp_path / "logs"
    assert cfg.duckdb_path == tmp_path / "mercado.duckdb"


def test_le_parametros_http_e_zip_do_yaml(tmp_path):
    arquivo = tmp_path / "dados.yaml"
    arquivo.write_text(
        "http:\n  timeout_s: 5\n  tentativas: 2\n  backoff_base_s: 0.1\n  backoff_max_s: 1\n"
        "  user_agent: ua\n  intervalo_padrao_s: 0.5\n  intervalo_por_host_s:\n    a.com: 3\n"
        "zip:\n  max_descompactado_bytes: 10\n  max_razao_compressao: 5\n  max_niveis_aninhados: 1\n"
    )
    cfg = carregar_config(arquivo, data_dir=tmp_path)
    assert cfg.http.tentativas == 2
    assert cfg.http.intervalo_para("a.com") == 3
    assert cfg.http.intervalo_para("b.com") == 0.5
    assert cfg.zip.max_niveis_aninhados == 1


def test_yaml_invalido_falha_com_mensagem_clara(tmp_path):
    arquivo = tmp_path / "dados.yaml"
    arquivo.write_text("http:\n  tentativas: -1\n")
    with pytest.raises(ValueError, match="tentativas"):
        carregar_config(arquivo, data_dir=tmp_path)


def test_config_e_imutavel(tmp_path):
    cfg = carregar_config(data_dir=tmp_path)
    assert isinstance(cfg, Config)
    with pytest.raises(ValidationError, match="frozen"):
        cfg.data_dir = Path("/outro")


def test_yaml_versionado_carrega_com_limites_esperados(tmp_path, monkeypatch):
    monkeypatch.delenv("MERCADO_CONFIG", raising=False)
    cfg = carregar_config(data_dir=tmp_path)
    assert cfg.http.timeout_s == 60
    assert cfg.http.tentativas == 6
    assert "mercado" in cfg.http.user_agent
    assert cfg.zip.max_total_descompactado_bytes >= cfg.zip.max_descompactado_bytes


def test_campo_desconhecido_no_yaml_e_recusado(tmp_path):
    arquivo = tmp_path / "dados.yaml"
    arquivo.write_text("http:\n  tentativa: 3\n")
    with pytest.raises(ValueError, match="tentativa"):
        carregar_config(arquivo, data_dir=tmp_path)


def test_data_dir_no_yaml_e_recusado_com_erro_claro(tmp_path):
    arquivo = tmp_path / "dados.yaml"
    arquivo.write_text("data_dir: /tmp/outro\n")
    with pytest.raises(ValueError, match="'data_dir' não pode vir do YAML.*MERCADO_DATA"):
        carregar_config(arquivo, data_dir=tmp_path)


def test_respeita_variavel_mercado_config(monkeypatch, tmp_path):
    arquivo = tmp_path / "outro.yaml"
    arquivo.write_text("http:\n  tentativas: 2\n")
    monkeypatch.setenv("MERCADO_CONFIG", str(arquivo))
    assert carregar_config(data_dir=tmp_path).http.tentativas == 2


def test_yaml_versionado_expande_formato_antigo_da_cvm(tmp_path, monkeypatch):
    monkeypatch.delenv("MERCADO_CONFIG", raising=False)
    assert carregar_config(data_dir=tmp_path).zip.extensoes_aninhadas == frozenset({".zip", ".itr", ".dfp"})


@pytest.mark.parametrize("extensao", ["zip", ".ZIP", "."])
def test_extensao_aninhada_invalida_e_recusada(tmp_path, extensao):
    arquivo = tmp_path / "dados.yaml"
    arquivo.write_text(f'zip:\n  extensoes_aninhadas: ["{extensao}"]\n')
    with pytest.raises(ValueError, match="extensoes_aninhadas"):
        carregar_config(arquivo, data_dir=tmp_path)


def test_parametros_da_b3(tmp_path, monkeypatch):
    monkeypatch.delenv("MERCADO_CONFIG", raising=False)
    cfg = carregar_config(data_dir=tmp_path)
    assert cfg.b3.indices[:2] == ("IBOV", "IFIX")
    assert {"SMLL", "IDIV", "IMOB"} <= set(cfg.b3.indices)
    assert cfg.b3.pagina_proventos == 120
    arquivo = tmp_path / "dados.yaml"
    arquivo.write_text("b3:\n  pagina_proventos: 200\n")
    with pytest.raises(ValueError, match="pagina_proventos"):
        carregar_config(arquivo, data_dir=tmp_path)
    arquivo.write_text("b3:\n  indices: [IBOV, ibov]\n")
    with pytest.raises(ValueError, match="índice"):
        carregar_config(arquivo, data_dir=tmp_path)


def test_parametros_do_universo_e_das_gregas(tmp_path, monkeypatch):
    monkeypatch.delenv("MERCADO_CONFIG", raising=False)
    cfg = carregar_config(data_dir=tmp_path)
    assert (cfg.universo.janela_pregoes, cfg.universo.presenca_minima) == (63, 0.90)
    assert (cfg.universo.acoes_etfs, cfg.universo.objetos_opcoes) == (40, 6)
    assert (cfg.gregas.negocios_minimos, cfg.gregas.cdi_defasagem_maxima) == (10, 5)
    arquivo = tmp_path / "dados.yaml"
    arquivo.write_text("universo:\n  presenca_minima: 1.5\n")
    with pytest.raises(ValueError, match="presenca_minima"):
        carregar_config(arquivo, data_dir=tmp_path)
    arquivo.write_text("gregas:\n  negocios_minimos: 0\n")
    with pytest.raises(ValueError, match="negocios_minimos"):
        carregar_config(arquivo, data_dir=tmp_path)


def test_parametros_da_qualidade_e_da_conferencia(tmp_path, monkeypatch):
    monkeypatch.delenv("MERCADO_CONFIG", raising=False)
    cfg = carregar_config(data_dir=tmp_path)
    q = cfg.qualidade
    assert (q.pregoes_por_ano_minimo, q.pregoes_por_ano_maximo, q.dias_de_semana_sem_pregao) == (245, 252, 3)
    assert (q.fundo_volume_medio_alto, q.fundo_pregoes_minimos, q.iv_fracao_minima) == (1_000_000, 20, 0.95)
    c = q.conferencia
    assert (c.tickers, c.datas, c.tolerancia, c.fracao_minima) == (20, 50, 0.005, 0.98)
    assert cfg.qualidade_dir == tmp_path / "qualidade"
    arquivo = tmp_path / "dados.yaml"
    arquivo.write_text("qualidade:\n  pregoes_por_ano_minimo: 260\n")
    with pytest.raises(ValueError, match="pregoes_por_ano_minimo"):
        carregar_config(arquivo, data_dir=tmp_path)
    arquivo.write_text("qualidade:\n  conferencia:\n    tolerancia: 0\n")
    with pytest.raises(ValueError, match="tolerancia"):
        carregar_config(arquivo, data_dir=tmp_path)


def test_versoes_da_cvm_por_carga(tmp_path, monkeypatch):
    monkeypatch.delenv("MERCADO_CONFIG", raising=False)
    assert carregar_config(data_dir=tmp_path).cvm.versoes_por_carga == 40
    arquivo = tmp_path / "dados.yaml"
    arquivo.write_text("cvm:\n  versoes_por_carga: -1\n")
    with pytest.raises(ValueError, match="versoes_por_carga"):
        carregar_config(arquivo, data_dir=tmp_path)
