# Memoria da Tarefa: task_6.md

## Snapshot do Objetivo
Modo anonimizado (PRD F2, RF-06 a RF-08): Snapshot e cópia do Vault sem nada que identifique companhia ou época,
scanner estendido, Decisões traduzidas de volta antes das Ordens e o par completo nomeada + anonimizada com o
indicador de contaminação (RF-19).

## Decisoes Importantes
- **Mesmos renderizadores, rótulos trocáveis**: `snapshot/rotulos.py` (`Rotulos`/`NOMEADOS`) é passado
  explicitamente a `resumo_md`, `macro_md`, `carteira_md`, `eventos_md`, `ativo_md`, `opcoes_md`,
  `secao_opcoes_resumo`, `focus_tabela`, `proventos_linhas` (padrão `NOMEADOS`). O nomeado é **byte a byte o de
  antes** (conferido gerando 10 Snapshots com o HEAD num `git worktree` e com o código novo: `diff -r` vazio).
  `formato.cabecalho(titulo, d)` aceita `date | str` (o `P0`).
- **Tradução em duas camadas** (`snapshot/anonimizar.py`): `Anonimizador(semente, tickers)` (por Rodada: número de
  cada ticker pela ordem de `blake2b(semente, "ativo:<t>")`; `A07` e o mesmo número como objeto `O07`; séries
  `O07-<8 hex>` e Teses `T-<8 hex>` por hash com a semente; função pura, então a retomada dá os mesmos códigos) e
  `MapaAnonimo` (por D, `Anonimizador.mapa(base, dados, conta)`): transforma `Dados` e `ContaView` **antes** de
  renderizar, desfaz a Decisão e limpa texto livre. `gerar.gerar_snapshot_anonimizado(d, base, conta, schema,
  destino, anon) -> (Manifesto, MapaAnonimo)`; `gerar_snapshot` (nomeado) não mudou de assinatura.
- **Lista de tickers da Rodada**: `Anonimizador.da_base(BaseEm(fim do Split), semente, inicio do Split)` = todo
  ticker de Universo com mês ≥ mês anterior ao início. Ler o Universo futuro só numera os códigos (permutação por
  hash com a semente): não carrega informação do futuro. Snapshot isolado: Universo desde 1990 (3 dígitos).
- **Escala base 100 = fechamento bruto mais recente até D** (a referência dos gatilhos do motor), por ativo, em todos
  os arquivos; opções na escala do objeto (strike = moneyness em %, prêmios/proventos por ação em % do objeto, Γ ÷
  fator, Θ e ν × fator). Stop/alvo/novo_stop/novo_alvo voltam × referência / 100 ao centavo (vale para referência
  pelo objeto e pelo prêmio). IBOV também base 100 (retornos e médias relativas ficam).
- Datas: `P-n` (pregões depois da data até D), `P0`, `P+n` (dias úteis, sem feriados; vencimento com gregas usa os
  pregões exatos: `Rotulos.vencimento(data, pregoes)`); meses `M-n`; anos do Focus `ano D`, `ano D+1`.
- **Removido no anonimizado**: denominação/CNPJ; **assunto** dos Eventos (texto livre da CVM, com nomes, datas,
  trimestres: omitido, não limpo); categoria/tipo passam pela limpeza; quantidade das posições ("oculta": com o
  valor em reais daria o preço absoluto); volume financeiro → volume relativo à média de 21 pregões; fundamentos
  absolutos (`detalhes.FUNDAMENTOS_ABSOLUTOS` + `preco`) → só razões + porte (`PORTES`: micro < R$ 300 mi ≤ pequena
  < 2 bi ≤ média < 10 bi ≤ grande, nominais). Macro e setor ficam (RF-06).
- **Manifesto**: `d: date | None` (nulo no anonimizado), `modo: "nomeado" | "anonimizado"`, listas com códigos.
- **Scanner** (`vazamento`, `escanear(..., anonimizado=ProibidosAnonimizado(tickers, nomes, datas=True))`): regras
  `data_absoluta` (3 formatos de qualquer época + `aaaa-mm`, `mm/aaaa`, trimestre `4T11`, ano solto 1900–2099 fora
  de célula numérica/valor JSON), `ticker_real` (lista + `TICKER_FORMATO`) e `nome_real` (denominações de
  `empresas` e Eventos). `datas_permitidas` é proibido junto com `anonimizado`. A limpeza de texto usa as mesmas
  formas (o scanner é a definição).
