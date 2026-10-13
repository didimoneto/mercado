"""Amostra estratificada dos trades do Treino para o revisor (PRD `revisor` RF-01; techspec `revisor/amostra.py`).

`escolher(fechados, cfg)` é pura e determinística: ordena os trades **fechados** (`TradeDoTreino`, já únicos pela
chave: `revisor.treino.ler_trades` recusa a repetida) pelo resultado líquido (`pnl_liquido`, em reais: o que pesou na
carteira), desempate pela chave do trade (id da Tese e instrumento, `revisor.treino.chave_do_trade`), e tira

1. os `piores` de menor resultado;
2. dos que sobram, os `melhores` de maior resultado;
3. dos que sobram, `aleatorios` sorteados com `random.Random(semente)` sobre a lista em ordem de chave.

Com menos trades que `piores + melhores + aleatorios`, cada estrato leva o que houver, na ordem acima, sem repetir
trade (com até `piores` trades, todos são "piores"). Padrões em `config/ciclo.yaml` (seção `amostra`: 10, 10, 10,
semente 0).

`gravar_amostra(pasta_rodada, destino, *, ciclo=None)` (seção `amostra` do `CfgCiclo`; `config/ciclo.yaml` sem ele)
só aceita Rodada de Treino (`revisor.treino.ler_treino`: `RodadaForaDoTreino`) e grava, numa troca atômica de
`destino/`:

- `amostra.json` e `amostra.md`: a Rodada, o critério e a lista dos trades escolhidos (estrato, Tese, instrumento,
  resultado, Data de decisão de entrada, onde está a Decisão);
- `trades/<nn>-<estrato>-<instrumento>-<id da Tese>.json`: o trade (`trades.parquet`), a operação nova que o abriu
  (`analista.decisao.OperacaoNova`: Tese, invalidação, prazo...) e as revisões da posição nas Decisões seguintes
  (`revisor.treino.Revisao`);
- `decisoes/<D>/` por Data de decisão de entrada (uma vez por Data, mesmo com vários trades): `decisao.md`,
  `decisao.json` e `notas_lidas.json` da visão do revisor, e `snapshot/` (o Snapshot que o analista leu em D, extraído
  do `snapshot.tar.zst` da Rodada, conferido por `DecisaoTreino.arquivo_snapshot`).
"""

from __future__ import annotations

import random
import re
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

from mercado.analista.chamar import ARQUIVO_DECISAO, ARQUIVO_DECISAO_MD, ARQUIVO_NOTAS_LIDAS
from mercado.analista.decisao import OperacaoNova
from mercado.arquivos import gravacao_atomica, texto_json
from mercado.backtest.trades import Trade
from mercado.revisor.config import CfgAmostra, CfgCiclo, cfg_ciclo_padrao
from mercado.revisor.modelos import ModeloRevisor
from mercado.revisor.treino import DecisaoTreino, Revisao, TradeDoTreino, TreinoGravado, chave_do_trade, ler_treino
from mercado.rodada.compactar import RAIZ_NO_TAR, extrair
from mercado.snapshot import formato as f

Estrato = Literal["pior", "melhor", "aleatorio"]
ARQUIVO_AMOSTRA_JSON = "amostra.json"
ARQUIVO_AMOSTRA_MD = "amostra.md"
PASTA_TRADES = "trades"
PASTA_DECISOES = "decisoes"
_FORA_DO_NOME = re.compile(r"[^\w.-]")


@dataclass(frozen=True)
class Escolhido:
    estrato: Estrato
    ligado: TradeDoTreino


def _chave(x: TradeDoTreino) -> tuple[str, str]:
    return chave_do_trade(x.trade)


def escolher(fechados: Sequence[TradeDoTreino], cfg: CfgAmostra) -> list[Escolhido]:
    """A amostra estratificada (ver o módulo), na ordem: piores (do pior), melhores (do melhor), aleatórios (por
    chave). Os trades chegam únicos pela chave (`revisor.treino.ler_trades`)."""
    ordem = sorted(fechados, key=lambda x: (x.trade.pnl_liquido, _chave(x)))
    piores = ordem[: cfg.piores]
    resto = ordem[cfg.piores :]
    melhores = sorted(resto, key=lambda x: (-x.trade.pnl_liquido, _chave(x)))[: cfg.melhores]
    usados = {_chave(x) for x in melhores}
    sobra = sorted((x for x in resto if _chave(x) not in usados), key=_chave)
    sorteados = random.Random(cfg.semente).sample(sobra, min(cfg.aleatorios, len(sobra)))
    return [
        *(Escolhido("pior", x) for x in piores),
        *(Escolhido("melhor", x) for x in melhores),
        *(Escolhido("aleatorio", x) for x in sorted(sorteados, key=_chave)),
    ]


# --- modelos gravados -----------------------------------------------------------------------------------------------


class TradeDaAmostra(ModeloRevisor):
    """`trades/<nn>-<estrato>-<instrumento>-<id>.json`."""

    ordem: int
    estrato: Estrato
    decisao: str | None
    """`decisoes/<D>` (relativo à amostra) da Decisão de entrada; None sem Decisão antes da entrada."""
    d: date | None
    operacao: OperacaoNova | None
    revisoes: list[Revisao]
    trade: Trade
    """A linha do `trades.parquet`."""


class ItemAmostra(ModeloRevisor):
    ordem: int
    estrato: Estrato
    id_tese: str
    instrumento: str
    ativo: str
    pnl_liquido: Decimal
    retorno: float | None
    motivo_saida: str | None
    d: date | None
    arquivo: str


