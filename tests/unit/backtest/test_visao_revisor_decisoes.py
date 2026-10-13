"""Decisões do analista na visão do revisor por Split (RF-25, ADR 0002): no Treino, os agregados e, por Data, a
Decisão (bruta e em markdown), as notas lidas e a referência ao Snapshot; na Validação, só os agregados; no Teste,
nada. Lista de permissões: o resto do registro (tentativas, uso, Ordens, logs, o Snapshot) nunca chega ao revisor."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pytest
from pydantic import BaseModel

from mercado.analista import chamar
from mercado.backtest.relatorio.revisor import (
    ARQUIVO_AGREGADOS,
    ARQUIVO_REFERENCIA_SNAPSHOT,
    DIR_DECISOES,
    DIR_REVISOR,
    VISIBILIDADE,
    DecisaoParaRevisor,
    gravar_decisoes_revisor,
    gravar_visao_revisor,
)
from mercado.backtest.splits import NOMES_SPLIT, NomeSplit

D1, D2 = date(2012, 1, 5), date(2012, 1, 19)
REGISTRO = (
    "decisao.json", "decisao.md", "notas_lidas.json", "resultado.json", "uso.json", "ordens.jsonl",
    "snapshot.tar.zst", "vazamento.json", "tentativas/1.json", "log/1.jsonl",
)  # fmt: skip


class _Agregados(BaseModel):
    """Um modelo qualquer no lugar de `rodada.decisoes.AgregadosDecisoes` (`backtest/` não importa `rodada`)."""

    validade: dict[str, int]
    taxa: float


class _Referencia(BaseModel):
    d: date
    sha256: str


AGREGADOS = _Agregados(validade={"total": 2, "feitas": 2}, taxa=1.0)


@pytest.fixture
def rodada(tmp_path: Path) -> tuple[Path, list[DecisaoParaRevisor]]:
    backtest = tmp_path / "backtest"
    backtest.mkdir()
    for nome in ("metricas.json", "trades.parquet", "execucoes.parquet"):
        (backtest / nome).write_text(f"conteúdo de {nome}", encoding="utf-8")
    decisoes = []
    for d in (D1, D2):
        registro = tmp_path / "decisoes" / d.isoformat()
        for nome in REGISTRO:
            if d == D2 and nome in ("decisao.json", "ordens.jsonl"):
                continue  # D2: sem novas posições, sem Decisão válida
            (registro / nome).parent.mkdir(parents=True, exist_ok=True)
            (registro / nome).write_text(f"{nome} de {d}", encoding="utf-8")
        decisoes.append(DecisaoParaRevisor(d, registro, _Referencia(d=d, sha256="ab" * 32)))
    return backtest, decisoes


def _gravar(backtest: Path, decisoes: list[DecisaoParaRevisor], split: NomeSplit) -> Path | None:
    gravar_visao_revisor(backtest, split)
    return gravar_decisoes_revisor(backtest, split, decisoes, AGREGADOS)


def _tudo(destino: Path) -> set[str]:
    return {str(p.relative_to(destino)) for p in destino.rglob("*") if p.is_file()}


def test_treino_ve_decisao_markdown_notas_e_referencia_do_snapshot(rodada: tuple[Path, list[DecisaoParaRevisor]]):
    backtest, decisoes = rodada
    destino = _gravar(backtest, decisoes, "treino")
    assert destino == backtest / DIR_REVISOR
    assert _tudo(destino) == {
        "metricas.json", "trades.parquet", ARQUIVO_AGREGADOS,
        f"decisoes/{D1}/decisao.json", f"decisoes/{D1}/decisao.md", f"decisoes/{D1}/notas_lidas.json",
        f"decisoes/{D1}/{ARQUIVO_REFERENCIA_SNAPSHOT}",
        f"decisoes/{D2}/decisao.md", f"decisoes/{D2}/notas_lidas.json", f"decisoes/{D2}/{ARQUIVO_REFERENCIA_SNAPSHOT}",
    }  # fmt: skip
    assert (destino / DIR_DECISOES / D1.isoformat() / "decisao.md").read_text(encoding="utf-8") == f"decisao.md de {D1}"
    referencia = json.loads((destino / DIR_DECISOES / D1.isoformat() / ARQUIVO_REFERENCIA_SNAPSHOT).read_text())
    assert referencia == {"d": D1.isoformat(), "sha256": "ab" * 32}  # a referência, nunca o Snapshot
    assert json.loads((destino / ARQUIVO_AGREGADOS).read_text(encoding="utf-8")) == AGREGADOS.model_dump()


def test_validacao_ve_so_agregados_sem_nenhuma_decisao_individual(rodada: tuple[Path, list[DecisaoParaRevisor]]):
    backtest, decisoes = rodada
    destino = _gravar(backtest, decisoes, "validacao")
    assert destino is not None
    assert _tudo(destino) == {"metricas.json", ARQUIVO_AGREGADOS}
    assert not any("decis" in p.name and p.name != ARQUIVO_AGREGADOS for p in destino.rglob("*"))
    texto = "".join(p.read_text(encoding="utf-8") for p in destino.rglob("*") if p.is_file())
    assert D1.isoformat() not in texto and D2.isoformat() not in texto  # nenhuma Data de decisão
    assert not (destino / DIR_DECISOES).exists()


def test_teste_nao_tem_visao_nem_das_decisoes(rodada: tuple[Path, list[DecisaoParaRevisor]]):
    backtest, decisoes = rodada
    assert _gravar(backtest, decisoes, "teste") is None
    assert not (backtest / DIR_REVISOR).exists()


def test_regravar_apaga_as_decisoes_anteriores(rodada: tuple[Path, list[DecisaoParaRevisor]]):
    backtest, decisoes = rodada
    _gravar(backtest, decisoes, "treino")
    destino = _gravar(backtest, decisoes[:1], "treino")
    assert destino is not None and sorted(p.name for p in (destino / DIR_DECISOES).iterdir()) == [D1.isoformat()]
    # só a parte das Decisões, sobre a visão do motor que já está lá (a do Split da Rodada)
    gravar_decisoes_revisor(backtest, "validacao", decisoes, AGREGADOS)
    assert not (destino / DIR_DECISOES).exists() and (destino / ARQUIVO_AGREGADOS).is_file()


def test_sem_a_visao_do_motor_recusa(rodada: tuple[Path, list[DecisaoParaRevisor]]):
    backtest, decisoes = rodada
    with pytest.raises(FileNotFoundError, match="gravar_visao_revisor"):
        gravar_decisoes_revisor(backtest, "treino", decisoes, AGREGADOS)
    with pytest.raises(ValueError, match="Split desconhecido"):
        gravar_decisoes_revisor(backtest, "paper", decisoes, AGREGADOS)  # type: ignore[arg-type]


def test_lista_de_permissoes_das_decisoes_usa_os_nomes_do_registro():
    assert set(VISIBILIDADE) == set(NOMES_SPLIT)
    assert VISIBILIDADE["treino"].decisoes == (
        chamar.ARQUIVO_DECISAO,
        chamar.ARQUIVO_DECISAO_MD,
        chamar.ARQUIVO_NOTAS_LIDAS,
    )
    assert VISIBILIDADE["validacao"].decisoes == VISIBILIDADE["teste"].decisoes == ()
    assert (VISIBILIDADE["treino"].agregados, VISIBILIDADE["validacao"].agregados) == (True, True)
    assert not VISIBILIDADE["teste"].agregados


def test_data_repetida_e_recusada_sem_mexer_na_visao(rodada: tuple[Path, list[DecisaoParaRevisor]]):
    backtest, decisoes = rodada
    _gravar(backtest, decisoes, "treino")
    antes = _tudo(backtest / DIR_REVISOR)
    with pytest.raises(ValueError, match=f"repetidas.*{D1}"):
        gravar_decisoes_revisor(backtest, "treino", [*decisoes, decisoes[0]], AGREGADOS)
    assert _tudo(backtest / DIR_REVISOR) == antes


def test_erro_no_meio_deixa_a_visao_como_estava(
    rodada: tuple[Path, list[DecisaoParaRevisor]], monkeypatch: pytest.MonkeyPatch
):
    """A parte das Decisões é gravada numa troca atômica do `revisor/`: um erro na cópia de uma Decisão não deixa a
    visão pela metade (sem agregados, com só parte das Datas)."""
    backtest, decisoes = rodada
    destino = _gravar(backtest, decisoes, "treino")
    assert destino is not None
    antes = {nome: (destino / nome).read_bytes() for nome in _tudo(destino)}
    copiar = shutil.copyfile

    def falhar_na_segunda(origem: Path, alvo: Path, **opcoes: bool) -> Path:
        if D2.isoformat() in Path(origem).parts and DIR_REVISOR not in Path(origem).parts:  # do registro, não da cópia
            raise OSError("disco cheio")
        return copiar(origem, alvo, **opcoes)

    monkeypatch.setattr(shutil, "copyfile", falhar_na_segunda)
    with pytest.raises(OSError, match="disco cheio"):
        gravar_decisoes_revisor(backtest, "treino", decisoes, _Agregados(validade={"total": 9}, taxa=0.5))
    monkeypatch.undo()
    assert {nome: (destino / nome).read_bytes() for nome in _tudo(destino)} == antes
    assert not [p for p in backtest.iterdir() if p.name.startswith(".")]  # nenhuma sobra da troca
