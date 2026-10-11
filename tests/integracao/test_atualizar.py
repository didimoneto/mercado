"""`mercado dados carregar|atualizar` de ponta a ponta (9.2, 9.3 e 9.7).

- Códigos de saída iguais aos de `mercado dados qualidade` (0 apta, 2 não apta, 1 erro sem estado novo), com etapas
  falsas sobre a mini-base da qualidade; pregão do dia ainda não publicado; Ctrl+C.
- Idempotência e retomada com as fontes reais (COTAHIST, índices) servidas por HTTP falso e os derivados reais
  (Universo, gregas): `atualizar` duas vezes no mesmo dia dá Parquets idênticos (hash) sem baixar de novo, e uma
  carga interrompida e retomada dá os mesmos Parquets de uma carga sem interrupção.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest
from fakes import base_qualidade as bq
from fakes.armazem_falso import Relogio, Servidor
from typer.testing import CliRunner

from mercado import cli
from mercado import orquestrador as orq
from mercado.config import Config, GregasConfig, HttpConfig, UniversoConfig, carregar_config
from mercado.fontes import yahoo_conferencia
from mercado.fontes.b3_indices import ArquivoIndice
from mercado.fontes.cotahist import ArquivoB3
from mercado.problemas import Problema, Severidade
from mercado.qualidade.estado import ler_estado
from mercado.raw.armazem import Armazem
from mercado.raw.http import Http
from mercado.regras.calendario import calendario_da_base, carregar_feriados

runner = CliRunner()
FIXTURES = Path(__file__).parents[1] / "fixtures"


# --- códigos de saída e mensagens (etapas falsas sobre a mini-base da qualidade) -------------------


@pytest.fixture
def base(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Config:
    """A mini-base limpa (apta) em `MERCADO_DATA`, Yahoo falso que concorda, hoje = o último pregão dela às 22h."""
    monkeypatch.setenv("MERCADO_DATA", str(tmp_path))
    cfg = bq.gravar(tmp_path, bq.tabelas_limpas())
    monkeypatch.setattr(yahoo_conferencia, "obter_yahoo", bq.yahoo_igual(cfg))
    _hoje(monkeypatch, bq.ULTIMO_PREGAO)
    return cfg


def _hoje(monkeypatch: pytest.MonkeyPatch, dia: date) -> None:
    instante = datetime(dia.year, dia.month, dia.day, 22, 0, tzinfo=UTC) + timedelta(hours=3)  # 22h em São Paulo
    monkeypatch.setattr(cli, "_agora", lambda: instante)


def _etapas(monkeypatch: pytest.MonkeyPatch, *etapas: orq.Etapa) -> list[str]:
    chamadas: list[str] = []

    def registrar(etapa: orq.Etapa) -> orq.Etapa:
        def executar(ctx: orq.Contexto) -> orq.Relato:
            chamadas.append(etapa.nome)
            return etapa.executar(ctx)

        return orq.Etapa(etapa.nome, etapa.tabelas, executar)

    monkeypatch.setattr(orq, "ETAPAS", tuple(registrar(e) for e in etapas))
    return chamadas


def _ok(nome: str, *problemas: Problema) -> orq.Etapa:
    return orq.Etapa(nome, (nome,), lambda ctx: orq.Relato(f"{nome} ok", problemas))


def _falha(nome: str, erro: BaseException) -> orq.Etapa:
    def executar(ctx: orq.Contexto) -> orq.Relato:
        raise erro

    return orq.Etapa(nome, (nome,), executar)


@pytest.mark.parametrize("comando", ["carregar", "atualizar"])
def test_sem_critico_sai_com_0_e_relatorio_igual_ao_da_qualidade(
    base: Config, monkeypatch: pytest.MonkeyPatch, comando: str
) -> None:
    chamadas = _etapas(monkeypatch, _ok("a"), _ok("b"))
    r = runner.invoke(cli.app, ["dados", comando])
    assert r.exit_code == 0, r.output
    assert chamadas == ["a", "b"]
    assert "[1/2] a: a ok (" in r.output and "[2/2] b: b ok (" in r.output
    assert "base apta (último pregão 2025-12-30)" in r.output and "ainda não publicado" not in r.output
    estado = ler_estado(base)
    assert estado is not None and estado.apta
    relatorio = (base.qualidade_dir / f"{estado.carga_id}.md").read_text(encoding="utf-8")
    assert "- Base apta: **sim**" in relatorio
    assert "Conferência com o Yahoo: aprovada" in relatorio
    assert (base.logs_dir / f"{estado.carga_id}.log").is_file()
    assert base.duckdb_path.is_file()  # o armazém foi aberto (lock do manifesto durante a carga)


def test_problema_critico_da_carga_sai_com_2_e_vai_ao_relatorio(base: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    critico = Problema(Severidade.CRITICO, "ano_nao_regravado", "cotahist/precos", "1 ano(s) não regravado(s)", "2025")
    _etapas(monkeypatch, _ok("cotahist", critico))
    r = runner.invoke(cli.app, ["dados", "carregar"])
    assert r.exit_code == 2, r.output
    assert "ano_nao_regravado" in r.output and "base NÃO apta" in r.output
    estado = ler_estado(base)
    assert estado is not None and not estado.apta
    assert "ano_nao_regravado" in (base.qualidade_dir / f"{estado.carga_id}.md").read_text(encoding="utf-8")


def test_fonte_que_levanta_nao_bloqueia_as_outras_e_deixa_nao_apta(
    base: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    chamadas = _etapas(monkeypatch, _falha("b3_proventos", RuntimeError("B3 mudou o JSON")), _ok("macro"))
    r = runner.invoke(cli.app, ["dados", "atualizar"])
    assert r.exit_code == 2, r.output
    assert chamadas == ["b3_proventos", "macro"]
    assert "fonte com falha: b3_proventos (RuntimeError: B3 mudou o JSON)" in r.output
    assert "etapa_falhou" in r.output


def test_erro_ao_gravar_a_qualidade_sai_com_1_sem_estado_novo(base: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    _etapas(monkeypatch, _ok("a"))
    assert runner.invoke(cli.app, ["dados", "qualidade"]).exit_code == 0
    antes = (base.data_dir / "estado.json").read_bytes()

    def falhar(*_: object) -> None:
        raise OSError("disco cheio")

    monkeypatch.setattr(orq, "gravar_qualidade", falhar)
    r = runner.invoke(cli.app, ["dados", "carregar"])
    assert r.exit_code == 1, r.output
    assert "erro: disco cheio" in r.output
    assert (base.data_dir / "estado.json").read_bytes() == antes


def test_pregao_do_dia_ainda_nao_publicado_avisa_e_nao_muda_o_codigo(
    base: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sexta 02/01/2026 é pregão pelo calendário, mas a base (e o COTAHIST) só vão até 30/12/2025."""
    _hoje(monkeypatch, date(2026, 1, 2))
    chamadas = _etapas(monkeypatch, _ok("cotahist"), _ok("macro"))
    r = runner.invoke(cli.app, ["dados", "atualizar"])
    assert r.exit_code == 0, r.output
    assert chamadas == ["cotahist", "macro"]  # as outras fontes rodam assim mesmo (ETTJ do dia, cópias datadas)
    assert r.output.rstrip().endswith("pregão 2026-01-02 ainda não publicado")
    _hoje(monkeypatch, date(2026, 1, 3))  # sábado: o esperado continua sendo o de sexta
    assert "pregão 2026-01-02 ainda não publicado" in runner.invoke(cli.app, ["dados", "atualizar"]).output


