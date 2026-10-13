---
status: proposta
data: 2026-10-13
origem: revisão do usuário dos Lotes do núcleo v1 ("arquivos muito básicos — essa base será útil?")
---

# Proposta — mudar o foco do Vault: de enciclopédia para o que muda a Decisão

## Problema

Os 13 Lotes do núcleo v1 geraram 178 notas (mediana de ~590 palavras), assim divididas:

| Tipo | Notas |
|---|---|
| conceito | 117 |
| regra | 33 |
| caso | 15 |
| setor | 13 |

Dois terços das notas são conceitos de livro-texto: gregas, Black-Scholes, ROE, P/VP, paridade put-call. O analista é um LLM que já conhece esses conceitos, então essas notas quase não mudam a Decisão e ainda gastam contexto e tempo de revisão do usuário.

Pelo mesmo motivo, o Banco de perguntas de referência, que é conceitual, mede "o Vault responde X". Não mede "o Vault melhora o resultado". Com o modelo atual, ele acertaria quase tudo sem Vault.

## O que de fato agrega para um analista LLM

1. **Notas de regra com vigência**: IR, isenção, compensação, vencimento e exercício de opções (a regra mudou em 2021), tarifas, especificações de contratos da B3. O modelo mistura épocas e detalhes, e o backtest precisa da regra que valia em D.
2. **Playbooks e checklists operacionais** (tipo novo): procedimentos que mudam o comportamento do analista. Exemplos:
   - antes de comprar uma opção, checar o percentil de IV, a liquidez da série, dividendos até o vencimento e o prazo em relação à Tese;
   - como dimensionar uma trava;
   - quando a venda coberta é preferível.
3. **Lições do revisor** (PRD 5): o que esta estratégia aprendeu com os próprios erros no Treino. É o principal mecanismo de melhoria.
4. **Setores da B3**, com os drivers e as sensibilidades específicas do Brasil: utilidade moderada.
5. **Conceitos genéricos e Casos**: utilidade marginal. Os Casos ainda trazem risco de vazamento.

## Mudanças propostas

1. **Aprovação priorizada** dos Lotes já gerados, conforme `triagem-lotes.md`:
   - P1: 58 notas (regras, estratégias com opções, risco), aprovar primeiro;
   - P2: 35 notas (setores, B3, tributação, derivativos), aprovar se forem específicas da B3; enxugar o que for livro-texto;
   - P3: 85 notas (conceitos genéricos e Casos), aprovar só se o experimento abaixo mostrar ganho.
2. **Novo tipo de nota `playbook`**: frontmatter com `instrumento`/`situacao`, corpo como checklist acionável e atemporal (mesma regra de integridade das Notas de conceito). Um Lote inicial de ~10 playbooks escritos a partir dos checklists por instrumento do prompt v001 do analista. Só o usuário aprova.
3. **Prompt do curador** passa a exigir, em Notas de conceito, a seção "Como isto muda uma decisão na B3", e a evitar repetir o que é conhecimento geral.
4. **Experimento de utilidade do Vault**, que substitui o Banco de perguntas como portão principal do núcleo:
   - mesma Versão do analista, mesmas Datas de decisão (Rodada amostrada), em Treino e Validação;
   - quatro braços: (a) sem Vault, (b) só regras + playbooks, (c) Vault completo aprovado, (d) braço (c) + Lições, quando houver;
   - decisão: o Vault, ou parte dele, só fica na Versão se a Métrica-alvo na Validação melhorar ≥ +0,10, o mesmo critério da Promoção. Taxa de Decisões válidas e erros de regra (ex.: IR, vencimento) entram como métricas secundárias;
   - custo: ~4 × (200 + 75) Decisões. Exige aprovação do usuário.
5. **Banco de perguntas** é mantido só como teste de regressão das notas de regra (perguntas sobre regra válida em D), não como meta de cobertura conceitual.

## Impacto nos documentos

- PRD `memoria-vault`: objetivos de núcleo (~150 notas, Banco ≥ 90%) passam a ser "notas de regra cobrindo as regras usadas pelo motor e pelo analista + playbooks por instrumento + experimento de utilidade".
- Techspec `memoria-vault`: tipo `playbook` em `schema.py`, `_modelos/playbook.md`, integridade atemporal e visibilidade sempre.
- Techspec `analista`: o workspace já recebe a cópia do Vault; o experimento precisa da opção de Versão `vault: nenhum | regras_playbooks | completo`.
- Nova tarefa: `tasks/prd-memoria-vault/8_task.md` (pendente; depende da aprovação desta proposta e da linha de base da v001).

## Decisões do usuário

- [ ] Aprovar esta proposta (ou ajustar).
- [ ] Revisar e aprovar os Lotes na ordem P1 → P2 → (P3 após o experimento).
- [ ] Autorizar o custo do experimento quando a v001 estiver congelada.
