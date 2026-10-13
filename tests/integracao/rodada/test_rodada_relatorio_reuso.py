"""Rodada → relatório → exportação ao revisor → reuso das Decisões, na base sintética com o Claude falso
(`mercado.rodada.relatorio`, `rodada.decisoes`, `rodada.referencias`, `rodada.reuso`): o `relatorio.md` da Rodada
concluída (Métrica-alvo, métricas do motor, Estratégias de referência no mesmo Split, validade, uso, convicção, erros),
regenerado igual e sem refazer as referências; a visão do revisor com as Decisões do Treino e só os agregados na
Validação (nada no Teste); e o backtest refeito das Decisões gravadas, sem o LLM, idêntico byte a byte."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from fixtures import rodada_analista as r
from fixtures.rodada_analista import DATAS, LIMITE, PEDIDO

from mercado.analista.chamar import RegistroInvalido
from mercado.arquivos import sha256_arquivo
from mercado.backtest.ordens import ler_ordens_de_texto
from mercado.backtest.painel import SemPregoes
from mercado.backtest.persistencia import hashes_dos_artefatos
from mercado.backtest.relatorio.revisor import gravar_visao_revisor
from mercado.backtest.splits import NomeSplit
from mercado.rodada import decisoes, fechamento
from mercado.rodada import modelos as m
from mercado.rodada import orquestrador as o
from mercado.rodada import referencias as refs
from mercado.rodada.decisoes import AgregadosDecisoes, exportar_ao_revisor
from mercado.rodada.reuso import DesfechoReuso, reusar_decisoes
from mercado.snapshot import formato as f

if TYPE_CHECKING:
    from conftest import ClaudeFalso

ID = "v001-treino-amostrada-1"


@pytest.fixture
def area(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    return r.preparar(tmp_path, monkeypatch)


@pytest.fixture
def concluida(area: dict[str, Path], claude_falso: ClaudeFalso) -> o.DesfechoRodada:
    claude_falso.passos(*r.roteiro())
    desfecho = o.rodar(PEDIDO, r.ambiente(area))
    assert desfecho.estado.status == "concluida", desfecho.estado.motivo
    return desfecho


def _reusar(area: dict[str, Path], **extra: Path) -> DesfechoReuso:
    amb = r.ambiente(area)
    return reusar_decisoes(
        ID, runs=amb.runs, versoes=amb.versoes, runs_backtest=amb.runs_backtest, cfg_dados=amb.dados(), **extra
    )


def test_relatorio_da_rodada_concluida(
    area: dict[str, Path], concluida: o.DesfechoRodada, monkeypatch: pytest.MonkeyPatch
) -> None:
    pasta, estado = concluida.diretorio, concluida.estado
    assert concluida.relatorio == pasta / "relatorio.md"
    texto = concluida.relatorio.read_text(encoding="utf-8")
    assert texto.startswith(f"# Relatório da Rodada {ID}\n\nSimulação para estudo")
    # Métrica-alvo e métricas do motor (as do backtest/metricas.json)
    metricas = json.loads((pasta / "backtest" / "metricas.json").read_text(encoding="utf-8"))
    assert f"Sharpe sobre o CDI: **{f.num(estado.metrica_alvo, 2)}**" in texto
    assert f"| Retorno total | {f.pct(metricas['carteira']['retorno_total'], 2)} |" in texto
    assert "| Ordens recebidas / recusadas / não executadas | 1 / 0 / 0 |" in texto
    # Estratégias de referência no mesmo Split, gravadas em runs_backtest e resumidas em referencias.json
    referencias = refs.ler_referencias(pasta)
    assert referencias is not None and referencias.erros == {}
    assert [x.estrategia for x in referencias.rodadas] == [
        "bh_bova11", "cdi", "momentum", "venda_coberta", *["aleatoria"] * refs.sementes_aleatoria(),
    ]  # fmt: skip
    assert (referencias.inicio, referencias.fim, referencias.carga_id) == (
        concluida.config.inicio,
        concluida.config.fim,
        concluida.config.carga_id,
    )
    runs_backtest = area["raiz"] / "runs_backtest"
    for lado in referencias.rodadas:
        gravadas = json.loads((runs_backtest / lado.rodada / "metricas.json").read_text(encoding="utf-8"))
        assert gravadas["metrica_alvo"]["valor"] == lado.metrica_alvo and gravadas["split"] == "treino"
    bh = next(x for x in referencias.rodadas if x.estrategia == "bh_bova11")
    assert f"| bh_bova11 | {f.num(bh.metrica_alvo, 2)} |" in texto and f"| {bh.rodada} |" in texto
    assert f"| aleatoria (média de {refs.sementes_aleatoria()} sementes) |" in texto
    assert "| **analista v001** |" in texto
    # validade: 5 válidas na 1ª, a 3ª Data sem novas posições depois de duas respostas fora do Universo
    assert "| Válidas na 1ª tentativa | 5 |" in texto and "| Válidas na 2ª tentativa | 0 |" in texto
    assert "| Sem novas posições (inválidas 2×, timeout) | 1 |" in texto
    assert "**83.3%** (**abaixo da** meta de 98% do PRD)" in texto
    assert "Tentativas com falha, por categoria: validacao 2." in texto
    assert "| `novas[*].ativo` | 2 | 1 | novas[0].ativo: XPTO3 fora do Universo em" in texto
    # uso, convicção (a posição de PETR4, convicção 3, aberta no fim) e nada de par nem de código misto
    assert "| Chamadas ao analista (tentativas) | 7 |" in texto
    assert "| 3 | 1 | 0 | n/d | n/d |" in texto
    assert "## Contaminação" not in texto and "## Código" not in texto
    assert "relatório não gerado" not in (pasta / "rodada.log").read_text(encoding="utf-8")
    # regenerar dá os mesmos bytes e reaproveita as referências (não roda nenhuma Estratégia de novo)

    def nao_rodar(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("as referências deveriam vir do referencias.json")

    monkeypatch.setattr(refs, "rodar_referencia", nao_rodar)
    assert fechamento.relatorio(ID, r.ambiente(area)).read_text(encoding="utf-8") == texto
    # refazer as referências numa base que não as roda: cada uma vira uma linha de erro, e o relatório sai
    monkeypatch.setattr(refs, "rodar_referencia", lambda *_a, **_k: (_ for _ in ()).throw(SemPregoes("sem pregões")))
    refeito = fechamento.relatorio(ID, r.ambiente(area), refazer_referencias=True).read_text(encoding="utf-8")
    assert "- cdi: não entrou na comparação (SemPregoes: sem pregões)" in refeito
    assert "| bh_bova11 |" not in refeito and "| **analista v001** |" in refeito


def _arquivos(pasta: Path) -> set[str]:
    return {p.relative_to(pasta).as_posix() for p in pasta.rglob("*") if p.is_file()}


def test_exportacao_ao_revisor_por_split(area: dict[str, Path], concluida: o.DesfechoRodada) -> None:
    pasta, config = concluida.diretorio, concluida.config
    revisor = pasta / "backtest" / "revisor"
    esperado = {"metricas.json", "trades.parquet", "decisoes.json"}
    for d in DATAS:
        dia = f"decisoes/{d.isoformat()}"
        esperado |= {f"{dia}/decisao.md", f"{dia}/notas_lidas.json", f"{dia}/snapshot.json"}
        if d != DATAS[2]:  # a 3ª Data ficou sem novas posições: sem Decisão válida
            esperado.add(f"{dia}/decisao.json")
    assert _arquivos(revisor) == esperado  # nem tentativas, uso, Ordens, logs nem o Snapshot
    d0 = DATAS[0].isoformat()
    assert (revisor / "decisoes" / d0 / "decisao.json").read_bytes() == (
        pasta / "decisoes" / d0 / "decisao.json"
    ).read_bytes()
    referencia = json.loads((revisor / "decisoes" / d0 / "snapshot.json").read_text(encoding="utf-8"))
    assert referencia["arquivo"] == f"decisoes/{d0}/snapshot.tar.zst"
    assert referencia["sha256"] == sha256_arquivo(pasta / referencia["arquivo"])
    assert (referencia["modo"], referencia["carga_id"], referencia["rodada"]) == ("nomeado", config.carga_id, ID)
    agregados = AgregadosDecisoes.model_validate_json((revisor / "decisoes.json").read_text(encoding="utf-8"))
    assert (agregados.validade.valida_1a, agregados.validade.sem_novas_posicoes) == (5, 1)
    assert agregados.taxa_validade == pytest.approx(5 / 6) and agregados.falhas == {"validacao": 2}
    assert ID not in (revisor / "decisoes.json").read_text(encoding="utf-8")  # nem id, uso ou durações
    # a mesma Rodada como se fosse da Validação e do Teste (a base sintética só cobre o Treino)
    for split, permitidos in (("validacao", {"metricas.json", "decisoes.json"}), ("teste", None)):
        copia = area["raiz"] / f"backtest-{split}"
        shutil.copytree(pasta / "backtest", copia)
        nome: NomeSplit = "validacao" if split == "validacao" else "teste"
        gravar_visao_revisor(copia, nome)
        destino = exportar_ao_revisor(pasta, config.model_copy(update={"split": nome}), copia)
        if permitidos is None:
            assert destino is None and not (copia / "revisor").exists()
            continue
        assert destino is not None and _arquivos(destino) == permitidos  # nenhuma Decisão individual
        texto = (destino / "decisoes.json").read_text(encoding="utf-8")
        assert not any(d.isoformat() in texto for d in DATAS) and "XPTO3" not in texto


def test_reusar_decisoes_reproduz_o_backtest_byte_a_byte(
    area: dict[str, Path], concluida: o.DesfechoRodada, claude_falso: ClaudeFalso
) -> None:
    pasta = concluida.diretorio
    chamadas = len(claude_falso.chamadas())
    antes = hashes_dos_artefatos(pasta)
    reuso = _reusar(area)
    assert reuso.identico, (reuso.diferentes, reuso.so_no_original, reuso.so_no_reuso)
    assert reuso.destino == pasta / "reuso" and reuso.original == pasta / "backtest"
    assert hashes_dos_artefatos(pasta / "reuso") == hashes_dos_artefatos(pasta / "backtest")
    assert len(claude_falso.chamadas()) == chamadas  # nenhuma chamada ao LLM
    depois = {k: v for k, v in hashes_dos_artefatos(pasta).items() if not k.startswith("reuso/")}
    assert depois == antes  # a Rodada não muda
    [abrir] = reuso.gravada.ordens
    assert (abrir.ativo, abrir.data_decisao) == ("PETR4", DATAS[0])
    # Ordens gravadas alteradas por fora: o backtest refeito sai diferente, e a comparação mostra onde
    (pasta / "decisoes" / DATAS[0].isoformat() / "ordens.jsonl").write_text("", encoding="utf-8")
    alterado = _reusar(area, destino=area["raiz"] / "refeito")
    assert not alterado.identico and alterado.destino == area["raiz"] / "refeito"
    assert {"ordens.jsonl", "trades.parquet", "metricas.json"} <= set(alterado.diferentes)
    assert ler_ordens_de_texto((alterado.destino / "ordens.jsonl").read_text(encoding="utf-8")).ordens == ()


def test_rodada_pausada_tem_relatorio_parcial_e_nao_e_reusada(area: dict[str, Path], claude_falso: ClaudeFalso) -> None:
    claude_falso.passos(*r.roteiro(r.passo(DATAS[1], **LIMITE)))
    desfecho = o.rodar(PEDIDO, r.ambiente(area))
    assert desfecho.estado.status == "pausada"
    assert desfecho.relatorio is not None
    texto = desfecho.relatorio.read_text(encoding="utf-8")
    assert "| Situação | pausada (limite_de_uso): limite de uso na Decisão de" in texto
    assert "usage limit reached/1760000000" in texto  # o `|` do motivo não quebra a tabela
    assert "Rodada pausada: as métricas do motor só existem na Rodada concluída." in texto
    assert "| Feitas | 1 |" in texto and "| Pausas (limite de uso) | 1 |" in texto
    assert refs.ler_referencias(desfecho.diretorio) is None  # referências só na concluída
    with pytest.raises(m.RodadaRecusada, match="pausada"):
        _reusar(area)
    assert not (desfecho.diretorio / "reuso").exists()


def test_registro_fora_do_formato_na_exportacao_deixa_a_rodada_invalida(
    area: dict[str, Path], claude_falso: ClaudeFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Uma tentativa fora do formato numa Decisão concluída, lida só na exportação ao revisor, é divergência: a Rodada
    vira `invalida` (causa `divergencia`) em vez de ficar presa em `rodando` com o mesmo erro a cada `retomar`."""
    claude_falso.passos(*r.roteiro())

    def corrompida(registro: Path) -> list[object]:
        raise RegistroInvalido(f"{registro}/tentativas/1.json fora do formato")

    monkeypatch.setattr(decisoes, "ler_tentativas", corrompida)
    with pytest.raises(m.RodadaDivergente, match="exportação ao revisor"):
        o.rodar(PEDIDO, r.ambiente(area))
    pasta = area["raiz"] / "runs" / ID
    estado = m.ler_estado(pasta)
    assert (estado.status, estado.causa, estado.fase) == ("invalida", "divergencia", "motor")
    assert "relatório não gerado (RegistroInvalido" in (pasta / "rodada.log").read_text(encoding="utf-8")
    with pytest.raises(m.RodadaRecusada, match="inválida"):
        o.retomar(ID, r.ambiente(area))
