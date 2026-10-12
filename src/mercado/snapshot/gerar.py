"""Gerador do Snapshot nomeado (RF-01 a RF-05): uma pasta de markdown determinística derivada só de `BaseEm(D)` e da
`ContaView` em D.

`gerar_snapshot(d, base, conta, schema, destino)` lê a base (`snapshot.leitura`), renderiza o `resumo.md`
(`snapshot.resumo`) e os detalhes `macro.md`, `carteira.md`, `eventos.md` e `ativos/<TICKER>.md` (Universo, objetos
de opções e posições abertas; `snapshot.detalhes`) e `opcoes/<OBJETO>.md` (cada objeto de opções do Universo, com ou
sem séries líquidas; `snapshot.opcoes_md`), confere o orçamento de tamanho e grava tudo com o `manifesto.json`
(`snapshot.manifesto`) em `destino` (pasta nova ou vazia).

**Ponto-no-tempo por construção**: toda leitura é da `base` (que só vê o liberado até D) e nada vem do relógio do
sistema. Nenhum dado da carga (id, data da carga, último pregão da base) entra no Snapshot: só D. Datas posteriores a
D só aparecem quando são informação conhecida em D (vencimento de série já negociada; data-com, data-ex ou pagamento
de provento já anunciado; data citada no texto de um Evento entregue até D); o scanner de vazamento as aceita só nos
locais delas, pela consulta independente de `snapshot.conhecidas` (o manifesto não lista nenhuma).

**Determinismo**: ordem fixa em todas as listas, formatação de `snapshot.formato`, JSON com chaves fixas. Mesmo D,
mesma base e mesma Conta → mesmos bytes (e mesmo `Manifesto.hash`).

**Orçamento** (techspec, "Modelos de Dados"): `resumo.md` ≤ `ORCAMENTO_RESUMO` tokens aproximados e cada detalhe ≤
`ORCAMENTO_DETALHE`; as listas longas (Eventos, proventos) são cortadas com aviso do que ficou de fora, e um arquivo
que ainda passe do orçamento levanta `OrcamentoExcedido` (nada é gravado).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from mercado.pit.base_em import BaseEm
from mercado.snapshot import formato as f
from mercado.snapshot.conta import ContaView
from mercado.snapshot.detalhes import ativo_md, carteira_md, eventos_md, macro_md
from mercado.snapshot.leitura import Dados, ler
from mercado.snapshot.manifesto import Manifesto, gravar, montar_manifesto
from mercado.snapshot.opcoes_md import opcoes_md
from mercado.snapshot.resumo import resumo_md

SCHEMA_SNAPSHOT = "1"
SCHEMAS_SUPORTADOS = (SCHEMA_SNAPSHOT,)
ARQUIVO_RESUMO = "resumo.md"
ORCAMENTO_RESUMO = 8000
ORCAMENTO_DETALHE = 3000


class OrcamentoExcedido(RuntimeError):
    """Um arquivo do Snapshot passou do orçamento de tokens mesmo depois de cortar as listas longas."""


def _renderizar(dados: Dados, conta: ContaView, schema: str) -> dict[str, str]:
    """Os arquivos do Snapshot (caminho relativo → texto, em ordem), sem o manifesto."""
    arquivos = {
        ARQUIVO_RESUMO: resumo_md(dados, conta, schema),
        "macro.md": macro_md(dados.d, dados.macro),
        "carteira.md": carteira_md(conta),
        "eventos.md": eventos_md(dados.d, dados.pregoes, dados.agenda),
    }
    for ticker in dados.selecao.ativos:
        arquivos[f"ativos/{ticker}.md"] = ativo_md(dados, ticker, conta)
    for objeto in dados.selecao.objetos:
        arquivos[f"opcoes/{objeto}.md"] = opcoes_md(dados.d, dados.opcoes[objeto])
    return dict(sorted(arquivos.items()))


def _conferir_orcamento(arquivos: dict[str, str]) -> None:
    for caminho, texto in arquivos.items():
        limite = ORCAMENTO_RESUMO if caminho == ARQUIVO_RESUMO else ORCAMENTO_DETALHE
        tokens = f.tokens_aprox(texto)
        if tokens > limite:
            raise OrcamentoExcedido(f"{caminho}: ~{tokens} tokens, acima do orçamento de {limite}")


def gerar_snapshot(d: date, base: BaseEm, conta: ContaView, schema: str, destino: Path) -> Manifesto:
    """Gera o Snapshot de `d` em `destino` (pasta inexistente ou vazia) e devolve o manifesto (ver o módulo).

    `base` precisa ser `BaseEm(d)` e `conta` a `ContaView` de `d`. Levanta `regras.calendario.DataNaoEPregao`,
    `OrcamentoExcedido`, `ValueError` (schema desconhecido, base ou Conta de outra data) e `FileExistsError` (destino
    não vazio). Nada é gravado em caso de erro."""
    if destino.exists() and (not destino.is_dir() or any(destino.iterdir())):
        raise FileExistsError(f"{destino} já existe e não é uma pasta vazia")
    if schema not in SCHEMAS_SUPORTADOS:
        raise ValueError(f"schema do Snapshot {schema!r} desconhecido; suportados: {list(SCHEMAS_SUPORTADOS)}")
    if base.d != d:
        raise ValueError(f"a base é BaseEm({base.d.isoformat()}), não BaseEm({d.isoformat()})")
    if conta.d != d:
        raise ValueError(f"a ContaView é de {conta.d.isoformat()}, não de {d.isoformat()}")
    dados = ler(base, d, conta)
    arquivos = _renderizar(dados, conta, schema)
    _conferir_orcamento(arquivos)
    manifesto = montar_manifesto(
        schema=schema,
        d=d,
        universo=dados.selecao.acoes,
        objetos_opcoes=dados.selecao.objetos,
        ativos=dados.selecao.ativos,
        arquivos=arquivos,
    )
    gravar(destino, arquivos, manifesto)
    return manifesto
