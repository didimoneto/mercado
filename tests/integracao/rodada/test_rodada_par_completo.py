"""Par completo nomeada + anonimizada com o Claude falso (`rodada.par.rodar_par`, PRD RF-19; Tarefa 6.4):
as duas Rodadas completas do Treino da base sintética (todo pregão é Data de decisão) com as mesmas Datas, o modo
anonimizado de ponta a ponta (Snapshot e cópia do Vault sem nada real, prompt "P0", Decisão em códigos e na escala
base 100 traduzida de volta para os ativos e preços reais, nova tentativa sem nada real) e o indicador de
contaminação gravado só na Rodada que conclui por último (a outra chega a ele pelo `par`). Também: a anonimizada
agendada enquanto a nomeada pausa, a retomada das duas e um par concluído sem `metricas.json` legível (uma linha no
`rodada.log`, sem indicador)."""

from __future__ import annotations

import json
import re
from contextlib import ExitStack
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from fixtures import mercado_brinquedo as b
from fixtures import rodada_analista as r
from fixtures.rodada_analista import LIMITE, P

from mercado.backtest.ordens import ler_ordens_de_texto
from mercado.backtest.splits import split_da_rodada
from mercado.config import carregar_config
from mercado.pit.base_em import BaseEm
from mercado.rodada import fechamento
from mercado.rodada import modelos as m
from mercado.rodada import orquestrador as o
from mercado.rodada.compactar import extrair
from mercado.rodada.contaminacao import Contaminacao, ParIncompativel, medir, registrar_ao_concluir
from mercado.rodada.par import rodar_par
from mercado.snapshot import anonimizar as an
from mercado.snapshot.anonimizar import Anonimizador
from mercado.snapshot.vazamento import ProibidosAnonimizado, escanear_texto

if TYPE_CHECKING:
    from conftest import ClaudeFalso

SEMENTE = 4242
PEDIDO = o.PedidoRodada(versao="v001", split="treino", tipo="completa", semente=SEMENTE)
TESE = f"{P[0].isoformat()}-1-PETR4"
"""A Tese aberta na 1ª Data do par completo (todo pregão é Data de decisão)."""
P0 = "Data de decisão: P0."


