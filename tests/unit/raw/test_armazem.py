import dataclasses
import hashlib
import io
import os
import zipfile
from datetime import UTC, datetime, timedelta

import duckdb
import httpx
import pytest

from mercado.config import HttpConfig, carregar_config
from mercado.raw import armazem as armazem_mod
from mercado.raw.armazem import Armazem, LinhaManifesto, por_fonte
from mercado.raw.http import Http


class Relogio:
    """Relógio de parede injetável: cada leitura avança 1 segundo (baixado_em nunca colide)."""

    def __init__(self, inicio: datetime):
        self.atual = inicio

    def __call__(self) -> datetime:
        self.atual += timedelta(seconds=1)
        return self.atual


class Servidor:
    """Transporte falso: rota -> lista de respostas (a última se repete); conta requisições por URL."""

    def __init__(self, rotas: dict[str, list]):
        self.rotas = rotas
        self.pedidos: list[str] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        self.pedidos.append(url)
        fila = self.rotas.get(url, [httpx.Response(404)])
        item = fila.pop(0) if len(fila) > 1 else fila[0]
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def montar(tmp_path):
    abertos = []

    def _montar(rotas, *, inicio=datetime(2026, 10, 9, 12, 0, tzinfo=UTC), carga_id="c1", relogio=None):
        cfg = carregar_config(data_dir=tmp_path)
        servidor = Servidor(rotas)
        http = Http(
            HttpConfig(tentativas=3, backoff_base_s=0, backoff_max_s=0, intervalo_padrao_s=0),
            transporte=httpx.MockTransport(servidor),
            dormir=lambda s: None,
        )
        armazem = Armazem(cfg, http, carga_id=carga_id, agora=relogio or Relogio(inicio))
        abertos.append((armazem, http))
        return armazem, servidor, cfg

    yield _montar
    for armazem, http in abertos:
        armazem.fechar()
        http.fechar()


URL = "https://dados.exemplo.gov.br/pasta/arquivo.csv"


def test_grava_bruto_em_raw_fonte_com_sha256_e_manifesto(montar):
    armazem, _, cfg = montar({URL: [httpx.Response(200, content=b"a;b\n1;2\n")]})
    r = armazem.obter("cvm_ipe", URL)
    assert r.ok
    assert r.caminho == cfg.raw_dir / "cvm_ipe" / "arquivo.csv"
    assert r.caminho.read_bytes() == b"a;b\n1;2\n"
    assert r.sha256 == hashlib.sha256(b"a;b\n1;2\n").hexdigest()
    [linha] = armazem.manifesto()
    assert linha.url == URL
    assert linha.fonte == "cvm_ipe"
    assert linha.caminho == "cvm_ipe/arquivo.csv"
    assert linha.status == "ok"
    assert linha.bytes == 8
    assert linha.sha256 == r.sha256
    assert linha.carga_id == "c1"
    assert linha.baixado_em == datetime(2026, 10, 9, 12, 0, 1)  # UTC, sem fuso


def test_mesma_url_duas_vezes_faz_uma_unica_requisicao(montar):
    armazem, servidor, _ = montar({URL: [httpx.Response(200, content=b"x")]})
    primeiro = armazem.obter("b3", URL)
    segundo = armazem.obter("b3", URL)
    assert servidor.pedidos == [URL]
    assert primeiro.baixado_agora and not segundo.baixado_agora
    assert segundo.caminho == primeiro.caminho and segundo.sha256 == primeiro.sha256
    assert [linha.status for linha in armazem.manifesto()] == ["ok"]


def test_idempotencia_sobrevive_a_nova_carga(montar, tmp_path):
    armazem, _, _ = montar({URL: [httpx.Response(200, content=b"x")]})
    armazem.obter("b3", URL)
    armazem.fechar()
    novo, servidor, _ = montar({URL: [httpx.Response(200, content=b"x")]}, carga_id="c2")
    resultado = novo.obter("b3", URL)
    assert not resultado.baixado_agora
    assert servidor.pedidos == []
    # O resultado guarda a carga que baixou o bruto, não a atual (linhas normalizadas determinísticas).
    assert resultado.carga_id == "c1"
    conferido = novo.ok_conferido("b3", URL)
    assert conferido is not None and conferido.carga_id == "c1"


