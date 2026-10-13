"""Smoke test do rascunho do prompt da v001 com o Claude real (tarefa 8.0 do PRD analista): uma Decisão numa data de
2015 com o modelo do prompt (`analista.prompt.MODELO_V001`) e o modelo/esforço padrão da v001 (sonnet/medium).
Consome o plano (1 ou 2 chamadas): rodar só com `uv run pytest -m llm tests/llm/test_llm_analista_prompt_v001.py -s`.

Não congela nada: a Versão é um rascunho num diretório temporário (nunca `versoes/`), o Vault é o das fixtures
(`tests/fixtures/vault/limpo`: o `knowledge/` real ainda não materializa, ver `tasks/PENDENCIAS.md`) e a base real
não está apta (`permitir_nao_apta`). Confere: scanner limpo, Decisão válida, o analista leu o `resumo.md`, nenhuma
escrita nem permissão negada; imprime uso e tempo para a estimativa de custo das Rodadas.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from mercado.analista.isolada import decidir_isolada
from mercado.analista.prompt import MODELO_V001
from mercado.analista.versao import ESFORCO_PADRAO, MODELO_PADRAO, nova_versao
from mercado.config import VARIAVEL_CLAUDE_BIN

pytestmark = pytest.mark.llm

D = date(2015, 6, 10)
VAULT = Path(__file__).resolve().parents[1] / "fixtures" / "vault" / "limpo"


def test_decisao_real_com_o_rascunho_da_v001(tmp_path: Path) -> None:
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv(VARIAVEL_CLAUDE_BIN, raising=False)
        v = nova_versao(tmp_path / "versoes", prompt=MODELO_V001)
        assert (v.dados.modelo, v.dados.esforco) == (MODELO_PADRAO, ESFORCO_PADRAO) == ("sonnet", "medium")
        saida = decidir_isolada(
            v.id,
            D,
            versoes=tmp_path / "versoes",
            vault=VAULT,
            destino=tmp_path / "decisao",
            copias=tmp_path / "copias",
            permitir_nao_apta=True,
        )
    pasta = saida.destino
    for nome in ("resultado.json", "uso.json", "notas_lidas.json", "decisao.md"):
        if (pasta / nome).exists():
            print(f"--- {nome}\n{(pasta / nome).read_text(encoding='utf-8')}")
    assert saida.ocorrencias == ()  # scanner limpo
    r = saida.resultado
    assert r is not None
    for t in r.tentativas:
        print(f"--- tentativa {t.numero}: falha={t.falha} erro={t.erro} erros={t.erros_validacao}")
        print(f"    ferramentas: {[(f['name'], f['input']) for f in t.ferramentas]}")
    assert r.status == "valida", r.motivo
    assert all(not t.alteracoes and not t.permissoes_negadas for t in r.tentativas)
    lidos = [str(f["input"].get("file_path", "")) for t in r.tentativas for f in t.ferramentas if f["name"] == "Read"]
    assert any(c.endswith("snapshot/resumo.md") for c in lidos)
    uso = json.loads((pasta / "uso.json").read_text(encoding="utf-8"))
    print(f"--- uso resumido: {uso}")
