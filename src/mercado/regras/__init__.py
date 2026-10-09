"""Regras de mercado da B3: única fonte de calendário, liberação, lote, ajuste e opções (techspec).

Por enquanto só o fuso; os módulos `calendario`, `liberacao`, `lote`, `ajuste` e `opcoes` chegam nas
próximas tarefas e devem importar o fuso daqui.
"""

from __future__ import annotations

from zoneinfo import ZoneInfo

# Fuso da B3 e das fontes brasileiras. Define a data local de pregão, de publicação e de download
# (a cópia datada de uma fonte baixada às 23h de São Paulo pertence àquele dia, mesmo que em UTC
# já seja o dia seguinte).
FUSO_B3 = ZoneInfo("America/Sao_Paulo")
