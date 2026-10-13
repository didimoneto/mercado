"""`persistencia.diretorios_de_rodadas`: só os diretórios de Rodada (com `config.json`), sem sobras de gravação; a
troca de diretório e a recuperação de uma troca interrompida (`arquivos`) usam o mesmo diretório afastado."""

from __future__ import annotations

from pathlib import Path

import pytest

from mercado.arquivos import diretorio_afastado, recuperar_troca, trocar_diretorio
from mercado.backtest.persistencia import diretorios_de_rodadas


def test_diretorios_de_rodadas_ignora_ocultos_os_de_fora_e_os_sem_config(tmp_path: Path):
    for nome in ("treino-b", "treino-a", ".gravando-1", ".antigo-treino-a", "sanidade"):
        (tmp_path / nome).mkdir()
        (tmp_path / nome / "config.json").write_text("{", encoding="utf-8")
    (tmp_path / "sem-config").mkdir()
    (tmp_path / "solto.json").write_text("{}", encoding="utf-8")
    assert diretorios_de_rodadas(tmp_path, ignorar=("sanidade",)) == [tmp_path / "treino-a", tmp_path / "treino-b"]
    assert diretorios_de_rodadas(tmp_path / "nao-existe") == []


def test_recuperar_troca_traz_de_volta_o_que_trocar_diretorio_afasta(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    destino = tmp_path / "conta"
    destino.mkdir()
    (destino / "a.txt").write_text("anterior", encoding="utf-8")
    temporario = tmp_path / ".conta.gravando-1"
    temporario.mkdir()
    renomeados: list[tuple[Path, Path]] = []
    renomear = Path.rename

    def espiar(self: Path, alvo: Path) -> Path:
        renomeados.append((self, Path(alvo)))
        return renomear(self, alvo)

    monkeypatch.setattr(Path, "rename", espiar)
    trocar_diretorio(temporario, destino)
    monkeypatch.undo()
    assert renomeados == [(destino, diretorio_afastado(destino)), (temporario, destino)]
    # a interrupção entre os dois `rename`: o destino afastado, ainda sem o temporário no lugar
    destino.rename(diretorio_afastado(destino))
    recuperar_troca(destino)
    assert destino.is_dir() and not diretorio_afastado(destino).exists()
    recuperar_troca(destino)  # nada a recuperar: não muda nada
    assert destino.is_dir()
