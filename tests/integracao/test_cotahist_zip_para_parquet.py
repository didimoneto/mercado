"""De ZIPs de fixture servidos por HTTP falso até os Parquets `pregoes`, `precos` e `opcoes` e `BaseEm(D)`."""

import hashlib
import io
import zipfile
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mercado.config import Config, HttpConfig, carregar_config
from mercado.fontes.cotahist import ArquivoB3, CotahistFonte, ResumoCotahist, carregar_cotahist
from mercado.pit.base_em import BaseEm
from mercado.qualidade.estado import Estado, gravar_estado
from mercado.raw.armazem import Armazem
from mercado.raw.http import Http
from mercado.regras.calendario import carregar_feriados
from mercado.regras.classes import carregar_etfs
from mercado.regras.lote import TIPO_PRECO
from mercado.tabelas.escrita import anos_gravados, caminho_particao
from mercado.tabelas.registro import REGISTRO

FIXTURES = Path(__file__).parents[1] / "fixtures" / "cotahist"
ANUAL = ArquivoB3.anual(2024)
DIARIO = ArquivoB3.diario(date(2026, 10, 8))
ATE = date(2026, 10, 8)


def _zip(nome: str, conteudo: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(nome, conteudo)
    return buffer.getvalue()


class Relogio:
    def __init__(self) -> None:
        self.atual = datetime(2026, 10, 9, 1, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.atual += timedelta(seconds=1)
        return self.atual


class Carga:
    """Uma execução de `carregar_cotahist` com armazém real (DuckDB + disco) e HTTP falso."""

    def __init__(self, cfg: Config, respostas: dict[str, bytes]):
        self.cfg = cfg
        self.respostas = respostas
        self.pedidos: list[str] = []
        self.relogio = Relogio()  # um só relógio entre execuções: baixado_em nunca se repete

    def _servidor(self, req: httpx.Request) -> httpx.Response:
        self.pedidos.append(str(req.url))
        corpo = self.respostas.get(str(req.url))
        return httpx.Response(200, content=corpo) if corpo is not None else httpx.Response(404)

    def rodar(self, carga_id: str = "c1") -> ResumoCotahist:
        self.pedidos.clear()
        http = Http(
            HttpConfig(tentativas=1, backoff_base_s=0, backoff_max_s=0, intervalo_padrao_s=0),
            transporte=httpx.MockTransport(self._servidor),
            dormir=lambda s: None,
        )
        with http, Armazem(self.cfg, http, carga_id=carga_id, agora=self.relogio) as armazem:
            fonte = CotahistFonte(armazem, feriados=carregar_feriados(), etfs=carregar_etfs(), desde=date(2024, 1, 1))
            return carregar_cotahist(fonte, self.cfg.parquet_dir, ATE)


@pytest.fixture
def carga(tmp_path: Path) -> Iterator[Carga]:
    respostas = {
        ANUAL.url: _zip("COTAHIST_A2024.TXT", (FIXTURES / "COTAHIST_A2024.TXT").read_bytes()),
        DIARIO.url: _zip("COTAHIST_D08102026.TXT", (FIXTURES / "COTAHIST_D08102026.TXT").read_bytes()),
    }
    yield Carga(carregar_config(data_dir=tmp_path), respostas)


def _hashes(raiz: Path) -> dict[str, str]:
    return {p.relative_to(raiz).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in raiz.rglob("*.parquet")}


def _ler(raiz: Path, tabela: str, ano: int) -> pl.DataFrame:
    return pl.read_parquet(caminho_particao(raiz, tabela, ano))


def test_zip_de_fixture_ate_os_parquets(carga: Carga) -> None:
    resumo = carga.rodar()
    raiz = carga.cfg.parquet_dir

    assert {r.url for r in resumo.baixados} == {ANUAL.url, DIARIO.url}
    assert ArquivoB3.anual(2025).url in {r.url for r in resumo.falhas}  # 404 vira falha, não exceção
    assert resumo.erros == {}
    assert resumo.anos_gravados == [2024, 2026]
    for tabela in ("pregoes", "precos", "opcoes"):
        assert anos_gravados(raiz, tabela) == [2024, 2026]

    # Contagem de linhas: 100% das linhas da fixture de cada mercado
    linhas_anual = (FIXTURES / "COTAHIST_A2024.TXT").read_text(encoding="ascii").splitlines()[1:-1]
    vista_anual = sum(1 for linha in linhas_anual if linha[24:27] in ("010", "020"))
    opcoes_anual = sum(1 for linha in linhas_anual if linha[10:12] in ("78", "82"))
    assert _ler(raiz, "pregoes", 2024).height == 251
    assert _ler(raiz, "pregoes", 2026)["data"].to_list() == [date(2026, 10, 8)]
    assert _ler(raiz, "precos", 2024).height == vista_anual
    assert _ler(raiz, "opcoes", 2024).height == opcoes_anual
    assert resumo.linhas["pregoes"] == 252

    # Tipos de colunas
    precos = _ler(raiz, "precos", 2024)
    assert precos.schema["data"] == pl.Date
    assert precos.schema["fechamento"] == TIPO_PRECO
    assert precos.schema["vol_financeiro"] == pl.Decimal(18, 2)
    assert precos.schema["negocios"] == pl.Int64
    assert precos.schema["classe"] == pl.String
    opcoes = _ler(raiz, "opcoes", 2026)
    assert opcoes.schema["strike"] == TIPO_PRECO
    assert opcoes.schema["vencimento"] == pl.Date
    assert opcoes["objeto_ticker"].null_count() == 0

    # Deslistado, FATCOT 1000 e extraídos descartados
    assert precos.filter(pl.col("ticker") == "SOMA3").height == 147
    assert not any(carga.cfg.extraido_dir.rglob("*.TXT"))


def test_segunda_carga_nao_baixa_de_novo_e_gera_os_mesmos_parquets(carga: Carga) -> None:
    carga.rodar("c1")
    antes = _hashes(carga.cfg.parquet_dir)
    resumo = carga.rodar("c2")  # outra carga: as linhas continuam com o carga_id de quem baixou o bruto
    assert resumo.baixados == []
    assert ANUAL.url not in carga.pedidos and DIARIO.url not in carga.pedidos
    assert _hashes(carga.cfg.parquet_dir) == antes
    for tabela in ("pregoes", "precos", "opcoes"):
        assert _ler(carga.cfg.parquet_dir, tabela, 2024)["carga_id"].unique().to_list() == ["c1"]


def test_bruto_baixado_por_outra_carga_fica_com_o_carga_id_dela(carga: Carga) -> None:
    del carga.respostas[DIARIO.url]
    carga.rodar("c1")
    carga.respostas[DIARIO.url] = _zip("COTAHIST_D08102026.TXT", (FIXTURES / "COTAHIST_D08102026.TXT").read_bytes())
    carga.rodar("c2")
    raiz = carga.cfg.parquet_dir
    assert _ler(raiz, "precos", 2024)["carga_id"].unique().to_list() == ["c1"]
    assert _ler(raiz, "precos", 2026)["carga_id"].unique().to_list() == ["c2"]
    assert _ler(raiz, "pregoes", 2026)["liberado_em"].to_list() == [date(2026, 10, 8)]


def test_bruto_corrompido_nao_regrava_o_ano_e_e_reportado(carga: Carga) -> None:
    carga.rodar()
    antes = _hashes(carga.cfg.parquet_dir)
    # O diário de 07/10 (404 na 1ª carga) aparece com o trailer errado.
    linhas = (FIXTURES / "COTAHIST_D08102026.TXT").read_text(encoding="ascii").splitlines()
    linhas[-1] = linhas[-1][:31] + f"{999:011d}" + linhas[-1][42:]
    conteudo = ("\r\n".join(linhas) + "\r\n").encode("ascii")
    carga.respostas[ArquivoB3.diario(date(2026, 10, 7)).url] = _zip("COTAHIST_D07102026.TXT", conteudo)

    resumo = carga.rodar()
    assert 2026 in resumo.erros and "trailer" in resumo.erros[2026]
    assert resumo.anos_gravados == [2024]
    assert _hashes(carga.cfg.parquet_dir) == antes


def _txt_sintetico(pregao: date, *, sem: frozenset[str] = frozenset(), duplicar_opcao: bool = False) -> bytes:
    """O diário de fixture (08/10/2026) com outra data em todo registro 01, sem os tickers de `sem` e,
    se pedido, com uma call repetida como put do mesmo código (passa pela deduplicação, que é por
    mercado, mas repete a chave (data, ticker) de `opcoes`)."""
    linhas = (FIXTURES / "COTAHIST_D08102026.TXT").read_text(encoding="ascii").splitlines()
    cabecalho, corpo = linhas[0], linhas[1:-1]
    corpo = [linha[:2] + pregao.strftime("%Y%m%d") + linha[10:] for linha in corpo if linha[12:24].strip() not in sem]
    if duplicar_opcao:
        call = next(linha for linha in corpo if linha[10:12] == "78" and linha[24:27] == "070")
        corpo.append(call[:24] + "080" + call[27:])
    trailer = linhas[-1][:31] + f"{len(corpo):011d}" + linhas[-1][42:]  # convenção do diário: só os 01
    return ("\r\n".join([cabecalho, *corpo, trailer]) + "\r\n").encode("ascii")


def _sem_temporarios(raiz: Path) -> bool:
    return not any(raiz.rglob("*.tmp"))


def test_chave_duplicada_em_opcoes_nao_regrava_nenhuma_tabela_do_ano(carga: Carga) -> None:
    carga.rodar()
    antes = _hashes(carga.cfg.parquet_dir)
    d07 = ArquivoB3.diario(date(2026, 10, 7))
    carga.respostas[d07.url] = _zip("COTAHIST_D07102026.TXT", _txt_sintetico(date(2026, 10, 7), duplicar_opcao=True))

    resumo = carga.rodar()
    assert [r.url for r in resumo.baixados] == [d07.url]
    assert set(resumo.erros) == {2026} and "opcoes" in resumo.erros[2026] and "duplicada" in resumo.erros[2026]
    assert resumo.anos_gravados == [2024]
    # pregoes e precos de 2026 eram válidos, mas também não foram trocados
    assert _hashes(carga.cfg.parquet_dir) == antes
    assert _sem_temporarios(carga.cfg.parquet_dir)


def test_ano_com_erro_nao_interrompe_os_seguintes_e_o_objeto_vem_dos_anos_ja_gravados(carga: Carga) -> None:
    carga.rodar()
    raiz = carga.cfg.parquet_dir
    p2024 = {k: v for k, v in _hashes(raiz).items() if "ano=2024" in k}
    # 2024 sai do armazém (fica só no Parquet): o mapa ISIN -> ticker de 2024 vem do disco.
    del carga.respostas[ANUAL.url]
    (carga.cfg.raw_dir / "cotahist" / ANUAL.nome).unlink()
    a2025 = ArquivoB3.anual(2025)
    carga.respostas[a2025.url] = _zip("COTAHIST_A2025.TXT", _txt_sintetico(date(2025, 10, 8), duplicar_opcao=True))
    d07 = ArquivoB3.diario(date(2026, 10, 7))
    sem_petr4 = _txt_sintetico(date(2026, 10, 7), sem=frozenset({"PETR4"}))
    carga.respostas[d07.url] = _zip("COTAHIST_D07102026.TXT", sem_petr4)

    resumo = carga.rodar()
    assert set(resumo.erros) == {2025}
    assert resumo.anos_gravados == [2026]  # 2025 falhou e a carga seguiu para 2026
    for tabela in ("pregoes", "precos", "opcoes"):
        assert anos_gravados(raiz, tabela) == [2024, 2026]
    assert {k: v for k, v in _hashes(raiz).items() if "ano=2024" in k} == p2024
    assert _ler(raiz, "pregoes", 2026)["data"].to_list() == [date(2026, 10, 7), date(2026, 10, 8)]
    # Em 07/10 o PETR4 não negociou no lote: o objeto das opções vem do último pregão de 2024 (no disco),
    # nunca do 08/10.
    opcoes_07 = _ler(raiz, "opcoes", 2026).filter(
        (pl.col("data") == date(2026, 10, 7)) & (pl.col("objeto_isin") == "BRPETRACNPR6")
    )
    assert opcoes_07.height == 3
    assert set(opcoes_07["objeto_ticker"]) == {"PETR4"}
    assert _sem_temporarios(raiz)


# --- do Parquet canônico até BaseEm(D) ----------------------------------------------------------


def _base_apta(cfg: Config) -> None:
    gravar_estado(
        cfg,
        Estado(apta=True, carga_id="c1", ultima_carga=datetime(2026, 10, 9, 2, tzinfo=UTC), ultimo_pregao=ATE),
    )


def test_base_em_ve_os_precos_e_opcoes_do_cotahist_ate_d(carga: Carga) -> None:
    carga.rodar()
    _base_apta(carga.cfg)
    with BaseEm(date(2024, 7, 30), cfg=carga.cfg) as base:
        soma = base.precos(["SOMA3"])
        assert soma.schema == REGISTRO["precos"].schema
        assert soma["data"].max() == date(2024, 7, 30)  # deslistada em 31/07: ainda não vê o último pregão
        assert soma["liberado_em"].to_list() == soma["data"].to_list()
        assert soma.height == 146
        assert base.precos(["PETR4"], desde=date(2024, 7, 1))["data"].min() == date(2024, 7, 1)
        assert base.sql("SELECT count(*) AS n FROM pregoes")["n"].item() == 146  # SOMA3 negociou em todos
    with BaseEm(date(2026, 10, 7), cfg=carga.cfg) as base:
        assert base.sql("SELECT max(data) AS m FROM precos")["m"].item() == date(2024, 12, 30)
        assert base.opcoes("PETR4", com_gregas=False).filter(pl.col("data").dt.year() == 2026).height == 0
    with BaseEm(date(2026, 10, 8), cfg=carga.cfg) as base:
        opcoes = base.opcoes("PETR4", com_gregas=False)
        assert opcoes.schema == REGISTRO["opcoes"].schema
        assert opcoes.filter(pl.col("data") == date(2026, 10, 8)).height > 0
        assert set(opcoes["objeto_ticker"]) == {"PETR4"}
        assert base.sql("SELECT max(data) AS m FROM pregoes")["m"].item() == date(2026, 10, 8)


def test_opcao_sobre_deslistado_so_ate_d(carga: Carga) -> None:
    carga.rodar()
    _base_apta(carga.cfg)
    with BaseEm(date(2024, 1, 9), cfg=carga.cfg) as base:
        soma = base.opcoes("SOMA3", com_gregas=False)
    assert soma.select("data", "ticker").rows() == [
        (date(2024, 1, 2), "SOMAA730"),
        (date(2024, 1, 9), "SOMAA730"),
    ]


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(d=st.dates(date(2023, 12, 1), date(2027, 1, 31)))
def test_anti_lookahead_na_base_do_cotahist(base_cotahist: Config, d: date) -> None:
    with BaseEm(d, cfg=base_cotahist) as base:
        for nome in REGISTRO:
            if not anos_gravados(base_cotahist.parquet_dir, nome):  # tabela de outra fonte: vazia nesta base
                esperado = 0
            else:
                todas = pl.read_parquet(base_cotahist.parquet_dir / nome / "ano=*" / "dados.parquet")
                esperado = todas.filter(pl.col("liberado_em") <= d).height
            linhas = base.sql(f"SELECT count(*) AS n, max(liberado_em) AS m FROM {nome}").row(0, named=True)
            assert linhas["n"] == esperado
            assert linhas["m"] is None or linhas["m"] <= d


@pytest.fixture(scope="module")
def base_cotahist(tmp_path_factory: pytest.TempPathFactory) -> Config:
    cfg = carregar_config(data_dir=tmp_path_factory.mktemp("base_cotahist"))
    respostas = {
        ANUAL.url: _zip("COTAHIST_A2024.TXT", (FIXTURES / "COTAHIST_A2024.TXT").read_bytes()),
        DIARIO.url: _zip("COTAHIST_D08102026.TXT", (FIXTURES / "COTAHIST_D08102026.TXT").read_bytes()),
    }
    Carga(cfg, respostas).rodar()
    _base_apta(cfg)
    return cfg


def test_schema_fora_do_canonico_vai_para_erros_e_a_carga_segue(carga: Carga, monkeypatch: pytest.MonkeyPatch) -> None:
    original = CotahistFonte.normalizar

    def normalizar_quebrado(self: CotahistFonte, brutos, **kwargs):  # type: ignore[no-untyped-def]
        tabelas = original(self, brutos, **kwargs)
        if any(arquivo.ano == 2026 for arquivo in brutos):
            tabelas["precos"] = tabelas["precos"].drop("fonte")
        return tabelas

    monkeypatch.setattr(CotahistFonte, "normalizar", normalizar_quebrado)
    resumo = carga.rodar()
    assert set(resumo.erros) == {2026} and "precos" in resumo.erros[2026]
    assert resumo.anos_gravados == [2024]
    assert anos_gravados(carga.cfg.parquet_dir, "precos") == [2024]
    assert anos_gravados(carga.cfg.parquet_dir, "pregoes") == [2024]
    assert _sem_temporarios(carga.cfg.parquet_dir)
