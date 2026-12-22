"use strict";
// Exportação do resultado em CSV (padrão Excel pt-BR) dentro de um .zip, gerado no navegador.

// ---------------------------------------------------------------- ZIP sem compressão ("store")
const TABELA_CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) c = TABELA_CRC[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function dataDos(d) {
  const hora = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1);
  const dia = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
  return [hora, dia];
}

function montarZip(arquivos) {  // arquivos: [{nome, texto}]
  const enc = new TextEncoder();
  const [hora, dia] = dataDos(new Date());
  const partes = [], central = [];
  let deslocamento = 0;
  for (const a of arquivos) {
    const nome = enc.encode(a.nome), dados = enc.encode(a.texto), crc = crc32(dados);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true); local.setUint16(4, 20, true); local.setUint16(6, 0x0800, true); // UTF-8
    local.setUint16(10, hora, true); local.setUint16(12, dia, true); local.setUint32(14, crc, true);
    local.setUint32(18, dados.length, true); local.setUint32(22, dados.length, true); local.setUint16(26, nome.length, true);
    partes.push(local, nome, dados);
    const cd = new DataView(new ArrayBuffer(46));
    cd.setUint32(0, 0x02014b50, true); cd.setUint16(4, 20, true); cd.setUint16(6, 20, true); cd.setUint16(8, 0x0800, true);
    cd.setUint16(12, hora, true); cd.setUint16(14, dia, true); cd.setUint32(16, crc, true);
    cd.setUint32(20, dados.length, true); cd.setUint32(24, dados.length, true); cd.setUint16(28, nome.length, true);
    cd.setUint32(42, deslocamento, true);
    central.push(cd, nome);
    deslocamento += 30 + nome.length + dados.length;
  }
  const tamanhoCentral = central.reduce((s, p) => s + p.byteLength, 0);
  const fim = new DataView(new ArrayBuffer(22));
  fim.setUint32(0, 0x06054b50, true); fim.setUint16(8, arquivos.length, true); fim.setUint16(10, arquivos.length, true);
  fim.setUint32(12, tamanhoCentral, true); fim.setUint32(16, deslocamento, true);
  return new Blob([...partes, ...central, fim], { type: "application/zip" });
}

