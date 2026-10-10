"""Tabela "Visibilidade em D" da techspec, caso a caso (`mercado.vault.temporal.visivel_em`)."""

from datetime import date
from pathlib import Path

import pytest

from mercado.vault.nota import Nota, ler_nota
from mercado.vault.temporal import licoes_ocultas, visivel_em

D = date(2015, 6, 15)

FONTES = "fontes:\n  - url: https://www.b3.com.br/x\n    consultado_em: 2026-10-01\n"
CURADA = "area: derivativos\ntags: [x]\nconfianca: alta\nlote: derivativos-001\n"


def _nota(raiz: Path, relativo: str, frontmatter: str, corpo: str = "Texto.") -> Nota:
    caminho = raiz / relativo
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(f"---\n{frontmatter}---\n\n{corpo}\n", encoding="utf-8")
    return ler_nota(caminho)


def _atemporal(raiz: Path, tipo: str, status: str = "aprovada") -> Nota:
    return _nota(raiz, f"derivativos/{tipo}-x.md", f"tipo: {tipo}\n{CURADA}status: {status}\n{FONTES}")


def _caso(raiz: Path, conhecimento: date, status: str = "aprovada") -> Nota:
    fm = f"tipo: caso\n{CURADA}status: {status}\n{FONTES}data_conhecimento: {conhecimento.isoformat()}\n"
    return _nota(raiz, "casos/caso-x.md", fm)


def _regra(raiz: Path, inicio: date, fim: date | None = None, status: str = "aprovada") -> Nota:
    fim_yaml = fim.isoformat() if fim else "null"
    vigencia = f"vigencia:\n  inicio: {inicio.isoformat()}\n  fim: {fim_yaml}\n"
    fm = f"tipo: regra\n{CURADA}status: {status}\n{FONTES}{vigencia}"
    return _nota(raiz, "tributacao/regra-x.md", fm)


def _licao(raiz: Path, status: str = "aprovada") -> Nota:
    fm = (
        f"tipo: licao\n{CURADA}status: {status}\nrodada: r-0001\nsplit: treino\n"
        "periodo_evidencia:\n  inicio: 2013-01-02\n  fim: 2013-12-30\nconceitos:\n  - '[[delta]]'\n"
    )
    return _nota(raiz, "licoes/licao-x.md", fm)


def _sempre(nota: Nota, d: date) -> bool:
    return True


@pytest.mark.parametrize("tipo", ["conceito", "setor", "fonte"])
def test_atemporal_aprovada_visivel_em_qualquer_d(tmp_path: Path, tipo: str) -> None:
    nota = _atemporal(tmp_path, tipo)
    assert visivel_em(nota, D, licoes_ocultas)
    assert visivel_em(nota, date(1990, 1, 1), licoes_ocultas)


def test_moc_aprovado_visivel(tmp_path: Path) -> None:
    nota = _nota(tmp_path, "derivativos/mapa-derivativos.md", f"tipo: moc\n{CURADA}status: aprovada\n")
    assert visivel_em(nota, D, licoes_ocultas)


@pytest.mark.parametrize("status", ["rascunho", "verificada"])
@pytest.mark.parametrize("tipo", ["conceito", "setor", "fonte"])
def test_atemporal_nao_aprovada_oculta(tmp_path: Path, tipo: str, status: str) -> None:
    assert not visivel_em(_atemporal(tmp_path, tipo, status), D, licoes_ocultas)


def test_caso_conhecido_antes_de_d_visivel(tmp_path: Path) -> None:
    assert visivel_em(_caso(tmp_path, date(2015, 6, 14)), D, licoes_ocultas)


def test_caso_conhecido_em_d_oculto(tmp_path: Path) -> None:
    """Fronteira: data sem hora vale a partir do pregão seguinte, então `data_conhecimento == D` fica oculto."""
    assert not visivel_em(_caso(tmp_path, D), D, licoes_ocultas)


def test_caso_conhecido_depois_de_d_oculto(tmp_path: Path) -> None:
    assert not visivel_em(_caso(tmp_path, date(2015, 6, 16)), D, licoes_ocultas)


def test_caso_nao_aprovado_oculto_mesmo_no_passado(tmp_path: Path) -> None:
    assert not visivel_em(_caso(tmp_path, date(2001, 1, 1), status="verificada"), D, licoes_ocultas)


