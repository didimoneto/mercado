# Mudanças do revisor: diretas para prompt, vault e parâmetros; Proposta para código

O revisor edita direto o prompt do analista, as Lições do vault e os parâmetros de risco (config YAML). Tudo que exige código novo, como campos do Snapshot ou novas regras do motor, vira uma Proposta em `propostas/` e só é implementado com testes depois que o usuário aprova. Revisor totalmente autônomo sobre código foi rejeitado: uma mudança errada no Snapshot pode introduzir lookahead e invalidar todas as Rodadas sem que nenhuma métrica acuse.
