"""Fonte `anbima_ettj`: parse do CSV da ETTJ (Svensson + vértices), POST por Dt_Ref e janela de ~3 semanas."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fakes.armazem_falso import armazem_falso
from fakes.macro_fixtures import ler

from mercado.fontes.anbima_ettj import URL, AnbimaEttjFonte, CopiaEttj, DiaEttj, ler_ettj
from mercado.fontes.formato_macro import ErroFormatoMacro
from mercado.regras.calendario import Calendario, Feriados
from mercado.tabelas.registro import REGISTRO
from mercado.tabelas.schemas import validar_schema

CSV = ler("anbima_ettj_2026-10-08.csv")
DIA = date(2026, 10, 8)


def _calendario() -> Calendario:
    """Pregões de setembro e outubro de 2026 (dias úteis; 12/10 é feriado)."""
    inicio, fim = date(2026, 9, 1), date(2026, 10, 9)
    dias = [inicio + timedelta(n) for n in range((fim - inicio).days + 1)]
    return Calendario(
        [d for d in dias if d.weekday() < 5],
        Feriados({2026: frozenset({date(2026, 10, 12), date(2026, 11, 2), date(2026, 11, 20)})}),
    )


def test_ler_ettj_da_fixture_real() -> None:
    ettj = ler_ettj(CSV, DIA, "fixture")
    svensson = dict(ettj.svensson)
    assert set(svensson) == {"pre", "ipca"}
    assert svensson["pre"][0] == pytest.approx(0.122667192854125)
    assert svensson["pre"][1] == pytest.approx(1.61816403132344e-02)
    assert len(svensson["ipca"]) == 6
    vertices = {(c, v): t for c, v, t in ettj.vertices}
    assert vertices[("ipca", 252)] == Decimal("6.1851")
    assert vertices[("pre", 252)] == Decimal("12.5871")
    assert vertices[("inflacao_implicita", 1008)] == Decimal("5.4830")  # "1.008" com ponto de milhar
    assert vertices[("pre_circular_3361", 21)] == Decimal("13.6969")
    assert ("pre", 2646) not in vertices and ("ipca", 2646) in vertices  # célula vazia = sem vértice
    assert {c for c, _, _ in ettj.vertices} == {"ipca", "pre", "inflacao_implicita", "pre_circular_3361"}


def test_resposta_vazia_e_erro_de_formato() -> None:
    """A ANBIMA responde 200 sem corpo fora da janela ou em dia sem curva; só pregões da janela são pedidos."""
    with pytest.raises(ErroFormatoMacro, match="vazia"):
        ler_ettj(b"", DIA, "t")


@pytest.mark.parametrize(
    ("conteudo", "mensagem"),
    [
        (CSV.replace(b"08/10/2026;Beta", b"07/10/2026;Beta"), "cabeçalho dos parâmetros"),
        (CSV.replace(b"PREFIXADOS (CIRCULAR 3.361)", b"OUTRA CURVA"), "CIRCULAR"),
        (CSV.replace(b"Vertices;Taxa (%a.a.)", b"Vertices;Outra"), "cabeçalho Vertices"),
        (CSV.replace(b"252;6,1851;12,5871;6,0290", b"252;6,1851;12,5871"), "colunas"),
        (CSV.replace(b"\r\nIPCA;", b"\r\nIGPM;"), "parâmetros"),
        (b"lixo", "3 blocos"),
    ],
)
def test_ler_ettj_fora_do_formato(conteudo: bytes, mensagem: str) -> None:
    with pytest.raises(ErroFormatoMacro, match=mensagem):
        ler_ettj(conteudo, DIA, "t")


def test_pendentes_so_pregoes_da_janela_antes_de_ate(tmp_path: Path) -> None:
    with armazem_falso(tmp_path) as m:
        fonte = AnbimaEttjFonte(m.armazem, calendario=_calendario())
        itens = fonte.pendentes(date(2026, 10, 10))
    dias = [date.fromisoformat(i.nome.removeprefix("ettj/").removesuffix(".csv")) for i in itens]
    assert dias[0] == date(2026, 9, 21) and dias[-1] == date(2026, 10, 9)  # 21 dias corridos até a véspera
    assert all(d.weekday() < 5 for d in dias)
    assert itens[0].formulario == (("Idioma", "PT"), ("Dt_Ref", "21/09/2026"), ("saida", "csv"))
    assert {i.url for i in itens} == {URL}
    assert not any(i.aceita_vazio for i in itens)


def test_baixa_por_post_um_arquivo_por_dia_e_normaliza(tmp_path: Path) -> None:
    with armazem_falso(tmp_path) as m:
        m.servidor.formularios[(URL, "Idioma=PT&Dt_Ref=08%2F10%2F2026&saida=csv")] = CSV
        m.servidor.formularios[(URL, "Idioma=PT&Dt_Ref=09%2F10%2F2026&saida=csv")] = b""
        fonte = AnbimaEttjFonte(m.armazem, calendario=_calendario())
        resultados = {i.nome: fonte.baixar(i) for i in fonte.pendentes(date(2026, 10, 10))}
        assert resultados["ettj/2026-10-08.csv"].ok
        assert not resultados["ettj/2026-10-07.csv"].ok  # 404 do servidor falso: falha registrada
        vazio = resultados["ettj/2026-10-09.csv"]  # pregão sem curva: falha, e o dia continua pendente
        assert not vazio.ok and "sem corpo" in (vazio.erro or "") and not vazio.caminho.exists()
        assert [i.nome for i in fonte.pendentes(date(2026, 10, 10)) if i.nome >= "ettj/2026-10-08"] == [
            "ettj/2026-10-09.csv"
        ]
        brutos = fonte.disponiveis()
        assert sorted(brutos) == [DiaEttj(date(2026, 10, 8))]
        tabelas = fonte.normalizar(brutos)
    vertices, svensson = tabelas["ettj"], tabelas["ettj_svensson"]
    validar_schema(vertices, "ettj", REGISTRO["ettj"].schema)
    validar_schema(svensson, "ettj_svensson", REGISTRO["ettj_svensson"].schema)
    assert set(vertices["data"]) == {DIA}
    assert set(vertices["liberado_em"]) == set(svensson["liberado_em"]) == {date(2026, 10, 9)}
    assert svensson.height == 2 and set(vertices["fonte"]) == {"anbima_ettj"}


def test_pregao_que_volta_vazio_e_pedido_de_novo_e_entra_quando_a_curva_sai(tmp_path: Path) -> None:
    """Instabilidade ou publicação atrasada: o 1º pedido volta vazio, o da carga seguinte traz a curva."""
    corpos = iter([b"", CSV])
    with armazem_falso(tmp_path) as m:
        m.servidor.formularios[(URL, "Idioma=PT&Dt_Ref=08%2F10%2F2026&saida=csv")] = lambda: next(corpos)
        fonte = AnbimaEttjFonte(m.armazem, calendario=_calendario())
        for carga in (date(2026, 10, 9), date(2026, 10, 10)):
            m.relogio.atual = datetime(carga.year, carga.month, carga.day, 23, tzinfo=UTC)
            for item in fonte.pendentes(carga):
                if item.nome == "ettj/2026-10-08.csv":
                    resultado = fonte.baixar(item)
            assert resultado.ok == (carga == date(2026, 10, 10))
        assert all(i.nome != "ettj/2026-10-08.csv" for i in fonte.pendentes(date(2026, 10, 10)))
        ettj = fonte.normalizar(fonte.disponiveis())["ettj"]
    assert set(ettj["data"]) == {DIA}


def test_arquivo_ok_vazio_ou_fora_do_formato_nao_entra_nos_disponiveis(tmp_path: Path) -> None:
    """Sem reserva: o arquivo do dia é imutável e devolvê-lo travaria `ettj` (um vazio `ok` vem de antes da
    regra `aceita_vazio=False`)."""
    with armazem_falso(tmp_path) as m:
        m.servidor.formularios[(URL, "")] = b""
        assert m.armazem.obter("anbima_ettj", URL, "ettj/2026-10-07.csv", metodo="POST").ok
        fonte = AnbimaEttjFonte(m.armazem, calendario=_calendario())
        assert fonte.disponiveis() == {}


FORMULARIO_08 = (URL, "Idioma=PT&Dt_Ref=08%2F10%2F2026&saida=csv")


def test_arquivo_fora_do_formato_nao_entra_nos_disponiveis_e_o_dia_e_pedido_de_novo(tmp_path: Path) -> None:
    with armazem_falso(tmp_path) as m:
        m.servidor.formularios[FORMULARIO_08] = b"<html>erro</html>"
        m.relogio.atual = datetime(2026, 10, 9, 23, tzinfo=UTC)
        fonte = AnbimaEttjFonte(m.armazem, calendario=_calendario())
        for item in fonte.pendentes(date(2026, 10, 9)):
            fonte.baixar(item)
        assert fonte.disponiveis() == {}
        assert m.armazem.tem_ok("anbima_ettj", URL, "ettj/2026-10-08.csv")  # gravado ok, mas inválido
        de_novo = [i for i in fonte.pendentes(date(2026, 10, 9)) if i.nome == "ettj/2026-10-08.csv"]
        assert len(de_novo) == 1 and de_novo[0].datado and not de_novo[0].aceita_vazio
        assert de_novo[0].formulario == DiaEttj(DIA).formulario


def test_html_de_erro_e_depois_a_curva_o_dia_entra_e_o_arquivo_ruim_fica(tmp_path: Path) -> None:
    """1º POST devolve uma página HTML (200, gravada ok); o da carga seguinte traz a curva numa cópia datada."""
    corpos = iter([b"<html>erro</html>", CSV])
    with armazem_falso(tmp_path) as m:
        m.servidor.formularios[FORMULARIO_08] = lambda: next(corpos)
        fonte = AnbimaEttjFonte(m.armazem, calendario=_calendario())
        for carga in (date(2026, 10, 9), date(2026, 10, 10)):
            m.relogio.atual = datetime(carga.year, carga.month, carga.day, 23, tzinfo=UTC)
            itens = [i for i in fonte.pendentes(carga) if i.nome == "ettj/2026-10-08.csv"]
            assert len(itens) == 1 and itens[0].datado == (carga == date(2026, 10, 10))
            assert fonte.baixar(itens[0]).ok
        assert all(i.nome != "ettj/2026-10-08.csv" for i in fonte.pendentes(date(2026, 10, 10)))
        brutos = fonte.disponiveis()
        assert list(brutos) == [DiaEttj(DIA)]
        assert brutos[DiaEttj(DIA)].caminho.name == "2026-10-08_2026-10-10.csv"
        ruim = m.cfg.raw_dir / "anbima_ettj" / "ettj" / "2026-10-08.csv"
        assert ruim.read_bytes() == b"<html>erro</html>"  # guardado para análise
        ettj = fonte.normalizar(brutos)["ettj"]
    assert set(ettj["data"]) == {DIA}


def test_pedido_datado_ja_feito_hoje_espera_a_proxima_carga(tmp_path: Path) -> None:
    """Com o 1º arquivo e a cópia de hoje ambos inválidos, não há o que pedir até o dia seguinte."""
    with armazem_falso(tmp_path) as m:
        m.servidor.formularios[FORMULARIO_08] = b"<html>erro</html>"
        fonte = AnbimaEttjFonte(m.armazem, calendario=_calendario())
        m.relogio.atual = datetime(2026, 10, 9, 23, tzinfo=UTC)
        for _ in range(2):
            for item in [i for i in fonte.pendentes(date(2026, 10, 9)) if i.nome == "ettj/2026-10-08.csv"]:
                m.relogio.atual += timedelta(minutes=1)  # PK do manifesto = url + instante
                assert fonte.baixar(item).ok
        assert all(i.nome != "ettj/2026-10-08.csv" for i in fonte.pendentes(date(2026, 10, 9)))
        assert fonte.disponiveis() == {}
    assert len([p for p in m.servidor.pedidos if "08%2F10%2F2026" in p]) == 2


def test_caminho_do_dia() -> None:
    assert CopiaEttj.do_caminho("anbima_ettj/ettj/2026-10-08.csv") == CopiaEttj(DiaEttj(DIA))
    assert CopiaEttj.do_caminho("anbima_ettj/ettj/2026-10-08_2026-10-10.csv") == CopiaEttj(
        DiaEttj(DIA), date(2026, 10, 10)
    )
    assert DiaEttj(DIA).nome == "ettj/2026-10-08.csv"
    assert CopiaEttj.do_caminho("anbima_ettj/2026-10-08.csv") is None
    assert CopiaEttj.do_caminho("anbima_ettj/ettj/2026-10-08_x.csv") is None


def test_copia_datada_mais_nova_vem_antes() -> None:
    copias = [
        CopiaEttj(DiaEttj(DIA)),
        CopiaEttj(DiaEttj(DIA), date(2026, 10, 10)),
        CopiaEttj(DiaEttj(DIA), date(2026, 10, 12)),
    ]
    assert [c.baixado_em for c in sorted(copias, key=lambda c: c.preferencia)] == [
        date(2026, 10, 12),
        date(2026, 10, 10),
        None,
    ]


def test_relogio_nao_entra_no_nome(tmp_path: Path) -> None:
    """O arquivo é imutável por Dt_Ref: baixar em outro dia não cria cópia nova."""
    with armazem_falso(tmp_path) as m:
        m.servidor.formularios[(URL, "Idioma=PT&Dt_Ref=08%2F10%2F2026&saida=csv")] = CSV
        fonte = AnbimaEttjFonte(m.armazem, calendario=_calendario())
        item = next(i for i in fonte.pendentes(date(2026, 10, 10)) if i.nome == "ettj/2026-10-08.csv")
        assert fonte.baixar(item).baixado_agora
        m.relogio.atual = datetime(2026, 10, 20, tzinfo=UTC)
        assert not fonte.baixar(item).baixado_agora
