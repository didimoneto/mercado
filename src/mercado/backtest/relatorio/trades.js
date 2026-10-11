// Tabela de trades do dashboard da Rodada (`relatorio.dashboard.secao_trades`): lê os dados de
// script JSON "trades-dados" ({colunas, linhas, por_pagina}) e monta busca (Tese, ativo),
// filtros (motivo, instrumento, situação), ordenação por coluna e paginação. Os dados entram por textContent, nunca
// como HTML. Arquivo estático (sem template): embutido como está em cada dashboard.
(function () {
  const dados = JSON.parse(document.getElementById("trades-dados").textContent);
  const POR_PAGINA = dados.por_pagina;
  const colunas = dados.colunas;
  const linhas = dados.linhas;
  const indice = Object.fromEntries(colunas.map((c, i) => [c.campo, i]));
  const tabela = document.getElementById("trades-tabela");
  const corpo = tabela.querySelector("tbody");
  const busca = document.getElementById("trades-busca");
  const motivo = document.getElementById("trades-motivo");
  const instrumento = document.getElementById("trades-instrumento");
  const situacao = document.getElementById("trades-situacao");
  const anterior = document.getElementById("trades-anterior");
  const proxima = document.getElementById("trades-proxima");
  const info = document.getElementById("trades-info");
  const numerico = (tipo) => tipo === "dinheiro" || tipo === "pct" || tipo === "int";
  const fmt = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  function formatar(v, tipo) {
    if (v === null) return "—";
    if (tipo === "dinheiro") return (Number(v) < 0 ? "-" : "") + "R$ " + fmt.format(Math.abs(Number(v)));
    if (tipo === "pct") return fmt.format(v * 100) + "%";
    if (tipo === "int") return Number(v).toLocaleString("pt-BR");
    return String(v);
  }
  let pagina = 0, ordem = null, crescente = true, filtradas = linhas;
  const cabecalho = tabela.querySelector("thead tr");
  colunas.forEach((c, i) => {
    const th = document.createElement("th");
    th.textContent = c.rotulo;
    th.className = "ordenavel";
    th.title = "Ordenar";
    th.addEventListener("click", () => {
      crescente = ordem === i ? !crescente : true;
      ordem = i;
      aplicar(false);
    });
    cabecalho.appendChild(th);
  });
  function comparar(a, b) {
    const x = a[ordem], y = b[ordem];
    if (x === y) return 0;
    if (x === null) return 1;
    if (y === null) return -1;
    const r = numerico(colunas[ordem].tipo) ? Number(x) - Number(y) : String(x).localeCompare(String(y));
    return crescente ? r : -r;
  }
  function aplicar(voltarAoInicio) {
    const termo = busca.value.trim().toLowerCase();
    filtradas = linhas.filter((l) =>
      (!termo || [l[indice.id_tese], l[indice.ativo], l[indice.tese]].some(
        (v) => v !== null && String(v).toLowerCase().includes(termo))) &&
      (!motivo.value || l[indice.motivo_saida] === motivo.value) &&
      (!instrumento.value || l[indice.instrumento] === instrumento.value) &&
      (!situacao.value || l[indice.situacao] === situacao.value));
    if (ordem !== null) filtradas = filtradas.slice().sort(comparar);
    if (voltarAoInicio) pagina = 0;
    desenhar();
  }
  function desenhar() {
    const paginas = Math.max(1, Math.ceil(filtradas.length / POR_PAGINA));
    pagina = Math.min(pagina, paginas - 1);
    corpo.replaceChildren();
    const inicio = pagina * POR_PAGINA;
    for (const l of filtradas.slice(inicio, inicio + POR_PAGINA)) {
      const tr = document.createElement("tr");
      colunas.forEach((c, i) => {
        const td = document.createElement("td");
        td.textContent = formatar(l[i], c.tipo);
        if (numerico(c.tipo)) td.className = "num";
        tr.appendChild(td);
      });
      corpo.appendChild(tr);
    }
    if (!filtradas.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = colunas.length;
      td.className = "vazio";
      td.textContent = "Nenhum trade com estes filtros.";
      tr.appendChild(td);
      corpo.appendChild(tr);
    }
    const fim = Math.min(inicio + POR_PAGINA, filtradas.length);
    info.textContent = filtradas.length
      ? (inicio + 1) + "–" + fim + " de " + filtradas.length + " (página " + (pagina + 1) + " de " + paginas + ")"
      : "0 de 0";
    anterior.disabled = pagina === 0;
    proxima.disabled = pagina >= paginas - 1;
  }
  anterior.addEventListener("click", () => { pagina -= 1; desenhar(); });
  proxima.addEventListener("click", () => { pagina += 1; desenhar(); });
  for (const el of [busca, motivo, instrumento, situacao]) el.addEventListener("input", () => aplicar(true));
  aplicar(true);
})();
