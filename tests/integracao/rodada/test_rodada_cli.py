"""`mercado rodada rodar|retomar|status` na base sintética com o Claude falso: progresso por Decisão, resumo da
Rodada concluída, pausa (saída 1) e retomada, status de uma e de todas as Rodadas e as recusas (saída 2)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from fixtures import base_sintetica as s
from fixtures import rodada_analista as r
from fixtures.rodada_analista import DATAS, LIMITE
from typer.testing import CliRunner

import mercado.cli_rodada as cli_rodada
from mercado.analista.versao import nova_versao
from mercado.cli import AVISO_SIMULACAO, app
from mercado.rodada import modelos as m
from mercado.rodada import orquestrador as o
from mercado.rodada import par as par_mod

if TYPE_CHECKING:
    from conftest import ClaudeFalso

runner = CliRunner()


@pytest.fixture
def area(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    area = r.preparar(tmp_path, monkeypatch)
    monkeypatch.setattr(cli_rodada, "RAIZ_PROJETO", area["repo"])  # a guarda confere o repositório do teste
    return area


def _opcoes(area: dict[str, Path], *, runs: bool = True, vault: bool = True) -> list[str]:
    opcoes = ["--runs", str(area["raiz"] / "runs")] if runs else []
    if vault:
        opcoes += [
            "--versoes", str(area["repo"] / "versoes"), "--vault", str(area["repo"] / "knowledge"),
            "--copias-vault", str(area["raiz"] / "copias"),
        ]  # fmt: skip
    return opcoes


def _rodar(area: dict[str, Path], *extra: str) -> Any:
    return runner.invoke(app, ["rodada", "rodar", "--versao", "v001", "--split", "treino", *extra, *_opcoes(area)])


def test_rodar_mostra_progresso_e_resumo(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    claude_falso.passos(*r.roteiro())
    resultado = _rodar(area, "--tipo", "amostrada")
    assert resultado.exit_code == 0, resultado.output
    linhas = [li for li in resultado.stdout.splitlines() if li.startswith("[")]
    assert len(linhas) == 6
    assert linhas[0].startswith(f"[1/6] {DATAS[0]}: valida (1 Ordens) | uso: 1 chamadas")
    assert linhas[2].startswith(f"[3/6] {DATAS[2]}: sem_novas_posicoes (0 Ordens)")
    assert "estimado 0.0 min" in linhas[-1]
    assert AVISO_SIMULACAO in resultado.stdout
    assert "Rodada v001-treino-amostrada-1 concluída: 6/6 Decisões (5 válidas, 1 sem novas posições" in resultado.stdout
    assert "Sharpe sobre o CDI:" in resultado.stdout
    assert f"artefatos: {area['raiz'] / 'runs' / 'v001-treino-amostrada-1' / 'backtest'}" in resultado.stdout

    status = runner.invoke(app, ["rodada", "status", "v001-treino-amostrada-1", "--runs", str(area["raiz"] / "runs")])
    assert status.exit_code == 0, status.output
    assert "Rodada v001-treino-amostrada-1: concluida" in status.stdout
    assert "pregões: 60/60" in status.stdout and "Decisões: 6/6 (5 válidas, 1 sem novas posições" in status.stdout
    assert "uso: 7 chamadas" in status.stdout and "tempo médio por Decisão:" in status.stdout
    todas = runner.invoke(app, ["rodada", "status", "--runs", str(area["raiz"] / "runs")])
    assert todas.exit_code == 0 and "v001-treino-amostrada-1: concluida; 6/6 Decisões" in todas.stdout


def test_resumo_com_referencias_relatorio_e_reuso_das_decisoes(
    area: dict[str, Path], claude_falso: ClaudeFalso
) -> None:
    claude_falso.passos(*r.roteiro())
    rodou = _rodar(area)
    assert rodou.exit_code == 0, rodou.output
    pasta = area["raiz"] / "runs" / "v001-treino-amostrada-1"
    assert "referências no mesmo Split (Sharpe sobre o CDI): bh_bova11 " in rodou.stdout
    assert "aleatoria (média de 5 sementes) " in rodou.stdout
    assert f"relatório: {pasta / 'relatorio.md'}" in rodou.stdout
    # as Estratégias de referência ficam nas Rodadas do motor ao lado das do analista (runs/backtest/)
    assert any((area["raiz"] / "runs" / "backtest").iterdir())
    chamadas = len(claude_falso.chamadas())
    reuso = runner.invoke(
        app, ["rodada", "rodar", "--reusar-decisoes", "v001-treino-amostrada-1", *_opcoes(area, vault=False),
              "--versoes", str(area["repo"] / "versoes")]
    )  # fmt: skip
    assert reuso.exit_code == 0, reuso.output
    assert "refeita com as Decisões gravadas (sem LLM): 1 Ordens" in reuso.stdout
    assert f"backtest idêntico ao original ({pasta / 'backtest'})" in reuso.stdout
    assert len(claude_falso.chamadas()) == chamadas and (pasta / "reuso" / "metricas.json").is_file()
    (pasta / "decisoes" / DATAS[0].isoformat() / "ordens.jsonl").write_text("", encoding="utf-8")
    diferente = runner.invoke(app, ["rodada", "rodar", "--reusar-decisoes", "v001-treino-amostrada-1", *_opcoes(area)])
    assert diferente.exit_code == 1 and "backtest DIFERENTE do original" in diferente.output
    assert "conteúdo diferente: ordens.jsonl" in diferente.output
    relatorio = runner.invoke(app, ["rodada", "relatorio", "v001-treino-amostrada-1", "--runs", str(pasta.parent)])
    assert relatorio.exit_code == 0, relatorio.output
    assert relatorio.stdout.strip() == f"relatório: {pasta / 'relatorio.md'}"


@pytest.mark.parametrize(
    "argumentos",
    [
        ["--reusar-decisoes", "v001-treino-amostrada-1", "--versao", "v001"],
        ["--reusar-decisoes", "v001-treino-amostrada-1", "--anonimizado"],
        ["--reusar-decisoes", "v001-treino-amostrada-1", "--tipo", "completa"],
        ["--split", "treino"],
        ["--versao", "v001", "--split", "treino", "--destino", "x"],
        ["--reusar-decisoes", "v001-treino-amostrada-9"],
    ],
)
def test_opcoes_do_reuso_recusadas_saem_com_2(area: dict[str, Path], argumentos: list[str]) -> None:
    resultado = runner.invoke(app, ["rodada", "rodar", *argumentos, *_opcoes(area)])
    assert resultado.exit_code == 2, resultado.output
    assert not (area["raiz"] / "runs").exists() or not any((area["raiz"] / "runs").iterdir())


def test_relatorio_de_rodada_inexistente_sai_com_2(area: dict[str, Path]) -> None:
    resultado = runner.invoke(app, ["rodada", "relatorio", "v001-treino-amostrada-9", "--runs", str(area["raiz"])])
    assert resultado.exit_code == 2 and "Rodada recusada" in resultado.output


def test_pausa_sai_com_1_e_retomar_conclui(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    claude_falso.passos(*r.roteiro(r.passo(DATAS[1], **LIMITE)))
    pausada = _rodar(area)
    assert pausada.exit_code == 1, pausada.output
    assert "Rodada v001-treino-amostrada-1 pausada (limite_de_uso): limite de uso" in pausada.output
    assert "retome com `mercado rodada retomar v001-treino-amostrada-1`" in pausada.stdout
    status = runner.invoke(app, ["rodada", "status", "v001-treino-amostrada-1", "--runs", str(area["raiz"] / "runs")])
    assert "pausada" in status.stdout and "Decisões: 1/6" in status.stdout and "1 pausas" in status.stdout
    retomada = runner.invoke(app, ["rodada", "retomar", "v001-treino-amostrada-1", *_opcoes(area)])
    assert retomada.exit_code == 0, retomada.output
    assert [li[:16] for li in retomada.stdout.splitlines() if li.startswith("[")][0] == f"[2/6] {DATAS[1]}"
    assert "concluída: 6/6 Decisões" in retomada.stdout


@pytest.mark.parametrize("caso", ["teste", "split", "semente_sem_anonimizado", "rascunho", "nao_apta"])
def test_rodar_recusado_sai_com_2(area: dict[str, Path], claude_falso: ClaudeFalso, caso: str) -> None:
    extra: list[str] = []
    versao = "v001"
    if caso == "teste":
        split = "teste"
    elif caso == "split":
        split = "paper"
    else:
        split = "treino"
    if caso == "semente_sem_anonimizado":
        extra = ["--semente", "7"]
    elif caso == "rascunho":
        prompt = area["raiz"] / "p2.md"
        prompt.write_text("rascunho\n", encoding="utf-8")
        nova_versao(area["repo"] / "versoes", prompt=prompt, de="v001")
        versao = "v002"
    elif caso == "nao_apta":
        s.gravar(area["dados"], apta=False)
    resultado = runner.invoke(app, ["rodada", "rodar", "--versao", versao, "--split", split, *extra, *_opcoes(area)])
    assert resultado.exit_code == 2, resultado.output
    assert "Rodada recusada" in resultado.output
    assert claude_falso.chamadas() == []
    assert not (area["raiz"] / "runs").exists() or not any((area["raiz"] / "runs").iterdir())


def test_retomar_e_status_de_rodada_inexistente(area: dict[str, Path]) -> None:
    for comando in (["retomar", "v001-treino-amostrada-9", *_opcoes(area)], ["retomar", "../fora", *_opcoes(area)]):
        resultado = runner.invoke(app, ["rodada", *comando])
        assert resultado.exit_code == 2 and "Rodada recusada" in resultado.output
    status = runner.invoke(app, ["rodada", "status", "v001-treino-amostrada-9", "--runs", str(area["raiz"] / "runs")])
    assert status.exit_code == 2 and "não é uma Rodada" in status.output
    vazio = runner.invoke(app, ["rodada", "status", "--runs", str(area["raiz"] / "runs")])
    assert vazio.exit_code == 0 and "nenhuma Rodada" in vazio.stdout


def test_status_de_todas_mostra_ilegivel_sem_abortar(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    """Uma Rodada com `rodada.yaml` mas sem `estado.json` legível (processo morto entre os dois, arquivo truncado)
    vira "ilegível" na listagem, e as outras continuam aparecendo."""
    claude_falso.passos(*r.roteiro(r.passo(DATAS[1], **LIMITE)))
    assert _rodar(area).exit_code == 1
    runs = area["raiz"] / "runs"
    sem_estado = runs / "v001-treino-amostrada-7"
    sem_estado.mkdir()
    (sem_estado / "rodada.yaml").write_text("id: v001-treino-amostrada-7\n", encoding="utf-8")
    truncado = runs / "v001-treino-amostrada-8"
    truncado.mkdir()
    (truncado / "rodada.yaml").write_text("id: v001-treino-amostrada-8\n", encoding="utf-8")
    (truncado / "estado.json").write_text('{"status": "rod', encoding="utf-8")
    todas = runner.invoke(app, ["rodada", "status", "--runs", str(runs)])
    assert todas.exit_code == 0, todas.output
    assert "v001-treino-amostrada-1: pausada; 1/6 Decisões" in todas.stdout
    assert "v001-treino-amostrada-7: ilegível" in todas.stdout and "v001-treino-amostrada-8: ilegível" in todas.stdout
    uma = runner.invoke(app, ["rodada", "status", "v001-treino-amostrada-1", "--runs", str(runs)])
    assert f"fase: Decisão de {DATAS[1]}" in uma.stdout
    assert not (runs / ".v001-treino-amostrada-7.lock").exists()  # status não cria a trava


def test_rodar_completa_agenda_o_par_e_mede_a_contaminacao(
    area: dict[str, Path], claude_falso: ClaudeFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--tipo completa` sem `--anonimizado`: a nomeada, depois a anonimizada, e a contaminação no fim (com poucas
    Datas: o par não depende de quantas são; o par com todo pregão está em `test_rodada_par_completo`)."""
    monkeypatch.setattr(o, "datas_de_decisao", lambda pregoes, tipo: tuple(pregoes[3::10]))
    p0 = {"quando": {"prompt_contem": "Data de decisão: P0."}, "json": r.decisao()}
    nomeada = [r.passo(DATAS[0], json=r.decisao(novas=[r.nova()]))]
    nomeada += [r.passo(d, json=r.decisao(revisao=[r.MANTER])) for d in DATAS[1:]]
    claude_falso.passos(*nomeada, *[p0 for _ in DATAS])
    resultado = runner.invoke(
        app,
        ["rodada", "rodar", "--versao", "v001", "--split", "treino", "--tipo", "completa", "--semente", "77",
         *_opcoes(area)],
    )  # fmt: skip
    assert resultado.exit_code == 0, resultado.output  # no par, --semente sem --anonimizado vale para a anonimizada
    out = resultado.stdout
    assert "par completo: v001-treino-completa-1 (nomeada) e v001-treino-completa-anon-1 (anonimizada)" in out
    runs = area["raiz"] / "runs"
    linhas = out.splitlines()
    # o resumo das duas Rodadas (cada uma com o Sharpe sobre o CDI e a pasta dos artefatos), depois a contaminação
    i_nomeada = next(i for i, x in enumerate(linhas) if x.startswith("Rodada v001-treino-completa-1 concluída"))
    i_anonima = next(i for i, x in enumerate(linhas) if x.startswith("Rodada v001-treino-completa-anon-1 concluída"))
    i_contaminacao = next(
        i
        for i, x in enumerate(linhas)
        if x.startswith("contaminação do par v001-treino-completa-1 × v001-treino-completa-anon-1: Δ Métrica-alvo")
    )
    assert i_nomeada < i_anonima < i_contaminacao
    assert linhas[i_nomeada + 1].startswith("Sharpe sobre o CDI: ")
    assert linhas[i_nomeada + 2] == f"artefatos: {runs / 'v001-treino-completa-1' / 'backtest'}"
    assert linhas[i_anonima + 1].startswith("Sharpe sobre o CDI: ")
    assert linhas[i_anonima + 2] == f"artefatos: {runs / 'v001-treino-completa-anon-1' / 'backtest'}"
    assert out.count(AVISO_SIMULACAO) == 1 and out.count("contaminação do par") == 1
    status = runner.invoke(
        app, ["rodada", "status", "v001-treino-completa-anon-1", "--runs", str(area["raiz"] / "runs")]
    )
    assert "anonimizada (semente 77)" in status.stdout and "par: v001-treino-completa-1" in status.stdout