@pytest.fixture
def area(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    return r.preparar(tmp_path, monkeypatch)


def _anonimizador() -> Anonimizador:
    split = split_da_rodada("treino", incluir_teste=False)
    with BaseEm(split.fim, cfg=carregar_config()) as base:
        return Anonimizador.da_base(base, SEMENTE, split.inicio)


def _manter_anon(anon: Anonimizador, tese: str) -> dict[str, Any]:
    return {"id_posicao": anon.codigo_tese(tese), "acao": "manter", "justificativa": "tese de pé"}


def _nova_anon(ativo: str) -> dict[str, Any]:
    """Na escala base 100 do Snapshot (o fechamento bruto de D = 100): stop 25 e alvo 450."""
    return {**r.nova(ativo), "stop": 25.0, "alvo": 450.0}


def _roteiro(anon: Anonimizador, datas: tuple[date, ...], *extras_nomeada: dict[str, Any]) -> list[dict[str, Any]]:
    """Nomeada: abre PETR4 na 1ª Data e mantém nas outras. Anonimizada (todo prompt é "P0"): abre o código de PETR4
    na 1ª; na 2ª, responde primeiro com o ticker real (violação) e depois mantém; mantém nas outras."""
    tese = f"{datas[0].isoformat()}-1-PETR4"  # o id da Tese aberta na 1ª Data
    nomeada = [*extras_nomeada, r.passo(datas[0], json=r.decisao(novas=[r.nova()]))]
    manter_real = {"id_posicao": tese, "acao": "manter", "justificativa": "tese de pé"}
    nomeada += [r.passo(d, json=r.decisao(revisao=[manter_real])) for d in datas[1:]]
    quando = {"quando": {"prompt_contem": P0}}
    manter = {**quando, "json": r.decisao(revisao=[_manter_anon(anon, tese)])}
    anonima = [{**quando, "json": r.decisao(novas=[_nova_anon(anon.codigo_ativo("PETR4"))])}]
    anonima += [{**quando, "json": r.decisao(revisao=[_manter_anon(anon, tese)], novas=[_nova_anon("PETR4")])}, manter]
    anonima += [manter for _ in datas[2:]]
    return [*nomeada, *anonima]


def _sem_nada_real(texto: str, arquivo: str = "") -> bool:
    """Nenhuma forma de ticker e nenhuma data absoluta: o scanner do anonimizado sem lista de proibidos (as contagens
    do `manifesto.json` e das colunas de contagem, pelo `arquivo` e pelo cabeçalho, não são anos)."""
    vazio = ProibidosAnonimizado(frozenset(), frozenset())
    return not escanear_texto(texto, P[0], datas=vazio, arquivo=arquivo)


def test_par_completo_de_ponta_a_ponta(
    area: dict[str, Path], claude_falso: ClaudeFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    anon = _anonimizador()
    claude_falso.passos(*_roteiro(anon, P))
    no_ws: list[list[str]] = []  # o ws/ de cada Decisão, visto na compactação do Snapshot (o mapa já foi gravado)
    compactar = o.compactar

    def compactar_e_listar(origem: Path, destino: Path) -> None:
        no_ws.append(sorted(p.relative_to(origem.parent).as_posix() for p in origem.parent.rglob("*")))
        compactar(origem, destino)

    monkeypatch.setattr(o, "compactar", compactar_e_listar)
    par = rodar_par(PEDIDO, r.ambiente(area))
    nomeada, anonima = par.nomeada, par.anonimizada
    assert nomeada.diretorio.name == "v001-treino-completa-1"
    assert anonima.diretorio.name == "v001-treino-completa-anon-1"
    for desfecho in (nomeada, anonima):
        assert desfecho.estado.status == "concluida", desfecho.estado.motivo
        assert desfecho.estado.decisoes.total == len(P) == 60
    assert nomeada.estado.decisoes.valida == anonima.estado.decisoes.valida == 60
    # rodada.yaml: o par, a semente e as mesmas Datas
    cn, ca = nomeada.config, anonima.config
    assert (cn.par, ca.par) == (anonima.diretorio.name, nomeada.diretorio.name)
    assert (cn.anonimizado, cn.semente, ca.anonimizado, ca.semente) == (False, None, True, SEMENTE)
    assert cn.datas_de_decisao == ca.datas_de_decisao and cn.pregoes_sha256 == ca.pregoes_sha256
    # o analista anonimizado só viu "P0" e nada real; a nova tentativa também
    chamadas = claude_falso.chamadas()
    anonimas = [c for c in chamadas if c["prompt"].startswith(P0)]
    assert len(anonimas) == 61 and len(chamadas) == 121
    for c in anonimas:
        assert _sem_nada_real(c["prompt"]), c["prompt"]
    retentativa = anonimas[2]["prompt"]
    assert "recusada pela validação" in retentativa and "não é código de ativo" in retentativa
    assert anon.codigo_ativo("PETR4") in retentativa  # o ticker real da Decisão recusada virou o código
    # as Ordens anonimizadas apontam para o ativo real, com os preços reais
    reg = anonima.diretorio / "decisoes" / P[0].isoformat()
    (ordem,) = ler_ordens_de_texto((reg / "ordens.jsonl").read_text(encoding="utf-8")).ordens
    referencia = Decimal(str(b.fechamento("PETR4", 0)))
    assert (ordem.ativo, ordem.id_tese, ordem.acao) == ("PETR4", TESE, "abrir")
    assert ordem.stop == (Decimal(25) * referencia / 100).quantize(Decimal("0.01"))
    assert ordem.alvo == (Decimal(450) * referencia / 100).quantize(Decimal("0.01"))
    mapa = json.loads((reg / "anonimizacao.json").read_text(encoding="utf-8"))
    # o mapa de D fica fora do ws/ (que o analista lê) e do Snapshot compactado
    assert len(no_ws) == 120 and all(lista for lista in no_ws)
    assert not any("anonimizacao" in caminho for lista in no_ws for caminho in lista)
    assert mapa["ativos"]["PETR4"] == anon.codigo_ativo("PETR4") and mapa["referencias"]["PETR4"].startswith(
        str(referencia)
    )
    # o Snapshot compactado e o registro da Decisão de uma Data qualquer
    extraido = area["raiz"] / "extraido"
    extrair(anonima.diretorio / "decisoes" / P[30].isoformat() / "snapshot.tar.zst", extraido)
    assert not any(p.name.startswith("anonimizacao") for p in extraido.rglob("*"))
    pasta = extraido / "snapshot"  # o tar guarda a pasta `snapshot/`; o scanner vê os caminhos a partir dela
    assert (pasta / "manifesto.json").is_file()
    for arquivo in sorted(pasta.rglob("*")):
        if arquivo.is_file():
            assert _sem_nada_real(arquivo.read_text(encoding="utf-8"), arquivo.relative_to(pasta).as_posix())
            assert "PETR" not in arquivo.read_text(encoding="utf-8")
    assert json.loads((anonima.diretorio / "decisoes" / P[30].isoformat() / "vazamento.json").read_text()) == []
    revisada = json.loads((anonima.diretorio / "decisoes" / P[30].isoformat() / "decisao.json").read_text())
    assert revisada["revisao"][0]["id_posicao"] == TESE  # a Decisão gravada é a real
    # contaminação: nos dois desfechos, gravada só na pasta da que concluiu por último (a anonimizada), na trava dela
    assert nomeada.contaminacao is not None and nomeada.contaminacao == anonima.contaminacao
    c = anonima.contaminacao
    gravada = Contaminacao.model_validate_json((anonima.diretorio / "contaminacao.json").read_text(encoding="utf-8"))
    assert gravada == c
    assert "Δ (nomeada − anonimizada)" in (anonima.diretorio / "contaminacao.md").read_text(encoding="utf-8")
    assert not (nomeada.diretorio / "contaminacao.json").exists()
    assert c.datas_de_decisao == 60 and c.datas_sha256 == cn.datas_de_decisao.sha256
    assert c.nomeada.metrica_alvo == nomeada.estado.metrica_alvo
    assert c.anonimizada.metrica_alvo == anonima.estado.metrica_alvo
    if c.nomeada.metrica_alvo is not None and c.anonimizada.metrica_alvo is not None:
        assert c.delta_metrica_alvo == pytest.approx(c.nomeada.metrica_alvo - c.anonimizada.metrica_alvo)
    # o relatório das duas mostra a contaminação (o da nomeada é refeito pelo par depois de a anonimizada concluir),
    # e a anonimizada reaproveita as Estratégias de referência medidas para a nomeada (mesmo Split, período e base)
    assert nomeada.relatorio == nomeada.diretorio / "relatorio.md" and anonima.relatorio is not None
    for desfecho in (nomeada, anonima):
        texto = (desfecho.diretorio / "relatorio.md").read_text(encoding="utf-8")
        assert "## Contaminação (par completo)" in texto and c.resumo() in texto
    assert (anonima.diretorio / "referencias.json").read_bytes() == (
        nomeada.diretorio / "referencias.json"
    ).read_bytes()
    # retomar uma concluída devolve a contaminação gravada, sem gravar nada; o status mostra o par
    antes = {p: p.stat().st_mtime_ns for p in anonima.diretorio.iterdir() if p.is_file()}
    de_novo = o.retomar(anonima.diretorio.name, r.ambiente(area))
    assert de_novo.contaminacao == c and len(claude_falso.chamadas()) == 121
    assert {p: p.stat().st_mtime_ns for p in anonima.diretorio.iterdir() if p.is_file()} == antes
    assert o.retomar(nomeada.diretorio.name, r.ambiente(area)).contaminacao is None  # a nomeada não tem o arquivo
    assert m.ler_estado(nomeada.diretorio).status == "concluida"


def test_anonimizada_agendada_enquanto_a_nomeada_pausa(
    area: dict[str, Path], claude_falso: ClaudeFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    # poucas Datas para o teste ser rápido: o mecanismo do par não depende de quantas são
    monkeypatch.setattr(o, "datas_de_decisao", lambda pregoes, tipo: tuple(pregoes[3::10]))
    datas = tuple(P[3::10])
    anon = _anonimizador()
    claude_falso.passos(*_roteiro(anon, datas, r.passo(datas[1], **LIMITE)))
    par = rodar_par(PEDIDO, r.ambiente(area))
    assert par.nomeada.estado.status == "pausada" and par.nomeada.estado.causa == "limite_de_uso"
    agendada = par.anonimizada.estado
    assert (agendada.status, agendada.causa) == ("pausada", "agendada")
    assert par.anonimizada.diretorio.name in (agendada.motivo or "")
    assert not any(c["prompt"].startswith(P0) for c in claude_falso.chamadas())
    nomeada = o.retomar(par.nomeada.diretorio.name, r.ambiente(area))
    assert nomeada.estado.status == "concluida" and nomeada.contaminacao is None  # a anonimizada não rodou
    assert not (nomeada.diretorio / "contaminacao.json").exists()
    anonima = o.retomar(par.anonimizada.diretorio.name, r.ambiente(area))
    assert anonima.estado.status == "concluida", anonima.estado.motivo
    assert anonima.contaminacao is not None and anonima.contaminacao.datas_de_decisao == len(datas)
    assert (anonima.diretorio / "contaminacao.json").exists()
    assert not (par.nomeada.diretorio / "contaminacao.json").exists()  # a pasta do par só é lida
    # o relatório da nomeada, gerado quando ela concluiu, ainda não tem a contaminação; regenerado, mostra a do par
    relatorio_nomeada = par.nomeada.diretorio / "relatorio.md"
    assert "Ainda não medida: o par v001-treino-completa-anon-1 ainda não concluiu (pausada)." in (
        relatorio_nomeada.read_text(encoding="utf-8")
    )
    assert "## Contaminação (par completo)" in (anonima.diretorio / "relatorio.md").read_text(encoding="utf-8")
    fechamento.relatorio(par.nomeada.diretorio.name, r.ambiente(area))
    assert anonima.contaminacao.resumo() in relatorio_nomeada.read_text(encoding="utf-8")
    # o par concluído sem metricas.json legível: uma linha no rodada.log e nenhum indicador (nada levanta)
    (par.nomeada.diretorio / "backtest" / "metricas.json").unlink()
    (anonima.diretorio / "contaminacao.json").unlink()
    assert registrar_ao_concluir(anonima.diretorio, anonima.config, r.ambiente(area).runs) is None
    log = (anonima.diretorio / "rodada.log").read_text(encoding="utf-8").splitlines()
    assert "contaminação não medida" in log[-1] and "metricas.json" in log[-1]
    assert not (anonima.diretorio / "contaminacao.json").exists()


def test_anonimizada_recusada_depois_da_nomeada_concluida_nao_perde_a_nomeada(
    area: dict[str, Path], claude_falso: ClaudeFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Outro processo pega a anonimizada agendada enquanto a nomeada roda (RF-22 permite retomá-la à parte): a
    retomada dela no fim do par sai `RodadaEmUso`, mas o desfecho da nomeada concluída volta, a anonimizada fica
    agendada com o motivo no `rodada.log` e a `retomar` dela, depois, conclui o par."""
    monkeypatch.setattr(o, "datas_de_decisao", lambda pregoes, tipo: tuple(pregoes[3::10]))
    datas = tuple(P[3::10])
    anon = _anonimizador()
    claude_falso.passos(*_roteiro(anon, datas))
    amb = r.ambiente(area)
    dir_anonima = amb.runs / "v001-treino-completa-anon-1"
    outro_processo = ExitStack()
    travada: list[bool] = []

    def ao_decidir(aviso: o.AvisoDecisao) -> None:
        del aviso
        if not travada:  # na 1ª Decisão da nomeada a anonimizada já existe, agendada
            outro_processo.enter_context(m.trava_da_rodada(dir_anonima))
            travada.append(True)

    with outro_processo:
        par = rodar_par(PEDIDO, amb, ao_decidir=ao_decidir)
    assert par.nomeada.estado.status == "concluida", par.nomeada.estado.motivo
    assert par.nomeada.gravada is not None and (par.nomeada.diretorio / "backtest").is_dir()
    assert par.anonimizada.diretorio == dir_anonima
    assert (par.anonimizada.estado.status, par.anonimizada.estado.causa) == ("pausada", "agendada")
    assert par.recusa is not None and par.recusa.startswith("RodadaEmUso")
    log = (dir_anonima / "rodada.log").read_text(encoding="utf-8").splitlines()
    assert "não retomada depois da nomeada v001-treino-completa-1 concluída" in log[-1] and "RodadaEmUso" in log[-1]
    assert not any(c["prompt"].startswith(P0) for c in claude_falso.chamadas())
    anonima = o.retomar(dir_anonima.name, amb)
    assert anonima.estado.status == "concluida", anonima.estado.motivo
    assert anonima.contaminacao is not None and anonima.contaminacao.datas_de_decisao == len(datas)


def test_rodada_anonimizada_avulsa_e_par_recusado(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    anon = _anonimizador()
    claude_falso.passos(*_roteiro(anon, P[3::10])[len(P[3::10]) :])  # só os passos da anonimizada
    pedido = o.PedidoRodada(versao="v001", split="treino", tipo="amostrada", anonimizado=True, semente=SEMENTE)
    desfecho = o.rodar(pedido, r.ambiente(area))
    assert desfecho.diretorio.name == "v001-treino-amostrada-anon-1"
    assert desfecho.estado.status == "concluida", desfecho.estado.motivo
    assert desfecho.config.semente == SEMENTE and desfecho.contaminacao is None
    with pytest.raises(m.RodadaRecusada, match="completa nomeada"):
        rodar_par(o.PedidoRodada(versao="v001", split="treino", tipo="amostrada"), r.ambiente(area))
    with pytest.raises(m.RodadaRecusada, match="completa nomeada"):
        rodar_par(pedido, r.ambiente(area))
    with pytest.raises(ParIncompativel):
        medir(desfecho.diretorio, desfecho.diretorio)
    # um par que sumiu (ou nunca chegou a ser criado) não derruba a Rodada concluída: só uma linha no rodada.log
    orfa = desfecho.config.model_copy(update={"par": "v001-treino-amostrada-9"})
    assert registrar_ao_concluir(desfecho.diretorio, orfa, r.ambiente(area).runs) is None
    assert "contaminação não medida" in (desfecho.diretorio / "rodada.log").read_text(encoding="utf-8")
    assert not (desfecho.diretorio / "contaminacao.json").exists()


def test_semente_sorteada_e_gravada_e_retomada_com_ela(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    claude_falso.passos(dict(r.LIMITE, quando={"prompt_contem": P0}))
    pedido = o.PedidoRodada(versao="v001", split="treino", tipo="amostrada", anonimizado=True)
    pausada = o.rodar(pedido, r.ambiente(area))
    assert pausada.estado.status == "pausada"
    semente = pausada.config.semente
    assert semente is not None and re.fullmatch(r"\d+", str(semente))
    anon = Anonimizador(semente, _anonimizador().tickers)
    claude_falso.passos(*_roteiro(anon, P[3::10])[len(P[3::10]) :])
    retomada = o.retomar(pausada.diretorio.name, r.ambiente(area))
    assert retomada.estado.status == "concluida", retomada.estado.motivo  # os códigos da semente gravada


PEDIDO_ANON = o.PedidoRodada(versao="v001", split="treino", tipo="amostrada", anonimizado=True, semente=SEMENTE)
VAULT_LIMPO = Path(__file__).resolve().parents[2] / "fixtures" / "vault" / "limpo"
DELTA_COM_TICKER = (
    (VAULT_LIMPO / "derivativos" / "delta.md")
    .read_text(encoding="utf-8")
    .replace("delta ~ N(d1)", "delta ~ N(d1)  # na venda coberta de PETR4")
)
"""O conceito `delta` com um ticker num bloco de código: a integridade do Vault não confere código (só a prosa), mas a
cópia do Vault que o analista lê traz o bloco."""


def _vazamentos(desfecho: o.DesfechoRodada) -> list[dict[str, Any]]:
    reg = desfecho.diretorio / "decisoes" / r.DATAS[0].isoformat()
    ocorrencias: list[dict[str, Any]] = json.loads((reg / "vazamento.json").read_text(encoding="utf-8"))
    return ocorrencias


def _invalida_na_primeira_data(desfecho: o.DesfechoRodada, claude_falso: ClaudeFalso) -> None:
    assert (desfecho.estado.status, desfecho.estado.causa) == ("invalida", "vazamento"), desfecho.estado.motivo
    assert desfecho.estado.decisao_em == r.DATAS[0] and claude_falso.chamadas() == []
    assert not (desfecho.diretorio / "ws" / r.DATAS[0].isoformat()).exists()
    assert not (desfecho.diretorio / "backtest").exists()


def test_nota_do_vault_com_ticker_invalida_a_rodada_anonimizada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, claude_falso: ClaudeFalso
) -> None:
    """Uma nota (não Caso) que cita um ticker real entra na cópia sem Casos: o scanner do anonimizado na cópia do
    Vault do workspace acusa `ticker_real` em `vault/...` e a Rodada fica inválida antes de chamar o analista."""
    area = r.preparar(tmp_path, monkeypatch, {"derivativos/delta.md": DELTA_COM_TICKER})
    desfecho = o.rodar(PEDIDO_ANON, r.ambiente(area))
    _invalida_na_primeira_data(desfecho, claude_falso)
    no_vault = [oc for oc in _vazamentos(desfecho) if oc["arquivo"].startswith("vault/")]
    assert {(oc["arquivo"], oc["regra"], oc["trecho"]) for oc in no_vault} == {
        ("vault/derivativos/delta.md", "ticker_real", "PETR4")
    }


def test_denominacao_real_no_snapshot_invalida_a_rodada_anonimizada(
    area: dict[str, Path], claude_falso: ClaudeFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Uma denominação real que escape para o Snapshot anonimizado (aqui, forçada no lugar do nome anonimizado) é
    `nome_real` no scanner e invalida a Rodada."""
    split = split_da_rodada("treino", incluir_teste=False)
    with BaseEm(split.fim, cfg=carregar_config()) as base:
        (denominacao,) = base.sql("SELECT denominacao FROM empresas WHERE ticker = 'PETR4'")["denominacao"].to_list()
    monkeypatch.setattr(an, "DENOMINACAO_ANONIMA", denominacao)
    desfecho = o.rodar(PEDIDO_ANON, r.ambiente(area))
    _invalida_na_primeira_data(desfecho, claude_falso)
    nomes = [oc for oc in _vazamentos(desfecho) if oc["regra"] == "nome_real"]
    assert nomes and all(oc["arquivo"].startswith("ativos/") for oc in nomes)
    assert {oc["trecho"].casefold() for oc in nomes} == {denominacao.casefold()}
