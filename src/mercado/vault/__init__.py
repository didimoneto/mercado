"""Vault de conhecimento (`knowledge/`): leitura de notas (`nota`), schemas do frontmatter (`schema`),
verificação de integridade (`integridade`), visibilidade em D (`temporal`) e cópia filtrada do Vault em D
(`materializar`), Lote de curadoria (`lote`: curador → verificador → correção → relatório; staging, estado e
pendências em `estado_lote`, saída do verificador em `verificacao`, relatório em `relatorio_lote`), `aprovar`,
guarda de escrita via git (`guarda`) e incorporação das notas aprovadas (`incorporar`).

A avaliação pelo Banco de perguntas chega na Tarefa 6.0 do PRD `memoria-vault`.
"""
