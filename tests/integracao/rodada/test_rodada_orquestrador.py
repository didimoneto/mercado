"""Rodada amostrada de ponta a ponta na base sintética com o Claude falso (`mercado.rodada.orquestrador`): Decisões,
Ordens, motor e artefatos; persistência por pregão; retomada depois do processo morto (= execução contínua); pausa
por limite de uso e retomada; trava e paralelismo; vazamento e violação da guarda → Rodada inválida; Vault alterado no
meio → pausada; retomada divergente (Conta, configuração) → recusada, inclusive numa segunda retomada; recusas."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
import yaml
from fixtures import base_sintetica as s
from fixtures import mercado_brinquedo as b
from fixtures import rodada_analista as r
from fixtures.prompt_analista import prompt_secionado
from fixtures.rodada_analista import DATAS, LIMITE, PEDIDO, TESE, P

from mercado.analista.chamar import ler_registro
from mercado.analista.versao import VaultComProblemas, VaultDivergente, congelar_versao, nova_versao
from mercado.backtest.avanco import ler_conta_e_ordens
from mercado.backtest.ordens import ler_ordens_de_texto
from mercado.backtest.persistencia import Codigo, hashes_dos_artefatos
from mercado.backtest.splits import SplitTravado
from mercado.pit.base_em import BaseNaoApta
from mercado.problemas import Problema, Severidade
from mercado.rodada import modelos as m
from mercado.rodada import orquestrador as o
from mercado.rodada.compactar import extrair
from mercado.rodada.datas import hash_das_datas

if TYPE_CHECKING:
    from conftest import ClaudeFalso


@pytest.fixture
def area(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    return r.preparar(tmp_path, monkeypatch)


_amb = r.ambiente
_decisao, _nova, _passo, _roteiro = r.decisao, r.nova, r.passo, r.roteiro


def _comparaveis(diretorio: Path) -> dict[str, Any]:
    """O que tem de ser idêntico entre execuções da mesma Rodada (sem durações): artefatos do motor (inclusive a visão
    do revisor com os agregados das Decisões, que não trazem uso, durações nem pausas), Conta, Decisões e Snapshots
    compactados."""
    backtest = hashes_dos_artefatos(diretorio / "backtest")
    decisoes: dict[str, Any] = {}
    for d in DATAS:
        reg = diretorio / "decisoes" / d.isoformat()
        resultado = json.loads((reg / "resultado.json").read_text(encoding="utf-8"))
        decisoes[d.isoformat()] = {
            "status": resultado["status"],
            "ordens": (reg / "ordens.jsonl").read_text(encoding="utf-8") if (reg / "ordens.jsonl").exists() else None,
            "decisao": (reg / "decisao.json").read_text(encoding="utf-8") if (reg / "decisao.json").exists() else None,
            "snapshot": (reg / "snapshot.tar.zst").read_bytes(),
        }
    conta = {n: (diretorio / "conta" / n).read_text(encoding="utf-8") for n in ("estado.json", "ordens.jsonl")}
    return {"backtest": backtest, "decisoes": decisoes, "conta": conta}


def test_rodada_amostrada_de_ponta_a_ponta(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    claude_falso.passos(*_roteiro())
    vistos: list[o.AvisoDecisao] = []
    desfecho = o.rodar(PEDIDO, _amb(area), ao_decidir=vistos.append)
    pasta = desfecho.diretorio
    assert pasta == area["raiz"] / "runs" / "v001-treino-amostrada-1"
    estado = desfecho.estado
    assert estado.status == "concluida", estado.motivo
    assert (estado.decisoes.total, estado.decisoes.feitas, estado.decisoes.valida) == (6, 6, 5)
    assert estado.decisoes.sem_novas_posicoes == 1 and estado.decisoes.pausas == 0
    assert estado.ultimo_pregao == P[-1] and estado.pregoes_processados == 60
    assert estado.uso.tentativas == 7 and estado.backtest == "backtest"
    assert [v.d for v in vistos] == list(DATAS) and [v.status for v in vistos][2] == "sem_novas_posicoes"
    assert vistos[-1].estado.decisoes.feitas == 6
    # uma chamada por tentativa, com o rótulo da Data, na ordem das Datas
    chamadas = claude_falso.chamadas()
    assert len(chamadas) == 7
    assert [c["prompt"].split(".")[0] for c in chamadas][:2] == [
        f"Data de decisão: {DATAS[0]}",
        f"Data de decisão: {DATAS[1]}",
    ]
    # rodada.yaml: Versão congelada, Split, datas (hash), base
    config = yaml.safe_load((pasta / "rodada.yaml").read_text(encoding="utf-8"))
    assert config["versao"] == "v001" and config["versao_tag"] == "analista-v001" and len(config["vault_commit"]) == 40
    assert config["datas_de_decisao"]["sha256"] == hash_das_datas(DATAS)
    assert config["datas_de_decisao"]["quantidade"] == 6 and config["carga_id"] == b.CARGA_ID
    assert (config["inicio"], config["fim"], config["pregoes"]) == (P[0].isoformat(), P[-1].isoformat(), 60)
    # Decisões: registro completo, Snapshot compactado, scanner limpo; ws apagado
    for d in DATAS:
        reg = pasta / "decisoes" / d.isoformat()
        assert (reg / "resultado.json").is_file() and (reg / "decisao.md").is_file() and (reg / "uso.json").is_file()
        assert json.loads((reg / "vazamento.json").read_text(encoding="utf-8")) == []
        snapshot = extrair(reg / "snapshot.tar.zst", area["raiz"] / "extraido" / d.isoformat())
        assert (snapshot / "resumo.md").is_file() and (snapshot / "carteira.md").is_file()
    assert not (pasta / "ws").exists() or not any((pasta / "ws").iterdir())
    carteira_d2 = extrair(pasta / "decisoes" / DATAS[1].isoformat() / "snapshot.tar.zst", area["raiz"] / "x2")
    assert TESE in (carteira_d2 / "carteira.md").read_text(encoding="utf-8")  # a Conta em D chega ao Snapshot
    # Ordens: a abertura de D0 no motor; artefatos do motor no backtest/
    [abrir] = ler_ordens_de_texto((pasta / "backtest" / "ordens.jsonl").read_text(encoding="utf-8")).ordens
    assert (abrir.acao, abrir.ativo, abrir.data_decisao, abrir.id_tese) == ("abrir", "PETR4", DATAS[0], TESE)
    for artefato in ("metricas.json", "trades.parquet", "dashboard.html", "config.json", "patrimonio.parquet"):
        assert (pasta / "backtest" / artefato).is_file()
    assert (pasta / "backtest" / "revisor" / "metricas.json").is_file()
    # a Conta gravada é a do último fechamento, no formato da Conta do Paper trading (com a posição aberta)
    conta, ordens = ler_conta_e_ordens(pasta / "conta")
    assert conta.motor.ultimo_fechamento == P[-1] and "PETR4" in conta.motor.conta.posicoes
    assert [x.id_tese for x in ordens.ordens] == [TESE]
    log = (pasta / "rodada.log").read_text(encoding="utf-8")
    assert "concluída" in log and f"{DATAS[2]}: sem_novas_posicoes" in log
    status = m.ler_estado(pasta)
    assert status == estado and status.tempo_medio_s is not None and status.estimado_s == 0
    assert m.listar_rodadas(area["raiz"] / "runs") == [pasta]


def test_duas_versoes_decidem_nas_mesmas_datas(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    prompt = area["raiz"] / "prompt2.md"
    prompt.write_text(prompt_secionado("Outro prompt."), encoding="utf-8")
    nova_versao(area["repo"] / "versoes", prompt=prompt, de="v001")
    congelar_versao("v002", area["repo"] / "versoes", vault=area["repo"] / "knowledge")
    claude_falso.passos(*[_passo(d, json=_decisao()) for d in DATAS * 2])
    a = o.rodar(PEDIDO, _amb(area))
    c = o.rodar(o.PedidoRodada(versao="v002", split="treino", tipo="amostrada"), _amb(area))
    assert a.estado.status == c.estado.status == "concluida"
    assert a.config.datas_de_decisao == c.config.datas_de_decisao and a.config.versao != c.config.versao
    datas_a = sorted(p.name for p in (a.diretorio / "decisoes").iterdir())
    assert datas_a == sorted(p.name for p in (c.diretorio / "decisoes").iterdir()) == [d.isoformat() for d in DATAS]


def test_pausa_por_limite_de_uso_e_retomada_igual_a_continua(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    claude_falso.passos(*_roteiro())
    continua = o.rodar(PEDIDO, _amb(area, "runs_continua"))
    assert continua.estado.status == "concluida"

    limite = _passo(DATAS[3], **LIMITE)
    claude_falso.passos(*_roteiro(limite))
    pausada = o.rodar(PEDIDO, _amb(area))
    assert pausada.estado.status == "pausada" and "limite de uso" in (pausada.estado.motivo or "")
    assert pausada.estado.causa == "limite_de_uso"
    assert pausada.estado.decisoes.feitas == 3 and pausada.estado.decisoes.pausas == 1
    assert pausada.estado.ultimo_pregao == DATAS[3]
    assert not (pausada.diretorio / "backtest").exists()
    reg = pausada.diretorio / "decisoes" / DATAS[3].isoformat()
    assert json.loads((reg / "resultado.json").read_text(encoding="utf-8"))["status"] == "pausa"
    assert not (pausada.diretorio / "decisoes" / DATAS[4].isoformat()).exists()
    antes = len(claude_falso.chamadas())

    retomada = o.retomar(pausada.diretorio.name, _amb(area))
    assert retomada.estado.status == "concluida", retomada.estado.motivo
    assert retomada.estado.causa is None
    novas = claude_falso.chamadas()[antes:]
    assert [c["prompt"].split(".")[0] for c in novas] == [f"Data de decisão: {d}" for d in DATAS[3:]]  # sem refazer
    assert (reg / "pausa-1" / "resultado.json").is_file()  # o registro pausado fica para auditoria
    assert retomada.estado.decisoes.pausas == 1 and retomada.estado.decisoes.feitas == 6
    assert retomada.estado.uso.tentativas == continua.estado.uso.tentativas + 1
    assert _comparaveis(retomada.diretorio) == _comparaveis(continua.diretorio)
    # retomar uma Rodada concluída não faz nada
    assert o.retomar(pausada.diretorio.name, _amb(area)).estado == retomada.estado


_SCRIPT_RODAR = """
import sys
from pathlib import Path
from mercado.rodada import orquestrador as o
from mercado.rodada.ambiente import Ambiente
raiz, repo = Path(sys.argv[1]), Path(sys.argv[2])
amb = Ambiente(runs=raiz / "runs", versoes=repo / "versoes", vault=repo / "knowledge", copias=raiz / "copias",
             runs_backtest=raiz / "runs_backtest", repo=repo)
