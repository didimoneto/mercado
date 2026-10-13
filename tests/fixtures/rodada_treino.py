"""Rodada de Treino gravada para o revisor (PRD `revisor`, Tarefa 2.0): a Rodada amostrada do Treino na base sintética
(`fixtures.rodada_analista`), decidida pelo Claude falso com um roteiro de vários trades de resultado conhecido.

Preços do brinquedo (fechamento no pregão i; `tests/fixtures/mercado_brinquedo/LEIAME.md`): PETR4 20,00 + 0,05·i,
VALE3 40,00 − 0,04·i, BBDC4 30,00 + 0,10·i (desdobramento 1:2 no pregão 40), OGXP3 5,00 − 0,02·i (até o pregão 25),
BOVA11 60,00 + 0,10·i; máxima = max(abertura, fechamento) + 0,20, mínima = min(...) − 0,20. As Datas de decisão são
`DATAS` = pregões 3, 13, 23, 33, 43 e 53. O roteiro (`ROTEIRO`: Data → revisões e operações novas; toda posição aberta
recebe uma revisão por Decisão, como o schema exige):

| # | Data (pregão) | Ativo | Convicção | Stop / alvo / prazo | Desfecho no motor |
|---|---|---|---|---|---|
| 1 | 3 | PETR4 | 4 | 19,00 / 21,00 / 500 | alvo no pregão 16 (máxima 21,03): ganho |
| 2 | 3 | VALE3 | 2 | 39,00 / 45,00 / 5 | prazo (entra no 4; sai no leilão do 9): perda |
| 3 | 3 | OGXP3 | 1 | 4,50 / 6,00 / 500 | stop **afrouxado** para 4,35 no pregão 13; stop no 23 (mínima 4,34): perda |
| 4 | 13 | BBDC4 | 5 | 28,00 / 40,00 / 500 | fechada no pregão 43 (sai no leilão do 44): ganho |
| 5 | 13 | BOVA11 | 3 | 55,00 / 70,00 / 8 | prazo (entra no 14; sai no leilão do 22): ganho |
| 6 | 23 | PETR4 | 5 | 21,05 / 23,00 / 500 | stop no pregão de entrada (24; mínima 21,00): perda, day trade |
| 7 | 33 | VALE3 | 3 | 38,00 / 40,00 / 500 | stop no pregão 45 (mínima 37,99): perda |
| 8 | 43 | PETR4 | 2 | 20,00 / 22,40 / 500 | alvo no pregão de entrada (44; máxima 22,43): ganho, day trade |
| 9 | 43 | BOVA11 | 4 | 63,50 / 80,00 / 500 | stop **afrouxado** p/ 63,00 no pregão 53 sem romper 63,50: aberta no fim |

Oito trades fechados (quatro ganhos: 1, 4, 5, 8; quatro perdas: 2, 3, 6, 7) e um aberto. Motivos: alvo 2, stop 3,
prazo 2, fechamento 1; alvo antes do stop: 2 de 5. Convicção 1: [3]; 2: [2, 8]; 3: [5, 7]; 4: [1] (+ a 9 aberta);
5: [4, 6]. Prazo planejado ≤ 20 pregões: [2, 5]; > 60: o resto. Setor (FCA da base): PETR4 "Petróleo, Gás e
Biocombustíveis", VALE3 "Extração Mineral", BBDC4 "Intermediários Financeiros"; OGXP3 e BOVA11 sem setor. Regimes em
todas as Datas: IBOV acima da média de 200 pregões (alta), volatilidade de 21 pregões abaixo de 15% a.a. (baixa) e
Selic em queda (cortes do Copom em 31/08/2011, ..., 18/01/2012). Stop afrouxado: OGXP3 (3) rompe o stop original
depois do afrouxamento (a invalidação ocorreu e a posição seguiu); BOVA11 (9) é afrouxado preventivamente (o stop
original apertado deixa a quantidade presa no teto por ativo, e a perda até o novo stop cabe no risco da convicção).

Desvio da subtarefa 2.1 ("via `--reusar-decisoes`"): a Rodada é gravada direto pelo Claude falso, que já é
determinístico; o reuso byte a byte é testado no PRD 4 (`memory/task_2.md`).

A Rodada é feita uma vez por módulo de teste (`rodada_treino_gravada`, ~10 s) e lida por todos os testes dele.
"""

from __future__ import annotations

import json
import shlex
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fakes.claude_fake import VARIAVEL_ROTEIRO
from fixtures import rodada_analista as r
from fixtures.rodada_analista import DATAS, PEDIDO, passo

from mercado.analista.conversao import id_tese_nova as tese
from mercado.config import VARIAVEL_CLAUDE_BIN
from mercado.rodada import orquestrador as o

ID = "v001-treino-amostrada-1"
CLAUDE_FAKE = Path(__file__).resolve().parents[1] / "fakes" / "claude_fake.py"


