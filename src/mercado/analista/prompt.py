"""O prompt de sistema do analista (PRD RF-11): o modelo da v001, o contrato das seções marcadas e a conferência
do conteúdo.

**Uma só fonte do texto**: o modelo da v001 é o arquivo `prompts/v001.md` deste pacote (`MODELO_V001`).
`mercado analista rascunhar-prompt` o copia, sem sobrescrever, para `config.RASCUNHO_V001_PADRAO`
(`prompts/analista/v001-rascunho.md`); o usuário revisa e edita essa cópia, que só vira o `prompt.md` de uma Versão
depois de aprovada (`mercado analista versao nova --prompt <arquivo>` e `versao congelar v001`). Nenhum texto do
prompt fica em código Python.

**Contrato das seções** (exigência do PRD `revisor`, que edita o prompt substituindo ou acrescentando seções inteiras
por id):

- o arquivo começa com um preâmbulo (o título `# ...`) sem marcador;
- cada seção começa numa linha que é exatamente `<!-- secao: <id> -->`, seguida (na linha seguinte) do título
  `## <título>`; a seção vai até o próximo marcador ou o fim do arquivo;
- ids em kebab-case ASCII (`[a-z0-9]+(-[a-z0-9]+)*`), únicos e estáveis entre Versões (o id é o endereço da seção
  na Linhagem, o título pode mudar);
- todo título `## ` vem logo depois de um marcador (subtítulos `###` são livres dentro da seção), e nenhum outro
  comentário `<!-- secao ...` existe.

`ler_secoes(texto)` confere o contrato e devolve o preâmbulo e as seções com o texto bruto de cada uma (marcador
incluído), de modo que `montar(ler_secoes(texto)) == texto`. `congelar_versao` recusa um prompt fora do contrato.

`conferir_prompt(texto)` confere, além do contrato, só os invariantes que vêm do código e valem para toda Versão (as
seções da v001, os checklists das opções de `CHECKLIST_DO_INSTRUMENTO` cobrindo IV, prazo, proventos e liquidez,
os campos e limites do contrato da Decisão citados com os números do código, o orçamento de tokens e a ausência de
dados); os
testes a rodam sobre o modelo, os rascunhos e todo `versoes/*/prompt.md`, e `mercado analista conferir-prompt <arquivo>`
a roda sobre um rascunho editado. A redação da v001 (frases e títulos fixos)
não é regra de toda Versão, porque o PRD `revisor` reescreve seções: ela é conferida num teste só sobre o modelo e os
rascunhos (`test_analista_prompt.py`), nunca sobre uma Versão congelada (imutável).

**O texto vale nos dois modos do Snapshot** (nomeado e anonimizado) e em qualquer Data de decisão: nenhum ticker,
nome de empresa, data absoluta ou ano, e nenhum número das Regras de risco (eles estão no Snapshot, em
`carteira.md`, e vêm do `risco.yaml` da Versão: editar as Regras não deixa o prompt desatualizado).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import get_args

from mercado.analista.decisao import CASAS_PRECO, MAXIMO_NOVAS, Decisao, OperacaoNova, RevisaoPosicao
from mercado.backtest.ordens import CONVICCOES, ReferenciaGatilho
from mercado.snapshot.formato import tokens_aprox
from mercado.snapshot.gerar import ORCAMENTO_RESUMO

MODELO_V001 = Path(__file__).with_name("prompts") / "v001.md"
"""O modelo do prompt da v001 (dado do pacote): a única fonte do texto do rascunho."""
MARCADOR = "<!-- secao: {id} -->"
_ID = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_RE_MARCADOR = re.compile(rf"<!-- secao: ({_ID}) -->")
_RE_PARECE_MARCADOR = re.compile(r"<!--\s*se[cç][aã]o\b", re.IGNORECASE)
ORCAMENTO_PROMPT = ORCAMENTO_RESUMO // 2
"""Tokens aproximados (`snapshot.formato.tokens_aprox`) do prompt, que vai em toda Decisão
(`--append-system-prompt-file`): metade do orçamento do `resumo.md`."""
IDS_V001: tuple[str, ...] = (
    "papel",
    "snapshot",
    "vault",
    "processo",
    "revisao-carteira",
    "checklist-acao",
    "checklist-call-put",
    "checklist-travas",
    "checklist-venda-coberta",
    "checklist-put-coberta",
    "risco",
    "resposta",
)
"""Os ids das seções da v001, na ordem do modelo. Versões seguintes mantêm todos (o revisor substitui ou acrescenta
seções, não remove)."""
CHECKLIST_DO_INSTRUMENTO: dict[str, str] = {
    "acao": "checklist-acao",
    "call": "checklist-call-put",
    "put": "checklist-call-put",
    "trava_alta": "checklist-travas",
    "trava_baixa": "checklist-travas",
    "venda_coberta": "checklist-venda-coberta",
    "put_coberta": "checklist-put-coberta",
}
"""A seção de checklist de cada `Instrumento` das Ordens."""


class PromptInvalido(ValueError):
    """O texto do prompt não segue o contrato das seções marcadas."""


@dataclass(frozen=True)
class SecaoPrompt:
    """Uma seção do prompt: o id estável, o título (sem `## `) e o texto bruto (do marcador ao fim da seção)."""

    id: str
    titulo: str
    texto: str


@dataclass(frozen=True)
class PromptSecionado:
    """O prompt separado em preâmbulo (o que vem antes do 1º marcador) e seções, na ordem do arquivo."""

    preambulo: str
    secoes: tuple[SecaoPrompt, ...]

    def ids(self) -> tuple[str, ...]:
        return tuple(s.id for s in self.secoes)

    def secao(self, id_secao: str) -> SecaoPrompt:
        for s in self.secoes:
            if s.id == id_secao:
                return s
        raise KeyError(id_secao)


def marcador(id_secao: str) -> str:
    if not re.fullmatch(_ID, id_secao):
        raise PromptInvalido(f"id de seção inválido: {id_secao!r} (kebab-case ASCII)")
    return MARCADOR.format(id=id_secao)


def ler_secoes(texto: str) -> PromptSecionado:
    """Separa o prompt em preâmbulo e seções, conferindo o contrato (ver o docstring do módulo)."""
    linhas = texto.splitlines(keepends=True)
    inicios: list[tuple[int, str]] = []
    anterior_e_marcador = False
    for n, linha in enumerate(linhas):
        conteudo = linha.rstrip("\r\n")
        m = _RE_MARCADOR.fullmatch(conteudo)
        if m is not None:
            proxima = linhas[n + 1].rstrip("\r\n") if n + 1 < len(linhas) else ""
            if not proxima.startswith("## "):
                raise PromptInvalido(f"linha {n + 1}: o marcador da seção {m.group(1)!r} não é seguido de `## título`")
            inicios.append((n, m.group(1)))
        elif _RE_PARECE_MARCADOR.search(conteudo):
            raise PromptInvalido(f"linha {n + 1}: marcador de seção fora do formato `<!-- secao: <id> -->`")
        elif conteudo.startswith("## ") and not anterior_e_marcador:
            raise PromptInvalido(f"linha {n + 1}: título `## ` sem o marcador de seção na linha anterior")
        anterior_e_marcador = m is not None
    if not inicios:
        raise PromptInvalido("o prompt não tem nenhuma seção marcada")
    vistos: set[str] = set()
    for _, id_secao in inicios:
        if id_secao in vistos:
            raise PromptInvalido(f"seção repetida: {id_secao!r}")
        vistos.add(id_secao)
    secoes = []
    for k, (n, id_secao) in enumerate(inicios):
        fim = inicios[k + 1][0] if k + 1 < len(inicios) else len(linhas)
        titulo = linhas[n + 1].rstrip("\r\n")[3:].strip()
        secoes.append(SecaoPrompt(id=id_secao, titulo=titulo, texto="".join(linhas[n:fim])))
    return PromptSecionado(preambulo="".join(linhas[: inicios[0][0]]), secoes=tuple(secoes))


def montar(prompt: PromptSecionado) -> str:
    """O texto do prompt (inverso de `ler_secoes`)."""
    return prompt.preambulo + "".join(s.texto for s in prompt.secoes)


# --- modelo da v001 e conferência do conteúdo -----------------------------------------------------------------------


_SECOES_DE_OPCOES: tuple[str, ...] = tuple(dict.fromkeys(v for k, v in CHECKLIST_DO_INSTRUMENTO.items() if k != "acao"))
"""As seções de checklist das opções (derivadas de `CHECKLIST_DO_INSTRUMENTO`, na ordem, sem repetir)."""
_TEMAS_DE_OPCOES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("IV", re.compile(r"\bIV\b|(?i:vol(?:atilidade)? impl[ií]cita)")),
    ("prazo", re.compile(r"prazo|vencimento", re.IGNORECASE)),
    ("proventos", re.compile(r"provento|data-ex", re.IGNORECASE)),
    ("liquidez", re.compile(r"liquidez", re.IGNORECASE)),
)
"""O que todo checklist de opções cobre (RF-11), procurado no texto original da seção: `IV` com fronteira de palavra
(sem ela, "ativo", "derivativos" e "objetivo" contariam como IV)."""
_PROIBIDOS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("forma de ticker", re.compile(r"\b[A-Z]{4}\d{1,2}\b")),
    ("ano ou data absoluta", re.compile(r"\b(?:19|20)\d{2}\b|\d{1,2}/\d{1,2}/\d{2,4}")),
    ("`%` (os limites das Regras de risco vêm do Snapshot, em `carteira.md`)", re.compile("%")),
    ("canário", re.compile("canario", re.IGNORECASE)),
)


def conferir_prompt(texto: str) -> list[str]:
    """Os problemas do prompt de uma Versão (lista vazia = ok): o contrato das seções (`ler_secoes`) e os invariantes
    que vêm do código (ver o docstring do módulo; nenhuma frase da redação da v001). Os números do contrato da Decisão
    (`MAXIMO_NOVAS`, `CONVICCOES`, `CASAS_PRECO`) e os nomes dos campos vêm do código: mudar o contrato sem o prompt é
    um problema."""
    try:
        prompt = ler_secoes(texto)
    except PromptInvalido as erro:
        return [str(erro)]
    problemas: list[str] = []
    ids = set(prompt.ids())
    if faltam := [i for i in IDS_V001 if i not in ids]:
        return [f"faltam as seções {faltam}"]

    def secao(id_secao: str) -> str:
        return prompt.secao(id_secao).texto

    def exigir(id_secao: str, *trechos: str) -> None:
        s = secao(id_secao)
        for trecho in trechos:
            if trecho not in s:
                problemas.append(f"seção {id_secao!r} sem {trecho!r}")

    for id_secao in _SECOES_DE_OPCOES:
        s = secao(id_secao)
        problemas.extend(f"seção {id_secao!r} não cobre {tema}" for tema, rx in _TEMAS_DE_OPCOES if not rx.search(s))
    acoes = get_args(RevisaoPosicao.model_fields["acao"].annotation)
    exigir("revisao-carteira", *(f"`{a}`" for a in acoes))
    exigir("vault", "notas_vault")
    resposta = secao("resposta")
    campos = set(Decisao.model_fields) | set(OperacaoNova.model_fields) | set(RevisaoPosicao.model_fields)
    if faltam_campos := sorted(c for c in campos if not re.search(rf"`{c}[`:]", resposta)):
        problemas.append(f"seção 'resposta' não cita os campos da Decisão {faltam_campos}")
    (versao,) = get_args(Decisao.model_fields["versao"].annotation)
    exigir("resposta", f"`versao: {versao}`", f"de 0 a {MAXIMO_NOVAS} operações")
    exigir(
        "risco",
        f"{CASAS_PRECO} casas decimais",
        f"Convicção de {min(CONVICCOES)} a {max(CONVICCOES)}",
        *(f"`referencia_gatilho: {r}`" for r in get_args(ReferenciaGatilho)),
    )
    for nome, regex in _PROIBIDOS:
        if m := regex.search(texto):
            problemas.append(f"{nome} no prompt: {m.group(0)!r} (o prompt vale nos dois modos e em qualquer D)")
    if (tokens := tokens_aprox(texto)) > ORCAMENTO_PROMPT:
        problemas.append(f"prompt com ~{tokens} tokens > orçamento de {ORCAMENTO_PROMPT}")
    return problemas