o.rodar(o.PedidoRodada(versao="v001", split="treino", tipo="amostrada"), amb)
"""


def test_processo_morto_no_meio_retoma_igual_a_continua(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    claude_falso.passos(*_roteiro())
    continua = o.rodar(PEDIDO, _amb(area, "runs_continua"))
    assert continua.estado.status == "concluida"

    claude_falso.passos(*_roteiro(_passo(DATAS[4], matar_pai=True)))  # morre no meio da 5ª Decisão
    processo = subprocess.run(
        [sys.executable, "-c", _SCRIPT_RODAR, str(area["raiz"]), str(area["repo"])],
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert processo.returncode == -9, processo.stderr
    pasta = area["raiz"] / "runs" / "v001-treino-amostrada-1"
    estado = m.ler_estado(pasta)
    assert estado.status == "rodando" and estado.decisoes.feitas == 4
    # o estado.json é regravado a cada pregão e ao começar cada Decisão (fase `decisao`)
    assert estado.ultimo_pregao == DATAS[4] and (estado.fase, estado.decisao_em) == ("decisao", DATAS[4])
    reg = pasta / "decisoes" / DATAS[4].isoformat()
    assert not (reg / "resultado.json").exists()  # a Decisão em andamento é a única perdida
    conta, _ = ler_conta_e_ordens(pasta / "conta")
    assert conta.motor.ultimo_fechamento == DATAS[4]
    assert not m.em_execucao(pasta)
    antes = len(claude_falso.chamadas())

    retomada = o.retomar(pasta.name, _amb(area))
    assert retomada.estado.status == "concluida", retomada.estado.motivo
    novas = claude_falso.chamadas()[antes:]
    assert [c["prompt"].split(".")[0] for c in novas] == [f"Data de decisão: {d}" for d in DATAS[4:]]
    assert (reg / "interrompida-1").is_dir()
    assert _comparaveis(retomada.diretorio) == _comparaveis(continua.diretorio)


def test_trava_impede_duas_execucoes_e_rodadas_diferentes_rodam_em_paralelo(
    area: dict[str, Path], claude_falso: ClaudeFalso
) -> None:
    limite = _passo(DATAS[0], **LIMITE)
    claude_falso.passos(limite)
    pausada = o.rodar(PEDIDO, _amb(area))
    assert pausada.estado.status == "pausada"
    with m.trava_da_rodada(pausada.diretorio):
        assert m.em_execucao(pausada.diretorio)
        with pytest.raises(m.RodadaEmUso):
            o.retomar(pausada.diretorio.name, _amb(area))
        # outra Rodada (outro id) roda enquanto a primeira está travada
        claude_falso.passos(*[_passo(d, json=_decisao()) for d in DATAS])
        resultado: dict[str, o.DesfechoRodada] = {}
        outra = threading.Thread(target=lambda: resultado.setdefault("r", o.rodar(PEDIDO, _amb(area))))
        outra.start()
        outra.join(timeout=600)
        assert resultado["r"].estado.status == "concluida"
        assert resultado["r"].diretorio.name == "v001-treino-amostrada-2"
    assert not m.em_execucao(pausada.diretorio)


def test_vazamento_no_snapshot_invalida_a_rodada(
    area: dict[str, Path], claude_falso: ClaudeFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Canário forçado: o gerador do Snapshot "escapa" uma data posterior a D em `resumo.md` na 2ª Data; o scanner
    acha, a Rodada fica inválida, o analista não é chamado e `retomar` recusa."""
    from mercado.snapshot import modo

    original = modo.gerar_snapshot

    def gerar_com_canario(d: date, base: Any, conta: Any, schema: Any, destino: Path) -> Any:
        manifesto = original(d, base, conta, schema, destino)
        if d == DATAS[1]:
            with (destino / "resumo.md").open("a", encoding="utf-8") as arquivo:
                arquivo.write(f"\nPróximo resultado em {s.CANARIO_DATA.isoformat()}.\n")
        return manifesto

    monkeypatch.setattr(modo, "gerar_snapshot", gerar_com_canario)
    claude_falso.passos(*_roteiro())
    desfecho = o.rodar(PEDIDO, _amb(area))
    assert desfecho.estado.status == "invalida" and "vazamento no Snapshot" in (desfecho.estado.motivo or "")
    assert desfecho.estado.causa == "vazamento"
    assert len(claude_falso.chamadas()) == 1  # só a 1ª Data chamou o analista
    reg = desfecho.diretorio / "decisoes" / DATAS[1].isoformat()
    ocorrencias = json.loads((reg / "vazamento.json").read_text(encoding="utf-8"))
    assert ocorrencias and any(s.CANARIO_DATA.isoformat() in json.dumps(oc) for oc in ocorrencias)
    assert (reg / "snapshot.tar.zst").is_file() and not (reg / "resultado.json").exists()
    assert not (desfecho.diretorio / "backtest").exists()
    with pytest.raises(m.RodadaRecusada, match="inválida"):
        o.retomar(desfecho.diretorio.name, _amb(area))


