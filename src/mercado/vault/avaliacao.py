"""Avaliação do Vault pelo Banco de perguntas de referência (RF-23; techspec, "Interfaces de Linha de Comando e
Agentes" e "Integridade da Avaliação").

Fluxo de `avaliar`:

1. seleciona as perguntas (`perguntas_a_avaliar`, pura): problema crítico do Banco (ano, ticker, id repetido;
   `mercado.vault.banco`) impede a avaliação; só as perguntas aprovadas pelo usuário (e das áreas pedidas) contam.
   Prompts e schemas são conferidos antes de qualquer cópia (`ConfigAvaliacaoInvalida`);
2. reserva o rótulo (a data D, `reservar_rotulo`) criando `runs/avaliacao/<rótulo>/` (logs e `uso.jsonl`) e
   materializa o Vault em D numa pasta **própria** da execução, `runs/avaliacao-copias/<rótulo>/<hash16>/`, sem
   cópias irmãs nem cache compartilhado com o analista. A cópia não fica dentro nem ao lado da pasta dos logs, que
   trazem o gabarito (prompt do juiz). Para "o Vault de hoje", D é o último pregão até hoje (`data_da_avaliacao`);
3. para cada pergunta, o **respondedor** (`prompts/vault/respondedor.md`) roda com `--restricted`, cwd na cópia
   (`<hash16>/`) e só Read, Glob e Grep, e devolve `Resposta` (`--json-schema resposta.json`). O prompt leva só a
   pergunta: a resposta esperada e o Banco (fora de `knowledge/`) nunca chegam a ele. A cópia é fotografada antes
   de cada chamada (`guarda.fotografar_pasta`); se mudou, é restaurada e a avaliação para (`CopiaAlterada`);
4. o **juiz** (`prompts/vault/juiz.md`) roda com `--restricted`, sem tools e com cwd num diretório temporário vazio,
   e compara a resposta com a esperada, recebendo o conteúdo das notas citadas (lido pelo Python da cópia):
   devolve `Julgamento` (`julgamento.json`). Resposta "não encontrado no Vault" (`encontrado: false`) não vai ao
   juiz: é incorreta e sem cobertura por regra (`julgado_por: regra`);
5. grava `avaliacao/resultados/<rótulo>.json` (`ResultadoAvaliacao`) e `.md` (por área, lacunas sugeridas para os
   próximos Lotes; `relatorio_avaliacao`) e `avaliacao/amostra-<rótulo>.md`: uma amostra (`FRACAO_AMOSTRA`, ao
   menos uma) das perguntas julgadas pelo juiz, **sem o veredito dele**, para o usuário marcar correta/incorreta
   (`calibracao.calibrar` calcula a concordância usuário × juiz).

O rótulo é a data D (`AAAA-MM-DD`, com sufixo `-2`, `-3`... se já houver resultado, amostra, execução ou cópia com
ele):
nada nos artefatos vem do relógio, e uma execução que parou antes de gravar o resultado não divide `log/` e
`uso.jsonl` com a seguinte.

Cobertura e acerto (definidos em `resultado_avaliacao`) por área são calculados sobre as perguntas avaliadas (sem
falha); uma chamada que falha (depois do retry do executor) marca o item como `falhou` sem parar a avaliação. Meta
do PRD: acerto ≥ `META_ACERTO`.

Os schemas `schemas/vault/{resposta,julgamento}.json` são gerados de `Resposta` e `Julgamento`; regenere com
`uv run python -m mercado.vault.avaliacao`.
"""

from __future__ import annotations

import hashlib
import math
import random
import tempfile
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from mercado.arquivos import sha256_arquivo
from mercado.config import AVALIACAO_PADRAO, PROMPTS_VAULT, RUNS_AVALIACAO, SCHEMAS_VAULT
from mercado.llm.claude import BINARIO_PADRAO, TIMEOUT_PADRAO_S, ExecutorClaude, RespostaClaude, montar_comando
from mercado.problemas import Problema, Severidade, formatar_texto
from mercado.regras.calendario import Calendario
from mercado.vault.banco import Banco, BancoInvalido, Pergunta, aprovadas, carregar_banco, checar_banco
from mercado.vault.esquema_json import gravar
from mercado.vault.guarda import fotografar_pasta, reverter_pasta
from mercado.vault.materializar import ler_origem, materializar
from mercado.vault.nota import alvo_de_referencia, nome_de_nota
from mercado.vault.relatorio_avaliacao import texto_amostra, texto_resultado
from mercado.vault.resultado_avaliacao import (
    NAO_ENCONTRADO,
    PASTA_RESULTADOS,
    Item,
    ItemFalhou,
    ItemJulgado,
    Julgamento,
    OrigemCopia,
    Resposta,
    ResultadoAvaliacao,
    ResumoArea,
)
from mercado.vault.schema import AREAS

