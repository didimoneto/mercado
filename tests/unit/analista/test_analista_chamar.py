"""Chamada do analista (`mercado.analista.chamar`) com o Claude falso: Decisão válida, inválida → nova tentativa com
os erros → válida, inválida 2× → sem novas posições, timeout, limite de uso → pausa (sem gastar a nova tentativa),
mesmo erro de processo 2× → pausa, guarda de escrita e o registro gravado."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from fakes.repo_git import iniciar_repo
from fixtures import decisoes_analista as fx

import mercado.analista.chamar as modulo
from mercado.analista.chamar import (
    ARQUIVO_RESULTADO,
    PREFIXO_CACHE_INVALIDO,
    PROMPT,
    TIMEOUT_DECISAO_S,
    ResultadoDecisao,
    chamar_analista,
    decidir,
)
from mercado.analista.decisao import ARQUIVO_SCHEMA_DECISAO, DecisaoInvalida, ErroDecisao
from mercado.analista.regras import RegrasDivergentes
from mercado.analista.versao import VersaoAnalista, nova_versao
from mercado.analista.workspace import Workspace, WorkspaceInvalido, criar_workspace
from mercado.backtest.ordens import ler_ordens_de_texto
from mercado.backtest.persistencia import Codigo
from mercado.config import RAIZ_PROJETO
from mercado.llm.claude import ExecutorClaude
from mercado.vault.guarda import status
from mercado.vault.materializar import materializar

if TYPE_CHECKING:
    from conftest import ClaudeFalso

VAULT_TEMPORAL = Path(__file__).resolve().parents[2] / "fixtures" / "vault_temporal"
LIMITE = "You've hit your limit · resets 5pm (America/Sao_Paulo)"
D_VAULT = date(2015, 6, 10)


@pytest.fixture
def versao(tmp_path: Path) -> VersaoAnalista:
    prompt = tmp_path / "prompt-analista.md"
    prompt.write_text("Você é o analista.\n", encoding="utf-8")
    return nova_versao(tmp_path / "versoes", prompt=prompt, modelo="sonnet", esforco="low")


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    copia = materializar(VAULT_TEMPORAL, D_VAULT, destino=tmp_path / "cache", calendario=None)
    ws = criar_workspace(tmp_path / "decisao" / "ws", copia)
    (ws.snapshot / "resumo.md").write_text("# Resumo\n", encoding="utf-8")
    return ws


@pytest.fixture
def executor(tmp_path: Path) -> ExecutorClaude:
    return ExecutorClaude(tmp_path / "decisao" / "log", tmp_path / "decisao" / "chamadas.jsonl")


def _chamar(versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, **kwargs: Any) -> ResultadoDecisao:
    return chamar_analista(versao, ws, fx.contexto(), rotulo_data=fx.D.isoformat(), executor=executor, **kwargs)


def _invalida() -> dict[str, Any]:
    return fx.bruta(novas=[fx.nova(stop=41.0)])  # compra de VALE3 (40.00) com stop acima do preço


def _vault_lido(ws: Workspace) -> str:
    return sorted(p.relative_to(ws.vault).as_posix() for p in ws.vault.rglob("*.md"))[0]


def test_decisao_valida_na_primeira(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    nota = _vault_lido(ws)
    ferramentas = [
        {"name": "Read", "input": {"file_path": "snapshot/resumo.md"}},
        {"name": "Grep", "input": {"pattern": "trava", "path": "vault"}},
        {"name": "Read", "input": {"file_path": f"vault/{nota}"}},
        {"name": "Read", "input": {"file_path": f"vault/{nota}"}},
    ]
    claude_falso.passos({"json": fx.bruta(), "ferramentas": ferramentas, "uso": {"input_tokens": 7}})
    r = _chamar(versao, ws, executor)
    assert r.status == "valida" and r.motivo == "Decisão válida na tentativa 1"
    assert r.decisao is not None and len(r.ordens) == 1
    assert r.ordens[0].acao == "abrir" and r.ordens[0].ativo == "VALE3"
    assert r.notas_declaradas == ("opcoes/travas",)
    assert r.notas_lidas == (nota,)  # só Read sob vault/, uma vez
    [t] = r.tentativas
    assert t.falha is None and t.uso["usage"] == {"input_tokens": 7}
    [chamada] = claude_falso.chamadas()
    assert chamada["cwd"] == str(ws.raiz.resolve())
    assert chamada["prompt"] == PROMPT.format(rotulo="2012-03-07")
    opcoes = chamada["opcoes"]
    assert opcoes["restricted"] and opcoes["tools"] == "Read,Glob,Grep" == opcoes["allowedTools"]
    assert (opcoes["model"], opcoes["effort"], opcoes["output_format"]) == ("sonnet", "low", "stream-json")
    assert opcoes["verbose"] and opcoes["no_session_persistence"] and opcoes["strict_mcp_config"]
    assert opcoes["append_system_prompt_file"] == str(versao.arquivo_prompt.resolve())
    assert json.loads(opcoes["json_schema"]) == json.loads(ARQUIVO_SCHEMA_DECISAO.read_text(encoding="utf-8"))
    assert opcoes["add_dir"] == []


def test_invalida_tenta_de_novo_com_os_erros_e_fica_valida(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    claude_falso.passos({"json": _invalida()}, {"json": fx.bruta()})
    r = _chamar(versao, ws, executor)
    assert r.status == "valida" and len(r.tentativas) == 2 and len(r.ordens) == 1
    primeira = r.tentativas[0]
    assert primeira.falha == "validacao" and primeira.erros_validacao
    assert any("stop" in e for e in primeira.erros_validacao)
    segunda = claude_falso.chamadas()[1]["prompt"]
    assert segunda.startswith(PROMPT.format(rotulo="2012-03-07"))
    assert "recusada pela validação" in segunda and primeira.erros_validacao[0] in segunda
    assert '"stop": 41.0' in segunda  # a Decisão recusada vai junto


@pytest.mark.parametrize(
    "segunda",
    [
        {"json": _invalida()},
        {"json": {"versao": 1, "cenario": "sem revisão nem novas"}},  # fora do schema
        {"resultado": "sem json"},  # sem structured_output
        {"is_error": True, "resultado": "falha qualquer"},
    ],
)
def test_invalida_duas_vezes_e_sem_novas_posicoes(
    versao: VersaoAnalista,
    ws: Workspace,
    executor: ExecutorClaude,
    claude_falso: ClaudeFalso,
    segunda: dict[str, Any],
) -> None:
    claude_falso.passos({"json": _invalida()}, segunda)
    r = _chamar(versao, ws, executor)
    assert r.status == "sem_novas_posicoes"
    assert r.ordens == () and r.decisao is None and len(r.tentativas) == 2
    assert len(claude_falso.chamadas()) == 2


def test_saida_sem_structured_output_duas_vezes_nao_pausa(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    claude_falso.passos({"resultado": "texto"}, {"resultado": "texto"})
    r = _chamar(versao, ws, executor)
    assert r.status == "sem_novas_posicoes" and [t.falha for t in r.tentativas] == ["formato", "formato"]
    assert "sem uma Decisão no formato pedido" in claude_falso.chamadas()[1]["prompt"]


def test_timeout_e_sem_novas_posicoes_sem_nova_tentativa(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    claude_falso.passos({"json": fx.bruta(), "dormir_s": 5}, {"json": fx.bruta()})
    r = _chamar(versao, ws, executor, timeout_s=0.5)
    assert r.status == "sem_novas_posicoes" and "timeout" in r.motivo
    assert [t.falha for t in r.tentativas] == ["timeout"]
    assert len(claude_falso.chamadas()) == 1


def test_timeout_padrao_e_20_min() -> None:
    assert TIMEOUT_DECISAO_S == 1200


@pytest.mark.parametrize(
    "limite",
    [
        {"is_error": True, "resultado": LIMITE},
        {"is_error": True, "resultado": "x", "api_error_status": 429},
        {"is_error": True, "resultado": "API Error", "rate_limit_info": {"status": "rejected", "resetsAt": 1}},
    ],
)
def test_limite_de_uso_pausa_sem_gastar_a_nova_tentativa(
    versao: VersaoAnalista,
    ws: Workspace,
    executor: ExecutorClaude,
    claude_falso: ClaudeFalso,
    limite: dict[str, Any],
) -> None:
    claude_falso.passos(limite, {"json": fx.bruta()})
    r = _chamar(versao, ws, executor)
    assert r.status == "pausa" and "limite de uso" in r.motivo
    assert [t.falha for t in r.tentativas] == ["limite"] and r.ordens == ()
    assert len(claude_falso.chamadas()) == 1


def test_limite_na_nova_tentativa_tambem_pausa(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    claude_falso.passos({"json": _invalida()}, {"is_error": True, "resultado": LIMITE})
    r = _chamar(versao, ws, executor)
    assert r.status == "pausa" and [t.falha for t in r.tentativas] == ["validacao", "limite"]


def test_mesmo_erro_de_processo_duas_vezes_pausa(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    """Fallback para uma mensagem de limite que o sinal não reconhece: o mesmo erro (a menos de números) 2×."""
    claude_falso.passos(
        {"is_error": True, "resultado": "Erro 503 às 14:05"}, {"is_error": True, "resultado": "Erro 503 às 14:07"}
    )
    r = _chamar(versao, ws, executor)
    assert r.status == "pausa" and "mesmo erro do processo" in r.motivo
    assert [t.falha for t in r.tentativas] == ["processo", "processo"]


def test_erros_de_processo_diferentes_sao_sem_novas_posicoes(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    claude_falso.passos({"is_error": True, "resultado": "falha A"}, {"codigo_saida": 1, "stderr": "falha B"})
    r = _chamar(versao, ws, executor)
    assert r.status == "sem_novas_posicoes" and [t.falha for t in r.tentativas] == ["processo", "processo"]


def test_erro_de_processo_e_depois_valida(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    claude_falso.passos({"is_error": True, "resultado": "falha"}, {"json": fx.bruta()})
    r = _chamar(versao, ws, executor)
    assert r.status == "valida" and [t.falha for t in r.tentativas] == ["processo", None]


def test_conversao_recusada_conta_como_invalida(
    versao: VersaoAnalista,
    ws: Workspace,
    executor: ExecutorClaude,
    claude_falso: ClaudeFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def recusar(_: object) -> list[object]:
        raise DecisaoInvalida([ErroDecisao("novas[0]", "Ordem fora do contrato")])

    monkeypatch.setattr(modulo, "para_ordens", recusar)
    claude_falso.passos({"json": fx.bruta()}, {"json": fx.bruta()})
    r = _chamar(versao, ws, executor)
    assert r.status == "sem_novas_posicoes" and r.ordens == ()
    assert "Ordem fora do contrato" in r.tentativas[0].erros_validacao[0]


def test_escrita_no_workspace_e_desfeita_e_descarta_a_decisao(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    resumo = (ws.snapshot / "resumo.md").read_bytes()
    claude_falso.passos(
        {"json": fx.bruta(), "escrever": {"snapshot/resumo.md": "adulterado", "snapshot/novo.md": "x"}},
        {"json": fx.bruta()},
    )
    r = _chamar(versao, ws, executor)
    assert r.status == "violacao" and r.ordens == () and len(r.tentativas) == 1
    assert set(r.tentativas[0].alteracoes) == {"snapshot/novo.md", "snapshot/resumo.md"}
    assert (ws.snapshot / "resumo.md").read_bytes() == resumo and not (ws.snapshot / "novo.md").exists()


def test_escrita_no_repositorio_fora_do_workspace_e_acusada(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    (repo / "knowledge").mkdir(parents=True)
    iniciar_repo(repo)
    claude_falso.passos({"json": fx.bruta(), "escrever": {str(repo / "plantado.md"): "x"}})
    r = _chamar(versao, ws, executor, repo=repo)
    assert r.status == "violacao" and r.tentativas[0].alteracoes == ("repo:plantado.md",)


def test_cfg_diferente_da_versao_e_recusada(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    versao.arquivo_risco.write_text(
        versao.arquivo_risco.read_text(encoding="utf-8").replace('versao: "padrao-3"', 'versao: "outra"'),
        encoding="utf-8",
    )
    with pytest.raises(RegrasDivergentes, match="outras Regras"):
        _chamar(versao, ws, executor)
    assert claude_falso.chamadas() == []


def test_logs_dentro_do_workspace_sao_recusados(
    versao: VersaoAnalista, ws: Workspace, claude_falso: ClaudeFalso
) -> None:
    with pytest.raises(ValueError, match="dentro do workspace"):
        _chamar(versao, ws, ExecutorClaude(ws.raiz / "log", ws.raiz.parent / "uso.jsonl"))
    assert claude_falso.chamadas() == []


def test_decidir_grava_o_registro_completo(
    versao: VersaoAnalista, ws: Workspace, claude_falso: ClaudeFalso, tmp_path: Path
) -> None:
    nota = _vault_lido(ws)
    claude_falso.passos(
        {"json": _invalida()},
        {"json": fx.bruta(), "ferramentas": [{"name": "Read", "input": {"file_path": f"vault/{nota}"}}]},
    )
    registro = tmp_path / "decisao"
    codigo = Codigo(commit="abc123", diff_sha256=None)
    r = decidir(versao, ws, fx.contexto(), registro=registro, rotulo_data=fx.D.isoformat(), codigo=codigo)
    assert r.status == "valida"
    nomes = {p.relative_to(registro).as_posix() for p in registro.rglob("*") if p.is_file()}
    assert {"resultado.json", "decisao.json", "decisao.md", "ordens.jsonl", "uso.json", "notas_lidas.json",
            "tentativas/1.json", "tentativas/2.json", "chamadas.jsonl"} <= nomes  # fmt: skip
    resultado = json.loads((registro / ARQUIVO_RESULTADO).read_text(encoding="utf-8"))
    assert resultado == {
        "status": "valida",
        "motivo": "Decisão válida na tentativa 2",
        "d": "2012-03-07",
        "versao": versao.id,
        "versao_congelada": False,
        "tentativas": 2,
        "ordens": 1,
        "falhas": ["validacao", None],
        "isolamento": {"acessos_fora": [], "permissoes_negadas": []},
        "codigo": {"commit": "abc123", "diff_sha256": None},
    }
    leitura = ler_ordens_de_texto((registro / "ordens.jsonl").read_text(encoding="utf-8"))
    assert len(leitura.ordens) == 1 and not leitura.invalidas
    assert "Operações novas" in (registro / "decisao.md").read_text(encoding="utf-8")
    notas = json.loads((registro / "notas_lidas.json").read_text(encoding="utf-8"))
    assert notas["declaradas"] == ["opcoes/travas"] and notas["lidas"] == [nota]
    uso = json.loads((registro / "uso.json").read_text(encoding="utf-8"))
    assert uso["total"]["tentativas"] == 2 and uso["modelo_pedido"] == "sonnet" and len(uso["por_tentativa"]) == 2
    t1 = json.loads((registro / "tentativas" / "1.json").read_text(encoding="utf-8"))
    assert t1["falha"] == "validacao" and t1["bruto"]["novas"][0]["stop"] == 41.0
    with pytest.raises(FileExistsError):
        decidir(versao, ws, fx.contexto(), registro=registro, rotulo_data=fx.D.isoformat())


def test_decidir_sem_novas_posicoes_registra_o_motivo(
    versao: VersaoAnalista, ws: Workspace, claude_falso: ClaudeFalso, tmp_path: Path
) -> None:
    claude_falso.passos({"json": _invalida()}, {"json": _invalida()})
    registro = tmp_path / "decisao"
    r = decidir(versao, ws, fx.contexto(), registro=registro, rotulo_data=fx.D.isoformat())
    assert r.status == "sem_novas_posicoes"
    assert not (registro / "decisao.json").exists() and not (registro / "ordens.jsonl").exists()
    md = (registro / "decisao.md").read_text(encoding="utf-8")
    assert "sem novas posições" in md and "nenhuma operação nova" in md and "stop" in md
    assert json.loads((registro / ARQUIVO_RESULTADO).read_text(encoding="utf-8"))["status"] == "sem_novas_posicoes"


def test_workspace_com_conteudo_extra_e_recusado(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    shutil.copy(ws.leia_me, ws.raiz / "extra.md")
    with pytest.raises(WorkspaceInvalido):
        _chamar(versao, ws, executor)
    assert claude_falso.chamadas() == []


def test_rate_limit_rejeitado_com_saida_0_sem_result_pausa(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    """Código 0, sem o objeto `type: result` e com o `rate_limit_event` rejeitado: limite (pausa), não formato."""
    evento = json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1}})
    claude_falso.passos({"saida_bruta": evento}, {"json": fx.bruta()})
    r = _chamar(versao, ws, executor)
    assert r.status == "pausa" and [t.falha for t in r.tentativas] == ["limite"]
    assert r.tentativas[0].info_limite == {"status": "rejected", "resetsAt": 1}
    assert len(claude_falso.chamadas()) == 1


def test_binario_que_nao_abre_pausa_sem_nova_tentativa(versao: VersaoAnalista, ws: Workspace, tmp_path: Path) -> None:
    executor = ExecutorClaude(
        tmp_path / "decisao" / "log", tmp_path / "decisao" / "chamadas.jsonl", binario=[str(tmp_path / "nao-existe")]
    )
    r = _chamar(versao, ws, executor)
    assert r.status == "pausa" and "não abriu" in r.motivo
    assert [t.falha for t in r.tentativas] == ["binario"]


def test_resultado_deriva_das_tentativas(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    """A 1ª passou no schema (inválida nas regras), a 2ª veio sem `structured_output`: sem Ordens, e as notas
    declaradas e a validação são as da 1ª (a última validação feita)."""
    claude_falso.passos({"json": _invalida()}, {"resultado": "sem json"})
    r = _chamar(versao, ws, executor)
    assert r.status == "sem_novas_posicoes" and [t.falha for t in r.tentativas] == ["validacao", "formato"]
    primeira, segunda = r.tentativas
    assert r.validacao is primeira.validacao and primeira.validacao is not None and segunda.validacao is None
    assert r.notas_declaradas == ("opcoes/travas",) and r.ordens == () and r.decisao is None
    assert primeira.ordens == () == segunda.ordens


def test_notas_declaradas_sobrevivem_a_tentativa_fora_do_schema(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    """A 1ª passou no schema (inválida nas regras), a 2ª trouxe `structured_output` fora do schema (validada, mas sem
    Decisão lida): as notas declaradas são as da 1ª, a última Decisão que passou no schema (RF-24)."""
    claude_falso.passos({"json": _invalida()}, {"json": {"fora_do_schema": 1}})
    r = _chamar(versao, ws, executor)
    assert r.status == "sem_novas_posicoes" and [t.falha for t in r.tentativas] == ["validacao", "validacao"]
    assert r.validacao is r.tentativas[1].validacao and r.validacao is not None and r.validacao.decisao is None
    assert r.notas_declaradas == ("opcoes/travas",)


def test_ordens_ficam_na_tentativa_valida(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    claude_falso.passos({"json": _invalida()}, {"json": fx.bruta()})
    r = _chamar(versao, ws, executor)
    assert r.tentativas[0].ordens == () and r.tentativas[1].ordens == r.ordens and len(r.ordens) == 1


def test_leitura_fora_do_workspace_e_registrada_como_aviso(
    versao: VersaoAnalista, ws: Workspace, claude_falso: ClaudeFalso, tmp_path: Path
) -> None:
    """Read com caminho absoluto em `knowledge/` (o Vault inteiro, fora do `ws/`): aviso em `resultado.json` e no
    `decisao.md`, com a permissão negada pelo CLI; o desfecho não muda (a tarefa 5 decide)."""
    fora = str(RAIZ_PROJETO / "knowledge" / "00-mapa.md")
    nota = _vault_lido(ws)
    ferramentas = [
        {"name": "Read", "input": {"file_path": fora}},
        {"name": "Read", "input": {"file_path": f"vault/{nota}"}},  # dentro: não é aviso
        {"name": "Glob", "input": {"pattern": "/etc/*.conf"}},
    ]
    negadas = [{"tool_name": "Read", "tool_input": {"file_path": fora}}]
    claude_falso.passos({"json": fx.bruta(), "ferramentas": ferramentas, "permission_denials": negadas})
    registro = tmp_path / "decisao"
    codigo = Codigo(commit="abc123", diff_sha256=None)
    r = decidir(versao, ws, fx.contexto(), registro=registro, rotulo_data=fx.D.isoformat(), codigo=codigo)
    assert r.status == "valida"
    assert r.tentativas[0].acessos_fora == (f"Read: {fora}", "Glob: /etc/*.conf")
    resultado = json.loads((registro / ARQUIVO_RESULTADO).read_text(encoding="utf-8"))
    assert resultado["isolamento"] == {
        "acessos_fora": [f"tentativa 1: Read: {fora}", "tentativa 1: Glob: /etc/*.conf"],
        "permissoes_negadas": [f"tentativa 1: Read: {fora}"],
    }
    md = (registro / "decisao.md").read_text(encoding="utf-8")
    assert "## Avisos de isolamento" in md and f"acesso fora do ws/: tentativa 1: Read: {fora}" in md
    assert "Operações novas" in md  # a Decisão continua no decisao.md
    t1 = json.loads((registro / "tentativas" / "1.json").read_text(encoding="utf-8"))
    assert t1["acessos_fora"] == [f"Read: {fora}", "Glob: /etc/*.conf"]


def test_sem_aviso_de_isolamento_o_decisao_md_nao_tem_a_secao(
    versao: VersaoAnalista, ws: Workspace, claude_falso: ClaudeFalso, tmp_path: Path
) -> None:
    claude_falso.passos({"json": fx.bruta()})
    registro = tmp_path / "decisao"
    decidir(versao, ws, fx.contexto(), registro=registro, rotulo_data=fx.D.isoformat())
    assert "Avisos de isolamento" not in (registro / "decisao.md").read_text(encoding="utf-8")


def test_logs_do_executor_no_repositorio_nao_sao_violacao(
    versao: VersaoAnalista, ws: Workspace, claude_falso: ClaudeFalso, tmp_path: Path
) -> None:
    """Registro numa pasta do repositório que o git não ignora: o `log/` e o `chamadas.jsonl` escritos durante a
    chamada aparecem no `git status`, mas ficam fora da comparação da guarda."""
    repo = tmp_path / "repo"
    (repo / "knowledge").mkdir(parents=True)
    iniciar_repo(repo)
    executor = ExecutorClaude(repo / "registro" / "log", repo / "registro" / "chamadas.jsonl")
    claude_falso.passos({"json": fx.bruta()})
    r = _chamar(versao, ws, executor, repo=repo)
    assert r.status == "valida" and r.tentativas[0].alteracoes == ()
    assert any(e.caminho.startswith("registro/log/") for e in status(repo))
    assert any(e.caminho == "registro/chamadas.jsonl" for e in status(repo))


def test_escrita_fora_dos_logs_no_repositorio_continua_acusada(
    versao: VersaoAnalista, ws: Workspace, claude_falso: ClaudeFalso, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    (repo / "knowledge").mkdir(parents=True)
    iniciar_repo(repo)
    executor = ExecutorClaude(repo / "registro" / "log", repo / "registro" / "chamadas.jsonl")
    claude_falso.passos({"json": fx.bruta(), "escrever": {str(repo / "registro" / "plantado.md"): "x"}})
    r = _chamar(versao, ws, executor, repo=repo)
    assert r.status == "violacao" and r.tentativas[0].alteracoes == ("repo:registro/plantado.md",)


def test_escrita_no_vault_e_desfeita_e_invalida_a_copia_em_cache(
    versao: VersaoAnalista,
    ws: Workspace,
    executor: ExecutorClaude,
    claude_falso: ClaudeFalso,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """O analista reescreve no lugar uma nota do `ws/vault/` (o mesmo inode da cópia em cache): o `ws/` volta ao
    original e a cópia em cache, alterada pelo hardlink, é invalidada (o próximo `materializar` a regera limpa)."""
    nota = _vault_lido(ws)
    original = (ws.vault / nota).read_bytes()
    copia = ws.copia_vault
    assert (copia / nota).samefile(ws.vault / nota)
    claude_falso.passos({"json": fx.bruta(), "sobrescrever_no_lugar": {f"vault/{nota}": "adulterada"}})
    r = _chamar(versao, ws, executor)
    assert r.status == "violacao" and r.ordens == () and len(r.tentativas) == 1
    assert f"vault/{nota}" in r.tentativas[0].alteracoes
    assert (ws.vault / nota).read_bytes() == original
    assert not copia.exists()
    [invalida] = [c for c in copia.parent.iterdir() if c.name.startswith(PREFIXO_CACHE_INVALIDO)]
    assert (invalida / nota).read_text(encoding="utf-8") == "adulterada"
    assert f"cache:{invalida}" in r.tentativas[0].alteracoes
    assert any(str(invalida) in m and rec.levelname == "WARNING" for rec in caplog.records if (m := rec.getMessage()))
    regerada = materializar(VAULT_TEMPORAL, D_VAULT, destino=copia.parent, calendario=None)
    assert regerada == copia and (regerada / nota).read_bytes() == original


def test_escrita_no_vault_sem_a_copia_em_cache_fica_registrada(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, claude_falso: ClaudeFalso
) -> None:
    """A cópia em cache sumiu antes da chamada (os hardlinks do `ws/vault/` continuam): a escrita no `ws/vault/` é
    desfeita e a ausência da cópia entra nas alterações, em vez de a invalidação ser pulada sem aviso."""
    nota = _vault_lido(ws)
    shutil.rmtree(ws.copia_vault)
    claude_falso.passos({"json": fx.bruta(), "sobrescrever_no_lugar": {f"vault/{nota}": "adulterada"}})
    r = _chamar(versao, ws, executor)
    assert r.status == "violacao"
    assert f"cache:ausente:{ws.copia_vault}" in r.tentativas[0].alteracoes


def test_erros_de_validacao_ficam_crus_e_sao_formatados_num_lugar_so(
    versao: VersaoAnalista, ws: Workspace, claude_falso: ClaudeFalso, tmp_path: Path
) -> None:
    claude_falso.passos({"json": _invalida()}, {"json": _invalida()})
    registro = tmp_path / "decisao"
    r = decidir(versao, ws, fx.contexto(), registro=registro, rotulo_data=fx.D.isoformat())
    primeira = r.tentativas[0]
    assert primeira.erros_validacao and not primeira.erros_validacao[0].startswith("- ")
    assert primeira.validacao is not None
    assert primeira.validacao.mensagem() in claude_falso.chamadas()[1]["prompt"]
    md = (registro / "decisao.md").read_text(encoding="utf-8")
    assert f"- {primeira.erros_validacao[0]}" in md


def test_erro_do_executor_nao_e_escondido_por_falha_da_reversao(
    versao: VersaoAnalista,
    ws: Workspace,
    executor: ExecutorClaude,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def quebrar(**_: Any) -> Any:
        raise RuntimeError("executor caiu")

    def reverter_quebrado(_foto: Any) -> list[str]:
        raise OSError("disco cheio")

    monkeypatch.setattr(executor, "rodar", quebrar)
    monkeypatch.setattr(modulo, "reverter_pasta", reverter_quebrado)
    with pytest.raises(RuntimeError, match="executor caiu"):
        _chamar(versao, ws, executor)
    assert "falha ao reverter o workspace" in caplog.text and "disco cheio" in caplog.text


def test_erro_do_executor_ainda_reverte_o_workspace(
    versao: VersaoAnalista, ws: Workspace, executor: ExecutorClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    def escrever_e_quebrar(**_: Any) -> Any:
        (ws.raiz / "lixo.txt").write_text("x", encoding="utf-8")
        raise RuntimeError("executor caiu")

    monkeypatch.setattr(executor, "rodar", escrever_e_quebrar)
    with pytest.raises(RuntimeError, match="executor caiu"):
        _chamar(versao, ws, executor)
    assert not (ws.raiz / "lixo.txt").exists()
