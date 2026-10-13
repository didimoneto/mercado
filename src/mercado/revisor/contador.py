"""Contador de tentativas na Validação (PRD revisor RF-19; techspec "Integridade da Avaliação").

O `validacao/contador.json` (raiz do repo, versionado, fora do workspace de qualquer agente) registra, por `carga_id`
(a base), as Versões avaliadas na Validação e a Métrica-alvo de cada uma. Uma base nova começa a contagem do zero; as
anteriores ficam registradas. A contagem dá o N e a variância do Sharpe deflacionado (`selecao`) e o alerta acima de
30 tentativas.

Separado de `selecao` (puro) porque tem estado e contrato de arquivo próprios: `registrar_tentativa` e `contagem`
são puras; `ler_contador`, `gravar_contador` e `registrar_na_validacao` tocam o disco (as duas primeiras exigem o
caminho; só `registrar_na_validacao` tem o arquivo real do repo como padrão, por nome). Sem trava entre processos (o
Ciclo é um processo só); se um dia rodar em paralelo, envolver `registrar_na_validacao` em `arquivos.trava_exclusiva`.
"""

from __future__ import annotations

import statistics
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from mercado.arquivos import gravar_atomico, texto_json
from mercado.config import RAIZ_PROJETO
from mercado.revisor.config import CfgTentativas, cfg_ciclo_padrao
from mercado.revisor.modelos import ModeloRevisor

ARQUIVO_CONTADOR = RAIZ_PROJETO / "validacao" / "contador.json"
"""Versões avaliadas na Validação, por `carga_id` (versionado; fora do workspace de qualquer agente)."""


class TentativaDivergente(ValueError):
    """A Versão já está no contador da mesma base com outro Sharpe."""


class ContadorIlegivel(ValueError):
    """`validacao/contador.json` fora do contrato."""


class TentativaValidacao(ModeloRevisor):
    versao: str = Field(min_length=1)
    sharpe: float
    """Métrica-alvo anualizada da Rodada amostrada da Validação (`selecao.sharpe_comparavel`)."""


class ContadorValidacao(ModeloRevisor):
    """O `validacao/contador.json`: as Versões avaliadas na Validação por `carga_id` (a base)."""

    formato: Literal[1] = 1
    split: Literal["validacao"] = "validacao"
    cargas: dict[str, tuple[TentativaValidacao, ...]] = {}


class ContagemTentativas(ModeloRevisor):
    """As tentativas na Validação de uma base: os Sharpes registrados e o limite do alerta; N, a variância (para o
    Sharpe deflacionado) e o alerta derivam deles. São propriedades comuns (não `computed_field`): o `model_dump` traz
    só os três campos e volta pelo `model_validate`; quem persiste N (a Linhagem) grava `tentativas` explicitamente."""

    carga_id: str = Field(min_length=1)
    sharpes: tuple[float, ...]
    limite: int = Field(ge=1)

    @property
    def tentativas(self) -> int:
        return len(self.sharpes)

    @property
    def variancia(self) -> float | None:
        """Variância amostral (n − 1) dos Sharpes anualizados; None com menos de 2."""
        return statistics.variance(self.sharpes) if len(self.sharpes) >= 2 else None

    @property
    def alerta(self) -> bool:
        """Mais de `limite` Versões avaliadas na mesma Validação (RF-19)."""
        return len(self.sharpes) > self.limite


def registrar_tentativa(contador: ContadorValidacao, carga_id: str, versao: str, sharpe: float) -> ContadorValidacao:
    """O contador com a Rodada amostrada da Validação de `versao` na base `carga_id` (idempotente: a mesma Versão
    com o mesmo Sharpe não conta de novo; com outro Sharpe é `TentativaDivergente`)."""
    _exigir_carga(carga_id)
    atuais = contador.cargas.get(carga_id, ())
    for t in atuais:
        if t.versao == versao:
            if t.sharpe != sharpe:
                raise TentativaDivergente(
                    f"{versao} já está no contador da base {carga_id} com Sharpe {t.sharpe}, não {sharpe}"
                )
            return contador
    nova = TentativaValidacao(versao=versao, sharpe=sharpe)
    return contador.model_copy(update={"cargas": {**contador.cargas, carga_id: (*atuais, nova)}})


def contagem(contador: ContadorValidacao, carga_id: str, cfg: CfgTentativas | None = None) -> ContagemTentativas:
    """As tentativas registradas na base `carga_id` (zero se nenhuma)."""
    # Redundante com `ContagemTentativas.carga_id` (min_length=1); fica pela mensagem de domínio.
    _exigir_carga(carga_id)
    return ContagemTentativas(
        carga_id=carga_id,
        sharpes=tuple(t.sharpe for t in contador.cargas.get(carga_id, ())),
        limite=(cfg or cfg_ciclo_padrao().tentativas).alerta_acima_de,
    )


def ler_contador(caminho: Path) -> ContadorValidacao:
    """O contador gravado (vazio se o arquivo não existe; `ContadorIlegivel` fora do contrato)."""
    try:
        texto = caminho.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ContadorValidacao()
    try:
        return ContadorValidacao.model_validate_json(texto)
    except ValidationError as erro:
        raise ContadorIlegivel(f"{caminho} fora do contrato: {erro}") from erro


def gravar_contador(contador: ContadorValidacao, caminho: Path) -> Path:
    """Grava o contador (JSON canônico do projeto, atômico)."""
    return gravar_atomico(caminho, texto_json(contador.model_dump(mode="json")))


def registrar_na_validacao(
    *,
    caminho: Path = ARQUIVO_CONTADOR,
    carga_id: str,
    versao: str,
    sharpe: float,
    cfg: CfgTentativas | None = None,
) -> ContagemTentativas:
    """Lê o contador em `caminho`, registra a tentativa (`registrar_tentativa`), grava só se mudou e devolve a
    contagem da base. O Ciclo passa o `caminho` (o padrão é o arquivo real do repo)."""
    atual = ler_contador(caminho)
    novo = registrar_tentativa(atual, carga_id, versao, sharpe)
    if novo != atual:
        gravar_contador(novo, caminho)
    return contagem(novo, carga_id, cfg)


def _exigir_carga(carga_id: str) -> None:
    if not carga_id:
        raise ValueError("carga_id vazio: sem a base não há como comparar as Versões")