TOOLS_RESPONDEDOR = ("Read", "Glob", "Grep")
FRACAO_AMOSTRA = 0.1
MAX_NOTAS_JUIZ = 8
MAX_CARACTERES_NOTA = 8000
ARQUIVO_SCHEMA_RESPOSTA = SCHEMAS_VAULT / "resposta.json"
ARQUIVO_SCHEMA_JULGAMENTO = SCHEMAS_VAULT / "julgamento.json"
SUFIXO_COPIAS = "-copias"
"""As cópias do Vault ficam em `<execucoes>-copias/<rótulo>/` (`runs/avaliacao-copias/`), fora da pasta dos logs."""
_CASAS_DA_FRACAO = 9
"""`fração × n` é arredondado a estas casas antes do teto: `0.1 × 30` dá `3.0000000000000004` em ponto flutuante."""


class SemPerguntas(ValueError):
    """Nenhuma pergunta aprovada a avaliar (ou área desconhecida no filtro)."""


class FracaoInvalida(ValueError):
    """Fração da amostra fora de (0, 1]."""


class ConfigAvaliacaoInvalida(ValueError):
    """Prompt ou schema da avaliação ausente ou ilegível, ou timeout não positivo (conferido antes da cópia)."""


class CopiaAlterada(RuntimeError):
    """O respondedor alterou a cópia do Vault (restaurada); a avaliação parou sem gravar resultado."""

    def __init__(self, alteracoes: Sequence[str]) -> None:
        self.alteracoes = list(alteracoes)
        super().__init__("o respondedor alterou a cópia do Vault (restaurada): " + ", ".join(self.alteracoes))


@dataclass(frozen=True)
class ConfigAvaliacao:
    """Prompts, schemas e parâmetros das chamadas (os padrões são os versionados do projeto)."""

    prompts: Path = PROMPTS_VAULT
    schema_resposta: Path = ARQUIVO_SCHEMA_RESPOSTA
    schema_julgamento: Path = ARQUIVO_SCHEMA_JULGAMENTO
    modelo: str | None = None
    timeout_s: float = TIMEOUT_PADRAO_S

    @property
    def sistema_respondedor(self) -> Path:
        return self.prompts / "respondedor.md"

    @property
    def sistema_juiz(self) -> Path:
        return self.prompts / "juiz.md"

    def conferir(self) -> None:
        """Levanta `ConfigAvaliacaoInvalida` se uma chamada não poderia ser montada (mesma conferência do executor)."""
        if self.timeout_s <= 0:
            raise ConfigAvaliacaoInvalida(f"timeout_s precisa ser positivo: {self.timeout_s}")
        chamadas = (
            (self.sistema_respondedor, TOOLS_RESPONDEDOR, self.schema_resposta),
            (self.sistema_juiz, (), self.schema_julgamento),
        )
        for sistema, tools, schema in chamadas:
            try:
                montar_comando([BINARIO_PADRAO], sistema=sistema, tools=tools, schema=schema, modelo=self.modelo)
            except ValueError as erro:
                raise ConfigAvaliacaoInvalida(str(erro)) from erro


@dataclass(frozen=True)
class SelecaoDePerguntas:
    perguntas: tuple[Pergunta, ...]
    filtro: tuple[str, ...]
    """Áreas pedidas, sem repetição; vazio = todas."""
    alertas: tuple[Problema, ...]
    """Problemas não críticos do Banco (área ou banco incompleto), para o relatório."""


@dataclass(frozen=True)
class ExecucaoAvaliacao:
    resultado: ResultadoAvaliacao
    json: Path
    md: Path
    amostra: Path
    execucao: Path
    """`runs/avaliacao/<rótulo>/`: logs e `uso.jsonl` (a cópia do Vault fica em `resultado.copia.caminho`)."""


# --- funções puras ---------------------------------------------------------------------------------------------