def test_cotahist_sem_resposta_da_b3_avisa_nao_baixado_e_nao_nao_publicado(
    base: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    _hoje(monkeypatch, date(2026, 1, 2))
    sem_resposta = orq.Etapa("cotahist", ("pregoes",), lambda ctx: orq.RelatoCotahist("1 falha", falhas_sem_resposta=1))
    _etapas(monkeypatch, sem_resposta, _ok("macro"))
    r = runner.invoke(cli.app, ["dados", "atualizar"])
    assert r.exit_code == 0, r.output
    assert "pregão 2026-01-02 não baixado: 1 download(s) do COTAHIST sem resposta da B3" in r.output
    assert "ainda não publicado" not in r.output


def _ajuda_de_fontes(comando: str) -> str:
    """O texto de ajuda de `--fontes` em `dados <comando> --help`, sem a moldura nem as quebras de linha do rich."""
    r = runner.invoke(cli.app, ["dados", comando, "--help"], env={"COLUMNS": "300", "NO_COLOR": "1"})
    assert r.exit_code == 0, r.output
    linha = next(linha for linha in r.output.splitlines() if "--fontes" in linha)
    return " ".join(linha.replace("│", " ").split()[1:])


def test_fontes_tem_a_mesma_ajuda_nos_dois_comandos() -> None:
    """`--fontes` tem a mesma ajuda em `carregar` e `atualizar` e lista as etapas válidas (`orquestrador.NOMES`)."""
    carregar, atualizar = _ajuda_de_fontes("carregar"), _ajuda_de_fontes("atualizar")
    assert carregar == atualizar
    assert f"Só estas fontes (repita a opção): {', '.join(orq.NOMES)}." in carregar


def test_ctrl_c_sai_com_130_e_diz_como_retomar(base: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    _etapas(monkeypatch, _ok("a"), _falha("b", KeyboardInterrupt()))
    antes = (base.data_dir / "estado.json").read_bytes() if (base.data_dir / "estado.json").exists() else None
    r = runner.invoke(cli.app, ["dados", "carregar"])
    assert r.exit_code == 130, r.output
    assert "carregar interrompida; rode de novo para retomar" in r.output
    depois = (base.data_dir / "estado.json").read_bytes() if (base.data_dir / "estado.json").exists() else None
    assert depois == antes


def test_fonte_desconhecida_e_uso_invalido(base: Config) -> None:
    r = runner.invoke(cli.app, ["dados", "carregar", "--fontes", "yahoo"])
    assert r.exit_code == 2
    assert "fontes desconhecidas: ['yahoo']" in r.output


def test_fontes_limita_as_etapas(base: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas = _etapas(monkeypatch, _ok("cotahist"), _ok("macro"), _ok("gregas"))
    r = runner.invoke(cli.app, ["dados", "carregar", "--fontes", "gregas", "--fontes", "cotahist"])
    assert r.exit_code == 0, r.output
    assert chamadas == ["cotahist", "gregas"]


# --- idempotência e retomada com fontes reais e HTTP falso ----------------------------------------

HOJE = date(2026, 10, 9)  # sexta; o COTAHIST de hoje ainda não saiu (404)
ETAPAS_REAIS = ("cotahist", "b3_indices", "universo", "gregas")


def _zip(nome: str, conteudo: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(nome, conteudo)
    return buffer.getvalue()


def _respostas() -> dict[str, bytes]:
    cotahist = FIXTURES / "cotahist"
    return {
        ArquivoB3.anual(2024).url: _zip("COTAHIST_A2024.TXT", (cotahist / "COTAHIST_A2024.TXT").read_bytes()),
        ArquivoB3.diario(date(2026, 10, 8)).url: _zip(
            "COTAHIST_D08102026.TXT", (cotahist / "COTAHIST_D08102026.TXT").read_bytes()
        ),
        ArquivoIndice("IBOV", 2024).url: (FIXTURES / "b3" / "IBOV_2024.json").read_bytes(),
    }


class Cargas:
    """Cargas seguidas num diretório: armazém real, HTTP falso e um relógio só (baixado_em nunca se repete)."""

    def __init__(self, data_dir: Path):
        cfg = carregar_config(data_dir=data_dir)
        self.cfg = cfg.model_copy(
            update={
                "b3": cfg.b3.model_copy(update={"indices": ("IBOV",)}),
                "universo": UniversoConfig(janela_pregoes=20, presenca_minima=0.05, acoes_etfs=10, objetos_opcoes=2),
                "gregas": GregasConfig(negocios_minimos=1, processos=1),
            }
        )
        self.servidor = Servidor(dict(_respostas()))
        self.relogio = Relogio(datetime(2026, 10, 9, 15, 0, tzinfo=UTC))

    def rodar(self, carga_id: str, etapas: list[orq.Etapa] | None = None) -> orq.ResultadoCarga:
        self.servidor.pedidos.clear()
        http = Http(
            HttpConfig(tentativas=1, backoff_base_s=0, backoff_max_s=0, intervalo_padrao_s=0),
            transporte=httpx.MockTransport(self.servidor),
            dormir=lambda s: None,
        )
        with http, Armazem(self.cfg, http, carga_id=carga_id, agora=self.relogio) as armazem:
            pedido = orq.Pedido("atualizar", date(2024, 1, 1), HOJE)
            ctx = orq.Contexto(self.cfg, armazem, pedido, carregar_feriados())
            reais = orq.selecionar(orq.ETAPAS, frozenset(ETAPAS_REAIS))
            return orq.rodar_etapas(etapas if etapas is not None else reais, ctx)

    def hashes(self) -> dict[str, str]:
        raiz = self.cfg.parquet_dir
        return {
            p.relative_to(raiz).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(raiz.rglob("*.parquet"))
        }


@pytest.fixture(scope="module")
def primeira(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Cargas, orq.ResultadoCarga]]:
    cargas = Cargas(tmp_path_factory.mktemp("atualizar"))
    yield cargas, cargas.rodar("c1")


def test_atualizar_carrega_as_fontes_e_os_derivados(primeira: tuple[Cargas, orq.ResultadoCarga]) -> None:
    cargas, resultado = primeira
    assert [e.nome for e in resultado.etapas] == list(ETAPAS_REAIS)
    assert all(e.erro is None for e in resultado.etapas), [e.erro for e in resultado.etapas]
    assert resultado.problemas == []
    tabelas = {chave.split("/")[0] for chave in cargas.hashes()}
    assert tabelas == {"pregoes", "precos", "opcoes", "indices", "universo", "opcoes_gregas"}
    gregas = resultado.etapas[ETAPAS_REAIS.index("gregas")].relato
    assert gregas is not None and "linhas" in gregas.resumo and not gregas.resumo.startswith("0 pregões")


def test_atualizar_duas_vezes_no_mesmo_dia_nao_muda_a_base_nem_baixa_de_novo(
    primeira: tuple[Cargas, orq.ResultadoCarga],
) -> None:
    cargas, _ = primeira
    antes = cargas.hashes()
    falharam = {linha.url for linha in _manifesto(cargas) if not linha.ok}
    resultado = cargas.rodar("c2")
    assert cargas.hashes() == antes
    assert resultado.problemas == []
    pedidos = set(cargas.servidor.pedidos)
    assert pedidos and pedidos <= falharam  # só o que não saiu (ex.: o COTAHIST de hoje) é pedido de novo
    assert not pedidos & set(_respostas())


def test_relato_do_cotahist_separa_404_de_download_sem_resposta(
    primeira: tuple[Cargas, orq.ResultadoCarga], tmp_path: Path
) -> None:
    """COTAHIST real: o diário de hoje com 404 é "ainda não publicado"; com 503 (B3 fora do ar) é "não baixado"."""
    cargas, resultado = primeira
    pedido = orq.Pedido("atualizar", date(2024, 1, 1), HOJE)
    cal = calendario_da_base(cargas.cfg.parquet_dir, carregar_feriados())
    relato = resultado.etapas[0].relato
    assert isinstance(relato, orq.RelatoCotahist) and relato.falhas_sem_resposta == 0
    assert orq.pregao_ausente(pedido, resultado, cal) == orq.PregaoAusente(HOJE, 0)

    fora_do_ar = Cargas(tmp_path)
    fora_do_ar.servidor = ServidorFora(dict(_respostas()), fora={ArquivoB3.diario(HOJE).url})
    resultado = fora_do_ar.rodar("c1", list(orq.selecionar(orq.ETAPAS, frozenset({"cotahist"}))))
    relato = resultado.etapas[0].relato
    assert isinstance(relato, orq.RelatoCotahist) and relato.falhas_sem_resposta == 1, relato
    assert "(1 sem resposta da B3)" in relato.resumo
    cal = calendario_da_base(fora_do_ar.cfg.parquet_dir, carregar_feriados())
    assert orq.pregao_ausente(pedido, resultado, cal) == orq.PregaoAusente(HOJE, 1)


@dataclass
class ServidorFora(Servidor):
    """`Servidor` que responde 503 às URLs de `fora`."""

    fora: set[str] = field(default_factory=set)

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if str(req.url) in self.fora:
            self.pedidos.append(str(req.url))
            return httpx.Response(503)
        return super().__call__(req)


def _manifesto(cargas: Cargas) -> list:
    http = Http(HttpConfig(), transporte=httpx.MockTransport(cargas.servidor))
    with http, Armazem(cargas.cfg, http, carga_id="leitura", agora=cargas.relogio) as armazem:
        return armazem.manifesto()


def test_carga_interrompida_e_retomada_da_os_mesmos_parquets_sem_baixar_de_novo(
    primeira: tuple[Cargas, orq.ResultadoCarga], tmp_path: Path
) -> None:
    referencia, _ = primeira
    cargas = Cargas(tmp_path)
    reais = orq.selecionar(orq.ETAPAS, frozenset(ETAPAS_REAIS))

    def ctrl_c(ctx: orq.Contexto) -> orq.Relato:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):  # Ctrl+C depois do COTAHIST, antes dos índices
        cargas.rodar("c1", [reais[0], orq.Etapa("ctrl_c", (), ctrl_c), *reais[1:]])
    assert {chave.split("/")[0] for chave in cargas.hashes()} == {"pregoes", "precos", "opcoes"}
    resultado = cargas.rodar("c2")
    assert all(e.erro is None for e in resultado.etapas)
    assert ArquivoB3.anual(2024).url not in cargas.servidor.pedidos  # o que já estava ok não é baixado de novo
    assert ArquivoIndice("IBOV", 2024).url in cargas.servidor.pedidos
    # Mesmos bytes, exceto `indices`: o `carga_id` das linhas é o da carga que baixou o bruto (aqui, a retomada).
    retomada, sem_interrupcao = cargas.hashes(), referencia.hashes()
    indices = "indices/ano=2024/dados.parquet"
    assert {k: v for k, v in retomada.items() if k != indices} == {
        k: v for k, v in sem_interrupcao.items() if k != indices
    }
    lidos = [pl.read_parquet(c.cfg.parquet_dir / indices) for c in (cargas, referencia)]
    assert lidos[0]["carga_id"].unique().to_list() == ["c2"] and lidos[1]["carga_id"].unique().to_list() == ["c1"]
    assert lidos[0].drop("carga_id").equals(lidos[1].drop("carga_id"))


def test_relatorio_de_progresso_por_fonte_tem_o_resumo_de_cada_uma(primeira: tuple[Cargas, orq.ResultadoCarga]) -> None:
    _, resultado = primeira
    resumos = {e.nome: e.relato.resumo for e in resultado.etapas if e.relato is not None}
    assert "último pregão 2026-10-08" in resumos["cotahist"]
    assert resumos["b3_indices"].startswith("1 baixados")
    assert json.dumps(resumos)  # texto simples (vai para o terminal e para o log)


def test_atualizar_comeca_no_ano_do_primeiro_pregao_gravado(base: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    """Uma base carregada com `--desde` posterior a 2010 não faz o `atualizar` baixar desde 2010."""
    _etapas(monkeypatch, _ok("a"))
    r = runner.invoke(cli.app, ["dados", "atualizar"])
    estado = ler_estado(base)
    assert estado is not None, r.output
    log = (base.logs_dir / f"{estado.carga_id}.log").read_text(encoding="utf-8")
    assert "desde=2025-01-01" in log  # ano do primeiro pregão gravado (02/01/2025), não 2010


def test_cotahist_que_falha_nao_vira_pregao_nao_publicado(base: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    _hoje(monkeypatch, date(2026, 1, 2))
    _etapas(monkeypatch, _falha("cotahist", OSError("B3 fora do ar")), _ok("macro"))
    r = runner.invoke(cli.app, ["dados", "atualizar"])
    assert "fonte com falha: cotahist (OSError: B3 fora do ar)" in r.output
    assert "ainda não publicado" not in r.output