def test_carga_id_do_resultado_e_a_carga_que_gravou_a_linha(montar):
    armazem, _, _ = montar({URL: [httpx.Response(200, content=b"x")], URL + "?2": [httpx.Response(404)]})
    assert armazem.obter("b3", URL).carga_id == "c1"
    assert armazem.obter("b3", URL + "?2", "outro.csv").carga_id == "c1"  # falha também
    assert [linha.carga_id for linha in armazem.manifesto()] == ["c1", "c1"]


def test_arquivo_corrompido_ou_apagado_e_baixado_de_novo(montar):
    armazem, servidor, _ = montar({URL: [httpx.Response(200, content=b"original")]})
    r = armazem.obter("b3", URL)
    r.caminho.write_bytes(b"adulterado")
    r2 = armazem.obter("b3", URL)
    assert r2.baixado_agora and r2.caminho.read_bytes() == b"original"
    r2.caminho.unlink()
    assert armazem.obter("b3", URL).baixado_agora
    assert len(servidor.pedidos) == 3
    assert [linha.status for linha in armazem.manifesto()] == ["ok", "ok", "ok"]


def test_falha_transitoria_e_recuperada(montar):
    armazem, servidor, _ = montar(
        {URL: [httpx.Response(500), httpx.RemoteProtocolError("reset"), httpx.Response(200, content=b"ok")]}
    )
    r = armazem.obter("b3", URL)
    assert r.ok and r.caminho.read_bytes() == b"ok"
    assert len(servidor.pedidos) == 3
    assert [linha.status for linha in armazem.manifesto()] == ["ok"]


def test_falha_permanente_e_registrada_sem_levantar(montar):
    armazem, _, cfg = montar({URL: [httpx.Response(404)]})
    r = armazem.obter("b3", URL)
    assert not r.ok
    assert r.status == "falha"
    assert "404" in r.erro
    assert not (cfg.raw_dir / "b3" / "arquivo.csv").exists()
    [linha] = armazem.manifesto()
    assert linha.status == "falha" and "404" in linha.erro
    assert linha.sha256 is None and linha.bytes is None


def test_falha_anterior_nao_impede_nova_tentativa(montar):
    armazem, servidor, _ = montar({URL: [httpx.Response(404), httpx.Response(200, content=b"agora")]})
    assert not armazem.obter("b3", URL).ok
    assert armazem.obter("b3", URL).ok
    assert [linha.status for linha in armazem.manifesto()] == ["falha", "ok"]


def test_copia_datada_usa_a_data_local_do_download(montar):
    # 23h30 em São Paulo de 09/10 = 02h30 UTC de 10/10: a cópia é do dia 09/10 local
    inicio = datetime(2026, 10, 10, 2, 30, tzinfo=UTC)
    armazem, _, cfg = montar({URL: [httpx.Response(200, content=b"v1")]}, inicio=inicio)
    r = armazem.obter("cvm_cadastro", URL, datado=True)
    assert r.caminho == cfg.raw_dir / "cvm_cadastro" / "arquivo_2026-10-09.csv"


def test_copia_datada_um_arquivo_por_dia_e_idempotente_no_mesmo_dia(montar):
    relogio = Relogio(datetime(2026, 10, 9, 12, 0, tzinfo=UTC))
    armazem, servidor, cfg = montar(
        {URL: [httpx.Response(200, content=b"v1"), httpx.Response(200, content=b"v2")]}, relogio=relogio
    )
    a = armazem.obter("cvm", URL, datado=True)
    b = armazem.obter("cvm", URL, datado=True)
    assert a.caminho == b.caminho and len(servidor.pedidos) == 1
    relogio.atual += timedelta(days=1)
    c = armazem.obter("cvm", URL, datado=True)
    assert c.caminho.name == "arquivo_2026-10-10.csv"
    assert a.caminho.read_bytes() == b"v1" and c.caminho.read_bytes() == b"v2"
    assert len(armazem.manifesto()) == 2


