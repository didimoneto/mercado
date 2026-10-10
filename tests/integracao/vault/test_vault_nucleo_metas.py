"""Critérios de sucesso da Tarefa 7.0 sobre o `knowledge/` real: o portão do núcleo v1.

Fica sob `-m nucleo` (fora da suíte padrão) porque depende dos Lotes de curadoria aprovados pelo usuário, da
aprovação do Banco de perguntas e de uma avaliação real com a amostra calibrada. Rodar com
`uv run pytest -m nucleo` depois da avaliação final; todos os testes passando = meta do núcleo v1 atingida.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from mercado.config import AVALIACAO_PADRAO, VAULT_PADRAO
from mercado.problemas import Severidade, tem_critico
from mercado.vault.avaliacao import ordem_do_rotulo
from mercado.vault.banco import MIN_APROVADAS, aprovadas, carregar_banco, checar_banco
from mercado.vault.calibracao import CONCORDANCIA_MINIMA, Calibracao
from mercado.vault.integridade import checar_vault
from mercado.vault.materializar import materializar
from mercado.vault.nota import carregar_vault, listar_notas
from mercado.vault.nucleo import progresso
from mercado.vault.resultado_avaliacao import META_ACERTO, PASTA_RESULTADOS, ResultadoAvaliacao
from mercado.vault.topicos import carregar_topicos, checar_topicos

pytestmark = pytest.mark.nucleo

RESULTADOS = AVALIACAO_PADRAO / PASTA_RESULTADOS


def _ordem(resultado: ResultadoAvaliacao) -> tuple[date, int]:
    """Ordem das avaliações pelo rótulo gravado no resultado (`ordem_do_rotulo`), nunca pelo mtime."""
    return resultado.d, ordem_do_rotulo(resultado.rotulo, resultado.d)


def _ultimo_resultado() -> ResultadoAvaliacao:
    arquivos = [p for p in RESULTADOS.glob("*.json") if not p.name.endswith("-calibracao.json")]
    assert arquivos, f"nenhum resultado em {RESULTADOS}: rode `uv run mercado vault avaliar`"
    resultados = [ResultadoAvaliacao.model_validate_json(p.read_text(encoding="utf-8")) for p in arquivos]
    return max(resultados, key=_ordem)


def test_listas_de_topicos_aprovadas() -> None:
    listas = carregar_topicos()
    problemas = checar_topicos(listas)
    assert not tem_critico(problemas), problemas
    assert [pedido.chave for pedido in listas.pedidos() if not pedido.aprovada] == []


def test_integridade_zerada() -> None:
    assert checar_vault(VAULT_PADRAO) == []


def test_meta_de_notas_por_area_e_mapas() -> None:
    p = progresso(carregar_vault(VAULT_PADRAO))
    assert p.faltas() == []


def test_vault_em_2015_tem_casos_visiveis(tmp_path: Path) -> None:
    """Que nenhum Caso posterior apareça em 2015 é `test_vault_real_em_cada_data_sem_caso_futuro`; aqui, só que o
    critério não passa no vazio."""
    copia = materializar(VAULT_PADRAO, date(2015, 6, 15), destino=tmp_path, calendario=None)
    assert any(n.meta.get("tipo") == "caso" for n in listar_notas(copia)), (
        "nenhum Caso visível em 2015: o Lote de Casos ainda não foi aprovado"
    )


def test_banco_de_perguntas_aprovado() -> None:
    banco = carregar_banco()
    assert len(aprovadas(banco)) >= MIN_APROVADAS
    assert [p for p in checar_banco(banco) if p.severidade is not Severidade.INFORMATIVO] == []


def test_avaliacao_final_atinge_a_meta() -> None:
    resultado = _ultimo_resultado()
    assert resultado.filtro_areas == (), "a avaliação final cobre todas as áreas"
    assert resultado.total.avaliadas >= MIN_APROVADAS
    assert resultado.total.acerto is not None and resultado.total.acerto >= META_ACERTO


def test_concordancia_do_juiz_na_amostra_da_avaliacao_final() -> None:
    rotulo = _ultimo_resultado().rotulo
    arquivo = RESULTADOS / f"{rotulo}-calibracao.json"
    assert arquivo.is_file(), f"marque avaliacao/amostra-{rotulo}.md e rode `uv run mercado vault calibrar`"
    calibracao = Calibracao.model_validate_json(arquivo.read_text(encoding="utf-8"))
    assert calibracao.pendentes == ()
    assert calibracao.concordancia is not None and calibracao.concordancia >= CONCORDANCIA_MINIMA
