"""Regras de mercado da B3: única fonte de calendário, liberação, lote, ajuste, opções, custos e tributação.

Módulos: `calendario` (pregões), `liberacao` (`liberado_em` de cada dado), `lote` (FATCOT), `opcoes`
(tipo, estilo, dias úteis até o vencimento, vencimento e exercício por época), `classes` (classe dos ativos
do COTAHIST), `ajuste` (fatores de proventos do preço ajustado), `correcoes` (eventos errados da B3 a
ignorar), `custos` (emolumentos por vigência), `tributacao` (IR por vigência, só consultas) e `vigencia`
(validação e escolha das vigências); datas locais usam o fuso daqui.
"""

from __future__ import annotations

from zoneinfo import ZoneInfo

# Fuso da B3 e das fontes brasileiras. Define a data local de pregão, de publicação e de download
# (a cópia datada de uma fonte baixada às 23h de São Paulo pertence àquele dia, mesmo que em UTC
# já seja o dia seguinte).
FUSO_B3 = ZoneInfo("America/Sao_Paulo")