def test_tem_ok_datado_confere_a_copia_de_hoje(montar):
    relogio = Relogio(datetime(2026, 10, 9, 12, 0, tzinfo=UTC))
    armazem, servidor, _ = montar({URL: [httpx.Response(200, content=b"v1")]}, relogio=relogio)
    assert not armazem.tem_ok("b3", URL, "p.json", datado=True)
    copia = armazem.obter("b3", URL, "p.json", datado=True)
    assert armazem.tem_ok("b3", URL, "p.json", datado=True)
    assert armazem.ok_conferido("b3", URL, "p.json", datado=True) == dataclasses.replace(copia, baixado_agora=False)
    assert not armazem.tem_ok("b3", URL, "p.json")  # sem data: outro caminho
    relogio.atual += timedelta(days=1)
    assert not armazem.tem_ok("b3", URL, "p.json", datado=True)  # amanhã: falta a cópia do dia
    (linha,) = armazem.manifesto("b3")
    assert armazem.conferir(linha) == dataclasses.replace(copia, baixado_agora=False)  # a de ontem, pelo manifesto
    assert servidor.pedidos == [URL]


def test_nome_explicito_com_subpasta(montar):
    armazem, _, cfg = montar({URL: [httpx.Response(200, content=b"x")]})
    r = armazem.obter("cotahist", URL, "2024/COTAHIST_A2024.ZIP")
    assert r.caminho == cfg.raw_dir / "cotahist" / "2024" / "COTAHIST_A2024.ZIP"


@pytest.mark.parametrize("nome", ["../fora.csv", "/abs.csv", "a/../../b.csv", ""])
def test_nome_que_sai_da_pasta_da_fonte_e_recusado(montar, nome):
    armazem, servidor, _ = montar({URL: [httpx.Response(200)]})
    with pytest.raises(ValueError, match="nome"):
        armazem.obter("b3", URL, nome)
    assert servidor.pedidos == []


@pytest.mark.parametrize("fonte", ["", "../b3", "B3", "a/b"])
def test_fonte_invalida_e_recusada(montar, fonte):
    armazem, _, _ = montar({})
    with pytest.raises(ValueError, match="fonte"):
        armazem.obter(fonte, URL)


def test_url_sem_nome_de_arquivo_exige_nome(montar):
    armazem, _, _ = montar({})
    with pytest.raises(ValueError, match="nome"):
        armazem.obter("b3", "https://a.com/")


def test_post_com_corpo_e_suportado(montar):
    url = "https://www.anbima.com.br/ettj"
    armazem, _, _ = montar({url: [httpx.Response(200, content=b"ettj")]})
    r = armazem.obter("anbima_ettj", url, "ettj_2026-10-09.csv", metodo="POST", data={"Dt_Ref": "09/10/2026"})
    assert r.ok and r.caminho.read_bytes() == b"ettj"


def test_extrair_vai_para_pasta_de_extraidos(montar, tmp_path):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("dados.csv", b"1")
    url = "https://a.com/pacote.zip"
    armazem, _, cfg = montar({url: [httpx.Response(200, content=buf.getvalue())]})
    r = armazem.obter("cvm_dfp", url, "2025/pacote.zip")
    arquivos = armazem.extrair(r)
    assert arquivos == [cfg.extraido_dir / "cvm_dfp" / "2025" / "pacote" / "dados.csv"]


def test_descartar_extracao_apaga_so_o_extraido(montar):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("dados.csv", b"1")
    url = "https://a.com/pacote.zip"
    armazem, _, cfg = montar({url: [httpx.Response(200, content=buf.getvalue())]})
    r = armazem.obter("cvm_dfp", url, "2025/pacote.zip")
    [extraido] = armazem.extrair(r)
    armazem.descartar_extracao(r)
    assert not extraido.parent.exists()
    assert r.caminho.is_file()  # o bruto continua no armazém
    armazem.descartar_extracao(r)  # idempotente


def test_extrair_download_com_falha_e_erro(montar):
    armazem, _, _ = montar({URL: [httpx.Response(404)]})
    with pytest.raises(ValueError, match="falha"):
        armazem.extrair(armazem.obter("b3", URL))


