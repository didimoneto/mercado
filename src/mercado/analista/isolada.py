"""Decisão isolada numa data (`mercado analista decidir`, techspec "Interfaces de Linha de Comando"): uma Decisão real
do analista fora de uma Rodada, para depuração e para conferir uma Versão.

`decidir_isolada(versao_id, d, ...)`:

1. carrega a Versão (congelada: confere a pasta contra a tag e o Vault contra o `vault_commit`; rascunho: aviso);
2. materializa o Vault em D (`vault.materializar`, em cache) e cria o workspace (`analista.workspace`) na pasta da
   Decisão (`runs/decisoes/<versão>/<D>-<n>/ws/`, ou `destino/ws/`);
3. abre `BaseEm(D)`: a Conta (nova, com as Regras da Versão, ou a Conta persistida de um Paper trading/Rodada no
   fechamento de D, com as mesmas Regras), o Snapshot em `ws/snapshot/` com o schema da Versão e o contexto de
   validação de D pela visão do motor no pregão (`PainelPIT`: Universo, último fechamento, séries vivas, marcação);
4. passa o scanner de vazamento (datas conhecidas em D e notas ocultas do Vault em D); vazamento → nenhuma chamada;
5. chama o analista (`analista.chamar.decidir`) e grava o registro na pasta da Decisão (com o código no
   `resultado.json`).

A pasta da Decisão leva também `vazamento.json` (as ocorrências; vazia = limpo) e `contexto.json` (Versão, Conta,
cópia do Vault, avisos). A base fica aberta só no passo 3 (a chamada pode levar 20 min).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import NamedTuple

from mercado.analista.chamar import TIMEOUT_DECISAO_S, ResultadoDecisao, decidir
from mercado.analista.conversao import Desanonimizacao
from mercado.analista.regras import ContextoDecisao, Desanonimizador, RegrasDivergentes, contexto_do_pregao
from mercado.analista.versao import (
    VersaoAnalista,
    VersaoInvalida,
    carregar_versao,
    conferir_congelada,
    conferir_vault_da_versao,
)
from mercado.analista.workspace import Workspace, criar_workspace
from mercado.arquivos import gravar_atomico, texto_json
from mercado.backtest.avanco import ler_conta_e_ordens
from mercado.backtest.painel import ATIVO_REFERENCIA, painel_da_base, painel_da_conta
from mercado.backtest.persistencia import Codigo
from mercado.config import COPIAS_VAULT_PADRAO, DECISOES_PADRAO, VAULT_PADRAO, VERSOES_PADRAO, Config, carregar_config
from mercado.llm.claude import ExecutorClaude
from mercado.pit.base_em import BaseEm
from mercado.regras.calendario import calendario_da_base
from mercado.snapshot.conta import ContaView
from mercado.snapshot.gerar import SCHEMA_SNAPSHOT
from mercado.snapshot.isolado import visao_da_conta_persistida
from mercado.snapshot.leitura import pregoes_ate
from mercado.snapshot.modo import NOMEADO, Modo, SnapshotDeD
from mercado.snapshot.vazamento import Ocorrencia
from mercado.vault.materializar import materializar, termos_ocultos


class ContaIncompativel(RegrasDivergentes):
    """A Conta persistida foi criada com outras Regras de risco que as da Versão."""


@dataclass(frozen=True)
class ResultadoIsolada:
    destino: Path
    versao: VersaoAnalista
    resultado: ResultadoDecisao | None
    """Nulo quando o scanner achou vazamento (o analista não foi chamado)."""
    ocorrencias: tuple[Ocorrencia, ...]
    avisos: tuple[str, ...]


def pasta_da_decisao(raiz: Path, versao_id: str, d: date) -> Path:
    """A próxima pasta livre `raiz/<versão>/<D>-<nn>/` (uma Decisão isolada nunca sobrescreve outra)."""
    base = raiz / versao_id
    n = 1
    while (base / f"{d.isoformat()}-{n:02d}").exists():
        n += 1
    return base / f"{d.isoformat()}-{n:02d}"


class ContextoDeD(NamedTuple):
    ctx: ContextoDecisao
    snapshot: SnapshotDeD
    """O Snapshot de D gravado em `ws/snapshot/`, com o scanner, o rótulo de D e o mapa do modo dele
    (`snapshot.modo`)."""
    aviso: str | None
    """O aviso de base não apta (só com `permitir_nao_apta`)."""

    def desanonimizador(self) -> Desanonimizador | None:
        """O `regras.Desanonimizador` de D (nulo no nomeado: a Decisão já vem nos ativos e preços reais)."""
        return self.snapshot.com_mapa(Desanonimizacao)


def contexto_de_d(
    d: date,
    ws: Workspace,
    versao: VersaoAnalista,
    *,
    conta: Path | None,
    cfg_dados: Config,
    permitir_nao_apta: bool,
    modo: Modo = NOMEADO,
) -> ContextoDeD:
    """O Snapshot de D em `ws/snapshot/` no `modo` (`snapshot.modo`: o scanner e o mapa de D vêm com ele), o
    contexto de validação de D e o aviso de base não apta (se houver), com a base aberta só aqui. O contexto de
    validação é sempre o real: no anonimizado, a Decisão é desanonimizada antes das regras."""
    cfg = versao.cfg()
    calendario = calendario_da_base(cfg_dados.parquet_dir)
    with BaseEm(d, cfg=cfg_dados, permitir_nao_apta=permitir_nao_apta) as base:
        aviso = None if base.motivo_nao_apta is None else f"{base.motivo_nao_apta}; Decisão só para exploração"
        pregoes = pregoes_ate(base)
        if conta is None:
            visao: ContaView = ContaView.vazia(d, cfg)
            painel = painel_da_base(base, d, fim=d, extras=[ATIVO_REFERENCIA], calendario=calendario)
        else:
            estado, ordens = ler_conta_e_ordens(conta)  # uma leitura só: a visão e o painel da mesma cópia
            visao = visao_da_conta_persistida(estado, ordens, conta, d, pregoes)
            painel = painel_da_conta(base, estado.motor, d, calendario)
        snapshot = modo.gerar(d, base, visao, versao.dados.schema_snapshot, ws.snapshot)
    try:
        ctx = contexto_do_pregao(painel.em(d), visao, cfg)
    except RegrasDivergentes as erro:
        raise ContaIncompativel(f"a Conta {conta} não usa as Regras de risco da Versão {versao.id}: {erro}") from erro
    return ContextoDeD(ctx, snapshot, aviso)


def decidir_isolada(
    versao_id: str,
    d: date,
    *,
    versoes: Path = VERSOES_PADRAO,
    vault: Path = VAULT_PADRAO,
    destino: Path | None = None,
    raiz_decisoes: Path = DECISOES_PADRAO,
    copias: Path = COPIAS_VAULT_PADRAO,
    conta: Path | None = None,
    permitir_nao_apta: bool = False,
    cfg_dados: Config | None = None,
    executor: ExecutorClaude | None = None,
    repo: Path | None = None,
    timeout_s: float = TIMEOUT_DECISAO_S,
) -> ResultadoIsolada:
    """Uma Decisão isolada em `d` com a Versão `versao_id` (ver o módulo). Levanta `VersaoInvalida`,
    `VersaoAlterada`, `VaultDivergente`, `BaseNaoApta`, `DataNaoEPregao`, `CalendarioIndisponivel`, `PregaoAusente`,
    `SemPregoes` (D fora da base), `ContaForaDeD`, `ContaIncompativel`,
    `FileExistsError` (destino com conteúdo) e os erros do Snapshot e do Vault; os desfechos do analista voltam no
    `ResultadoDecisao` (nunca exceção)."""
    versao = carregar_versao(versao_id, versoes)
    avisos: list[str] = []
    if versao.congelada:
        conferir_congelada(versao)
        conferir_vault_da_versao(versao, vault)
    else:
        avisos.append(f"Versão {versao.id} é rascunho (não congelada): Decisão só para depuração")
    if versao.dados.schema_snapshot != SCHEMA_SNAPSHOT:
        raise VersaoInvalida(f"Versão {versao.id} pede o schema do Snapshot {versao.dados.schema_snapshot}")
    cfg_dados = cfg_dados if cfg_dados is not None else carregar_config()
    copia = materializar(vault, d, destino=copias, calendario=calendario_da_base(cfg_dados.parquet_dir))
    ocultas = termos_ocultos(vault, d)
    pasta = destino if destino is not None else pasta_da_decisao(raiz_decisoes, versao.id, d)
    if pasta.exists() and any(pasta.iterdir()):
        raise FileExistsError(f"a pasta da Decisão {pasta} já existe e não está vazia")
    ws = criar_workspace(pasta / "ws", copia)
    contexto_d = contexto_de_d(d, ws, versao, conta=conta, cfg_dados=cfg_dados, permitir_nao_apta=permitir_nao_apta)
    if contexto_d.aviso is not None:
        avisos.append(contexto_d.aviso)
    ocorrencias = tuple(contexto_d.snapshot.escanear(ws.snapshot, notas_ocultas=ocultas))
    gravar_atomico(pasta / "vazamento.json", texto_json([asdict(o) for o in ocorrencias]))
    contexto = {
        "d": d.isoformat(),
        "versao": versao.id,
        "versao_congelada": versao.congelada,
        "conta": None if conta is None else str(conta),
        "copia_vault": str(copia),
        "schema_snapshot": versao.dados.schema_snapshot,
        "avisos": avisos,
    }
    gravar_atomico(pasta / "contexto.json", texto_json(contexto))
    if ocorrencias:
        return ResultadoIsolada(pasta, versao, None, ocorrencias, tuple(avisos))
    resultado = decidir(
        versao,
        ws,
        contexto_d.ctx,
        registro=pasta,
        rotulo_data=contexto_d.snapshot.rotulo_d,
        anon=contexto_d.desanonimizador(),
        executor=executor,
        timeout_s=timeout_s,
        repo=repo,
        codigo=Codigo.atual(),
    )
    return ResultadoIsolada(pasta, versao, resultado, (), tuple(avisos))
