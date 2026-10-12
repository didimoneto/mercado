"""Como os renderizadores do Snapshot escrevem o que identifica a época e a escala: datas, meses, anos, o volume
financeiro, a quantidade das posições, os fundamentos em valor absoluto, o porte e o papel de objeto de opções.

`Rotulos` (o padrão, `NOMEADOS`) é o modo nomeado, exatamente o formato de `snapshot.formato` (datas `aaaa-mm-dd`,
meses `aaaa-mm`, anos por extenso, volume em R$ milhões, fundamentos absolutos): o Snapshot nomeado não muda com a
existência deste módulo. O modo anonimizado (`snapshot.anonimizar.RotulosAnonimos`) troca as datas por pregões
relativos a D (`P-n`, `P0`, `P+n`), os meses e anos por relativos (`M-n`, `ano D+1`), o volume por volume relativo,
esconde a quantidade (que, com o valor em reais, revelaria o preço absoluto) e os fundamentos absolutos (ficam as
razões e a faixa de porte).

Os renderizadores (`snapshot.resumo`, `snapshot.detalhes`, `snapshot.opcoes_md`, `snapshot.tabelas`) recebem os
rótulos explicitamente; nada aqui lê a base.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from mercado.snapshot import formato as f
from mercado.snapshot.celulas import como_float

ModoSnapshot = Literal["nomeado", "anonimizado"]


class Rotulos:
    """Os rótulos do modo nomeado (ver o módulo); o modo anonimizado sobrescreve os métodos. Os renderizadores só
    chamam métodos daqui: nenhum pergunta em que modo está."""

    modo: ModoSnapshot = "nomeado"
    """O `modo` do `manifesto.json`."""
    cabecalho_volume = "Vol. R$ mi"
    """O cabeçalho da coluna de volume do histórico diário (no anonimizado, o volume relativo)."""
    unidade_preco = "R$ 1"
    """A unidade de preço das gregas por variação do objeto (no anonimizado, o ponto da escala base 100)."""

    def d_manifesto(self, d: date) -> date | None:
        """O D do `manifesto.json` (nulo no anonimizado: nenhuma data absoluta no Snapshot)."""
        return d

    def volume(self, valor: object) -> str:
        """O volume financeiro de um pregão do histórico: em R$ milhões (no anonimizado, relativo à média recente)."""
        return f.milhoes(como_float(valor))

    def fundamento_visivel(self, coluna: str) -> bool:
        """Se `ativos/<TICKER>.md` mostra o fundamento `coluna` (no anonimizado, os em reais ficam de fora:
        identificariam a companhia; sobram as razões e o porte)."""
        del coluna
        return True

    def data(self, valor: object) -> str:
        """Uma data qualquer (`n/d` se nula; qualquer outra coisa é erro de programação, como em `formato.data`)."""
        return f.data(valor)

    def vencimento(self, valor: date, pregoes: int | None) -> str:
        """O vencimento de uma série, sabendo quantos pregões faltam até ele (nulo sem cálculo)."""
        del pregoes
        return f.data(valor)

    def mes(self, valor: date) -> str:
        """O mês de referência de uma série mensal ou trimestral (IPCA, PIB)."""
        return valor.strftime("%Y-%m")

    def referencia_mensal(self, valor: date) -> str:
        """A referência de um ponto de série mensal ou trimestral nas tabelas de `macro.md` (no nomeado, a data
        inteira, como sempre foi; no anonimizado, o mês relativo `M-n`)."""
        return f.data(valor)

    def ano(self, ano: str) -> str:
        """Um ano de referência do Focus (`"2012"`)."""
        return ano

    def quantidade(self, quantidade: int) -> str:
        return str(quantidade)

    def porte(self, ticker: str) -> str | None:
        """A faixa de porte da companhia (só no anonimizado, no lugar dos valores absolutos)."""
        del ticker
        return None

    def papel_objeto(self, ticker: str) -> str:
        """Como `ativos/<TICKER>.md` diz que o ativo é objeto de opções."""
        del ticker
        return "objeto de opções"

    def objeto_do_ativo(self, ticker: str) -> str:
        """O código do ativo como objeto de opções (no nomeado, o mesmo ticker)."""
        return ticker

    def ativo_do_codigo(self, codigo: str) -> str:
        """O ativo (`ativos/<X>.md`) de um código de ativo ou de objeto (no nomeado, o mesmo ticker)."""
        return codigo


NOMEADOS = Rotulos()
"""Os rótulos do modo nomeado."""
