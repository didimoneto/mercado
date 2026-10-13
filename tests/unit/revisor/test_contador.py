"""Contador de tentativas na Validação (`mercado.revisor.contador`; PRD revisor RF-19): `validacao/contador.json` por
`carga_id`, idempotente por Versão, alerta acima de 30 e a contagem derivada dos Sharpes registrados."""

from __future__ import annotations

import json
import statistics
from pathlib import Path

import pytest
from pydantic import ValidationError

from mercado.revisor import contador as c


def test_contador_vazio():
    k = c.contagem(c.ContadorValidacao(), "c1")
    assert (k.tentativas, k.sharpes, k.variancia, k.alerta) == (0, (), None, False)


def test_contador_conta_versoes_e_variancia_por_carga():
    contador = c.ContadorValidacao()
    for versao, sr in [("v002", 0.4), ("v003", 0.9), ("v004", 0.2)]:
        contador = c.registrar_tentativa(contador, "c1", versao, sr)
    k = c.contagem(contador, "c1")
    assert k.tentativas == 3
    assert k.sharpes == (0.4, 0.9, 0.2)
    assert k.variancia == pytest.approx(statistics.variance([0.4, 0.9, 0.2]))
    assert c.contagem(contador, "c2").tentativas == 0  # outra base: contagem reiniciada
    contador = c.registrar_tentativa(contador, "c2", "v005", 0.3)
    assert c.contagem(contador, "c2").tentativas == 1
    assert c.contagem(contador, "c1").tentativas == 3  # a base antiga fica registrada


def test_contador_e_idempotente_por_versao():
    contador = c.registrar_tentativa(c.ContadorValidacao(), "c1", "v002", 0.4)
    assert c.registrar_tentativa(contador, "c1", "v002", 0.4) == contador
    with pytest.raises(c.TentativaDivergente, match="v002"):
        c.registrar_tentativa(contador, "c1", "v002", 0.5)


@pytest.mark.parametrize(("n", "alerta"), [(29, False), (30, False), (31, True)])
def test_contador_alerta_acima_de_30(n: int, alerta: bool):
    contador = c.ContadorValidacao()
    for i in range(n):
        contador = c.registrar_tentativa(contador, "c1", f"v{i + 2:03d}", i / 10)
    k = c.contagem(contador, "c1")
    assert (k.tentativas, k.alerta, k.limite) == (n, alerta, 30)


def test_contador_exige_carga():
    with pytest.raises(ValueError, match="carga_id"):
        c.registrar_tentativa(c.ContadorValidacao(), "", "v002", 0.4)
    with pytest.raises(ValueError, match="carga_id"):
        c.contagem(c.ContadorValidacao(), "")


def test_contador_em_disco(tmp_path: Path):
    arquivo = tmp_path / "validacao" / "contador.json"
    assert c.ler_contador(arquivo) == c.ContadorValidacao()  # ainda não existe
    k = c.registrar_na_validacao(caminho=arquivo, carga_id="c1", versao="v002", sharpe=0.4)
    k = c.registrar_na_validacao(caminho=arquivo, carga_id="c1", versao="v003", sharpe=0.7)
    assert k.tentativas == 2
    bytes_antes = arquivo.read_bytes()
    c.registrar_na_validacao(caminho=arquivo, carga_id="c1", versao="v003", sharpe=0.7)  # repetida: nada muda
    assert arquivo.read_bytes() == bytes_antes
    dados = json.loads(bytes_antes)
    assert dados == {
        "formato": 1,
        "split": "validacao",
        "cargas": {"c1": [{"versao": "v002", "sharpe": 0.4}, {"versao": "v003", "sharpe": 0.7}]},
    }
    assert c.contagem(c.ler_contador(arquivo), "c1") == k


def test_contador_ilegivel(tmp_path: Path):
    arquivo = tmp_path / "contador.json"
    arquivo.write_text('{"formato": 1, "split": "teste", "cargas": {}}', encoding="utf-8")
    with pytest.raises(c.ContadorIlegivel):
        c.ler_contador(arquivo)


def test_contagem_deriva_dos_sharpes():
    """N, variância e alerta não são campos livres: não há como montar uma contagem incoerente."""
    k = c.ContagemTentativas(carga_id="c1", sharpes=(0.1, 0.5, 0.9), limite=2)
    assert (k.tentativas, k.alerta) == (3, True)
    assert k.variancia == pytest.approx(statistics.variance([0.1, 0.5, 0.9]))
    assert k.model_dump() == {"carga_id": "c1", "sharpes": (0.1, 0.5, 0.9), "limite": 2}
    assert c.ContagemTentativas.model_validate(k.model_dump()) == k
    assert c.ContagemTentativas.model_validate_json(k.model_dump_json()) == k
    with pytest.raises(ValidationError):
        c.ContagemTentativas(carga_id="c1", sharpes=(0.1,), limite=30, tentativas=12)  # type: ignore[call-arg]


def test_registrar_na_validacao_exige_caminho_por_nome(tmp_path: Path):
    """`caminho` é só por nome: esquecê-lo não pode virar um argumento posicional trocado."""
    with pytest.raises(TypeError):
        c.registrar_na_validacao(tmp_path / "contador.json", carga_id="c1", versao="v002", sharpe=0.4)  # type: ignore[misc]


def test_io_do_contador_exige_caminho():
    """Só `registrar_na_validacao` tem o arquivo real do repo como padrão: ler/gravar sem caminho é erro."""
    with pytest.raises(TypeError):
        c.ler_contador()  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        c.gravar_contador(c.ContadorValidacao())  # type: ignore[call-arg]
