# Recortes reais da CVM (Tarefa 6.0 do dados-b3)

Baixados de `dados.cvm.gov.br` e do ENET (`www.rad.cvm.gov.br`) em 2026-10-10 e recortados por
`gerar_recortes.py` (rodado sobre os arquivos completos, que não ficam no repositório e são baixados de novo
quando for preciso regenerar: ver o docstring do script). Licença ODbL (CVM).

| Arquivo | Conteúdo |
|---|---|
| `dfp_cia_aberta_2025.zip` | DFP 2025: índice e CSVs (BPA, BPP, DRE, DFC_MI, DFC_MD, DVA, composição do capital) só da Energisa (v1 12/03/2026, v2 e v3 13/03/2026) e do Bradesco (v1 05/02/2026, v2 25/03/2026). Os CSVs trazem só a última versão. |
| `dfp_cia_aberta_2010.zip` | DFP 2010 da Energisa (v1, a única; sem composição do capital, que só existe nos ZIPs desde 2020). |
| `itr_cia_aberta_2011.zip` | ITR 2011 da Energisa: 1T (v1, v2), 2T (v1, v2, v3), 3T (v1 09/11/2011, v2 17/02/2012). |
| `itr_cia_aberta_2025.zip` | ITR 2025 da Energisa (1T, 2T, 3T; só v1). |
| `fca_cia_aberta_2025.zip`, `fca_cia_aberta_2026.zip` | FCA (índice, `valor_mobiliario`, `geral`) da AXIA/Eletrobras (troca ELET3/ELET5/ELET6 -> AXIA3/AXIA7 no FCA 2026), Energisa e Bradesco. |
| `ipe_cia_aberta_2025.zip` | IPE 2025: 40 entregas da Energisa, 2 linhas idênticas da INTER (a CVM repete linhas), um relatório de proventos do BB sem protocolo e calendários de eventos do Bradesco. |
| `enet_155325.zip`, `enet_155361.zip` | Documento do ENET da DFP 2025 da Energisa v1 e v3 (formato novo, `XmlDemonstracoesFinanceiras`). v1 difere do CSV em 4 contas da DFC (6.03.02 e 6.03.03, individual e consolidado); v3 bate com o CSV conta a conta. |
| `enet_152753.zip` | ITR 3T2025 da Energisa v1 (formato novo do ITR, raiz `XmlInformacoesTrimestraisFinanceiras`). |
| `enet_12474.zip`, `enet_14440.zip` | ITR 3T2011 da Energisa v1 e v2 (formato antigo: ZIP interno `.itr` com `InfoFinaDFin.xml`). v2 bate com o CSV; v1 difere (reapresentação). |
| `enet_5374.zip` | DFP 2010 da Energisa v1 (formato antigo, ZIP interno `.dfp`). |
| `pregoes.txt` | Pregões de 2010-01-04 a 2026-10-08 (da carga real do COTAHIST), para o calendário dos testes. |

Recortes feitos nos documentos do ENET (os valores não mudam):

- o PDF (até ~10 MB) virou um marcador de poucos bytes com o mesmo nome (testa o descarte);
- formato novo: saíram `AnexosDocumento` (anexos em base64), `PareceresDeclaracoes`, o conteúdo da DMPL e as
  contas sem descrição além de duas por seção (posições do plano não usadas, que o leitor descarta);
- formato antigo: saíram, de cada conta, o bloco `PeriodoDemonstracaoFinanceira` repetido (vazio) e as
  fórmulas do plano; dos arquivos de períodos e de capital, o formulário aninhado. `Documento.xml` ficou inteiro.