def test_vazamento_na_copia_do_vault_invalida_a_rodada(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    from mercado.vault import materializar as m

    def vazar(*_: Any, **__: Any) -> Path:
        raise m.VazamentoNaCopia([("00-mapa.md", "nota-futura")])

    claude_falso.passos(*_roteiro())
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(o, "materializar", vazar)
        desfecho = o.rodar(PEDIDO, _amb(area))
    assert desfecho.estado.status == "invalida" and "cópia do Vault" in (desfecho.estado.motivo or "")
    assert desfecho.estado.causa == "vazamento"
    assert claude_falso.chamadas() == []
    vazamento = desfecho.diretorio / "decisoes" / DATAS[0].isoformat() / "vazamento.json"
    assert "nota-futura" in vazamento.read_text(encoding="utf-8")


def test_recusas_antes_de_criar_a_rodada(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    runs = area["raiz"] / "runs"
    with pytest.raises(SplitTravado):
        o.rodar(o.PedidoRodada(versao="v001", split="teste", tipo="amostrada"), _amb(area))
    with pytest.raises(m.RodadaRecusada, match="semente só vale no modo anonimizado"):
        o.rodar(o.PedidoRodada(versao="v001", split="treino", tipo="amostrada", semente=7), _amb(area))
    prompt = area["raiz"] / "p3.md"
    prompt.write_text("rascunho\n", encoding="utf-8")
    nova_versao(area["repo"] / "versoes", prompt=prompt, de="v001")
    with pytest.raises(m.RodadaRecusada, match="rascunho"):
        o.rodar(o.PedidoRodada(versao="v002", split="treino", tipo="amostrada"), _amb(area))
    # Vault alterado desde o vault_commit da Versão → recusada; Vault com problema crítico → recusada
    nota = area["repo"] / "knowledge" / "nota-nova.md"
    nota.write_text("nota nova\n", encoding="utf-8")
    with pytest.raises(VaultDivergente):
        o.rodar(PEDIDO, _amb(area))
    nota.unlink()
    critico = Problema(Severidade.CRITICO, "teste", "x.md", "problema crítico de teste")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(o, "checar_vault", lambda _vault: [critico])
        with pytest.raises(VaultComProblemas):
            o.rodar(PEDIDO, _amb(area))
    # base não apta → recusada
    s.gravar(area["dados"], apta=False)
    with pytest.raises(BaseNaoApta):
        o.rodar(PEDIDO, _amb(area))
    assert not runs.exists() or m.listar_rodadas(runs) == []
    assert claude_falso.chamadas() == []


def test_retomada_recusa_conta_alterada_por_fora_e_a_segunda_retomada_tambem(
    area: dict[str, Path], claude_falso: ClaudeFalso
) -> None:
    """A Conta gravada é do fechamento da Data pausada (X); a retomada não regrava `conta/` antes de chegar a X, então
    a divergência não se apaga: a 1ª retomada recusa e deixa a Rodada inválida, e a 2ª também recusa (antes, a 1ª
    deixava em `conta/` a Conta refeita de X−1 e a 2ª passava)."""
    limite = _passo(DATAS[2], **LIMITE)
    claude_falso.passos(*_roteiro(limite))
    pausada = o.rodar(PEDIDO, _amb(area))
    assert pausada.estado.status == "pausada"
    assert (pausada.estado.fase, pausada.estado.decisao_em) == ("decisao", DATAS[2])
    estado_conta = pausada.diretorio / "conta" / "estado.json"
    texto = estado_conta.read_text(encoding="utf-8")
    assert '"capital_inicial": "100000"' in texto
    alterada = texto.replace('"capital_inicial": "100000"', '"capital_inicial": "100001"')
    estado_conta.write_text(alterada, encoding="utf-8")
    antes = len(claude_falso.chamadas())
    with pytest.raises(m.RodadaDivergente, match="difere da gravada"):
        o.retomar(pausada.diretorio.name, _amb(area))
    assert estado_conta.read_text(encoding="utf-8") == alterada  # conta/ intocada no caminho
    estado = m.ler_estado(pausada.diretorio)
    assert estado.status == "invalida" and "difere da gravada" in (estado.motivo or "")
    assert (estado.motivo or "").startswith("retomada divergente: ") and estado.causa == "divergencia"
    assert (estado.fase, estado.decisao_em) == ("motor", None)  # a divergência é do motor, não de uma Decisão
    with pytest.raises(m.RodadaRecusada, match="inválida"):
        o.retomar(pausada.diretorio.name, _amb(area))
    assert len(claude_falso.chamadas()) == antes  # o analista não foi chamado
    assert not (pausada.diretorio / "backtest").exists()


def test_retomada_recusa_decisao_a_refazer_antes_da_conta_gravada(
    area: dict[str, Path], claude_falso: ClaudeFalso
) -> None:
    """Uma Decisão concluída que some do disco (antes do último fechamento gravado) não é refeita com a Conta errada."""
    claude_falso.passos(*_roteiro(_passo(DATAS[2], **LIMITE)))
    pausada = o.rodar(PEDIDO, _amb(area))
    shutil.rmtree(pausada.diretorio / "decisoes" / DATAS[1].isoformat())
    with pytest.raises(m.RodadaDivergente, match="não está concluída"):
        o.retomar(pausada.diretorio.name, _amb(area))
    estado = m.ler_estado(pausada.diretorio)
    assert estado.status == "invalida" and estado.causa == "divergencia"
    assert (estado.fase, estado.decisao_em) == ("decisao", DATAS[1])  # saiu da Decisão a refazer


def test_retomada_recusa_ordens_da_conta_alteradas_por_fora(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    """Editar o `conta/ordens.jsonl` sem mudar o estado do motor (a tese de uma Ordem já executada) também é
    divergência: a retomada confere os dois arquivos da Conta, não só o `estado.json`."""
    claude_falso.passos(*_roteiro(_passo(DATAS[2], **LIMITE)))
    pausada = o.rodar(PEDIDO, _amb(area))
    assert pausada.estado.status == "pausada"
    ordens = pausada.diretorio / "conta" / "ordens.jsonl"
    linhas = ordens.read_text(encoding="utf-8").splitlines()
    assert linhas
    primeira = json.loads(linhas[0])
    primeira["tese"] = primeira["tese"] + " (editada)"
    ordens.write_text("\n".join([json.dumps(primeira, ensure_ascii=False), *linhas[1:]]) + "\n", encoding="utf-8")
    with pytest.raises(m.RodadaDivergente, match="difere da gravada"):
        o.retomar(pausada.diretorio.name, _amb(area))
    estado = m.ler_estado(pausada.diretorio)
    assert estado.status == "invalida" and estado.causa == "divergencia"
    with pytest.raises(m.RodadaRecusada, match="inválida"):
        o.retomar(pausada.diretorio.name, _amb(area))


def test_retomada_com_conta_corrompida_deixa_a_rodada_invalida(
    area: dict[str, Path], claude_falso: ClaudeFalso
) -> None:
    """Um `conta/estado.json` corrompido é tratado como um editado: `invalida` (antes ficava `pausada`, com o mesmo
    erro a cada `retomar`)."""
    claude_falso.passos(*_roteiro(_passo(DATAS[2], **LIMITE)))
    pausada = o.rodar(PEDIDO, _amb(area))
    (pausada.diretorio / "conta" / "estado.json").write_text("{não é json", encoding="utf-8")
    antes = len(claude_falso.chamadas())
    with pytest.raises(m.RodadaDivergente, match="não é uma Conta legível"):
        o.retomar(pausada.diretorio.name, _amb(area))
    estado = m.ler_estado(pausada.diretorio)
    assert estado.status == "invalida" and estado.causa == "divergencia"
    with pytest.raises(m.RodadaRecusada, match="inválida"):
        o.retomar(pausada.diretorio.name, _amb(area))
    assert len(claude_falso.chamadas()) == antes


def test_vault_alterado_no_meio_da_rodada_pausa(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    """Um commit em `knowledge/` depois da 1ª Decisão (fora de qualquer chamada: a guarda de escrita não vê) muda o
    Vault do `vault_commit`: a Rodada pausa antes da Decisão seguinte, sem chamar o analista com o Vault errado, e só
    retoma com o Vault de volta."""
    mapa = area["repo"] / "knowledge" / "00-mapa.md"
    original = mapa.read_text(encoding="utf-8")

    def commitar_no_vault(aviso: o.AvisoDecisao) -> None:
        if aviso.d == DATAS[0]:
            mapa.write_text(original + "\nLinha nova no meio da Rodada.\n", encoding="utf-8")
            r.commitar(area["repo"], "vault no meio da Rodada")

    claude_falso.passos(*_roteiro())
    desfecho = o.rodar(PEDIDO, _amb(area), ao_decidir=commitar_no_vault)
    assert desfecho.estado.status == "pausada" and "Vault mudou" in (desfecho.estado.motivo or "")
    assert desfecho.estado.causa == "vault_divergente"
    assert (desfecho.estado.fase, desfecho.estado.decisao_em) == ("decisao", DATAS[1])
    assert desfecho.estado.decisoes.feitas == 1 and len(claude_falso.chamadas()) == 1
    assert not (desfecho.diretorio / "decisoes" / DATAS[1].isoformat()).exists()
    assert not (desfecho.diretorio / "backtest").exists()
    with pytest.raises(VaultDivergente):
        o.retomar(desfecho.diretorio.name, _amb(area))
    mapa.write_text(original, encoding="utf-8")
    r.commitar(area["repo"], "vault de volta")
    retomada = o.retomar(desfecho.diretorio.name, _amb(area))
    assert retomada.estado.status == "concluida", retomada.estado.motivo
    esperadas = [d.isoformat() for d in (*DATAS[:3], DATAS[2], *DATAS[3:])]  # a 3ª Data tem nova tentativa
    assert r.datas_das_chamadas(claude_falso.chamadas()) == esperadas


def test_violacao_da_guarda_invalida_a_rodada(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    """O analista escreve no repositório fora do `ws/` na 2ª Data: a guarda acusa, a Decisão é descartada, a Rodada
    fica inválida e `retomar` recusa (também com o `estado.json` refeito à mão como `rodando`: a Decisão gravada
    como violação invalida de novo, sem chamar o analista)."""
    intruso = area["repo"] / "intruso.txt"
    claude_falso.passos(_passo(DATAS[1], escrever={str(intruso): "x"}, json=_decisao()), *_roteiro())
    desfecho = o.rodar(PEDIDO, _amb(area))
    assert desfecho.estado.status == "invalida" and "guarda de escrita" in (desfecho.estado.motivo or "")
    assert desfecho.estado.causa == "violacao"
    assert desfecho.estado.decisoes.violacoes == 1 and desfecho.estado.decisoes.feitas == 1
    assert (desfecho.estado.fase, desfecho.estado.decisao_em) == ("decisao", DATAS[1])
    reg = desfecho.diretorio / "decisoes" / DATAS[1].isoformat()
    assert json.loads((reg / "resultado.json").read_text(encoding="utf-8"))["status"] == "violacao"
    assert len(claude_falso.chamadas()) == 2 and not (desfecho.diretorio / "backtest").exists()
    with pytest.raises(m.RodadaRecusada, match="inválida"):
        o.retomar(desfecho.diretorio.name, _amb(area))
    intruso.unlink()
    m.gravar_estado(desfecho.diretorio, desfecho.estado.model_copy(update={"status": "rodando"}))
    reaberta = o.retomar(desfecho.diretorio.name, _amb(area))
    assert reaberta.estado.status == "invalida" and "violou a guarda" in (reaberta.estado.motivo or "")
    assert reaberta.estado.causa == "violacao"
    assert len(claude_falso.chamadas()) == 2


def test_retomada_recusa_base_trocada(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    claude_falso.passos(_passo(DATAS[0], **LIMITE))
    pausada = o.rodar(PEDIDO, _amb(area))
    config = pausada.diretorio / "rodada.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("carga_id: brinquedo", "carga_id: outra"), "utf-8")
    with pytest.raises(m.RodadaDivergente, match="a base mudou"):
        o.retomar(pausada.diretorio.name, _amb(area))
    assert m.ler_estado(pausada.diretorio).status == "pausada"  # nada mudou: a base de volta deixa retomar


def test_retomada_recusa_configuracao_diferente(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    """A configuração inteira é montada de novo e comparada com o `rodada.yaml` (menos o código)."""
    claude_falso.passos(_passo(DATAS[0], **LIMITE))
    pausada = o.rodar(PEDIDO, _amb(area))
    config = pausada.diretorio / "rodada.yaml"
    texto = config.read_text(encoding="utf-8")
    config.write_text(texto.replace("esforco: low", "esforco: high"), "utf-8")
    with pytest.raises(m.RodadaDivergente, match="esforco"):
        o.retomar(pausada.diretorio.name, _amb(area))
    assert m.ler_estado(pausada.diretorio).status == "pausada"  # recusada antes de executar: nada mudou


def test_retomada_com_outro_codigo_grava_o_codigo_de_cada_decisao(
    area: dict[str, Path], claude_falso: ClaudeFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rodada com código misto: pausa depois de duas Decisões e retoma com outro código (aceito, com registro no
    `rodada.log`). As Decisões da 1ª execução ficam com o código da criação; as da retomada, com o código dela. O
    `codigo` do `rodada.yaml` e o de cada `resultado.json` são o mesmo tipo (comparáveis direto)."""
    claude_falso.passos(*_roteiro(_passo(DATAS[2], **LIMITE)))
    pausada = o.rodar(PEDIDO, _amb(area))
    assert (pausada.estado.status, pausada.estado.decisao_em) == ("pausada", DATAS[2])
    da_criacao = m.ler_config(pausada.diretorio).codigo
    outro = Codigo(commit="f" * 40, diff_sha256=None)
    assert outro != da_criacao
    monkeypatch.setattr(Codigo, "atual", classmethod(lambda cls: outro))
    retomada = o.retomar(pausada.diretorio.name, _amb(area))
    assert retomada.estado.status == "concluida", retomada.estado.motivo
    assert "código diferente do da criação" in (pausada.diretorio / "rodada.log").read_text(encoding="utf-8")
    assert m.ler_config(pausada.diretorio).codigo == da_criacao  # o rodada.yaml não muda
    codigos: dict[date, Codigo | None] = {}
    for d in DATAS:
        lido = ler_registro(pausada.diretorio / "decisoes" / d.isoformat())
        assert lido is not None
        codigos[d] = lido.resumo.codigo
    assert [codigos[d] for d in DATAS[:2]] == [da_criacao] * 2
    assert [codigos[d] for d in DATAS[2:]] == [outro] * len(DATAS[2:])


@pytest.mark.parametrize("arquivo", ["resultado.json", "uso.json"])
def test_retomada_com_registro_de_decisao_corrompido_deixa_a_rodada_invalida(
    area: dict[str, Path], claude_falso: ClaudeFalso, arquivo: str
) -> None:
    """Um registro de Decisão já tomada fora do formato (arquivo truncado) é divergência, como uma Conta corrompida:
    `invalida` com `causa: divergencia`, e a 2ª retomada recusa (antes, `RegistroInvalido` com o `estado.json`
    intocado, repetido a cada `retomar`)."""
    claude_falso.passos(*_roteiro(_passo(DATAS[2], **LIMITE)))
    pausada = o.rodar(PEDIDO, _amb(area))
    assert pausada.estado.status == "pausada"
    alvo = pausada.diretorio / "decisoes" / DATAS[1].isoformat() / arquivo
    alvo.write_text(alvo.read_text(encoding="utf-8")[:20], encoding="utf-8")
    antes = len(claude_falso.chamadas())
    with pytest.raises(m.RodadaDivergente, match="retomada divergente: .*fora do formato"):
        o.retomar(pausada.diretorio.name, _amb(area))
    estado = m.ler_estado(pausada.diretorio)
    assert estado.status == "invalida" and estado.causa == "divergencia"
    assert (estado.motivo or "").startswith("retomada divergente: ")
    assert (estado.fase, estado.decisao_em) == ("decisao", DATAS[2])  # onde a Rodada tinha parado
    with pytest.raises(m.RodadaRecusada, match="inválida"):
        o.retomar(pausada.diretorio.name, _amb(area))
    assert len(claude_falso.chamadas()) == antes  # o analista não foi chamado
    assert not (pausada.diretorio / "backtest").exists()
