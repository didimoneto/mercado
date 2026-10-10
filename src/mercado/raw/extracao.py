"""Extração segura de ZIP (inclusive ZIP dentro de ZIP) para arquivos baixados, que não são confiáveis.

Recusa, com `ZipRecusado`: caminhos absolutos ou com `..`/barra invertida/unidade, links simbólicos,
entradas duplicadas, arquivos acima do limite por arquivo ou do limite total (contados nos bytes
realmente gravados, não no tamanho declarado no cabeçalho), razão de compressão suspeita e
aninhamento além de `max_niveis_aninhados`. Também viram `ZipRecusado` os erros de descompactação
(método não suportado como Deflate64, entrada criptografada, fluxo corrompido, arquivo truncado).
É ZIP interno toda entrada cuja extensão está em `extensoes_aninhadas` (`.zip`, e `.itr`/`.dfp` do
formato antigo da CVM); a detecção é pela extensão porque xlsx/docx também são ZIPs. A extração é
tudo-ou-nada: vai para um diretório temporário irmão e só substitui `destino` no fim; em erro nada
muda em `destino`.
"""

from __future__ import annotations

import io
import os
import shutil
import stat
import zipfile
import zlib
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import IO

from mercado.config import ZipConfig

# Abaixo deste tamanho a razão de compressão não é avaliada: arquivos pequenos e repetitivos são
# legítimos e não oferecem risco de esgotar o disco.
_MIN_BYTES_PARA_RAZAO = 1024 * 1024
_TAMANHO_BLOCO = 1024 * 1024
# Erros que `zipfile` levanta ao descompactar uma entrada: CRC/estrutura (BadZipFile), método não
# suportado (NotImplementedError, ex.: Deflate64), criptografia sem senha (RuntimeError), fluxo
# deflate corrompido (zlib.error) e dados que acabam antes do fim (EOFError).
_ERROS_DE_DESCOMPACTACAO = (zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error, EOFError)


class ZipRecusado(ValueError):
    """O ZIP é inválido ou viola uma regra de segurança; a mensagem diz qual arquivo e por quê."""


def extrair_zip(arquivo: Path, destino: Path, limites: ZipConfig) -> list[Path]:
    """Extrai `arquivo` em `destino` e devolve os arquivos finais (ZIPs internos já expandidos).

    Um ZIP interno `x.zip` (ou `x.itr`/`x.dfp`) vira o diretório `x/` no mesmo nível e não é mantido.
    """
    temporario = destino.with_name(destino.name + ".extraindo")
    shutil.rmtree(temporario, ignore_errors=True)
    temporario.mkdir(parents=True)
    try:
        arquivos = _Extracao(limites).extrair(arquivo, temporario, nivel=0)
        if destino.exists():
            shutil.rmtree(destino)
        os.replace(temporario, destino)
    except BaseException:
        shutil.rmtree(temporario, ignore_errors=True)
        raise
    return [destino / p.relative_to(temporario) for p in arquivos]


def listar_zip(arquivo: Path, caminho: Sequence[str], limites: ZipConfig) -> list[str]:
    """Nomes das entradas (sem pastas) do ZIP em `caminho` dentro de `arquivo` (vazio = o próprio arquivo;
    `("x.itr",)` = o ZIP interno `x.itr`). Nada vai para o disco; ver `ler_do_zip`."""
    with _abrir_aninhado(arquivo, caminho, limites) as zf:
        return [info.filename for info in zf.infolist() if not info.is_dir()]


def ler_do_zip(arquivo: Path, caminho: Sequence[str], limites: ZipConfig) -> bytes:
    """O conteúdo da entrada `caminho[-1]`, que pode estar em ZIPs internos (`("x.itr", "InfoFinaDFin.xml")`).

    Lê só o necessário, em memória, com as regras de `extrair_zip`: nome seguro, limites por arquivo e de
    razão de compressão e o limite de aninhamento. Entrada inexistente ou violação levanta `ZipRecusado`.
    """
    if not caminho:
        raise ValueError("informe a entrada a ler")
    with _abrir_aninhado(arquivo, caminho[:-1], limites) as zf:
        return _Extracao(limites).ler(zf, caminho[-1], _rotulo(arquivo, caminho[:-1]))


def _rotulo(arquivo: Path, caminho: Sequence[str]) -> str:
    return "/".join([arquivo.name, *caminho])


@contextmanager
def _abrir_aninhado(arquivo: Path, caminho: Sequence[str], limites: ZipConfig) -> Iterator[zipfile.ZipFile]:
    if len(caminho) > limites.max_niveis_aninhados:
        raise ZipRecusado(f"{_rotulo(arquivo, caminho)}: excede {limites.max_niveis_aninhados} níveis aninhados")
    if not zipfile.is_zipfile(arquivo):
        raise ZipRecusado(f"{arquivo.name}: não é um ZIP válido")
    try:
        with zipfile.ZipFile(arquivo) as zf:
            atual = zf
            for nivel, interno in enumerate(caminho):
                conteudo = _Extracao(limites).ler(atual, interno, _rotulo(arquivo, caminho[:nivel]))
                atual = zipfile.ZipFile(io.BytesIO(conteudo))
            yield atual
    except zipfile.BadZipFile as erro:
        raise ZipRecusado(f"{_rotulo(arquivo, caminho)}: ZIP corrompido ({erro})") from erro


