"""Persistência da Rodada (`mercado.rodada.modelos`, `mercado.rodada.registro`): id seguro, trava por Rodada, contagem
e uso a partir do disco (registro tipado; fora do formato = erro, nunca zero), arquivamento do registro
pausado/interrompido e leitura de `rodada.yaml`/`estado.json`."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from mercado.analista.chamar import (
    IsolamentoDecisao,
    RegistroInvalido,
    ResumoDecisao,
    UsoDecisao,
    UsoTentativa,
    UsoTotal,
    ler_registro,
)
from mercado.arquivos import texto_json
from mercado.backtest.persistencia import Codigo
from mercado.rodada import modelos as m
from mercado.rodada import registro as reg


@pytest.mark.parametrize(
    "rodada_id", ["../fora", "/tmp/x", "v001-treino-amostrada", "v1-treino-amostrada-1", "v001-paper-amostrada-1"]
)
def test_id_fora_do_formato_e_recusado(tmp_path: Path, rodada_id: str) -> None:
    with pytest.raises(m.RodadaInexistente, match="inválido"):
        m.diretorio_da_rodada(tmp_path, rodada_id)


def test_id_valido(tmp_path: Path) -> None:
    for rodada_id in ("v001-treino-amostrada-1", "v012-validacao-completa-3", "v001-teste-completa-anon-2"):
        assert m.diretorio_da_rodada(tmp_path, rodada_id) == tmp_path / rodada_id


def test_trava_por_rodada(tmp_path: Path) -> None:
    a, b = tmp_path / "v001-treino-amostrada-1", tmp_path / "v001-treino-amostrada-2"
    a.mkdir()
    b.mkdir()
    assert not m.em_execucao(a)
    assert not (tmp_path / ".v001-treino-amostrada-1.lock").exists()  # a sonda não cria a trava
    with m.trava_da_rodada(a):
        assert m.em_execucao(a) and not m.em_execucao(b)
        with pytest.raises(m.RodadaEmUso, match="v001-treino-amostrada-1"), m.trava_da_rodada(a):
            pass
        with m.trava_da_rodada(b):  # outra Rodada: em paralelo
            assert m.em_execucao(b)
            with m.trava_da_rodada(a.with_name("v001-treino-amostrada-3")):  # a sonda não segura a trava
                pass
    assert not m.em_execucao(a) and not m.em_execucao(b)
    assert (tmp_path / ".v001-treino-amostrada-1.lock").exists()  # ao lado, fora da pasta da Rodada
    with m.trava_da_rodada(a):  # a sonda de `status` não deixa a trava ocupada para quem vem depois
        pass


def _registro(pasta: Path, status: str | None, duracao: float, custo: float, *, isolamento: bool = False) -> None:
    """Um registro de Decisão no formato de `chamar.gravar_registro` (sem `resultado.json`: incompleto)."""
    pasta.mkdir(parents=True, exist_ok=True)
    total = UsoTotal(tentativas=1, duracao_s=duracao, custo_usd=custo, tokens={"input_tokens": 10}, modelos=["m"])
    uso = UsoDecisao(
        por_tentativa=[UsoTentativa(numero=1, duracao_s=duracao, uso={}, limite=None)],
        total=total,
        modelo_pedido="sonnet",
        esforco="low",
    )
    (pasta / "uso.json").write_text(texto_json(uso.model_dump(mode="json")), encoding="utf-8")
    if status is not None:
        avisos = IsolamentoDecisao(
            acessos_fora=["tentativa 1: Read: /etc/passwd"] if isolamento else [], permissoes_negadas=[]
        )
        resumo = ResumoDecisao.model_validate(
            {"status": status, "motivo": "m", "d": date(2012, 1, 5), "versao": "v001", "versao_congelada": True,
             "tentativas": 1, "ordens": 0, "falhas": [None], "isolamento": avisos}
        )  # fmt: skip
        (pasta / "resultado.json").write_text(texto_json(resumo.model_dump(mode="json")), encoding="utf-8")


def test_contagem_e_uso_vem_dos_registros(tmp_path: Path) -> None:
    decisoes = tmp_path / "decisoes"
    _registro(decisoes / "2012-01-05", "valida", 2.0, 0.01, isolamento=True)
    _registro(decisoes / "2012-01-19", "sem_novas_posicoes", 4.0, 0.02)
    _registro(decisoes / "2012-02-02", "valida", 6.0, 0.03)
    _registro(decisoes / "2012-02-02" / "pausa-1", "pausa", 1.0, 0.001)  # pausou antes de ser refeita
    _registro(decisoes / "2012-02-16", "pausa", 0.5, 0.0)  # pausada agora
    _registro(decisoes / "2012-03-01", None, 9.0, 0.5)  # interrompida (sem resultado): só o uso conta
    (decisoes / ".oculta").mkdir()
    contagem, uso = reg.contar(tmp_path, total=6)
    assert contagem == m.ContagemDecisoes(
        total=6, feitas=3, valida=2, sem_novas_posicoes=1, pausas=2, violacoes=0, avisos_isolamento=1
    )
    assert uso.tentativas == 6 and uso.duracao_s == pytest.approx(22.5) and uso.custo_usd == pytest.approx(0.561)
    assert uso.tokens == {"input_tokens": 60} and uso.duracao_feitas_s == pytest.approx(12.0) and uso.modelos == ["m"]
    estado = m.EstadoRodada(status="rodando", decisoes=contagem, uso=uso)
    assert estado.tempo_medio_s == pytest.approx(4.0) and estado.estimado_s == pytest.approx(12.0)
    assert reg.contar(tmp_path / "vazia", total=2)[0] == m.ContagemDecisoes(total=2)
    assert m.EstadoRodada(status="rodando", decisoes=m.ContagemDecisoes(total=2)).estimado_s is None


@pytest.mark.parametrize(
    "estrago",
    [
        ("resultado.json", '{"status": "valida"'),  # truncado
        ("resultado.json", '{"status": "outro", "isolamento": {}}'),  # fora do formato
        ("uso.json", '{"total": {"tentativas": "x"}}'),
        ("uso.json", None),  # resultado.json sem uso.json (gravado antes dele)
    ],
)
def test_registro_fora_do_formato_e_erro_nao_zero(tmp_path: Path, estrago: tuple[str, str | None]) -> None:
    pasta = tmp_path / "decisoes" / "2012-01-05"
    _registro(pasta, "valida", 2.0, 0.01)
    lido = ler_registro(pasta)
    assert lido is not None and lido.concluida
    arquivo, texto = estrago
    if texto is None:
        (pasta / arquivo).unlink()
    else:
        (pasta / arquivo).write_text(texto, encoding="utf-8")
    with pytest.raises(RegistroInvalido):
        reg.contar(tmp_path, total=1)


def test_arquivar_guarda_o_registro_e_os_anteriores(tmp_path: Path) -> None:
    pasta = tmp_path / "2012-02-02"
    _registro(pasta / "pausa-1", "pausa", 1.0, 0.0)
    _registro(pasta, "pausa", 2.0, 0.0)
    (pasta / "log").mkdir()
    destino = reg.arquivar(pasta, "pausa")
    assert destino == pasta / "pausa-2"
    assert sorted(p.name for p in pasta.iterdir()) == ["pausa-1", "pausa-2"]
    assert sorted(p.name for p in destino.iterdir()) == ["log", "resultado.json", "uso.json"]
    _registro(pasta, None, 3.0, 0.0)
    assert reg.arquivar(pasta, "interrompida") == pasta / "interrompida-1"
    assert sorted(p.name for p in pasta.iterdir()) == ["interrompida-1", "pausa-1", "pausa-2"]


def test_config_e_estado_ida_e_volta(tmp_path: Path) -> None:
    pasta = tmp_path / "v001-treino-amostrada-1"
    pasta.mkdir()
    with pytest.raises(m.RodadaInexistente):
        m.ler_config(pasta)
    with pytest.raises(m.RodadaInexistente):
        m.ler_estado(pasta)
    config = m.ConfigRodada(
        id=pasta.name, versao="v001", versao_tag="analista-v001", vault_commit="a" * 40, modelo="sonnet",
        esforco="low", schema_snapshot=1, contrato_ordem=1, split="treino", incluir_teste=False, tipo="amostrada",
        anonimizado=False, semente=None, inicio=date(2012, 1, 2), fim=date(2012, 3, 27), pregoes=60,
        pregoes_sha256="b" * 64,
        datas_de_decisao=m.DatasGravadas(quantidade=6, sha256="c" * 64, primeira=date(2012, 1, 5), ultima=None),
        carga_id="brinquedo", codigo=Codigo(commit=None, diff_sha256=None),
    )  # fmt: skip
    (pasta / m.ARQUIVO_RODADA).write_text(config.yaml(), encoding="utf-8")
    assert m.ler_config(pasta) == config
    assert "datas_de_decisao:\n  quantidade: 6" in config.yaml()
    (pasta / m.ARQUIVO_RODADA).write_text("id: [\n", encoding="utf-8")
    with pytest.raises(m.RodadaDivergente, match="ilegível"):
        m.ler_config(pasta)
    estado = m.EstadoRodada(
        status="pausada", motivo="limite", fase="decisao", decisao_em=date(2012, 1, 5),
        decisoes=m.ContagemDecisoes(total=6),
    )  # fmt: skip
    m.gravar_estado(pasta, estado)
    assert m.ler_estado(pasta) == estado
    assert m.listar_rodadas(tmp_path) == [pasta]
    (pasta / m.ARQUIVO_ESTADO).write_text('{"status": "rodando"', encoding="utf-8")  # truncado
    with pytest.raises(m.RodadaDivergente, match="ilegível"):
        m.ler_estado(pasta)