def test_relogio_sem_fuso_e_recusado(montar):
    armazem, servidor, _ = montar({URL: [httpx.Response(200)]}, relogio=lambda: datetime(2026, 10, 9, 12, 0))
    with pytest.raises(ValueError, match="fuso"):
        armazem.obter("b3", URL)
    assert servidor.pedidos == []


def test_url_diferente_com_mesmo_nome_e_recusada(montar):
    u2023, u2024 = "https://x.gov.br/2023/serie.csv", "https://x.gov.br/2024/serie.csv"
    armazem, servidor, _ = montar(
        {u2023: [httpx.Response(200, content=b"2023")], u2024: [httpx.Response(200, content=b"2024")]}
    )
    primeiro = armazem.obter("b3", u2023)
    with pytest.raises(ValueError, match=r"b3/serie\.csv já pertence a https://x\.gov\.br/2023/serie\.csv"):
        armazem.obter("b3", u2024)
    assert servidor.pedidos == [u2023]  # recusado antes de qualquer requisição
    assert primeiro.caminho.read_bytes() == b"2023"
    assert [(linha.url, linha.status) for linha in armazem.manifesto()] == [(u2023, "ok")]
    # com `nome` distinto a outra URL é aceita, e a primeira continua idempotente
    assert armazem.obter("b3", u2024, "2024/serie.csv").ok
    assert not armazem.obter("b3", u2023).baixado_agora
    assert servidor.pedidos == [u2023, u2024]


def test_falha_de_outra_url_nao_reserva_o_caminho(montar):
    u1, u2 = "https://x.gov.br/a/serie.csv", "https://x.gov.br/b/serie.csv"
    armazem, _, _ = montar({u1: [httpx.Response(404)], u2: [httpx.Response(200, content=b"b")]})
    assert not armazem.obter("b3", u1).ok
    assert armazem.obter("b3", u2).ok


def test_falha_nao_conta_como_baixado_agora(montar):
    armazem, _, _ = montar({URL: [httpx.Response(404)]})
    assert not armazem.obter("b3", URL).baixado_agora


def test_obter_idempotente_nao_recalcula_sha256_quando_tamanho_e_mtime_conferem(montar, monkeypatch):
    armazem, servidor, _ = montar({URL: [httpx.Response(200, content=b"x" * 1000)]})
    armazem.obter("b3", URL)
    chamadas = []
    original = armazem_mod._sha256
    monkeypatch.setattr(armazem_mod, "_sha256", lambda c: chamadas.append(c) or original(c))
    assert not armazem.obter("b3", URL).baixado_agora
    assert chamadas == [] and servidor.pedidos == [URL]


def _cache_disco(cfg) -> list[tuple]:
    with duckdb.connect(str(cfg.duckdb_path), read_only=True) as db:
        return db.execute("SELECT caminho, mtime_ns FROM cache_disco ORDER BY caminho").fetchall()


def _downloads(cfg) -> list[tuple]:
    with duckdb.connect(str(cfg.duckdb_path), read_only=True) as db:
        return db.execute("SELECT * FROM downloads ORDER BY baixado_em").fetchall()


def test_mtime_diferente_com_mesmo_conteudo_confere_pelo_sha256_e_renova_so_o_cache(montar, monkeypatch):
    armazem, servidor, cfg = montar({URL: [httpx.Response(200, content=b"conteudo")]})
    r = armazem.obter("b3", URL)
    manifesto_antes = armazem.manifesto()
    os.utime(r.caminho, ns=(1_000_000_000, 1_000_000_000))  # ex.: data/ copiado para outro disco
    chamadas = []
    original = armazem_mod._sha256
    monkeypatch.setattr(armazem_mod, "_sha256", lambda c: chamadas.append(c) or original(c))
    assert not armazem.obter("b3", URL).baixado_agora
    assert len(chamadas) == 1
    assert armazem.manifesto() == manifesto_antes  # o manifesto de auditoria não é alterado
    armazem.fechar()
    assert _cache_disco(cfg) == [("b3/arquivo.csv", 1_000_000_000)]
    armazem, _, _ = montar({URL: [httpx.Response(200, content=b"conteudo")]})
    assert not armazem.obter("b3", URL).baixado_agora
    assert len(chamadas) == 1  # voltou ao caminho rápido
    assert servidor.pedidos == [URL]


