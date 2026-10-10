import io
import stat
import struct
import zipfile
import zlib
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from mercado.config import ZipConfig
from mercado.raw.extracao import ZipRecusado, extrair_zip, ler_do_zip, listar_zip, regravar_zip_sem

LIMITES = ZipConfig(
    max_descompactado_bytes=50 * 1024 * 1024,
    max_total_descompactado_bytes=100 * 1024 * 1024,
    max_razao_compressao=200,
    max_niveis_aninhados=2,
)


def _zip_bytes(entradas: dict[str, bytes], metodo=zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", metodo) as z:
        for nome, conteudo in entradas.items():
            z.writestr(nome, conteudo)
    return buf.getvalue()


def _zip(caminho: Path, entradas: dict[str, bytes], metodo=zipfile.ZIP_DEFLATED) -> Path:
    caminho.write_bytes(_zip_bytes(entradas, metodo))
    return caminho


def _relativos(base: Path, arquivos: list[Path]) -> list[str]:
    return sorted(p.relative_to(base).as_posix() for p in arquivos)


def test_extrai_arquivos_e_subpastas(tmp_path):
    arq = _zip(tmp_path / "a.zip", {"x.csv": b"1;2", "sub/y.txt": b"ola"})
    destino = tmp_path / "out"
    arquivos = extrair_zip(arq, destino, LIMITES)
    assert _relativos(destino, arquivos) == ["sub/y.txt", "x.csv"]
    assert (destino / "sub" / "y.txt").read_bytes() == b"ola"


def test_extrai_zip_dentro_de_zip_em_dois_niveis(tmp_path):
    nivel2 = _zip_bytes({"fundo.xml": b"<a/>"})
    nivel1 = _zip_bytes({"meio.zip": nivel2, "meio.txt": b"m"})
    arq = _zip(tmp_path / "topo.zip", {"doc.zip": nivel1})
    destino = tmp_path / "out"
    arquivos = extrair_zip(arq, destino, LIMITES)
    assert _relativos(destino, arquivos) == ["doc/meio.txt", "doc/meio/fundo.xml"]
    assert not (destino / "doc.zip").exists()


def test_recusa_aninhamento_alem_do_limite(tmp_path):
    n3 = _zip_bytes({"f.txt": b"f"})
    n2 = _zip_bytes({"c.zip": n3})
    n1 = _zip_bytes({"b.zip": n2})
    arq = _zip(tmp_path / "a.zip", {"a1.zip": n1})
    destino = tmp_path / "out"
    with pytest.raises(ZipRecusado, match="aninhad"):
        extrair_zip(arq, destino, LIMITES)
    assert not destino.exists()


@pytest.mark.parametrize(
    "nome",
    ["../fora.txt", "a/../../fora.txt", "/etc/passwd", "C:/windows/x.txt", "a\\..\\fora.txt"],
)
def test_recusa_path_traversal_e_caminho_absoluto(tmp_path, nome):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo(nome), b"mal")
    arq = tmp_path / "mal.zip"
    arq.write_bytes(buf.getvalue())
    destino = tmp_path / "out"
    with pytest.raises(ZipRecusado, match="caminho"):
        extrair_zip(arq, destino, LIMITES)
    assert not (tmp_path / "fora.txt").exists()
    assert not destino.exists()


