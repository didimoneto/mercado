"""Conta do Paper trading persistida (`backtest.avanco`) sobre o brinquedo em disco: cada pregão num processo lógico
novo (estado lido do disco, `BaseEm(t)`, painel de `t`) grava os mesmos artefatos que a Rodada contínua; avançar de
novo o mesmo pregão não muda nenhum byte; as duas fases (fechamento, depois as Ordens) e as recusas."""

from __future__ import annotations

import shutil
from collections import defaultdict
from datetime import date
from pathlib import Path

import pytest
from fixtures import mercado_brinquedo as b
from typer.testing import CliRunner

from mercado.arquivos import diretorio_afastado
from mercado.backtest.avanco import (
    ARQUIVO_ESTADO,
    ARQUIVO_ORDENS,
    ARQUIVOS_CONTA,
    ContaEmUso,
    ContaInexistente,
    ContaJaExiste,
    avancar_conta,
    criar_conta,
    ler_conta,
    ler_conta_e_ordens,
)
from mercado.backtest.config import cfg_backtest_padrao
from mercado.backtest.estado import OrdensDeVariosPregoes, OrdensDivergentes, PregaoForaDeOrdem
from mercado.backtest.ordens import Ordem, escrever_ordens
from mercado.backtest.painel import PregaoAusente
from mercado.backtest.persistencia import hashes_dos_artefatos
from mercado.backtest.rodada import PedidoRodada, RodadaGravada, rodar_e_gravar
from mercado.cli import AVISO_SIMULACAO, app
from mercado.config import Config
from mercado.pit.base_em import BaseNaoApta

CFG = cfg_backtest_padrao()
P = b.PREGOES
COMPARADOS = (
    "ordens.jsonl",
    "execucoes.parquet",
    "posicoes.parquet",
    "eventos.parquet",
    "ir.parquet",
    "patrimonio.parquet",
)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Config:
    return b.gravar_base(tmp_path_factory.mktemp("dados"))


def _ordens() -> list[Ordem]:
    """As Ordens das Rodadas do brinquedo em ordem de decisão (a ordem do `ordens.jsonl` da Conta)."""
    return sorted([*b.ordens_ir(), *b.ordens_opcoes(), *b.ordens_eventos()], key=lambda o: o.data_decisao)


def _por_data(ordens: list[Ordem]) -> dict[date, list[Ordem]]:
    por_data: dict[date, list[Ordem]] = defaultdict(list)
    for o in ordens:
        por_data[o.data_decisao].append(o)
    return por_data


def _avancar(conta: Path, base: Config, ordens: list[Ordem] | None, **kw):  # type: ignore[no-untyped-def]
    return avancar_conta(conta, ordens, cfg_dados=base, calendario=b.CALENDARIO, **kw)


@pytest.fixture(scope="module")
def rodada(base: Config, tmp_path_factory: pytest.TempPathFactory) -> RodadaGravada:
    return rodar_e_gravar(
        _ordens(),
        PedidoRodada("treino"),
        CFG,
        runs=tmp_path_factory.mktemp("runs"),
        cfg_dados=base,
        calendario=b.CALENDARIO,
    )