def test_conteudo_alterado_com_mesmo_tamanho_e_mtime_novo_e_baixado_de_novo(montar):
    armazem, servidor, _ = montar({URL: [httpx.Response(200, content=b"original")]})
    r = armazem.obter("b3", URL)
    r.caminho.write_bytes(b"ORIGINAL")
    os.utime(r.caminho, ns=(1, 1))
    r2 = armazem.obter("b3", URL)
    assert r2.baixado_agora and r2.caminho.read_bytes() == b"original"
    assert len(servidor.pedidos) == 2


def test_conferir_integridade_acha_o_que_a_conferencia_rapida_nao_ve(montar):
    outra = "https://dados.exemplo.gov.br/pasta/outro.csv"
    armazem, _, cfg = montar(
        {URL: [httpx.Response(200, content=b"original")], outra: [httpx.Response(200, content=b"intacto")]}
    )
    r = armazem.obter("b3", URL)
    armazem.obter("cvm", outra)
    info = r.caminho.stat()
    r.caminho.write_bytes(b"ORIGINAL")  # mesmo tamanho, mtime restaurado: só o sha256 acusa
    os.utime(r.caminho, ns=(info.st_atime_ns, info.st_mtime_ns))
    assert not armazem.obter("b3", URL).baixado_agora
    assert [linha.caminho for linha in armazem.conferir_integridade()] == ["b3/arquivo.csv"]
    assert armazem.conferir_integridade("cvm") == []
    (cfg.raw_dir / "cvm" / "outro.csv").unlink()
    assert [linha.caminho for linha in armazem.conferir_integridade("cvm")] == ["cvm/outro.csv"]


def test_tem_ok_recebe_os_argumentos_de_obter_e_confere_o_disco(montar):
    falha = "https://a.com/f.csv"
    armazem, _, cfg = montar({URL: [httpx.Response(200, content=b"x")], falha: [httpx.Response(404)]})
    armazem.obter("b3", URL)
    armazem.obter("b3", URL, "2024/serie.csv")
    armazem.obter("b3", falha)
    assert armazem.tem_ok("b3", URL)
    assert armazem.tem_ok("b3", URL, "2024/serie.csv")
    assert not armazem.tem_ok("b3", URL, "outro.csv")
    assert not armazem.tem_ok("cvm", URL)
    assert not armazem.tem_ok("b3", falha)
    (cfg.raw_dir / "b3" / "arquivo.csv").unlink()
    assert not armazem.tem_ok("b3", URL)  # apagado no disco: volta a ser pendente
    assert armazem.tem_ok("b3", URL, "2024/serie.csv")


def test_ok_conferido_devolve_o_mesmo_resultado_de_obter_sem_baixar(montar):
    armazem, servidor, cfg = montar({URL: [httpx.Response(200, content=b"x")]})
    assert armazem.ok_conferido("b3", URL) is None
    baixado = armazem.obter("b3", URL)
    conferido = armazem.ok_conferido("b3", URL)
    assert conferido == dataclasses.replace(baixado, baixado_agora=False)
    assert conferido == armazem.obter("b3", URL)
    (cfg.raw_dir / "b3" / "arquivo.csv").unlink()
    assert armazem.ok_conferido("b3", URL) is None
    assert servidor.pedidos == [URL]


def test_conferir_usa_a_ultima_linha_ok_do_caminho_e_o_disco(montar):
    armazem, servidor, cfg = montar({URL: [httpx.Response(200, content=b"v1"), httpx.Response(200, content=b"v22")]})
    primeiro = armazem.obter("b3", URL)
    (cfg.raw_dir / "b3" / "arquivo.csv").unlink()
    segundo = armazem.obter("b3", URL)  # apagado: baixado de novo, outra linha ok no mesmo caminho
    antiga, nova = armazem.manifesto("b3")
    assert antiga.sha256 == primeiro.sha256 != nova.sha256
    assert armazem.conferir(antiga) == armazem.conferir(nova) == dataclasses.replace(segundo, baixado_agora=False)
    (cfg.raw_dir / "b3" / "arquivo.csv").write_bytes(b"v3!")  # mesmo tamanho, outro conteúdo
    assert armazem.conferir(nova) is None
    (cfg.raw_dir / "b3" / "arquivo.csv").unlink()
    assert armazem.conferir(nova) is None
    assert servidor.pedidos == [URL, URL]