def data_da_avaliacao(hoje: date, calendario: Calendario | None) -> date:
    """D do "Vault de hoje": o último pregão até `hoje`; sem calendário (base sem pregões), `hoje` sem conferir."""
    if calendario is None or calendario.eh_pregao(hoje):
        return hoje
    return calendario.pregao_anterior(hoje)


def perguntas_a_avaliar(
    banco: Banco, areas: Collection[str] | None = None, *, origem: str = "o Banco de perguntas"
) -> SelecaoDePerguntas:
    """As perguntas aprovadas de `banco` (das `areas` pedidas, se houver), na ordem do arquivo.

    Levanta `BancoInvalido` se o Banco tem problema crítico e `SemPerguntas` se não sobra pergunta ou se uma área
    pedida não existe. `origem` só entra nas mensagens."""
    problemas = checar_banco(banco)
    if criticos := [p for p in problemas if p.severidade is Severidade.CRITICO]:
        raise BancoInvalido(f"{origem}: banco com problemas críticos\n{formatar_texto(criticos)}")
    perguntas = aprovadas(banco)
    filtro: tuple[str, ...] = ()
    if areas is not None:
        filtro = tuple(dict.fromkeys(areas))
        if desconhecidas := [a for a in filtro if a not in AREAS]:
            raise SemPerguntas(f"área desconhecida: {', '.join(desconhecidas)} (áreas: {', '.join(AREAS)})")
        perguntas = tuple(p for p in perguntas if p.area in filtro)
    if not perguntas:
        onde = f" nas áreas {', '.join(filtro)}" if filtro else ""
        raise SemPerguntas(f"nenhuma pergunta aprovada{onde} em {origem} (aprovada_por_usuario: true)")
    return SelecaoDePerguntas(perguntas, filtro, tuple(problemas))


def rotulo_da_avaliacao(d: date, n: int) -> str:
    """O rótulo da `n`-ésima avaliação com data D (n ≥ 1): `AAAA-MM-DD` e, no mesmo dia, `AAAA-MM-DD-N`."""
    if n < 1:
        raise ValueError(f"ordem de avaliação inválida: {n}")
    base = d.isoformat()
    return base if n == 1 else f"{base}-{n}"


def ordem_do_rotulo(rotulo: str, d: date) -> int:
    """O inverso de `rotulo_da_avaliacao`: a ordem `n` do rótulo entre as avaliações com data D. Ordena as
    avaliações de um mesmo D sem depender do mtime (que um checkout ou uma cópia mudam)."""
    base = d.isoformat()
    sufixo = rotulo.removeprefix(base)
    digitos = sufixo[1:]
    if sufixo == "":
        return 1
    if digitos.isascii() and digitos.isdecimal() and (n := int(digitos)) >= 1 and rotulo_da_avaliacao(d, n) == rotulo:
        return n  # a ida e volta rejeita "-1", "-02", "x3"...; isascii/isdecimal barram "²" e "٣" antes do int
    raise ValueError(f"rótulo {rotulo!r} não é de uma avaliação com D = {base}")


def reservar_rotulo(pasta: Path, execucoes: Path, d: date) -> str:
    """`AAAA-MM-DD` de D, com sufixo `-N` se já há resultado, amostra, execução ou cópia do Vault
    (`pasta_das_copias(execucoes)/<rótulo>/`) com esse rótulo; cria `execucoes/<rótulo>/` (`mkdir` exclusivo), então
    nada é sobrescrito nem dividido com outra execução, e a cópia materializada depois é sempre nova."""
    execucoes.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        rotulo = rotulo_da_avaliacao(d, n)
        n += 1
        if (
            (pasta / PASTA_RESULTADOS / f"{rotulo}.json").exists()
            or (pasta / f"amostra-{rotulo}.md").exists()
            or (pasta_das_copias(execucoes) / rotulo).exists()
        ):
            continue
        try:
            (execucoes / rotulo).mkdir()
        except FileExistsError:
            continue
        return rotulo


def pasta_das_copias(execucoes: Path) -> Path:
    """Onde ficam as cópias do Vault das avaliações: `<execucoes>-copias/`, irmã de `execucoes`."""
    return execucoes.with_name(execucoes.name + SUFIXO_COPIAS)


