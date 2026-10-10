"""Janelas anuais com releitura e escolha da cópia que vale (`mercado.fontes.copias`)."""

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fakes.armazem_falso import Montado, armazem_falso

from mercado.fontes.copias import (
    AnoDaConsulta,
    Copia,
    Janela,
    Lidos,
    anos_que_valem,
    copias_que_valem,
    janelas,
    pendentes_anuais,
)
from mercado.fontes.formato_macro import ErroFormatoMacro
from mercado.raw.armazem import ResultadoDownload

# --- janelas -------------------------------------------------------------------------------------


def test_anos_fechados_e_janela_aberta_de_ate_dois_anos() -> None:
    assert janelas(date(2010, 1, 1), date(2026, 10, 10)) == [
        *(Janela(ano, ano, aberta=False) for ano in range(2010, 2026)),
        Janela(2026, 2026, aberta=True),
    ]


def test_ano_anterior_so_fecha_60_dias_depois_do_fim_do_ano() -> None:
    """O IPCA de dezembro sai em janeiro e o BCB corrige dias recentes: o ano fica aberto até março."""
    assert janelas(date(2010, 1, 1), date(2027, 1, 15))[-1] == Janela(2026, 2027, aberta=True)
    # 2027-03-02 − 60 dias = 2027-01-01: 2026 fecha; um dia antes ainda está aberto.
    assert janelas(date(2010, 1, 1), date(2027, 3, 2))[-2:] == [Janela(2026, 2026, False), Janela(2027, 2027, True)]
    assert janelas(date(2010, 1, 1), date(2027, 3, 1))[-1] == Janela(2026, 2027, aberta=True)


def test_janela_nunca_comeca_antes_de_desde() -> None:
    assert janelas(date(2024, 1, 1), date(2024, 1, 15)) == [Janela(2024, 2024, aberta=True)]
    with pytest.raises(ValueError, match="antes de desde"):
        janelas(date(2024, 1, 1), date(2023, 12, 31))


def test_nome_da_janela() -> None:
    assert Janela(2024, 2024, aberta=False).nome("sgs/12") == "sgs/12/2024.json"
    assert Janela(2026, 2027, aberta=True).nome("sgs/12") == "sgs/12/2026-2027.json"


@pytest.mark.parametrize(
    ("caminho", "copia"),
    [
        ("bcb/sgs/12/2024.json", Copia("sgs/12", 2024, 2024)),
        ("bcb/sgs/12/2026-2027_2027-01-15.json", Copia("sgs/12", 2026, 2027, date(2027, 1, 15))),
        ("bcb/focus/ExpectativasMercadoAnuais/2024.json", Copia("focus/ExpectativasMercadoAnuais", 2024, 2024)),
        ("bcb/sgs/12/2026-2027.json", None),  # a janela aberta sempre tem data
        ("bcb/sgs/12/2024_2027-01-15.json", None),
        ("ibge/sgs/12/2024.json", None),
    ],
)
def test_copia_do_caminho(caminho: str, copia: Copia | None) -> None:
    assert Copia.do_caminho("bcb", caminho) == copia


# --- cópia que vale ------------------------------------------------------------------------------


def _valida(bruto: ResultadoDownload, copia: Copia) -> None:
    if bruto.caminho.read_bytes().startswith(b"ruim"):
        raise ErroFormatoMacro(f"{copia} ruim")


def test_ano_fechado_vale_mais_que_as_abertas_e_aberta_mais_nova_vale_mais(tmp_path: Path) -> None:
    respostas = {"https://x/2025": b"fechado 2025", "https://x/2025-2026": b"aberta"}
    with armazem_falso(tmp_path, respostas) as m:
        for dia in (date(2026, 1, 20), date(2026, 2, 10)):
            m.relogio.atual = datetime(dia.year, dia.month, dia.day, 15, tzinfo=UTC)
            assert m.armazem.obter("bcb", "https://x/2025-2026", "sgs/12/2025-2026.json", datado=True).ok
        assert m.armazem.obter("bcb", "https://x/2025", "sgs/12/2025.json").ok
        escolhidas = anos_que_valem(m.armazem, "bcb", {"sgs/12"}, date(2010, 1, 1), _valida)
        caminhos = {consulta: bruto.caminho.name for consulta, bruto in escolhidas.items()}
    assert sorted((c.ano, c.copia) for c in escolhidas) == [
        (2025, Copia("sgs/12", 2025, 2025)),
        (2026, Copia("sgs/12", 2025, 2026, date(2026, 2, 10))),
    ]
    assert sorted(caminhos.values()) == ["2025-2026_2026-02-10.json", "2025.json"]  # a chave e o bruto concordam