def regravar_zip_sem(arquivo: Path, descartar: Callable[[str], bool], limites: ZipConfig) -> list[str]:
    """Regrava `arquivo` (um ZIP baixado) sem as entradas do primeiro nível em que `descartar(nome)` é True e
    devolve os nomes descartados (ex.: o PDF dos documentos da CVM, que é o grosso do download e não é lido).

    As entradas mantidas passam pelas mesmas regras de `extrair_zip` (nome seguro, sem link, sem duplicata,
    limites de tamanho e de razão de compressão) e são copiadas sem alteração de conteúdo (ZIPs internos
    continuam ZIPs). Qualquer violação levanta `ZipRecusado` e deixa `arquivo` como estava; a troca é atômica.
    """
    temporario = arquivo.with_name(arquivo.name + ".regravando")
    copia = _Extracao(limites)
    descartados: list[str] = []
    try:
        if not zipfile.is_zipfile(arquivo):
            raise ZipRecusado(f"{arquivo.name}: não é um ZIP válido")
        with zipfile.ZipFile(arquivo) as origem, zipfile.ZipFile(temporario, "w", zipfile.ZIP_DEFLATED) as destino:
            vistos: set[str] = set()
            raiz_ficticia = temporario.parent.resolve() / "_"  # só para validar os nomes; nada é extraído
            for info in origem.infolist():
                _Extracao._validar(info, arquivo.name, raiz_ficticia, vistos)
                if info.is_dir():
                    continue
                if descartar(info.filename):
                    descartados.append(info.filename)
                    continue
                copia.copiar_para_zip(origem, info, arquivo.name, destino)
        os.replace(temporario, arquivo)
    except zipfile.BadZipFile as erro:
        temporario.unlink(missing_ok=True)
        raise ZipRecusado(f"{arquivo.name}: ZIP corrompido ({erro})") from erro
    except BaseException:
        temporario.unlink(missing_ok=True)
        raise
    return descartados


def _criar_pasta(pasta: Path, origem: str, entrada: str) -> None:
    try:
        pasta.mkdir(parents=True, exist_ok=True)
    except (FileExistsError, NotADirectoryError) as erro:
        raise ZipRecusado(f"{origem}: entrada '{entrada}' colide com um arquivo já extraído") from erro