def indice_de_notas(copia: Path) -> dict[str, Path]:
    """Nome de nota → arquivo, de todas as notas (`*.md`) da cópia; montado uma vez por avaliação (a guarda impede
    que a cópia mude durante a execução)."""
    return {nome_de_nota(p.name): p for p in sorted(copia.rglob("*.md"))}


def ler_notas_citadas(
    indice: Mapping[str, Path], citadas: Sequence[str]
) -> tuple[tuple[tuple[str, str], ...], tuple[str, ...]]:
    """(nome e texto de cada nota citada que está em `indice`, nomes das que não estão), sem repetição, na ordem.

    Aceita `nome`, `nome.md`, `pasta/nome.md` e wikilinks (`[[nome|alias]]`; `nota.alvo_de_referencia`)."""
    existentes: list[tuple[str, str]] = []
    inexistentes: list[str] = []
    vistos: set[str] = set()
    for citada in citadas:
        nome = alvo_de_referencia(citada)
        if not nome or nome in vistos:
            continue
        vistos.add(nome)
        if nome in indice:
            existentes.append((nome, indice[nome].read_text(encoding="utf-8")))
        else:
            inexistentes.append(nome)
    return tuple(existentes), tuple(inexistentes)


def resumir(itens: Sequence[Item]) -> tuple[tuple[ResumoArea, ...], ResumoArea]:
    """Resumo por área (na ordem de `AREAS`, só as que têm perguntas) e o total."""

    def resumo(area: str, grupo: Sequence[Item]) -> ResumoArea:
        return ResumoArea(
            area=area,
            perguntas=len(grupo),
            falhas=sum(isinstance(i, ItemFalhou) for i in grupo),
            cobertas=sum(i.coberta for i in grupo),
            acertos=sum(i.acerto for i in grupo),
        )

    areas = tuple(resumo(a, [i for i in itens if i.area == a]) for a in AREAS if any(i.area == a for i in itens))
    return areas, resumo("total", itens)


def sortear_amostra(itens: Sequence[Item], fracao: float, *, semente: str) -> tuple[str, ...]:
    """Ids (ordenados) de uma amostra de `fracao` das perguntas julgadas pelo juiz (teto, ao menos uma).

    Determinística: depende só de `semente` (o rótulo) e do conjunto de ids, não da ordem dos itens."""
    julgados = sorted(i.id for i in itens if isinstance(i, ItemJulgado) and i.julgado_por == "juiz")
    if not julgados:
        return ()
    k = min(len(julgados), max(1, math.ceil(round(fracao * len(julgados), _CASAS_DA_FRACAO))))
    rng = random.Random(int.from_bytes(hashlib.sha256(semente.encode("utf-8")).digest()[:8], "big"))
    return tuple(sorted(rng.sample(julgados, k)))


# --- prompts e chamadas ----------------------------------------------------------------------------------------


def _prompt_respondedor(p: Pergunta) -> str:
    return (
        f"Pergunta:\n\n{p.pergunta}\n\n"
        "Responda consultando só as notas do Vault no diretório atual. "
        f'Se elas não trazem a resposta, responda "{NAO_ENCONTRADO}" com `encontrado: false`.'
    )


def _truncar(texto: str) -> str:
    if len(texto) <= MAX_CARACTERES_NOTA:
        return texto
    return texto[:MAX_CARACTERES_NOTA] + "\n[... nota truncada ...]"


def _prompt_juiz(p: Pergunta, r: Resposta, existentes: Sequence[tuple[str, str]], inexistentes: Sequence[str]) -> str:
    notas = "\n\n".join(
        f'<nota nome="{nome}">\n{_truncar(texto)}\n</nota>' for nome, texto in existentes[:MAX_NOTAS_JUIZ]
    )
    if len(existentes) > MAX_NOTAS_JUIZ:
        notas += f"\n\n({len(existentes) - MAX_NOTAS_JUIZ} notas citadas a mais não foram incluídas)"
    faltam = ", ".join(inexistentes) if inexistentes else "nenhuma"
    return (
        "Julgue a resposta do respondedor a esta pergunta do Banco de perguntas.\n\n"
        f"<pergunta>\n{p.pergunta}\n</pergunta>\n\n"
        f"<resposta_esperada>\n{p.resposta_esperada}\n</resposta_esperada>\n\n"
        f"<resposta_do_respondedor>\n{r.resposta}\n</resposta_do_respondedor>\n\n"
        f"<notas_citadas>\n{notas or '(nenhuma nota citada existe no Vault)'}\n</notas_citadas>\n\n"
        f"Notas citadas que não existem no Vault: {faltam}."
    )


