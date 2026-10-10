import threading

import httpx
import pytest

from mercado.config import HttpConfig
from mercado.raw.http import ErroHttp, Http, LimitadorPorHost


class RelogioFalso:
    """Relógio monotônico que só anda quando alguém dorme; registra cada pausa."""

    def __init__(self):
        self.agora = 1000.0
        self.pausas: list[float] = []

    def __call__(self) -> float:
        return self.agora

    def dormir(self, segundos: float) -> None:
        self.pausas.append(segundos)
        self.agora += segundos


def _cfg(**kw) -> HttpConfig:
    base = dict(
        timeout_s=5,
        tentativas=4,
        backoff_base_s=1.0,
        backoff_max_s=3.0,
        user_agent="mercado-teste/1.0",
        intervalo_padrao_s=0.0,
    )
    base.update(kw)
    return HttpConfig(**base)


def _http(respostas, relogio=None, **kw):
    """Http com transporte falso que devolve `respostas` em sequência e guarda as requisições."""
    relogio = relogio or RelogioFalso()
    pedidos: list[httpx.Request] = []
    fila = list(respostas)

    def tratar(req: httpx.Request) -> httpx.Response:
        pedidos.append(req)
        item = fila.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    http = Http(_cfg(**kw), transporte=httpx.MockTransport(tratar), dormir=relogio.dormir, relogio=relogio)
    return http, pedidos, relogio


def test_envia_user_agent_identificavel():
    http, pedidos, _ = _http([httpx.Response(200, content=b"ok")])
    assert http.requisitar("GET", "https://a.com/x").content == b"ok"
    assert pedidos[0].headers["user-agent"] == "mercado-teste/1.0"


def test_recupera_de_500_e_de_reset_de_conexao():
    http, pedidos, relogio = _http(
        [
            httpx.Response(500),
            httpx.ConnectError("reset"),
            httpx.Response(503),
            httpx.Response(200, content=b"enfim"),
        ]
    )
    assert http.requisitar("GET", "https://a.com/x").content == b"enfim"
    assert len(pedidos) == 4
    assert len(relogio.pausas) == 3


def test_backoff_exponencial_com_jitter_limitado_ao_maximo():
    http, _, relogio = _http([httpx.Response(500)] * 4, backoff_base_s=1.0, backoff_max_s=3.0)
    with pytest.raises(ErroHttp):
        http.requisitar("GET", "https://a.com/x")
    # 3 pausas entre 4 tentativas; cada uma >= base exponencial (1, 2, 4→teto 3) e <= teto
    assert len(relogio.pausas) == 3
    assert relogio.pausas[0] >= 1.0
    assert relogio.pausas[1] >= 2.0
    assert all(p <= 3.0 for p in relogio.pausas)


def test_esgota_tentativas_e_levanta_erro_com_url_e_motivo():
    http, pedidos, _ = _http([httpx.Response(502)] * 4)
    with pytest.raises(ErroHttp) as exc:
        http.requisitar("GET", "https://a.com/x")
    assert len(pedidos) == 4
    assert exc.value.url == "https://a.com/x"
    assert exc.value.status == 502
    assert "502" in str(exc.value)


def test_erro_4xx_e_permanente_e_nao_repete():
    http, pedidos, relogio = _http([httpx.Response(404)])
    with pytest.raises(ErroHttp) as exc:
        http.requisitar("GET", "https://a.com/nao-existe")
    assert len(pedidos) == 1
    assert relogio.pausas == []
    assert exc.value.status == 404


def test_429_e_transitorio():
    http, pedidos, _ = _http([httpx.Response(429), httpx.Response(200)])
    assert http.requisitar("GET", "https://a.com/x").status_code == 200
    assert len(pedidos) == 2


def test_timeout_e_transitorio():
    http, pedidos, _ = _http([httpx.ReadTimeout("lento"), httpx.Response(200)])
    assert http.requisitar("GET", "https://a.com/x").status_code == 200
    assert len(pedidos) == 2


def test_limita_requisicoes_por_host():
    relogio = RelogioFalso()
    http, _, _ = _http(
        [httpx.Response(200)] * 4,
        relogio=relogio,
        intervalo_padrao_s=0.0,
        intervalo_por_host_s={"lento.gov.br": 2.0},
    )
    http.requisitar("GET", "https://lento.gov.br/1")
    http.requisitar("GET", "https://rapido.com/1")
    http.requisitar("GET", "https://lento.gov.br/2")
    http.requisitar("GET", "https://lento.gov.br/3")
    assert relogio.pausas == [2.0, 2.0]


def test_limitador_desconta_o_tempo_ja_passado():
    relogio = RelogioFalso()
    limitador = LimitadorPorHost(lambda host: 2.0, relogio=relogio, dormir=relogio.dormir)
    limitador.aguardar("a.com")
    relogio.agora += 1.5
    limitador.aguardar("a.com")
    assert relogio.pausas == [pytest.approx(0.5)]


