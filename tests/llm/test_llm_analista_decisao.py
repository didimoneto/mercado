"""Uma Decisão real do analista (Claude Code, plano do usuário) numa data de 2015 com uma Versão de teste (tarefa 4.0
do PRD analista, subtarefa 4.4). Consome o plano (1 ou 2 chamadas): rodar só com
`uv run pytest -m llm tests/llm/test_llm_analista_decisao.py -s`.

Base real (não apta: `permitir_nao_apta`), Vault das fixtures (`tests/fixtures/vault/limpo`: o `knowledge/` real hoje
não materializa, ver `tasks/PENDENCIAS.md`), Versão rascunho num diretório temporário (nunca `versoes/`), modelo
`sonnet` com esforço `low`. Confere: scanner limpo, desfecho registrado (esperado: Decisão válida), stream-json com os
`tool_use` do agente (o formato fica registrado no MEMORY do PRD) e workspace intacto.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from mercado.analista.isolada import decidir_isolada
from mercado.analista.versao import nova_versao
from mercado.config import VARIAVEL_CLAUDE_BIN

pytestmark = pytest.mark.llm

D = date(2015, 6, 10)
VAULT = Path(__file__).resolve().parents[1] / "fixtures" / "vault" / "limpo"
PROMPT = """Você é o analista de um sistema educacional de backtest da B3 (simulação; nada é recomendação).

Na Data de decisão você recebe um workspace somente leitura:
- `snapshot/resumo.md` (leia primeiro) e os detalhes em `snapshot/` (ativos, opções, macro, carteira, eventos);
- `vault/`, a base de conhecimento como vista na data.

Responda com a Decisão no schema pedido:
- `revisao`: uma entrada para cada posição aberta da carteira (manter, ajustar stop/alvo ou fechar), com
  justificativa; lista vazia se a carteira está vazia;
- `novas`: de 0 a 3 operações, só com ativos do Universo do resumo e instrumentos permitidos. Para compra de ação,
  stop abaixo e alvo acima do último preço, com no máximo 2 casas decimais; convicção de 1 a 5; prazo em pregões;
  Tese e gatilho de invalidação curtos;
- `notas_vault`: as notas do Vault que você consultou (pode ser vazia).
Seja breve: leia o resumo e no máximo dois arquivos de detalhe.
"""


def test_decisao_real_em_2015(tmp_path: Path) -> None:
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv(VARIAVEL_CLAUDE_BIN, raising=False)
        prompt = tmp_path / "prompt-teste.md"
        prompt.write_text(PROMPT, encoding="utf-8")
        nova_versao(tmp_path / "versoes", prompt=prompt, modelo="sonnet", esforco="low")
        saida = decidir_isolada(
            "v001",
            D,
            versoes=tmp_path / "versoes",
            vault=VAULT,
            destino=tmp_path / "decisao",
            copias=tmp_path / "copias",
            permitir_nao_apta=True,
        )
    pasta = saida.destino
    print(f"\n--- pasta da Decisão: {pasta}")
    for nome in ("resultado.json", "uso.json", "notas_lidas.json"):
        if (pasta / nome).exists():
            print(f"--- {nome}\n{(pasta / nome).read_text(encoding='utf-8')}")
    assert saida.ocorrencias == ()  # scanner limpo
    r = saida.resultado
    assert r is not None
    for t in r.tentativas:
        print(f"--- tentativa {t.numero}: falha={t.falha} erro={t.erro} erros={t.erros_validacao}")
        print(f"    ferramentas: {[(f['name'], f['input']) for f in t.ferramentas]}")
    assert r.status == "valida", r.motivo
    assert r.decisao is not None
    assert any(f["name"] == "Read" for t in r.tentativas for f in t.ferramentas)  # stream-json com tool_use
    assert all(not t.alteracoes and not t.permissoes_negadas for t in r.tentativas)
    resultado = json.loads((pasta / "resultado.json").read_text(encoding="utf-8"))
    assert resultado["status"] == "valida"
    assert (pasta / "decisao.md").read_text(encoding="utf-8").startswith("# Decisão em ")
