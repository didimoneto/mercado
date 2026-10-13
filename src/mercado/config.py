"""Caminhos e parâmetros da camada de dados.

Os parâmetros vêm de `config/dados.yaml` (versionado; outro arquivo via `MERCADO_CONFIG`). O
diretório de dados vem de `MERCADO_DATA` (padrão: `data/` na raiz do projeto). Nenhum diretório é
criado aqui: quem grava cria o que precisa.

`RAIZ_PROJETO` é derivada da posição deste arquivo (`src/mercado/config.py`), então os padrões só
valem com o pacote instalado em modo editável a partir do repositório (`uv sync`, o modo do
projeto). Instalado como wheel, defina `MERCADO_CONFIG` e `MERCADO_DATA`.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

RAIZ_PROJETO = Path(__file__).resolve().parents[2]
ARQUIVO_PADRAO = RAIZ_PROJETO / "config" / "dados.yaml"
VAULT_PADRAO = RAIZ_PROJETO / "knowledge"
"""O Vault de conhecimento versionado do projeto (mesma ressalva do modo editável acima)."""
PROMPTS_VAULT = RAIZ_PROJETO / "prompts" / "vault"
"""Prompts de sistema versionados dos agentes do Vault (curador, verificador, respondedor, juiz)."""
RASCUNHO_V001_PADRAO = RAIZ_PROJETO / "prompts" / "analista" / "v001-rascunho.md"
"""Onde `mercado analista rascunhar-prompt` grava a cópia editável do modelo da v001 (`analista.prompt.MODELO_V001`),
para o usuário aprovar (o aprovado vira o `prompt.md` de uma Versão)."""
SCHEMAS_VAULT = RAIZ_PROJETO / "schemas" / "vault"
"""JSON Schemas das saídas estruturadas dos agentes do Vault (`--json-schema`)."""
RUNS_PADRAO = RAIZ_PROJETO / "runs"
"""Artefatos de execução fora do git: Rodadas do analista (`runs/<id>/`), cópias do Vault, Snapshots e Decisões."""
COPIAS_VAULT_PADRAO = RUNS_PADRAO / "vault"
"""Onde ficam as cópias filtradas do Vault em D (`mercado vault materializar`), uma pasta por hash (fora do git)."""
AVALIACAO_PADRAO = RAIZ_PROJETO / "avaliacao"
"""Banco de perguntas de referência (`perguntas.yaml`), resultados e amostras da avaliação; fora de `knowledge/`
para o respondedor nunca ver as respostas esperadas."""
RUNS_AVALIACAO = RUNS_PADRAO / "avaliacao"
"""Execuções da avaliação (cópia do Vault, logs e uso das chamadas, que contêm o gabarito do juiz; fora do git)."""
SNAPSHOTS_PADRAO = RUNS_PADRAO / "snapshots"
"""Snapshots isolados (`mercado analista snapshot`), uma pasta por Data de decisão (fora do git)."""
DECISOES_PADRAO = RUNS_PADRAO / "decisoes"
"""Decisões isoladas (`mercado analista decidir`): `runs/decisoes/<versão>/<D>-<n>/` (workspace e registro)."""
VERSOES_PADRAO = RAIZ_PROJETO / "versoes"
"""Versões do analista (`versoes/vNNN/`), versionadas no git; congelar = commit + tag `analista-vNNN`."""
VARIAVEL_DADOS = "MERCADO_DATA"
VARIAVEL_CONFIG = "MERCADO_CONFIG"
VARIAVEL_CLAUDE_BIN = "MERCADO_CLAUDE_BIN"
"""Comando do Claude Code usado por `mercado.llm.claude` (padrão: `claude` do PATH); os testes apontam para o falso."""


class _Imutavel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class HttpConfig(_Imutavel):
    timeout_s: float = Field(60.0, gt=0)
    tentativas: int = Field(6, ge=1)
    backoff_base_s: float = Field(1.0, ge=0)
    backoff_max_s: float = Field(60.0, ge=0)
    user_agent: str = Field("mercado/0.1 (uso pessoal e educacional)", min_length=1)
    intervalo_padrao_s: float = Field(1.0, ge=0)
    intervalo_por_host_s: dict[str, float] = Field(default_factory=dict)

    def intervalo_para(self, host: str) -> float:
        """Intervalo mínimo, em segundos, entre duas requisições ao mesmo host."""
        return self.intervalo_por_host_s.get(host, self.intervalo_padrao_s)


class ZipConfig(_Imutavel):
    max_descompactado_bytes: int = Field(2 * 1024**3, gt=0)
    max_total_descompactado_bytes: int = Field(8 * 1024**3, gt=0)
    max_razao_compressao: float = Field(200.0, gt=1)
    max_niveis_aninhados: int = Field(3, ge=0)
    # Entradas expandidas como ZIP interno, pela extensão (minúscula). Não se detecta pelo conteúdo
    # porque xlsx/docx também são ZIPs. `.itr`/`.dfp`: formato antigo da CVM (docs/fontes-de-dados.md).
    extensoes_aninhadas: frozenset[str] = Field(default_factory=lambda: frozenset({".zip", ".itr", ".dfp"}))

    @field_validator("extensoes_aninhadas")
    @classmethod
    def _extensoes_com_ponto_e_minusculas(cls, extensoes: frozenset[str]) -> frozenset[str]:
        invalidas = sorted(e for e in extensoes if not e.startswith(".") or e != e.lower() or len(e) < 2)
        if invalidas:
            raise ValueError(f"extensões precisam começar com '.' e estar em minúsculas: {invalidas}")
        return extensoes


class B3Config(_Imutavel):
    """Serviços JSON da B3 (proventos e índices; docs/fontes-de-dados.md).

    A Tarefa 9.0 (orquestração `mercado dados carregar`) passa `indices` para `B3IndicesFonte` e
    `pagina_proventos` para `B3ProventosFonte` (argumento obrigatório, sem padrão próprio na fonte).
    """

    # Índices do `indexStatisticsProxy` (um ano por chamada). Códigos da B3, em maiúsculas.
    indices: tuple[str, ...] = ("IBOV", "IFIX")
    # pageSize do GetListedCashDividends: 120 funciona; 200 devolve `totalRecords: null` sem resultados.
    pagina_proventos: int = Field(120, ge=1, le=120)

    @field_validator("indices")
    @classmethod
    def _codigos_validos(cls, indices: tuple[str, ...]) -> tuple[str, ...]:
        invalidos = [i for i in indices if not (i.isalnum() and i.isupper() and 3 <= len(i) <= 6)]
        if invalidos or len(set(indices)) != len(indices):
            raise ValueError(f"códigos de índice inválidos ou repetidos: {invalidos or list(indices)}")
        return indices


class UniversoConfig(_Imutavel):
    """Universo mensal (RF-22 a RF-24; `mercado.derivados.universo`), calculado no 1º pregão de cada mês."""

    # Pregões anteriores ao 1º pregão do mês que entram na média do volume financeiro (~3 meses).
    janela_pregoes: int = Field(63, ge=1)
    # Elegibilidade: fração mínima dos pregões da janela com negócio no lote padrão (ou nas opções do objeto).
    presenca_minima: float = Field(0.90, gt=0, le=1)
    # Ações/ETFs de maior volume médio e ativos-objeto de maior volume médio em opções.
    acoes_etfs: int = Field(40, ge=1)
    objetos_opcoes: int = Field(6, ge=1)


class CvmConfig(_Imutavel):
    """Carga da CVM pela orquestração (`mercado.orquestrador`)."""

    # Versões anteriores de DFP/ITR baixadas do ENET por carga (~30 s e ~3,7 MB gravados cada; fila priorizada pelas
    # companhias do Universo). As ~7.550 versões de 2010–2026 somam ~63 h e ~28 GB: o limite deixa cada carga curta e
    # o disco sob controle; cargas seguidas continuam a fila de onde pararam. 0 = não baixa versões.
    versoes_por_carga: int = Field(40, ge=0)


class GregasConfig(_Imutavel):
    """Vol implícita e gregas das opções do Universo (RF-25/26; `mercado.derivados.opcoes_gregas`)."""

    # Liquidez mínima: séries com menos negócios no pregão ficam sem vol implícita (`situacao` = iliquida).
    negocios_minimos: int = Field(10, ge=1)
    # Idade máxima do último CDI divulgado, em pregões até D (o normal é 1: o CDI de D sai depois do fechamento);
    # mais velho que isso (buraco em `macro`), as séries ficam `sem_taxa`.
    cdi_defasagem_maxima: int = Field(5, ge=1)
    # Malha da diferença finita do QuantLib nas americanas com dividendo (passos de tempo e de preço).
    passos_tempo: int = Field(50, ge=10)
    passos_preco: int = Field(100, ge=20)
    # Processos do multiprocessamento por pregão (0 = um por CPU).
    processos: int = Field(0, ge=0)


class ConferenciaConfig(_Imutavel):
    """Conferência do preço ajustado com o Yahoo Finance (grupo opcional `conferencia`; só checagem, nunca dado).

    `tickers` ações ON/PN do lote padrão de maior volume financeiro nos últimos `janela_pregoes` pregões; para cada
    uma, `datas` pregões sorteados (semente fixa: o mesmo sorteio para os mesmos dados) encadeados até o último
    pregão comum, e em cada elo a razão adj(t1)/adj(t2) da base é comparada com a do Yahoo. A base passa se a
    divergência fica até `tolerancia` em pelo menos `fracao_minima` dos pontos (`mercado.qualidade.conferencia_yahoo`).
    """

    tickers: int = Field(20, ge=1)
    datas: int = Field(50, ge=1)
    janela_pregoes: int = Field(63, ge=1)
    tolerancia: float = Field(0.005, gt=0, lt=1)
    fracao_minima: float = Field(0.98, gt=0, le=1)
    semente: int = 20261010


class QualidadeConfig(_Imutavel):
    """Limites dos checks de qualidade da base (`mercado.qualidade.checks`)."""

    # Pregões por ano completo (ano coberto do início ao fim pela base); fora da faixa é crítico.
    pregoes_por_ano_minimo: int = Field(245, ge=1)
    pregoes_por_ano_maximo: int = Field(252, ge=1)
    # Dias de semana seguidos sem pregão a partir dos quais há pregão faltando (Carnaval e Natal param no máximo 2).
    dias_de_semana_sem_pregao: int = Field(3, ge=1)
    # Cota do CODBDI 14 classificada `fundo` com volume financeiro médio diário no ano acima disto (R$), em pelo
    # menos `fundo_pregoes_minimos` pregões do ano: possível ETF fora de `config/regras/etfs_b3.yaml`.
    fundo_volume_medio_alto: float = Field(1_000_000.0, gt=0)
    fundo_pregoes_minimos: int = Field(20, ge=1)
    # Fração mínima de séries calculáveis (calculada + sem_solucao) com vol implícita (meta do PRD: 95%).
    iv_fracao_minima: float = Field(0.95, gt=0, le=1)
    # Exemplos citados por problema no relatório.
    exemplos: int = Field(5, ge=1)
    conferencia: ConferenciaConfig = Field(default_factory=ConferenciaConfig)

    @model_validator(mode="after")
    def _faixa_de_pregoes(self) -> QualidadeConfig:
        if self.pregoes_por_ano_minimo > self.pregoes_por_ano_maximo:
            raise ValueError("pregoes_por_ano_minimo maior que pregoes_por_ano_maximo")
        return self


class Config(_Imutavel):
    data_dir: Path
    http: HttpConfig = Field(default_factory=HttpConfig)
    zip: ZipConfig = Field(default_factory=ZipConfig)
    b3: B3Config = Field(default_factory=B3Config)
    universo: UniversoConfig = Field(default_factory=UniversoConfig)
    gregas: GregasConfig = Field(default_factory=GregasConfig)
    cvm: CvmConfig = Field(default_factory=CvmConfig)
    qualidade: QualidadeConfig = Field(default_factory=QualidadeConfig)

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def extraido_dir(self) -> Path:
        """Conteúdo extraído dos ZIPs do armazém; descartável, pode ser refeito a partir de `raw/`."""
        return self.data_dir / "extraido"

    @property
    def parquet_dir(self) -> Path:
        """Tabelas normalizadas: `data/parquet/<tabela>/ano=AAAA/`."""
        return self.data_dir / "parquet"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def estado_path(self) -> Path:
        """Se a base está apta (`mercado.qualidade.estado`), lido por `BaseEm`."""
        return self.data_dir / "estado.json"

    @property
    def qualidade_dir(self) -> Path:
        """Relatórios de qualidade: `data/qualidade/<carga_id>.md` (+ a lista dos brutos usados)."""
        return self.data_dir / "qualidade"

    @property
    def duckdb_path(self) -> Path:
        return self.data_dir / "mercado.duckdb"


def carregar_config(arquivo: Path | None = None, *, data_dir: Path | None = None) -> Config:
    """Lê `arquivo` e resolve o diretório de dados.

    Prioridade do arquivo: argumento `arquivo` > `MERCADO_CONFIG` > `<raiz>/config/dados.yaml`.
    Prioridade do diretório de dados: argumento `data_dir` > `MERCADO_DATA` > `<raiz>/data`.
    Levanta `ValueError` com o campo inválido no texto quando o YAML não passa na validação.
    """
    if arquivo is None:
        variavel = os.environ.get(VARIAVEL_CONFIG)
        arquivo = Path(variavel) if variavel else ARQUIVO_PADRAO
    bruto = yaml.safe_load(arquivo.read_text(encoding="utf-8")) or {}
    if not isinstance(bruto, dict):
        raise ValueError(f"{arquivo}: esperado um mapeamento YAML no topo")
    if "data_dir" in bruto:
        raise ValueError(
            f"{arquivo}: 'data_dir' não pode vir do YAML; use a variável {VARIAVEL_DADOS} ou o argumento data_dir"
        )
    if data_dir is None:
        data_dir = Path(os.environ.get(VARIAVEL_DADOS) or RAIZ_PROJETO / "data")
    try:
        return Config(data_dir=data_dir, **bruto)
    except ValidationError as erro:
        raise ValueError(f"{arquivo}: configuração inválida\n{erro}") from erro
