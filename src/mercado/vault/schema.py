"""Schemas pydantic do frontmatter das notas do Vault, um por tipo (techspec, "Modelos de Dados").

Campos comuns a todos os tipos, exceto `diario`: `tipo`, `area`, `tags`, `confianca` (alta|media|baixa),
`status` (rascunho|verificada|aprovada) e `lote` (Lote de curadoria de origem, em kebab-case). `fontes`
(URL + data de consulta) é obrigatório e não vazio em conceito, caso, regra, setor e fonte; em moc e
licao é opcional. Específicos:

- caso: `data_conhecimento` (data em que o fato ficou público);
- regra: `vigencia: {inicio, fim}` (`fim` nulo = ainda vigente);
- licao: `rodada`, `split` (só `treino`: Lições nascem de evidência do Treino), `periodo_evidencia:
  {inicio, fim}` e `conceitos` (wikilinks `"[[nota]]"` para os conceitos que a Lição corrige);
- diario: formato do PRD `modo-ao-vivo` (`data`, `versao`, `status` completo|parcial|falha|atrasado), sem
  os campos de curadoria, porque o Diário não passa por Lote nem entra na cópia do analista.

Campos desconhecidos são rejeitados (pegam erros de digitação e campos de outro tipo, como um conceito com
`data_conhecimento`), exceto `aliases` e `cssclasses`, que o próprio Obsidian grava. Datas são estritas:
só `datetime.date` (o YAML já entrega `2015-03-27` assim); `2015` ou `"ontem"` não são datas, e data com
hora é rejeitada. URLs ficam exatamente como citadas (o verificador abre a URL da nota).

`lote` é obrigatório em toda nota curada, inclusive nos mapas (MOCs). O valor `estrutura-000` é o **Lote de
bootstrap reservado**: marca os mapas estruturais criados junto com o Vault (`00-mapa.md` e os `mapa-*.md`),
que nunca vieram de um Lote de curadoria. A integridade e o `aprovar` (Tarefas 2.0 e 5.0) devem tratá-lo como
legítimo e nenhum Lote real pode usar esse nome.

Na Lição, `lote` está sobrecarregado: guarda o Ciclo/iteração do revisor que a escreveu (ex.: `revisor-c001`),
não um Lote de curadoria do CONTEXT.md. A sobrecarga é provisória e se resolve junto com a pendência do
formato da Lição (a techspec do `revisor` usa `versao_origem`). Os campos de evidência da Lição (`rodada`,
`split`, `periodo_evidencia`) não podem chegar ao analista: o `materializar` (Tarefa 3.0) tem de retirá-los
da cópia, além de `lote`, `status` e `confianca`.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError, model_validator
from pydantic_core import ErrorDetails

from mercado.vault.nota import Nota

AreaNucleo = Literal[
    "fundamentalista",
    "tecnica",
    "macro",
    "micro",
    "derivativos",
    "estrategias-opcoes",
    "risco",
    "b3-regras",
    "tributacao",
    "setores",
    "comportamental",
    "academico",
]
"""As 12 áreas do núcleo v1 (RF-06). O nome de cada área é também o nome da pasta em `knowledge/`."""

AreaGeral = Literal["geral"]
"""Área de notas transversais: o mapa raiz, os mapas de casos e de fontes, notas de fonte gerais."""

Area = AreaNucleo | AreaGeral
AREAS: tuple[str, ...] = get_args(AreaNucleo)
"""As 12 áreas do núcleo, derivadas de `AreaNucleo` (fonte única): pastas e mapas exigidos em `knowledge/`."""

TipoNota = Literal["conceito", "caso", "regra", "setor", "moc", "licao", "diario", "fonte"]
Confianca = Literal["alta", "media", "baixa"]
StatusNota = Literal["rascunho", "verificada", "aprovada"]
StatusDiario = Literal["completo", "parcial", "falha", "atrasado"]

Data = Annotated[date, Field(strict=True)]
Kebab = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
Tag = Annotated[str, StringConstraints(pattern=r"^[^\s#,]+$")]
Url = Annotated[str, StringConstraints(pattern=r"^https?://\S+$")]
Wikilink = Annotated[str, StringConstraints(pattern=r"^\[\[[^\[\]]+\]\]$")]


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Fonte(_Modelo):
    url: Url
    consultado_em: Data
    titulo: str | None = None


class Periodo(_Modelo):
    inicio: Data
    fim: Data

    @model_validator(mode="after")
    def _ordem(self) -> Self:
        if self.fim < self.inicio:
            raise ValueError(f"fim ({self.fim}) antes do inicio ({self.inicio})")
        return self


class Vigencia(_Modelo):
    inicio: Data
    fim: Data | None = None

    @model_validator(mode="after")
    def _ordem(self) -> Self:
        if self.fim is not None and self.fim < self.inicio:
            raise ValueError(f"fim ({self.fim}) antes do inicio ({self.inicio})")
        return self


class _Obsidian(_Modelo):
    """Campos que o Obsidian grava por conta própria (Properties)."""

    aliases: tuple[str, ...] = ()
    cssclasses: tuple[str, ...] = ()


class _Curada(_Obsidian):
    """Campos comuns às notas que passam por Lote de curadoria (ou pelo revisor, no caso das Lições)."""

    area: Area
    tags: tuple[Tag, ...]
    confianca: Confianca
    status: StatusNota
    lote: Kebab


class _ComFontes(_Curada):
    fontes: tuple[Fonte, ...] = Field(min_length=1)


class Conceito(_ComFontes):
    tipo: Literal["conceito"]


class Setor(_ComFontes):
    tipo: Literal["setor"]


class NotaFonte(_ComFontes):
    tipo: Literal["fonte"]


class Caso(_ComFontes):
    tipo: Literal["caso"]
    data_conhecimento: Data


class Regra(_ComFontes):
    tipo: Literal["regra"]
    vigencia: Vigencia


class Moc(_Curada):
    tipo: Literal["moc"]
    fontes: tuple[Fonte, ...] = ()


class Licao(_Curada):
    """Lição do revisor.

    Sobrecarga provisória: aqui `lote` é o Ciclo/iteração do revisor (ex.: `revisor-c001`), não um Lote de
    curadoria (CONTEXT.md). Resolve-se com a pendência do formato da Lição (techspec do `revisor`:
    `versao_origem`). `rodada`, `split` e `periodo_evidencia` são evidência: o `materializar` os retira.
    """

    tipo: Literal["licao"]
    fontes: tuple[Fonte, ...] = ()
    rodada: Kebab
    split: Literal["treino"]
    periodo_evidencia: Periodo
    conceitos: tuple[Wikilink, ...] = Field(min_length=1)


class Diario(_Obsidian):
    tipo: Literal["diario"]
    data: Data
    versao: Annotated[str, StringConstraints(pattern=r"^v\d{3,}$")]
    status: StatusDiario
    tags: tuple[Tag, ...] = ()


ModeloNota = Annotated[
    Conceito | Caso | Regra | Setor | Moc | Licao | Diario | NotaFonte,
    Field(discriminator="tipo"),
]
_ADAPTADOR: TypeAdapter[ModeloNota] = TypeAdapter(ModeloNota)


class FrontmatterInvalido(ValueError):
    """Frontmatter ausente, ilegível ou fora do schema do tipo. `erros` = [(campo, mensagem)]."""

    def __init__(self, erros: list[tuple[str, str]], caminho: Path | None = None) -> None:
        self.erros = erros
        self.caminho = caminho
        onde = f"{caminho.as_posix()}: " if caminho is not None else ""
        detalhes = "; ".join(f"{campo}: {msg}" if campo else msg for campo, msg in erros)
        super().__init__(f"{onde}frontmatter inválido — {detalhes}")


_ERROS_DO_DISCRIMINADOR = frozenset({"union_tag_invalid", "union_tag_not_found"})


def _campo(err: ErrorDetails) -> str:
    # Nos erros de um membro da união discriminada, loc[0] é sempre a tag (ex.: ('caso', 'data_conhecimento')).
    # Os erros do próprio discriminador (`tipo` ausente ou desconhecido) não têm loc de membro.
    loc = err["loc"] if err["type"] in _ERROS_DO_DISCRIMINADOR else err["loc"][1:]
    return ".".join(str(p) for p in loc)


def validar_frontmatter(meta: Mapping[str, object], *, caminho: Path | None = None) -> ModeloNota:
    """Valida o frontmatter bruto pelo schema do seu `tipo`; levanta `FrontmatterInvalido`."""
    try:
        return _ADAPTADOR.validate_python(dict(meta))
    except ValidationError as e:
        # Erros sem `loc` são do discriminador: `tipo` ausente ou desconhecido.
        erros = [(_campo(err) or "tipo", err["msg"]) for err in e.errors()]
        raise FrontmatterInvalido(erros, caminho) from e


def validar_nota(nota: Nota) -> ModeloNota:
    """Valida o frontmatter de uma `Nota` lida do disco (um erro de leitura também vira `FrontmatterInvalido`)."""
    if nota.erro is not None:
        raise FrontmatterInvalido([("", nota.erro)], nota.caminho)
    return validar_frontmatter(nota.meta, caminho=nota.caminho)
