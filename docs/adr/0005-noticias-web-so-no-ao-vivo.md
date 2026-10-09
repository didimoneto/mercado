# Notícias da web só no modo ao vivo

O backtest e o ao vivo usam os mesmos Eventos da CVM (ponto-no-tempo), mas só o ao vivo lê Notícias da web, porque não existe arquivo histórico gratuito e ponto-no-tempo de notícias. Consequência: o Paper trading não mede exatamente a mesma Versão que foi validada. Por isso o ao vivo roda duas decisões por pregão: a principal, com Notícias, e uma Série sombra sem Notícias, comparável ao backtest.