def test_tem_ok_recusa_bruto_alterado_e_renova_o_cache_quando_so_o_mtime_mudou(montar, monkeypatch):
    armazem, servidor, cfg = montar({URL: [httpx.Response(200, content=b"original")]})
    r = armazem.obter("b3", URL)
    os.utime(r.caminho, ns=(1_000_000_000, 1_000_000_000))
    chamadas = []
    original = armazem_mod._sha256
    monkeypatch.setattr(armazem_mod, "_sha256", lambda c: chamadas.append(c) or original(c))
    assert armazem.tem_ok("b3", URL)
    assert armazem.tem_ok("b3", URL)
    assert len(chamadas) == 1  # a 2ª conferência já foi pelo cache renovado
    assert not armazem.obter("b3", URL).baixado_agora and len(chamadas) == 1
    r.caminho.write_bytes(b"ORIGINAL")
    os.utime(r.caminho, ns=(2, 2))
    assert not armazem.tem_ok("b3", URL)  # mesmo tamanho, conteúdo diferente: pendente
    assert servidor.pedidos == [URL]


def test_conferencia_por_cache_nao_regrava_o_cache(montar, monkeypatch):
    armazem, _, _ = montar({URL: [httpx.Response(200, content=b"x")]})
    armazem.obter("b3", URL)
    gravacoes = []
    monkeypatch.setattr(armazem, "_guardar_no_cache", lambda *a: gravacoes.append(a))
    assert not armazem.obter("b3", URL).baixado_agora
    assert armazem.tem_ok("b3", URL)
    assert gravacoes == []


@pytest.mark.parametrize(
    ("fonte", "url", "nome"),
    [("B3", URL, None), ("b3", "https://a.com/", None), ("b3", URL, "../fora.csv")],
)
def test_tem_ok_recusa_os_mesmos_argumentos_invalidos_que_obter(montar, fonte, url, nome):
    armazem, _, _ = montar({})
    with pytest.raises(ValueError):
        armazem.tem_ok(fonte, url, nome)


def test_manifesto_devolve_linhas_tipadas_e_imutaveis(montar):
    armazem, _, _ = montar({URL: [httpx.Response(200, content=b"x")]})
    armazem.obter("b3", URL)
    [linha] = armazem.manifesto("b3")
    assert isinstance(linha, LinhaManifesto) and linha.ok
    with pytest.raises(dataclasses.FrozenInstanceError):
        linha.status = "falha"  # type: ignore[misc]
    assert armazem.manifesto("outra") == []


def test_manifesto_so_recebe_insercoes(montar):
    armazem, _, cfg = montar({URL: [httpx.Response(200, content=b"conteudo")]})
    r = armazem.obter("b3", URL)
    armazem.fechar()
    linhas = _downloads(cfg)
    armazem, _, _ = montar({URL: [httpx.Response(200, content=b"conteudo")]})
    os.utime(r.caminho, ns=(5, 5))
    assert not armazem.obter("b3", URL).baixado_agora  # conferência pelo sha256
    r.caminho.unlink()
    assert armazem.obter("b3", URL).baixado_agora
    armazem.fechar()
    novas = _downloads(cfg)
    assert novas[: len(linhas)] == linhas and len(novas) == len(linhas) + 1


def test_ok_conferido_datado_recusa_relogio_sem_fuso(montar):
    armazem, _, _ = montar({}, relogio=lambda: datetime(2026, 10, 9, 12, 0))
    with pytest.raises(ValueError, match="fuso"):
        armazem.ok_conferido("b3", URL, "p.json", datado=True)


# --- preparar o bruto antes de registrar (Tarefa 6.0: documentos da CVM sem o PDF) -------------------------