- **Vault sem Casos**: `casos=False` em `temporal.modelo_visivel_em`, `materializar` e `termos_ocultos` (todo Caso
  vira oculto: o que cita sai, a guarda procura o nome). Na Rodada, a cópia do Vault é escaneada por tickers e
  denominações **sem datas** (Regras têm vigência; fontes, data de consulta).
- **Desanonimização** = `analista.conversao.Desanonimizacao(mapa)` (implementa `regras.Desanonimizador`, que ganhou
  `anonimizar_erros` e `anonimizar_texto`). Código desconhecido — inclusive ticker real adivinhado — é
  `DecisaoInvalida` (`validar` agora captura no mesmo `try` do schema: `Validacao(None, erros, ctx)`), com mensagem
  que não ecoa o valor. Nova tentativa (`chamar.prompt_nova_tentativa(..., anon)`): erros pela limpeza do mapa +
  números decimais → `[valor]`; se o scanner do anonimizado ainda achar algo, só `conversao.ERROS_OMITIDOS`.
- **Rodada anonimizada**: id `<v>-<split>-<tipo>-anon-<n>`; `PedidoRodada.semente` (nula → `sortear_semente()`,
  gravada em `rodada.yaml`; semente sem anonimizado → `RodadaRecusada`); `decisoes/<D>/anonimizacao.json` (o mapa);
  prompt "Data de decisão: P0." (`orquestrador.ROTULO_D_ANONIMIZADO`).
- **Par completo** (`orquestrador.rodar_par`): cria as duas pastas (`ConfigRodada.par` aponta a outra; campo novo
  com padrão None), a anonimizada nasce `pausada` com `causa: agendada` (CausaParada nova), roda a nomeada e, se
  concluir, a anonimizada pelo caminho de `retomar`. `retomar` de uma Rodada com par concluído (ou de uma já
  concluída) grava `contaminacao.json`/`.md` nas duas (`rodada/contaminacao.py`: Δ Métrica-alvo e Δ hit rate dos
  trades = taxa de acerto das Teses; nomeada − anonimizada; recusa pares incomparáveis). `DesfechoRodada.contaminacao`.
- CLI: `mercado rodada rodar --tipo completa` (sem `--anonimizado`) chama `rodar_par`; `--anonimizado` e
  `--semente`; `status` mostra modo, semente e par. `mercado analista snapshot --anonimizado [--semente N]` grava o
  mapa em `<destino>.anonimizacao.json` (ao lado, nunca dentro).

## Aprendizados
- Context7 indisponível nesta sessão autônoma (sem ferramenta); APIs de polars/pydantic por introspecção/execução.
- `/tmp` lotou (6 GB de `/tmp/pytest-of-didimo` de execuções antigas) e derrubou a captura de saída do Bash: rodar o
  pytest com `--basetemp=<scratchpad>/bt` e apagar depois. A suíte inteira leva ~12 min.
- Falhas pré-existentes (HEAD): 5 testes do Vault real (`VazamentoNaCopia`, pendência `[prd-analista #4]`) e o
  hypothesis `test_propriedade_copia_nao_menciona_nota_oculta` (intermitente: `.origem.json` com a data de um
  Diário).
- O Claude falso casa passos pelo prompt: no anonimizado todo prompt é "Data de decisão: P0.", então os passos da
  anonimizada são consumidos em ordem (`{"quando": {"prompt_contem": "Data de decisão: P0."}}`); os códigos do
  roteiro saem de `Anonimizador.da_base(BaseEm(fim), semente, inicio)` com a semente fixada no pedido.
- `model_copy(update=...)` não valida: passar tuplas nos campos `tuple[...]` da Decisão (lista dá aviso do
  serializador do pydantic).
- Par completo do Treino sintético (2 × 60 Decisões, 121 chamadas do falso) leva ~80 s.