def test_baixar_grava_arquivo_atomico(tmp_path):
    http, _, _ = _http([httpx.Response(200, content=b"conteudo")])
    destino = tmp_path / "sub" / "arq.bin"
    assert http.baixar("https://a.com/arq.bin", destino) == len(b"conteudo")
    assert destino.read_bytes() == b"conteudo"
    assert list(destino.parent.iterdir()) == [destino]


def test_baixar_com_falha_nao_deixa_arquivo(tmp_path):
    http, _, _ = _http([httpx.Response(404)])
    destino = tmp_path / "arq.bin"
    with pytest.raises(ErroHttp):
        http.baixar("https://a.com/arq.bin", destino)
    assert not destino.exists()
    assert list(tmp_path.iterdir()) == []


def test_baixar_sem_corpo_e_falha_definitiva_so_quando_pedido(tmp_path):
    http, pedidos, _ = _http([httpx.Response(200, content=b""), httpx.Response(200, content=b"")], tentativas=3)
    destino = tmp_path / "arq.csv"
    assert http.baixar("https://a.com/arq.csv", destino) == 0 and destino.read_bytes() == b""
    destino.unlink()
    with pytest.raises(ErroHttp, match="sem corpo"):
        http.baixar("https://a.com/arq.csv", destino, aceita_vazio=False)
    assert list(tmp_path.iterdir()) == []
    assert len(pedidos) == 2  # sem corpo não é transitório: não repete na mesma chamada


def test_baixar_repete_do_zero_depois_de_falha_transitoria(tmp_path):
    http, pedidos, _ = _http([httpx.Response(500, content=b"lixo"), httpx.Response(200, content=b"bom")])
    destino = tmp_path / "arq.bin"
    http.baixar("https://a.com/arq.bin", destino)
    assert destino.read_bytes() == b"bom"
    assert len(pedidos) == 2


def test_post_envia_corpo():
    http, pedidos, _ = _http([httpx.Response(200)])
    http.requisitar("POST", "https://a.com/form", data={"Dt_Ref": "09/10/2026"})
    assert pedidos[0].method == "POST"
    assert b"Dt_Ref=09%2F10%2F2026" in pedidos[0].content


@pytest.mark.parametrize(
    "erro",
    [
        httpx.UnsupportedProtocol("Request URL has an unsupported protocol 'ftp://'"),
        httpx.LocalProtocolError("cabeçalho inválido"),
        httpx.ProxyError("proxy recusou"),
    ],
    ids=lambda e: type(e).__name__,
)
def test_erro_de_programacao_ou_configuracao_falha_na_primeira_tentativa(erro):
    http, pedidos, relogio = _http([erro, httpx.Response(200)])
    with pytest.raises(ErroHttp, match=type(erro).__name__) as exc:
        http.requisitar("GET", "https://a.com/x")
    assert len(pedidos) == 1
    assert relogio.pausas == []
    assert "1 tentativa" in exc.value.motivo


def test_quebra_de_protocolo_do_servidor_e_transitoria():
    http, pedidos, _ = _http([httpx.RemoteProtocolError("peer closed"), httpx.Response(200)])
    assert http.requisitar("GET", "https://a.com/x").status_code == 200
    assert len(pedidos) == 2


def test_erro_de_rede_esgotado_informa_quantas_tentativas():
    http, pedidos, _ = _http([httpx.ConnectError("reset")] * 4)
    with pytest.raises(ErroHttp, match="ConnectError.*4 tentativa"):
        http.requisitar("GET", "https://a.com/x")
    assert len(pedidos) == 4


def test_espera_por_um_host_nao_bloqueia_outro_host():
    # thread A reserva lento.gov.br e fica dormindo; enquanto isso rapido.com passa sem esperar
    entrou_no_sono = threading.Event()
    liberar = threading.Event()
    instantes = iter([0.0, 0.0, 0.0])

    def dormir(_segundos: float) -> None:
        entrou_no_sono.set()
        assert liberar.wait(5)

    limitador = LimitadorPorHost(lambda host: 10.0, relogio=lambda: next(instantes), dormir=dormir)
    limitador.aguardar("lento.gov.br")  # primeira: não dorme, reserva a próxima para t=10
    a = threading.Thread(target=limitador.aguardar, args=("lento.gov.br",))
    a.start()
    assert entrou_no_sono.wait(5)
    b = threading.Thread(target=limitador.aguardar, args=("rapido.com",))
    b.start()
    b.join(2)
    assert not b.is_alive(), "rapido.com ficou bloqueado pela espera de lento.gov.br"
    liberar.set()
    a.join(5)
    assert not a.is_alive()


def test_limitador_reserva_horarios_sucessivos_para_chamadas_concorrentes():
    pausas: list[float] = []
    trava = threading.Lock()

    def dormir(segundos: float) -> None:
        with trava:
            pausas.append(segundos)

    limitador = LimitadorPorHost(lambda host: 2.0, relogio=lambda: 100.0, dormir=dormir)
    threads = [threading.Thread(target=limitador.aguardar, args=("a.com",)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert sorted(pausas) == [2.0, 4.0, 6.0]