def test_copia_fora_do_formato_cai_para_a_anterior_e_sem_valida_fica_a_primeira(tmp_path: Path) -> None:
    corpos = iter([b"boa", b"ruim"])
    with armazem_falso(tmp_path, {"https://x/2026": lambda: next(corpos)}) as m:
        for dia in (date(2026, 5, 1), date(2026, 5, 2)):
            m.relogio.atual = datetime(dia.year, dia.month, dia.day, 15, tzinfo=UTC)
            assert m.armazem.obter("bcb", "https://x/2026", "sgs/1/2026-2026.json", datado=True).ok
        escolhidas = anos_que_valem(m.armazem, "bcb", {"sgs/1"}, date(2010, 1, 1), _valida)
        assert [c.copia for c in escolhidas] == [Copia("sgs/1", 2026, 2026, date(2026, 5, 1))]

        def nada_vale(bruto: ResultadoDownload, copia: Copia) -> None:
            raise ErroFormatoMacro("não")

        reserva = anos_que_valem(m.armazem, "bcb", {"sgs/1"}, date(2010, 1, 1), nada_vale)
        assert [c.copia for c in reserva] == [Copia("sgs/1", 2026, 2026, date(2026, 5, 2))]


def test_cada_copia_e_conferida_e_validada_uma_vez(tmp_path: Path) -> None:
    validadas: list[Copia] = []

    def conta(bruto: ResultadoDownload, copia: Copia) -> None:
        validadas.append(copia)

    with armazem_falso(tmp_path, {"https://x/2025-2026": b"aberta"}) as m:
        m.relogio.atual = datetime(2026, 2, 1, 15, tzinfo=UTC)
        assert m.armazem.obter("bcb", "https://x/2025-2026", "sgs/12/2025-2026.json", datado=True).ok
        escolhidas = anos_que_valem(m.armazem, "bcb", {"sgs/12"}, date(2010, 1, 1), conta)
    assert sorted(a.ano for a in escolhidas) == [2025, 2026]  # a mesma cópia aberta vale para os dois anos
    assert len(validadas) == 1


def test_anos_antes_de_desde_e_outras_chaves_ficam_de_fora(tmp_path: Path) -> None:
    with armazem_falso(tmp_path, {"https://x/a": b"a", "https://x/b": b"b"}) as m:
        assert m.armazem.obter("bcb", "https://x/a", "sgs/12/2023.json").ok
        assert m.armazem.obter("bcb", "https://x/b", "sgs/11/2024.json").ok
        assert anos_que_valem(m.armazem, "bcb", {"sgs/12"}, date(2024, 1, 1), _valida) == {}


def _por_nome(m, valida, *, reserva: bool = True):  # type: ignore[no-untyped-def]
    """Cópia = caminho; consulta = nome sem data nem extensão (`x/a_2026-05-01.json` -> `a`); a mais nova primeiro."""
    return copias_que_valem(
        m.armazem,
        "x",
        do_caminho=lambda caminho: caminho,
        consultas=lambda caminho: (caminho.split("/")[1].split("_")[0].removesuffix(".json"),),
        preferencia=lambda caminho: [-ord(c) for c in caminho],
        valida=valida,
        reserva=reserva,
    )


def test_bruto_que_sumiu_do_disco_cai_para_a_copia_anterior(tmp_path: Path) -> None:
    with armazem_falso(tmp_path, {"https://x/a": b"a"}) as m:
        for dia in (1, 2):
            m.relogio.atual = datetime(2026, 5, dia, 15, tzinfo=UTC)
            ultimo = m.armazem.obter("x", "https://x/a", "a.json", datado=True)
        ultimo.caminho.unlink()
        escolhidas = _por_nome(m, lambda bruto, copia: None)
        assert {c: copia for c, (copia, _) in escolhidas.items()} == {"a": "x/a_2026-05-01.json"}


def test_sem_reserva_a_consulta_sem_copia_valida_fica_de_fora(tmp_path: Path) -> None:
    def so_b(bruto: ResultadoDownload, copia: str) -> None:
        if bruto.caminho.read_bytes() != b"b":
            raise ErroFormatoMacro(copia)

    with armazem_falso(tmp_path, {"https://x/a": b"a", "https://x/b": b"b"}) as m:
        assert m.armazem.obter("x", "https://x/a", "a.json").ok
        assert m.armazem.obter("x", "https://x/b", "b.json").ok
        assert set(_por_nome(m, so_b)) == {"a", "b"}  # com reserva, `a` volta (inválida) para a normalização falhar
        assert set(_por_nome(m, so_b, reserva=False)) == {"b"}


def test_ano_da_consulta_compara_so_chave_e_ano() -> None:
    """A cópia é o valor escolhido, não a identidade: a mesma consulta com cópias diferentes é a mesma chave."""
    fechada, aberta = Copia("sgs/12", 2024, 2024), Copia("sgs/12", 2024, 2025, date(2025, 1, 10))
    assert AnoDaConsulta("sgs/12", 2024, fechada) == AnoDaConsulta("sgs/12", 2024, aberta)
    assert len({AnoDaConsulta("sgs/12", 2024, fechada), AnoDaConsulta("sgs/12", 2024, aberta)}) == 1
    assert AnoDaConsulta("sgs/12", 2024, aberta) < AnoDaConsulta("sgs/12", 2025, aberta)


