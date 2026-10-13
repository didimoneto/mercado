"""As Decisões de uma Rodada em `decisoes/<D>/` (techspec "Modelos de Dados"): contagens e uso acumulado lidos dos
registros (`analista.chamar.ler_registro`, o formato tipado do registro) e o arquivamento de um registro pausado ou
interrompido em `decisoes/<D>/<motivo>-<n>/` antes de refazer a Decisão.

Um registro sem `resultado.json` está incompleto (a Decisão em andamento quando o processo morreu: só o uso que
houver conta); um arquivo do registro fora do formato é `RegistroInvalido`, nunca zero.

`ordens_da_decisao` é a regra única "Decisão concluída → Ordens ao motor" (a Rodada, a retomada e o reuso das Decisões
passam por ela): as do `ordens.jsonl` numa Decisão válida, nenhuma nas outras.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Literal

from mercado.analista.chamar import ARQUIVO_ORDENS_DECISAO, Status, UsoTotal, ler_registro, ler_uso
from mercado.backtest.ordens import Ordem, ler_ordens_de_texto
from mercado.rodada.modelos import PASTA_DECISOES, ContagemDecisoes, RodadaDivergente, UsoRodada

_DATA = re.compile(r"\d{4}-\d{2}-\d{2}")
_ARQUIVADO = re.compile(r"(pausa|interrompida)-\d+")

MotivoArquivo = Literal["pausa", "interrompida"]


def eh_arquivado(caminho: Path) -> bool:
    """Se `caminho` é um registro arquivado (`pausa-<n>/`, `interrompida-<n>/`)."""
    return caminho.is_dir() and _ARQUIVADO.fullmatch(caminho.name) is not None


def registros(diretorio: Path) -> list[Path]:
    """As pastas `decisoes/<D>/` da Rodada em `diretorio`, em ordem de data (sem os arquivados de dentro delas)."""
    pasta = diretorio / PASTA_DECISOES
    if not pasta.is_dir():
        return []
    return sorted(p for p in pasta.iterdir() if p.is_dir() and _DATA.fullmatch(p.name))


def _arquivados(registro: Path) -> list[Path]:
    return sorted(p for p in registro.iterdir() if eh_arquivado(p))


def contar(diretorio: Path, total: int) -> tuple[ContagemDecisoes, UsoRodada]:
    """Contagens e uso acumulado lidos dos registros em `decisoes/` (os arquivados inclusive, no uso).
    `RegistroInvalido` se algum registro está fora do formato."""
    status = {"valida": 0, "sem_novas_posicoes": 0, "pausa": 0, "violacao": 0}
    pausas = avisos = 0
    usos: list[UsoTotal] = []
    feitas_s = 0.0
    for registro in registros(diretorio):
        arquivados = _arquivados(registro)
        pausas += sum(1 for p in arquivados if p.name.startswith("pausa-"))
        usos += [arquivado.total for p in arquivados if (arquivado := ler_uso(p)) is not None]
        lido = ler_registro(registro)
        if lido is None:
            if (incompleto := ler_uso(registro)) is not None:
                usos.append(incompleto.total)
            continue
        usos.append(lido.uso.total)
        status[lido.resumo.status] += 1
        avisos += lido.resumo.isolamento.com_aviso
        if lido.concluida:
            feitas_s += lido.uso.total.duracao_s
    tokens: dict[str, int] = {}
    for total_decisao in usos:
        for chave, valor in total_decisao.tokens.items():
            tokens[chave] = tokens.get(chave, 0) + valor
    contagem = ContagemDecisoes(
        total=total,
        feitas=status["valida"] + status["sem_novas_posicoes"],
        valida=status["valida"],
        sem_novas_posicoes=status["sem_novas_posicoes"],
        pausas=pausas + status["pausa"],
        violacoes=status["violacao"],
        avisos_isolamento=avisos,
    )
    uso_rodada = UsoRodada(
        tentativas=sum(u.tentativas for u in usos),
        duracao_s=round(sum(u.duracao_s for u in usos), 3),
        custo_usd=round(sum(u.custo_usd for u in usos), 6),
        tokens=dict(sorted(tokens.items())),
        duracao_feitas_s=round(feitas_s, 3),
        modelos=sorted({m for u in usos for m in u.modelos}),
    )
    return contagem, uso_rodada


def arquivar(registro: Path, motivo: MotivoArquivo) -> Path:
    """Move o registro anterior de `registro` (tudo, menos os já arquivados) para `registro/<motivo>-<n>/`."""
    n = 1
    while (registro / f"{motivo}-{n}").exists():
        n += 1
    destino = registro / f"{motivo}-{n}"
    destino.mkdir()
    for item in sorted(registro.iterdir()):
        if item != destino and not eh_arquivado(item):
            item.rename(destino / item.name)
    return destino


def tem_registro_parcial(registro: Path) -> bool:
    """Se `registro` tem algo além dos arquivados (o que sobrou de uma Decisão interrompida)."""
    return registro.is_dir() and any(not eh_arquivado(p) for p in registro.iterdir())


def ordens_da_decisao(registro: Path, status: Status) -> list[Ordem]:
    """As Ordens que a Decisão concluída em `registro` (`decisoes/<D>/`) com `status` entrega ao motor: as do
    `ordens.jsonl` gravado se ela é válida (lidas de volta do disco, as mesmas numa execução, numa retomada e no
    reuso), senão nenhuma. `RodadaDivergente` (na Decisão) se as Ordens gravadas não são legíveis ou alguma não foi
    decidida em D."""
    if status != "valida":
        return []
    arquivo = registro / ARQUIVO_ORDENS_DECISAO
    leitura = ler_ordens_de_texto(arquivo.read_text(encoding="utf-8"))
    if leitura.invalidas:
        raise RodadaDivergente(f"{arquivo} tem Ordens inválidas: {leitura.invalidas[0].motivo}", em_decisao=True)
    d = date.fromisoformat(registro.name)
    fora = [o for o in leitura.ordens if o.data_decisao != d]
    if fora:
        raise RodadaDivergente(f"{arquivo} tem Ordem decidida em {fora[0].data_decisao}, não em {d}", em_decisao=True)
    return list(leitura.ordens)