## Arquivos e Superficies Afetadas
- Novos: `src/mercado/snapshot/{anonimizar,rotulos}.py`, `src/mercado/rodada/contaminacao.py`;
  `tests/unit/snapshot/test_snapshot_{anonimizar,vazamento_anonimizado}.py`, `tests/unit/vault/test_vault_sem_casos.py`,
  `tests/integracao/snapshot/test_snapshot_anonimizado_propriedade.py`,
  `tests/integracao/rodada/test_rodada_par_completo.py`.
- Modificados: `snapshot/{resumo,detalhes,opcoes_md,tabelas,formato,gerar,manifesto,vazamento,isolado,__init__}.py`,
  `vault/{temporal,materializar}.py`, `analista/{regras,conversao,chamar,isolada}.py`,
  `rodada/{orquestrador,modelos}.py`, `cli_rodada.py`, `cli_analista.py`; testes ajustados:
  `tests/integracao/rodada/test_rodada_{cli,orquestrador}.py` (o anonimizado não é mais recusado; semente sem
  anonimizado é), `tests/unit/analista/test_analista_conversao.py` (o falso implementa o Protocol novo),
  `tests/integracao/snapshot/{test_snapshot_cli,test_snapshot_base_real}.py` (casos do anonimizado).

## Erros e Correcoes
- `manifesto.json` acusava `data_absoluta` em `"tokens_aprox": 2004`: ano que é valor sozinho (célula de tabela ou
  número de campo JSON) não conta (`vazamento._valor_inteiro`).
- Roteiro do par com o id de Tese errado (o da fixture amostrada): o id da Tese aberta leva a 1ª Data do roteiro.

## Pronto para Proxima Execucao
- Tarefa 7 (relatório/revisor/reuso): `contaminacao.json` (`rodada.contaminacao.Contaminacao`) já existe nas duas
  pastas do par; o `relatorio.md` deve incluí-lo. Rodadas anonimizadas: `decisoes/<D>/decisao.json`/`ordens.jsonl`
  são os **reais**; `anonimizacao.json` é o mapa de D (códigos ↔ reais, referências da escala). Para mostrar ao
  revisor o que o analista viu, use o Snapshot compactado (anonimizado). `--reusar-decisoes` numa anonimizada: o
  caminho da retomada já reaproveita `ordens.jsonl` sem gerar Snapshot.
- Tarefa 8: Rodadas completas reais só depois da v001 e com o par (`mercado rodada rodar --tipo completa`).

## Follow-up Notes
- Os pares rodam em sequência (nomeada, depois anonimizada); o RF-22 permite paralelo: `retomar` da anonimizada
  agendada em outro processo funciona (trava por Rodada), mas `rodar_par` não dispara os dois juntos.
- A coluna "Fech." do Universo no resumo anonimizado é sempre 100.00 (base 100 em D): inofensiva, poderia virar
  "vs MM50".
- `MapaAnonimo.texto` troca qualquer palavra com forma de ticker por `[ativo]` (inclusive siglas raras com essa forma
  que o analista escreva numa Tese).
- `analista decidir` (Decisão isolada) não tem `--anonimizado` (a techspec não pede); só a Rodada e o Snapshot
  isolado têm.
- Perfil identificável: classes da mesma companhia (ex.: ON e PN) aparecem com o mesmo setor e as mesmas razões; o
  par completo mede esse resíduo (risco aceito na techspec).
- `MapaAnonimo.texto` troca todo inteiro solto de 1900 a 2099 por `[data]` (ex.: `"prazo_pregoes": 2000` na Decisão
  recusada da nova tentativa, "2000 ações" numa mensagem): ruído, não vazamento.
- `macro.md`: as referências mensais/trimestrais (IPCA, PIB, desemprego) saem como `P-n` (via `rot.data`), não `M-n`;
  `SERIES_MACRO_DETALHE` sabe quais são mensais, dá para rotear por `rot.mes` depois.
- `retomar` de uma Rodada concluída cujo par foi apagado levanta `RodadaInexistente` em `_contaminacao`; e
  `gravar_contaminacao` escreve na pasta do par sem a trava dele. Casos de borda para a Tarefa 7.

