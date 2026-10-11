from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

import pytest
from pydantic import TypeAdapter, ValidationError

from mercado.regras.vigencia import (
    MapaCompleto,
    Percentual,
    TabelaVigencias,
    Vigencia,
    carregar_tabela,
    validar_vigencias,
)


def v(inicio: date, fim: date | None) -> Vigencia:
    return Vigencia(inicio=inicio, fim=fim)


def test_cobertura_contigua_e_aberta_e_aceita() -> None:
    lista = [v(date(2010, 1, 1), date(2015, 6, 30)), v(date(2015, 7, 1), None)]
    tabela = TabelaVigencias(lista)
    assert tabela.em(date(2010, 1, 1)) is lista[0]
    assert tabela.em(date(2015, 6, 30)) is lista[0]
    assert tabela.em(date(2015, 7, 1)) is lista[1]
    assert tabela.em(date(2100, 1, 1)) is lista[1]


@pytest.mark.parametrize(
    ("lista", "mensagem"),
    [
        ([], "vazia"),
        ([v(date(2010, 1, 1), date(2012, 1, 1)), v(date(2011, 1, 1), None)], "sobrep"),
        ([v(date(2010, 1, 1), date(2012, 1, 1)), v(date(2012, 1, 1), None)], "sobrep"),
        ([v(date(2010, 1, 1), date(2012, 1, 1)), v(date(2012, 1, 3), None)], "lacuna"),
        ([v(date(2010, 1, 2), None)], "2010-01-01"),
        ([v(date(2010, 1, 1), date(2030, 1, 1))], "aberta"),
        ([v(date(2010, 1, 1), None), v(date(2011, 1, 1), None)], "aberta"),
        ([v(date(2012, 1, 1), None), v(date(2010, 1, 1), date(2011, 12, 31))], "ordem"),
    ],
)
def test_coberturas_invalidas(lista: list[Vigencia], mensagem: str) -> None:
    with pytest.raises(ValueError, match=mensagem):
        validar_vigencias(lista)
    with pytest.raises(ValueError, match=mensagem):
        TabelaVigencias(lista)


def test_fim_antes_do_inicio_no_modelo() -> None:
    with pytest.raises(ValueError, match="antes do início"):
        Vigencia(inicio=date(2012, 1, 1), fim=date(2011, 1, 1))


def test_vigente_fora_da_cobertura() -> None:
    tabela = TabelaVigencias([v(date(2010, 1, 1), None)])
    with pytest.raises(LookupError, match="2009-12-31"):
        tabela.em(date(2009, 12, 31))


_PERCENTUAL: TypeAdapter[Decimal] = TypeAdapter(Percentual)


@pytest.mark.parametrize(
    ("texto", "fracao"),
    [("15", Decimal("0.15")), ("17.5", Decimal("0.175")), ("0.0325", Decimal("0.000325")), ("100", Decimal(1))],
)
def test_percentual_vira_fracao_na_carga(texto: str, fracao: Decimal) -> None:
    assert _PERCENTUAL.validate_python(texto) == fracao


@pytest.mark.parametrize(("valor", "mensagem"), [(15.0, "texto"), ("-1", "greater"), ("100.01", "less"), ("x", "x")])
def test_percentual_invalido(valor: object, mensagem: str) -> None:
    with pytest.raises(ValidationError, match=mensagem):
        _PERCENTUAL.validate_python(valor)


@pytest.mark.parametrize(("texto", "volta"), [("15", "15"), ("17.5", "17.5"), ("0.0325", "0.0325"), ("100", "100")])
def test_percentual_volta_em_percentual_no_dump(texto: str, volta: str) -> None:
    fracao = _PERCENTUAL.validate_python(texto)
    assert _PERCENTUAL.dump_python(fracao) == volta
    assert _PERCENTUAL.validate_python(_PERCENTUAL.dump_python(fracao)) == fracao


@pytest.mark.parametrize("valor", [True, None, ["15"]])
def test_percentual_recusa_o_que_nao_e_texto(valor: object) -> None:
    with pytest.raises(ValidationError, match="percentual precisa ser texto"):
        _PERCENTUAL.validate_python(valor)


def test_mapa_completo_de_um_literal() -> None:
    adaptador: TypeAdapter[dict[Literal["a", "b"], int]] = TypeAdapter(
        Annotated[dict[Literal["a", "b"], int], MapaCompleto()]
    )
    assert adaptador.validate_python({"a": 1, "b": 2}) == {"a": 1, "b": 2}
    with pytest.raises(ValidationError, match="faltam as chaves \\['b'\\]"):
        adaptador.validate_python({"a": 1})


def test_mapa_completo_devolve_mapa_so_leitura() -> None:
    adaptador: TypeAdapter[Mapping[Literal["a"], int]] = TypeAdapter(
        Annotated[Mapping[Literal["a"], int], MapaCompleto()]
    )
    mapa = adaptador.validate_python({"a": 1})
    with pytest.raises(TypeError):
        mapa["a"] = 2  # type: ignore[index]
    assert adaptador.dump_python(mapa) == {"a": 1}
    assert adaptador.dump_json(mapa) == b'{"a":1}'


@pytest.mark.parametrize("tipo", [Mapping[str, int], dict[int, int], int])
def test_mapa_completo_recusa_chave_que_nao_e_literal(tipo: object) -> None:
    with pytest.raises(TypeError, match="Literal"):
        TypeAdapter(Annotated[tipo, MapaCompleto()])  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("texto", "mensagem"),
    [
        ("- inicio: 2010-01-01\n  fim: null\n", "só a chave `vigencias`"),
        ("vigencias: []\noutra: 1\n", "só a chave `vigencias`"),
        ("vigencias: []\n", "vazia"),
        ("vigencias: [{inicio: 2010-01-01}]\n", "fim"),
        ("vigencias: [{inicio: 2010-01-01, fim: 2010-12-31}, {inicio: 2011-01-01}]\n", "vigencias\\[1\\]"),
        ("vigencias: [\n", "YAML inválido"),
        ("vigencias: {inicio: 2010-01-01}\n", "precisa ser uma lista"),
    ],
)
def test_carregar_tabela_invalida_cita_o_arquivo(tmp_path: Path, texto: str, mensagem: str) -> None:
    arquivo = tmp_path / "regras.yaml"
    arquivo.write_text(texto, encoding="utf-8")
    with pytest.raises(ValueError, match=mensagem) as erro:
        carregar_tabela(arquivo, Vigencia, "tabela de teste")
    assert str(arquivo) in str(erro.value)


def test_carregar_tabela_valida(tmp_path: Path) -> None:
    arquivo = tmp_path / "regras.yaml"
    arquivo.write_text("vigencias:\n  - {inicio: 2010-01-01, fim: null}\n", encoding="utf-8")
    tabela = carregar_tabela(arquivo, Vigencia, "tabela de teste")
    assert tabela.arquivo == arquivo
    assert tabela.em(date(2020, 1, 1)) == Vigencia(inicio=date(2010, 1, 1), fim=None)
