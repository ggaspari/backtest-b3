"use strict";
// "Baixar PDF": gera o relatório em PDF no navegador (jsPDF + autotable), colorido ou P&B,
// sem depender da impressora instalada (no iOS, impressora monocromática deixava tudo cinza).

const LIBS_PDF = [
  "vendor/jspdf-2.5.2.umd.min.js",
  "vendor/jspdf-autotable-3.8.4.min.js",
];
let libsPdfCarregadas = null;

function carregarScript(url) {
  return new Promise((ok, falha) => {
    const s = document.createElement("script");
    s.src = url; s.onload = ok; s.onerror = () => falha(new Error(`não foi possível carregar ${url}`));
    document.head.append(s);
  });
}
function carregarLibsPdf() {
  libsPdfCarregadas ??= LIBS_PDF.reduce((p, u) => p.then(() => carregarScript(u)), Promise.resolve());
  return libsPdfCarregadas;
}

// as fontes padrão do PDF (Helvetica) só têm Latin-1: troca o que ficaria em branco
const latin1 = (t) => String(t ?? "").replace(/≈/g, "~").replace(/[−–—]/g, "-").replace(/×/g, "x")
  .replace(/[“”]/g, '"').replace(/[‘’]/g, "'").replace(/[^\x00-\xff]/g, "?");

function hexParaRgb(h) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(h).trim());
  if (!m) return [0, 0, 0];
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
const misturar = (a, b, t) => a.map((x, i) => Math.round(x + (b[i] - x) * t));
// mesma escala divergente da tela: vermelho < 0 < azul, cinza claro no zero
function fundoRetorno(v, limite, pb) {
  if (v == null) return null;
  if (pb) return v < 0 ? [220, 220, 220] : null;
  const t = Math.min(Math.abs(v) / limite, 1);
  const polo = hexParaRgb(cssVar(v < 0 ? "--div-neg" : "--div-pos"));
  return misturar(hexParaRgb(cssVar("--div-mid")), polo, t);
}

