"""Schemas canônicos das tabelas normalizadas (techspec, "Modelos de Dados").

Toda tabela termina com as colunas comuns (`COLUNAS_COMUNS`): `publicado_em` (Data de publicação),
`liberado_em` (primeiro pregão em que o dado pode ser usado, de `mercado.regras.liberacao`),
`qualidade` (`original`, `revisado` ou `aproximado`), `fonte` e `carga_id` (a carga que trouxe o bruto
de origem para o armazém; ver `mercado.raw.armazem.ResultadoDownload.carga_id`).

`validar_schema` é a checagem usada na escrita: mesmas colunas, na mesma ordem, com os mesmos tipos,
colunas comuns sem nulos e `liberado_em >= publicado_em`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Any, Literal, get_args, overload

import polars as pl

from mercado.regras.lote import TIPO_PRECO

QUALIDADES = ("original", "revisado", "aproximado")  # da melhor para a pior (o "pior" de vários insumos)
TIPO_QUALIDADE = pl.Enum(QUALIDADES)  # ordenado como `QUALIDADES`: `.max()` de uma coluna nele é a pior


def pior_qualidade(qualidades: Iterable[str]) -> str:
    """A pior de várias qualidades (`QUALIDADES`): a de um dado calculado a partir de vários insumos. Em polars, a
    mesma regra é o `max` de colunas `TIPO_QUALIDADE`."""
    return max(qualidades, key=QUALIDADES.index)


# De onde veio a linha: acrescentadas por `quadro` a partir do bruto (o resto vem da própria fonte).
COLUNAS_DE_ORIGEM = pl.Schema({"fonte": pl.String(), "carga_id": pl.String()})

COLUNAS_COMUNS = pl.Schema(
    {
        "publicado_em": pl.Date(),
        "liberado_em": pl.Date(),
        "qualidade": TIPO_QUALIDADE,
        **COLUNAS_DE_ORIGEM,
    }
)

TIPO_VOLUME = pl.Decimal(18, 2)

# Valores de negociação do COTAHIST, iguais em `precos` e `opcoes` (preços por unidade, FATCOT aplicado).
_NEGOCIACAO_COTAHIST = {
    "abertura": TIPO_PRECO,
    "maxima": TIPO_PRECO,
    "minima": TIPO_PRECO,
    "medio": TIPO_PRECO,
    "fechamento": TIPO_PRECO,
    "oferta_compra": TIPO_PRECO,
    "oferta_venda": TIPO_PRECO,
    "negocios": pl.Int64(),
    "quantidade": pl.Int64(),
    "vol_financeiro": TIPO_VOLUME,
    "fatcot": pl.Int32(),
}


def _com_colunas_comuns(colunas: dict[str, pl.DataType]) -> pl.Schema:
    repetidas = sorted(set(colunas) & set(COLUNAS_COMUNS))
    if repetidas:
        raise ValueError(f"colunas comuns não entram no schema próprio da tabela: {repetidas}")
    return pl.Schema({**colunas, **COLUNAS_COMUNS})


PREGOES = _com_colunas_comuns({"data": pl.Date()})

PRECOS = _com_colunas_comuns(
    {
        "data": pl.Date(),
        "ticker": pl.String(),
        "classe": pl.String(),
        "codbdi": pl.String(),
        "tpmerc": pl.String(),
        "especi": pl.String(),
        "nomres": pl.String(),
        "isin": pl.String(),
        **_NEGOCIACAO_COTAHIST,
    }
)

OPCOES = _com_colunas_comuns(
    {
        "data": pl.Date(),
        "ticker": pl.String(),
        "tipo": pl.String(),
        "estilo": pl.String(),
        "strike": TIPO_PRECO,
        "vencimento": pl.Date(),
        "objeto_isin": pl.String(),
        "objeto_ticker": pl.String(),
        "codbdi": pl.String(),
        "tpmerc": pl.String(),
        "especi": pl.String(),
        "nomres": pl.String(),
        **_NEGOCIACAO_COTAHIST,
    }
)


# Valor por ação (dinheiro) e razão de eventos dos proventos da B3: até 11 casas decimais no JSON.
TIPO_VALOR_PROVENTO = pl.Decimal(24, 12)

PROVENTOS = _com_colunas_comuns(
    {
        "emissor": pl.String(),  # código de 4 caracteres da B3 (PETR)
        "ticker": pl.String(),  # ticker do lote padrão do ISIN na data-com
        "isin": pl.String(),  # o ativo ajustado (o preço ajustado liga evento e preço pelo ISIN)
        "tipo": pl.String(),  # `mercado.regras.ajuste.TIPOS`
        "data_aprovacao": pl.Date(),
        "data_com": pl.Date(),
        "data_ex": pl.Date(),  # 1º pregão após a data-com; nulo se o calendário ainda não a conhece
        "data_pagamento": pl.Date(),  # quando a B3 informa (só eventos recentes)
        "valor": TIPO_VALOR_PROVENTO,  # dinheiro por ação (subscrição: preço de emissão); nulo nos eventos
        "fator": TIPO_VALOR_PROVENTO,  # razão do evento (ações depois ÷ antes); nulo no dinheiro
        "parcela": pl.Int32(),  # 1, 2... entre eventos iguais (a B3 repete o provento pago em parcelas)
        "liberado_apos_data_com": pl.Boolean(),  # alerta: ficou público depois da data-com
    }
)

INDICES = _com_colunas_comuns(
    {
        "data": pl.Date(),
        "indice": pl.String(),  # código da B3 (IBOV, IFIX, SMLL...)
        "valor": pl.Decimal(18, 2),  # pontos no fechamento
    }
)


# Valores das séries macro e das estatísticas do Focus: o SGS traz até 6 casas (CDI diário 0,032780), o
# SIDRA até 2 e o Focus até 4; 10 casas cobrem todos sem arredondar (as fontes recusam valor com mais casas).
CASAS_VALOR_MACRO = 10
TIPO_VALOR_MACRO = pl.Decimal(28, CASAS_VALOR_MACRO)

# As séries de `macro` (fontes `bcb`, SGS, e `ibge`, SIDRA): os nomes que as fontes gravam e que
# `BaseEm.macro` aceita.
SERIES_MACRO = (
    "cdi",
    "selic",
    "selic_meta",
    "ptax_venda",
    "ipca",
    "pib_var_trimestral",
    "pib_indice_dessaz",
    "desemprego_trimestral",
    "desemprego_movel",
)

MACRO = _com_colunas_comuns(
    {
        "serie": pl.String(),  # nome canônico (`cdi`, `ipca`, `pib_var_trimestral`...; ver as fontes bcb e ibge)
        "data_ref": pl.Date(),  # dia do valor (séries diárias) ou primeiro dia do período de referência
        "valor": TIPO_VALOR_MACRO,
    }
)

FOCUS = _com_colunas_comuns(
    {
        "indicador": pl.String(),  # `ipca`, `selic`, `pib`, `cambio`
        "data_coleta": pl.Date(),  # `Data` do Olinda
        "data_referencia": pl.String(),  # período projetado como o Olinda escreve (`2025` nas expectativas anuais)
        "mediana": TIPO_VALOR_MACRO,
        "media": TIPO_VALOR_MACRO,
        "desvio": TIPO_VALOR_MACRO,
        "minimo": TIPO_VALOR_MACRO,
        "maximo": TIPO_VALOR_MACRO,
        "respondentes": pl.Int32(),
    }
)

# Taxas em % a.a. (Tesouro com 2 casas, ANBIMA com 4) e PUs do Tesouro Direto em reais (2 casas).
CASAS_TAXA = 4
TIPO_TAXA = pl.Decimal(12, CASAS_TAXA)
TIPO_PU = pl.Decimal(18, 2)

CURVA = _com_colunas_comuns(
    {
        "data": pl.Date(),  # Data Base
        "titulo": pl.String(),  # Tipo Titulo do Tesouro Direto (`Tesouro Prefixado`, `Tesouro IPCA+`...)
        "vencimento": pl.Date(),
        "taxa_compra": TIPO_TAXA,
        "taxa_venda": TIPO_TAXA,
        "pu_compra": TIPO_PU,
        "pu_venda": TIPO_PU,
        "pu_base": TIPO_PU,
    }
)

ETTJ = _com_colunas_comuns(
    {
        "data": pl.Date(),  # Dt_Ref da ANBIMA
        "curva": pl.String(),  # `pre`, `ipca`, `inflacao_implicita`, `pre_circular_3361`
        "vertice_du": pl.Int32(),  # prazo em dias úteis
        "taxa": TIPO_TAXA,
    }
)

# Parâmetros do modelo Svensson ajustado pela ANBIMA (notação científica no CSV: número de modelo, não dinheiro).
ETTJ_SVENSSON = _com_colunas_comuns(
    {
        "data": pl.Date(),
        "curva": pl.String(),  # `pre`, `ipca`
        "beta1": pl.Float64(),
        "beta2": pl.Float64(),
        "beta3": pl.Float64(),
        "beta4": pl.Float64(),
        "lambda1": pl.Float64(),
        "lambda2": pl.Float64(),
    }
)


# --- CVM (Tarefa 6.0): cadastro (FCA), demonstrações DFP/ITR, composição do capital e Eventos (IPE) ---------

# Valores das contas como a CVM publica (VL_CONTA com 10 casas no CSV; inteiros pt-BR nos XMLs), na escala
# da coluna `escala` (`ESCALAS_CVM`): o valor em reais é vl_conta × multiplicador da escala.
TIPO_VALOR_CONTA = pl.Decimal(28, 10)

# Escalas da moeda e das quantidades de ações (ESCALA_MOEDA do CSV; códigos 1 e 2 dos XMLs).
ESCALAS_CVM = ("UNIDADE", "MIL")

# Pontuação do CNPJ formatado (`00.864.214/0001-06`): as tabelas guardam só os 14 dígitos.
_PONTUACAO_CNPJ = r"[.\-/]"


@overload
def cnpj_sem_pontuacao(cnpj: str) -> str: ...
@overload
def cnpj_sem_pontuacao(cnpj: pl.Expr) -> pl.Expr: ...
def cnpj_sem_pontuacao(cnpj: str | pl.Expr) -> str | pl.Expr:
    """`00.864.214/0001-06` -> `00864214000106`, num texto ou numa expressão polars (a regra única de como o
    CNPJ é guardado; as fontes ainda conferem os 14 dígitos)."""
    if isinstance(cnpj, str):
        return re.sub(_PONTUACAO_CNPJ, "", cnpj)
    return cnpj.str.replace_all(_PONTUACAO_CNPJ, "")


# Documentos de demonstrações financeiras (CATEG_DOC do índice).
TIPOS_DOCUMENTO_CVM = ("DFP", "ITR")

# Demonstrações carregadas (sufixo dos CSVs `<tipo>_cia_aberta_<demonstracao>_<ind|con>_<ano>.csv`).
DEMONSTRACOES_CVM = ("BPA", "BPP", "DRE", "DFC_MI", "DFC_MD", "DVA")

# Período de cada linha: `saldo` (balanço, na data de referência), `acumulado` (do início do exercício até a
# data de referência) ou `trimestre` (só os três meses do trimestre; ITR, DRE). No 1º trimestre e na DFP os
# dois coincidem e só existe `acumulado`.
PERIODOS_CVM = ("saldo", "acumulado", "trimestre")

DEMONSTRACOES = _com_colunas_comuns(
    {
        "cnpj": pl.String(),  # 14 dígitos, sem pontuação
        "tipo": pl.String(),  # `TIPOS_DOCUMENTO_CVM`
        "dt_refer": pl.Date(),  # data de referência do documento (fim do trimestre ou do exercício)
        "versao": pl.Int32(),  # VERSAO do índice (1 = original; reapresentações 2, 3...)
        "demonstracao": pl.String(),  # `DEMONSTRACOES_CVM`
        "consolidado": pl.Boolean(),
        "cd_conta": pl.String(),
        "periodo": pl.String(),  # `PERIODOS_CVM`
        "dt_ini_exerc": pl.Date(),  # início do período (nulo no balanço)
        "dt_fim_exerc": pl.Date(),
        "ds_conta": pl.String(),
        "vl_conta": TIPO_VALOR_CONTA,
        "escala": pl.String(),  # `ESCALAS_CVM`
        "conta_fixa": pl.Boolean(),  # conta do plano padrão da CVM (ST_CONTA_FIXA = S)
        "id_doc": pl.Int64(),  # ID_DOC do índice: o documento no ENET (LINK_DOC)
    }
)

# Composição do capital, com as quantidades de ações como a companhia informou, na escala `escala_qtd`
# (ações = quantidade × multiplicador da escala). O CSV da CVM não traz a escala: ela vem do XML do documento
# ou é inferida (`fontes.cvm_demonstracoes.inferir_escala_qtd`); nula = desconhecida.
CAPITAL = _com_colunas_comuns(
    {
        "cnpj": pl.String(),
        "tipo": pl.String(),
        "dt_refer": pl.Date(),
        "versao": pl.Int32(),
        "qtd_on": pl.Int64(),  # ações ordinárias do capital integralizado
        "qtd_pn": pl.Int64(),  # preferenciais (todas as classes)
        "qtd_total": pl.Int64(),
        "tesouraria_on": pl.Int64(),
        "tesouraria_pn": pl.Int64(),
        "tesouraria_total": pl.Int64(),
        "escala_qtd": pl.String(),  # `ESCALAS_CVM` ou nula (desconhecida)
        "id_doc": pl.Int64(),
    }
)

# Eventos (IPE): fatos relevantes, comunicados, avisos aos acionistas, calendários etc. O documento fica no link.
EVENTOS = _com_colunas_comuns(
    {
        "num_protocolo": pl.Int64(),  # numProtocolo do link: identifica a entrega no ENET (único em todos os anos)
        "protocolo": pl.String(),  # Protocolo_Entrega (nulo nos relatórios de proventos e nas entregas até 2015)
        "versao": pl.Int32(),  # nula nas entregas até 2015
        "cnpj": pl.String(),
        "denominacao": pl.String(),
        "codigo_cvm": pl.String(),
        "categoria": pl.String(),
        "tipo": pl.String(),
        "especie": pl.String(),
        "assunto": pl.String(),
        "data_referencia": pl.Date(),
        "data_entrega": pl.Date(),
        "apresentacao": pl.String(),  # Tipo_Apresentacao (AP - Apresentação, RE - Reapresentação...)
        "link": pl.String(),
    }
)

# Ticker <-> CNPJ (FCA valor_mobiliario, só ações e units negociadas em bolsa). Cada FCA entregue é uma versão
# da lista de valores mobiliários da companhia; vale a do maior `id_documento` liberado (o FCA mais recente).
EMPRESAS = _com_colunas_comuns(
    {
        "cnpj": pl.String(),
        "ticker": pl.String(),
        "id_documento": pl.Int64(),  # ID_Documento do FCA (sequência do ENET: cresce com a entrega)
        "dt_refer": pl.Date(),  # Data_Referencia do FCA
        "denominacao": pl.String(),
        "valor_mobiliario": pl.String(),  # `Ações Ordinárias`, `Ações Preferenciais`, `Units`
        "classe_pn": pl.String(),  # sigla da classe preferencial (PNA, PNB...), quando informada
        "inicio": pl.Date(),  # Data_Inicio_Negociacao (a menor entre as linhas do ticker)
        "fim": pl.Date(),  # Data_Fim_Negociacao (nula enquanto negocia)
        "segmento": pl.String(),  # segmento de listagem (Novo Mercado, Nível 1...)
        "setor": pl.String(),  # Setor_Atividade do FCA geral
    }
)

# Saída de `BaseEm.indicadores` (calculada sob demanda em D, não gravada): um ticker por linha, com o preço de
# D, os fundamentos do último documento liberado e as datas de publicação/liberação do insumo mais recente.
TIPO_INDICADOR = pl.Float64()
INDICADORES = pl.Schema(
    {
        "ticker": pl.String(),
        "cnpj": pl.String(),
        "data_preco": pl.Date(),  # último pregão com fechamento do ticker até D
        "preco": TIPO_PRECO,
        "dt_refer": pl.Date(),  # documento mais recente liberado (balanço e fim da janela TTM)
        "valor_mercado": TIPO_INDICADOR,  # Σ classes: fechamento × ações em circulação (reais)
        "receita_ttm": TIPO_INDICADOR,
        "ebitda_ttm": TIPO_INDICADOR,
        "lucro_ttm": TIPO_INDICADOR,
        "patrimonio_liquido": TIPO_INDICADOR,
        "divida_liquida": TIPO_INDICADOR,
        "p_l": TIPO_INDICADOR,
        "p_vp": TIPO_INDICADOR,
        "ev_ebitda": TIPO_INDICADOR,
        "roe": TIPO_INDICADOR,
        "roic": TIPO_INDICADOR,
        "margem_bruta": TIPO_INDICADOR,
        "margem_liquida": TIPO_INDICADOR,
        "divida_liquida_ebitda": TIPO_INDICADOR,
        "dy_12m": TIPO_INDICADOR,
        "publicado_em": pl.Date(),  # o mais recente entre os insumos
        "liberado_em": pl.Date(),  # o mais recente entre os insumos (sempre <= D)
        "qualidade": TIPO_QUALIDADE,  # a pior entre os insumos: demonstrações, capital e FCA (`QUALIDADES`)
    }
)


# --- Derivados materializados (Tarefa 7.0): Universo mensal e gregas das opções ---------------------------

# Universo do mês (RF-22 a RF-24; `mercado.derivados.universo`): uma linha por ativo que entra, como ação/ETF
# entre os mais líquidos, como ativo-objeto das opções mais líquidas, ou as duas coisas (PETR4). Calculado no
# 1º pregão do mês só com os pregões anteriores a ele; liberado nesse pregão.
UNIVERSO = _com_colunas_comuns(
    {
        "mes": pl.Date(),  # 1º dia do mês do Universo
        "ticker": pl.String(),
        "isin": pl.String(),  # do último pregão da janela em que o ticker negociou
        "classe": pl.String(),  # `regras.classes.Classe` (acao ou etf) no último pregão negociado da janela
        "acoes_etfs": pl.Boolean(),  # entre as ações/ETFs de maior volume médio (`universo.acoes_etfs`)
        "objeto_opcoes": pl.Boolean(),  # entre os ativos-objeto de maior volume médio em opções
        "posicao": pl.Int32(),  # posição entre as ações/ETFs elegíveis pelo volume médio (nula se inelegível)
        "vol_medio": TIPO_VOLUME,  # volume financeiro médio do lote padrão nos pregões da janela (sem negócio = 0)
        "presenca": pl.Float64(),  # fração dos pregões da janela com negócio no lote padrão
        "posicao_opcoes": pl.Int32(),  # posição entre os objetos elegíveis pelo volume médio em opções (ou nula)
        "vol_medio_opcoes": TIPO_VOLUME,  # volume financeiro médio das opções sobre o ativo na janela (ou nulo)
        "presenca_opcoes": pl.Float64(),  # fração dos pregões da janela com negócio nas opções sobre o ativo
    }
)

# Situação do cálculo de cada série em `opcoes_gregas` (só `calculada` tem vol implícita e gregas):
# - calculada;
# - iliquida: menos negócios no pregão que `gregas.negocios_minimos`;
# - sem_solucao: o preço não tem vol implícita (abaixo do valor intrínseco ou acima do máximo do modelo);
# - no_vencimento: pregão do vencimento (0 dias úteis até ele);
# - sem_calendario: vencimento num ano sem feriados cadastrados (dias úteis desconhecidos);
# - sem_objeto: o ativo-objeto não negociou no lote padrão no pregão;
# - sem_taxa: nenhum CDI divulgado até o pregão, ou o último tem mais de `gregas.cdi_defasagem_maxima` pregões.
Situacao = Literal[
    "calculada", "iliquida", "sem_solucao", "no_vencimento", "sem_calendario", "sem_objeto", "sem_taxa"
]  # fmt: skip
SITUACOES_GREGAS: tuple[Situacao, ...] = get_args(Situacao)
# Modelo de precificação tentado em cada série (`mercado.derivados.precificacao`): europeia (e americana sem
# provento) e americana com provento até o vencimento.
Modelo = Literal["black_scholes", "quantlib_fd_dividendos"]
MODELOS_GREGAS: tuple[Modelo, ...] = get_args(Modelo)

# Vol implícita e gregas por pregão (RF-25/26; `mercado.derivados.opcoes_gregas`) das séries negociadas no pregão
# sobre os ativos-objeto do Universo vigente. Só usa dados do próprio pregão (fechamentos brutos da opção e do
# objeto), o último CDI divulgado até ele e os proventos em dinheiro liberados até ele com data-ex depois dele e
# até o vencimento. Unidades: iv ao ano (base 252), theta por dia útil, vega por 1 ponto percentual de vol.
OPCOES_GREGAS = _com_colunas_comuns(
    {
        "data": pl.Date(),
        "ticker": pl.String(),
        "objeto_ticker": pl.String(),
        "spot": TIPO_PRECO,  # fechamento bruto do objeto no pregão (nulo em `sem_objeto`)
        "du_venc": pl.Int32(),  # pregões depois de D até o vencimento (`regras.opcoes`; nulo em `sem_calendario`)
        "taxa": pl.Float64(),  # CDI anualizado, contínuo na base 252 (`regras.opcoes.taxa_do_cdi`)
        "vp_dividendos": pl.Float64(),  # valor presente dos proventos em dinheiro até o vencimento (por ação)
        "moneyness": pl.Float64(),  # strike / spot (`regras.opcoes.moneyness`)
        "iv": pl.Float64(),
        "delta": pl.Float64(),
        "gama": pl.Float64(),
        "theta": pl.Float64(),
        "vega": pl.Float64(),
        "modelo": pl.Enum(MODELOS_GREGAS),  # nulo se não houve tentativa de precificação
        "situacao": pl.Enum(SITUACOES_GREGAS),
    }
)


# Colunas de `opcoes_gregas` que `BaseEm.opcoes(com_gregas=True)` acrescenta a cada linha de `opcoes`: nome na saída
# -> coluna de `opcoes_gregas`. A `qualidade` das gregas (a pior entre a opção, o spot, o CDI e os proventos usados)
# vira `qualidade_gregas`; a `qualidade` da saída é a da linha da opção.
COLUNAS_GREGAS: dict[str, str] = {
    **{c: c for c in OPCOES_GREGAS if c not in ("data", "ticker", "objeto_ticker", *COLUNAS_COMUNS)},
    "qualidade_gregas": "qualidade",
}

# Saída de `BaseEm.opcoes(objeto, com_gregas=True)`: as colunas próprias de `opcoes`, as de `COLUNAS_GREGAS` (nulas
# na série sem linha em `opcoes_gregas`, que não foi calculada: objeto fora do Universo do mês) e as colunas comuns
# da opção.
OPCOES_COM_GREGAS = pl.Schema(
    {
        **{c: t for c, t in OPCOES.items() if c not in COLUNAS_COMUNS},
        **{saida: OPCOES_GREGAS[origem] for saida, origem in COLUNAS_GREGAS.items()},
        **COLUNAS_COMUNS,
    }
)


class SchemaInvalido(ValueError):
    """Linhas fora do schema canônico da tabela (colunas, tipos ou colunas comuns)."""


def quadro(
    schema: pl.Schema, linhas: pl.DataFrame | Sequence[Sequence[Any]], *, fonte: str, carga_id: str
) -> pl.DataFrame:
    """As linhas de um bruto no schema canônico `schema`, com `fonte` e `carga_id` acrescentados.

    `linhas` traz as colunas da tabela até `qualidade` (as próprias, `publicado_em`, `liberado_em` e
    `qualidade`), na ordem do schema: tuplas, ou um DataFrame já nesses tipos (nada é convertido em
    silêncio; tipo diferente é `SchemaInvalido`).
    """
    sem_origem = pl.Schema({c: t for c, t in schema.items() if c not in COLUNAS_DE_ORIGEM})
    if isinstance(linhas, pl.DataFrame):
        diferencas = diferencas_de_schema(linhas.schema, sem_origem)
        if diferencas:
            raise SchemaInvalido(f"linhas de {fonte} fora do schema: {'; '.join(diferencas)}")
        df = linhas
    else:
        df = pl.DataFrame(linhas, schema=sem_origem, orient="row")
    origem = {"fonte": fonte, "carga_id": carga_id}
    return df.with_columns(pl.lit(origem[c], tipo).alias(c) for c, tipo in COLUNAS_DE_ORIGEM.items())


def diferencas_de_schema(obtido: pl.Schema, esperado: pl.Schema) -> list[str]:
    """Descrição de cada diferença entre dois schemas (vazia se iguais, inclusive na ordem)."""
    diferencas = []
    faltando = [c for c in esperado if c not in obtido]
    sobrando = [c for c in obtido if c not in esperado]
    if faltando:
        diferencas.append(f"faltam {faltando}")
    if sobrando:
        diferencas.append(f"sobram {sobrando}")
    for coluna, tipo in esperado.items():
        if coluna in obtido and obtido[coluna] != tipo:
            diferencas.append(f"{coluna}: {obtido[coluna]} em vez de {tipo}")
    if not diferencas and list(obtido) != list(esperado):
        diferencas.append(f"ordem das colunas {list(obtido)} em vez de {list(esperado)}")
    return diferencas


def validar_schema(df: pl.DataFrame, tabela: str, esperado: pl.Schema) -> None:
    """Levanta `SchemaInvalido` se `df` não estiver exatamente no schema canônico `esperado`."""
    diferencas = diferencas_de_schema(df.schema, esperado)
    if diferencas:
        raise SchemaInvalido(f"{tabela}: fora do schema canônico: {'; '.join(diferencas)}")
    nulas = {c: n for c in COLUNAS_COMUNS if (n := df[c].null_count())}
    if nulas:
        raise SchemaInvalido(f"{tabela}: colunas comuns com nulos {nulas}")
    antes = df.filter(pl.col("liberado_em") < pl.col("publicado_em")).height
    if antes:
        raise SchemaInvalido(f"{tabela}: {antes} linha(s) com liberado_em antes de publicado_em")