def _saida[M: BaseModel](bruta: RespostaClaude, modelo: type[M], quem: str) -> M | str:
    """A saída validada de uma chamada, ou o texto do erro (chamada que falhou, sem JSON ou fora do schema)."""
    if not bruta.ok or bruta.json is None:
        return f"{quem}: {bruta.erro or 'sem JSON'}"
    try:
        return modelo.model_validate(bruta.json)
    except ValidationError as erro:
        return f"{quem}: saída fora do schema: {erro}"


_JULGAMENTO_NAO_ENCONTRADO = Julgamento(
    correta=False, nota_relevante=False, justificativa=f'o respondedor respondeu "{NAO_ENCONTRADO}"', lacuna=""
)


def _comum(
    p: Pergunta, negadas: Sequence[str], existentes: Sequence[tuple[str, str]], inexistentes: Sequence[str]
) -> dict[str, object]:
    """Campos comuns a `ItemFalhou` e `ItemJulgado`."""
    return {
        "id": p.id,
        "area": p.area,
        "pergunta": p.pergunta,
        "resposta_esperada": p.resposta_esperada,
        "notas_citadas": tuple(nome for nome, _ in existentes),
        "notas_inexistentes": tuple(inexistentes),
        "permissoes_negadas": tuple(negadas),
    }


def _falhou(
    p: Pergunta,
    negadas: Sequence[str],
    erro: str,
    resposta: Resposta | None = None,
    existentes: Sequence[tuple[str, str]] = (),
    inexistentes: Sequence[str] = (),
) -> ItemFalhou:
    return ItemFalhou(**_comum(p, negadas, existentes, inexistentes), erro=erro, resposta=resposta)


def _julgado(
    p: Pergunta,
    negadas: Sequence[str],
    resposta: Resposta,
    existentes: Sequence[tuple[str, str]],
    inexistentes: Sequence[str],
    julgamento: Julgamento,
    julgado_por: Literal["juiz", "regra"],
) -> ItemJulgado:
    return ItemJulgado(
        **_comum(p, negadas, existentes, inexistentes),
        resposta=resposta,
        julgamento=julgamento,
        julgado_por=julgado_por,
    )


class _Avaliador:
    def __init__(self, copia: Path, vazio: Path, cfg: ConfigAvaliacao, executor: ExecutorClaude) -> None:
        self.copia, self.vazio, self.cfg, self.executor = copia, vazio, cfg, executor
        self.indice = indice_de_notas(copia)

    def _respondedor(self, p: Pergunta) -> RespostaClaude:
        foto = fotografar_pasta(self.copia)
        try:
            resposta = self.executor.rodar(
                prompt=_prompt_respondedor(p),
                sistema=self.cfg.sistema_respondedor,
                cwd=self.copia,
                tools=TOOLS_RESPONDEDOR,
                schema=self.cfg.schema_resposta,
                timeout_s=self.cfg.timeout_s,
                modelo=self.cfg.modelo,
            )
        finally:
            alteracoes = reverter_pasta(foto)
        if alteracoes:
            raise CopiaAlterada(alteracoes)
        return resposta

    def _juiz(self, prompt: str) -> RespostaClaude:
        return self.executor.rodar(
            prompt=prompt,
            sistema=self.cfg.sistema_juiz,
            cwd=self.vazio,
            tools=(),
            schema=self.cfg.schema_julgamento,
            timeout_s=self.cfg.timeout_s,
            modelo=self.cfg.modelo,
        )

    def avaliar(self, p: Pergunta) -> Item:
        bruta = self._respondedor(p)
        negadas = bruta.resumo_das_negadas()
        resposta = _saida(bruta, Resposta, "respondedor")
        if isinstance(resposta, str):
            return _falhou(p, negadas, resposta)
        existentes, inexistentes = ler_notas_citadas(self.indice, resposta.notas_usadas)
        if not resposta.encontrado:
            return _julgado(p, negadas, resposta, existentes, inexistentes, _JULGAMENTO_NAO_ENCONTRADO, "regra")
        bruto_juiz = self._juiz(_prompt_juiz(p, resposta, existentes, inexistentes))
        negadas = (*negadas, *bruto_juiz.resumo_das_negadas())
        julgamento = _saida(bruto_juiz, Julgamento, "juiz")
        if isinstance(julgamento, str):
            return _falhou(p, negadas, julgamento, resposta, existentes, inexistentes)
        return _julgado(p, negadas, resposta, existentes, inexistentes, julgamento, "juiz")