function desenharSimboloPDF(doc, simbolo, cx, cy, r) {
  const poli = (pts) => {
    const abs = pts.map(([px, py]) => [cx + px * r, cy + py * r]);
    doc.lines(abs.slice(1).map(([px, py], i) => [px - abs[i][0], py - abs[i][1]]), abs[0][0], abs[0][1], [1, 1], "F", true);
  };
  switch (simbolo) {
    case "circle": doc.circle(cx, cy, r, "F"); break;
    case "square": doc.rect(cx - r, cy - r, 2 * r, 2 * r, "F"); break;
    case "triangle-up": poli([[0, -1.1], [1.1, 0.9], [-1.1, 0.9]]); break;
    case "triangle-down": poli([[0, 1.1], [1.1, -0.9], [-1.1, -0.9]]); break;
    case "diamond": poli([[0, -1.3], [1.3, 0], [0, 1.3], [-1.3, 0]]); break;
    case "star": poli([0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((k) => { const a = -Math.PI / 2 + k * Math.PI / 5, rr = k % 2 ? 0.5 : 1.3; return [Math.cos(a) * rr, Math.sin(a) * rr]; })); break;
    case "cross": doc.setLineWidth(0.4); doc.line(cx - r, cy, cx + r, cy); doc.line(cx, cy - r, cx, cy + r); break;
    default: doc.setLineWidth(0.4); doc.line(cx - r, cy - r, cx + r, cy + r); doc.line(cx + r, cy - r, cx - r, cy + r);
  }
}

function desenharAmostra(doc, id, x, y) {
  const e = estiloLinha(id);
  const cor = hexParaRgb(e.color.startsWith("#") ? e.color : cssVar("--text-muted"));
  const m = marcador(id);
  if (m) {
    doc.setDrawColor(...cor); doc.setFillColor(...cor); doc.setLineWidth(0.35);
    doc.line(x, y, x + 7, y);
    desenharSimboloPDF(doc, m.symbol, x + 3.5, y, 0.9);
  } else {
    doc.setFillColor(...cor); doc.rect(x, y - 1.3, 2.6, 2.6, "F");
  }
}

async function gerarPDF(r, pb) {
  await carregarLibsPdf();
  prepararImpressao(pb ? "pb" : "cor");  // tema claro, estilos P&B e gráfico na largura da folha
  try {
    const gd = document.getElementById("grafico");
    const img = await Plotly.toImage(gd, { format: "png", width: 690, height: 560, scale: 2.5 });
    const { jsPDF } = window.jspdf;
    const doc = new jsPDF({ unit: "mm", format: "a4" });
    const M = 12, L = 210 - 2 * M;
    let y = M;
    const texto = (t, { tam = 9, negrito = false, cor = [11, 11, 11], recuo = 0, espaco = 1.2 } = {}) => {
      doc.setFont("helvetica", negrito ? "bold" : "normal"); doc.setFontSize(tam); doc.setTextColor(...cor);
      const linhas = doc.splitTextToSize(latin1(t), L - recuo);
      if (y + linhas.length * tam * 0.42 > 297 - M - 8) { doc.addPage(); y = M; }
      doc.text(linhas, M + recuo, y + tam * 0.35);
      y += linhas.length * tam * 0.42 + espaco;
    };
    const cinza = [82, 81, 78];

    // cabeçalho
    texto("Backtest de carteira B3", { tam: 16, negrito: true, espaco: 1.5 });
    texto($("relatorio-meta").textContent, { tam: 8.5, cor: cinza, espaco: 2 });
    texto("Cálculos apenas simulados, com dados históricos, sem custos, impostos nem lotes. Não são recomendação "
      + "de compra ou venda; rentabilidade passada não garante rentabilidade futura.", { tam: 8.5, negrito: true, espaco: 2 });
    for (const p of parametrosDoPedido(ultimoPedido)) texto(`- ${p.trim().replace(/^- /, "")}`, { tam: 8.5, recuo: 2, espaco: 0.6 });
    y += 1.5;
    if (r.aportes) texto($("resumo-aportes").textContent.replace(/\s+/g, " ").trim(), { tam: 8.5, espaco: 1.5 });
    for (const a of r.avisos) texto(`Aviso: ${a}`, { tam: 7.5, cor: cinza, espaco: 0.8 });

    // gráfico
    const altura = L * 560 / 690;
    if (y + altura > 297 - M - 8) { doc.addPage(); y = M; }
    doc.addImage(img, "PNG", M, y, L, altura, undefined, "FAST");
    y += altura + 4;

    const estiloTabela = {
      theme: "plain", margin: { left: M, right: M, bottom: M + 6 },
      styles: { font: "helvetica", fontSize: 7.5, cellPadding: 1.2, textColor: [11, 11, 11], lineColor: [217, 216, 211] },
      headStyles: { fontStyle: "bold", textColor: [82, 81, 78], lineWidth: { bottom: 0.2 } },
      bodyStyles: { lineWidth: { bottom: 0.1 } },
    };
    const titulo = (t) => {
      if (y > 297 - M - 30) { doc.addPage(); y = M; }
      texto(t, { tam: 11, negrito: true, espaco: 1 });
    };
    const depois = () => { y = doc.lastAutoTable.finalY + 5; };
    // no autotable o columnStyles só vale para o corpo: alinha o cabeçalho junto
    const alinharCabecalho = (colunas) => (d) => { if (d.section === "head" && colunas.includes(d.column.index)) d.cell.styles.halign = "right"; };

    // métricas (com a amostra de cor/tracejado de cada série)
    titulo("Métricas");
    const comAportes = !!r.aportes;
    const cab = ["", "Retorno total", "Ao ano", "Real a.a.", "Volatilidade a.a.", "Sharpe", "Drawdown máx.", "Abaixo do pico",
      ...(comAportes ? ["Aportado", "Patrimônio final", "Lucro", "TIR a.a."] : r.tem_valor ? ["Valor final"] : [])];
    doc.autoTable({
      ...estiloTabela, startY: y, head: [cab.map(latin1)],
      // com aportes são 12 colunas: letra e margens menores para cada série caber numa linha
      styles: { ...estiloTabela.styles, ...(comAportes ? { fontSize: 6.5, cellPadding: { top: 1.1, bottom: 1.1, left: 0.6, right: 0.6 } } : {}) },
      body: r.metricas.map((m) => [m.nome, fmtPct(m.retorno_total), fmtPct(m.cagr, 2), fmtPct(m.real_ao_ano, 2), fmtPct(m.volatilidade),
        fmtNum(m.sharpe), fmtPct(m.max_drawdown), fmtDuracao(m.abaixo_do_pico),
        ...(comAportes ? [fmtReais(m.total_aportado), fmtReais(m.patrimonio_final), fmtReais(m.lucro), fmtPct(m.tir, 2)]
          : r.tem_valor ? [fmtReais(m.valor_final)] : [])].map(latin1)),
      columnStyles: Object.fromEntries(cab.map((_, i) => [i, i ? { halign: "right", ...(i === 7 ? { minCellWidth: comAportes ? 11 : 14 } : {}) } : { cellPadding: { left: 9.5, top: 1.2, bottom: 1.2, right: 1.2 } }])),
      didParseCell: alinharCabecalho(cab.map((_, i) => i).slice(1)),
      didDrawCell: (d) => { if (d.section === "body" && d.column.index === 0) desenharAmostra(doc, r.metricas[d.row.index].id, d.cell.x + 1, d.cell.y + d.cell.height / 2); },
    });
    depois();
    texto("Período: " + `${fmtData(r.periodo.inicio)} a ${fmtData(r.periodo.fim)}. Sharpe = excesso de retorno sobre o CDI ÷ volatilidade, `
      + "anualizados (252 pregões). Drawdown = queda desde o último pico. Real = ao ano, descontada a inflação média do IPCA já publicado. "
      + `Abaixo do pico = maior tempo entre um pico e a volta a ele${$("nota-pico").hidden ? "" : "; * ainda não tinha voltado no fim do período"}.`, { tam: 7, cor: cinza, espaco: 3 });

    // comentário por IA, se foi gerado
    if (r.comentario) {
      titulo("Análise (gerada por IA)");
      for (const par of r.comentario.texto.split(/\n\s*\n/)) texto(par, { tam: 8.5, espaco: 1.5 });
      texto(`Gerado por IA (${r.comentario.modelo}) a partir dos números desta simulação; pode conter erros e não é `
        + "recomendação de investimento.", { tam: 7, cor: cinza, espaco: 3 });
    }

    // janelas móveis: todas as durações, só as carteiras
    const linhasJ = linhasJanelasRelatorio(r);
    if (linhasJ.length) {
      titulo("Janelas móveis");
      const cabJ = ["", "Venceu o CDI", "Pior", "Mediana", "Melhor", "Negativas", "Janelas"];
      doc.autoTable({
        ...estiloTabela, startY: y, head: [cabJ], body: linhasJ.map((l) => [l.nome, ...celulasJanela(l)].map(latin1)),
        columnStyles: Object.fromEntries(cabJ.map((_, i) => [i, i ? { halign: "right" } : { cellPadding: { left: 9.5, top: 1.2, bottom: 1.2, right: 1.2 } }])),
        didParseCell: alinharCabecalho([1, 2, 3, 4, 5, 6]),
        didDrawCell: (d) => { if (d.section === "body" && d.column.index === 0) desenharAmostra(doc, linhasJ[d.row.index].id, d.cell.x + 1, d.cell.y + d.cell.height / 2); },
      });
      depois();
      texto(notaJanelas(r), { tam: 7, cor: cinza, espaco: 3 });
    }

    // retornos mensais: uma tabela por carteira (no papel não dá para trocar a série)
    const meses = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];
    const comMensais = seriesMensaisImpressao(r);
    comMensais.forEach((serie, n) => {
      const linhas = r.mensais[serie.id];
      titulo(`Retornos mensais - ${serie.nome}`);
      doc.autoTable({
        ...estiloTabela, startY: y, head: [["Ano", ...meses, "Ano"]],
        body: linhas.map((l) => [String(l.ano), ...l.meses.map((v) => (v == null ? "·" : fmtPct(v))), fmtPct(l.total)]),
        styles: { ...estiloTabela.styles, fontSize: 6.5, halign: "center", cellPadding: 0.9 },
        columnStyles: { 0: { fontStyle: "bold", halign: "left" }, 13: { fontStyle: "bold" } },
        rowPageBreak: "avoid",
        didParseCell: (d) => {
          if (d.section !== "body" || d.column.index === 0) return;
          const l = linhas[d.row.index];
          const v = d.column.index === 13 ? l.total : l.meses[d.column.index - 1];
          const f = fundoRetorno(v, d.column.index === 13 ? 0.3 : 0.08, pb);
          if (f) d.cell.styles.fillColor = f;
          if (!pb && v != null && Math.min(Math.abs(v) / (d.column.index === 13 ? 0.3 : 0.08), 1) > 0.8) d.cell.styles.textColor = [255, 255, 255];
        },
      });
      depois();
      if (n === comMensais.length - 1) {
        texto(pb ? "Células com fundo cinza: meses (ou anos) negativos." : "Cor mais forte = mais distante de zero (satura em ±8% ao mês e ±30% ao ano).",
          { tam: 7, cor: cinza, espaco: 3 });
      }
    });

    // correlação
    const c = r.correlacao;
    const incluir = $("corr-cmp").checked;
    const idx = c ? c.nomes.map((_, i) => i).filter((i) => incluir || c.ativos.includes(c.nomes[i])) : [];
    if (idx.length >= 2) {
      titulo(r.modo === "comparacao" ? "Correlação entre carteiras" : "Correlação entre ativos");
      doc.autoTable({
        ...estiloTabela, startY: y, tableWidth: "wrap", head: [["", ...idx.map((j) => latin1(c.nomes[j]))]],
        body: idx.map((i) => [latin1(c.nomes[i]), ...idx.map((j) => (i === j ? "1,00" : c.matriz[i][j] == null ? "-" : fmtNum(c.matriz[i][j])))]),
        styles: { ...estiloTabela.styles, halign: "center" },
        columnStyles: { 0: { fontStyle: "bold", halign: "left" } },
        didParseCell: (d) => {
          if (pb || d.section !== "body" || d.column.index === 0) return;
          const i = idx[d.row.index], j = idx[d.column.index - 1];
          if (i === j || c.matriz[i][j] == null) return;
          d.cell.styles.fillColor = fundoRetorno(c.matriz[i][j], 1, false);
        },
      });
      depois();
    }

    // alocação ou composição
    if (r.modo === "comparacao") {
      titulo("Composição");
      const cart = r.series.filter((s) => s.tipo === "carteira");
      doc.autoTable({
        ...estiloTabela, startY: y, head: [["Carteira", "Ativos e rebalanceamento"]],
        body: cart.map((s) => [latin1(s.nome), latin1(r.composicao[s.id] || "")]),
        columnStyles: { 0: { cellPadding: { left: 9.5, top: 1.2, bottom: 1.2, right: 1.2 } } },
        didDrawCell: (d) => { if (d.section === "body" && d.column.index === 0) desenharAmostra(doc, cart[d.row.index].id, d.cell.x + 1, d.cell.y + d.cell.height / 2); },
      });
    } else {
      titulo("Alocação e contribuição");
      const frase = fraseContribuicao(r);
      if (frase) texto(frase, { tam: 8.5, espaco: 1 });
      const cabC = ["Ativo", "Peso médio", "Parte do risco", "Contribuição", ...(r.tem_valor ? ["Ganho"] : []), "Retorno do ativo", "Volatilidade a.a.", "Peso inicial", "Peso final"];
      const colunasC = cabC.map((_, i) => i).slice(1);
      doc.autoTable({
        ...estiloTabela, startY: y, head: [cabC],
        body: [...r.pesos, ...(r.pesos.length > 1 ? [totalContribuicao(r)] : [])].map((p) => [p.ticker, ...celulasContribuicao(p, r.tem_valor)].map(latin1)),
        columnStyles: Object.fromEntries(colunasC.map((i) => [i, { halign: "right" }])),
        didParseCell: (d) => { alinharCabecalho(colunasC)(d); if (d.section === "body" && d.row.index === r.pesos.length) d.cell.styles.fontStyle = "bold"; },
      });
      depois();
      texto("Contribuição = quanto do retorno total veio do ativo, em pontos percentuais. Parte do risco = fatia da variação diária da carteira "
        + "que vem do ativo; negativa quando ele costuma compensar os outros.", { tam: 7, cor: cinza });
    }

    // rodapé em todas as páginas
    const total = doc.getNumberOfPages();
    for (let i = 1; i <= total; i++) {
      doc.setPage(i); doc.setFont("helvetica", "normal"); doc.setFontSize(7); doc.setTextColor(...cinza);
      doc.text(latin1("Simulação teórica: frações de ação permitidas, sem custos nem impostos; JCP pelo valor bruto. "
        + "Fontes: Yahoo Finance, B3, Banco Central."), M, 297 - M + 2);
      doc.text(`${i}/${total}`, 210 - M, 297 - M + 2, { align: "right" });
    }
    return doc;
  } finally {
    restaurarDepoisDeImprimir();
  }
}

async function baixarPDF() {
  const r = ultimoResultado;
  if (!r) return;
  const bt = $("bt-pdf"), aviso = $("pdf-pronto");
  bt.disabled = true; bt.textContent = "Gerando PDF…"; aviso.hidden = true;
  try {
    const pb = $("imprimir-pb").checked;
    const doc = await gerarPDF(r, pb);
    const nome = `${r.modo === "comparacao" ? "comparacao" : "backtest"}-b3-${dataLocalISO()}${pb ? "-pb" : ""}.pdf`;
    const blob = doc.output("blob");
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = nome; document.body.append(a); a.click(); a.remove();
    // se o navegador barrar o download automático (iOS), o link abaixo funciona com um toque
    aviso.href = url; aviso.download = nome; aviso.hidden = false;
    setTimeout(() => { aviso.hidden = true; URL.revokeObjectURL(url); }, 120000);
  } catch (e) {
    $("erro-pdf").textContent = `Não foi possível gerar o PDF: ${e.message}`;
  } finally {
    bt.disabled = false; bt.textContent = "Baixar PDF";
  }
}
