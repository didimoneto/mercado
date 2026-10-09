# Agentes leem uma cópia filtrada do Vault, em modo restrito

O analista (e o respondedor da avaliação) nunca leem `knowledge/` diretamente. Eles leem uma cópia materializada com as notas visíveis em D, em que links, aliases e embeds de notas ocultas são removidos, e rodam via `claude -p --restricted` com o diretório de trabalho apontando para essa cópia. Instruir o modelo a "ignorar Casos posteriores a D" foi rejeitado: ler o nome de um Caso futuro já é contaminação. Escritas fora da área permitida de cada agente são detectadas pelo git e revertidas.