class Amostra(ModeloRevisor):
    """`amostra.json`."""

    rodada: str
    versao: str
    split: str
    criterio: str
    piores: int
    melhores: int
    aleatorios: int
    semente: int
    fechados: int
    itens: list[ItemAmostra]


def _criterio(cfg: CfgAmostra) -> str:
    return (
        "trades fechados ordenados pelo resultado líquido (R$; desempate pelo id da Tese e o instrumento): "
        f"os {cfg.piores} piores, dos que sobram os {cfg.melhores} melhores e {cfg.aleatorios} sorteados com a "
        f"semente {cfg.semente}"
    )


def _nome(ordem: int, estrato: str, t: Trade) -> str:
    return f"{ordem:02d}-{estrato}-{_FORA_DO_NOME.sub('_', t.instrumento)}-{_FORA_DO_NOME.sub('_', t.id_tese)}.json"


def _copiar_decisao(registro: DecisaoTreino, destino: Path) -> None:
    """A Decisão de D (visão do revisor) e o Snapshot extraído (conferido por `DecisaoTreino.arquivo_snapshot`)."""
    destino.mkdir(parents=True)
    for nome in (ARQUIVO_DECISAO_MD, ARQUIVO_DECISAO, ARQUIVO_NOTAS_LIDAS):
        if (registro.pasta / nome).is_file():
            shutil.copyfile(registro.pasta / nome, destino / nome)
    extrair(registro.arquivo_snapshot(), destino)


def montar(treino: TreinoGravado, escolhidos: Sequence[Escolhido], cfg: CfgAmostra, destino: Path) -> Amostra:
    """Grava a amostra dos `escolhidos` em `destino` (já criado e vazio) e devolve o índice."""
    itens: list[ItemAmostra] = []
    copiadas: set[date] = set()
    (destino / PASTA_TRADES).mkdir()
    for ordem, item in enumerate(escolhidos, start=1):
        x = item.ligado
        t, d = x.trade, x.d
        pasta = None
        if d is not None:
            pasta = f"{PASTA_DECISOES}/{d.isoformat()}"
            if d not in copiadas:
                _copiar_decisao(treino.decisoes[d], destino / pasta)
                copiadas.add(d)
        nome = _nome(ordem, item.estrato, t)
        registro = TradeDaAmostra(
            ordem=ordem,
            estrato=item.estrato,
            decisao=pasta,
            d=d,
            operacao=x.operacao,
            revisoes=list(x.revisoes),
            trade=t,
        )
        (destino / PASTA_TRADES / nome).write_text(texto_json(registro.model_dump(mode="json")), encoding="utf-8")
        itens.append(
            ItemAmostra(
                ordem=ordem,
                estrato=item.estrato,
                id_tese=t.id_tese,
                instrumento=t.instrumento,
                ativo=t.ativo,
                pnl_liquido=t.pnl_liquido,
                retorno=t.retorno,
                motivo_saida=t.motivo_saida,
                d=d,
                arquivo=f"{PASTA_TRADES}/{nome}",
            )
        )
    config = treino.config
    amostra = Amostra(
        rodada=config.id,
        versao=config.versao,
        split=config.split,
        criterio=_criterio(cfg),
        piores=cfg.piores,
        melhores=cfg.melhores,
        aleatorios=cfg.aleatorios,
        semente=cfg.semente,
        fechados=len(treino.fechados),
        itens=itens,
    )
    (destino / ARQUIVO_AMOSTRA_JSON).write_text(texto_json(amostra.model_dump(mode="json")), encoding="utf-8")
    (destino / ARQUIVO_AMOSTRA_MD).write_text(amostra_md(amostra), encoding="utf-8")
    return amostra


def gravar_amostra(diretorio: Path, destino: Path, *, ciclo: CfgCiclo | None = None) -> Amostra:
    """A amostra da Rodada de Treino em `diretorio` com a seção `amostra` de `ciclo` (`config/ciclo.yaml` sem ele),
    gravada em `destino` (troca atômica; ver o módulo)."""
    cfg = (ciclo if ciclo is not None else cfg_ciclo_padrao()).amostra
    treino = ler_treino(diretorio)
    escolhidos = escolher(treino.fechados, cfg)  # os abertos no fim não entram na amostra
    with gravacao_atomica(destino) as temporario:
        return montar(treino, escolhidos, cfg, temporario)


def amostra_md(a: Amostra) -> str:
    linhas = [
        f"# Amostra do Treino — Rodada {a.rodada}",
        "",
        "Simulação para estudo: nada aqui é recomendação de investimento.",
        "",
        f"Versão {a.versao}, Split {a.split}. {a.fechados} trades fechados; critério: {a.criterio}.",
        "",
        "Cada trade tem `trades/<arquivo>.json` (o trade, a operação nova e as revisões) e a Decisão de entrada em "
        "`decisoes/<D>/` (`decisao.md`, `decisao.json`, `notas_lidas.json` e o Snapshot que o analista leu em "
        f"`{RAIZ_NO_TAR}/`).",
        "",
    ]
    if not a.itens:
        return f.documento([*linhas, "Nenhum trade fechado."])
    tabela = [
        [str(x.ordem), x.estrato, f.texto(x.id_tese), f.texto(x.instrumento), f.texto(x.ativo), f.reais(x.pnl_liquido),
         f.pct_sinal(x.retorno, 2), f.texto(x.motivo_saida), f.data(x.d), x.arquivo]
        for x in a.itens
    ]  # fmt: skip
    cab = ["#", "Estrato", "Tese", "Instrumento", "Ativo", "Resultado (R$)", "Retorno", "Saída", "Decisão", "Arquivo"]
    return f.documento([*linhas, f.tabela(cab, tabela)])
