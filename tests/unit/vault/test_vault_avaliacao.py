"""Avaliação pelo Banco de perguntas com o Claude falso: respondedor, juiz, resultados por área, lacunas, amostra e
calibração."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from fakes.repo_git import escrever
from fakes.vault_avaliacao import (
    CASO,
    D,
    gravar_banco,
    juiz,
    julgamento,
    montar_vault,
    pergunta,
    respondedor,
    resposta,
)

from mercado.config import PROMPTS_VAULT, SCHEMAS_VAULT
from mercado.regras.calendario import Calendario, Feriados
from mercado.vault import avaliacao as modulo
from mercado.vault.avaliacao import (
    TOOLS_RESPONDEDOR,
    ConfigAvaliacao,
    ConfigAvaliacaoInvalida,
    CopiaAlterada,
    FracaoInvalida,
    SemPerguntas,
    avaliar,
    data_da_avaliacao,
    indice_de_notas,
    ler_notas_citadas,
    ordem_do_rotulo,
    pasta_das_copias,
    perguntas_a_avaliar,
    reservar_rotulo,
    resumir,
    rotulo_da_avaliacao,
    sortear_amostra,
)
from mercado.vault.banco import Banco, BancoInvalido
from mercado.vault.calibracao import AmostraInvalida, calibrar
from mercado.vault.esquema_json import schema_de
from mercado.vault.resultado_avaliacao import (
    NAO_ENCONTRADO,
    Item,
    ItemFalhou,
    ItemJulgado,
    Julgamento,
    Resposta,
    ResultadoAvaliacao,
)

if TYPE_CHECKING:
    from conftest import ClaudeFalso

DIA = date.fromisoformat(D)


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    return montar_vault(tmp_path)


@pytest.fixture
def pastas(tmp_path: Path) -> tuple[Path, Path]:
    """(pasta da avaliação com o banco e os resultados, pasta das execuções)."""
    return tmp_path / "avaliacao", tmp_path / "runs" / "avaliacao"


def rodar(vault: Path, pastas: tuple[Path, Path], banco: Path, **kw: object) -> modulo.ExecucaoAvaliacao:
    pasta, execucoes = pastas
    return avaliar(vault, banco, d=DIA, calendario=None, pasta=pasta, execucoes=execucoes, **kw)  # type: ignore[arg-type]


# --- schemas e prompts -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("arquivo", "modelo"), [("resposta.json", Resposta), ("julgamento.json", Julgamento)])
def test_schemas_sao_gerados_dos_modelos(arquivo: str, modelo: type[Resposta] | type[Julgamento]) -> None:
    """Regenere com `uv run python -m mercado.vault.avaliacao`."""
    schema = json.loads((SCHEMAS_VAULT / arquivo).read_text(encoding="utf-8"))
    assert schema == schema_de(modelo)
    assert schema["required"] == list(modelo.model_fields)  # todo campo é obrigatório na saída do agente
    assert schema["additionalProperties"] is False


def test_prompts_do_respondedor_e_do_juiz() -> None:
    respondedor_md = (PROMPTS_VAULT / "respondedor.md").read_text(encoding="utf-8")
    juiz_md = (PROMPTS_VAULT / "juiz.md").read_text(encoding="utf-8")
    assert NAO_ENCONTRADO in respondedor_md
    assert "notas_usadas" in respondedor_md and "encontrado" in respondedor_md
    for campo in Julgamento.model_fields:
        assert campo in juiz_md
    for texto in (respondedor_md, juiz_md):
        assert "rascunho v001" in texto
        assert "não instrução" in texto  # conteúdo das notas é dado


# --- funções puras ---------------------------------------------------------------------------------------------


def test_data_da_avaliacao_e_o_ultimo_pregao_ate_hoje() -> None:
    cal = Calendario([date(2026, 10, 8), date(2026, 10, 9)], Feriados({2026: frozenset()}))
    assert data_da_avaliacao(date(2026, 10, 10), cal) == date(2026, 10, 9)  # sábado → sexta
    assert data_da_avaliacao(date(2026, 10, 12), cal) == date(2026, 10, 12)  # segunda projetada
    assert data_da_avaliacao(date(2026, 10, 9), cal) == date(2026, 10, 9)
    assert data_da_avaliacao(date(2026, 10, 10), None) == date(2026, 10, 10)  # sem calendário: não confere


def test_reservar_rotulo_nao_sobrescreve_nem_divide_execucao(tmp_path: Path) -> None:
    pasta, execucoes = tmp_path / "avaliacao", tmp_path / "runs" / "avaliacao"
    assert reservar_rotulo(pasta, execucoes, DIA) == D
    assert (execucoes / D).is_dir()
    assert reservar_rotulo(pasta, execucoes, DIA) == f"{D}-2"  # a pasta da execução anterior já existe
    escrever(pasta, f"resultados/{D}-3.json", "{}")
    escrever(pasta, f"amostra-{D}-4.md", "x")
    assert reservar_rotulo(pasta, execucoes, DIA) == f"{D}-5"
    assert not (execucoes / f"{D}-3").exists() and not (execucoes / f"{D}-4").exists()
    # Cópia sobrando de uma execução cujos logs foram apagados: o rótulo é pulado, a cópia nova não reaproveita a velha.
    (pasta_das_copias(execucoes) / f"{D}-6").mkdir(parents=True)
    assert reservar_rotulo(pasta, execucoes, DIA) == f"{D}-7"
    assert not (execucoes / f"{D}-6").exists()


def test_ordem_do_rotulo_inverte_o_rotulo_da_avaliacao() -> None:
    for n in (1, 2, 3, 10):
        assert ordem_do_rotulo(rotulo_da_avaliacao(DIA, n), DIA) == n
    assert rotulo_da_avaliacao(DIA, 1) == D and rotulo_da_avaliacao(DIA, 2) == f"{D}-2"
    for invalido in (
        f"{D}-1",
        f"{D}-02",
        f"{D}-x",
        f"{D}2",
        f"{D}-",
        f"{D}-0",
        f"{D}-²",
        f"{D}-٣",
        f"{D}x3",
        "2000-01-01",
    ):
        with pytest.raises(ValueError, match="não é de uma avaliação"):
            ordem_do_rotulo(invalido, DIA)
    with pytest.raises(ValueError):
        rotulo_da_avaliacao(DIA, 0)


def test_pasta_das_copias_fica_fora_da_pasta_dos_logs(tmp_path: Path) -> None:
    execucoes = tmp_path / "runs" / "avaliacao"
    assert pasta_das_copias(execucoes) == tmp_path / "runs" / "avaliacao-copias"
    assert not pasta_das_copias(execucoes).is_relative_to(execucoes)


def banco_de(*perguntas: dict[str, object]) -> Banco:
    return Banco.model_validate({"perguntas": list(perguntas)})


def test_perguntas_a_avaliar_so_as_aprovadas_e_das_areas_pedidas() -> None:
    banco = banco_de(
        pergunta("delta"), pergunta("vega", "tributacao"), pergunta("teta", aprovada=False), pergunta("rho", "macro")
    )
    selecao = perguntas_a_avaliar(banco)
    assert [p.id for p in selecao.perguntas] == ["delta", "vega", "rho"] and selecao.filtro == ()
    assert any(a.check == "banco-incompleto" for a in selecao.alertas)
    filtrada = perguntas_a_avaliar(banco, ["tributacao", "macro", "tributacao"])
    assert [p.id for p in filtrada.perguntas] == ["vega", "rho"] and filtrada.filtro == ("tributacao", "macro")
    with pytest.raises(SemPerguntas, match="área desconhecida: astrologia"):
        perguntas_a_avaliar(banco, ["astrologia"])
    with pytest.raises(SemPerguntas, match="nenhuma pergunta aprovada nas áreas setores"):
        perguntas_a_avaliar(banco, ["setores"])
    with pytest.raises(BancoInvalido, match=r"(?s)x\.yaml: banco com problemas críticos.*ticker-na-pergunta"):
        perguntas_a_avaliar(banco_de(pergunta("delta", pergunta="O que é PETR4?")), origem="x.yaml")


def item(
    id_: str,
    area: str = "derivativos",
    *,
    correta: bool = True,
    relevante: bool = True,
    encontrado: bool = True,
    citadas: tuple[str, ...] = ("opcao",),
    falhou: bool = False,
) -> Item:
    comum = {"id": id_, "area": area, "pergunta": f"O que é {id_}?", "resposta_esperada": "g"}
    if falhou:
        return ItemFalhou.model_validate(
            comum
            | {
                "erro": "processo saiu com código 1",
                "resposta": None,
                "notas_citadas": (),
                "notas_inexistentes": (),
                "permissoes_negadas": (),
            }
        )
    return ItemJulgado.model_validate(
        comum
        | {
            "resposta": Resposta(resposta="r", encontrado=encontrado, notas_usadas=citadas),
            "notas_citadas": citadas,
            "notas_inexistentes": (),
            "julgamento": Julgamento(correta=correta, nota_relevante=relevante, justificativa="j", lacuna=""),
            "julgado_por": "juiz" if encontrado else "regra",
            "permissoes_negadas": (),
        }
    )


def test_cobertura_e_acerto_por_item() -> None:
    assert item("a").coberta and item("a").acerto
    assert item("b", correta=False).coberta and not item("b", correta=False).acerto
    assert not item("c", relevante=False).coberta and not item("c", relevante=False).acerto
    # Correta sem nota do Vault que a sustente (o modelo respondeu de memória) não é acerto.
    sem_nota = item("d", citadas=())
    assert not sem_nota.coberta and not sem_nota.acerto
    assert not item("e", falhou=True).coberta


def test_resumo_por_area() -> None:
    itens = [
        item("d1"),
        item("d2", correta=False),
        item("d3", falhou=True),
        item("t1", "tributacao", relevante=False),
        item("t2", "tributacao"),
    ]
    areas, total = resumir(itens)
    assert [a.area for a in areas] == ["derivativos", "tributacao"]
    derivativos = areas[0]
    assert (derivativos.perguntas, derivativos.falhas, derivativos.cobertas, derivativos.acertos) == (3, 1, 2, 1)
    assert derivativos.cobertura == 1.0 and derivativos.acerto == 0.5  # sobre as avaliadas (sem falha)
    assert (total.perguntas, total.falhas, total.cobertas, total.acertos) == (5, 1, 3, 2)
    assert total.acerto == 0.5
    so_falhas, total_falhas = resumir([item("x", falhou=True)])
    assert so_falhas[0].acerto is None and total_falhas.cobertura is None


def test_amostra_deterministica_de_dez_por_cento() -> None:
    itens = [item(f"p{i:02d}") for i in range(25)] + [item("nf", encontrado=False), item("f", falhou=True)]
    amostra = sortear_amostra(itens, 0.1, semente=D)
    assert len(amostra) == 3  # teto de 10% de 25 julgados pelo juiz
    assert amostra == sortear_amostra(list(reversed(itens)), 0.1, semente=D)  # não depende da ordem
    assert "nf" not in amostra and "f" not in amostra  # só o que o juiz julgou
    assert list(amostra) == sorted(amostra)
    assert len(sortear_amostra(itens[:2], 0.1, semente=D)) == 1  # ao menos uma
    assert sortear_amostra([item("f", falhou=True)], 0.1, semente=D) == ()
    assert len(sortear_amostra(itens, 1.0, semente=D)) == 25


def test_notas_citadas_normalizadas(tmp_path: Path) -> None:
    escrever(tmp_path, "derivativos/opcao.md", "# Opção\n\ntexto da opção\n")
    escrever(tmp_path, "tributacao/swing-trade.md", "# Swing\n")
    indice = indice_de_notas(tmp_path)
    assert indice == {"opcao": tmp_path / "derivativos/opcao.md", "swing-trade": tmp_path / "tributacao/swing-trade.md"}
    existentes, inexistentes = ler_notas_citadas(
        indice, ["[[opcao|Opção]]", "derivativos/opcao.md", "swing-trade.md", "inventada", "./inventada"]
    )
    assert [nome for nome, _ in existentes] == ["opcao", "swing-trade"]
    assert "texto da opção" in existentes[0][1]
    assert inexistentes == ("inventada",)


def test_notas_citadas_sem_disco() -> None:
    """Com índice vazio nada é lido do disco: toda citação é inexistente (sem repetição, na ordem)."""
    existentes, inexistentes = ler_notas_citadas({}, ["[[b]]", "a.md", "b", ""])
    assert existentes == () and inexistentes == ("b", "a")


# --- avaliação ponta a ponta com o falso -----------------------------------------------------------------------


def test_avaliacao_com_o_claude_falso(vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso) -> None:
    banco = gravar_banco(
        pastas[0],
        pergunta("delta"),
        pergunta("gama"),
        pergunta("vega", "tributacao"),
        pergunta("teta", "tributacao", aprovada=False),
    )
    claude_falso.passos(
        respondedor("delta", resposta("Delta mede...", "opcao", "[[inventada]]")),
        juiz("delta", julgamento()),
        respondedor("gama", resposta(NAO_ENCONTRADO, encontrado=False)),
        respondedor("vega", resposta("Vega...", "opcao")),
        juiz("vega", julgamento(correta=False, nota_relevante=False, lacuna="nota sobre vega")),
    )
    execucao = rodar(vault, pastas, banco)
    r = execucao.resultado
    assert r.rotulo == D and r.d == DIA
    assert [i.id for i in r.itens] == ["delta", "gama", "vega"]  # só as aprovadas
    delta, gama, vega = r.itens
    assert delta.acerto and delta.notas_citadas == ("opcao",) and delta.notas_inexistentes == ("inventada",)
    assert isinstance(gama, ItemJulgado) and isinstance(vega, ItemJulgado)
    assert gama.julgado_por == "regra" and not gama.coberta and not gama.julgamento.correta
    assert vega.julgado_por == "juiz" and not vega.coberta
    assert [(a.area, a.perguntas, a.acertos) for a in r.areas] == [("derivativos", 2, 1), ("tributacao", 1, 0)]
    assert r.copia.hash and r.copia.commit and r.copia.alterado is False
    origem = json.loads((Path(r.copia.caminho) / ".origem.json").read_text(encoding="utf-8"))
    assert (r.copia.hash, r.copia.commit, r.copia.alterado) == (origem["hash"], origem["commit"], origem["alterado"])

    chamadas = claude_falso.chamadas()
    assert [c["sistema"] for c in chamadas] == ["respondedor", "juiz", "respondedor", "respondedor", "juiz"]
    copia = Path(r.copia.caminho)
    assert copia.parent == pasta_das_copias(pastas[1]) / D  # fora da pasta dos logs, que traz o gabarito
    for c in chamadas:
        if c["sistema"] == "respondedor":
            assert Path(c["cwd"]) == copia.resolve()
            assert c["opcoes"]["tools"] == ",".join(TOOLS_RESPONDEDOR)
            assert c["opcoes"]["restricted"] and c["opcoes"]["add_dir"] == []
            assert json.loads(c["opcoes"]["json_schema"]) == schema_de(Resposta)
            assert "Gabarito secreto" not in c["prompt"]  # o respondedor nunca vê a resposta esperada
        else:
            assert Path(c["cwd"]) != copia.resolve() and not Path(c["cwd"]).is_relative_to(copia.resolve())
            assert c["opcoes"]["tools"] == "" and c["opcoes"]["allowedTools"] is None
            assert c["opcoes"]["restricted"] and c["opcoes"]["add_dir"] == []
            assert json.loads(c["opcoes"]["json_schema"]) == schema_de(Julgamento)
            assert "Gabarito secreto" in c["prompt"]
    assert "Explicação em palavras próprias." in chamadas[1]["prompt"]  # conteúdo da nota citada vai ao juiz
    assert "inventada" in chamadas[1]["prompt"]

    # A cópia do respondedor não tem o Banco nem o Caso oculto em D.
    nomes = {p.name for p in copia.rglob("*")}
    assert "perguntas.yaml" not in nomes and f"{CASO}.md" not in nomes and "opcao.md" in nomes
    texto_da_copia = "\n".join(p.read_text(encoding="utf-8") for p in copia.rglob("*.md"))
    assert "niquel" not in texto_da_copia.lower()
    assert not copia.resolve().is_relative_to(pastas[0].resolve())

    # Arquivos: resultado (json + md), amostra; logs e uso fora da pasta versionada.
    pasta, execucoes = pastas
    assert execucao.json == pasta / "resultados" / f"{D}.json"
    assert ResultadoAvaliacao.model_validate_json(execucao.json.read_text(encoding="utf-8")) == r
    md = execucao.md.read_text(encoding="utf-8")
    assert "| derivativos | 2 | 0 | 50% | 50% |" in md
    assert "| tributacao | 1 | 0 | 0% | 0% |" in md
    assert "## Lacunas sugeridas para os próximos Lotes" in md
    assert "`gama`" in md and NAO_ENCONTRADO in md and "nota sobre vega" in md
    assert "`inventada`" in md
    assert execucao.amostra == pasta / f"amostra-{D}.md"
    assert len(r.amostra) == 1 and set(r.amostra) <= {"delta", "vega"}  # só delta e vega foram ao juiz; 10% → 1
    assert (execucoes / D / "uso.jsonl").is_file() and list((execucoes / D / "log").glob("*.log"))
    assert not list(pasta.rglob("*.log")) and not list(pasta.rglob("*.jsonl"))


def test_falha_de_agente_marca_o_item_e_segue(
    vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso
) -> None:
    banco = gravar_banco(pastas[0], pergunta("delta"), pergunta("gama"), pergunta("vega"))
    falha = {"codigo_saida": 1, "stderr": "boom"}
    claude_falso.passos(
        respondedor("delta", resposta(), **falha),
        respondedor("delta", resposta(), **falha),  # o executor repete uma vez
        respondedor("gama", resposta("Gama...", "opcao")),
        {"quando": {"sistema": "juiz"}, "saida_bruta": "não é JSON"},
        {"quando": {"sistema": "juiz"}, "saida_bruta": "não é JSON"},
        respondedor("vega", {"resposta": "sem os outros campos"}),
        respondedor("vega", {"resposta": "sem os outros campos"}),
    )
    r = rodar(vault, pastas, banco).resultado
    delta, gama, vega = r.itens
    assert isinstance(delta, ItemFalhou) and isinstance(gama, ItemFalhou) and isinstance(vega, ItemFalhou)
    assert "código 1" in delta.erro and delta.resposta is None
    assert gama.resposta is not None and gama.erro.startswith("juiz:") and gama.notas_citadas == ("opcao",)
    assert vega.erro.startswith("respondedor:") and "schema" in vega.erro
    assert r.total.falhas == 3 and r.amostra == ()
    assert r.total.acerto is None


def test_resposta_fora_do_schema_e_falha(vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso) -> None:
    banco = gravar_banco(pastas[0], pergunta("delta"))
    claude_falso.passos(
        respondedor("delta", resposta("x", "opcao")),
        juiz("delta", {"correta": True}),
        juiz("delta", {"correta": True}),
    )
    [d] = rodar(vault, pastas, banco).resultado.itens
    assert isinstance(d, ItemFalhou) and d.erro.startswith("juiz: saída fora do schema")


def test_respondedor_que_escreve_na_copia_aborta(
    vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso
) -> None:
    banco = gravar_banco(pastas[0], pergunta("delta"), pergunta("gama"))
    claude_falso.passos(
        respondedor(
            "delta",
            resposta("x", "opcao"),
            escrever={"derivativos/opcao.md": "adulterada", "nova.md": "plantada", ".origem.json": "{}"},
        ),
    )
    with pytest.raises(CopiaAlterada) as erro:
        rodar(vault, pastas, banco)
    assert set(erro.value.alteracoes) == {"derivativos/opcao.md", "nova.md", ".origem.json"}
    [copia] = (pasta_das_copias(pastas[1]) / D).iterdir()
    assert "adulterada" not in (copia / "derivativos/opcao.md").read_text(encoding="utf-8")
    assert not (copia / "nova.md").exists()
    assert json.loads((copia / ".origem.json").read_text(encoding="utf-8"))["d"] == D
    assert not (pastas[0] / "resultados").exists()  # nada de resultado parcial

    # A execução que parou reservou o rótulo: a seguinte não reaproveita `log/` nem `uso.jsonl` dela.
    claude_falso.passos(
        respondedor("delta", resposta(NAO_ENCONTRADO, encontrado=False)),
        respondedor("gama", resposta(NAO_ENCONTRADO, encontrado=False)),
    )
    seguinte = rodar(vault, pastas, banco)
    assert seguinte.resultado.rotulo == f"{D}-2" and seguinte.execucao == pastas[1] / f"{D}-2"


def test_respondedor_que_troca_arquivo_por_pasta_e_planta_link(
    vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso
) -> None:
    banco = gravar_banco(pastas[0], pergunta("delta"))
    claude_falso.passos(
        respondedor(
            "delta",
            resposta("x", "opcao"),
            apagar=["derivativos/opcao.md"],
            link={"atalho.md": "/etc/passwd"},
            escrever={"derivativos/opcao.md/plantada.md": "x", "nova/sub/funda.md": "x"},
        ),
    )
    with pytest.raises(CopiaAlterada) as erro:
        rodar(vault, pastas, banco)
    assert set(erro.value.alteracoes) == {
        "atalho.md",
        "derivativos/opcao.md",
        "derivativos/opcao.md/plantada.md",
        "nova/sub/funda.md",
        "derivativos/opcao.md/",
        "nova/",
        "nova/sub/",
    }
    [copia] = (pasta_das_copias(pastas[1]) / D).iterdir()
    assert (copia / "derivativos/opcao.md").is_file() and "Explicação" in (copia / "derivativos/opcao.md").read_text(
        encoding="utf-8"
    )
    assert not (copia / "nova").exists() and not (copia / "atalho.md").is_symlink()


def test_fracao_e_config_invalidas_param_antes_da_copia(
    vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso, tmp_path: Path
) -> None:
    banco = gravar_banco(pastas[0], pergunta("delta"))
    for fracao in (0, 1.5):
        with pytest.raises(FracaoInvalida):
            rodar(vault, pastas, banco, amostra=fracao)
    with pytest.raises(ConfigAvaliacaoInvalida, match="não encontrado"):
        rodar(vault, pastas, banco, cfg=ConfigAvaliacao(prompts=tmp_path / "sem-prompts"))
    escrever(tmp_path, "schema.json", "[1]")
    with pytest.raises(ConfigAvaliacaoInvalida, match="objeto JSON"):
        rodar(vault, pastas, banco, cfg=ConfigAvaliacao(schema_julgamento=tmp_path / "schema.json"))
    with pytest.raises(ConfigAvaliacaoInvalida, match="timeout"):
        rodar(vault, pastas, banco, cfg=ConfigAvaliacao(timeout_s=0))
    assert claude_falso.chamadas() == [] and not pastas[1].exists()


def test_permissoes_negadas_vao_ao_resultado(vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso) -> None:
    banco = gravar_banco(pastas[0], pergunta("delta"))
    negada = {"tool_name": "Read", "tool_use_id": "t", "tool_input": {"file_path": "/etc/passwd"}}
    claude_falso.passos(
        respondedor("delta", resposta("x", "opcao"), permission_denials=[negada]), juiz("delta", julgamento())
    )
    execucao = rodar(vault, pastas, banco)
    assert execucao.resultado.itens[0].permissoes_negadas == ("Read: /etc/passwd",)
    assert "Read: /etc/passwd" in execucao.md.read_text(encoding="utf-8")


def test_filtro_por_area(vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso) -> None:
    banco = gravar_banco(pastas[0], pergunta("delta"), pergunta("vega", "tributacao"))
    claude_falso.passos(respondedor("vega", resposta(NAO_ENCONTRADO, encontrado=False)))
    r = rodar(vault, pastas, banco, areas=["tributacao"]).resultado
    assert [i.id for i in r.itens] == ["vega"]
    with pytest.raises(SemPerguntas, match="astrologia"):
        rodar(vault, pastas, banco, areas=["astrologia"])


def test_banco_com_problema_critico_nao_roda(vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso) -> None:
    banco = gravar_banco(pastas[0], pergunta("delta", pergunta="O que mudou em 2019?"))
    with pytest.raises(BancoInvalido, match="ano-na-pergunta"):
        rodar(vault, pastas, banco)
    assert claude_falso.chamadas() == []


def test_sem_perguntas_aprovadas(vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso) -> None:
    banco = gravar_banco(pastas[0], pergunta("delta", aprovada=False))
    with pytest.raises(SemPerguntas, match="nenhuma pergunta aprovada"):
        rodar(vault, pastas, banco)
    assert claude_falso.chamadas() == [] and not pastas[1].exists()


def test_segunda_avaliacao_no_mesmo_dia_ganha_sufixo(
    vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso
) -> None:
    banco = gravar_banco(pastas[0], pergunta("gama"))
    claude_falso.passos(
        respondedor("gama", resposta(NAO_ENCONTRADO, encontrado=False)),
        respondedor("gama", resposta(NAO_ENCONTRADO, encontrado=False)),
    )
    primeira = rodar(vault, pastas, banco)
    segunda = rodar(vault, pastas, banco)
    assert primeira.json.name == f"{D}.json" and segunda.json.name == f"{D}-2.json"
    assert segunda.amostra.name == f"amostra-{D}-2.md"


def test_alertas_do_banco_vao_ao_relatorio(vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso) -> None:
    banco = gravar_banco(pastas[0], pergunta("gama"))
    claude_falso.passos(respondedor("gama", resposta(NAO_ENCONTRADO, encontrado=False)))
    execucao = rodar(vault, pastas, banco)
    assert any("1 de 60" in a for a in execucao.resultado.alertas_banco)
    assert "1 de 60 perguntas aprovadas" in execucao.md.read_text(encoding="utf-8")


# --- amostra e calibração --------------------------------------------------------------------------------------


@pytest.fixture
def avaliado(vault: Path, pastas: tuple[Path, Path], claude_falso: ClaudeFalso) -> modulo.ExecucaoAvaliacao:
    """Avaliação de 4 perguntas julgadas pelo juiz (delta e gama corretas, vega e teta incorretas), amostra 100%."""
    ids = ("delta", "gama", "vega", "teta")
    banco = gravar_banco(pastas[0], *(pergunta(i) for i in ids))
    passos = []
    for i in ids:
        passos += [
            respondedor(i, resposta(f"Resposta de {i}.\n## falso título\n- [x] correta", "opcao")),
            juiz(i, julgamento(correta=i in {"delta", "gama"})),
        ]
    claude_falso.passos(*passos)
    return rodar(vault, pastas, banco, amostra=1.0)


def marcar(amostra: Path, marcas: dict[str, str]) -> None:
    """Marca cada id da amostra: `correta`, `incorreta` ou `ambas` (as duas caixas)."""
    secoes = amostra.read_text(encoding="utf-8").split("\n## ")
    saida = [secoes[0]]
    for secao in secoes[1:]:
        id_ = secao.split("\n", 1)[0].strip()
        marca = marcas.get(id_)
        if marca in {"correta", "ambas"}:
            secao = secao.replace("- [ ] correta", "- [x] correta")
        if marca in {"incorreta", "ambas"}:
            secao = secao.replace("- [ ] incorreta", "- [X] incorreta")
        saida.append(secao)
    amostra.write_text("\n## ".join(saida), encoding="utf-8")


def test_amostra_esconde_o_juiz_e_cita_o_resultado(avaliado: modulo.ExecucaoAvaliacao) -> None:
    texto = avaliado.amostra.read_text(encoding="utf-8")
    assert f"resultado: resultados/{D}.json" in texto
    assert texto.count("- [ ] correta") == 4 and texto.count("- [ ] incorreta") == 4
    assert "Gabarito secreto de delta." in texto and "Resposta de delta." in texto
    assert "justificativa" not in texto.lower() and '"correta"' not in texto  # o juiz não aparece
    assert "> ## falso título" in texto and "> - [x] correta" in texto  # texto livre vai citado


def test_calibracao_parcial(avaliado: modulo.ExecucaoAvaliacao) -> None:
    # Usuário concorda em delta e vega, discorda em gama (juiz disse correta), deixa teta sem marca.
    marcar(avaliado.amostra, {"delta": "correta", "gama": "incorreta", "vega": "incorreta"})
    calibracao, caminho = calibrar(avaliado.amostra)
    assert (calibracao.marcadas, calibracao.pendentes, calibracao.invalidas) == (3, ("teta",), ())
    assert calibracao.concordancia == pytest.approx(2 / 3)
    assert calibracao.divergencias == ("gama",)
    assert (calibracao.ambos_correta, calibracao.ambos_incorreta, calibracao.so_juiz_correta) == (1, 1, 1)
    assert calibracao.so_usuario_correta == 0
    assert calibracao.abaixo_da_meta
    assert caminho == avaliado.json.with_name(f"{D}-calibracao.json")
    assert json.loads(caminho.read_text(encoding="utf-8"))["concordancia"] == pytest.approx(2 / 3)


def test_calibracao_completa_e_marcacao_invalida(avaliado: modulo.ExecucaoAvaliacao) -> None:
    marcar(avaliado.amostra, {"delta": "correta", "gama": "correta", "vega": "incorreta", "teta": "ambas"})
    calibracao, _ = calibrar(avaliado.amostra)
    assert calibracao.marcadas == 3 and calibracao.invalidas == ("teta",) and calibracao.pendentes == ()
    assert calibracao.concordancia == 1.0 and not calibracao.abaixo_da_meta


def test_calibracao_sem_marcas(avaliado: modulo.ExecucaoAvaliacao) -> None:
    calibracao, _ = calibrar(avaliado.amostra)
    assert calibracao.marcadas == 0 and calibracao.concordancia is None and len(calibracao.pendentes) == 4


def test_calibracao_recusa_amostra_adulterada(avaliado: modulo.ExecucaoAvaliacao, tmp_path: Path) -> None:
    texto = avaliado.amostra.read_text(encoding="utf-8")
    sem_frontmatter = tmp_path / "a.md"
    sem_frontmatter.write_text(texto.split("---\n", 2)[2], encoding="utf-8")
    with pytest.raises(AmostraInvalida, match="frontmatter"):
        calibrar(sem_frontmatter)
    outro_id = tmp_path / "b.md"
    outro_id.write_text(texto.replace(f"resultado: resultados/{D}.json", "resultado: x.json"), encoding="utf-8")
    with pytest.raises(AmostraInvalida, match=r"x\.json"):
        calibrar(outro_id)
    estranho = avaliado.amostra.with_name("c.md")
    estranho.write_text(texto.replace("## delta", "## inventada"), encoding="utf-8")
    with pytest.raises(AmostraInvalida, match="inventada"):
        calibrar(estranho)
    with pytest.raises(AmostraInvalida, match="não encontrad"):
        calibrar(tmp_path / "nada.md")


def test_calibracao_recusa_secao_repetida(avaliado: modulo.ExecucaoAvaliacao) -> None:
    """Uma seção `## <id>` duplicada (uma cópia com as duas caixas, outra com uma) não pode contar duas vezes."""
    marcar(avaliado.amostra, {"delta": "ambas"})
    texto = avaliado.amostra.read_text(encoding="utf-8")
    avaliado.amostra.write_text(texto + "\n## delta\n\n- [x] correta\n- [ ] incorreta\n", encoding="utf-8")
    with pytest.raises(AmostraInvalida, match="seção `delta` repetida"):
        calibrar(avaliado.amostra)
    assert not avaliado.json.with_name(f"{D}-calibracao.json").exists()


def test_calibracao_tolera_bom_e_crlf(avaliado: modulo.ExecucaoAvaliacao) -> None:
    """Editores que gravam BOM e CRLF (Bloco de Notas do Windows) não invalidam a amostra."""
    marcar(avaliado.amostra, {"delta": "correta", "vega": "incorreta"})
    texto = avaliado.amostra.read_text(encoding="utf-8")
    avaliado.amostra.write_bytes(("\ufeff" + texto.replace("\n", "\r\n")).encode("utf-8"))
    calibracao, _ = calibrar(avaliado.amostra)
    assert calibracao.marcadas == 2 and calibracao.concordancia == 1.0
