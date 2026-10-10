from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from mercado.regras.calendario import (
    Calendario,
    CalendarioIndisponivel,
    Feriados,
    calendario_da_base,
    carregar_feriados,
)
from mercado.tabelas.escrita import caminho_particao

FIXTURE_2024 = Path(__file__).parents[2] / "fixtures" / "cotahist" / "COTAHIST_A2024.TXT"


def _dias_uteis(inicio: date, fim: date) -> list[date]:
    return [inicio + timedelta(n) for n in range((fim - inicio).days + 1) if (inicio + timedelta(n)).weekday() < 5]


@pytest.fixture
def feriados() -> Feriados:
    return Feriados(
        {
            2026: frozenset({date(2026, 11, 2), date(2026, 11, 20), date(2026, 12, 24), date(2026, 12, 25)}),
            2027: frozenset({date(2027, 1, 1)}),
        }
    )


@pytest.fixture
def cal(feriados: Feriados) -> Calendario:
    # Passado: pregões "do COTAHIST" de 01/10/2026 a 08/10/2026 (sem o 05/10, para provar que o passado vem
    # só dos dados e nunca da projeção).
    passados = [date(2026, 10, d) for d in (1, 2, 6, 7, 8)]
    return Calendario(passados, feriados)


def test_passado_vem_so_das_datas_do_cotahist(cal: Calendario) -> None:
    assert cal.eh_pregao(date(2026, 10, 2))
    assert not cal.eh_pregao(date(2026, 10, 5))  # segunda útil, mas ausente do COTAHIST
    assert not cal.eh_pregao(date(2026, 10, 3))  # sábado
    assert cal.ultimo_pregao_conhecido == date(2026, 10, 8)


def test_futuro_e_dia_util_menos_feriados(cal: Calendario) -> None:
    assert cal.eh_pregao(date(2026, 10, 9))
    assert not cal.eh_pregao(date(2026, 10, 10))  # sábado
    assert not cal.eh_pregao(date(2026, 11, 2))  # Finados (feriados.yaml)
    assert cal.eh_pregao(date(2026, 11, 3))


def test_vespera_de_feriado(cal: Calendario) -> None:
    # 19/11/2026 (quinta) -> 20/11 feriado (sexta) -> fim de semana -> 23/11 (segunda)
    assert cal.proximo_pregao(date(2026, 11, 19)) == date(2026, 11, 23)
    assert cal.pregao_anterior(date(2026, 11, 23)) == date(2026, 11, 19)


def test_virada_de_ano(cal: Calendario) -> None:
    # 23/12 (quarta) -> 24 e 25 sem pregão -> 28, 29, 30, 31 -> 01/01/2027 feriado -> 04/01/2027
    assert cal.proximo_pregao(date(2026, 12, 23)) == date(2026, 12, 28)
    assert cal.proximo_pregao(date(2026, 12, 31)) == date(2027, 1, 4)
    assert cal.pregao_anterior(date(2027, 1, 4)) == date(2026, 12, 31)


def test_proximo_e_anterior_atravessam_a_fronteira_passado_futuro(cal: Calendario) -> None:
    assert cal.proximo_pregao(date(2026, 10, 2)) == date(2026, 10, 6)  # pula o 05/10 ausente do COTAHIST
    assert cal.proximo_pregao(date(2026, 10, 8)) == date(2026, 10, 9)  # primeiro dia projetado
    assert cal.pregao_anterior(date(2026, 10, 12)) == date(2026, 10, 9)
    assert cal.pregao_anterior(date(2026, 10, 9)) == date(2026, 10, 8)
    assert cal.pregao_anterior(date(2026, 10, 6)) == date(2026, 10, 2)


def test_pregoes_entre_inclui_as_pontas_e_junta_passado_e_futuro(cal: Calendario) -> None:
    assert cal.pregoes_entre(date(2026, 10, 1), date(2026, 10, 13)) == [
        date(2026, 10, 1),
        date(2026, 10, 2),
        date(2026, 10, 6),
        date(2026, 10, 7),
        date(2026, 10, 8),
        date(2026, 10, 9),
        date(2026, 10, 12),
        date(2026, 10, 13),
    ]
    assert cal.pregoes_entre(date(2026, 10, 13), date(2026, 10, 1)) == []


def test_dias_uteis_conta_pregoes_depois_do_inicio_ate_o_fim(cal: Calendario) -> None:
    assert cal.dias_uteis(date(2026, 10, 8), date(2026, 10, 8)) == 0
    assert cal.dias_uteis(date(2026, 10, 8), date(2026, 10, 9)) == 1
    # Atravessa Finados (02/11) e o fim de semana: 30/10 (sexta) -> 03/11 = 1 pregão
    assert cal.dias_uteis(date(2026, 10, 30), date(2026, 11, 3)) == 1
    # Fim num feriado: o feriado não conta
    assert cal.dias_uteis(date(2026, 11, 19), date(2026, 11, 20)) == 0
    with pytest.raises(ValueError, match="fim"):
        cal.dias_uteis(date(2026, 10, 9), date(2026, 10, 8))


def test_ano_sem_feriados_cadastrados_e_indisponivel(cal: Calendario) -> None:
    with pytest.raises(CalendarioIndisponivel, match="2028"):
        cal.eh_pregao(date(2028, 3, 1))
    with pytest.raises(CalendarioIndisponivel, match="2028"):
        cal.proximo_pregao(date(2027, 12, 31))


def test_antes_do_primeiro_pregao_conhecido_e_indisponivel(cal: Calendario) -> None:
    with pytest.raises(CalendarioIndisponivel, match="antes do primeiro"):
        cal.eh_pregao(date(2026, 9, 30))
    with pytest.raises(CalendarioIndisponivel, match="antes do primeiro"):
        cal.pregao_anterior(date(2026, 10, 1))


