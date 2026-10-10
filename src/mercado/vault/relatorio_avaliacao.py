"""Textos da avaliação do Vault: o relatório `avaliacao/resultados/<rótulo>.md` (por área, lacunas sugeridas para os
próximos Lotes, falhas, notas inexistentes, permissões negadas, alertas do Banco) e a amostra cega
`avaliacao/amostra-<rótulo>.md` que o usuário marca para calibrar o juiz (`mercado.vault.calibracao`)."""

from __future__ import annotations

import yaml

from mercado.vault.resultado_avaliacao import (
    META_ACERTO,
    NAO_ENCONTRADO,
    PASTA_RESULTADOS,
    ItemFalhou,
    ItemJulgado,
    ResultadoAvaliacao,
)
from mercado.vault.schema import AREAS


def pct(valor: float | None) -> str:
    """Porcentagem inteira (`50%`); `—` quando não há o que calcular."""
    return "—" if valor is None else f"{valor:.0%}"


def _motivo(item: ItemJulgado) -> str:
    if not item.resposta.encontrado:
        return NAO_ENCONTRADO
    if not item.notas_citadas:
        return "nenhuma nota citada existe no Vault"
    if not item.julgamento.nota_relevante:
        return "as notas citadas não cobrem a pergunta"
    return "resposta incorreta"


def _uma_linha(texto: str) -> str:
    return " ".join(texto.split())


def texto_resultado(r: ResultadoAvaliacao) -> str:
    """O relatório markdown da avaliação (`avaliacao/resultados/<rótulo>.md`)."""
    copia = r.copia
    linhas = [
        f"# Avaliação do Vault — {r.rotulo}",
        "",
        f"- Vault em D = {r.d.isoformat()} · cópia `{copia.hash[:16]}` · commit `{copia.commit or 'fora do git'}`"
        + (" · **com mudanças não commitadas**" if copia.alterado else ""),
        f"- Perguntas avaliadas: {r.total.perguntas} (falhas: {r.total.falhas})"
        + (f" · áreas: {', '.join(r.filtro_areas)}" if r.filtro_areas else "")
        + f" · modelo: {r.modelo or 'padrão do CLI'}",
        f"- Cobertura: {pct(r.total.cobertura)} · acerto: {pct(r.total.acerto)} "
        f"(meta do PRD: acerto ≥ {META_ACERTO:.0%})",
        "",
        "## Resultado por área",
        "",
        "| Área | Perguntas | Falhas | Cobertura | Acerto |",
        "|---|---:|---:|---:|---:|",
    ]
    for a in (*r.areas, r.total):
        nome = f"**{a.area}**" if a is r.total else a.area
        linhas.append(f"| {nome} | {a.perguntas} | {a.falhas} | {pct(a.cobertura)} | {pct(a.acerto)} |")
    linhas += ["", "Cobertura: o juiz achou nota relevante entre as citadas. Acerto: coberta e correta.", ""]

    linhas += ["## Lacunas sugeridas para os próximos Lotes", ""]
    lacunas = [i for i in r.itens if isinstance(i, ItemJulgado) and not i.acerto]
    if not lacunas:
        linhas.append("_Nenhuma: toda pergunta avaliada foi respondida corretamente com nota do Vault._")
    for area in AREAS:
        da_area = [i for i in lacunas if i.area == area]
        if not da_area:
            continue
        linhas += [f"### {area}", ""]
        for i in da_area:
            sugestao = f" — sugestão do juiz: {_uma_linha(i.julgamento.lacuna)}" if i.julgamento.lacuna else ""
            linhas.append(f"- `{i.id}` — {_uma_linha(i.pergunta)} — {_motivo(i)}{sugestao}")
        linhas.append("")

    secoes = (
        ("Falhas", [f"- `{i.id}`: {_uma_linha(i.erro)}" for i in r.itens if isinstance(i, ItemFalhou)]),
        (
            "Notas citadas que não existem no Vault",
            [
                f"- `{i.id}`: " + ", ".join(f"`{n}`" for n in i.notas_inexistentes)
                for i in r.itens
                if i.notas_inexistentes
            ],
        ),
        (
            "Permissões negadas",
            [f"- `{i.id}`: " + "; ".join(i.permissoes_negadas) for i in r.itens if i.permissoes_negadas],
        ),
        ("Alertas do Banco de perguntas", [f"- {a}" for a in r.alertas_banco]),
    )
    for titulo, itens in secoes:
        if itens:
            linhas += [f"## {titulo}", "", *itens, ""]
    linhas += [
        "## Amostra para calibrar o juiz",
        "",
        f"`amostra-{r.rotulo}.md` ({len(r.amostra)} perguntas): marque cada uma e rode "
        f"`uv run mercado vault calibrar avaliacao/amostra-{r.rotulo}.md`."
        if r.amostra
        else "_Sem amostra: nenhuma pergunta foi julgada pelo juiz._",
        "",
    ]
    return "\n".join(linhas)


def _citado(texto: str) -> str:
    """Texto livre como citação markdown: um título ou uma caixa de marcação dentro dele não vira estrutura."""
    return "\n".join(f"> {linha}" if linha.strip() else ">" for linha in texto.splitlines()) or ">"


def texto_amostra(r: ResultadoAvaliacao) -> str:
    """A amostra para o usuário marcar (`avaliacao/amostra-<rótulo>.md`), sem o veredito do juiz."""
    frontmatter = yaml.safe_dump(
        {"rotulo": r.rotulo, "resultado": f"{PASTA_RESULTADOS}/{r.rotulo}.json"}, sort_keys=False, allow_unicode=True
    )
    partes = [
        f"---\n{frontmatter}---\n# Amostra para calibrar o juiz — {r.rotulo}\n\n"
        "Para cada pergunta, compare a resposta do respondedor com a resposta esperada e marque **uma** opção "
        "(troque `[ ]` por `[x]`). O veredito do juiz fica fora desta página para não influenciar. Não mude os "
        f"títulos `## <id>`. Depois rode `uv run mercado vault calibrar avaliacao/amostra-{r.rotulo}.md`.\n"
    ]
    julgados = {i.id: i for i in r.itens if isinstance(i, ItemJulgado)}
    for id_ in r.amostra:
        i = julgados[id_]
        notas = ", ".join(f"`{n}`" for n in i.notas_citadas) or "—"
        partes.append(
            f"## {i.id}\n\n**Área:** {i.area}\n\n**Pergunta**\n\n{_citado(i.pergunta)}\n\n"
            f"**Resposta esperada**\n\n{_citado(i.resposta_esperada)}\n\n"
            f"**Resposta do respondedor**\n\n{_citado(i.resposta.resposta)}\n\n"
            f"**Notas citadas:** {notas}\n\n**Sua marcação:**\n\n- [ ] correta\n- [ ] incorreta\n"
        )
    return "\n".join(partes)