def test_rodar_completa_com_a_anonimizada_recusada_mostra_a_nomeada_concluida(
    area: dict[str, Path], claude_falso: ClaudeFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retomada da anonimizada recusada no fim do par (outro processo a tem): a nomeada concluída aparece no resumo,
    a anonimizada fica agendada (retome depois) e a saída é 1, não a recusa (2)."""
    monkeypatch.setattr(o, "datas_de_decisao", lambda pregoes, tipo: tuple(pregoes[3::10]))
    nomeada = [r.passo(DATAS[0], json=r.decisao(novas=[r.nova()]))]
    nomeada += [r.passo(d, json=r.decisao(revisao=[r.MANTER])) for d in DATAS[1:]]
    claude_falso.passos(*nomeada)

    def em_uso(rodada_id: str, *args: Any, **kwargs: Any) -> o.DesfechoRodada:
        raise m.RodadaEmUso(f"outro processo está rodando a Rodada {rodada_id}")

    monkeypatch.setattr(par_mod, "retomar", em_uso)
    resultado = runner.invoke(
        app, ["rodada", "rodar", "--versao", "v001", "--split", "treino", "--tipo", "completa", *_opcoes(area)]
    )
    assert resultado.exit_code == 1, resultado.output
    assert "Rodada recusada" not in resultado.output
    assert "Rodada v001-treino-completa-1 concluída" in resultado.stdout
    assert "Sharpe sobre o CDI: " in resultado.stdout and AVISO_SIMULACAO in resultado.stdout
    assert "a anonimizada v001-treino-completa-anon-1 não foi retomada: RodadaEmUso" in resultado.stderr
    assert "Rodada v001-treino-completa-anon-1 pausada (agendada)" in resultado.stderr
    assert "retome com `mercado rodada retomar v001-treino-completa-anon-1`" in resultado.stdout
