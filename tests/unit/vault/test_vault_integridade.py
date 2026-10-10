"""Checks de integridade do Vault (RF-20): um teste por check, com Vault mínimo defeituoso e limpo."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from mercado.problemas import Problema, Severidade
from mercado.vault.integridade import (
    Permitido,
    PermitidosInvalido,
    carregar_permitidos,
    checar,
    checar_vault,
    listar_anexos,
)
from mercado.vault.nota import listar_notas

FONTES = [{"url": "https://www.b3.com.br/pt_br/2015/opcoes", "consultado_em": date(2026, 10, 9)}]


def meta(tipo: str, *, sem: tuple[str, ...] = (), **extra: Any) -> dict[str, Any]:
    """Frontmatter válido do tipo, aprovado; `sem` tira campos e `extra` acrescenta ou troca."""
    if tipo == "diario":
        m: dict[str, Any] = {"tipo": tipo, "data": date(2026, 10, 9), "versao": "v001", "status": "completo"}
    else:
        m = {
            "tipo": tipo,
            "area": "derivativos",
            "tags": ["opcoes"],
            "confianca": "alta",
            "status": "aprovada",
            "lote": "derivativos-001",
        }
        if tipo in {"conceito", "caso", "regra", "setor", "fonte"}:
            m["fontes"] = FONTES
        if tipo == "caso":
            m["data_conhecimento"] = date(2015, 3, 27)
        if tipo == "regra":
            m["vigencia"] = {"inicio": date(2005, 1, 1), "fim": None}
        if tipo == "licao":
            m |= {
                "lote": "revisor-c001",
                "rodada": "r-0001",
                "split": "treino",
                "periodo_evidencia": {"inicio": date(2014, 1, 2), "fim": date(2015, 6, 30)},
                "conceitos": ["[[delta]]"],
            }
    m |= extra
    for campo in sem:
        del m[campo]
    return m


def escrever(raiz: Path, relativo: str, corpo: str, frontmatter: dict[str, Any] | None) -> Path:
    caminho = raiz / relativo
    caminho.parent.mkdir(parents=True, exist_ok=True)
    texto = corpo
    if frontmatter is not None:
        texto = "---\n" + yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False) + "---\n" + corpo
    caminho.write_text(texto, encoding="utf-8")
    return caminho


@pytest.fixture
def raiz(tmp_path: Path) -> Path:
    """Vault mínimo limpo: mapa raiz → conceito `delta` ↔ caso `crise-2008`."""
    r = tmp_path / "knowledge"
    escrever(r, "00-mapa.md", "# Mapa\n\n- [[delta]]\n- [[crise-2008]]\n", meta("moc", area="geral"))
    escrever(
        r,
        "derivativos/delta.md",
        "# Delta\n\nSensibilidade ao preço. Exemplo histórico: [[crise-2008|a crise financeira]].\n\n"
        "## Fontes\n\n- B3 — https://www.b3.com.br/2015/delta (consultado em 2026-10-09)\n",
        meta("conceito"),
    )
    escrever(r, "casos/crise-2008.md", "# Crise de 2008\n\nEm 2008 a PETR4 caiu. Ver [[delta]].\n", meta("caso"))
    return r


def rodar(raiz: Path, permitidos: tuple[Permitido, ...] = (), *, incluir_staging: bool = False) -> list[Problema]:
    notas = listar_notas(raiz, incluir_staging=incluir_staging)
    anexos = listar_anexos(raiz, incluir_staging=incluir_staging)
    return checar(notas, raiz=raiz, anexos=anexos, permitidos=permitidos)


def checks(problemas: list[Problema]) -> list[tuple[str, str]]:
    return [(p.check, p.onde) for p in problemas]


def test_vault_limpo_nao_tem_problemas(raiz: Path) -> None:
    assert rodar(raiz) == []


def test_todo_problema_e_critico(raiz: Path) -> None:
    escrever(raiz, "derivativos/gama.md", "Em 2015 [[nada]].", meta("conceito", sem=("fontes",)))
    problemas = rodar(raiz)
    assert problemas
    assert {p.severidade for p in problemas} == {Severidade.CRITICO}


# --- links quebrados -------------------------------------------------------------------------------


def test_link_quebrado_com_trecho(raiz: Path) -> None:
    escrever(raiz, "derivativos/delta.md", "Ver [[gama|a gama]] e [[delta]].\n", meta("conceito"))
    (p,) = rodar(raiz)
    assert (p.check, p.onde, p.trecho) == ("link-quebrado", "derivativos/delta.md", "[[gama|a gama]]")
    assert "gama" in p.descricao


def test_link_com_pasta_e_secao_resolve_pelo_nome(raiz: Path) -> None:
    escrever(raiz, "derivativos/delta.md", "Ver [[casos/crise-2008#Contexto]].\n", meta("conceito"))
    assert rodar(raiz) == []


def test_link_quebrado_no_frontmatter_da_licao(raiz: Path) -> None:
    escrever(raiz, "licoes/licao-a.md", "Regra geral.\n", meta("licao", conceitos=["[[delta]]", "[[sumiu]]"]))
    escrever(raiz, "00-mapa.md", "- [[delta]]\n- [[crise-2008]]\n- [[licao-a]]\n", meta("moc", area="geral"))
    (p,) = rodar(raiz)
    assert (p.check, p.onde, p.trecho) == ("link-quebrado", "licoes/licao-a.md", "[[sumiu]]")


def test_link_para_anexo_existente_e_ausente(raiz: Path) -> None:
    (raiz / "derivativos" / "payoff.png").write_bytes(b"\x89PNG")
    escrever(raiz, "derivativos/delta.md", "![[payoff.png]] e ![[sumiu.png]]\n", meta("conceito"))
    (p,) = rodar(raiz)
    assert (p.check, p.trecho) == ("link-quebrado", "![[sumiu.png]]")


def test_anexo_do_staging_so_vale_com_incluir_staging(raiz: Path) -> None:
    (raiz / "_lotes" / "derivativos-002").mkdir(parents=True)
    (raiz / "_lotes" / "derivativos-002" / "payoff.png").write_bytes(b"\x89PNG")
    escrever(raiz, "derivativos/delta.md", "![[payoff.png]] [[crise-2008]]\n", meta("conceito"))
    assert checks(rodar(raiz)) == [("link-quebrado", "derivativos/delta.md")]
    assert rodar(raiz, incluir_staging=True) == []


@pytest.mark.parametrize("pasta", ["_config", "_modelos", "licoes/_evidencia", ".obsidian"])
def test_arquivo_fora_do_vault_nao_e_anexo(raiz: Path, pasta: str) -> None:
    (raiz / pasta).mkdir(parents=True)
    (raiz / pasta / "dados.csv").write_text("x\n", encoding="utf-8")
    escrever(raiz, "derivativos/delta.md", "![[dados.csv]] [[crise-2008]]\n", meta("conceito"))
    assert checks(rodar(raiz)) == [("link-quebrado", "derivativos/delta.md")]
    assert checks(rodar(raiz, incluir_staging=True)) == [("link-quebrado", "derivativos/delta.md")]


def test_link_para_nota_do_staging_e_quebrado_sem_incluir_staging(raiz: Path) -> None:
    escrever(raiz, "_lotes/derivativos-002/gama.md", "Ver [[delta]].\n", meta("conceito", status="rascunho"))
    escrever(raiz, "00-mapa.md", "- [[delta]]\n- [[crise-2008]]\n- [[gama]]\n", meta("moc", area="geral"))
    assert checks(rodar(raiz)) == [("link-quebrado", "00-mapa.md")]


# --- frontmatter -----------------------------------------------------------------------------------


def test_frontmatter_ausente(raiz: Path) -> None:
    escrever(raiz, "derivativos/delta.md", "# Delta sem frontmatter\n\n[[crise-2008]]\n", None)
    (p,) = rodar(raiz)
    assert (p.check, p.onde) == ("frontmatter", "derivativos/delta.md")
    assert "ausente" in p.descricao


def test_frontmatter_ilegivel(raiz: Path) -> None:
    (raiz / "derivativos" / "delta.md").write_text("---\ntipo: [conceito\n---\n[[crise-2008]]\n", encoding="utf-8")
    (p,) = rodar(raiz)
    assert (p.check, p.onde) == ("frontmatter", "derivativos/delta.md")
    assert "YAML" in p.descricao


def test_frontmatter_invalido_mostra_campo_e_valor(raiz: Path) -> None:
    escrever(raiz, "derivativos/delta.md", "[[crise-2008]]\n", meta("conceito", confianca="altissima"))
    (p,) = rodar(raiz)
    assert (p.check, p.trecho) == ("frontmatter", "confianca: altissima")
    assert "confianca" in p.descricao


def test_frontmatter_invalido_em_campo_aninhado(raiz: Path) -> None:
    fontes = [{"url": "ftp://x", "consultado_em": date(2026, 10, 9)}]
    escrever(raiz, "derivativos/delta.md", "[[crise-2008]]\n", meta("conceito", fontes=fontes))
    (p,) = rodar(raiz)
    assert (p.check, p.trecho) == ("frontmatter", "fontes.0.url: ftp://x")


def test_lote_de_bootstrap_e_aceito(raiz: Path) -> None:
    escrever(raiz, "00-mapa.md", "- [[delta]]\n- [[crise-2008]]\n", meta("moc", area="geral", lote="estrutura-000"))
    assert rodar(raiz) == []


# --- órfãs -----------------------------------------------------------------------------------------


def test_nota_orfa(raiz: Path) -> None:
    escrever(raiz, "derivativos/gama.md", "Ver [[delta]] e [[gama]].\n", meta("conceito"))
    assert checks(rodar(raiz)) == [("orfa", "derivativos/gama.md")]


def test_mapas_e_diarios_nao_sao_orfaos(raiz: Path) -> None:
    escrever(raiz, "derivativos/mapa-derivativos.md", "- [[delta]]\n", meta("moc"))
    escrever(raiz, "diario/2026-10-09.md", "Dia sem novidades.\n", meta("diario"))
    assert rodar(raiz) == []


def test_link_do_frontmatter_conta_como_entrada(raiz: Path) -> None:
    escrever(raiz, "derivativos/gama.md", "Ver [[delta]].\n", meta("conceito"))
    escrever(raiz, "licoes/licao-a.md", "Regra.\n", meta("licao", conceitos=["[[gama]]"]))
    assert checks(rodar(raiz)) == [("orfa", "licoes/licao-a.md")]


# --- nomes duplicados ------------------------------------------------------------------------------


def test_nomes_duplicados(raiz: Path) -> None:
    escrever(raiz, "macro/delta.md", "Outro delta. [[crise-2008]]\n", meta("conceito", area="macro"))
    problemas = [p for p in rodar(raiz) if p.check == "nome-duplicado"]
    assert [p.onde for p in problemas] == ["derivativos/delta.md", "macro/delta.md"]
    assert all(p.trecho == "derivativos/delta.md, macro/delta.md" for p in problemas)


# --- sem fonte e caso sem data (um problema por causa) ---------------------------------------------


@pytest.mark.parametrize("fontes", ["ausente", None, []])
def test_nota_sem_fonte_gera_um_problema(raiz: Path, fontes: object) -> None:
    m = meta("conceito", sem=("fontes",)) if fontes == "ausente" else meta("conceito", fontes=fontes)
    escrever(raiz, "derivativos/delta.md", "[[crise-2008]]\n", m)
    assert checks(rodar(raiz)) == [("sem-fonte", "derivativos/delta.md")]


@pytest.mark.parametrize("tipo", ["moc", "licao", "diario", "moc-em-branco", "licao-em-branco"])
def test_tipos_dispensados_de_fonte(raiz: Path, tipo: str) -> None:
    m = meta(tipo.removesuffix("-em-branco"), **({"fontes": None} if tipo.endswith("-em-branco") else {}))
    escrever(raiz, f"outros/sem-fonte-{tipo}.md", "[[delta]]\n", m)
    escrever(raiz, "00-mapa.md", f"- [[delta]]\n- [[crise-2008]]\n- [[sem-fonte-{tipo}]]\n", meta("moc", area="geral"))
    assert rodar(raiz) == []


def test_caso_sem_data_de_conhecimento_gera_um_problema(raiz: Path) -> None:
    escrever(raiz, "casos/crise-2008.md", "Em 2008. [[delta]]\n", meta("caso", sem=("data_conhecimento",)))
    assert checks(rodar(raiz)) == [("caso-sem-data", "casos/crise-2008.md")]


def test_caso_com_data_de_conhecimento_em_branco_gera_um_problema(raiz: Path) -> None:
    escrever(raiz, "casos/crise-2008.md", "Em 2008. [[delta]]\n", meta("caso", data_conhecimento=None))
    assert checks(rodar(raiz)) == [("caso-sem-data", "casos/crise-2008.md")]


def test_caso_com_data_de_conhecimento_invalida_e_problema_de_frontmatter(raiz: Path) -> None:
    escrever(raiz, "casos/crise-2008.md", "Em 2008. [[delta]]\n", meta("caso", data_conhecimento=2008))
    (p,) = rodar(raiz)
    assert (p.check, p.trecho) == ("frontmatter", "data_conhecimento: 2008")


def test_caso_sem_data_e_sem_fonte(raiz: Path) -> None:
    escrever(raiz, "casos/crise-2008.md", "[[delta]]\n", meta("caso", sem=("data_conhecimento", "fontes")))
    assert sorted(checks(rodar(raiz))) == [
        ("caso-sem-data", "casos/crise-2008.md"),
        ("sem-fonte", "casos/crise-2008.md"),
    ]


# --- aprovada linkando não aprovada ----------------------------------------------------------------


def test_aprovada_linkando_rascunho(raiz: Path) -> None:
    escrever(raiz, "casos/crise-2008.md", "Em 2008. [[delta]]\n", meta("caso", status="rascunho"))
    problemas = rodar(raiz)
    assert checks(problemas) == [
        ("aprovada-linka-nao-aprovada", "00-mapa.md"),
        ("aprovada-linka-nao-aprovada", "derivativos/delta.md"),
    ]
    assert problemas[1].trecho == "[[crise-2008|a crise financeira]]"
    assert "rascunho" in problemas[1].descricao


@pytest.mark.parametrize("status", [["aprovada"], {"x": 1}])
def test_status_que_nao_e_texto_vira_so_problema_de_frontmatter(raiz: Path, status: object) -> None:
    escrever(raiz, "casos/crise-2008.md", "Em 2008. [[delta]]\n", meta("caso", status=status))
    assert checks(rodar(raiz)) == [("frontmatter", "casos/crise-2008.md")]


def test_rascunho_pode_linkar_rascunho(raiz: Path) -> None:
    escrever(raiz, "derivativos/gama.md", "[[delta]] [[vega]]\n", meta("conceito", status="rascunho"))
    escrever(raiz, "derivativos/vega.md", "[[gama]]\n", meta("conceito", status="verificada"))
    assert checks(rodar(raiz)) == []


# --- temporais -------------------------------------------------------------------------------------


@pytest.mark.parametrize("tipo", ["conceito", "setor", "moc", "licao"])
def test_ano_em_nota_atemporal(raiz: Path, tipo: str) -> None:
    escrever(raiz, "derivativos/gama.md", "# Gama\n\nA regra mudou em 2015, veja [[delta]].\n", meta(tipo))
    escrever(raiz, "00-mapa.md", "- [[delta]]\n- [[crise-2008]]\n- [[gama]]\n", meta("moc", area="geral"))
    (p,) = rodar(raiz)
    assert (p.check, p.onde, p.trecho) == (
        "ano-em-nota-atemporal",
        "derivativos/gama.md",
        "A regra mudou em 2015, veja [[delta]].",
    )
    assert "'2015'" in p.descricao and tipo in p.descricao


@pytest.mark.parametrize("tipo", ["conceito", "setor", "moc", "licao", "regra"])
@pytest.mark.parametrize("ticker", ["PETR4", "VALE3", "BOVA11", "ELET6", "TAEE11"])
def test_ticker_em_nota_atemporal(raiz: Path, tipo: str, ticker: str) -> None:
    escrever(raiz, "derivativos/gama.md", f"Opções de {ticker} têm liquidez. [[delta]]\n", meta(tipo))
    escrever(raiz, "00-mapa.md", "- [[delta]]\n- [[crise-2008]]\n- [[gama]]\n", meta("moc", area="geral"))
    (p,) = rodar(raiz)
    assert (p.check, p.trecho) == ("ticker-em-nota-atemporal", f"Opções de {ticker} têm liquidez. [[delta]]")
    assert ticker in p.descricao


def test_mapa_nao_descreve_caso_com_ano(raiz: Path) -> None:
    """O mapa é visível em qualquer D: a descrição ao lado do link para um Caso não pode contar quando ele ocorreu."""
    escrever(
        raiz, "00-mapa.md", "- [[delta]]\n- [[crise-2008]] — a mineradora quebrou em 2023\n", meta("moc", area="geral")
    )
    (p,) = rodar(raiz)
    assert (p.check, p.onde) == ("ano-em-nota-atemporal", "00-mapa.md")
    assert "'2023'" in p.descricao


def test_regra_pode_ter_anos(raiz: Path) -> None:
    corpo = "A Lei 11.033/2004 fixou a alíquota, em vigor desde 2005-01-01. [[delta]]\n"
    escrever(raiz, "tributacao/aliquota.md", corpo, meta("regra"))
    escrever(raiz, "00-mapa.md", "- [[delta]]\n- [[crise-2008]]\n- [[aliquota]]\n", meta("moc", area="geral"))
    assert rodar(raiz) == []


@pytest.mark.parametrize("tipo", ["caso", "fonte"])
def test_tipos_sem_regra_temporal(raiz: Path, tipo: str) -> None:
    escrever(raiz, "outros/x.md", "Em 2015 a PETR4 subiu. [[delta]]\n", meta(tipo))
    escrever(raiz, "00-mapa.md", "- [[delta]]\n- [[crise-2008]]\n- [[x]]\n", meta("moc", area="geral"))
    assert rodar(raiz) == []


def test_temporal_ignora_codigo_frontmatter_e_urls_e_data_de_consulta_na_secao_fontes(raiz: Path) -> None:
    corpo = (
        "Texto atemporal. [[crise-2008]]\n\n"
        "```python\nano = 2015  # PETR4\n```\n\n"
        "Inline `VALE3 em 2016` ignorado.\n\n"
        "## Fontes\n\n"
        "- [B3](https://www.b3.com.br/2017/PETR4/x) — Consultado em 2026-10-09.\n"
        "- CVM — http://conteudo.cvm.gov.br/2018/VALE3 (consultada em 2026-10-08)\n"
    )
    escrever(raiz, "derivativos/delta.md", corpo, meta("conceito", tags=["sem-2015"]))
    assert rodar(raiz) == []


def test_url_e_data_de_consulta_fora_da_secao_fontes_contam(raiz: Path) -> None:
    corpo = (
        "Ver https://www.b3.com.br/2017/PETR4/x hoje. [[crise-2008]]\n\n"
        "Lido (consultado em 2026-10-09).\n\n"
        "## Fontes\n\n- https://www.b3.com.br/2015/delta (consultado em 2026-10-09)\n\n"
        "## Depois das fontes\n\nhttps://www.b3.com.br/2019/x\n"
    )
    escrever(raiz, "derivativos/delta.md", corpo, meta("conceito"))
    achados = [p.descricao.split("'")[1] for p in rodar(raiz)]
    assert achados == ["2017", "2026", "2019", "PETR4"]


def test_secao_fontes_dentro_de_codigo_nao_abre_secao(raiz: Path) -> None:
    corpo = "[[crise-2008]]\n\n```\n## Fontes\n```\n\nVer https://www.b3.com.br/2017/x\n"
    escrever(raiz, "derivativos/delta.md", corpo, meta("conceito"))
    assert checks(rodar(raiz)) == [("ano-em-nota-atemporal", "derivativos/delta.md")]


def test_link_para_caso_isenta_so_o_nome_e_o_alias_conta(raiz: Path) -> None:
    corpo = "Ver [[crise-2008|a crise de 2008]] e [[evento-2015]].\n"
    escrever(raiz, "derivativos/delta.md", corpo, meta("conceito"))
    problemas = rodar(raiz)
    assert checks(problemas) == [
        ("link-quebrado", "derivativos/delta.md"),
        ("ano-em-nota-atemporal", "derivativos/delta.md"),
        ("ano-em-nota-atemporal", "derivativos/delta.md"),
    ]
    assert [p.descricao.split("'")[1] for p in problemas[1:]] == ["2008", "2015"]


@pytest.mark.parametrize("tipo", ["conceito", "setor", "licao", "regra"])
def test_ticker_no_alias_de_link_para_caso_conta(raiz: Path, tipo: str) -> None:
    escrever(raiz, "derivativos/gama.md", "Ver [[crise-2008#Contexto|a queda da PETR4]]. [[delta]]\n", meta(tipo))
    escrever(raiz, "00-mapa.md", "- [[delta]]\n- [[crise-2008]]\n- [[gama]]\n", meta("moc", area="geral"))
    (p,) = rodar(raiz)
    assert (p.check, p.trecho) == (
        "ticker-em-nota-atemporal",
        "Ver [[crise-2008#Contexto|a queda da PETR4]]. [[delta]]",
    )


def test_nome_do_caso_e_ignorado_com_secao_e_embed(raiz: Path) -> None:
    escrever(raiz, "derivativos/delta.md", "Ver [[crise-2008#Contexto]] e ![[crise-2008]].\n", meta("conceito"))
    assert rodar(raiz) == []


def test_secao_do_caso_sem_alias_conta(raiz: Path) -> None:
    """Sem alias o Obsidian mostra a seção no texto, então só o nome do Caso é isento."""
    escrever(raiz, "derivativos/delta.md", "Ver [[crise-2008#Em 2008]].\n", meta("conceito"))
    (p,) = rodar(raiz)
    assert (p.check, p.descricao.split("'")[1], p.trecho) == (
        "ano-em-nota-atemporal",
        "2008",
        "Ver [[crise-2008#Em 2008]].",
    )


@pytest.mark.parametrize("tipo", ["conceito", "setor", "licao", "regra"])
def test_ticker_na_secao_de_link_para_caso_conta(raiz: Path, tipo: str) -> None:
    escrever(raiz, "derivativos/gama.md", "Ver [[crise-2008#PETR4 em 2008]]. [[delta]]\n", meta(tipo))
    escrever(raiz, "00-mapa.md", "- [[delta]]\n- [[crise-2008]]\n- [[gama]]\n", meta("moc", area="geral"))
    assert ("ticker-em-nota-atemporal", "derivativos/gama.md") in checks(rodar(raiz))


def test_checar_aceita_so_os_anexos_recebidos(raiz: Path) -> None:
    escrever(raiz, "derivativos/delta.md", "Ver ![[payoff.png]]. [[crise-2008]]\n", meta("conceito"))
    notas = listar_notas(raiz)
    assert checks(checar(notas, raiz=raiz, anexos=frozenset())) == [("link-quebrado", "derivativos/delta.md")]
    assert checar(notas, raiz=raiz, anexos=frozenset({"payoff.png"})) == []


def test_um_problema_por_ocorrencia(raiz: Path) -> None:
    escrever(raiz, "derivativos/delta.md", "De 2015 a 2016. [[crise-2008]]\n", meta("conceito"))
    problemas = rodar(raiz)
    assert [p.descricao.split("'")[1] for p in problemas] == ["2015", "2016"]


# --- lista de permitidos ---------------------------------------------------------------------------

LEI = Permitido(trecho="Lei 11.033/2004", motivo="número de lei, não evento", notas=())


def test_permitido_e_respeitado_e_fora_da_lista_continua_erro(raiz: Path) -> None:
    escrever(raiz, "derivativos/delta.md", "A Lei 11.033/2004 vale. Em 2015 mudou. [[crise-2008]]\n", meta("conceito"))
    (p,) = rodar(raiz, (LEI,))
    assert p.check == "ano-em-nota-atemporal" and "'2015'" in p.descricao


def test_permitido_restrito_a_outras_notas_nao_vale(raiz: Path) -> None:
    escrever(raiz, "derivativos/delta.md", "A Lei 11.033/2004 vale. [[crise-2008]]\n", meta("conceito"))
    so_crise = Permitido(trecho="Lei 11.033/2004", motivo="lei", notas=("crise-2008",))
    so_delta = Permitido(trecho="Lei 11.033/2004", motivo="lei", notas=("delta",))
    assert checks(rodar(raiz, (so_crise,))) == [("ano-em-nota-atemporal", "derivativos/delta.md")]
    assert rodar(raiz, (so_delta,)) == []


def test_permitido_restrito_a_nota_inexistente(raiz: Path) -> None:
    morto = Permitido(trecho="Lei 11.033/2004", motivo="lei", notas=("delta", "nota-renomeada"))
    (p,) = rodar(raiz, (morto,))
    assert (p.check, p.onde, p.trecho) == ("permitido-sem-nota", "_config/permitidos.yaml", "nota-renomeada")
    assert p.severidade is Severidade.CRITICO
    assert "Lei 11.033/2004" in p.descricao


def test_permitido_de_nota_do_staging_so_vale_com_incluir_staging(raiz: Path) -> None:
    escrever(raiz, "_lotes/derivativos-002/gama.md", "Ver [[delta]].\n", meta("conceito", status="rascunho"))
    so_gama = Permitido(trecho="Lei 11.033/2004", motivo="lei", notas=("gama",))
    assert checks(rodar(raiz, (so_gama,))) == [("permitido-sem-nota", "_config/permitidos.yaml")]
    assert checks(rodar(raiz, (so_gama,), incluir_staging=True)) == [("orfa", "_lotes/derivativos-002/gama.md")]


def test_carregar_permitidos(tmp_path: Path) -> None:
    assert carregar_permitidos(tmp_path) == ()
    (tmp_path / "_config").mkdir()
    (tmp_path / "_config" / "permitidos.yaml").write_text(
        "permitidos:\n  - trecho: Lei 11.033/2004\n    motivo: número de lei\n    notas: [delta]\n", encoding="utf-8"
    )
    assert carregar_permitidos(tmp_path) == (
        Permitido(trecho="Lei 11.033/2004", motivo="número de lei", notas=("delta",)),
    )


@pytest.mark.parametrize(
    "texto",
    [
        "permitidos:\n  - trecho: Lei 11.033/2004\n",  # sem motivo
        "permitidos:\n  - trecho: ''\n    motivo: x\n",  # trecho vazio
        "permitidos:\n  - trecho: x\n    motivo: y\n    extra: 1\n",  # campo desconhecido
        "permitidos: [\n",  # YAML ilegível
        "- só uma lista\n",  # não é mapeamento
    ],
)
def test_permitidos_invalido(tmp_path: Path, texto: str) -> None:
    (tmp_path / "_config").mkdir()
    (tmp_path / "_config" / "permitidos.yaml").write_text(texto, encoding="utf-8")
    with pytest.raises(PermitidosInvalido, match="permitidos.yaml"):
        carregar_permitidos(tmp_path)


def test_permitidos_vazio(tmp_path: Path) -> None:
    (tmp_path / "_config").mkdir()
    (tmp_path / "_config" / "permitidos.yaml").write_text("permitidos: []\n", encoding="utf-8")
    assert carregar_permitidos(tmp_path) == ()


# --- checar_vault ----------------------------------------------------------------------------------


def test_checar_vault_le_permitidos_e_staging(raiz: Path) -> None:
    escrever(raiz, "derivativos/delta.md", "A Lei 11.033/2004 vale. [[crise-2008]]\n", meta("conceito"))
    (raiz / "_config").mkdir()
    (raiz / "_config" / "permitidos.yaml").write_text(
        "permitidos:\n  - trecho: Lei 11.033/2004\n    motivo: número de lei\n", encoding="utf-8"
    )
    escrever(raiz, "_lotes/derivativos-002/gama.md", "Em 2015. [[delta]]\n", meta("conceito", status="rascunho"))
    assert checar_vault(raiz) == []
    assert checks(checar_vault(raiz, incluir_staging=True)) == [
        ("orfa", "_lotes/derivativos-002/gama.md"),
        ("ano-em-nota-atemporal", "_lotes/derivativos-002/gama.md"),
    ]


def test_problemas_ordenados_por_nota(raiz: Path) -> None:
    escrever(raiz, "zeta/z.md", "Em 2015. [[nada]]\n", meta("conceito"))
    escrever(raiz, "alfa/a.md", "Em 2015. [[nada]]\n", meta("conceito"))
    ondes = [p.onde for p in rodar(raiz)]
    assert ondes == sorted(ondes)