class _Extracao:
    def __init__(self, limites: ZipConfig):
        self._limites = limites
        self._total = 0

    def extrair(self, arquivo: Path, raiz: Path, nivel: int) -> list[Path]:
        if not zipfile.is_zipfile(arquivo):
            raise ZipRecusado(f"{arquivo.name}: não é um ZIP válido")
        try:
            with zipfile.ZipFile(arquivo) as zf:
                return self._extrair_entradas(zf, arquivo.name, raiz, nivel)
        except zipfile.BadZipFile as erro:
            raise ZipRecusado(f"{arquivo.name}: ZIP corrompido ({erro})") from erro

    def _extrair_entradas(self, zf: zipfile.ZipFile, origem: str, raiz: Path, nivel: int) -> list[Path]:
        raiz_resolvida = raiz.resolve()
        vistos: set[str] = set()
        finais: list[Path] = []
        internos: list[Path] = []
        for info in zf.infolist():
            alvo = self._validar(info, origem, raiz_resolvida, vistos)
            if info.is_dir():
                _criar_pasta(alvo, origem, info.filename)
                continue
            if alvo.exists():
                raise ZipRecusado(f"{origem}: entrada '{info.filename}' sobrescreveria um arquivo já extraído")
            _criar_pasta(alvo.parent, origem, info.filename)
            self._copiar(zf, info, origem, alvo)
            if alvo.suffix.lower() in self._limites.extensoes_aninhadas:
                internos.append(alvo)
            else:
                finais.append(alvo)
        # Os ZIPs internos só são expandidos depois que todas as entradas deste nível estão gravadas:
        # assim a colisão de `x.zip` com uma pasta `x/` do mesmo nível é recusada em qualquer ordem.
        for interno in internos:
            finais.extend(self._expandir_interno(interno, origem, nivel))
        return finais

    def _expandir_interno(self, interno: Path, origem: str, nivel: int) -> list[Path]:
        if nivel + 1 > self._limites.max_niveis_aninhados:
            raise ZipRecusado(
                f"{origem}: ZIP aninhado '{interno.name}' excede {self._limites.max_niveis_aninhados} níveis"
            )
        pasta = interno.with_suffix("")
        if pasta.exists():
            raise ZipRecusado(f"{origem}: ZIP interno '{interno.name}' colide com '{pasta.name}'")
        pasta.mkdir()
        arquivos = self.extrair(interno, pasta, nivel + 1)
        interno.unlink()
        return arquivos

    @staticmethod
    def _validar(info: zipfile.ZipInfo, origem: str, raiz: Path, vistos: set[str]) -> Path:
        nome = info.filename
        partes = PurePosixPath(nome).parts
        if (
            not nome
            or "\\" in nome
            or "\0" in nome
            or nome.startswith("/")
            or (len(nome) > 1 and nome[1] == ":")
            or ".." in partes
        ):
            raise ZipRecusado(f"{origem}: caminho inseguro na entrada '{nome}'")
        if stat.S_ISLNK(info.external_attr >> 16):
            raise ZipRecusado(f"{origem}: entrada '{nome}' é um link simbólico")
        alvo = (raiz / nome).resolve()
        if not alvo.is_relative_to(raiz):
            raise ZipRecusado(f"{origem}: caminho inseguro na entrada '{nome}' (sai do destino)")
        chave = alvo.as_posix()
        if chave in vistos:
            raise ZipRecusado(f"{origem}: entrada duplicada '{nome}'")
        vistos.add(chave)
        return alvo

    def _copiar(self, zf: zipfile.ZipFile, info: zipfile.ZipInfo, origem: str, alvo: Path) -> None:
        limite = self._conferir_cabecalho(info, origem)
        try:
            with alvo.open("wb") as saida:
                self._transferir(zf, info, origem, saida, limite)
        except _ERROS_DE_DESCOMPACTACAO as erro:
            raise ZipRecusado(f"{origem}: '{info.filename}' não pôde ser descompactado ({erro})") from erro

    def ler(self, zf: zipfile.ZipFile, nome: str, origem: str) -> bytes:
        """O conteúdo da entrada `nome` de `zf` em memória, com as regras e os limites da extração."""
        try:
            info = zf.getinfo(nome)
        except KeyError as erro:
            raise ZipRecusado(f"{origem}: sem a entrada '{nome}'") from erro
        self._validar(info, origem, Path("/_").resolve(), set())
        limite = self._conferir_cabecalho(info, origem)
        saida = io.BytesIO()
        try:
            self._transferir(zf, info, origem, saida, limite)
        except _ERROS_DE_DESCOMPACTACAO as erro:
            raise ZipRecusado(f"{origem}: '{nome}' não pôde ser descompactado ({erro})") from erro
        return saida.getvalue()

    def copiar_para_zip(
        self, zf: zipfile.ZipFile, info: zipfile.ZipInfo, origem: str, destino: zipfile.ZipFile
    ) -> None:
        """Copia a entrada `info` de `zf` para o ZIP `destino` (mesmo nome), com os limites da extração."""
        limite = self._conferir_cabecalho(info, origem)
        try:
            nova = zipfile.ZipInfo(info.filename, info.date_time)
            nova.compress_type = zipfile.ZIP_DEFLATED
            with destino.open(nova, "w") as saida:
                self._transferir(zf, info, origem, saida, limite)
        except _ERROS_DE_DESCOMPACTACAO as erro:
            raise ZipRecusado(f"{origem}: '{info.filename}' não pôde ser descompactado ({erro})") from erro

    def _conferir_cabecalho(self, info: zipfile.ZipInfo, origem: str) -> int:
        """Recusa pelo cabeçalho (tamanho declarado e razão de compressão); devolve o limite por arquivo."""
        limite = self._limites.max_descompactado_bytes
        if info.file_size > limite:
            raise ZipRecusado(
                f"{origem}: '{info.filename}' declara {info.file_size} bytes, acima do limite de {limite}"
            )
        if info.file_size > _MIN_BYTES_PARA_RAZAO and info.compress_size > 0:
            razao = info.file_size / info.compress_size
            if razao > self._limites.max_razao_compressao:
                raise ZipRecusado(
                    f"{origem}: '{info.filename}' tem razão de compressão {razao:.0f}, "
                    f"acima de {self._limites.max_razao_compressao:.0f} (possível zip bomb)"
                )
        return limite

    def _transferir(
        self, zf: zipfile.ZipFile, info: zipfile.ZipInfo, origem: str, saida: IO[bytes], limite: int
    ) -> None:
        gravados = 0
        with zf.open(info) as entrada:
            while bloco := entrada.read(_TAMANHO_BLOCO):
                gravados += len(bloco)
                self._total += len(bloco)
                if gravados > limite:
                    raise ZipRecusado(f"{origem}: '{info.filename}' passou do limite de {limite} bytes ao extrair")
                if self._total > self._limites.max_total_descompactado_bytes:
                    raise ZipRecusado(
                        f"{origem}: extração passou do limite total de "
                        f"{self._limites.max_total_descompactado_bytes} bytes"
                    )
                saida.write(bloco)
