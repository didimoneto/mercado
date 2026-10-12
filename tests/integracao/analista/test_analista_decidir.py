"""`mercado analista decidir` de ponta a ponta na base sintética com o Claude falso: Snapshot + Vault em D no
workspace, chamada, validação contra a visão do motor em D, Ordens e registro; Conta persistida com posição (revisão
obrigatória); Decisão inválida 2× → sem novas posições; vazamento → analista não chamado; usos inválidos."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from fakes.repo_git import iniciar_repo
from fixtures import base_sintetica as s
from fixtures import mercado_brinquedo as b
from typer.testing import CliRunner

import mercado.cli_analista as cli_analista
from mercado.analista.versao import nova_versao
from mercado.analista.workspace import CONTEUDO
from mercado.backtest.avanco import avancar_conta, criar_conta
from mercado.backtest.config import ARQUIVO_CFG_BACKTEST, cfg_backtest_padrao
from mercado.backtest.ordens import ler_ordens_de_texto
from mercado.cli import app
from mercado.config import carregar_config

if TYPE_CHECKING:
    from conftest import ClaudeFalso

runner = CliRunner()
D = date(2012, 3, 1)
VAULT_TEMPORAL = Path(__file__).resolve().parents[2] / "fixtures" / "vault_temporal"


@pytest.fixture
def area(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))
    repo = tmp_path / "repo"
    (repo / "knowledge").mkdir(parents=True)
    iniciar_repo(repo)
    monkeypatch.setattr(cli_analista, "RAIZ_PROJETO", repo)  # a guarda confere este repositório, não o do projeto
    prompt = tmp_path / "prompt.md"
    prompt.write_text("Você é o analista de teste.\n", encoding="utf-8")
    nova_versao(tmp_path / "versoes", prompt=prompt, modelo="sonnet", esforco="low")
    return {"dados": tmp_path / "dados", "versoes": tmp_path / "versoes", "raiz": tmp_path, "repo": repo}


def _decidir(area: dict[str, Path], em: date, destino: str = "dec", *extra: str) -> Any:
    return runner.invoke(
        app,
        [
            "analista", "decidir", "--versao", "v001", "--em", em.isoformat(), "--versoes", str(area["versoes"]),
            "--vault", str(VAULT_TEMPORAL), "--copias-vault", str(area["raiz"] / "copias"),
            "--destino", str(area["raiz"] / destino), *extra,
        ],
    )  # fmt: skip


def _decisao(revisao: list[dict[str, Any]] | None = None, novas: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "versao": 1,
        "cenario": "Cenário de teste.",
        "revisao": revisao or [],
        "novas": novas if novas is not None else [],
        "notas_vault": [],
    }


def _nova(ativo: str = "PETR4", stop: float = 5.0, alvo: float = 100.0) -> dict[str, Any]:
    return {
        "instrumento": "acao", "ativo": ativo, "series": [], "stop": stop, "alvo": alvo,
        "referencia_gatilho": "objeto", "conviccao": 3, "prazo_pregoes": 20, "tese": "tese de teste",
        "invalidacao": "fechar abaixo do stop",
    }  # fmt: skip


def test_decisao_valida_de_ponta_a_ponta(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    s.gravar(area["dados"])
    claude_falso.passos(
        {
            "json": _decisao(novas=[_nova()]),
            "ferramentas": [{"name": "Read", "input": {"file_path": "snapshot/resumo.md"}}],
        }
    )
    r = _decidir(area, D)
    assert r.exit_code == 0, r.output
    pasta = area["raiz"] / "dec"
    assert f"{pasta}: valida" in r.stdout and "1 Ordens" in r.stdout
    assert "rascunho" in r.output  # aviso: Versão não congelada
    ws = pasta / "ws"
    assert {p.name for p in ws.iterdir()} == CONTEUDO
    assert (ws / "snapshot" / "resumo.md").is_file() and (ws / "snapshot" / "manifesto.json").is_file()
    [chamada] = claude_falso.chamadas()
    assert chamada["cwd"] == str(ws.resolve())
    assert chamada["prompt"].startswith("Data de decisão: 2012-03-01.")
    assert json.loads((pasta / "vazamento.json").read_text(encoding="utf-8")) == []
    contexto = json.loads((pasta / "contexto.json").read_text(encoding="utf-8"))
    assert contexto["versao"] == "v001" and contexto["versao_congelada"] is False and contexto["conta"] is None
    resultado = json.loads((pasta / "resultado.json").read_text(encoding="utf-8"))
    assert resultado["status"] == "valida" and resultado["ordens"] == 1
    [ordem] = ler_ordens_de_texto((pasta / "ordens.jsonl").read_text(encoding="utf-8")).ordens
    assert (ordem.acao, ordem.ativo, ordem.data_decisao) == ("abrir", "PETR4", D)
    assert ordem.id_tese == "2012-03-01-1-PETR4"


def test_invalida_duas_vezes_e_sem_novas_posicoes(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    s.gravar(area["dados"])
    fora = _decisao(novas=[_nova(ativo="XPTO3")])  # fora do Universo
    claude_falso.passos({"json": fora}, {"json": _decisao(novas=[_nova(stop=500.0, alvo=900.0)])})
    r = _decidir(area, D)
    assert r.exit_code == 1, r.output
    assert "sem_novas_posicoes" in r.stdout and "0 Ordens" in r.stdout
    pasta = area["raiz"] / "dec"
    assert "XPTO3" in claude_falso.chamadas()[1]["prompt"]  # a nova tentativa leva o erro
    assert not (pasta / "ordens.jsonl").exists()
    assert "sem novas posições" in (pasta / "decisao.md").read_text(encoding="utf-8")


def test_conta_persistida_exige_revisao_da_posicao(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    s.gravar(area["dados"])
    conta = area["raiz"] / "conta"
    cfg_dados = carregar_config()
    p = b.PREGOES
    criar_conta(conta, cfg_backtest_padrao(), p[0])
    avancar_conta(conta, None, cfg_dados=cfg_dados, calendario=b.CALENDARIO)
    ordem = b.ordem("PETR4", p[0], stop=Decimal("19.00"), alvo=Decimal("23.00"), id_tese="t-petr-dec", tese="alta")
    avancar_conta(conta, [ordem], cfg_dados=cfg_dados, calendario=b.CALENDARIO)
    avancar_conta(conta, None, cfg_dados=cfg_dados, calendario=b.CALENDARIO)  # executa em p[1]
    manter = {"id_posicao": "t-petr-dec", "acao": "manter", "justificativa": "tese de pé"}
    claude_falso.passos({"json": _decisao()}, {"json": _decisao(revisao=[manter])})
    r = _decidir(area, p[1], "dec", "--conta", str(conta))
    assert r.exit_code == 0, r.output
    pasta = area["raiz"] / "dec"
    t1 = json.loads((pasta / "tentativas" / "1.json").read_text(encoding="utf-8"))
    assert t1["falha"] == "validacao" and any("t-petr-dec" in e for e in t1["erros_validacao"])
    assert "t-petr-dec" in (pasta / "ws" / "snapshot" / "carteira.md").read_text(encoding="utf-8")
    assert (pasta / "ordens.jsonl").read_text(encoding="utf-8") == ""  # manter = nenhuma Ordem
    assert "t-petr-dec" in (pasta / "decisao.md").read_text(encoding="utf-8")


def test_conta_com_outras_regras_e_uso_invalido(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    s.gravar(area["dados"])
    conta = area["raiz"] / "conta"
    p = b.PREGOES
    criar_conta(conta, cfg_backtest_padrao(), p[0])
    avancar_conta(conta, None, cfg_dados=carregar_config(), calendario=b.CALENDARIO)
    risco = area["versoes"] / "v001" / "risco.yaml"
    risco.write_text(
        ARQUIVO_CFG_BACKTEST.read_text(encoding="utf-8").replace('teto_ativo_pct: "20"', 'teto_ativo_pct: "10"'),
        encoding="utf-8",
    )
    assert 'teto_ativo_pct: "10"' in risco.read_text(encoding="utf-8")
    r = _decidir(area, p[0], "dec", "--conta", str(conta))
    assert r.exit_code == 2, r.output
    assert "Regras de risco" in r.output and claude_falso.chamadas() == []


def test_vazamento_no_snapshot_nao_chama_o_analista(
    area: dict[str, Path], claude_falso: ClaudeFalso, tmp_path: Path
) -> None:
    s.gravar(area["dados"])
    vault = tmp_path / "vault-vazado"
    (vault / "casos").mkdir(parents=True)
    (vault / "casos" / "PETR4.md").write_text("rascunho\n", encoding="utf-8")  # nota oculta com nome de ticker
    r = runner.invoke(
        app,
        ["analista", "decidir", "--versao", "v001", "--em", D.isoformat(), "--versoes", str(area["versoes"]),
         "--vault", str(vault), "--copias-vault", str(tmp_path / "copias"), "--destino", str(tmp_path / "dec")],
    )  # fmt: skip
    assert r.exit_code == 1, r.output
    assert "VAZAMENTO" in r.output and claude_falso.chamadas() == []
    assert json.loads((tmp_path / "dec" / "vazamento.json").read_text(encoding="utf-8"))
    assert not (tmp_path / "dec" / "resultado.json").exists()


def test_limite_de_uso_sai_com_1_e_registra_pausa(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    s.gravar(area["dados"])
    claude_falso.passos({"is_error": True, "resultado": "Claude AI usage limit reached|1760000000"})
    r = _decidir(area, D)
    assert r.exit_code == 1 and "pausa" in r.stdout
    resultado = json.loads((area["raiz"] / "dec" / "resultado.json").read_text(encoding="utf-8"))
    assert resultado["status"] == "pausa" and resultado["tentativas"] == 1


@pytest.mark.parametrize(
    "caso",
    [
        "versao", "sabado", "nao_apta", "destino_cheio", "rodada", "rodada_e_conta", "rodada_fora", "rodada_absoluta",
        "depois_da_base",
    ],
)  # fmt: skip
def test_uso_invalido(area: dict[str, Path], claude_falso: ClaudeFalso, caso: str) -> None:
    s.gravar(area["dados"], apta=caso != "nao_apta")
    extra: list[str] = []
    em = D
    if caso == "versao":
        (area["versoes"] / "v001" / "versao.yaml").unlink()
    elif caso == "sabado":
        em = date(2012, 3, 3)
    elif caso == "depois_da_base":  # D depois do fim da base sintética: o calendário não cobre D
        em = date(2012, 3, 28)
    elif caso == "destino_cheio":
        (area["raiz"] / "dec").mkdir()
        (area["raiz"] / "dec" / "x").write_text("x", encoding="utf-8")
    elif caso == "rodada":
        extra = ["--rodada", "nao-existe"]
    elif caso == "rodada_e_conta":
        extra = ["--rodada", "r", "--conta", str(area["raiz"])]
    elif caso == "rodada_fora":
        extra = ["--rodada", "../../x"]
    elif caso == "rodada_absoluta":  # a Conta existe, mas fora de runs/: recusada antes de olhar a pasta
        (area["raiz"] / "conta").mkdir()
        extra = ["--rodada", str(area["raiz"])]
    r = _decidir(area, em, "dec", *extra)
    assert r.exit_code == 2, r.output
    if caso.startswith("rodada_") and caso != "rodada_e_conta":
        assert "id de Rodada inválido" in r.output
    assert claude_falso.chamadas() == []


def test_nao_apta_com_permissao_avisa(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    s.gravar(area["dados"], apta=False)
    claude_falso.passos({"json": _decisao()})
    r = _decidir(area, D, "dec", "--permitir-nao-apta")
    assert r.exit_code == 0, r.output
    assert "aviso: base não apta" in r.output
