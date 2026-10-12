"""`BaseEm(D)`: a base como era conhecida no fechamento do pregão D (ADR 0007, porta única de leitura).

Cada tabela do registro (`mercado.tabelas.registro`) vira, numa conexão DuckDB em memória e efêmera,
uma relação com só as linhas de `liberado_em <= D`:

- tabela comum: as próprias linhas liberadas até D;
- tabela versionada: de cada documento, só a maior versão liberada até D (a versão inteira); e
  `<tabela>_versoes` com todas as versões liberadas até D (auditoria de reapresentações, RF-32).

O filtro é aplicado antes de o DuckDB ver os dados: cada relação é um `pyarrow.dataset` já filtrado
por `liberado_em <= D` (o pyarrow lê os Parquets; o DuckDB nunca recebe o caminho). A conexão nasce sem
acesso a arquivos, sem varredura de variáveis Python e com a configuração travada, então `sql()` só
alcança essas relações: `read_parquet`, `ATTACH`, `COPY`, `INSTALL` e `SET` que reabririam o acesso
levantam erro. A base nunca abre `data/mercado.duckdb` (o manifesto do armazém), então ler não disputa
o lock de escrita de uma carga em andamento.

Toda partição é conferida contra o schema canônico ao abrir (`SchemaInvalido` se divergir), e a base
precisa estar apta (`data/estado.json`); senão `BaseNaoApta`, a menos de `permitir_nao_apta=True` (aí o
motivo vai para o log e fica em `BaseEm.motivo_nao_apta`).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from types import TracebackType
from typing import Any

import duckdb
import polars as pl
import pyarrow as pa
import pyarrow.dataset as ds

from mercado.config import Config, carregar_config
from mercado.derivados import sql_indicadores, sql_precos_ajustados
from mercado.qualidade.estado import Estado, EstadoInvalido, ler_estado
from mercado.regras.ajuste import TIPOS_DE_RAZAO, TIPOS_EM_DINHEIRO
from mercado.regras.classes import TPMERC_LOTE
from mercado.regras.fundamentos import parametros_indicadores
from mercado.tabelas.escrita import anos_gravados, caminho_particao
from mercado.tabelas.registro import REGISTRO, SUFIXO_VERSOES, Registro, Tabela
from mercado.tabelas.schemas import (
    COLUNAS_COMUNS,
    COLUNAS_GREGAS,
    INDICADORES,
    OPCOES,
    OPCOES_COM_GREGAS,
    SERIES_MACRO,
    SchemaInvalido,
    cnpj_sem_pontuacao,
    diferencas_de_schema,
)

log = logging.getLogger(__name__)

# Conexão sem disco nem variáveis Python, com a configuração travada (nada disso volta por SQL).
_CONFIG_DUCKDB: dict[str, str | bool | int | float | list[str]] = {
    "enable_external_access": False,
    "python_enable_replacements": False,
    "lock_configuration": True,
}


class BaseNaoApta(RuntimeError):
    """A base não está apta (ou não tem estado): Rodadas e Paper trading não podem usá-la."""


class BaseEm:
    """Leitura ponto-no-tempo: tudo o que estava liberado no fechamento de `d`, e nada depois.

    Use como context manager (ou chame `fechar()`). `cfg` (padrão: `carregar_config()`) diz onde está
    a base; `registro` (padrão: o do projeto) existe para os testes montarem tabelas sintéticas e para o relatório
    de qualidade abrir só as tabelas do projeto com schema válido (um subconjunto de `REGISTRO`).
    """

    def __init__(
        self,
        d: date,
        *,
        permitir_nao_apta: bool = False,
        cfg: Config | None = None,
        registro: Registro = REGISTRO,
    ):
        if not isinstance(d, date) or isinstance(d, datetime):
            raise TypeError(f"BaseEm(D) recebe uma date (Data de decisão), não {type(d).__name__}")
        self._cfg = cfg if cfg is not None else carregar_config()
        self._d = d
        self._estado, self._motivo_nao_apta = _estado_e_motivo(self._cfg)
        if self._motivo_nao_apta is not None:
            if not permitir_nao_apta:
                raise BaseNaoApta(self._motivo_nao_apta)
            log.warning("%s (permitir_nao_apta: resultado só para exploração)", self._motivo_nao_apta)
        self._registro = registro
        self._con = duckdb.connect(":memory:", config=_CONFIG_DUCKDB)
        try:
            for tabela in registro.values():
                self._expor(tabela)
        except BaseException:
            self._con.close()
            raise

    def __enter__(self) -> BaseEm:
        return self

    def __exit__(
        self, tipo: type[BaseException] | None, erro: BaseException | None, rastro: TracebackType | None
    ) -> None:
        self.fechar()

    def fechar(self) -> None:
        self._con.close()

    @property
    def d(self) -> date:
        """A Data de decisão: as relações foram filtradas por ela ao abrir, então não muda."""
        return self._d

    @property
    def estado(self) -> Estado | None:
        """O `estado.json` lido ao abrir (None se ausente ou inválido)."""
        return self._estado

    @property
    def motivo_nao_apta(self) -> str | None:
        """Por que a base não está apta (ausente, inválido ou apta=false); None se apta."""
        return self._motivo_nao_apta

    @property
    def relacoes(self) -> tuple[str, ...]:
        """Nomes visíveis em `sql()`, na ordem do registro."""
        return tuple(nome for tabela in self._registro.values() for nome in tabela.relacoes)

    # --- consulta livre -------------------------------------------------------------------------

    def sql(self, consulta: str, parametros: Sequence[Any] | Mapping[str, Any] | None = None) -> pl.DataFrame:
        """Roda `consulta` sobre as relações já filtradas por D (`parametros` como no DuckDB: `?` ou `$nome`)."""
        return self._con.execute(consulta, parametros).pl()

    # --- leitura por tabela ---------------------------------------------------------------------

    def precos(
        self, tickers: Sequence[str] | None = None, desde: date | None = None, ajustado: bool = False
    ) -> pl.DataFrame:
        """Preços (por unidade) até D, ordenados por (data, ticker).

        Brutos por padrão. Com `ajustado=True`, os preços (abertura, máxima, mínima, médio, fechamento e
        ofertas) vêm multiplicados pelos fatores dos proventos liberados até D com data-ex até D, ligados
        pelo ISIN (`mercado/derivados/precos_ajustados.sql`, fórmulas de `mercado.regras.ajuste`);
        quantidade, negócios e volume continuam brutos.
        """
        if ajustado:
            return self._precos_ajustados(tickers, desde)
        condicoes: list[tuple[str, Any]] = []
        if tickers is not None:
            condicoes.append(("list_contains(?::VARCHAR[], ticker)", list(tickers)))
        if desde is not None:
            condicoes.append(("data >= ?", desde))
        return self._linhas("precos", condicoes)

    def opcoes(
        self,
        objeto: str,
        com_gregas: bool = True,
        desde: date | None = None,
    ) -> pl.DataFrame:
        """Séries de opções sobre `objeto` (ticker à vista) negociadas até D, ordenadas por (data, ticker).

        Com `com_gregas=True` (padrão), no schema `OPCOES_COM_GREGAS`: cada linha ganha as colunas de
        `opcoes_gregas` do mesmo pregão (vol implícita, gregas, `situacao`...) e `qualidade_gregas` (a pior entre os
        insumos do cálculo; `qualidade` continua a da opção). Só a situação `calculada` tem vol implícita; série sem
        linha em `opcoes_gregas` (objeto fora do Universo do mês) fica com essas colunas nulas.
        Uma série sem negócio num pregão não tem linha nele, e nada é copiado de outro pregão (RF-26).
        `desde` limita aos pregões a partir dessa data.
        """
        prefixo = "o." if com_gregas else ""
        condicoes: list[tuple[str, Any]] = [(f"{prefixo}objeto_ticker = ?", objeto)]
        if desde is not None:
            condicoes.append((f"{prefixo}data >= ?", desde))
        if not com_gregas:
            return self._linhas("opcoes", condicoes)
        colunas = ", ".join(
            [
                *(f"o.{_identificador(c)}" for c in OPCOES if c not in COLUNAS_COMUNS),
                *(f"g.{_identificador(origem)} AS {_identificador(saida)}" for saida, origem in COLUNAS_GREGAS.items()),
                *(f"o.{_identificador(c)}" for c in COLUNAS_COMUNS),
            ]
        )
        onde = " AND ".join(sql for sql, _ in condicoes)
        consulta = (
            f"SELECT {colunas} FROM opcoes o LEFT JOIN opcoes_gregas g ON g.data = o.data AND g.ticker = o.ticker "
            f"WHERE {onde} ORDER BY o.data, o.ticker"
        )
        return self.sql(consulta, [v for _, v in condicoes]).cast(OPCOES_COM_GREGAS)

    def proventos(self, tickers: Sequence[str] | None = None) -> pl.DataFrame:
        """Proventos e eventos societários liberados até D (aprovados antes de D), na ordem da chave."""
        condicoes: list[tuple[str, Any]] = []
        if tickers is not None:
            condicoes.append(("list_contains(?::VARCHAR[], ticker)", list(tickers)))
        return self._linhas("proventos", condicoes)

    def demonstracoes(self, cnpj: str) -> pl.DataFrame:
        """Demonstrações da companhia (`cnpj` com ou sem pontuação) na versão vigente em D de cada documento:
        a maior versão já liberada (a original antes da reapresentação, RF-12). As versões anteriores ficam na
        relação `demonstracoes_versoes` de `sql()`."""
        return self._linhas("demonstracoes", [("cnpj = ?", cnpj_sem_pontuacao(cnpj))])

    def indicadores(self, tickers: Sequence[str] | None = None) -> pl.DataFrame:
        """Indicadores fundamentalistas de cada ação/unit do FCA vigente com preço até D (RF-13), no schema
        `tabelas.schemas.INDICADORES`, ordenados por ticker: preço de D com os 4 trimestres e o balanço mais
        recentes liberados (`mercado/derivados/indicadores.sql`, regras em `mercado.regras.fundamentos`)."""
        parametros = {
            "d": self.d,
            "tickers": None if tickers is None else list(tickers),
            "tpmerc_lote": TPMERC_LOTE,
            "tipos_em_dinheiro": list(TIPOS_EM_DINHEIRO),
            **parametros_indicadores(),
        }
        return self.sql(sql_indicadores(), parametros).cast(INDICADORES)

    def eventos(self, desde: date) -> pl.DataFrame:
        """Eventos da CVM (IPE) entregues de `desde` em diante e já liberados em D (o pregão seguinte à entrega),
        na ordem da entrega no ENET."""
        return self._linhas("eventos", [("data_entrega >= ?", desde)])

    def macro(self, series: Sequence[str]) -> pl.DataFrame:
        """Valores das `series` de `macro` (`cdi`, `ipca`, `pib_var_trimestral`...) já divulgados em D,
        ordenados por (serie, data_ref). Nome fora de `SERIES_MACRO` é `ValueError` (vazio quer dizer só
        "nada divulgado até D"). Expectativas Focus, curva do Tesouro e ETTJ da ANBIMA ficam nas relações
        `focus`, `curva`, `ettj` e `ettj_svensson` de `sql()`."""
        desconhecidas = sorted(set(series) - set(SERIES_MACRO))
        if desconhecidas:
            raise ValueError(f"séries desconhecidas {desconhecidas}; as de `macro` são {list(SERIES_MACRO)}")
        return self._linhas("macro", [("list_contains(?::VARCHAR[], serie)", list(series))])

    def universo(self) -> pl.DataFrame:
        """O Universo vigente em D (RF-22/23): as linhas do mês mais recente já liberado (o do 1º pregão do mês de D, a
        partir dele), ordenadas por ticker; vazio antes do primeiro Universo. Não confere se é o mês de D (antes do 1º
        pregão do mês, ou num mês sem Universo gravado, vem o anterior): quem sabe que D é pregão confere (as gregas
        avisam). Os meses anteriores ficam na relação `universo` de `sql()`."""
        tabela = self._registro["universo"]
        consulta = "SELECT * FROM universo WHERE mes = (SELECT max(mes) FROM universo) ORDER BY ticker"
        return self.sql(consulta).cast(tabela.schema)

    # --- interno ----------------------------------------------------------------------------------

    def _precos_ajustados(self, tickers: Sequence[str] | None, desde: date | None) -> pl.DataFrame:
        parametros = {
            "d": self.d,
            "tpmerc_lote": TPMERC_LOTE,
            "tickers": None if tickers is None else list(tickers),
            "desde": desde,
            "tipos_em_dinheiro": list(TIPOS_EM_DINHEIRO),
            "tipos_de_razao": list(TIPOS_DE_RAZAO),
        }
        return self.sql(sql_precos_ajustados(), parametros).cast(self._registro["precos"].schema)

    def _linhas(self, nome: str, condicoes: list[tuple[str, Any]]) -> pl.DataFrame:
        """Linhas de `nome` que satisfazem todas as `condicoes` (SQL com `?`, valor), no schema canônico."""
        tabela = self._registro[nome]
        onde = " AND ".join(sql for sql, _ in condicoes) or "true"
        ordem = ", ".join(_identificador(c) for c in tabela.chave)
        df = self.sql(f"SELECT * FROM {_identificador(nome)} WHERE {onde} ORDER BY {ordem}", [v for _, v in condicoes])
        return df.cast(tabela.schema)

    def _expor(self, tabela: Tabela) -> None:
        arquivos = particoes_conferidas(self._cfg.parquet_dir, tabela)
        if arquivos:
            dataset = ds.dataset([str(a) for a in arquivos], format="parquet")
        else:
            dataset = ds.dataset([], format="parquet", schema=_schema_arrow(tabela.schema))
        liberadas = _liberadas_ate(dataset, self.d)
        if tabela.versionamento is None:
            self._con.register(tabela.nome, liberadas)
            return
        versoes = tabela.nome + SUFIXO_VERSOES
        self._con.register(versoes, liberadas)
        coluna = _identificador(tabela.versionamento.coluna)
        documento = ", ".join(_identificador(c) for c in tabela.versionamento.documento)
        self._con.execute(
            f"CREATE VIEW {_identificador(tabela.nome)} AS SELECT * FROM {_identificador(versoes)} "
            f"QUALIFY {coluna} = max({coluna}) OVER (PARTITION BY {documento})"
        )


def _estado_e_motivo(cfg: Config) -> tuple[Estado | None, str | None]:
    """O estado da base e, se ela não estiver apta, o motivo (estado ausente, inválido ou apta=false)."""
    try:
        estado = ler_estado(cfg)
    except EstadoInvalido as erro:
        return None, f"base não apta: {erro}"
    if estado is None:
        return None, (
            f"base não apta: {cfg.estado_path} não existe (a base ainda não passou pelo relatório de qualidade)"
        )
    if not estado.apta:
        return estado, f"base não apta desde a carga {estado.carga_id}: veja o relatório de qualidade dessa carga"
    return estado, None


def particoes_conferidas(raiz: Path, tabela: Tabela) -> list[Path]:
    """Partições gravadas da tabela, cada uma conferida contra o schema canônico (`SchemaInvalido` se divergir).

    Lê só o schema dos Parquets (nunca linhas). Além de `BaseEm`, o relatório de qualidade usa para achar as tabelas
    com schema quebrado antes de abrir a base (o problema fica só na tabela afetada)."""
    arquivos = [caminho_particao(raiz, tabela.nome, ano) for ano in anos_gravados(raiz, tabela.nome)]
    for arquivo in arquivos:
        diferencas = diferencas_de_schema(pl.Schema(pl.read_parquet_schema(arquivo)), tabela.schema)
        if diferencas:
            raise SchemaInvalido(f"{arquivo}: fora do schema canônico de {tabela.nome}: {'; '.join(diferencas)}")
    return arquivos


def _liberadas_ate(dataset: ds.Dataset, d: date) -> ds.Dataset:
    """O filtro anti-lookahead: só as linhas com `liberado_em <= d` (nulo nunca passa)."""
    return dataset.filter(ds.field("liberado_em") <= pa.scalar(d, pa.date32()))


def _schema_arrow(schema: pl.Schema) -> pa.Schema:
    """Schema Arrow equivalente ao gravado pelo polars (para tabelas ainda sem partições)."""
    return pl.DataFrame(schema=schema).to_arrow().schema


def _identificador(nome: str) -> str:
    return '"' + nome.replace('"', '""') + '"'
