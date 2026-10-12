"""`decisao.md` (`analista.render`): aviso de simulação, cenário, revisão de cada posição, operações novas com Tese
e invalidação e notas do Vault citadas; determinístico."""

from __future__ import annotations

from fixtures import decisoes_analista as x

from mercado.analista.render import decisao_md
from mercado.snapshot.formato import AVISO


def _md(**campos: object) -> str:
    conta = x.conta_com_posicoes()
    revisoes = [
        x.revisao("t-call", "fechar", justificativa="Objeto perdeu a média de 21 pregões."),
        x.revisao("t-petr", "ajustar", novo_stop=20.5, justificativa="Proteger o ganho."),
        x.revisao("t-tc", justificativa="Tese intacta.\n\nPrêmio caindo."),
    ]
    novas = [
        x.nova(),
        x.nova(instrumento="trava_alta", ativo="PETR4", series=["PETRC21", "PETRC22"], stop=0.2, alvo=0.9,
               referencia_gatilho="premio", conviccao=2, prazo_pregoes=8, tese="Alta limitada até 22.",
               invalidacao="PETR4 fecha abaixo de 20."),
    ]  # fmt: skip
    dec = x.decisao(revisoes=revisoes, novas=novas, notas_vault=["opcoes/travas.md", "macro/juros"], **campos)
    return decisao_md(dec, x.D, conta)


def test_cabecalho_com_aviso_de_simulacao_e_d():
    md = _md()
    assert md.startswith("# Decisão em 2012-03-07\n\n" + AVISO + "\n\nData de decisão (D): 2012-03-07")
    assert "não constituem recomendação de investimento" in md


def test_secoes_na_ordem():
    md = _md()
    titulos = [linha for linha in md.splitlines() if linha.startswith("## ")]
    assert titulos == ["## Cenário", "## Revisão da carteira", "## Operações novas", "## Notas do Vault consultadas"]
    assert "Juros em queda; petróleo firme." in md


def test_revisao_por_posicao_com_atual_novo_e_justificativa():
    md = _md()
    assert "### t-call: call PETR4 (+PETRC21)" in md
    assert "### t-petr: acao PETR4\n\n- **Decisão:** Ajustar" in md
    assert "- Atual: stop 19.00, alvo 23.00 (pelo preço do objeto/ativo), P&L +4.9%, 4 pregões em aberto" in md
    assert "- Novo stop: 20.50\n- Novo alvo: mantido" in md
    assert "**Justificativa.**\n\nProteger o ganho." in md
    assert "### t-tc: trava_alta PETR4 (+PETRO20, -PETRO23)" in md
    assert "Tese intacta.\n\nPrêmio caindo." in md
    assert "- **Decisão:** Fechar" in md and "- **Decisão:** Manter" in md


def test_novas_com_tese_invalidacao_e_gatilhos():
    md = _md()
    assert "### 1. acao VALE3\n" in md
    assert "| 38.00 | 45.50 | preço do objeto/ativo | 3 | 20 |" in md
    assert "### 2. trava_alta PETR4 (PETRC21, PETRC22)" in md
    assert "| 0.20 | 0.90 | prêmio da opção | 2 | 8 |" in md
    assert "**Tese.**\n\nAlta limitada até 22.\n\n**Invalidação.**\n\nPETR4 fecha abaixo de 20." in md


def test_notas_do_vault_como_links():
    assert _md().endswith("## Notas do Vault consultadas\n\n- [[opcoes/travas]]\n- [[macro/juros]]\n")


def test_decisao_sem_nada_novo_sobre_conta_vazia():
    md = decisao_md(x.decisao(novas=[], notas_vault=[]), x.D, x.conta_vazia())
    assert "Sem posições abertas para revisar." in md
    assert "Nenhuma operação nova." in md
    assert md.endswith("## Notas do Vault consultadas\n\nNenhuma.\n")


def test_revisao_de_posicao_fora_da_carteira_aparece_marcada():
    md = decisao_md(x.decisao(revisoes=[x.revisao("t-fantasma")], novas=[]), x.D, x.conta_vazia())
    assert "### t-fantasma (não está na carteira de D)" in md


def test_deterministico():
    assert _md() == _md()
