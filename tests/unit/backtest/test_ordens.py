"""Contrato de Ordem v1: validação, JSONL com linhas recusadas e o schema versionado."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import mercado_brinquedo as b
from pydantic import ValidationError

from mercado.backtest.ordens import (
    ARQUIVO_SCHEMA_ORDEM,
    CONTRATO_ORDEM,
    Ordem,
    escrever_ordens,
    ganha_com_alta,
    ler_ordens,
    linha_jsonl,
)
from mercado.vault.esquema_json import schema_de


def _json(**campos: object) -> str:
    base = json.loads(linha_jsonl(b.ordem()))
    base.update(campos)
    return json.dumps(base)


def test_ordem_valida_le_stop_e_alvo_como_decimal_exato():
    ordem = Ordem.model_validate_json(_json(stop=19.1, alvo=23.45, prazo_pregoes=10, conviccao=3))
    assert ordem.stop == Decimal("19.1") and ordem.alvo == Decimal("23.45")
    assert ordem.versao == CONTRATO_ORDEM == 1
    assert ordem.referencia_gatilho == "objeto" and ordem.series == ()


@pytest.mark.parametrize(
    ("campos", "trecho"),
    [
        ({"instrumento": "venda_descoberta"}, "instrumento"),
        ({"instrumento": "futuro"}, "instrumento"),
        ({"acao": "comprar"}, "acao"),
        ({"versao": 2}, "versao"),
        ({"conviccao": 0}, "conviccao"),
        ({"conviccao": 6}, "conviccao"),
        ({"stop": 25, "alvo": 20}, "stop incoerente"),
        ({"stop": -1}, "stop"),
        ({"prazo_pregoes": 0}, "prazo_pregoes"),
        ({"ativo": "petr4"}, "ativo"),
        ({"series": ["PETRC21"]}, "não leva séries"),
        ({"referencia_gatilho": "premio"}, "prêmio só vale para opções"),
        ({"id_tese": ""}, "id_tese"),
        ({"campo_extra": 1}, "campo_extra"),
        ({"stop": 19.123}, "2 decimal places"),  # tick de R$ 0,01
        ({"alvo": 19.123456789012345678}, "2 decimal places"),  # nem chega a ser arredondado pelo float
    ],
)
def test_ordem_invalida(campos: dict[str, object], trecho: str):
    with pytest.raises(ValidationError, match=trecho):
        Ordem.model_validate_json(_json(**campos))


def test_campos_obrigatorios_mesmo_nulos():
    dados = json.loads(_json())
    del dados["stop"]
    with pytest.raises(ValidationError, match="stop"):
        Ordem.model_validate(dados)


@pytest.mark.parametrize(
    ("instrumento", "series", "valida"),
    [
        ("call", ["PETRC21"], True),
        ("call", [], False),
        ("trava_alta", ["PETRC21", "PETRC22"], True),
        ("trava_baixa", ["PETRO19"], False),
        ("venda_coberta", ["PETRC21"], True),
        ("put_coberta", ["PETRO19", "PETRO19"], False),
    ],
)
def test_pernas_na_abertura(instrumento: str, series: list[str], valida: bool):
    texto = _json(instrumento=instrumento, series=series)
    if valida:
        assert Ordem.model_validate_json(texto).series == tuple(series)
    else:
        with pytest.raises(ValidationError):
            Ordem.model_validate_json(texto)


def test_fechar_opcao_sem_series_e_permitido():
    assert Ordem.model_validate_json(_json(acao="fechar", instrumento="call", series=[])).acao == "fechar"


def test_sentido_do_stop_pelo_instrumento_e_pela_referencia():
    assert not ganha_com_alta("put", "objeto")
    assert ganha_com_alta("put", "premio")
    assert not ganha_com_alta("venda_coberta", "premio")
    put = Ordem.model_validate_json(_json(instrumento="put", series=["PETRO19"], stop=22, alvo=18))
    assert put.stop == 22
    with pytest.raises(ValidationError, match="acima do alvo"):
        Ordem.model_validate_json(_json(instrumento="put", series=["PETRO19"], stop=18, alvo=22))


def test_jsonl_recusa_linhas_ruins_sem_parar(tmp_path: Path):
    arquivo = tmp_path / "ordens.jsonl"
    linhas = [
        _json(),
        "{isto não é json",
        "",
        _json(instrumento="venda_descoberta"),
        _json(ativo="VALE3", stop=30, alvo=50),
        _json(stop=25, alvo=20),
    ]
    arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    leitura = ler_ordens(arquivo)
    assert [o.ativo for o in leitura.ordens] == ["PETR4", "VALE3"]
    assert [i.linha for i in leitura.invalidas] == [2, 4, 6]
    assert "instrumento" in leitura.invalidas[1].motivo
    assert "stop incoerente" in leitura.invalidas[2].motivo


def test_escrever_e_ler_devolve_as_mesmas_ordens(tmp_path: Path):
    ordens = [
        b.ordem(),
        b.ordem("VALE3", stop=Decimal("35.5"), alvo=Decimal("48.25"), prazo_pregoes=20, conviccao=2),
        b.ordem(acao="fechar"),
    ]
    leitura = ler_ordens(escrever_ordens(tmp_path / "o.jsonl", ordens))
    assert leitura.ordens == tuple(ordens) and not leitura.invalidas


def test_schema_versionado_e_gerado_do_modelo():
    """`schemas/ordem.v1.json` é o gerado de `Ordem` (regenere com `uv run python -m mercado.backtest.ordens`)."""
    schema = json.loads(ARQUIVO_SCHEMA_ORDEM.read_text(encoding="utf-8"))
    assert schema == schema_de(Ordem)
    assert schema["additionalProperties"] is False
    assert schema["properties"]["instrumento"]["enum"] == [
        "acao",
        "call",
        "put",
        "trava_alta",
        "trava_baixa",
        "venda_coberta",
        "put_coberta",
    ]
    assert set(schema["required"]) >= {"versao", "data_decisao", "stop", "alvo", "conviccao", "prazo_pregoes"}


def test_trava_pelo_premio_deixa_o_sentido_do_stop_para_o_risco():
    # Débito ou crédito depende do tipo das séries: a leitura aceita stop acima do alvo (trava de crédito).
    texto = _json(instrumento="trava_alta", series=["PETRO23", "PETRO20"], stop=2, alvo=1, referencia_gatilho="premio")
    assert Ordem.model_validate_json(texto).stop == 2
    assert not ganha_com_alta("trava_alta", "premio", credito=True)
    assert ganha_com_alta("trava_alta", "premio")