## Correções da review thermo-nuclear da Tarefa 6.0
- **M1 — `snapshot/modo.py`**: o modo virou objeto. `Modo = Nomeado | Anonimizado(anon)` (atributos `anonimizado`,
  `casos`, `sufixo` do id, `semente`; `gerar(d, base, conta, schema, destino) -> SnapshotDeD`) e
  `SnapshotDeD = SnapshotNomeado | SnapshotAnonimizado` (`manifesto`, `rotulo_d`, `escanear(pasta,
  notas_ocultas=)`, `escanear_vault(pasta)`, `gravar_mapa(arquivo) -> Path | None`, `com_mapa(fabrica)`).
  Nomes da review → código: `escanear_snapshot` = `escanear`, `gravar_artefatos` = `gravar_mapa`,
  `desanonimizador()` = `ContextoDeD.desanonimizador()` (em `analista.isolada`, = `snapshot.com_mapa(Desanonimizacao)`:
  `snapshot/` não importa `analista/`). `modo_de(semente, tickers)` é o único lugar que decide o modo.
  `contexto_de_d(..., modo=NOMEADO) -> ContextoDeD(ctx, snapshot, aviso)`; `_Execucao._decidir`, `contexto_de_d`,
  `snapshot_isolado` e `decidir_isolada` sem nenhum if de modo. `ROTULO_D_ANONIMIZADO` mudou para `snapshot.modo`.
- **M3**: `_pregoes_do_split` devolve `(carga_id, pregoes, tickers)` (sempre a lista de Universo do Split, numa
  abertura só de `BaseEm(fim)`); `_Preparo.tickers` + `_Preparo.modo`; `_Preparo.anonimizado(semente)` monta o par
  por `replace` (mesmos Versão, base, pregões, Datas e `Codigo`, por construção). `rodar_par` chama `_preparar` uma
  vez; a guarda `RodadaDivergente` das Datas sumiu. `PedidoRodada.semente_do_modo()` (recusa semente sem anonimizado,
  sorteia se nula). `anonimizar.tickers_de_universo(base, desde)` (o `Anonimizador.da_base` usa).
- **m1**: `_gravar_contaminacao` roda em `_executar` na transição para `concluida` (dentro da trava) e grava **só
  na própria pasta** (`contaminacao.gravar_contaminacao(pasta, c)`; a do par só é lida por `medir`); par sumido,
  ilegível ou incomparável → `rodada.log` + None. `retomar` de concluída só lê (`ler_contaminacao`). No par em
  sequência, o arquivo fica só na anonimizada (testes ajustados; pendência registrada para a Tarefa 7).
- **M4**: `materializar(casos=False)` → `_renderizar(..., datas=False)`: sem `vigencia` nas Regras (revogada fica
  `revogada: true` + `AVISO_REVOGADA_SEM_DATAS`) e sem `consultado_em` nas fontes. O scanner da cópia continua sem
  datas (prosa com leis/anos; ver pendência). Aprendizado: a integridade do Vault (`vault.integridade`) já recusa
  como **crítico** ticker em conceito/setor/moc/licao/regra e ano em conceito/setor/moc/licao (não confere blocos de
  código, URLs nem notas `fonte`/`caso`): por isso o teste de ticker na cópia põe o PETR4 num bloco de código.
- **m8**: `Rotulos` sem booleanos: `modo`, `d_manifesto(d)`, `cabecalho_volume`, `volume(v)`,
  `fundamento_visivel(col)` (anonimizado: fora `COLUNAS_ABSOLUTAS`; `detalhes.FUNDAMENTOS_ABSOLUTOS` e
  `detalhes._volume` removidos), `referencia_mensal(ref)` (m12: nomeado = `f.data`, para não mudar bytes;
  anonimizado = `M-n`; roteado por `detalhes.SERIES_MENSAIS`). **m9**: `Manifesto` valida d nulo ⇔ anonimizado.
