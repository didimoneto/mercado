import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from mercado.config import carregar_config
from mercado.qualidade.estado import Estado, EstadoInvalido, gravar_estado, ler_estado


def _estado(apta: bool = True) -> Estado:
    return Estado(
        apta=apta,
        carga_id="20261009T220000Z",
        ultima_carga=datetime(2026, 10, 9, 22, 0, tzinfo=UTC),
        ultimo_pregao=date(2026, 10, 8),
    )


def test_sem_arquivo_nao_ha_estado(tmp_path: Path) -> None:
    assert ler_estado(carregar_config(data_dir=tmp_path)) is None


def test_grava_e_le_o_mesmo_estado(tmp_path: Path) -> None:
    cfg = carregar_config(data_dir=tmp_path / "dados")
    caminho = gravar_estado(cfg, _estado(apta=False))
    assert caminho == cfg.estado_path == tmp_path / "dados" / "estado.json"
    assert ler_estado(cfg) == _estado(apta=False)
    assert json.loads(caminho.read_text())["apta"] is False
    assert not list(caminho.parent.glob("*.tmp"))


@pytest.mark.parametrize(
    "conteudo",
    [
        "nao e json",
        "[]",
        '{"apta": "talvez", "carga_id": "c", "ultima_carga": "2026-10-09T22:00:00Z", "ultimo_pregao": null}',
        '{"apta": true}',
        '{"apta": true, "carga_id": "c", "ultima_carga": "2026-10-09T22:00:00", "ultimo_pregao": null}',
        '{"apta": true, "carga_id": "c", "ultima_carga": "2026-10-09T22:00:00Z", "ultimo_pregao": null, "x": 1}',
    ],
)
def test_estado_invalido_levanta(tmp_path: Path, conteudo: str) -> None:
    cfg = carregar_config(data_dir=tmp_path)
    cfg.estado_path.write_text(conteudo)
    with pytest.raises(EstadoInvalido, match="estado.json"):
        ler_estado(cfg)


def test_estado_da_qualidade_e_apto_sem_critico_e_codigo_de_saida() -> None:
    from mercado.problemas import Problema, Severidade
    from mercado.qualidade.estado import SAIDA_APTA, SAIDA_NAO_APTA, codigo_de_saida, estado_da_qualidade

    agora = datetime(2026, 10, 10, 22, 0, tzinfo=UTC)
    alerta = Problema(Severidade.ALERTA, "x", "f/t", "conferir")
    critico = Problema(Severidade.CRITICO, "y", "f/t", "quebrado")
    apta = estado_da_qualidade("c1", [alerta], ultimo_pregao=date(2026, 10, 8), agora=agora)
    assert apta == Estado(apta=True, carga_id="c1", ultima_carga=agora, ultimo_pregao=date(2026, 10, 8))
    nao_apta = estado_da_qualidade("c2", [alerta, critico], ultimo_pregao=None, agora=agora)
    assert not nao_apta.apta and nao_apta.ultimo_pregao is None
    assert (codigo_de_saida(apta), codigo_de_saida(nao_apta)) == (SAIDA_APTA, SAIDA_NAO_APTA) == (0, 2)
