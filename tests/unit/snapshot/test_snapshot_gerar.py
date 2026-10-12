"""Gerador do Snapshot (`snapshot.gerar` e os módulos de leitura, resumo, detalhes e manifesto) na base sintética:
estrutura, seções, determinismo, orçamento, datas conhecidas em D e erros."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fixtures import base_sintetica as s
from fixtures import mercado_brinquedo as b

from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.conta import Conta
from mercado.backtest.ordens import Gatilhos
from mercado.config import Config
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import DataNaoEPregao
from mercado.snapshot import gerar as g
from mercado.snapshot.conhecidas import datas_conhecidas_em_d
from mercado.snapshot.conta import ContaView, conta_view
from mercado.snapshot.detalhes import PREGOES_DIARIOS
from mercado.snapshot.formato import tokens_aprox
from mercado.snapshot.manifesto import Manifesto, ler_manifesto
from mercado.snapshot.vazamento import DataFutura, DatasFuturas, escanear

D_MARCO = date(2012, 3, 1)
D_JANEIRO = date(2012, 1, 16)  # VALE3 sem negócio nesse pregão; Universo de janeiro (5 ativos)


@pytest.fixture(scope="module")
def cfg_base(tmp_path_factory: pytest.TempPathFactory) -> Config:
    return s.gravar(tmp_path_factory.mktemp("base_sintetica"))


def _gerar(cfg: Config, d: date, destino: Path, conta: ContaView | None = None) -> Manifesto:
    with BaseEm(d, cfg=cfg) as base:
        return g.gerar_snapshot(d, base, conta or ContaView.vazia(d, cfg_backtest_padrao()), "1", destino)


def _arquivos(pasta: Path) -> dict[str, bytes]:
    return {p.relative_to(pasta).as_posix(): p.read_bytes() for p in sorted(pasta.rglob("*")) if p.is_file()}


def _conta_com_posicoes(d: date) -> ContaView:
    conta = Conta.nova(Decimal("100000"))
    conta.comprar(
        "VALE3", 300, Decimal("39.00"), Decimal("4.04"), classe="acao", id_tese="t-vale-01",
        aberta_em=date(2012, 2, 1), conviccao=3, gatilhos=Gatilhos(stop=Decimal("37.50"), alvo=Decimal("42.00")),
    )  # fmt: skip
    conta.comprar(
        "PETR4", 500, Decimal("21.00"), Decimal("3.62"), classe="acao", id_tese="t-petr-01",
        aberta_em=date(2012, 2, 15), conviccao=5, gatilhos=Gatilhos(stop=Decimal("20.00"), prazo_pregoes=30),
    )  # fmt: skip
    i = b.PREGOES.index(d)
    precos = {"VALE3": b.fechamento("VALE3", i), "PETR4": b.fechamento("PETR4", i)}
    teses = {"t-vale-01": "Minério em recuperação; invalida se perder 37,50.", "t-petr-01": "Tendência de alta."}
    return conta_view(conta, d, precos, cfg_backtest_padrao(), pregoes=s.PREGOES, teses=teses)


def test_estrutura_de_arquivos(cfg_base: Config, tmp_path: Path):
    m = _gerar(cfg_base, D_MARCO, tmp_path / "snap")
    assert sorted(_arquivos(tmp_path / "snap")) == [
        "ativos/BBDC4.md", "ativos/BOVA11.md", "ativos/PETR4.md", "carteira.md", "eventos.md", "macro.md",
        "manifesto.json", "opcoes/PETR4.md", "resumo.md",
    ]  # fmt: skip
    assert m.universo == ("BOVA11", "PETR4", "BBDC4")
    assert m.objetos_opcoes == ("PETR4",)
    assert m.d == D_MARCO and m.schema_snapshot == "1" and m.modo == "nomeado"
    assert ler_manifesto(tmp_path / "snap") == m
    m_jan = _gerar(cfg_base, D_JANEIRO, tmp_path / "jan")
    assert m_jan.ativos == ("BBDC4", "BOVA11", "OGXP3", "PETR4", "VALE3")


def test_resumo_tem_aviso_no_topo_e_todas_as_secoes(cfg_base: Config, tmp_path: Path):
    _gerar(cfg_base, D_MARCO, tmp_path / "snap")
    resumo = (tmp_path / "snap" / "resumo.md").read_text(encoding="utf-8")
    linhas = resumo.splitlines()
    assert linhas[0] == "# Snapshot de 2012-03-01"
    assert "Simulação" in linhas[2] and "não constituem recomendação de investimento" in linhas[2]
    for secao in ("## Mercado", "## Macro", "## Universo", "## Opções", "## Agenda", "## Carteira"):
        assert secao in resumo
    assert "IBOV" in resumo and "Focus" in resumo and "Curva do Tesouro" in resumo and "Selic meta" in resumo
    assert "| 2 | PETR4 |" in resumo  # Universo ranqueado
    assert "Próximos vencimentos de opções (qualquer tipo, semanais inclusive): 2012-03-19" in resumo
    assert "Sem posições abertas." in resumo
    for detalhe in ("macro.md", "carteira.md", "eventos.md", "ativos/PETR4.md", "opcoes/PETR4.md"):
        texto = (tmp_path / "snap" / detalhe).read_text(encoding="utf-8")
        assert "não constituem recomendação de investimento" in texto.splitlines()[2]


def test_detalhe_do_ativo(cfg_base: Config, tmp_path: Path):
    _gerar(cfg_base, D_MARCO, tmp_path / "snap")
    petr = (tmp_path / "snap" / "ativos" / "PETR4.md").read_text(encoding="utf-8")
    for secao in ("## Técnicos", "## Fundamentos", "## Proventos", "## Histórico diário", "## Histórico semanal"):
        assert secao in petr
    assert "| Beta 252 vs IBOV |" in petr and "| P/L |" in petr and "| Média móvel 200 |" in petr
    diario = petr.split("## Histórico diário")[1].split("## Histórico semanal")[0]
    linhas_diario = [ln for ln in diario.splitlines() if ln.startswith("| 20")]
    assert len(linhas_diario) == PREGOES_DIARIOS
    assert linhas_diario[0].startswith("| 2012-03-01 | 22.08 |")  # o mais recente primeiro; abertura = fech. + 0,03
    semanal = petr.split("## Histórico semanal")[1]
    semanas = [ln for ln in semanal.splitlines() if ln.startswith("| 20")]
    assert 35 <= len(semanas) <= 41  # 189 pregões antes dos 63 diários
    assert max(ln[2:12] for ln in semanas) < linhas_diario[-1][2:12]
    bbdc = (tmp_path / "snap" / "ativos" / "BBDC4.md").read_text(encoding="utf-8")
    assert "desdobramento" in bbdc and "razão 2.0000" in bbdc


def test_mesma_entrada_mesmos_bytes_e_hash(cfg_base: Config, tmp_path: Path):
    conta = _conta_com_posicoes(D_MARCO)
    m1 = _gerar(cfg_base, D_MARCO, tmp_path / "a", conta)
    m2 = _gerar(cfg_base, D_MARCO, tmp_path / "b", conta)
    assert _arquivos(tmp_path / "a") == _arquivos(tmp_path / "b")
    assert m1.hash == m2.hash
    assert _gerar(cfg_base, D_MARCO, tmp_path / "c").hash != m1.hash  # outra Conta
    assert (
        _gerar(cfg_base, date(2012, 3, 2), tmp_path / "d", None).hash != _gerar(cfg_base, D_MARCO, tmp_path / "e").hash
    )


def test_base_com_canarios_gera_o_mesmo_snapshot(cfg_base: Config, tmp_path: Path):
    canarios = s.gravar(tmp_path / "base", s.com_canarios(s.quadros(), D_MARCO))
    _gerar(cfg_base, D_MARCO, tmp_path / "limpa")
    _gerar(canarios, D_MARCO, tmp_path / "canarios")
    assert _arquivos(tmp_path / "limpa") == _arquivos(tmp_path / "canarios")


def test_manifesto_e_hash(cfg_base: Config, tmp_path: Path):
    m = _gerar(cfg_base, D_MARCO, tmp_path / "snap")
    bruto = json.loads((tmp_path / "snap" / "manifesto.json").read_text(encoding="utf-8"))
    assert sorted(bruto["arquivos"]) == sorted(set(_arquivos(tmp_path / "snap")) - {"manifesto.json"})
    for caminho, entrada in m.arquivos.items():
        conteudo = (tmp_path / "snap" / caminho).read_bytes()
        assert entrada.bytes == len(conteudo)
        assert entrada.tokens_aprox == tokens_aprox(conteudo.decode("utf-8"))
    # só D e o conteúdo: nenhuma data posterior a D (nem as conhecidas em D, que o Snapshot cita)
    assert "datas_futuras" not in bruto
    assert "2012-03-19" not in (tmp_path / "snap" / "manifesto.json").read_text(encoding="utf-8")


def test_orcamento_de_tamanho(cfg_base: Config, tmp_path: Path):
    for d in (D_JANEIRO, D_MARCO):
        m = _gerar(cfg_base, d, tmp_path / d.isoformat(), _conta_com_posicoes(d))
        assert m.arquivos["resumo.md"].tokens_aprox <= g.ORCAMENTO_RESUMO
        assert all(e.tokens_aprox <= g.ORCAMENTO_DETALHE for c, e in m.arquivos.items() if c != "resumo.md")


def test_orcamento_excedido_nao_grava_nada(cfg_base: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(g, "ORCAMENTO_DETALHE", 100)
    with pytest.raises(g.OrcamentoExcedido, match="acima do orçamento de 100"):
        _gerar(cfg_base, D_MARCO, tmp_path / "snap")
    assert not (tmp_path / "snap").exists()
    assert list(tmp_path.iterdir()) == []


def test_eventos_longos_sao_cortados_com_aviso(tmp_path: Path):
    muitos = [
        s.evento(5000 + n, "PETR4", date(2012, 2, 27), date(2012, 2, 28), "Comunicado ao Mercado", "",
                  f"Comunicado número {n} com um assunto razoavelmente longo para ocupar espaço", date(2012, 2, 27))
        for n in range(300)
    ]  # fmt: skip
    cfg = s.gravar(tmp_path / "base", s.acrescentar(s.quadros(), "eventos", muitos))
    m = _gerar(cfg, D_MARCO, tmp_path / "snap")
    eventos = (tmp_path / "snap" / "eventos.md").read_text(encoding="utf-8")
    assert "Eventos omitidos pelo orçamento de tamanho" in eventos
    assert m.arquivos["eventos.md"].tokens_aprox <= g.ORCAMENTO_DETALHE


def test_carteira_com_posicoes(cfg_base: Config, tmp_path: Path):
    m = _gerar(cfg_base, D_MARCO, tmp_path / "snap", _conta_com_posicoes(D_MARCO))
    assert "VALE3" in m.ativos and "VALE3" not in m.universo  # posição fora do Universo de março ganha detalhe
    resumo = (tmp_path / "snap" / "resumo.md").read_text(encoding="utf-8")
    assert "| t-petr-01 | acao | PETR4 | 500 |" in resumo
    assert "Minério em recuperação" in resumo
    carteira = (tmp_path / "snap" / "carteira.md").read_text(encoding="utf-8")
    assert "### t-vale-01" in carteira and "| Stop | 37.50 |" in carteira and "| Alvo | 42.00 |" in carteira
    # 01/02 a 01/03, os dois inclusive: 19 pregões de fevereiro (sem o carnaval) + 01/03
    assert "| Dias em aberto (pregões) | 20 |" in carteira
    assert "| Prazo (pregões) | 30 |" in carteira
    vale = (tmp_path / "snap" / "ativos" / "VALE3.md").read_text(encoding="utf-8")
    assert "Na carteira" in vale


def _conhecidas(cfg: Config, d: date) -> tuple[DataFutura, ...]:
    with BaseEm(d, cfg=cfg) as base:
        return datas_conhecidas_em_d(base, d)


def test_snapshot_limpo_no_scanner_com_as_datas_conhecidas(cfg_base: Config, tmp_path: Path):
    _gerar(cfg_base, D_MARCO, tmp_path / "snap")
    conhecidas = _conhecidas(cfg_base, D_MARCO)
    assert escanear(tmp_path / "snap", D_MARCO, canarios=s.CANARIOS, datas=DatasFuturas(tuple(conhecidas))) == []
    # sem as datas conhecidas em D, o vencimento seria apontado (no resumo, no eventos.md e na cadeia de opções)
    assert {(o.arquivo, o.trecho) for o in escanear(tmp_path / "snap", D_MARCO)} == {
        ("eventos.md", "2012-03-19"),
        ("opcoes/PETR4.md", "2012-03-19"),
        ("resumo.md", "2012-03-19"),
    }


@pytest.mark.parametrize(
    ("arquivo", "linha"),
    [
        ("macro.md", "| 2012-03-19 | 10.50 |"),  # fora de qualquer local do vencimento
        ("ativos/PETR4.md", "| 2012-03-19 | 22.10 | 22.30 | 21.90 | 22.00 | 1.0 |"),  # histórico de preços
        ("eventos.md", "## Proventos (últimos 12 meses e anunciados)\n| PETR4 | 2012-03-19 |"),  # outra seção
        ("resumo.md", "## Agenda\nAGO em março de 2012 e vencimento em abril de 2012"),  # mês que nenhum Evento citou
        ("opcoes/PETR4.md", "| dividendo | 2012-03-20 |"),  # PETR4 sem provento anunciado: só o vencimento vale
        ("resumo.md", "## Opções\n| PETR4 | 2012-04-16 |"),  # vencimento sem série negociada
    ],
)
def test_data_conhecida_fora_do_local_dela_e_vazamento(cfg_base: Config, tmp_path: Path, arquivo: str, linha: str):
    _gerar(cfg_base, D_MARCO, tmp_path / "snap")
    alvo = tmp_path / "snap" / arquivo
    alvo.write_text(alvo.read_text(encoding="utf-8") + linha + "\n", encoding="utf-8")
    ocorrencias = escanear(tmp_path / "snap", D_MARCO, datas=DatasFuturas(tuple(_conhecidas(cfg_base, D_MARCO))))
    assert [(o.arquivo, o.regra) for o in ocorrencias] == [(arquivo, "data_futura")]


def test_nada_da_carga_entra_no_snapshot(cfg_base: Config, tmp_path: Path):
    d = date(2012, 2, 1)
    _gerar(cfg_base, d, tmp_path / "snap")
    with BaseEm(d, cfg=cfg_base) as base:
        estado = base.estado
    assert estado is not None
    texto = "\n".join(c.decode("utf-8") for c in _arquivos(tmp_path / "snap").values())
    for proibido in (estado.carga_id, "sintetica", "brinquedo", estado.ultimo_pregao.isoformat(), "2012-03-28"):
        assert proibido not in texto


@pytest.mark.parametrize(
    ("d", "base_d", "conta_d", "schema", "erro"),
    [
        (date(2012, 3, 3), date(2012, 3, 3), date(2012, 3, 3), "1", DataNaoEPregao),  # sábado
        (D_MARCO, date(2012, 3, 2), D_MARCO, "1", ValueError),
        (D_MARCO, D_MARCO, date(2012, 3, 2), "1", ValueError),
        (D_MARCO, D_MARCO, D_MARCO, "99", ValueError),
    ],
)
def test_erros_de_entrada(cfg_base: Config, tmp_path: Path, d, base_d, conta_d, schema, erro):
    with BaseEm(base_d, cfg=cfg_base) as base, pytest.raises(erro):
        g.gerar_snapshot(d, base, ContaView.vazia(conta_d, cfg_backtest_padrao()), schema, tmp_path / "snap")
    assert not (tmp_path / "snap").exists()


def test_destino_nao_vazio_e_recusado(cfg_base: Config, tmp_path: Path):
    (tmp_path / "snap").mkdir()
    (tmp_path / "snap" / "x.md").write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError):
        _gerar(cfg_base, D_MARCO, tmp_path / "snap")
    (tmp_path / "vazia").mkdir()
    _gerar(cfg_base, D_MARCO, tmp_path / "vazia")
    assert (tmp_path / "vazia" / "resumo.md").exists()


def test_d_sem_universo_gera_snapshot_degradado(cfg_base: Config, tmp_path: Path):
    d = s.PREGOES_2011[-1]  # 2011: a base sintética ainda não tem Universo
    m = _gerar(cfg_base, d, tmp_path / "snap")
    assert m.universo == () and m.ativos == ()
    resumo = (tmp_path / "snap" / "resumo.md").read_text(encoding="utf-8")
    assert "Universo indisponível em D." in resumo and "## Mercado" in resumo
