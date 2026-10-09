"""De ZIPs de fixture servidos por HTTP falso até os Parquets `pregoes`, `precos` e `opcoes`."""

import hashlib
import io
import zipfile
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest

from mercado.config import Config, HttpConfig, carregar_config
from mercado.fontes.cotahist import ArquivoB3, CotahistFonte, ResumoCotahist, carregar_cotahist
from mercado.raw.armazem import Armazem
from mercado.raw.http import Http
from mercado.regras.calendario import carregar_feriados
from mercado.regras.classes import carregar_etfs
from mercado.regras.lote import TIPO_PRECO
from mercado.tabelas.escrita import anos_gravados, caminho_particao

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

    def rodar(self) -> ResumoCotahist:
        self.pedidos.clear()
        http = Http(
            HttpConfig(tentativas=1, backoff_base_s=0, backoff_max_s=0, intervalo_padrao_s=0),
            transporte=httpx.MockTransport(self._servidor),
            dormir=lambda s: None,
        )
        with http, Armazem(self.cfg, http, carga_id="c1", agora=self.relogio) as armazem:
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
    carga.rodar()
    antes = _hashes(carga.cfg.parquet_dir)
    resumo = carga.rodar()
    assert resumo.baixados == []
    assert ANUAL.url not in carga.pedidos and DIARIO.url not in carga.pedidos
    assert _hashes(carga.cfg.parquet_dir) == antes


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