def test_regra_vigente_desde_d_visivel(tmp_path: Path) -> None:
    """Fronteira: `vigencia.inicio == D` é visível."""
    assert visivel_em(_regra(tmp_path, D), D, licoes_ocultas)


def test_regra_que_comeca_depois_de_d_oculta(tmp_path: Path) -> None:
    assert not visivel_em(_regra(tmp_path, date(2015, 6, 16)), D, licoes_ocultas)


@pytest.mark.parametrize("fim", [None, date(2014, 1, 1), D, date(2020, 1, 1)])
def test_regra_iniciada_visivel_qualquer_que_seja_o_fim(tmp_path: Path, fim: date | None) -> None:
    """Revogada (fim <= D) continua visível (com aviso na cópia); fim futuro também (sem o campo na cópia)."""
    assert visivel_em(_regra(tmp_path, date(2005, 1, 1), fim), D, licoes_ocultas)


def test_regra_nao_aprovada_oculta(tmp_path: Path) -> None:
    assert not visivel_em(_regra(tmp_path, date(2005, 1, 1), status="rascunho"), D, licoes_ocultas)


def test_licao_oculta_pela_politica_padrao(tmp_path: Path) -> None:
    assert not visivel_em(_licao(tmp_path), D, licoes_ocultas)
    assert not visivel_em(_licao(tmp_path), D)


def test_licao_segue_a_politica_injetada(tmp_path: Path) -> None:
    vistas: list[tuple[str, date]] = []

    def politica(nota: Nota, d: date) -> bool:
        vistas.append((nota.nome, d))
        return True

    assert visivel_em(_licao(tmp_path), D, politica)
    assert vistas == [("licao-x", D)]


def test_licao_nao_aprovada_oculta_mesmo_com_politica_permissiva(tmp_path: Path) -> None:
    assert not visivel_em(_licao(tmp_path, status="rascunho"), D, _sempre)


@pytest.mark.parametrize("d", [date(2015, 6, 15), date(2026, 10, 9), date(2100, 1, 1)])
def test_diario_nunca_visivel(tmp_path: Path, d: date) -> None:
    nota = _nota(tmp_path, "diario/2026-10-09.md", "tipo: diario\ndata: 2026-10-08\nversao: v001\nstatus: completo\n")
    assert not visivel_em(nota, d, _sempre)


@pytest.mark.parametrize(
    "relativo", ["_lotes/derivativos-002/gama.md", "_modelos/conceito.md", ".trash/gama.md", "licoes/_evidencia/x.md"]
)
def test_fora_do_vault_nunca_visivel_mesmo_aprovada(tmp_path: Path, relativo: str) -> None:
    """Nota avulsa: com `raiz`, a mesma regra de pastas do loader (`nota.no_vault`)."""
    nota = _nota(tmp_path, relativo, f"tipo: conceito\n{CURADA}status: aprovada\n{FONTES}")
    assert not visivel_em(nota, D, _sempre, raiz=tmp_path)


def test_pasta_ancestral_com_nome_reservado_nao_esconde_o_vault(tmp_path: Path) -> None:
    """Só o caminho relativo à raiz conta: um Vault guardado dentro de `.../_lotes/` continua visível."""
    raiz = tmp_path / "_lotes" / "knowledge"
    nota = _nota(raiz, "derivativos/gama.md", f"tipo: conceito\n{CURADA}status: aprovada\n{FONTES}")
    assert visivel_em(nota, D, _sempre, raiz=raiz)
    assert visivel_em(nota, D, _sempre)


def test_frontmatter_invalido_oculta(tmp_path: Path) -> None:
    """Sem frontmatter válido não dá para saber se a nota é aprovada nem quando ficou conhecida: fica oculta."""
    sem_data = _nota(tmp_path, "casos/sem-data.md", f"tipo: caso\n{CURADA}status: aprovada\n{FONTES}")
    sem_frontmatter = tmp_path / "solta.md"
    sem_frontmatter.write_text("Só texto.\n", encoding="utf-8")
    assert not visivel_em(sem_data, D, _sempre)
    assert not visivel_em(ler_nota(sem_frontmatter), D, _sempre)
