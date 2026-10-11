"""`persistencia.diretorios_de_rodadas`: só os diretórios de Rodada (com `config.json`), sem sobras de gravação."""

from __future__ import annotations

from pathlib import Path

from mercado.backtest.persistencia import diretorios_de_rodadas


def test_diretorios_de_rodadas_ignora_ocultos_os_de_fora_e_os_sem_config(tmp_path: Path):
    for nome in ("treino-b", "treino-a", ".gravando-1", ".antigo-treino-a", "sanidade"):
        (tmp_path / nome).mkdir()
        (tmp_path / nome / "config.json").write_text("{", encoding="utf-8")
    (tmp_path / "sem-config").mkdir()
    (tmp_path / "solto.json").write_text("{}", encoding="utf-8")
    assert diretorios_de_rodadas(tmp_path, ignorar=("sanidade",)) == [tmp_path / "treino-a", tmp_path / "treino-b"]
    assert diretorios_de_rodadas(tmp_path / "nao-existe") == []
