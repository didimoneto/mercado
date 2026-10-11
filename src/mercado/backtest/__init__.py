"""Motor de backtest (PRD `backtest`): determinístico, sem LLM, lê Ordens do disco e dados só pelo `PainelPIT`.

- `splits`: os Splits fixos (ADR 0002) e a trava do Teste;
- `config`: Regras de risco, lote, execução e eventos de `config/backtest.yaml` (editáveis pelo revisor, ADR 0004);
- `painel`: `PainelPIT`, a única fonte de dados do motor, com guarda anti-futuro (ADR 0010);
- `ordens`: o contrato de Ordem v1 (`schemas/ordem.v1.json`) e a leitura de JSONL;
- `conta`: a Conta simulada (caixa, posições, direitos, IR a pagar, prejuízos);
- `risco`: validação e dimensionamento das Ordens pelas Regras de risco;
- `execucao`: preenchimento no leilão de abertura do pregão seguinte, com slippage, participação e custo, e as
  saídas que não vêm de Ordem (gatilho, saída agendada, deslistagem);
- `estruturas`, `risco_opcoes`, `execucao_opcoes`, `exercicio`, `motor_opcoes`: estruturas de opções (pernas e
  cobertura), validação e dimensionamento delas, execução no leilão, vencimento/exercício/liquidação e os passos do
  motor para elas;
- `gatilhos`: stop, alvo (gap, prioridade do stop, objeto ou prêmio) e prazo;
- `eventos`: desdobramento/grupamento/bonificação, direitos e créditos de proventos, deslistagem;
- `motor`: o laço por pregão com a ordem fixa dos 10 passos da techspec, em duas fases (`avancar` no Paper trading);
- `resultado`: o que a Rodada produz (`ResultadoRodada`, patrimônio e posições por pregão, a trilha de eventos);
- `trades`: os trades da Rodada (vida de cada posição) e a qualidade da Tese (MFE/MAE, alvo antes do stop);
- `metricas`: as métricas da Rodada e a Métrica-alvo (Sharpe sobre o CDI, drawdown ≤ 20%, ADR 0003), no contrato
  `Metricas` (`metricas.json`);
- `persistencia`: os artefatos da Rodada em `runs/backtest/<rodada>/`, reprodutíveis byte a byte;
- `relatorio`: a visão do revisor por Split (`relatorio.revisor`, ADR 0002);
- `rodada`: a Rodada de um Split a partir da base (`executar_rodada`) e com os artefatos gravados (`rodar_e_gravar`,
  `rodar_estrategia_e_gravar`);
- `estrategias`: as Estratégias de referência (buy & hold, 100% CDI, momentum, venda coberta, aleatória), que decidem
  Ordens pregão a pregão pelo `PainelPIT` (`config/estrategias.yaml`);
- `sanidade`: as tolerâncias do PRD sobre as estratégias, o registro do resultado e a marca `suspeita` das Rodadas;
- `referencia`: as Rodadas das estratégias e a orquestração da sanidade (com a sensibilidade a custos +50%);
- `estado`: o estado do motor entre pregões (`EstadoMotor`), as fases do pregão (`plano`) e o JSON do estado;
- `avanco`: a Conta simulada persistida do Paper trading, que avança um pregão por vez (`Motor.avancar`, RF-38).
"""