def _escrever(caminho: Path, texto: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto, encoding="utf-8")


# --- avaliar ---------------------------------------------------------------------------------------------------


def avaliar(
    raiz: Path,
    banco: Path,
    *,
    d: date,
    calendario: Calendario | None,
    pasta: Path = AVALIACAO_PADRAO,
    execucoes: Path = RUNS_AVALIACAO,
    areas: Collection[str] | None = None,
    amostra: float = FRACAO_AMOSTRA,
    cfg: ConfigAvaliacao | None = None,
    executor: ExecutorClaude | None = None,
) -> ExecucaoAvaliacao:
    """Avalia o Vault em `raiz` como visto em `d` com as perguntas aprovadas de `banco` (ver o módulo).

    Levanta `FracaoInvalida`, `BancoInvalido` (banco ilegível ou com problema crítico), `SemPerguntas`,
    `ConfigAvaliacaoInvalida`, `CopiaAlterada` e os erros de `materializar` (`DataNaoEPregao` com `calendario`,
    `VazamentoNaCopia`...). Falha de agente vira item `falhou`. A cópia do Vault vai para
    `pasta_das_copias(execucoes)/<rótulo>/`.
    """
    if not 0 < amostra <= 1:
        raise FracaoInvalida(f"fração da amostra fora de (0, 1]: {amostra}")
    selecao = perguntas_a_avaliar(carregar_banco(banco), areas, origem=str(banco))
    cfg = cfg or ConfigAvaliacao()
    cfg.conferir()

    rotulo = reservar_rotulo(pasta, execucoes, d)
    execucao = execucoes / rotulo
    copia = materializar(raiz, d, destino=pasta_das_copias(execucoes) / rotulo, calendario=calendario)
    # A cópia é sempre nova (`reservar_rotulo` pula rótulo que já tem pasta de cópias): o `.origem.json` dela foi
    # gravado agora por `materializar` e é a única fonte de hash, commit e alterado.
    origem = ler_origem(copia)
    executor = executor or ExecutorClaude(execucao / "log", execucao / "uso.jsonl")
    with tempfile.TemporaryDirectory(prefix="mercado-juiz-") as vazio:
        avaliador = _Avaliador(copia, Path(vazio), cfg, executor)
        itens = [avaliador.avaliar(p) for p in selecao.perguntas]
    resumo_areas, total = resumir(itens)
    resultado = ResultadoAvaliacao(
        rotulo=rotulo,
        d=d,
        modelo=cfg.modelo,
        copia=OrigemCopia(caminho=str(copia), **origem.model_dump(include={"hash", "commit", "alterado"})),
        prompts={"respondedor": sha256_arquivo(cfg.sistema_respondedor), "juiz": sha256_arquivo(cfg.sistema_juiz)},
        banco_sha256=sha256_arquivo(banco),
        filtro_areas=selecao.filtro,
        alertas_banco=tuple(f"{p.check} ({p.onde}): {p.descricao}" for p in selecao.alertas),
        itens=tuple(itens),
        areas=resumo_areas,
        total=total,
        amostra=sortear_amostra(itens, amostra, semente=rotulo),
    )
    caminho_json = pasta / PASTA_RESULTADOS / f"{rotulo}.json"
    caminho_md = caminho_json.with_suffix(".md")
    caminho_amostra = pasta / f"amostra-{rotulo}.md"
    _escrever(caminho_json, resultado.model_dump_json(indent=2) + "\n")
    _escrever(caminho_md, texto_resultado(resultado))
    _escrever(caminho_amostra, texto_amostra(resultado))
    return ExecucaoAvaliacao(resultado, caminho_json, caminho_md, caminho_amostra, execucao)


def gravar_schemas() -> tuple[Path, Path]:
    return gravar(Resposta, ARQUIVO_SCHEMA_RESPOSTA), gravar(Julgamento, ARQUIVO_SCHEMA_JULGAMENTO)


if __name__ == "__main__":
    for caminho in gravar_schemas():
        print(caminho)
