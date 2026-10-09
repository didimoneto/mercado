# Promoção automática, com guardas contra overfitting da Validação

Por escolha do usuário, a candidata roda a Rodada completa e é promovida sem aprovação manual quando confirma o critério. Para compensar, três guardas: contagem de Versões avaliadas na Validação com Sharpe deflacionado e alerta acima de 30; Teste a cada 5 Promoções, cujo resultado só o usuário vê; pausa automática do Ciclo se o Teste cair mais de 50% frente à Validação ou violar o drawdown. Mudanças de código continuam exigindo aprovação (ADR 0004).