@pytest.fixture(scope="module")
def conta(base: Config, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A Conta avançada pregão a pregão por todo o brinquedo; metade dos pregões em duas fases (fechamento e depois
    as Ordens), a outra metade de uma vez."""
    diretorio = tmp_path_factory.mktemp("paper") / "conta"
    criar_conta(diretorio, CFG, P[0])
    por_data = _por_data(_ordens())
    for i, t in enumerate(P):
        if i % 2:
            assert _avancar(diretorio, base, None).feito == "fechamento"
            assert _avancar(diretorio, base, por_data.get(t, []), pregao=t).feito == "ordens"
        else:
            assert _avancar(diretorio, base, por_data.get(t, []), pregao=t).feito == "pregao"
    return diretorio


def test_conta_grava_os_mesmos_artefatos_que_a_rodada(conta: Path, rodada: RodadaGravada):
    # Nada pendente no fim da Rodada: o fechamento dela (que o Paper trading não tem) não acrescentou nada.
    assert not [e for e in rodada.resultado.eventos if "a Rodada terminou" in e.detalhe]
    assert {a.name for a in conta.iterdir()} == set(ARQUIVOS_CONTA)
    for arquivo in COMPARADOS:
        assert (conta / arquivo).read_bytes() == (rodada.diretorio / arquivo).read_bytes(), arquivo
    estado = ler_conta(conta)
    assert estado.motor.conta == rodada.resultado.conta
    assert estado.motor.ultimo_fechamento == estado.motor.ultimo_recebimento == P[-1]
    assert estado.motor.cfg == CFG and estado.patrimonio_anterior == rodada.resultado.patrimonio_final
    assert not (conta / "revisor").exists()  # Paper trading fora do alcance do revisor (ADR 0014)


def test_avancar_de_novo_o_mesmo_pregao_nao_muda_nenhum_byte(conta: Path, base: Config):
    antes = hashes_dos_artefatos(conta)
    ultimas = _por_data(_ordens()).get(P[-1], [])
    assert _avancar(conta, base, ultimas, pregao=P[-1]).feito == "nada"
    assert _avancar(conta, base, None, pregao=P[-1]).feito == "nada"  # só o fechamento: já feito
    assert hashes_dos_artefatos(conta) == antes


def test_pregao_que_a_base_ainda_nao_tem_e_recusado(conta: Path, base: Config):
    antes = hashes_dos_artefatos(conta)
    with pytest.raises(PregaoAusente, match="ainda não tem o pregão 2012-04-02"):
        _avancar(conta, base, None)
    with pytest.raises(PregaoAusente, match="ainda não tem o pregão 2012-04-02"):
        _avancar(conta, base, [], pregao=date(2012, 4, 2))
    assert hashes_dos_artefatos(conta) == antes
    assert not list(conta.parent.glob(".conta.gravando-*"))


def test_outras_ordens_no_pregao_ja_feito_sao_recusadas(conta: Path, base: Config):
    with pytest.raises(OrdensDivergentes):
        _avancar(conta, base, [b.ordem("PETR4", P[-1], stop=b._d("19.00"))])
    with pytest.raises(PregaoForaDeOrdem, match="já foi processado"):
        _avancar(conta, base, [], pregao=P[10])


def test_ordens_vazias_sem_pregao_sao_do_ultimo_fechamento(base: Config, tmp_path: Path):
    """Um avanço com `[]` (o `--ordens` de um arquivo vazio) repetido por um timer nunca processa um pregão novo: a
    lista vazia não tem data e é a do último fechamento (recebida se ele espera as Ordens, conferida se completo)."""
    diretorio = tmp_path / "conta"
    criar_conta(diretorio, CFG, P[0])
    assert _avancar(diretorio, base, [], pregao=P[0]).feito == "pregao"
    antes = hashes_dos_artefatos(diretorio)
    for _ in range(2):
        resultado = _avancar(diretorio, base, [])
        assert (resultado.pregao, resultado.feito) == (P[0], "nada")
    assert hashes_dos_artefatos(diretorio) == antes and ler_conta(diretorio).motor.ultimo_fechamento == P[0]
    assert _avancar(diretorio, base, None).feito == "fechamento"  # P[1] até o fechamento
    assert (_avancar(diretorio, base, []).pregao, _avancar(diretorio, base, []).feito) == (P[1], "nada")
    estado = ler_conta(diretorio).motor
    assert estado.ultimo_fechamento == estado.ultimo_recebimento == P[1]
    with pytest.raises(OrdensDivergentes):  # o pregão completo recebeu `[]`: outras Ordens dele são recusadas
        _avancar(diretorio, base, [b.ordem("PETR4", P[1], stop=b._d("19.00"))])


def test_criar_e_avancar_numa_gravacao(base: Config, tmp_path: Path):
    diretorio = tmp_path / "conta"
    resultado = _avancar(diretorio, base, [b.ordem("PETR4", P[0], stop=b._d("19.00"))], pregao=P[0], criar=CFG)
    assert (resultado.pregao, resultado.feito, resultado.ordens_recebidas) == (P[0], "pregao", 1)
    assert {a.name for a in diretorio.iterdir()} == set(ARQUIVOS_CONTA)
    assert ler_conta(diretorio).inicio == P[0] and ler_conta(diretorio).motor.cfg == CFG
    with pytest.raises(ContaJaExiste):
        _avancar(diretorio, base, None, pregao=P[1], criar=CFG)
    with pytest.raises(PregaoForaDeOrdem, match="primeiro pregão"):
        _avancar(tmp_path / "outra", base, None, criar=CFG)


def test_conta_em_uso_por_outro_avanco_e_recusada(base: Config, tmp_path: Path):
    """Dois avanços ao mesmo tempo leriam o mesmo estado e o último a gravar ganharia: o segundo é recusado."""
    import fcntl

    diretorio = tmp_path / "conta"
    criar_conta(diretorio, CFG, P[0])
    antes = hashes_dos_artefatos(diretorio)
    with (tmp_path / ".conta.lock").open("a") as trava:  # outro processo (outra descrição de arquivo) no meio
        fcntl.flock(trava.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(ContaEmUso):
            _avancar(diretorio, base, [], pregao=P[0])
        with pytest.raises(ContaEmUso):
            criar_conta(tmp_path / "conta", CFG, P[0])
    assert hashes_dos_artefatos(diretorio) == antes
    assert _avancar(diretorio, base, [], pregao=P[0]).feito == "pregao"  # solta a trava: avança


def test_conta_nova_e_recusas(base: Config, tmp_path: Path):
    diretorio = tmp_path / "conta"
    with pytest.raises(ContaInexistente):
        _avancar(diretorio, base, [])
    assert list(tmp_path.iterdir()) == []  # nem a trava ao lado de um diretório que não é Conta
    criar_conta(diretorio, CFG, P[0])
    with pytest.raises(ContaJaExiste):
        criar_conta(diretorio, CFG, P[0])
    with pytest.raises(PregaoForaDeOrdem, match=f"é {P[0]}, não {P[1]}"):
        _avancar(diretorio, base, [], pregao=P[1])
    with pytest.raises(OrdensDeVariosPregoes):
        _avancar(diretorio, base, [b.ordem("PETR4", P[0]), b.ordem("VALE3", P[1])])
    with pytest.raises(PregaoForaDeOrdem, match="informe o pregão"):  # sem Ordens nem fechamento: qual pregão?
        _avancar(diretorio, base, [])
    assert _avancar(diretorio, base, [b.ordem("PETR4", P[0], stop=b._d("19.00"))]).feito == "pregao"
    assert _avancar(diretorio, base, None).feito == "fechamento"  # P[1], só até o fechamento
    with pytest.raises(PregaoForaDeOrdem, match="receba as Ordens"):
        _avancar(diretorio, base, [], pregao=P[2])
    resultado = _avancar(diretorio, base, [])  # as Ordens (nenhuma) de P[1]
    assert (resultado.pregao, resultado.feito) == (P[1], "ordens")
    assert [x.data for x in resultado.execucoes] == []  # a compra executou na fase do fechamento
    assert ler_conta(diretorio).motor.conta.posicoes["PETR4"].aberta_em == P[1]


def test_base_nao_apta_recusa_o_avanco(tmp_path: Path):
    base = b.gravar_base(tmp_path / "dados", apta=False)
    diretorio = tmp_path / "conta"
    criar_conta(diretorio, CFG, P[0])
    antes = hashes_dos_artefatos(diretorio)
    with pytest.raises(BaseNaoApta):
        _avancar(diretorio, base, None)
    assert hashes_dos_artefatos(diretorio) == antes and ler_conta(diretorio).motor.ultimo_fechamento is None
    with pytest.raises(BaseNaoApta):  # criar e avançar: a criação não sobra do avanço recusado
        _avancar(tmp_path / "outra", base, None, pregao=P[0], criar=CFG)
    assert not (tmp_path / "outra").exists()


def _diretorio_com_lixo(tmp_path: Path) -> Path:
    diretorio = tmp_path / "runs"
    (diretorio / "sub").mkdir(parents=True)
    (diretorio / "importante.txt").write_text("não apague", encoding="utf-8")
    (diretorio / "sub" / "x").write_text("x", encoding="utf-8")
    return diretorio


def _conteudo(diretorio: Path) -> dict[str, bytes]:
    return {str(a.relative_to(diretorio)): a.read_bytes() for a in diretorio.rglob("*") if a.is_file()}


def test_criar_num_diretorio_nao_vazio_e_recusado_sem_apagar_nada(base: Config, tmp_path: Path):
    """A gravação troca o diretório inteiro: criar uma Conta num diretório com outros arquivos os apagaria."""
    diretorio = _diretorio_com_lixo(tmp_path)
    antes = _conteudo(diretorio)
    with pytest.raises(ContaJaExiste, match="não está vazio"):
        criar_conta(diretorio, CFG, P[0])
    with pytest.raises(ContaJaExiste, match="não está vazio"):
        _avancar(diretorio, base, None, pregao=P[0], criar=CFG)
    assert _conteudo(diretorio) == antes
    vazio = tmp_path / "vazio"
    vazio.mkdir()
    criar_conta(vazio, CFG, P[0])  # diretório vazio: aceito
    assert {a.name for a in vazio.iterdir()} == set(ARQUIVOS_CONTA)


def test_avancar_sem_conta_nao_recupera_fora_da_trava(base: Config, tmp_path: Path):
    """A existência da Conta é conferida sem a trava; recuperar uma troca interrompida e ler o estado, só dentro
    dela (senão um avanço sem a trava desfaria a troca de outro processo no meio)."""
    diretorio = tmp_path / "conta"
    criar_conta(diretorio, CFG, P[0])
    diretorio.rename(diretorio_afastado(diretorio))
    import fcntl

    with (tmp_path / ".conta.lock").open("a") as trava:  # outro processo no meio da troca
        fcntl.flock(trava.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(ContaEmUso):
            _avancar(diretorio, base, [], pregao=P[0])
        assert not diretorio.exists()  # a troca do outro processo não foi desfeita
    assert _avancar(diretorio, base, [], pregao=P[0]).feito == "pregao"  # sem a trava: recupera e avança


def test_ler_conta_no_meio_da_troca_so_le(tmp_path: Path, base: Config):
    """Uma leitura (sem a trava) no instante entre os dois `rename` da troca de um avanço em curso lê a cópia
    afastada e não a traz de volta (senão o `rename` do temporário do avanço falharia e o avanço se perderia)."""
    import fcntl

    diretorio = tmp_path / "conta"
    criar_conta(diretorio, CFG, P[0])
    afastado = diretorio_afastado(diretorio)
    diretorio.rename(afastado)  # o instante entre os dois `rename` da troca
    with (tmp_path / ".conta.lock").open("a") as trava:  # o avanço em curso tem a trava
        fcntl.flock(trava.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert ler_conta(diretorio).inicio == P[0]
        assert not diretorio.exists() and afastado.is_dir()


def test_ler_conta_e_ordens_le_os_dois_da_mesma_copia(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A troca termina entre a leitura do estado (na cópia afastada) e a das Ordens: as duas vêm da Conta nova, nunca
    o estado de um lado com as Ordens do outro."""
    diretorio = tmp_path / "conta"
    criar_conta(diretorio, CFG, P[0])
    afastado = diretorio_afastado(diretorio)
    diretorio.rename(afastado)  # o instante entre os dois `rename` da troca
    nova = tmp_path / "nova"
    criar_conta(nova, CFG, P[1])
    escrever_ordens(nova / ARQUIVO_ORDENS, _ordens()[:1])
    ler_texto = Path.read_text
    trocou: list[bool] = []

    def read_text(caminho: Path, *args, **kwargs) -> str:  # type: ignore[no-untyped-def]
        texto = ler_texto(caminho, *args, **kwargs)
        if caminho == afastado / ARQUIVO_ESTADO and not trocou:  # o avanço termina a troca logo depois
            nova.rename(diretorio)
            shutil.rmtree(afastado)
            trocou.append(True)
        return texto

    monkeypatch.setattr(Path, "read_text", read_text)
    estado, ordens = ler_conta_e_ordens(diretorio)
    assert trocou and estado.inicio == P[1] and len(ordens.ordens) == 1


def test_troca_interrompida_e_desfeita_no_proximo_avanco(tmp_path: Path, base: Config):
    diretorio = tmp_path / "conta"
    criar_conta(diretorio, CFG, P[0])
    diretorio.rename(diretorio_afastado(diretorio))  # interrompida entre os dois `rename` da troca
    assert ler_conta(diretorio).inicio == P[0] and not diretorio.exists()
    assert _avancar(diretorio, base, None, pregao=P[0]).feito == "fechamento"
    assert (diretorio / ARQUIVO_ESTADO).is_file() and not diretorio_afastado(diretorio).exists()


def test_painel_da_conta_cobre_a_posicao_mais_antiga(conta: Path, base: Config):
    """Herdado da Tarefa 3: a Conta pode ter posição aberta há mais que o histórico padrão do painel; o painel do
    pregão começa antes da abertura mais antiga (senão a contagem de prazo/deslistagem falharia)."""
    from mercado.backtest.painel import painel_da_conta
    from mercado.pit.base_em import BaseEm

    estado = ler_conta(conta).motor
    abertura = min(p.aberta_em for p in estado.conta.posicoes.values())
    assert (P[-1] - abertura).days > 60  # mais antiga que o HISTORICO_DIAS padrão
    with BaseEm(P[-1], cfg=base) as aberta:
        painel = painel_da_conta(aberta, estado, P[-1], b.CALENDARIO)
    assert painel.primeiro_pregao <= abertura and painel.fim == P[-1]


# --- CLI -------------------------------------------------------------------------------------------------------------

runner = CliRunner()


def _cli(*args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(app, ["backtest", "avancar", *args])


def test_cli_avancar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))
    b.gravar_base(tmp_path / "dados")
    diretorio = tmp_path / "conta"
    ordens = escrever_ordens(tmp_path / "o0.jsonl", [b.ordem("PETR4", P[0], stop=b._d("19.00"))])

    saida = _cli("--conta", str(diretorio), "--ordens", str(ordens))
    assert saida.exit_code == 2 and "não tem uma Conta" in saida.stderr
    saida = _cli("--conta", str(diretorio), "--criar")
    assert saida.exit_code == 2 and "--criar precisa do primeiro pregão" in saida.stderr

    saida = _cli("--conta", str(diretorio), "--ordens", str(ordens), "--criar", "--pregao", str(P[0]))
    assert saida.exit_code == 0, saida.output
    assert AVISO_SIMULACAO in saida.stdout
    assert f"pregão {P[0]} processado" in saida.stdout
    assert "Ordens: 1 recebidas, 0 recusadas, 0 não executadas" in saida.stdout
    assert {a.name for a in diretorio.iterdir()} == set(ARQUIVOS_CONTA)

    antes = hashes_dos_artefatos(diretorio)
    saida = _cli("--conta", str(diretorio), "--ordens", str(ordens))
    assert saida.exit_code == 0 and "já processado; nada a fazer" in saida.stdout
    assert hashes_dos_artefatos(diretorio) == antes
    saida = _cli("--conta", str(diretorio), "--ordens", str(ordens), "--criar", "--pregao", str(P[0]))
    assert saida.exit_code == 2 and "já tem uma Conta" in saida.stderr

    saida = _cli("--conta", str(diretorio))  # P[1] só até o fechamento: a compra executa na abertura
    assert saida.exit_code == 0 and f"pregão {P[1]} processado até o fechamento" in saida.stdout
    assert "1 execuções" in saida.stdout and "1 posições" in saida.stdout
    saida = _cli("--conta", str(diretorio), "--pregao", str(P[3]))
    assert saida.exit_code == 2 and "receba as Ordens" in saida.stderr
    fora = escrever_ordens(tmp_path / "o1.jsonl", [b.ordem("ITUB4", P[1], stop=b._d("10.00"))])
    saida = _cli("--conta", str(diretorio), "--ordens", str(fora))
    assert saida.exit_code == 0 and f"pregão {P[1]} Ordens recebidas no fechamento" in saida.stdout
    assert "ITUB4 fora do Universo" in saida.stderr

    saida = _cli("--conta", str(diretorio), "--ordens", str(ordens))  # Ordens de P[0] de novo: outras Ordens
    assert saida.exit_code == 2 and "já foi processado" in saida.stderr

    antes = hashes_dos_artefatos(diretorio)
    invalidas = tmp_path / "o2.jsonl"
    invalidas.write_text(ordens.read_text(encoding="utf-8").replace(str(P[0]), str(P[2])) + "{nao e json\n")
    saida = _cli("--conta", str(diretorio), "--ordens", str(invalidas), "--pregao", str(P[2]))
    assert saida.exit_code == 2 and "1 linhas inválidas" in saida.stderr and "linha 2" in saida.stderr
    assert hashes_dos_artefatos(diretorio) == antes  # o hash das Ordens de P[2] não foi fixado sem a linha


def test_cli_criar_num_diretorio_nao_vazio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))
    b.gravar_base(tmp_path / "dados")
    diretorio = _diretorio_com_lixo(tmp_path)
    antes = _conteudo(diretorio)
    saida = _cli("--conta", str(diretorio), "--criar", "--pregao", str(P[0]))
    assert saida.exit_code == 2 and "não está vazio" in saida.stderr
    assert _conteudo(diretorio) == antes


def test_cli_avancar_base_nao_apta(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path / "dados"))
    b.gravar_base(tmp_path / "dados", apta=False)
    saida = _cli("--conta", str(tmp_path / "conta"), "--criar", "--pregao", str(P[0]))
    assert saida.exit_code == 2 and "Avanço recusado" in saida.stderr
    assert not (tmp_path / "conta").exists()  # criar e avançar numa gravação só: nada criado