def test_recusa_link_simbolico(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(info, "/etc/passwd")
    arq = tmp_path / "link.zip"
    arq.write_bytes(buf.getvalue())
    with pytest.raises(ZipRecusado, match="link"):
        extrair_zip(arq, tmp_path / "out", LIMITES)


def test_recusa_entrada_duplicada(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z, pytest.warns(UserWarning):
        z.writestr("a.txt", b"1")
        z.writestr("a.txt", b"2")
    arq = tmp_path / "dup.zip"
    arq.write_bytes(buf.getvalue())
    with pytest.raises(ZipRecusado, match="duplicad"):
        extrair_zip(arq, tmp_path / "out", LIMITES)


def test_recusa_zip_bomb_pela_razao_de_compressao(tmp_path):
    arq = _zip(tmp_path / "bomba.zip", {"zeros.bin": b"\0" * (5 * 1024 * 1024)})
    with pytest.raises(ZipRecusado, match="compress"):
        extrair_zip(arq, tmp_path / "out", LIMITES)
    assert not (tmp_path / "out").exists()


def test_arquivo_pequeno_muito_compressivel_e_aceito(tmp_path):
    arq = _zip(tmp_path / "ok.zip", {"zeros.bin": b"\0" * 100_000})
    assert len(extrair_zip(arq, tmp_path / "out", LIMITES)) == 1


def test_recusa_arquivo_acima_do_limite_por_arquivo(tmp_path):
    limites = LIMITES.model_copy(update={"max_descompactado_bytes": 1000})
    arq = _zip(tmp_path / "g.zip", {"grande.bin": bytes(range(256)) * 8}, zipfile.ZIP_STORED)
    with pytest.raises(ZipRecusado, match="limite"):
        extrair_zip(arq, tmp_path / "out", limites)


def test_recusa_soma_acima_do_limite_total_inclusive_aninhado(tmp_path):
    limites = LIMITES.model_copy(update={"max_descompactado_bytes": 1000, "max_total_descompactado_bytes": 1500})
    interno = _zip_bytes({"b.bin": b"b" * 800}, zipfile.ZIP_STORED)
    arq = _zip(tmp_path / "t.zip", {"a.bin": b"a" * 800, "i.zip": interno}, zipfile.ZIP_STORED)
    with pytest.raises(ZipRecusado, match="total"):
        extrair_zip(arq, tmp_path / "out", limites)
    assert not (tmp_path / "out").exists()


def test_arquivo_que_nao_e_zip_e_recusado_com_erro_claro(tmp_path):
    arq = tmp_path / "falso.zip"
    arq.write_bytes(b"<html>erro do servidor</html>")
    with pytest.raises(ZipRecusado, match="não é um ZIP"):
        extrair_zip(arq, tmp_path / "out", LIMITES)


def test_reextrair_substitui_o_destino_anterior(tmp_path):
    destino = tmp_path / "out"
    extrair_zip(_zip(tmp_path / "v1.zip", {"velho.txt": b"1"}), destino, LIMITES)
    extrair_zip(_zip(tmp_path / "v2.zip", {"novo.txt": b"2"}), destino, LIMITES)
    assert sorted(p.name for p in destino.iterdir()) == ["novo.txt"]


def test_falha_na_reextracao_preserva_extracao_anterior(tmp_path):
    destino = tmp_path / "out"
    extrair_zip(_zip(tmp_path / "v1.zip", {"velho.txt": b"1"}), destino, LIMITES)
    with pytest.raises(ZipRecusado):
        extrair_zip(_zip(tmp_path / "mal.zip", {"../x": b"1"}), destino, LIMITES)
    assert (destino / "velho.txt").read_bytes() == b"1"


_FRAGMENTOS = st.sampled_from(["a", "b", ".", "..", "/", "\\", "C:", "\0"])


@given(nome=st.lists(_FRAGMENTOS, min_size=1, max_size=8).map("".join))
@settings(max_examples=150, deadline=None)
def test_propriedade_nada_e_gravado_fora_do_destino(tmp_path_factory, nome):
    base = tmp_path_factory.mktemp("prop")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo(nome), b"x")
    arq = base / "p.zip"
    arq.write_bytes(buf.getvalue())
    destino = base / "dentro" / "out"
    try:
        arquivos = extrair_zip(arq, destino, LIMITES)
    except ZipRecusado:
        arquivos = []
    for p in arquivos:
        assert p.resolve().is_relative_to(destino.resolve())
    gravados = [p for p in base.rglob("*") if p.is_file() and p != arq]
    assert all(p.resolve().is_relative_to(destino.resolve()) for p in gravados)


def test_recusa_pasta_que_colide_com_arquivo(tmp_path):
    arq = _zip(tmp_path / "c.zip", {"a": b"arquivo", "a/b.txt": b"x"})
    with pytest.raises(ZipRecusado, match="colide"):
        extrair_zip(arq, tmp_path / "out", LIMITES)


@pytest.mark.parametrize("ordem", ["zip_interno_antes", "pasta_antes"])
def test_zip_interno_que_colide_com_pasta_do_mesmo_nivel_e_recusado_em_qualquer_ordem(tmp_path, ordem):
    interno = ("x.zip", _zip_bytes({"a.csv": b"a"}))
    pasta = ("x/b.csv", b"b")
    entradas = dict([interno, pasta] if ordem == "zip_interno_antes" else [pasta, interno])
    arq = _zip(tmp_path / "c.zip", entradas)
    with pytest.raises(ZipRecusado, match="ZIP interno 'x.zip' colide com 'x'"):
        extrair_zip(arq, tmp_path / "out", LIMITES)
    assert not (tmp_path / "out").exists()


def _remendar(dados: bytes, desloc_local: int, desloc_central: int, valor: int) -> bytes:
    """Troca um campo de 2 bytes no cabeçalho local e no diretório central da (única) entrada."""
    mutavel = bytearray(dados)
    struct.pack_into("<H", mutavel, mutavel.index(b"PK\x03\x04") + desloc_local, valor)
    struct.pack_into("<H", mutavel, mutavel.index(b"PK\x01\x02") + desloc_central, valor)
    return bytes(mutavel)


def test_metodo_deflate64_e_recusado_com_erro_claro(tmp_path):
    # método 9 (Deflate64), comum em ZIPs grandes gerados no Windows; o zipfile não suporta
    dados = _remendar(_zip_bytes({"e.bin": b"x" * 100}, zipfile.ZIP_STORED), 8, 10, 9)
    (arq := tmp_path / "d64.zip").write_bytes(dados)
    with pytest.raises(ZipRecusado, match="'e.bin' não pôde ser descompactado"):
        extrair_zip(arq, tmp_path / "out", LIMITES)
    assert not (tmp_path / "out").exists()


def test_entrada_criptografada_e_recusada_com_erro_claro(tmp_path):
    dados = _remendar(_zip_bytes({"e.bin": b"x" * 100}), 6, 8, 0x1)  # bit 0 = criptografada
    (arq := tmp_path / "cripto.zip").write_bytes(dados)
    with pytest.raises(ZipRecusado, match="não pôde ser descompactado.*encrypted"):
        extrair_zip(arq, tmp_path / "out", LIMITES)


def test_fluxo_deflate_corrompido_e_recusado_com_erro_claro(tmp_path):
    dados = bytearray(_zip_bytes({"e.bin": b"abc" * 100}))
    inicio = dados.index(b"PK\x03\x04")
    tam_nome, tam_extra = struct.unpack_from("<HH", dados, inicio + 26)
    dados[inicio + 30 + tam_nome + tam_extra] = 0xFF  # bloco deflate com tipo reservado
    (arq := tmp_path / "corrompido.zip").write_bytes(bytes(dados))
    with pytest.raises(ZipRecusado, match="não pôde ser descompactado.*invalid block type"):
        extrair_zip(arq, tmp_path / "out", LIMITES)


@pytest.mark.parametrize(
    "erro",
    [
        zipfile.BadZipFile("Bad CRC-32"),
        NotImplementedError("That compression method is not supported"),
        RuntimeError("File 'e.bin' is encrypted, password required for extraction"),
        zlib.error("Error -3 while decompressing data"),
        EOFError(),
    ],
    ids=lambda e: type(e).__name__,
)
def test_todo_erro_de_descompactacao_vira_zip_recusado(tmp_path, monkeypatch, erro):
    # EOFError (arquivo truncado no meio da entrada) não tem fixture estável: o zipfile do 3.12 acusa
    # antes "overlapped entries"; os demais tipos também têm teste real acima
    arq = _zip(tmp_path / "a.zip", {"e.bin": b"x"})

    def abrir(*_args, **_kwargs):
        raise erro

    monkeypatch.setattr(zipfile.ZipFile, "open", abrir)
    with pytest.raises(ZipRecusado, match="'e.bin' não pôde ser descompactado") as exc:
        extrair_zip(arq, tmp_path / "out", LIMITES)
    assert exc.value.__cause__ is erro
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("interno", ["016616ITR30092011.itr", "016616DFP31122010.DFP"])
def test_formato_antigo_da_cvm_itr_e_dfp_sao_zips_aninhados(tmp_path, interno):
    arq = _zip(tmp_path / "doc.zip", {interno: _zip_bytes({"InfoFinaDFin.xml": b"<a/>"}), "leia.txt": b"ok"})
    destino = tmp_path / "out"
    pasta = interno.rsplit(".", 1)[0]
    assert _relativos(destino, extrair_zip(arq, destino, LIMITES)) == [f"{pasta}/InfoFinaDFin.xml", "leia.txt"]
    assert not (destino / interno).exists()


def test_xlsx_nao_e_expandido_embora_seja_zip(tmp_path):
    planilha = _zip_bytes({"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<w/>"})
    arq = _zip(tmp_path / "a.zip", {"planilha.xlsx": planilha})
    destino = tmp_path / "out"
    assert _relativos(destino, extrair_zip(arq, destino, LIMITES)) == ["planilha.xlsx"]
    assert (destino / "planilha.xlsx").read_bytes() == planilha


def test_extensoes_aninhadas_vem_da_configuracao(tmp_path):
    arq = _zip(tmp_path / "a.zip", {"x.itr": _zip_bytes({"f.txt": b"f"})})
    so_zip = LIMITES.model_copy(update={"extensoes_aninhadas": frozenset({".zip"})})
    destino = tmp_path / "out"
    assert _relativos(destino, extrair_zip(arq, destino, so_zip)) == ["x.itr"]


# --- leitura em memória e regravação sem entradas (Tarefa 6.0) ---------------------------------------------


def test_ler_do_zip_le_uma_entrada_e_entradas_de_zips_internos(tmp_path):
    n2 = _zip_bytes({"fundo.xml": b"<a/>"})
    n1 = _zip_bytes({"meio.itr": n2, "meio.txt": b"m"})
    arq = _zip(tmp_path / "topo.zip", {"doc.zip": n1, "x.csv": b"1"})
    assert ler_do_zip(arq, ("x.csv",), LIMITES) == b"1"
    assert ler_do_zip(arq, ("doc.zip", "meio.itr", "fundo.xml"), LIMITES) == b"<a/>"
    assert sorted(listar_zip(arq, ("doc.zip",), LIMITES)) == ["meio.itr", "meio.txt"]


def test_ler_do_zip_recusa_entrada_ausente_aninhamento_e_bomba(tmp_path):
    arq = _zip(tmp_path / "a.zip", {"x.csv": b"1", "bomba.txt": b"\0" * (5 * 1024 * 1024)})
    with pytest.raises(ZipRecusado, match="sem a entrada"):
        ler_do_zip(arq, ("y.csv",), LIMITES)
    with pytest.raises(ZipRecusado, match="razão de compressão"):
        ler_do_zip(arq, ("bomba.txt",), LIMITES)
    n3 = _zip_bytes({"f.txt": b"f"})
    profundo = _zip(tmp_path / "p.zip", {"a.zip": _zip_bytes({"b.zip": _zip_bytes({"c.zip": n3})})})
    with pytest.raises(ZipRecusado, match="níveis"):
        ler_do_zip(profundo, ("a.zip", "b.zip", "c.zip", "f.txt"), LIMITES)
    nao_zip = tmp_path / "n.zip"
    nao_zip.write_bytes(b"<html>")
    with pytest.raises(ZipRecusado, match="não é um ZIP"):
        listar_zip(nao_zip, (), LIMITES)


def test_regravar_zip_sem_descarta_so_as_entradas_pedidas_e_preserva_o_resto(tmp_path):
    interno = _zip_bytes({"InfoFinaDFin.xml": b"<x/>"})
    arq = _zip(tmp_path / "doc.zip", {"a.xml": b"<a/>", "doc.pdf": b"%PDF...", "x.itr": interno, "pasta/": b""})
    descartados = regravar_zip_sem(arq, lambda nome: nome.endswith(".pdf"), LIMITES)
    assert descartados == ["doc.pdf"]
    with zipfile.ZipFile(arq) as z:
        assert sorted(z.namelist()) == ["a.xml", "x.itr"]
        assert z.read("x.itr") == interno  # ZIP interno copiado byte a byte
        assert all(i.compress_type == zipfile.ZIP_DEFLATED for i in z.infolist())
    assert not list(tmp_path.glob("*.regravando"))


@pytest.mark.parametrize("nome", ["../fora.xml", "/abs.xml", "a\\b.xml"])
def test_regravar_zip_sem_recusa_nome_inseguro_e_nao_muda_o_arquivo(tmp_path, nome):
    arq = _zip(tmp_path / "doc.zip", {nome: b"x", "doc.pdf": b"%PDF"})
    antes = arq.read_bytes()
    with pytest.raises(ZipRecusado):
        regravar_zip_sem(arq, lambda n: n.endswith(".pdf"), LIMITES)
    assert arq.read_bytes() == antes
    assert not list(tmp_path.glob("*.regravando"))


def test_regravar_zip_sem_recusa_o_que_nao_e_zip(tmp_path):
    arq = tmp_path / "doc.zip"
    arq.write_bytes(b"<html>erro</html>")
    with pytest.raises(ZipRecusado, match="não é um ZIP"):
        regravar_zip_sem(arq, lambda n: True, LIMITES)
    assert arq.read_bytes() == b"<html>erro</html>"
