"""Snapshot isolado de uma Data de decisão (`mercado analista snapshot`), fora de uma Rodada.

`snapshot_isolado(d, destino, vault=..., ...)` abre `BaseEm(d)`, monta a `ContaView` (a Conta nova da configuração do
backtest ou a Conta persistida de um Paper trading/Rodada no fechamento de D, com o texto das Teses das Ordens de
abertura), gera o Snapshot e passa o scanner de vazamento com as datas conhecidas em D calculadas pela consulta
independente (`snapshot.conhecidas`) e os nomes das notas do Vault ocultas em D. Devolve o
manifesto e as ocorrências (vazia = limpo); o chamador decide o que fazer com um vazamento (a CLI sai com 1).

Com `semente` (modo anonimizado, PRD F2): o Snapshot anonimizado (`snapshot.anonimizar`, códigos de todo ticker de
Universo até D pela semente), o scanner do anonimizado (nenhuma data absoluta, ticker ou denominação real; notas
ocultas da cópia sem Casos) e o `MapaAnonimo` de D em `<destino>.anonimizacao.json`, ao lado da pasta (nunca dentro).

As notas ocultas são uma garantia de integridade (ADR 0008/0009): um Vault que não pode ser lido é erro
(`OSError`, `NomeDuplicado`), nunca um aviso. Sem Vault só com `vault=None` explícito (a CLI exige `--sem-vault`), e o
resultado diz que o scanner rodou sem notas ocultas (`ResultadoSnapshot.notas_conferidas`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from mercado.backtest.avanco import EstadoConta, ler_conta_e_ordens
from mercado.backtest.config import carregar_cfg_backtest
from mercado.backtest.conta import Conta
from mercado.backtest.estado import EstadoInvalido
from mercado.backtest.ordens import LeituraOrdens, Ordem
from mercado.config import Config, carregar_config
from mercado.pit.base_em import BaseEm
from mercado.snapshot.anonimizar import tickers_de_universo
from mercado.snapshot.conta import ContaView, conta_view
from mercado.snapshot.gerar import SCHEMA_SNAPSHOT
from mercado.snapshot.leitura import pregoes_ate
from mercado.snapshot.manifesto import Manifesto
from mercado.snapshot.modo import modo_de
from mercado.snapshot.vazamento import Ocorrencia
from mercado.vault.materializar import termos_ocultos


class ContaForaDeD(ValueError):
    """A Conta persistida não está no fechamento de D."""


@dataclass(frozen=True)
class ResultadoSnapshot:
    destino: Path
    manifesto: Manifesto
    ocorrencias: tuple[Ocorrencia, ...]
    avisos: tuple[str, ...]
    notas_conferidas: bool
    """O scanner procurou as notas ocultas de um Vault (falso só com `vault=None`)."""
    mapa: Path | None = None
    """O `anonimizacao.json` do modo anonimizado (ao lado do destino; nulo no nomeado)."""


INICIO_DOS_CODIGOS = date(1990, 1, 1)
"""O Snapshot isolado anonimizado dá código a todo ticker de Universo desde aqui até D (a Conta pode ter posições em
ativos de Universos antigos)."""


def arquivo_do_mapa(destino: Path) -> Path:
    """Onde o Snapshot isolado anonimizado grava o mapa de D: ao lado da pasta, nunca dentro."""
    return destino.with_name(f"{destino.name}.anonimizacao.json")


def teses_de_abertura(ordens: Iterable[Ordem], conta: Conta) -> dict[str, str]:
    """O texto da Tese de cada posição e estrutura aberta da `conta`: o da última Ordem `abrir` da Tese decidida
    antes da abertura (a execução é no pregão seguinte ao da Decisão). Tese sem Ordem fica de fora."""
    aberturas: Mapping[str, date] = {
        **{p.id_tese: p.aberta_em for p in conta.posicoes.values()},
        **{e.id_tese: e.aberta_em for e in conta.estruturas.values()},
    }
    teses: dict[str, str] = {}
    for o in ordens:
        aberta_em = aberturas.get(o.id_tese)
        if o.acao == "abrir" and aberta_em is not None and o.data_decisao < aberta_em:
            teses[o.id_tese] = o.tese
    return teses


def conta_persistida(diretorio: Path, d: date, pregoes: tuple[date, ...]) -> ContaView:
    """A `ContaView` da Conta persistida em `diretorio` (`backtest.avanco`), que precisa estar no fechamento de `d`,
    com as Teses das Ordens de abertura (`ordens.jsonl`, lido da mesma cópia da Conta que o estado)."""
    estado, ordens = ler_conta_e_ordens(diretorio)
    return visao_da_conta_persistida(estado, ordens, diretorio, d, pregoes)


def visao_da_conta_persistida(
    estado: EstadoConta, ordens: LeituraOrdens, diretorio: Path, d: date, pregoes: tuple[date, ...]
) -> ContaView:
    """`conta_persistida` sobre o estado e as Ordens já lidos (`ler_conta_e_ordens(diretorio)`), para quem também
    usa o estado (o painel da Conta) e não deve ler a Conta duas vezes.

    Uma linha inválida no `ordens.jsonl` levanta `EstadoInvalido`: o avanço só grava Ordens validadas, então ela é
    Conta corrompida, e calar a linha faria a posição dela aparecer sem Tese (`Tese: n/d`) sem aviso."""
    if ordens.invalidas:
        linhas = "; ".join(f"linha {o.linha}: {o.motivo}" for o in ordens.invalidas)
        raise EstadoInvalido(f"a Conta em {diretorio} tem Ordens inválidas no ordens.jsonl ({linhas})")
    motor = estado.motor
    if motor.ultimo_fechamento != d:
        quando = "nenhum pregão" if motor.ultimo_fechamento is None else motor.ultimo_fechamento.isoformat()
        raise ContaForaDeD(f"a Conta em {diretorio} está no fechamento de {quando}, não de {d.isoformat()}")
    teses = teses_de_abertura(ordens.ordens, motor.conta)
    return conta_view(motor.conta, d, motor.precos_fechamento, motor.cfg, pregoes=pregoes, teses=teses)


def snapshot_isolado(
    d: date,
    destino: Path,
    *,
    vault: Path | None,
    cfg: Config | None = None,
    conta: Path | None = None,
    permitir_nao_apta: bool = False,
    semente: int | None = None,
) -> ResultadoSnapshot:
    """Gera o Snapshot de `d` em `destino` e passa o scanner (ver o módulo). `vault=None` (explícito) pula as notas
    ocultas; um Vault ilegível levanta o erro da leitura (`OSError`, `vault.nota.NomeDuplicado`). `semente`: modo
    anonimizado."""
    avisos: list[str] = []
    with BaseEm(d, cfg=cfg if cfg is not None else carregar_config(), permitir_nao_apta=permitir_nao_apta) as base:
        if base.motivo_nao_apta is not None:
            avisos.append(f"{base.motivo_nao_apta}; Snapshot só para exploração")
        pregoes = pregoes_ate(base)
        visao = ContaView.vazia(d, carregar_cfg_backtest()) if conta is None else conta_persistida(conta, d, pregoes)
        modo = modo_de(semente, tickers_de_universo(base, INICIO_DOS_CODIGOS))
        ocultas = termos_ocultos(vault, d, copia=modo.copia) if vault is not None else frozenset[str]()
        snapshot = modo.gerar(d, base, visao, SCHEMA_SNAPSHOT, destino)
    mapa = snapshot.gravar_mapa(arquivo_do_mapa(destino))
    ocorrencias = snapshot.escanear(destino, notas_ocultas=ocultas)
    return ResultadoSnapshot(destino, snapshot.manifesto, tuple(ocorrencias), tuple(avisos), vault is not None, mapa)
