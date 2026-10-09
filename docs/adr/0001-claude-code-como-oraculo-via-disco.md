# Claude Code é o motor LLM, chamado como oráculo externo via disco

Status: atualizado pelo ADR 0011 (motor e analista se alternam; continua via disco).

Os agentes (analista, revisor, curador) rodam no próprio Claude Code, sem API paga. O backtest em Python nunca chama o LLM durante a simulação: uma etapa gera snapshots e chama `claude -p` em modo headless, gravando as decisões em `runs/<versao>/decisoes/`; outra simula lendo só esses arquivos. Assim o motor é testável sem LLM, as rodadas podem ser retomadas e o custo fica limitado ao plano do usuário, ao preço de rodadas lentas e da necessidade de amostragem.