def nova(ativo: str, conviccao: int, stop: float, alvo: float, prazo: int) -> dict[str, Any]:
    return {
        "instrumento": "acao", "ativo": ativo, "series": [], "stop": stop, "alvo": alvo,
        "referencia_gatilho": "objeto", "conviccao": conviccao, "prazo_pregoes": prazo,
        "tese": f"tese de {ativo} (convicção {conviccao})", "invalidacao": f"{ativo} fechar abaixo de {stop:.2f}",
    }  # fmt: skip


def manter(id_tese: str) -> dict[str, Any]:
    return {"id_posicao": id_tese, "acao": "manter", "justificativa": "tese de pé"}


D0, D1, D2, D3, D4, D5 = DATAS
T1, T2, T3 = tese(D0, 1, "PETR4"), tese(D0, 2, "VALE3"), tese(D0, 3, "OGXP3")
T4, T5 = tese(D1, 1, "BBDC4"), tese(D1, 2, "BOVA11")
T6 = tese(D2, 1, "PETR4")
T7 = tese(D3, 1, "VALE3")
T8, T9 = tese(D4, 1, "PETR4"), tese(D4, 2, "BOVA11")
GANHOS = (T1, T4, T5, T8)
PERDAS = (T2, T3, T6, T7)
FECHADOS = (T1, T2, T3, T4, T5, T6, T7, T8)
ABERTOS = (T9,)
STOP_AFROUXADO = (D1, T3, 4.5, 4.35)
"""A revisão que afrouxa o stop de OGXP3, que o preço rompe depois (Data, Tese, stop vigente, novo stop)."""
STOP_AFROUXADO_PREVENTIVO = (D5, T9, 63.5, 63.0)
"""A revisão que afrouxa o stop de BOVA11 sem o preço chegar ao stop original (Data, Tese, stop vigente, novo stop)."""

ROTEIRO: dict[date, tuple[list[dict[str, Any]], list[dict[str, Any]]]] = {
    D0: ([], [nova("PETR4", 4, 19.0, 21.0, 500), nova("VALE3", 2, 39.0, 45.0, 5), nova("OGXP3", 1, 4.5, 6.0, 500)]),
    D1: (
        [manter(T1), {"id_posicao": T3, "acao": "ajustar", "novo_stop": 4.35, "justificativa": "dar espaço à tese"}],
        [nova("BBDC4", 5, 28.0, 40.0, 500), nova("BOVA11", 3, 55.0, 70.0, 8)],
    ),
    D2: ([manter(T4)], [nova("PETR4", 5, 21.05, 23.0, 500)]),
    D3: ([manter(T4)], [nova("VALE3", 3, 38.0, 40.0, 500)]),
    D4: (
        [{"id_posicao": T4, "acao": "fechar", "justificativa": "realizar"}, manter(T7)],
        [nova("PETR4", 2, 20.0, 22.4, 500), nova("BOVA11", 4, 63.5, 80.0, 500)],
    ),
    D5: ([{"id_posicao": T9, "acao": "ajustar", "novo_stop": 63.0, "justificativa": "dar espaço à tese"}], []),
}


def passos() -> list[dict[str, Any]]:
    """O roteiro do Claude falso: uma Decisão válida por Data."""
    return [passo(d, json=r.decisao(revisao=revisao, novas=novas)) for d, (revisao, novas) in ROTEIRO.items()]


@dataclass(frozen=True)
class RodadaTreino:
    """A Rodada gravada: a pasta, a área (`dados/`, `repo/`) e a configuração da base."""

    diretorio: Path
    area: dict[str, Path]
    desfecho: o.DesfechoRodada


def gravar(tmp: Path, monkeypatch: pytest.MonkeyPatch) -> RodadaTreino:
    """Prepara a área em `tmp` e roda a Rodada amostrada do Treino da v001 com o roteiro (concluída)."""
    area = r.preparar(tmp, monkeypatch)
    roteiro = tmp / "_claude_falso" / "roteiro.json"
    roteiro.parent.mkdir()
    roteiro.write_text(json.dumps({"passos": passos()}, ensure_ascii=False), encoding="utf-8")
    # O Claude falso explícito: num fixture de módulo, o autouse do conftest (por função) ainda não valeu.
    monkeypatch.setenv(VARIAVEL_CLAUDE_BIN, shlex.join([sys.executable, str(CLAUDE_FAKE)]))
    monkeypatch.setenv(VARIAVEL_ROTEIRO, str(roteiro))
    desfecho = o.rodar(PEDIDO, r.ambiente(area))
    assert desfecho.estado.status == "concluida", desfecho.estado.motivo
    return RodadaTreino(desfecho.diretorio, area, desfecho)


@pytest.fixture(scope="module")
def rodada_treino_gravada(tmp_path_factory: pytest.TempPathFactory) -> Iterator[RodadaTreino]:
    """A Rodada de Treino gravada, uma vez por módulo (a variável `MERCADO_DATA` fica apontando para a base dela
    durante o módulo)."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        yield gravar(tmp_path_factory.mktemp("rodada_treino"), monkeypatch)