- **m10**: isenção de ano só para contagens: `vazamento.COLUNAS_INTEIRAS` (cabeçalhos "Neg. 5p", "Neg. há",
  "Dias corridos", "Séries", "Pregões", "Dias"), `ROTULOS_INTEIROS` (linhas "Dias em aberto (pregões)", "Prazo
  (pregões)" das tabelas "Campo | Valor") e número de campo JSON só no `manifesto.json`. O scanner guarda o
  cabeçalho da tabela corrente. **Se um renderizador ganhar uma coluna de contagem**, acrescente o cabeçalho lá (o
  teste de propriedade acusa). `datas_absolutas_no_texto(texto, isento=)` perdeu o `so_prosa`.
- **m3**: eventos reordenados por (entrega desc, código, protocolo) e vencimentos por (código, vencimento) depois
  da troca. **m4/m5/m7**: inversos em `cached_property`; `_vencimento` sem `objeto`; IBOV em `referencias`
  (`anonimizar.INDICE_IBOV`, Decimal; a chave `ibov` saiu do `anonimizacao.json`). **m6**:
  `Desanonimizacao._preco_real` → `ErroDecisao` ("pequeno demais na escala base 100…") quando o valor vira 0 no
  centavo. **m2**: CLI documenta `--semente` no par. **m14**: desvios de interface na techspec.
- Testes novos: Rodada anonimizada invalidada por ticker na cópia do Vault (`vault/derivativos/delta.md`,
  `ticker_real`) e por denominação no Snapshot (`nome_real`, `ativos/...`); `anonimizacao.json` fora do `ws/` (lista
  do `ws/` tirada na compactação de cada Decisão) e do `snapshot.tar.zst`; zero no centavo; isenções do scanner;
  cópia sem Casos sem vigência/`consultado_em`. Fixture: `rodada_analista.preparar(..., notas_extras)`.
- Flake corrigido: `test_snapshot_anonimizado_sem_ticker_nome_ou_data_real` falhava com D = último pregão (o canário
  CNRY3 negocia depois do fim da base e `_proibidos_da_base` não o vê); a asserção só exige CNRY3 com D < FIM.
- Nomeado conferido de novo byte a byte contra o HEAD (`git worktree`, 9 Snapshots com e sem Conta): idêntico.

## Correções da segunda review thermo-nuclear (8 itens menores)

- **Par em módulo próprio**: `rodada/par.py` (`DesfechoPar`, `rodar_par`; importa `_preparar`, `_criar`,
  `_executar`, `_proximo_diretorio` e `retomar` do orquestrador, numa direção só). A contaminação na transição para
  `concluida` virou `contaminacao.registrar_ao_concluir(pasta, config, runs)` (recebe `runs`, não `Ambiente`), e o
  `_log` do orquestrador virou `modelos.anotar_log(pasta, linha)` (logger `mercado.rodada.modelos`). CLI
  (`cli_rodada`) e testes importam `rodar_par`/`DesfechoPar` de `mercado.rodada.par`. `orquestrador.py`: 884 → 812
  linhas. `monkeypatch.setattr(o, "datas_de_decisao", ...)` continua valendo (o `_preparar` ficou no orquestrador).
- **`_lado` robusto**: `metricas.json` ausente ou fora do formato (`OSError`, `ValidationError`) → `ParIncompativel`,
  e `registrar_ao_concluir` deixa uma linha no `rodada.log` e devolve None (antes a exceção escapava depois do
  `estado.json` já gravado como `concluida`). Teste no fim de `test_anonimizada_agendada_enquanto_a_nomeada_pausa`.
- **Scanner com uma regra de datas tipada**: `escanear`/`escanear_texto(..., datas: RegraDatas)`, com
  `RegraDatas = DatasFuturas(permitidas) | ProibidosAnonimizado` (padrão `SEM_DATAS_PERMITIDAS`). Saíram
  `datas_permitidas=`, `anonimizado=` e o `ValueError` da exclusão mútua (o teste dele foi apagado). O despacho é
  antes do laço (`_LinhasNomeado`, com a seção corrente; `_LinhasAnonimizado`, com o cabeçalho da tabela);
  notas ocultas e canários continuam no laço comum. No nomeado, o caminho do arquivo é varrido com
  `SEM_DATAS_PERMITIDAS`. `SnapshotNomeado.escanear` monta `DatasFuturas(self.conhecidas)`.
- **`PoliticaCopia(casos, datas)`** em `vault.materializar` (`COM_CASOS`, `SEM_CASOS`): `materializar(...,
  copia=)` e `termos_ocultos(..., copia=)`; `_visiveis(casos=)` e `_renderizar(datas=)` recebem cada um o seu campo.
  `Modo.casos` virou `Modo.copia` (ClassVar). `temporal.modelo_visivel_em(casos=)` não mudou (lá é só Casos).
- **Semente**: `snapshot.modo.semente_do_pedido(anonimizado, semente)` + `SementeSemAnonimizado(ValueError)`;
  `PedidoRodada.semente_do_modo` traduz para `RodadaRecusada` (mesma mensagem), e a CLI do Snapshot para saída 2.
- `_Preparo.contagem_inicial` (propriedade) no lugar de `_contagem_inicial`; `detalhes._secao_tecnicos` com
  `rotulo` na compreensão; docstrings de `rodar_par` e do teste do par: contaminação só na Rodada que conclui por
  último.

## Correções da terceira review thermo-nuclear (5 itens menores)

- **API pública de montagem de Rodada no orquestrador**: `_Preparo`/`_preparar`/`_criar`/`_executar`/
  `_proximo_diretorio` viraram `Preparo`/`preparar`/`criar`/`executar`/`proximo_diretorio` (documentados no
  docstring do módulo, parágrafo "API de montagem de Rodada"); `par.py` importa só nomes públicos. Novo
  `orquestrador.RECUSAS` (tupla das recusas de `rodar`/`retomar`); `cli_rodada._RECUSAS = o.RECUSAS` (mesmo objeto:
  o que o par trata como recusa é o que a CLI sai com 2).
- **`rodar_par` não perde a nomeada**: a `retomar` da anonimizada depois da nomeada concluída fica num
  `try/except RECUSAS`; o motivo (`"<Exceção>: <mensagem>"`) vai para o `rodada.log` da anonimizada ("não retomada
  depois da nomeada ... concluída") e para `DesfechoPar.recusa` (campo novo, None por padrão); a anonimizada volta
  como está em disco (agendada). `RodadaDivergente` não entra (é erro, não recusa). Teste
  `test_anonimizada_recusada_depois_da_nomeada_concluida_nao_perde_a_nomeada` (pega a `trava_da_rodada` da
  anonimizada no `ao_decidir` da 1ª Decisão da nomeada, com `ExitStack`: `flock` conflita no mesmo processo porque
  cada `open` é uma descrição de arquivo nova; depois `retomar` conclui o par).
- **CLI**: `_resumo(desfecho)` imprime as linhas de uma Rodada (concluída/pausada/inválida) sem aviso nem saída;
  `_informar(*desfechos)` imprime o `AVISO_SIMULACAO` uma vez (se alguma concluiu), o resumo de cada uma, a
  contaminação da última e sai 1 se alguma não concluiu. `_informar_par` com as duas concluídas mostra nomeada,
  anonimizada e contaminação, nessa ordem; com recusa, imprime "a anonimizada X não foi retomada: ..." (stderr).
  `test_rodar_completa_agenda_o_par_e_mede_a_contaminacao` confere as linhas da nomeada e a ordem; teste novo
  `test_rodar_completa_com_a_anonimizada_recusada_mostra_a_nomeada_concluida` (monkeypatch de `par.retomar`).
- **Scanner: identidade × regra de datas**: `ProibidosAnonimizado(tickers, nomes, datas: DatasAnonimizado =
  DATAS_ABSOLUTAS)`, com `DatasAnonimizado = DatasAbsolutas | SemDatas` (cada uma com `ocorrencias(linha, n,
  arquivo, cabecalho)`; `SEM_DATAS` na cópia do Vault). Saiu o `if self._proibidos.datas` do laço. Cada `RegraDatas`
  tem `linhas(d, arquivo)` e `do_caminho` (`DatasFuturas` → `SEM_DATAS_PERMITIDAS`; `ProibidosAnonimizado` → ele
  mesmo): saíram `_linhas` e os dois `isinstance`. `MapaAnonimo.proibidos(datas=SEM_DATAS)` em
  `SnapshotAnonimizado.escanear_vault`; testes `datas=False` → `datas=SEM_DATAS`.
- `knowledge/.obsidian/` não tocado (gravação do Obsidian): pendência para a etapa de commit e para o usuário.