def test_pendentes_anuais_por_chave_e_janela(tmp_path: Path) -> None:
    with armazem_falso(tmp_path, {"https://x/a/2025-2025": b"[]"}) as m:
        m.relogio.atual = datetime(2025, 6, 1, 15, tzinfo=UTC)
        assert m.armazem.obter("bcb", "https://x/a/2025-2025", "a/2025-2025.json", datado=True).ok
        itens = pendentes_anuais(
            m.armazem, "bcb", ("a", "b"), date(2024, 1, 1), date(2025, 6, 1),
            lambda chave, janela: f"https://x/{chave}/{janela.inicio}-{janela.fim}", _valida,
        )  # fmt: skip
    assert [(i.nome, i.datado) for i in itens] == [
        ("a/2024.json", False),
        ("b/2024.json", False),
        ("b/2025-2025.json", True),
    ]
    assert itens[0].url == "https://x/a/2024-2024"


def test_ano_fechado_ok_mas_ilegivel_e_pedido_de_novo_como_copia_datada(tmp_path: Path) -> None:
    """A cópia única do ano fechado ilegível não trava a fonte: pede uma datada (uma por dia), que vale."""
    url = "https://x/a/2024-2024"
    respostas = {url: b"ruim", "https://x/a/2025-2025": b"[]"}

    def pendentes(m: Montado) -> list[tuple[str, bool]]:
        itens = pendentes_anuais(
            m.armazem, "bcb", ("a",), date(2024, 1, 1), date(2025, 6, 1),
            lambda chave, janela: f"https://x/{chave}/{janela.inicio}-{janela.fim}", _valida,
        )  # fmt: skip
        assert all(i.url == url for i in itens if i.nome.startswith("a/2024"))
        return [(i.nome, i.datado) for i in itens]

    with armazem_falso(tmp_path, respostas) as m:
        m.relogio.atual = datetime(2025, 6, 1, 15, tzinfo=UTC)
        assert m.armazem.obter("bcb", url, "a/2024.json").ok
        assert m.armazem.obter("bcb", "https://x/a/2025-2025", "a/2025-2025.json", datado=True).ok
        assert pendentes(m) == [("a/2024-2024.json", True)]
        m.servidor.respostas[url] = b"bom"
        assert m.armazem.obter("bcb", url, "a/2024-2024.json", datado=True).ok
        assert pendentes(m) == []  # a datada de hoje vale (e não é pedida de novo)
        escolhidas = anos_que_valem(m.armazem, "bcb", {"a"}, date(2024, 1, 1), _valida)
        m.relogio.atual = datetime(2025, 6, 2, 15, tzinfo=UTC)
        assert pendentes(m) == [("a/2025-2025.json", True)]  # o ano fechado continua resolvido
    vale = {c.ano: c.copia for c in escolhidas}[2024]
    assert vale == Copia("a", 2024, 2024, date(2025, 6, 1))
    assert vale.definitiva(2024)


def test_copia_definitiva() -> None:
    assert Copia("a", 2024, 2024).definitiva(2024)
    aberta = Copia("a", 2025, 2026, date(2026, 2, 10))  # 2026-02-10 − 60 dias = 2025-12-12: 2025 ainda aberto
    assert not aberta.definitiva(2025)
    assert Copia("a", 2025, 2026, date(2026, 3, 5)).definitiva(2025)
    assert not Copia("a", 2025, 2026, date(2026, 3, 5)).definitiva(2026)


def test_lidos_recusa_bruto_sem_sha256(tmp_path: Path) -> None:
    falha = ResultadoDownload("x", "https://x/a", tmp_path / "a.json", "falha", "c1", erro="404")
    with pytest.raises(ValueError, match="sem sha256"):
        Lidos[str]().ler(falha, bytes.decode)


def test_lidos_interpreta_cada_bruto_uma_vez_e_nao_guarda_erro(tmp_path: Path) -> None:
    with armazem_falso(tmp_path, {"https://x/a": b"a"}) as m:
        bruto = m.armazem.obter("x", "https://x/a", "a.json")
    lidos: Lidos[str] = Lidos()
    chamadas: list[bytes] = []

    def interpretar(conteudo: bytes) -> str:
        chamadas.append(conteudo)
        return conteudo.decode()

    assert lidos.ler(bruto, interpretar) == lidos.ler(bruto, interpretar) == "a"
    assert chamadas == [b"a"]

    def falha(conteudo: bytes) -> str:
        raise ErroFormatoMacro("ruim")

    outro: Lidos[str] = Lidos()
    for _ in range(2):  # a cópia de reserva (inválida) levanta de novo na normalização
        with pytest.raises(ErroFormatoMacro):
            outro.ler(bruto, falha)