// ---------------------------------------------------------------- CSV pt-BR
const BOM = "﻿";  // para o Excel reconhecer UTF-8
// data de hoje no fuso de quem está usando (toISOString é UTC e já vira o dia às 21h no Brasil)
function dataLocalISO(d = new Date()) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
const num = (x, casas = 6) => x == null || !Number.isFinite(x) ? "" : String(Number(x.toFixed(casas))).replace(".", ",");
const pct = (x) => (x == null ? "" : num(x * 100, 4));
const dataBR = (iso) => iso ? iso.split("-").reverse().join("/") : "";
function celula(v) {
  const t = String(v ?? "");
  return /[;"\n\r]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
}
const csv = (linhas) => BOM + linhas.map((l) => l.map(celula).join(";")).join("\r\n") + "\r\n";

function tabelaPorData(series, valoresDe) {
  const mapas = series.map((s) => new Map(s.datas.map((d, i) => [d, valoresDe(s)[i]])));
  const datas = [...new Set(series.flatMap((s) => s.datas))].sort();
  return datas.map((d) => [dataBR(d), ...mapas.map((m) => (m.has(d) ? num(m.get(d)) : ""))]);
}

function drawdownDe(s) {
  let pico = -Infinity;
  return s.valores.map((v) => { pico = Math.max(pico, v); return (v / pico - 1) * 100; });
}

function arquivosDoResultado(r, contexto) {
  const comp = r.modo === "comparacao";
  const unidade = r.tem_valor ? "R$" : "base 100";
  const nomes = r.series.map((s) => s.nome);
  const arquivos = [];

  if (r.aportes) {
    // com aportes: cota (rentabilidade sem o efeito dos aportes), patrimônio e total aportado
    const comAportado = [...r.series.map((s) => ({ ...s, valores: s.valores })),
      ...r.series.map((s) => ({ ...s, valores: s.patrimonio })),
      { datas: r.aportes.aportado.datas, valores: r.aportes.aportado.valores }];
    arquivos.push({ nome: "series-diarias.csv", texto: csv([
      ["Data", ...nomes.map((n) => `${n} - cota (R$)`), ...nomes.map((n) => `${n} - patrimônio (R$)`), "Total aportado (R$)"],
      ...tabelaPorData(comAportado, (s) => s.valores),
    ]) });
  } else {
    arquivos.push({ nome: "series-diarias.csv", texto: csv([
      ["Data", ...nomes.map((n) => `${n} (${unidade})`)],
      ...tabelaPorData(r.series, (s) => s.valores),
    ]) });
  }

  const comQueda = r.series.filter((s) => s.id !== "CDI" && s.id !== "IPCA");
  arquivos.push({ nome: "drawdown.csv", texto: csv([
    ["Data", ...comQueda.map((s) => `${s.nome} (%)`)],
    ...tabelaPorData(comQueda, drawdownDe),
  ]) });

  arquivos.push({ nome: "metricas.csv", texto: csv([
    ["Série", "Início", "Fim", "Retorno total (%)", "Retorno ao ano (%)", "Retorno real ao ano (%)", "Volatilidade a.a. (%)",
     "Sharpe", "Drawdown máx. (%)", "Data do fundo", "Maior tempo abaixo do pico (dias)", "Pico em", "Recuperado em",
     ...(r.aportes ? ["Total aportado (R$)", "Patrimônio final (R$)", "Lucro (R$)", "TIR a.a. (%)"] : [`Valor final (${unidade})`])],
    ...r.metricas.map((m) => [m.nome, dataBR(m.inicio), dataBR(m.fim), pct(m.retorno_total), pct(m.cagr), pct(m.real_ao_ano),
      pct(m.volatilidade), num(m.sharpe, 4), pct(m.max_drawdown), dataBR(m.data_fundo),
      ...(m.abaixo_do_pico ? [m.abaixo_do_pico.dias, dataBR(m.abaixo_do_pico.inicio), m.abaixo_do_pico.recuperado ? dataBR(m.abaixo_do_pico.fim) : "não recuperado"] : ["", "", ""]),
      ...(r.aportes ? [num(m.total_aportado, 2), num(m.patrimonio_final, 2), num(m.lucro, 2), pct(m.tir)] : [num(m.valor_final, 2)])]),
  ]) });

  const meses = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];
  arquivos.push({ nome: "retornos-mensais.csv", texto: csv([
    ["Série", "Ano", ...meses.map((m) => `${m} (%)`), "Ano (%)"],
    ...r.series.flatMap((s) => (r.mensais[s.id] || []).map((l) => [s.nome, l.ano, ...l.meses.map(pct), pct(l.total)])),
  ]) });

  const janelas = r.janelas_moveis || [];
  if (janelas.length) {
    arquivos.push({ nome: "janelas-moveis.csv", texto: csv([
      ["Janela (anos)", "Série", "Janelas", "Pior ao ano (%)", "Pior: entrada", "Pior: saída", "Mediana ao ano (%)",
       "Melhor ao ano (%)", "Melhor: entrada", "Melhor: saída", "Negativas (%)", "Venceu o CDI (%)"],
      ...janelas.flatMap((j) => r.series.filter((s) => j.resumo[s.id]).map((s) => {
        const l = j.resumo[s.id];
        return [j.anos, s.nome, l.janelas, pct(l.pior), dataBR(l.pior_inicio), dataBR(l.pior_fim), pct(l.mediana),
          pct(l.melhor), dataBR(l.melhor_inicio), dataBR(l.melhor_fim), pct(l.negativas), pct(l.venceu_cdi)];
      })),
    ]) });
  }

  const c = r.correlacao;
  if (c && c.nomes.length >= 2) {
    arquivos.push({ nome: "correlacao.csv", texto: csv([
      ["", ...c.nomes],
      ...c.nomes.map((n, i) => [n, ...c.matriz[i].map((v, j) => (i === j ? "1" : num(v, 4)))]),
    ]) });
  }

  if (comp) {
    arquivos.push({ nome: "composicao.csv", texto: csv([
      ["Carteira", "Ativos e rebalanceamento"],
      ...r.series.filter((s) => s.tipo === "carteira").map((s) => [s.nome, r.composicao[s.id] || ""]),
    ]) });
  } else {
    arquivos.push({ nome: "alocacao.csv", texto: csv([
      ["Ativo", "Peso inicial (%)", "Peso final (%)", "Peso médio (%)", "Parte do risco (%)", "Contribuição para o retorno (p.p.)",
       ...(r.tem_valor ? ["Ganho (R$)"] : []), "Retorno do ativo (%)", "Volatilidade do ativo a.a. (%)"],
      ...r.pesos.map((p) => [p.ticker, pct(p.inicial), pct(p.final), pct(p.medio), pct(p.risco), pct(p.contribuicao),
        ...(r.tem_valor ? [num(p.ganho, 2)] : []), pct(p.retorno_ativo), pct(p.volatilidade)]),
    ]) });
  }

  const linhasSobre = [
    comp ? "Backtest B3 - comparação de carteiras" : "Backtest B3 - resultado do backtest",
    `Exportado em ${new Date().toLocaleString("pt-BR")} (versão ${contexto.versao || "dev"})`,
    "",
    "ATENÇÃO: cálculos apenas simulados, com dados históricos, sem custos, impostos nem lotes.",
    "Não são recomendação de compra ou venda; rentabilidade passada não garante rentabilidade futura.",
    "",
    `Período: ${dataBR(r.periodo.inicio)} a ${dataBR(r.periodo.fim)}`,
    `Unidade das séries: ${unidade}${r.tem_valor ? ` (valor inicial ${r.valor_inicial.toLocaleString("pt-BR", { style: "currency", currency: "BRL" })})` : ""}`,
    ...(r.aportes ? [
      `Aportes: ${r.aportes.quantidade}, total aportado (com o inicial) ${r.aportes.total_aportado.toLocaleString("pt-BR", { style: "currency", currency: "BRL" })}, TIR ${pct(r.aportes.tir)}% a.a.`,
      "Com aportes, as colunas 'cota' e as métricas de retorno, volatilidade, Sharpe e drawdown medem a estratégia",
      "sem o efeito dos aportes (rentabilidade por cotas); 'patrimônio' é o valor em R$ com os aportes;",
      "os comparativos recebem os mesmos aportes nas mesmas datas.",
    ] : []),
    ...(contexto.parametros || []),
    "",
    "Arquivos:",
    "  series-diarias.csv   valor diário de cada curva",
    "  drawdown.csv         queda desde o último pico, em %, de cada curva (sem CDI e IPCA)",
    "  metricas.csv         retorno (nominal e real), volatilidade, Sharpe (sobre o CDI), drawdown e tempo abaixo do pico",
    ...(janelas.length ? ["  janelas-moveis.csv   retorno ao ano de todas as janelas de 1, 2, 3 e 5 anos (resumo)"] : []),
    "  retornos-mensais.csv retorno de cada mês e de cada ano, em %",
    ...(c && c.nomes.length >= 2 ? ["  correlacao.csv       correlação dos retornos diários"] : []),
    comp ? "  composicao.csv       ativos e rebalanceamento de cada carteira" : "  alocacao.csv         pesos, contribuição para o retorno e parte do risco de cada ativo",
    "",
    "Formato: CSV com ';' como separador, vírgula decimal e datas dd/mm/aaaa (abre direto no Excel em português).",
    "Fontes: Yahoo Finance (preços ajustados), B3 (IFIX, IDIV, SMLL), Banco Central (CDI, IPCA).",
  ];
  if (r.avisos.length) linhasSobre.push("", "Avisos da simulação:", ...r.avisos.map((a) => `  - ${a}`));
  if (r.comentario) {
    arquivos.push({ nome: "comentario-ia.txt", texto: BOM + r.comentario.texto.replace(/\n/g, "\r\n")
      + `\r\n\r\n(Gerado por IA - ${r.comentario.modelo} - a partir dos números desta simulação; pode conter erros e não é recomendação de investimento.)\r\n` });
  }
  arquivos.push({ nome: "sobre.txt", texto: BOM + linhasSobre.join("\r\n") + "\r\n" });
  return arquivos;
}

function exportarCSV(r, contexto = {}) {
  const blob = montarZip(arquivosDoResultado(r, contexto));
  const nome = `${r.modo === "comparacao" ? "comparacao" : "backtest"}-b3-${dataLocalISO()}.zip`;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = nome;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
