"""Ponta a ponta do armazém: servidor HTTP local real → Http → Armazem → manifesto → extração segura."""

import io
import threading
import zipfile
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from mercado.config import carregar_config
from mercado.raw.armazem import Armazem
from mercado.raw.extracao import ZipRecusado
from mercado.raw.http import Http


def _zip(entradas: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, conteudo in entradas.items():
            z.writestr(nome, conteudo)
    return buf.getvalue()


# Formato antigo da CVM: o `<CDCVM>ITR<data>.itr` dentro do ZIP baixado é outro ZIP
DOC_ANTIGO = _zip(
    {"016616ITR30092011.itr": _zip({"InfoFinaDFin.xml": b"<ITR><Conta>1</Conta></ITR>"}), "leia.txt": b"ok"}
)
MALICIOSO = _zip({"../../fora.txt": b"pwn"})


@pytest.fixture
def servidor():
    pedidos: Counter[str] = Counter()
    falhas_restantes = {"/doc.zip": 1}  # a primeira requisição de /doc.zip devolve 500

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            pedidos[self.path] += 1
            if falhas_restantes.get(self.path, 0) > 0:
                falhas_restantes[self.path] -= 1
                self.send_response(500)
                self.end_headers()
                return
            corpo = {"/doc.zip": DOC_ANTIGO, "/mal.zip": MALICIOSO}.get(self.path)
            if corpo is None:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", pedidos
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def armazem(tmp_path):
    cfg = carregar_config(data_dir=tmp_path)
    http_cfg = cfg.http.model_copy(update={"backoff_base_s": 0.01, "backoff_max_s": 0.05, "intervalo_padrao_s": 0})
    with Http(http_cfg) as http, Armazem(cfg, http, carga_id="integ") as a:
        yield a, cfg


def test_baixa_zip_aninhado_extrai_e_registra(servidor, armazem):
    base, pedidos = servidor
    a, cfg = armazem
    r = a.obter("cvm_versoes", f"{base}/doc.zip", "123456/doc.zip")
    assert r.ok
    assert pedidos["/doc.zip"] == 2  # 500 recuperado pelo retry

    de_novo = a.obter("cvm_versoes", f"{base}/doc.zip", "123456/doc.zip")
    assert not de_novo.baixado_agora
    assert pedidos["/doc.zip"] == 2  # idempotente: nenhuma requisição nova

    arquivos = a.extrair(r)
    raiz = cfg.extraido_dir / "cvm_versoes" / "123456" / "doc"
    assert sorted(p.relative_to(raiz).as_posix() for p in arquivos) == [
        "016616ITR30092011/InfoFinaDFin.xml",
        "leia.txt",
    ]
    assert (raiz / "016616ITR30092011" / "InfoFinaDFin.xml").read_bytes().startswith(b"<ITR>")

    [linha] = a.manifesto("cvm_versoes")
    assert linha.status == "ok" and linha.sha256 == r.sha256 and linha.carga_id == "integ"


def test_falha_permanente_registrada_e_carga_continua(servidor, armazem):
    base, _ = servidor
    a, _ = armazem
    falha = a.obter("b3", f"{base}/sumiu.zip")
    ok = a.obter("cvm_versoes", f"{base}/doc.zip")
    assert not falha.ok and ok.ok
    assert sorted((linha.fonte, linha.status) for linha in a.manifesto()) == [
        ("b3", "falha"),
        ("cvm_versoes", "ok"),
    ]


def test_zip_malicioso_baixado_e_recusado_na_extracao(servidor, armazem, tmp_path):
    base, _ = servidor
    a, cfg = armazem
    r = a.obter("cvm_versoes", f"{base}/mal.zip")
    assert r.ok
    with pytest.raises(ZipRecusado, match="caminho inseguro"):
        a.extrair(r)
    assert not (cfg.extraido_dir / "fora.txt").exists()
    assert not (cfg.extraido_dir / "cvm_versoes" / "mal").exists()