def _zip_com(entradas: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, conteudo in entradas.items():
            z.writestr(nome, conteudo)
    return buf.getvalue()


def _sem_pdf(armazem: Armazem):
    return lambda caminho: armazem.regravar_zip_sem(caminho, lambda nome: nome.endswith(".pdf"))


def test_preparar_regrava_antes_de_registrar_e_o_manifesto_guarda_o_arquivo_preparado(montar):
    corpo = _zip_com({"doc.xml": b"<a/>", "doc.pdf": b"%PDF" + b"x" * 10_000})
    url = "https://enet.exemplo/doc?id=1"
    armazem, servidor, cfg = montar({url: [httpx.Response(200, content=corpo)]})
    preparar = _sem_pdf(armazem)
    r = armazem.obter("cvm_versoes", url, "DFP/2025/1.zip", preparar=preparar)
    assert r.ok and r.baixado_agora
    assert armazem.listar_zip(r) == ["doc.xml"]
    assert r.bytes == r.caminho.stat().st_size < len(corpo)
    assert r.sha256 == hashlib.sha256(r.caminho.read_bytes()).hexdigest()
    linha = armazem.manifesto("cvm_versoes")[-1]
    assert (linha.sha256, linha.bytes) == (r.sha256, r.bytes)
    # idempotente: o arquivo preparado confere com o manifesto, nada é baixado de novo
    de_novo = armazem.obter("cvm_versoes", url, "DFP/2025/1.zip", preparar=preparar)
    assert de_novo.ok and not de_novo.baixado_agora and len(servidor.pedidos) == 1
    assert armazem.tem_ok("cvm_versoes", url, "DFP/2025/1.zip")


def test_preparar_que_recusa_o_conteudo_vira_falha_sem_arquivo(montar):
    url = "https://enet.exemplo/doc?id=2"
    armazem, _, cfg = montar({url: [httpx.Response(200, content=b"<html>erro do servidor</html>")]})
    r = armazem.obter("cvm_versoes", url, "DFP/2025/2.zip", preparar=_sem_pdf(armazem))
    assert not r.ok and "recusado ao preparar" in (r.erro or "")
    assert not r.caminho.exists()
    assert armazem.manifesto("cvm_versoes")[-1].status == "falha"
    assert not armazem.tem_ok("cvm_versoes", url, "DFP/2025/2.zip")


def test_ler_do_zip_le_entrada_e_entrada_de_zip_interno_sem_extrair(montar, tmp_path):
    interno = _zip_com({"InfoFinaDFin.xml": b"<x>1</x>"})
    corpo = _zip_com({"015253201109300301.itr": interno, "Formulario.xml": b"<f/>"})
    url = "https://enet.exemplo/doc?id=3"
    armazem, _, cfg = montar({url: [httpx.Response(200, content=corpo)]})
    r = armazem.obter("cvm_versoes", url, "ITR/2011/3.zip")
    assert sorted(armazem.listar_zip(r)) == ["015253201109300301.itr", "Formulario.xml"]
    assert armazem.listar_zip(r, "015253201109300301.itr") == ["InfoFinaDFin.xml"]
    assert armazem.ler_do_zip(r, "015253201109300301.itr", "InfoFinaDFin.xml") == b"<x>1</x>"
    assert armazem.ler_do_zip(r, "Formulario.xml") == b"<f/>"
    assert not cfg.extraido_dir.exists()


def test_ler_do_zip_de_download_com_falha_e_erro(montar):
    armazem, _, _ = montar({})
    r = armazem.obter("cvm_versoes", "https://enet.exemplo/x?id=9", "x.zip")
    with pytest.raises(ValueError, match="falha"):
        armazem.ler_do_zip(r, "a.xml")


def test_ler_manifesto_so_leitura_igual_ao_do_armazem_e_falhas_pendentes(montar, tmp_path):
    outra = "https://dados.exemplo.gov.br/pasta/outro.csv"
    armazem, _, cfg = montar(
        {URL: [httpx.Response(404), httpx.Response(200, content=b"agora")], outra: [httpx.Response(500)]}
    )
    with pytest.raises(armazem_mod.ManifestoIndisponivel):  # o armazém aberto segura o banco (use .manifesto())
        armazem_mod.ler_manifesto(cfg)
    armazem.obter("b3", URL)
    armazem.obter("b3", URL)
    armazem.obter("b3", outra)
    linhas = armazem.manifesto()
    armazem.fechar()
    assert armazem_mod.ler_manifesto(cfg) == linhas
    [vigente] = armazem_mod.brutos_vigentes(linhas)
    assert (vigente.caminho, vigente.status) == ("b3/arquivo.csv", "ok")
    [pendente] = armazem_mod.falhas_pendentes(linhas)  # a falha de URL foi resolvida pelo ok seguinte
    assert pendente.url == outra and not pendente.ok


def test_ler_manifesto_sem_banco_e_vazio_e_travado_e_indisponivel(tmp_path):
    cfg = carregar_config(data_dir=tmp_path)
    assert armazem_mod.ler_manifesto(cfg) == []
    cfg.duckdb_path.write_bytes(b"nao e duckdb")
    with pytest.raises(armazem_mod.ManifestoIndisponivel, match="manifesto indisponível"):
        armazem_mod.ler_manifesto(cfg)


def test_brutos_vigentes_e_o_ultimo_ok_de_cada_caminho():
    def linha(quando, status, sha=None):
        return LinhaManifesto(URL, datetime(2026, 1, 1, quando), "b3", "b3/a.csv", sha, status, 1, None, "c")

    linhas = [linha(1, "ok", "s1"), linha(2, "ok", "s2"), linha(3, "falha")]
    assert [b.sha256 for b in armazem_mod.brutos_vigentes(linhas)] == ["s2"]
    assert [f.baixado_em.hour for f in armazem_mod.falhas_pendentes(linhas)] == [3]


def test_por_fonte_agrupa_em_ordem_de_fonte_mantendo_a_ordem_de_entrada() -> None:
    def linha(fonte: str, caminho: str) -> LinhaManifesto:
        return LinhaManifesto(f"https://x/{caminho}", datetime(2026, 1, 1), fonte, caminho, "s", "ok", 1, None, "c")

    linhas = [linha("cvm", "b"), linha("bcb", "z"), linha("cvm", "a")]
    agrupado = por_fonte(linhas)
    assert list(agrupado) == ["bcb", "cvm"]
    assert [x.caminho for x in agrupado["cvm"]] == ["b", "a"]
    assert por_fonte([]) == {}


def test_ultimos_ok_traz_a_ultima_linha_ok_de_cada_caminho_filtrada_por_fonte_e_prefixo(montar):
    a, b, c = (f"https://dados.exemplo.gov.br/{n}.json" for n in ("a", "b", "c"))
    armazem, _, _ = montar(
        {
            a: [httpx.Response(200, content=b"1"), httpx.Response(200, content=b"22")],
            b: [httpx.Response(200, content=b"x")],
            c: [httpx.Response(404)],
        }
    )
    armazem.obter("b3", a, "lista/a.json")
    (armazem._cfg.raw_dir / "b3" / "lista" / "a.json").unlink()  # apagado: o segundo obter baixa de novo
    armazem.obter("b3", a, "lista/a.json")
    armazem.obter("b3", b, "outra/b.json")
    armazem.obter("b3", c, "lista/c.json")  # falha: fica fora
    armazem.obter("cvm_ipe", b, "lista/b.json")
    ultimos = armazem.ultimos_ok("b3")
    assert [(linha.caminho, linha.bytes) for linha in ultimos] == [("b3/lista/a.json", 2), ("b3/outra/b.json", 1)]
    assert [linha.caminho for linha in armazem.ultimos_ok("b3", prefixo="b3/lista/")] == ["b3/lista/a.json"]
    assert len(armazem.ultimos_ok()) == 3


def test_manifesto_tem_indice_por_caminho(montar):
    armazem, _, cfg = montar({})
    armazem.fechar()
    with duckdb.connect(str(cfg.duckdb_path), read_only=True) as con:
        indices = con.execute("SELECT index_name, expressions FROM duckdb_indexes() WHERE table_name = 'downloads'")
        assert indices.fetchall() == [("downloads_caminho", "[caminho]")]
