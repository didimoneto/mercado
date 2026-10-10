"""Vault de conhecimento (`knowledge/`): leitura de notas (`nota`), schemas do frontmatter (`schema`),
verificação de integridade (`integridade`), visibilidade em D (`temporal`) e cópia filtrada do Vault em D
(`materializar`), Lote de curadoria (`lote`: curador → verificador → correção → relatório; staging, estado e
pendências em `estado_lote`, saída do verificador em `verificacao`, relatório em `relatorio_lote`), `aprovar`,
guarda de escrita via git (`guarda`), incorporação das notas aprovadas (`incorporar`) e avaliação pelo Banco de
perguntas de referência (`banco`: formato e validação de `avaliacao/perguntas.yaml`; `avaliacao`: respondedor +
juiz; modelos em `resultado_avaliacao`, relatório e amostra em `relatorio_avaliacao`, calibração em `calibracao`).
Os JSON Schemas dos agentes são gerados por `esquema_json`. Núcleo v1: listas de tópicos por área
(`topicos`: `_config/topicos.yaml`, validação e o pedido de cada Lote) e progresso contra a meta (`nucleo`).
"""