def test_sem_pregoes_passados_usa_so_a_projecao(feriados: Feriados) -> None:
    cal = Calendario([], feriados)
    assert cal.ultimo_pregao_conhecido is None
    assert cal.primeiro_pregao_conhecido is None
    assert cal.pregoes_entre(date(2026, 12, 21), date(2026, 12, 31)) == [
        date(2026, 12, 21),
        date(2026, 12, 22),
        date(2026, 12, 23),
        date(2026, 12, 28),
        date(2026, 12, 29),
        date(2026, 12, 30),
        date(2026, 12, 31),
    ]


def test_pregoes_por_ano_da_fixture_real() -> None:
    linhas = FIXTURE_2024.read_text(encoding="ascii").splitlines()[1:-1]
    datas = {date(int(linha[2:6]), int(linha[6:8]), int(linha[8:10])) for linha in linhas}
    cal = Calendario(datas, carregar_feriados())
    # Até o último pregão conhecido (30/12/2024): depois dele o calendário projetaria com o YAML, sem 2024.
    assert cal.ultimo_pregao_conhecido == date(2024, 12, 30)
    assert cal.primeiro_pregao_conhecido == date(2024, 1, 2)
    pregoes = cal.pregoes_entre(date(2024, 1, 2), date(2024, 12, 30))
    assert len(pregoes) == 251  # PETR4 negociou em todos os 251 pregões de 2024
    assert date(2024, 2, 12) not in pregoes and date(2024, 2, 13) not in pregoes  # Carnaval
    assert date(2024, 2, 14) in pregoes  # Quarta-feira de Cinzas tem pregão
    assert cal.proximo_pregao(date(2024, 11, 19)) == date(2024, 11, 21)  # 20/11/2024 sem pregão


def test_feriados_yaml_versionado_e_consistente() -> None:
    feriados = carregar_feriados()
    assert {2025, 2026, 2027} <= feriados.anos
    for ano in feriados.anos:
        for dia in feriados.do_ano(ano):
            assert dia.year == ano and dia.weekday() < 5


def test_feriados_2025_conferem_com_o_cotahist_2025() -> None:
    # Pregões de 2025 = dias úteis menos o que está no YAML; 250 pregões no COTAHIST_A2025 real.
    feriados = carregar_feriados()
    dias = [d for d in _dias_uteis(date(2025, 1, 1), date(2025, 12, 31)) if d not in feriados.do_ano(2025)]
    assert len(dias) == 250


def test_carregar_feriados_recusa_fim_de_semana_e_ano_trocado(tmp_path: Path) -> None:
    arquivo = tmp_path / "feriados.yaml"
    arquivo.write_text("anos:\n  2026:\n    status: previsto\n    dias:\n      - {data: 2026-10-10, motivo: x}\n")
    with pytest.raises(ValueError, match="2026-10-10"):
        carregar_feriados(arquivo)
    arquivo.write_text("anos:\n  2026:\n    status: previsto\n    dias:\n      - {data: 2027-01-01, motivo: x}\n")
    with pytest.raises(ValueError, match="2027-01-01"):
        carregar_feriados(arquivo)


# --- calendario_da_base -------------------------------------------------------------------------------------------


def _gravar_pregoes(parquet_dir: Path, pregoes: list[date]) -> None:
    df = pl.DataFrame({"data": pregoes})
    for ano in sorted({d.year for d in pregoes}):
        caminho = caminho_particao(parquet_dir, "pregoes", ano)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        df.filter(pl.col("data").dt.year() == ano).write_parquet(caminho)


def test_carregar_feriados_com_yaml_invalido_levanta_value_error(tmp_path: Path) -> None:
    """YAML malformado vira ValueError (a CLI reporta `erro:` em vez de traceback)."""
    arquivo = tmp_path / "feriados.yaml"
    arquivo.write_text("anos: [1, 2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML inválido"):
        carregar_feriados(arquivo)


def test_calendario_da_base_sem_pregoes_e_none(tmp_path: Path, feriados: Feriados) -> None:
    assert calendario_da_base(tmp_path / "parquet", feriados) is None
    (tmp_path / "parquet" / "pregoes").mkdir(parents=True)
    assert calendario_da_base(tmp_path / "parquet", feriados) is None


def test_calendario_da_base_le_todas_as_particoes(tmp_path: Path, feriados: Feriados) -> None:
    pregoes = [date(2015, 6, 12), date(2015, 6, 15), date(2016, 1, 4)]
    _gravar_pregoes(tmp_path / "parquet", pregoes)
    cal = calendario_da_base(tmp_path / "parquet", feriados)
    assert cal is not None
    assert cal.ultimo_pregao_conhecido == date(2016, 1, 4)
    assert cal.eh_pregao(date(2015, 6, 15))
    assert not cal.eh_pregao(date(2015, 6, 16))  # dia útil ausente da base não é pregão
    assert cal.proximo_pregao(date(2015, 6, 15)) == date(2016, 1, 4)
    with pytest.raises(CalendarioIndisponivel):
        cal.eh_pregao(date(2015, 6, 11))


def test_calendario_da_base_usa_o_feriados_yaml_por_padrao(tmp_path: Path) -> None:
    _gravar_pregoes(tmp_path / "parquet", [date(2024, 12, 30)])
    cal = calendario_da_base(tmp_path / "parquet")
    assert cal is not None
    assert not cal.eh_pregao(date(2025, 1, 1))  # Confraternização Universal, de config/feriados.yaml
    assert cal.eh_pregao(date(2025, 1, 2))
