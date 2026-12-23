"use strict";

// cor fixa por entidade (nunca pela posição): a cor de cada linha não muda ao ligar/desligar outras
const COR = { carteira: 1, carteira_bh: 7, IBOV: 2, CDI: 3, IFIX: 4, IDIV: 5, SMLL: 6, IPCA: 8,
  c0: 1, c1: 2, c2: 3, c3: 4, c4: 5 };  // c0..c4: carteiras na comparação
// na comparação, os comparativos viram contexto: linhas cinza, cada uma com um símbolo (▲ ■ ◆…)
const COMPARATIVOS_IDS = new Set(["IBOV", "CDI", "IPCA", "IFIX", "IDIV", "SMLL"]);
const SIMBOLOS_CONTEXTO = ["triangle-up", "square", "diamond", "circle", "x", "cross"];
const MAX_COMPARADAS = 5;
const TRACO = { carteira_bh: "dash", IPCA: "dot" };
const ROTULO_CURTO = { carteira: "Carteira", carteira_bh: "Sem rebal." };
const PADRAO = { modo: "peso", ativos: [{ ticker: "", peso: "", valor: "" }], comparativos: ["IBOV", "CDI"], rebal: "nenhum" };
const CHAVE_LS = "backtest-b3:v1";

const $ = (id) => document.getElementById(id);
const fmtPct = (x, casas = 1) => x == null ? "—" : (x * 100).toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas }) + "%";
const fmtNum = (x, casas = 2) => x == null ? "—" : (Math.abs(x) < 0.5 * 10 ** -casas ? 0 : x).toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });
const fmtReais = (x) => x == null ? "—" : x.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const fmtReaisCurto = (x) => x.toLocaleString("pt-BR", { style: "currency", currency: "BRL", notation: "compact", maximumFractionDigits: 1 });
const fmtData = (s) => s ? s.split("-").reverse().join("/") : "";
const cssVar = (nome) => getComputedStyle(document.querySelector(".viz-root")).getPropertyValue(nome).trim();
const corDe = (id) => cssVar(`--series-${COR[id] || 1}`);
const emComparacao = () => ultimoResultado?.modo === "comparacao";
const ehContexto = (id) => emComparacao() && COMPARATIVOS_IDS.has(id);
const corSerie = (id) => ehContexto(id) ? cssVar("--text-muted") : corDe(id);
const tracoSerie = (id) => (ehContexto(id) ? "solid" : (TRACO[id] || "solid"));

// ---------- impressão: null (tela), "cor" ou "pb"
let impressao = null;
// P&B: linhas contínuas em preto/cinza, cada série com um símbolo repetido ao longo da linha.
// (Tracejados em todas as linhas deixavam a impressão pesada demais para o iOS, que devolvia
// páginas em branco; símbolos esparsos são leves e se distinguem melhor no papel.)
const SIMBOLOS_PB = ["circle", "square", "triangle-up", "diamond", "x", "cross", "star", "triangle-down"];
const CINZAS_PB = ["#000000", "#4d4d4d", "#808080"];
const DASHARRAY = { solid: "", dash: "6,3", dot: "1.5,2.5", dashdot: "6,3,1.5,3", longdash: "10,4",
  longdashdot: "10,4,1.5,4", "5px,2px,1px,2px": "5,2,1,2", "4px,2px": "4,2" };
function indiceSerie(id) {
  const i = (ultimoResultado?.series || []).findIndex((s) => s.id === id);
  return i < 0 ? 0 : i;
}
function estiloLinha(id) {
  if (impressao === "pb") {
    const i = indiceSerie(id);
    const carteira = ultimoResultado.series[i]?.tipo === "carteira";
    return { color: CINZAS_PB[i % CINZAS_PB.length], dash: "solid", width: carteira ? 2 : 1.4 };
  }
  return { color: corSerie(id), dash: tracoSerie(id), width: ehContexto(id) ? 1.5 : (id === "carteira" ? 2.5 : 2) };
}
function marcadorPB(id, painelPrincipal = true) {
  const i = indiceSerie(id);
  const cor = CINZAS_PB[i % CINZAS_PB.length];
  return { symbol: SIMBOLOS_PB[i % SIMBOLOS_PB.length], size: painelPrincipal ? 7 : 5, color: cor,
    maxdisplayed: painelPrincipal ? 14 : 10, line: { color: cor, width: 1 } };
}
// símbolo da série, ou null se ela é uma linha simples: todas no P&B; na tela, só os comparativos
// da comparação (cinza, um símbolo para cada)
function marcador(id, painelPrincipal = true) {
  if (impressao === "pb") return marcadorPB(id, painelPrincipal);
  if (!ehContexto(id)) return null;
  const k = (ultimoResultado?.series || []).filter((s) => ehContexto(s.id)).findIndex((s) => s.id === id);
  const cor = corSerie(id);
  return { symbol: SIMBOLOS_CONTEXTO[Math.max(k, 0) % SIMBOLOS_CONTEXTO.length], size: painelPrincipal ? 6 : 4, color: cor,
    maxdisplayed: painelPrincipal ? 14 : 10, line: { color: cor, width: 1 } };
}
// desenho do símbolo em SVG (para as tabelas), centrado em (cx, cy)
function simboloSVG(simbolo, cx, cy, r, cor) {
  const p = (pts) => `<polygon points="${pts.map(([x, y]) => `${(cx + x * r).toFixed(1)},${(cy + y * r).toFixed(1)}`).join(" ")}" fill="${cor}"/>`;
  switch (simbolo) {
    case "circle": return `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${cor}"/>`;
    case "square": return p([[-1, -1], [1, -1], [1, 1], [-1, 1]]);
    case "triangle-up": return p([[0, -1.1], [1.1, 0.9], [-1.1, 0.9]]);
    case "triangle-down": return p([[0, 1.1], [1.1, -0.9], [-1.1, -0.9]]);
    case "diamond": return p([[0, -1.3], [1.3, 0], [0, 1.3], [-1.3, 0]]);
    case "star": return p([0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((k) => { const a = -Math.PI / 2 + k * Math.PI / 5, rr = k % 2 ? 0.5 : 1.3; return [Math.cos(a) * rr, Math.sin(a) * rr]; }));
    case "cross": return `<path d="M${cx - r} ${cy}H${cx + r}M${cx} ${cy - r}V${cy + r}" stroke="${cor}" stroke-width="2"/>`;
    default: return `<path d="M${cx - r} ${cy - r}L${cx + r} ${cy + r}M${cx + r} ${cy - r}L${cx - r} ${cy + r}" stroke="${cor}" stroke-width="2"/>`;  // x
  }
}
// amostra da série nas tabelas: quadrado colorido na tela; traço com o tracejado no P&B
function chipHTML(id) {
  const m = marcador(id);
  if (!m) return `<span class="chip" style="background:${corSerie(id)}"></span>`;
  const e = estiloLinha(id);
  return `<svg class="chip-linha" width="26" height="10" aria-hidden="true"><line x1="0" y1="5" x2="26" y2="5" stroke="${e.color}" stroke-width="1.5"/>${simboloSVG(m.symbol, 13, 5, 3.2, m.color)}</svg>`;
}

let estado = carregar();
let janelaMax = null;
let ultimoResultado = null;
let ultimoPedido = null;  // parâmetros da última simulação, para o sobre.txt da exportação
let versaoApp = "dev";
const validacoes = {}; // ticker -> {ok, inicio, ...}

function carregar() {
  try { return { ...PADRAO, ...JSON.parse(localStorage.getItem(CHAVE_LS)) }; } catch { return structuredClone(PADRAO); }
}
function salvar() { localStorage.setItem(CHAVE_LS, JSON.stringify(estado)); }

async function api(caminho, corpo, segundos = 90, metodo = null) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), segundos * 1000);
  let r;
  try {
    const opcoes = { signal: ctl.signal, method: metodo || (corpo ? "POST" : "GET") };
    if (corpo) { opcoes.headers = { "Content-Type": "application/json" }; opcoes.body = JSON.stringify(corpo); }
    r = await fetch(caminho, opcoes);
  } catch (e) {
    throw new Error(e.name === "AbortError" ? "tempo esgotado; tente de novo" : "sem conexão com o servidor");
  } finally { clearTimeout(timer); }
  const dados = r.status === 204 ? {} : await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = dados.detail;
    throw new Error(typeof d === "string" ? d : Array.isArray(d) ? d.map((e) => e.msg).join("; ") : `Erro ${r.status}`);
  }
  return dados;
}

// ------------------------------------------------------------------ carteira
function desenharAtivos() {
  const tb = $("tb-ativos");
  tb.innerHTML = "";
  estado.ativos.forEach((a, i) => {
    const tr = document.createElement("tr");
    const campo = estado.modo === "peso" ? "peso" : "valor";
    tr.innerHTML = `
      <td><input type="text" value="${escapar(a.ticker)}" placeholder="PETR4" aria-label="Ticker"></td>
      <td class="num"><input type="number" min="0" step="${campo === "peso" ? "0.1" : "100"}" value="${escapar(a[campo] ?? "")}" aria-label="${campo === "peso" ? "Peso %" : "Aporte R$"}"></td>
      <td class="num so-valor peso-calc"></td>
      <td><span class="status"></span></td>
      <td><button type="button" class="remover" title="remover" aria-label="remover">×</button></td>`;
    const [inTicker, inValor] = tr.querySelectorAll("input");
    inTicker.addEventListener("change", () => {
      const novo = inTicker.value.trim().toUpperCase().replace(/\.SA$/, "");
      if (novo !== a.ticker) delete a.substituto;  // o substituto era do ativo anterior
      a.ticker = novo;
      inTicker.value = a.ticker;
      salvar(); validarTicker(a.ticker, tr); atualizarJanela();
    });
    inValor.addEventListener("input", () => { a[campo] = inValor.value; salvar(); atualizarSoma(); });
    tr.querySelector(".remover").addEventListener("click", () => {
      estado.ativos.splice(i, 1);
      if (!estado.ativos.length) estado.ativos.push({ ticker: "", peso: "", valor: "" });
      salvar(); desenharAtivos(); atualizarJanela();
    });
    tb.appendChild(tr);
    if (a.ticker) mostrarValidacao(a.ticker, tr);
  });
  atualizarSoma();
}

function atualizarSoma() {
  const nums = estado.ativos.map((a) => parseFloat(estado.modo === "peso" ? a.peso : a.valor) || 0);
  const soma = nums.reduce((s, x) => s + x, 0);
  const el = $("soma");
  if (estado.modo === "peso") {
    el.textContent = `Σ ${fmtNum(soma, 1)}%`;
    el.classList.toggle("ruim", Math.abs(soma - 100) > 0.01);
  } else {
    el.textContent = `Σ ${fmtReais(soma)}`;
    el.classList.remove("ruim");
    document.querySelectorAll(".peso-calc").forEach((td, i) => { td.textContent = soma > 0 ? fmtPct(nums[i] / soma) : "—"; });
  }
}

async function validarTicker(ticker, tr) {
  if (!ticker) { tr.querySelector(".status").textContent = ""; return; }
  const st = tr.querySelector(".status");
  st.className = "status"; st.textContent = "verificando…";
  try { validacoes[ticker] = await api(`/api/validar?ticker=${encodeURIComponent(ticker)}`); }
  catch (e) { validacoes[ticker] = { ok: false, erro: e.message }; }
  mostrarValidacao(ticker, tr);
}

function mostrarValidacao(ticker, tr) {
  const v = validacoes[ticker];
  if (!v) return validarTicker(ticker, tr);
  const st = tr.querySelector(".status");
  const alertas = (v.ok && v.alertas) || [];
  const imp = v.ok && v.importado;
  st.className = "status " + (!v.ok ? "falha" : imp ? "importado" : alertas.length ? "alerta" : "ok");
  const desde = v.ok ? `desde ${v.inicio.slice(5, 7)}/${v.inicio.slice(0, 4)}` : "";
  st.textContent = !v.ok ? (v.erro || "sem dados") : imp ? `importado · ${desde}` : `${desde}${alertas.length ? " · dados suspeitos" : ""}`;
  st.title = !v.ok ? "" : [imp ? `dados importados de "${imp.arquivo}" (coluna "${imp.coluna}")` : "",
    `dados de ${fmtData(v.inicio)} a ${fmtData(v.fim)}`, ...alertas].filter(Boolean).join("\n");
  // falha ou dado suspeito: oferece importar um arquivo; importado: permite trocar
  if (!v.ok || alertas.length || imp) {
    const a = document.createElement("a");
    a.className = "link-importar"; a.textContent = imp ? "trocar" : "importar dados";
    a.addEventListener("click", () => abrirImportacao(ticker));
    st.append(a);
  }
  // estender: oferecido no ativo que limita o início da janela
  const ativo = estado.ativos.find((x) => x.ticker === ticker);
  if (v.ok && ativo && (ativo.substituto || janelaMax?.limitante_inicio === ticker)) {
    if (ativo.substituto) st.append(` · antes: ${nomesCmp[ativo.substituto] || ativo.substituto}`);
    const a = document.createElement("a");
    a.className = "link-substituto"; a.textContent = ativo.substituto ? "mudar" : "estender";
    a.title = "Usar outro ativo ou índice antes de este existir";
    a.addEventListener("click", () => abrirSubstituto(ativo));
    st.append(a);
  }
}

// ------------------------------------------------------------------ histórico estendido por substituto
let ativoDoSubstituto = null, avaliacao = 0;
let substitutoAvaliado = null;  // {id, serve}: evita reavaliar (e desligar o botão) quando o campo só perde o foco

function abrirSubstituto(ativo) {
  ativoDoSubstituto = ativo;
  $("sub-ticker").textContent = ativo.ticker;
  $("sub-id").value = ativo.substituto || "";
  $("sub-remover").hidden = !ativo.substituto;
  $("lista-substitutos").innerHTML = Object.entries(nomesCmp).filter(([id]) => id !== "IPCA")
    .map(([id, nome]) => `<option value="${escapar(id)}">${escapar(nome)}</option>`).join("");
  substitutoAvaliado = null;
  $("dlg-substituto").showModal();
  avaliarSubstituto();
}

const idSubstituto = () => $("sub-id").value.trim().toUpperCase().replace(/\.SA$/, "");

async function avaliarSubstituto() {
  const id = idSubstituto();
  if (substitutoAvaliado?.id === id) { $("sub-usar").disabled = !substitutoAvaliado.serve; return; }
  substitutoAvaliado = null;
  const vez = ++avaliacao, ticker = ativoDoSubstituto.ticker;
  $("sub-erro").textContent = ""; $("sub-usar").disabled = true;
  $("sub-previa").textContent = id ? "Verificando…" : "";
  if (!id) return;
  try {
    const e = await api(`/api/substituto?ticker=${encodeURIComponent(ticker)}&substituto=${encodeURIComponent(id)}`);
    if (vez !== avaliacao) return;  // o campo mudou enquanto a resposta vinha
    const a = e.aderencia;
    $("sub-previa").innerHTML = !e.estendeu ? `${escapar(e.nome)} não tem dados antes de ${fmtData(e.emenda)}: não prolonga o histórico.`
      : `Histórico desde <strong>${fmtData(e.inicio)}</strong>, com ${escapar(e.nome)} até ${fmtData(e.emenda)}. ` +
        (a && a.correlacao != null ? `Nos ${fmtNum(a.anos, 1)} anos em comum, a correlação diária foi <strong>${fmtNum(a.correlacao)}</strong> e ` +
          `${escapar(ticker)} rendeu ${fmtPct(Math.abs(a.diferenca_ao_ano))} ao ano <strong>${a.diferenca_ao_ano < 0 ? "a menos" : "a mais"}</strong>.` +
          (a.correlacao < 0.8 ? ` <strong>⚠ Os dois andaram pouco juntos: o trecho estendido pode enganar.</strong>` : "")
          : "Há poucos dias em comum para medir a semelhança.");
    $("sub-usar").disabled = !e.estendeu;
    substitutoAvaliado = { id, serve: e.estendeu };
  } catch (err) {
    if (vez !== avaliacao) return;
    $("sub-previa").textContent = ""; $("sub-erro").textContent = err.message;
  }
}

function definirSubstituto(id) {
  if (id) ativoDoSubstituto.substituto = id; else delete ativoDoSubstituto.substituto;
  $("dlg-substituto").close();
  salvar(); desenharAtivos(); atualizarJanela();
}

const substitutosDaTela = () => Object.fromEntries(estado.ativos.filter((a) => a.ticker && a.substituto).map((a) => [a.ticker, a.substituto]));

// ------------------------------------------------------------------ importação manual de dados
let importacaoPendente = null;  // {token, colunas, ...} da última análise

function abrirImportacao(ticker = "") {
  importacaoPendente = null;
  $("imp-ticker").value = ticker;
  $("imp-arquivo").value = "";
  $("imp-previa").hidden = true;
  $("imp-erro").textContent = "";
  $("imp-confirmar").disabled = true;
  $("dlg-importar").showModal();
}

function mostrarAmostraImportacao() {
  const c = importacaoPendente?.colunas.find((x) => String(x.indice) === $("imp-coluna").value);
  $("imp-amostra").textContent = c ? `${c.pontos} pregões com valor · primeiro: ${fmtNum(c.primeiro.valor)} em ${fmtData(c.primeiro.data)} · ` +
    `último: ${fmtNum(c.ultimo.valor)} em ${fmtData(c.ultimo.data)}` : "";
}

async function analisarArquivoImportacao(arquivo) {
  $("imp-erro").textContent = ""; $("imp-previa").hidden = true; $("imp-confirmar").disabled = true;
  if (!arquivo) return;
  $("imp-resumo").textContent = "Lendo o arquivo…"; $("imp-previa").hidden = false;
  try {
    const r = await fetch(`/api/importacao/analisar?nome=${encodeURIComponent(arquivo.name)}`,
      { method: "POST", body: arquivo, headers: { "Content-Type": "application/octet-stream" } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `Erro ${r.status}`);
    importacaoPendente = d;
    $("imp-resumo").innerHTML = `<strong>${d.linhas}</strong> linhas com data, de <strong>${fmtData(d.inicio)}</strong> a <strong>${fmtData(d.fim)}</strong>` +
      ` (coluna de datas: “${escapar(d.coluna_data)}”).` +
      (d.data_ambigua ? ` <strong>⚠ Dia e mês são ambíguos neste arquivo; li como ${escapar(d.formato_data)}. Confira as datas.</strong>` : "") +
      (d.descartadas ? ` <strong>⚠ ${d.descartadas} linha(s) sem data reconhecível (esperado: ${escapar(d.formato_data)}) foram descartadas.</strong>` : "");
    $("imp-coluna").innerHTML = d.colunas.map((c) => `<option value="${c.indice}">${escapar(c.nome)}</option>`).join("");
    $("imp-coluna").value = String(d.sugerida);
    mostrarAmostraImportacao();
    $("imp-confirmar").disabled = false;
  } catch (e) {
    $("imp-previa").hidden = true;
    $("imp-erro").textContent = e.message;
  }
}

async function confirmarImportacao() {
  const ticker = $("imp-ticker").value.trim().toUpperCase().replace(/\.SA$/, "");
  if (!ticker) { $("imp-erro").textContent = "Informe o ticker."; return; }
  if (!importacaoPendente) return;
  $("imp-confirmar").disabled = true;
  try {
    const r = await api("/api/importacao/confirmar", { token: importacaoPendente.token, ticker, coluna: Number($("imp-coluna").value) });
    $("dlg-importar").close();
    delete validacoes[ticker];
    desenharAtivos();
    atualizarJanela();
    await carregarImportados();
    aviso(`Dados de ${r.ticker} importados: ${r.pontos} pregões, de ${fmtData(r.inicio)} a ${fmtData(r.fim)}.` +
      (r.alertas.length ? ` Atenção: ${r.alertas[0]}` : ""));
  } catch (e) {
    $("imp-erro").textContent = e.message;
    $("imp-confirmar").disabled = false;
  }
}

async function carregarImportados() {
  const lista = await api("/api/importados");
  $("n-importados").textContent = lista.length;
  $("lista-importados").innerHTML = lista.length ? lista.map((i) => `
    <li><strong>${escapar(i.ticker)}</strong> · ${fmtData(i.inicio)} a ${fmtData(i.fim)} (${i.pontos} pregões)
      <button type="button" class="leve" data-trocar="${escapar(i.ticker)}">trocar</button>
      <button type="button" class="leve perigo" data-remover="${escapar(i.ticker)}">remover</button>
      <div class="detalhe">${escapar(i.arquivo)} · coluna “${escapar(i.coluna)}”</div></li>`).join("")
    : `<li class="detalhe">Nenhum ticker com dados importados.</li>`;
}

async function removerImportado(ticker) {
  if (!confirm(`Remover os dados importados de ${ticker}? O ticker volta a usar o Yahoo.`)) return;
  try {
    await api(`/api/importados/${encodeURIComponent(ticker)}`, null, 30, "DELETE");
    delete validacoes[ticker];
    desenharAtivos(); atualizarJanela();
    await carregarImportados();
    aviso(`Dados importados de ${ticker} removidos.`);
  } catch (e) { aviso(e.message); }
}

let timerJanela;
function atualizarJanela() {
  clearTimeout(timerJanela);
  timerJanela = setTimeout(async () => {
    const tickers = estado.ativos.map((a) => a.ticker).filter(Boolean);
    const info = $("info-janela");
    if (!tickers.length) { janelaMax = null; info.textContent = "Informe os tickers para calcular a janela disponível."; return; }
    try {
      const antiga = janelaMax;
      janelaMax = await api("/api/janela", { tickers, substitutos: substitutosDaTela() });
      // se o período estava no limite da janela anterior, acompanha a nova (ex.: histórico estendido)
      if (antiga && $("inicio").value === antiga.inicio) $("inicio").value = janelaMax.inicio;
      if (antiga && $("fim").value === antiga.fim) $("fim").value = janelaMax.fim;
      info.textContent = `Janela disponível: ${fmtData(janelaMax.inicio)} a ${fmtData(janelaMax.fim)} ` +
        `(início limitado por ${janelaMax.limitante_inicio}).`;
      for (const el of [$("inicio"), $("fim")]) { el.min = janelaMax.inicio; el.max = janelaMax.fim; }
      if (!$("inicio").value || $("inicio").value < janelaMax.inicio) $("inicio").value = janelaMax.inicio;
      if (!$("fim").value || $("fim").value > janelaMax.fim) $("fim").value = janelaMax.fim;
      // o link "estender" depende de quem limita a janela
      document.querySelectorAll("#tb-ativos tr").forEach((tr, i) => { const t = estado.ativos[i]?.ticker; if (t && validacoes[t]) mostrarValidacao(t, tr); });
    } catch (e) { janelaMax = null; info.textContent = e.message; }
  }, 300);
}

function aplicarModo() {
  document.querySelector(".viz-root").classList.toggle("modo-peso", estado.modo === "peso");
  document.querySelector(".viz-root").classList.toggle("modo-valor", estado.modo === "valor");
  $("th-entrada").textContent = estado.modo === "peso" ? "Peso (%)" : "Aporte (R$)";
  document.querySelector(`input[name=modo][value=${estado.modo}]`).checked = true;
  desenharAtivos();
}

// ------------------------------------------------------------------ carteiras salvas
const numOuNulo = (x) => { const n = parseFloat(x); return Number.isFinite(n) ? n : null; };

function coletarConfig() {
  const inicio = $("inicio").value, fim = $("fim").value;
  return {
    modo: estado.modo,
    ativos: estado.ativos.filter((a) => a.ticker).map((a) => ({ ticker: a.ticker, peso: numOuNulo(a.peso), valor: numOuNulo(a.valor), substituto: a.substituto || null })),
    valor_inicial: numOuNulo($("valor-inicial").value),
    rebalanceamento: estado.rebal,
    aporte: numOuNulo($("aporte").value),
    frequencia_aporte: $("freq-aporte").value,
    comparar_sem_rebalanceamento: $("comparar-bh").checked,
    comparativos: estado.comparativos,
    // período igual à janela máxima não é gravado: a carteira acompanha os dados novos
    inicio: inicio && (!janelaMax || inicio !== janelaMax.inicio) ? inicio : null,
    fim: fim && (!janelaMax || fim !== janelaMax.fim) ? fim : null,
  };
}

function aplicarConfig(d) {
  estado.modo = d.modo;
  estado.ativos = d.ativos.map((a) => ({ ticker: a.ticker, peso: a.peso ?? "", valor: a.valor ?? "", ...(a.substituto ? { substituto: a.substituto } : {}) }));
  $("valor-inicial").value = d.valor_inicial ?? "";
  $("aporte").value = d.aporte ?? "";
  $("freq-aporte").value = d.frequencia_aporte || "M";
  estado.aporte = $("aporte").value; estado.freqAporte = $("freq-aporte").value;
  $("comparar-bh").checked = !!d.comparar_sem_rebalanceamento;
  $("rebal").value = d.rebalanceamento;
  $("rebal").dispatchEvent(new Event("change"));
  document.querySelectorAll("#comparativos input").forEach((i) => { i.checked = d.comparativos.includes(i.value); });
  $("comparativos").dispatchEvent(new Event("change"));
  $("inicio").value = d.inicio || "";
  $("fim").value = d.fim || "";
  salvar(); aplicarModo(); atualizarJanela();
}

function aviso(texto) {
  const el = $("msg-salva");
  el.textContent = texto;
  clearTimeout(aviso.t);
  aviso.t = setTimeout(() => { el.textContent = ""; }, 5000);
}

async function carregarSalvas() {
  const lista = await api("/api/carteiras");
  const sel = $("sel-salva");
  sel.innerHTML = '<option value="">— nova (não salva) —</option>' +
    lista.map((c) => `<option value="${c.id}">${escapar(c.nome)}</option>`).join("");
  desenharListaComparar(lista);
  if (!lista.some((c) => c.id === estado.salvaId)) estado.salvaId = null;
  sel.value = estado.salvaId ?? "";
  $("bt-excluir").disabled = estado.salvaId == null;
  salvar();
}

const nomeAtual = () => estado.salvaId != null ? $("sel-salva").selectedOptions[0].textContent : "";

async function salvarComo() {
  const nome = prompt("Nome da carteira:", nomeAtual() ? `${nomeAtual()} (cópia)` : "");
  if (!nome || !nome.trim()) return;
  try {
    const c = await api("/api/carteiras", { nome, dados: coletarConfig() });
    estado.salvaId = c.id;
    await carregarSalvas();
    aviso(`"${c.nome}" salva.`);
  } catch (e) { aviso(e.message); }
}

async function salvarAtual() {
  if (estado.salvaId == null) return salvarComo();
  try {
    const c = await api(`/api/carteiras/${estado.salvaId}`, { nome: nomeAtual(), dados: coletarConfig() }, 30, "PUT");
    aviso(`"${c.nome}" atualizada.`);
  } catch (e) { aviso(e.message); }
}

async function excluirAtual() {
  if (estado.salvaId == null) return;
  const nome = nomeAtual();
  if (!confirm(`Excluir a carteira "${nome}"? Isso vale para todos que usam o app.`)) return;
  try {
    await api(`/api/carteiras/${estado.salvaId}`, null, 30, "DELETE");
    estado.salvaId = null;
    await carregarSalvas();
    aviso(`"${nome}" excluída. A carteira continua na tela; salve de novo se quiser.`);
  } catch (e) { aviso(e.message); }
}

async function importarArquivo(arquivo) {
  try {
    const obj = JSON.parse(await arquivo.text());
    const r = await api("/api/carteiras/importar", { carteiras: obj.carteiras || obj });
    await carregarSalvas();
    const ren = r.renomeadas.length ? ` (${r.renomeadas.length} renomeada(s) por nome repetido)` : "";
    aviso(`${r.importadas} carteira(s) importada(s)${ren}.`);
  } catch (e) { aviso(e instanceof SyntaxError ? "Arquivo inválido: não é um JSON." : e.message); }
}

// ------------------------------------------------------------------ exportação
let nomesRebal = {};
const nomesFreq = { M: "mensal", Q: "trimestral", S: "semestral", A: "anual" };
let nomesCmp = {};

function valorInicialDoPedido(p) {
  if (p.valor_inicial) return p.valor_inicial;
  const valores = (p.ativos || []).map((x) => x.valor).filter((v) => v != null);
  return valores.length ? valores.reduce((a, b) => a + b, 0) : null;
}

function parametrosDoPedido(p) {
  if (!p) return [];
  const comparativos = `Comparativos: ${p.comparativos.length ? p.comparativos.map((c) => nomesCmp[c] || c).join(", ") : "nenhum"}`;
  const ativos = (a) => a.map((x) => p.modo === "valor" || x.valor != null && x.peso == null
    ? `${x.ticker} R$ ${fmtNum(x.valor)}` : `${x.ticker} ${fmtNum(x.peso, 2)}%`)
    .map((t, i) => (a[i].substituto ? `${t} (antes de existir: ${nomesCmp[a[i].substituto] || a[i].substituto})` : t)).join(", ");
  const aporte = (x) => (x.aporte ? `aporte de ${fmtReais(x.aporte)} ${nomesFreq[x.frequencia_aporte] || ""}` : "");
  if (p.tipo === "comparacao") {
    return [comparativos, "Carteiras:", ...p.carteiras.map((c) => `  - ${c.nome}: ${ativos(c.ativos)} (${[nomesRebal[c.rebalanceamento] || c.rebalanceamento,
      valorInicialDoPedido(c) ? `valor inicial de ${fmtReais(valorInicialDoPedido(c))}` : "", aporte(c)].filter(Boolean).join(", ")})`)];
  }
  return [
    `Carteira: ${ativos(p.ativos)}`,
    ...(valorInicialDoPedido(p) ? [`Valor inicial: ${fmtReais(valorInicialDoPedido(p))}`] : []),
    `Rebalanceamento: ${nomesRebal[p.rebalanceamento] || p.rebalanceamento}${p.comparar_sem_rebalanceamento ? " (com curva de comprar e segurar)" : ""}`,
    ...(p.aporte ? [`Aportes: ${aporte(p)}, no primeiro pregão de cada período, nos ativos abaixo do peso`] : []),
    comparativos,
  ];
}

// ------------------------------------------------------------------ impressão
function preencherCabecalhoRelatorio() {
  const r = ultimoResultado;
  const agora = new Date().toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
  const tipo = r.modo === "comparacao" ? "Comparação de carteiras" : "Backtest";
  $("relatorio-meta").textContent = `${tipo} · ${fmtData(r.periodo.inicio)} a ${fmtData(r.periodo.fim)} · ` +
    `gerado em ${agora} · versão ${versaoApp}`;
  $("relatorio-parametros").innerHTML = parametrosDoPedido(ultimoPedido)
    .map((l) => `<li>${escapar(l.trim().replace(/^- /, ""))}</li>`).join("");
}

function prepararImpressao(modo) {
  if (!ultimoResultado) return;
  impressao = modo;
  const raiz = document.querySelector(".viz-root");
  raiz.classList.add("imprimindo");
  raiz.classList.toggle("imprimindo-pb", modo === "pb");
  preencherCabecalhoRelatorio();
  // começa o gráfico do zero: o Plotly reaproveitava a margem calculada para a tela do celular
  // e a legenda saía em cima dos anos do eixo na primeira impressão
  window.Plotly?.purge("grafico");
  mostrarResultado(ultimoResultado, false);
}

function restaurarDepoisDeImprimir() {
  if (!impressao) return;
  impressao = null;
  document.querySelector(".viz-root").classList.remove("imprimindo", "imprimindo-pb");
  window.Plotly?.purge("grafico");
  if (ultimoResultado) mostrarResultado(ultimoResultado, false);
}

// ------------------------------------------------------------------ janelas móveis
const nomeJanela = (anos) => `${anos} ${anos === 1 ? "ano" : "anos"}`;
const fmtDuracao = (p) => !p ? "—" : (p.dias < 60 ? `${p.dias} ${p.dias === 1 ? "dia" : "dias"}` : `${Math.round(p.dias / 30.44)} meses`) + (p.recuperado ? "" : "*");
const carteirasDe = (r) => r.series.filter((s) => s.tipo === "carteira");
const notaJanelas = (r) => `Retorno ao ano de quem ficou exatamente 1, 2, 3 ou 5 anos na carteira, para cada data de entrada possível entre ${fmtData(r.periodo.inicio)} e ${fmtData(r.periodo.fim)}. ` +
  "Janelas vizinhas têm quase os mesmos dias: muitas janelas não significam muitas experiências independentes, e o passado não garante o futuro.";

// linhas para o papel e o PDF, onde não dá para trocar a duração: todas as durações, só as carteiras
function linhasJanelasRelatorio(r) {
  return (r.janelas_moveis || []).flatMap((j) => carteirasDe(r).filter((s) => j.resumo[s.id])
    .map((s) => ({ id: s.id, nome: `${nomeJanela(j.anos)} · ${s.nome}`, ...j.resumo[s.id] })));
}
const celulasJanela = (l) => [fmtPct(l.venceu_cdi, 0), fmtPct(l.pior), fmtPct(l.mediana), fmtPct(l.melhor), fmtPct(l.negativas, 0), fmtNum(l.janelas, 0)];

function desenharJanelas() {
  const r = ultimoResultado, todas = r?.janelas_moveis || [];
  $("sec-janelas").classList.toggle("sem-janelas", !todas.length);
  $("nota-janelas").textContent = !r ? "" : todas.length ? notaJanelas(r)
    : "O período é curto demais: são precisos pelo menos um ano e meio de dados.";
  $("seg-janelas").innerHTML = "";
  $("frase-janelas").textContent = "";
  if (!todas.length) { $("tb-janelas").innerHTML = ""; return; }

  const j = todas.find((x) => x.anos === estado.janela) || todas[0];
  $("seg-janelas").innerHTML = todas.map((x) => `<label><input type="radio" name="janela" value="${x.anos}" ${x === j ? "checked" : ""}> ${nomeJanela(x.anos)}</label>`).join("");
  $("frase-janelas").innerHTML = carteirasDe(r).filter((s) => j.resumo[s.id]).map((s) => {
    const l = j.resumo[s.id];
    return `<strong>${escapar(s.nome)}</strong>: ` + (l.venceu_cdi == null ? "" : `venceu o CDI em <strong>${fmtPct(l.venceu_cdi, 0)}</strong> das janelas de ${nomeJanela(j.anos)}. `) +
      `A pior rendeu ${fmtPct(l.pior)}${j.anos > 1 ? " ao ano" : ""}, de ${fmtData(l.pior_inicio)} a ${fmtData(l.pior_fim)}.`;
  }).join("<br>");
  const linhas = impressao ? linhasJanelasRelatorio(r)
    : r.series.filter((s) => j.resumo[s.id]).map((s) => ({ id: s.id, nome: s.nome, ...j.resumo[s.id] }));
  $("tb-janelas").innerHTML = linhas.map((l) => `<tr><td>${chipHTML(l.id)}${escapar(l.nome)}</td>${celulasJanela(l).map((c, i) =>
    `<td class="num"${i === 1 ? ` title="${fmtData(l.pior_inicio)} a ${fmtData(l.pior_fim)}"` : i === 3 ? ` title="${fmtData(l.melhor_inicio)} a ${fmtData(l.melhor_fim)}"` : ""}>${c}</td>`).join("")}</tr>`).join("");

  if (impressao || !window.Plotly) return;  // no papel vai só a tabela
  const estreito = window.innerWidth < 640, texto = cssVar("--text-secondary"), grade = cssVar("--grid");
  Plotly.react("grafico-janelas", r.series.filter((s) => j.curvas[s.id]).map((s) => ({
    x: j.curvas[s.id].datas, y: j.curvas[s.id].valores.map((v) => v * 100), name: s.nome, type: "scatter", line: estiloLinha(s.id),
    ...(marcador(s.id) ? { mode: "lines+markers", marker: marcador(s.id) } : { mode: "lines" }),
  })), {
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: { family: "system-ui, sans-serif", color: texto, size: 12 },
    margin: { l: estreito ? 48 : 64, r: 12, t: 8, b: 32 }, hovermode: "x unified", showlegend: false, separators: ",.",
    hoverlabel: { namelength: -1, bgcolor: cssVar("--surface-1"), bordercolor: cssVar("--border"), font: { color: cssVar("--text-primary") } },
    xaxis: { gridcolor: grade, linecolor: grade, hoverformat: "saída em %d/%m/%Y" },
    yaxis: { title: { text: estreito ? "" : j.anos > 1 ? `Retorno ao ano em ${nomeJanela(j.anos)} (%)` : "Retorno em 1 ano (%)" },
      gridcolor: grade, zerolinecolor: cssVar("--text-muted"), ticksuffix: "%", hoverformat: ".1f" },
  }, { responsive: true, displaylogo: false, displayModeBar: false, locale: "pt-BR" });
}

// ------------------------------------------------------------------ comentário por IA
let comentarioDisponivel = false;
const r2 = (x) => (x == null || !Number.isFinite(x) ? null : Math.round(x * 100) / 100);

// só números agregados: nada de séries diárias, nomes de carteiras salvas ficam como estão na tela
function resumoParaIA(r) {
  const tipoDe = Object.fromEntries(r.series.map((s) => [s.id, s.tipo]));
  const anuais = {};
  for (const s of r.series) {
    const linhas = r.mensais[s.id] || [];
    if (linhas.length) anuais[s.nome] = Object.fromEntries(linhas.map((l) => [l.ano, r2(l.total * 100)]));
  }
  return {
    tipo: r.modo === "comparacao" ? "comparação de carteiras" : "backtest de uma carteira",
    periodo: { inicio: r.periodo.inicio, fim: r.periodo.fim },
    parametros: parametrosDoPedido(ultimoPedido).map((l) => l.trim()),
    aportes: r.aportes ? { valor: r.aportes.valor, frequencia: nomesFreq[r.aportes.frequencia], quantidade: r.aportes.quantidade,
      total_aportado: r2(r.aportes.total_aportado), tir_aa_pct: r2(r.aportes.tir * 100) } : null,
    metricas: r.metricas.map((m) => ({
      serie: m.nome, tipo: tipoDe[m.id] === "carteira" ? "carteira" : "comparativo",
      retorno_total_pct: r2(m.retorno_total * 100), retorno_ao_ano_pct: r2(m.cagr * 100),
      retorno_real_ao_ano_pct: r2(m.real_ao_ano == null ? null : m.real_ao_ano * 100),
      maior_tempo_abaixo_do_pico: m.abaixo_do_pico,
      volatilidade_aa_pct: r2(m.volatilidade * 100), sharpe: r2(m.sharpe),
      drawdown_maximo_pct: r2(m.max_drawdown * 100), data_do_fundo: m.data_fundo,
      ...(r.aportes ? { patrimonio_final: r2(m.patrimonio_final), tir_aa_pct: r2(m.tir * 100) } : {}),
    })),
    retornos_anuais_pct: anuais,
    janelas_moveis: linhasJanelasRelatorio(r).map((l) => ({ janela: l.nome, pior_ao_ano_pct: r2(l.pior * 100), pior_de: l.pior_inicio,
      pior_ate: l.pior_fim, mediana_ao_ano_pct: r2(l.mediana * 100), melhor_ao_ano_pct: r2(l.melhor * 100),
      negativas_pct: r2(l.negativas * 100), venceu_cdi_pct: l.venceu_cdi == null ? null : r2(l.venceu_cdi * 100) })),
    correlacao: correlacaoParaIA(r.correlacao),
    ...(r.modo === "comparacao"
      ? { composicao: Object.fromEntries(r.series.filter((s) => s.tipo === "carteira").map((s) => [s.nome, r.composicao[s.id]])) }
      : { alocacao_pct: r.pesos.map((p) => ({ ativo: p.ticker, inicial: r2(p.inicial * 100), medio: r2(p.medio * 100), final: r2(p.final * 100),
        parte_do_risco_pct: p.risco == null ? null : r2(p.risco * 100), contribuicao_retorno_pontos: r2(p.contribuicao * 100),
        retorno_do_ativo_pct: r2(p.retorno_ativo * 100), volatilidade_do_ativo_pct: r2(p.volatilidade * 100) })) }),
    avisos: r.avisos,
  };
}

// só entre os ativos (ou entre as carteiras, na comparação): a correlação com Ibovespa etc. não
// diz nada sobre a diversificação e não aparece na tabela impressa
function correlacaoParaIA(c) {
  if (!c) return null;
  const idx = c.nomes.map((n, i) => i).filter((i) => c.ativos.includes(c.nomes[i]));
  if (idx.length < 2) return null;
  return { series: idx.map((i) => c.nomes[i]), matriz: idx.map((i) => idx.map((j) => r2(c.matriz[i][j]))) };
}

function desenharComentario() {
  const r = ultimoResultado, caixa = $("comentario-texto"), nota = $("comentario-nota"), bt = $("bt-comentar");
  const c = r?.comentario;
  $("sec-comentario").classList.toggle("sem-comentario", !c);
  bt.disabled = !comentarioDisponivel;
  bt.title = comentarioDisponivel ? "Gera 2 a 3 parágrafos com o Claude Haiku" : "Desligado: entre no Claude Code com a sua assinatura ou configure ANTHROPIC_API_KEY";
  bt.hidden = !!c;
  caixa.hidden = !c;
  if (!c) {
    nota.textContent = comentarioDisponivel
      ? "Dois ou três parágrafos sobre pontos fortes e fracos deste resultado, escritos pelo Claude (Anthropic) a partir dos números da simulação. Só números agregados são enviados."
      : "Desligado. Para ativar com a sua assinatura do Claude: no Docker, abra o terminal do container e rode entrar-claude; no Windows, instale o Claude Code e rode claude auth login. Depois recarregue a página. Também funciona com CLAUDE_CODE_OAUTH_TOKEN ou ANTHROPIC_API_KEY (veja o README).";
    return;
  }
  caixa.innerHTML = c.texto.split(/\n\s*\n/).map((par) => `<p>${escapar(par)}</p>`).join("");
  nota.innerHTML = `Gerado por IA (${escapar(c.modelo)}) a partir dos números desta simulação; pode conter erros e não é recomendação de investimento.` +
    `${c.em_cache ? " Texto salvo de uma geração anterior." : ""} <button type="button" class="leve sem-impressao" id="bt-recomentar">gerar de novo</button>`;
  $("bt-recomentar").addEventListener("click", () => comentar(true));
}

async function comentar(refazer = false) {
  const r = ultimoResultado;
  if (!r || !comentarioDisponivel) return;
  const bt = $("bt-comentar"), nota = $("comentario-nota");
  bt.hidden = false; bt.disabled = true; bt.textContent = "Escrevendo…";
  nota.textContent = "O Claude está analisando os números (alguns segundos)…";
  try {
    r.comentario = await api("/api/comentario", { resumo: resumoParaIA(r), refazer }, 120);
  } catch (e) {
    nota.textContent = `Não foi possível gerar o comentário: ${e.message}`;
    bt.disabled = false; bt.textContent = "Comentar com IA";
    return;
  }
  bt.textContent = "Comentar com IA";
  if (ultimoResultado === r) desenharComentario();
}

// ------------------------------------------------------------------ comparação de carteiras
function desenharListaComparar(lista) {
  const marcadas = new Set(estado.comparar || []);
  const opcoes = [{ valor: "tela", nome: "Carteira na tela (mesmo sem salvar)" },
    ...lista.map((c) => ({ valor: String(c.id), nome: c.nome }))];
  $("lista-comparar").innerHTML = opcoes.map((o) => `
    <label class="check"><input type="checkbox" value="${o.valor}" ${marcadas.has(o.valor) ? "checked" : ""}> ${escapar(o.nome)}</label>`).join("");
  limitarComparar();
}

function limitarComparar() {
  const caixas = [...document.querySelectorAll("#lista-comparar input")];
  const n = caixas.filter((c) => c.checked).length;
  caixas.forEach((c) => { c.disabled = !c.checked && n >= MAX_COMPARADAS; });
  $("bt-comparar").disabled = n < 2;
}

function paraComparacao(nome, d) {
  return {
    nome, modo: d.modo, rebalanceamento: d.rebalanceamento, valor_inicial: d.valor_inicial ?? null,
    aporte: d.aporte ?? null, frequencia_aporte: d.frequencia_aporte || "M",
    ativos: d.ativos.filter((a) => a.ticker).map((a) => ({ ticker: a.ticker, peso: a.peso ?? null, valor: a.valor ?? null, substituto: a.substituto || null })),
  };
}

async function compararCarteiras() {
  $("erro-comparar").textContent = "";
  const escolhidas = [...document.querySelectorAll("#lista-comparar input:checked")].map((i) => i.value);
  const bt = $("bt-comparar");
  bt.disabled = true; bt.textContent = "Comparando…";
  try {
    const carteiras = await Promise.all(escolhidas.map(async (v) => {
      if (v === "tela") return paraComparacao(nomeAtual() ? `${nomeAtual()} (na tela)` : "Carteira na tela", coletarConfig());
      const c = await api(`/api/carteiras/${v}`);
      return paraComparacao(c.nome, c.dados);
    }));
    const cfg = coletarConfig();
    ultimoResultado = await api("/api/comparar", { carteiras, comparativos: estado.comparativos, inicio: cfg.inicio, fim: cfg.fim }, 240);
    ultimoPedido = { tipo: "comparacao", carteiras, comparativos: estado.comparativos };
    mostrarResultado(ultimoResultado);
  } catch (e) { $("erro-comparar").textContent = e.message; }
  finally { bt.textContent = "Comparar"; limitarComparar(); }
}

// ------------------------------------------------------------------ simulação
async function rodar() {
  $("erro").textContent = "";
  const ativos = estado.ativos.filter((a) => a.ticker).map((a) => estado.modo === "peso"
    ? { ticker: a.ticker, peso: parseFloat(a.peso) || 0, substituto: a.substituto || null }
    : { ticker: a.ticker, valor: parseFloat(a.valor) || 0, substituto: a.substituto || null });
  if (!ativos.length) { $("erro").textContent = "Inclua pelo menos um ativo."; return; }
  const vi = parseFloat($("valor-inicial").value);
  if (numOuNulo($("aporte").value) && estado.modo === "peso" && !(vi > 0)) {
    $("erro").textContent = "Para aportes periódicos, informe o valor inicial (R$) da carteira.";
    return;
  }
  const pedido = {
    modo: estado.modo, ativos,
    valor_inicial: estado.modo === "peso" && vi > 0 ? vi : null,
    rebalanceamento: estado.rebal,
    aporte: numOuNulo($("aporte").value),
    frequencia_aporte: $("freq-aporte").value,
    comparar_sem_rebalanceamento: $("comparar-bh").checked,
    comparativos: estado.comparativos,
    inicio: $("inicio").value || null,
    fim: $("fim").value || null,
  };
  const bt = $("bt-rodar");
  bt.disabled = true; bt.textContent = "Calculando…";
  try {
    ultimoResultado = await api("/api/backtest", pedido, 240);
    ultimoPedido = { tipo: "backtest", ...pedido };
    mostrarResultado(ultimoResultado);
  } catch (e) { $("erro").textContent = e.message; }
  finally { bt.disabled = false; bt.textContent = "Rodar backtest"; }
}

function mostrarResultado(r, rolar = true) {
  $("resultado").hidden = false;
  const comp = r.modo === "comparacao";
  document.querySelector(".viz-root").classList.toggle("modo-comparacao", comp);
  $("titulo-resultado").textContent = comp ? "Comparação de carteiras" : "Rentabilidade acumulada";
  $("titulo-corr").textContent = comp ? "Correlação entre carteiras" : "Correlação entre ativos";
  $("tb-composicao").innerHTML = comp ? r.series.filter((x) => x.tipo === "carteira").map((x) => `
    <tr><td>${chipHTML(x.id)}${escapar(x.nome)}</td>
    <td class="composicao">${escapar(r.composicao[x.id] || "")}</td></tr>`).join("") : "";
  document.querySelector(".viz-root").classList.toggle("sem-reais", !r.tem_valor);
  document.querySelector(".viz-root").classList.toggle("com-aportes", !!r.aportes);
  const resumo = $("resumo-aportes");
  resumo.hidden = !r.aportes;
  if (r.aportes) {
    const a = r.aportes, freq = nomesFreq[a.frequencia] || a.frequencia;
    const final = r.series[0].patrimonio.at(-1);
    resumo.innerHTML = `<strong>Aportes:</strong> ${a.quantidade} × ${fmtReais(a.valor)} (${freq}) · ` +
      `total aportado <strong>${fmtReais(a.total_aportado)}</strong> · patrimônio final <strong>${fmtReais(final)}</strong> · ` +
      `TIR <strong>${fmtPct(a.tir, 2)} a.a.</strong> <span class="nota">· em % o gráfico mostra a rentabilidade por cotas</span>`;
  }
  if (!r.tem_valor) document.querySelector("input[name=unidade][value=pct]").checked = true;

  $("avisos").innerHTML = r.avisos.map((a) => `<li>${escapar(a)}</li>`).join("");

  $("tb-metricas").innerHTML = r.metricas.map((m) => `
    <tr>
      <td title="${fmtData(m.inicio)} – ${fmtData(m.fim)}">${chipHTML(m.id)}${escapar(m.nome)}</td>
      <td>${fmtData(m.inicio)} – ${fmtData(m.fim)}</td>
      <td class="num">${fmtPct(m.retorno_total)}</td>
      <td class="num">${fmtPct(m.cagr, 2)}</td>
      <td class="num">${fmtPct(m.real_ao_ano, 2)}</td>
      <td class="num">${fmtPct(m.volatilidade)}</td>
      <td class="num">${fmtNum(m.sharpe)}</td>
      <td class="num" title="fundo em ${fmtData(m.data_fundo)}">${fmtPct(m.max_drawdown)}</td>
      <td class="num" title="${m.abaixo_do_pico ? `${m.abaixo_do_pico.dias} dias, de ${fmtData(m.abaixo_do_pico.inicio)} a ${fmtData(m.abaixo_do_pico.fim)}` : ""}">${fmtDuracao(m.abaixo_do_pico)}</td>
      <td class="num col-reais col-sem-aporte">${fmtReais(m.valor_final)}</td>
      <td class="num col-aporte">${fmtReais(m.total_aportado)}</td>
      <td class="num col-aporte">${fmtReais(m.patrimonio_final)}</td>
      <td class="num col-aporte">${fmtReais(m.lucro)}</td>
      <td class="num col-aporte">${fmtPct(m.tir, 2)}</td>
    </tr>`).join("");

  desenharContribuicao(r);

  const sel = $("sel-mensal");
  const anterior = sel.value;
  sel.innerHTML = r.series.filter((x) => r.mensais[x.id]?.length)
    .map((x) => `<option value="${x.id}">${escapar(x.nome)}</option>`).join("");
  if ([...sel.options].some((o) => o.value === anterior)) sel.value = anterior;
  $("nota-pico").hidden = !r.metricas.some((m) => m.abaixo_do_pico && !m.abaixo_do_pico.recuperado);
  desenharMensal();
  desenharCorrelacao();
  desenharComentario();
  desenharJanelas();

  desenharGrafico();
  if (rolar) $("resultado").scrollIntoView({ behavior: "smooth", block: "start" });
}

// ------------------------------------------------------------------ alocação e contribuição
const fmtPontos = (x) => (x == null ? "—" : `${fmtNum(x * 100, 1)} p.p.`);
const celulasContribuicao = (p, comReais) => [fmtPct(p.medio), fmtPct(p.risco), fmtPontos(p.contribuicao),
  ...(comReais ? [fmtReais(p.ganho)] : []), p.total ? "" : fmtPct(p.retorno_ativo), p.total ? "" : fmtPct(p.volatilidade), fmtPct(p.inicial), fmtPct(p.final)];
function totalContribuicao(r) {
  const soma = (k) => r.pesos.reduce((s, p) => s + (p[k] ?? 0), 0);
  return { ticker: "Carteira", total: true, inicial: soma("inicial"), final: soma("final"), medio: soma("medio"),
    risco: r.pesos.some((p) => p.risco == null) ? null : soma("risco"), contribuicao: soma("contribuicao"), ganho: soma("ganho") };
}
// destaca quem mais pesa no risco e quem mais trouxe retorno
function fraseContribuicao(r) {
  if (r.pesos.length < 2 || r.pesos.some((p) => p.risco == null)) return "";
  const maior = (k) => r.pesos.reduce((a, b) => (b[k] > a[k] ? b : a));
  const risco = maior("risco"), ret = maior("contribuicao");
  return `${risco.ticker} respondeu por ${fmtPct(risco.risco, 0)} do risco com ${fmtPct(risco.medio, 0)} do peso médio. ` +
    `Quem mais trouxe retorno foi ${ret.ticker}: ${fmtPontos(ret.contribuicao)} dos ${fmtPontos(totalContribuicao(r).contribuicao)} da carteira.`;
}

function desenharContribuicao(r) {
  const linha = (p) => `<tr><td>${escapar(p.ticker)}</td>${celulasContribuicao(p, r.tem_valor).map((c) => `<td class="num">${c}</td>`).join("")}</tr>`;
  $("tb-pesos").innerHTML = r.pesos.map(linha).join("");
  $("tf-pesos").innerHTML = r.pesos.length > 1 ? linha(totalContribuicao(r)) : "";
  $("frase-contribuicao").textContent = fraseContribuicao(r);
}

function desenharGrafico() {
  const r = ultimoResultado;
  if (!r || !window.Plotly) return;
  const emReais = r.tem_valor && document.querySelector("input[name=unidade]:checked").value === "reais";
  const log = $("log").checked;
  const v0 = r.valor_inicial;
  // em escala log, % não funciona (valores negativos); usa o valor da carteira (R$ ou base 100)
  const transformar = (v) => emReais ? v : log ? v / v0 * 100 : (v / v0 - 1) * 100;
  const comAportes = !!r.aportes;
  // com aportes: em R$ mostra o patrimônio (com os aportes); em % a cota (sem o efeito deles)
  const valoresDe = (s) => (emReais && comAportes && s.patrimonio ? s.patrimonio : s.valores);
  const rotuloY = emReais ? (comAportes ? "Patrimônio (R$)" : "Valor (R$)") : log ? "Base 100 (escala log)"
    : comAportes ? "Rentabilidade por cotas (%)" : "Rentabilidade acumulada (%)";
  const estreito = !impressao && window.innerWidth < 640;
  // rótulos diretos só em tela larga; no celular a legenda basta
  const poucas = r.series.length <= 4 && !estreito;

  const traces = r.series.map((s) => ({
    x: s.datas, y: valoresDe(s).map(transformar), name: s.nome, type: "scatter", legendgroup: s.id,
    line: estiloLinha(s.id),
    ...(marcador(s.id) ? { mode: "lines+markers", marker: marcador(s.id) } : { mode: "lines" }),
  }));
  if (emReais && comAportes) {
    traces.push({
      x: r.aportes.aportado.datas, y: r.aportes.aportado.valores, name: "Total aportado", type: "scatter",
      mode: "lines", line: { color: impressao === "pb" ? "#999999" : cssVar("--text-muted"), width: 1.5, shape: "hv" }, legendgroup: "aportado",
    });
  }
  // painel de drawdown: queda desde o último pico (CDI e IPCA quase não caem; ficam de fora)
  for (const s of r.series) {
    if (s.id === "CDI" || s.id === "IPCA") continue;
    let pico = -Infinity;
    const dd = s.valores.map((v) => { pico = Math.max(pico, v); return (v / pico - 1) * 100; });
    traces.push({
      x: s.datas, y: dd, name: s.nome, type: "scatter", legendgroup: s.id, showlegend: false,
      xaxis: "x", yaxis: "y2", line: { ...estiloLinha(s.id), width: Math.max(estiloLinha(s.id).width - 0.6, 1) },
      ...(marcador(s.id, false) ? { mode: "lines+markers", marker: marcador(s.id, false) } : { mode: "lines" }),
    });
  }
  // rótulos diretos no fim das linhas (até 4 séries; a legenda continua presente)
  const anotacoes = poucas ? r.series.map((s) => ({
    x: s.datas.at(-1), y: transformar(valoresDe(s).at(-1)), xanchor: "left", yanchor: "middle",
    text: `${ROTULO_CURTO[s.id] || s.nome} ${emReais ? fmtReaisCurto(valoresDe(s).at(-1)) : log ? fmtNum(transformar(s.valores.at(-1)), 0) : fmtPct(s.valores.at(-1) / v0 - 1, 0)}`,
    showarrow: false, xshift: 6, font: { size: 11, color: cssVar("--text-secondary") },
  })) : [];

  afastarRotulos(anotacoes, traces.filter((t) => t.yaxis !== "y2").flatMap((t) => t.y), log);

  const texto = cssVar("--text-secondary"), grade = cssVar("--grid");
  const layout = {
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "system-ui, sans-serif", color: texto, size: 12 },
    margin: { l: estreito ? 48 : emReais ? 92 : 64, r: poucas ? 170 : 12, t: 8, b: 40 },
    hovermode: "x unified",
    hoverlabel: { namelength: -1, bgcolor: cssVar("--surface-1"), bordercolor: cssVar("--border"), font: { color: cssVar("--text-primary") } },
    legend: { orientation: "h", y: -0.06, x: 0, yanchor: "top" },
    xaxis: {
      range: [r.periodo.inicio, r.periodo.fim], autorange: false, hoverformat: "%d/%m/%Y", anchor: "y2",
      gridcolor: grade, linecolor: grade, showspikes: true, spikemode: "across", spikethickness: 1, spikecolor: texto, spikedash: "dot",
      rangeselector: {
        x: 0, y: 1.02, bgcolor: cssVar("--surface-0"), activecolor: cssVar("--accent"), font: { color: texto },
        buttons: [
          { count: 1, label: "1A", step: "year", stepmode: "backward" },
          { count: 3, label: "3A", step: "year", stepmode: "backward" },
          { count: 5, label: "5A", step: "year", stepmode: "backward" },
          { count: 10, label: "10A", step: "year", stepmode: "backward" },
          { step: "all", label: "Máx" },
        ],
      },
    },
    yaxis2: {
      domain: [0, 0.26], title: { text: estreito ? "" : "Drawdown (%)" }, gridcolor: grade,
      zerolinecolor: cssVar("--text-muted"), ticksuffix: "%", hoverformat: ".1f", rangemode: "tozero",
    },
    yaxis: {
      domain: [0.34, 1],
      title: { text: estreito ? "" : rotuloY }, gridcolor: grade, zerolinecolor: cssVar("--text-muted"), type: log ? "log" : "linear",
      ticksuffix: !emReais && !log ? "%" : "", tickformat: emReais ? ",.0f" : undefined,
      tickprefix: emReais ? "R$ " : "",
      hoverformat: emReais ? ",.2f" : ".1f",  // o Plotly não aceita "+" no formato: mostraria o número bruto
    },
    separators: ",.",
    annotations: [...anotacoes, {
      xref: "paper", yref: "paper", x: 0, y: 0.285, xanchor: "left", yanchor: "bottom", showarrow: false,
      text: "Drawdown: queda desde o último pico", font: { size: 12, color: texto },
    }],
  };
  // trecho em que algum ativo ainda não existia e entrou o substituto
  const emenda = (r.substitutos || []).map((s) => s.emenda).sort().at(-1);
  if (emenda) {
    layout.shapes = [{ type: "rect", xref: "x", yref: "paper", x0: r.periodo.inicio, x1: emenda, y0: 0, y1: 1, layer: "below", line: { width: 0 },
      fillcolor: impressao === "pb" ? "#808080" : cssVar("--text-muted"), opacity: 0.1 }];
    layout.annotations.push({ xref: "x", yref: "paper", x: emenda, y: 1, xanchor: "right", yanchor: "top", showarrow: false,
      text: "com substituto ", font: { size: 11, color: texto } });
  }
  if (impressao) {
    // folha A4 em pé com margens de 12 mm: ~690 px úteis
    Object.assign(layout, { width: 690, height: 560, autosize: false });
    layout.xaxis.rangeselector.visible = false;
    layout.margin.r = poucas ? 150 : 12;
  }
  Plotly.react("grafico", traces, layout, { responsive: !impressao, displaylogo: false, locale: "pt-BR", displayModeBar: !estreito && !impressao,
    modeBarButtonsToRemove: ["lasso2d", "select2d", "autoScale2d"] });
}

// rótulos no fim das linhas: afasta os que ficariam um em cima do outro (mínimo ~4,5% da altura)
function afastarRotulos(rotulos, valores, log) {
  if (rotulos.length < 2) return;
  const f = log ? Math.log10 : (v) => v, inv = log ? (v) => 10 ** v : (v) => v;
  const ys = valores.filter((v) => Number.isFinite(v) && (!log || v > 0)).map(f);
  const gap = (Math.max(...ys) - Math.min(...ys)) * 0.045;
  const ordem = [...rotulos].sort((a, b) => f(b.y) - f(a.y));
  for (let i = 1; i < ordem.length; i++) {
    const acima = f(ordem[i - 1].y);
    if (acima - f(ordem[i].y) < gap) ordem[i].y = inv(acima - gap);
  }
}

function corRetorno(r, limite) {
  // mistura do neutro até o polo, proporcional ao tamanho do retorno (satura no limite)
  const t = Math.min(Math.abs(r) / limite, 1);
  const polo = r < 0 ? "var(--div-neg)" : "var(--div-pos)";
  return { fundo: `color-mix(in oklab, ${polo} ${Math.round(t * 100)}%, var(--div-mid))`, claro: t > 0.8 };
}

const CAB_MENSAL = `<thead><tr><th>Ano</th>${["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
  .map((m) => `<th>${m}</th>`).join("")}<th class="col-ano">Ano</th></tr></thead>`;

function linhasMensalHTML(linhas) {
  const celula = (v, limite, extra = "") => {
    if (v == null) return `<td class="vazio ${extra}">·</td>`;
    const c = corRetorno(v, limite);
    return `<td class="${c.claro ? "claro" : ""} ${v < 0 ? "negativo" : ""} ${extra}" style="background:${c.fundo}">${fmtPct(v)}</td>`;
  };
  return linhas.map((l) => `<tr><td>${l.ano}</td>${l.meses.map((m) => celula(m, 0.08)).join("")}${celula(l.total, 0.3, "col-ano")}</tr>`).join("");
}

// séries que vão ao papel: as carteiras (na comparação, todas; no backtest, a carteira e a sem rebalanceamento)
const seriesMensaisImpressao = (r) => r.series.filter((s) => s.tipo === "carteira" && r.mensais[s.id]?.length);

function desenharMensal() {
  const r = ultimoResultado;
  const linhas = (r && r.mensais[$("sel-mensal").value]) || [];
  $("tb-mensal").innerHTML = linhasMensalHTML(linhas);
  $("nota-mensal").textContent = r ? `O primeiro mês e o primeiro ano começam em ${fmtData(r.periodo.inicio)}; o último mês vai até ${fmtData(r.periodo.fim)}. Cor mais forte = mês mais distante de zero (satura em ±8% ao mês e ±30% ao ano).` : "";
  $("mensais-impressao").innerHTML = r && impressao ? seriesMensaisImpressao(r).map((s) => `
    <div class="bloco"><h3>Retornos mensais - ${escapar(s.nome)}</h3>
    <table class="mensal">${CAB_MENSAL}<tbody>${linhasMensalHTML(r.mensais[s.id])}</tbody></table></div>`).join("") : "";
}

function desenharCorrelacao() {
  const r = ultimoResultado;
  const c = r && r.correlacao;
  if (!c) return;
  const incluir = $("corr-cmp").checked;
  const idx = c.nomes.map((n, i) => i).filter((i) => incluir || c.ativos.includes(c.nomes[i]));
  const tab = $("tab-corr");
  if (idx.length < 2) {
    tab.hidden = true;
    $("nota-corr").textContent = c.ativos.length < 2
      ? "A carteira tem um só ativo. Marque \"incluir comparativos\" ou acrescente ativos para ver a correlação."
      : "";
    return;
  }
  tab.hidden = false;
  const nome = (i) => escapar(c.nomes[i]);
  $("th-corr").innerHTML = `<tr><th></th>${idx.map((j) => `<th>${nome(j)}</th>`).join("")}</tr>`;
  $("tb-corr").innerHTML = idx.map((i) => `<tr><th>${nome(i)}</th>${idx.map((j) => {
    const v = c.matriz[i][j];
    if (i === j) return `<td class="diag">1,00</td>`;
    if (v == null) return `<td class="vazio" title="poucos dias em comum">—</td>`;
    const cor = corRetorno(v, 1);
    return `<td class="${cor.claro ? "claro" : ""}" style="background:${cor.fundo}" title="${nome(i)} × ${nome(j)}">${fmtNum(v)}</td>`;
  }).join("")}</tr>`).join("");
  $("nota-corr").textContent = `Correlação dos retornos diários de ${fmtData(r.periodo.inicio)} a ${fmtData(r.periodo.fim)}. ` +
    "+1: andam juntos; 0: sem relação; −1: andam em sentidos opostos. " +
    (emComparacao() ? "Carteiras muito correlacionadas se comportam quase igual, mesmo com ativos diferentes. "
                    : "Quanto menor a correlação entre os ativos, maior o efeito da diversificação. ") +
    "CDI e IPCA ficam de fora porque quase não variam.";
}

function escapar(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

// ------------------------------------------------------------------ início
async function iniciar() {
  const op = await api("/api/opcoes");
  $("versao").textContent = op.versao !== "dev" ? `· ${op.versao}` : "";
  versaoApp = op.versao;
  comentarioDisponivel = !!op.comentario_ia;
  nomesRebal = Object.fromEntries(op.rebalanceamentos.map((r) => [r.id, r.nome.toLowerCase()]));
  nomesCmp = Object.fromEntries(op.comparativos.map((c) => [c.id, c.nome]));

  const sel = $("rebal");
  sel.innerHTML = op.rebalanceamentos.map((r) => `<option value="${r.id}">${r.nome}</option>`).join("");
  sel.value = estado.rebal;
  const atualizarBH = () => { $("lb-bh").style.visibility = estado.rebal === "nenhum" ? "hidden" : "visible"; };
  sel.addEventListener("change", () => { estado.rebal = sel.value; salvar(); atualizarBH(); });
  atualizarBH();

  $("comparativos").innerHTML = op.comparativos.map((c) => `
    <label class="check"><input type="checkbox" value="${c.id}" ${estado.comparativos.includes(c.id) ? "checked" : ""}>
    <span class="amostra" style="background:${corDe(c.id)}"></span>${escapar(c.nome)}</label>`).join("");
  $("comparativos").addEventListener("change", () => {
    estado.comparativos = [...document.querySelectorAll("#comparativos input:checked")].map((i) => i.value);
    salvar();
  });

  document.querySelectorAll("input[name=modo]").forEach((r) => r.addEventListener("change", () => { estado.modo = r.value; salvar(); aplicarModo(); }));
  $("bt-add").addEventListener("click", () => { estado.ativos.push({ ticker: "", peso: "", valor: "" }); salvar(); desenharAtivos(); });
  $("bt-normalizar").addEventListener("click", () => {
    const soma = estado.ativos.reduce((s, a) => s + (parseFloat(a.peso) || 0), 0);
    if (soma <= 0) return;
    estado.ativos.forEach((a) => { a.peso = ((parseFloat(a.peso) || 0) * 100 / soma).toFixed(2); });
    salvar(); desenharAtivos();
  });
  $("imprimir-pb").checked = !!estado.imprimirPB;
  $("aviso-pb").hidden = !estado.imprimirPB;
  $("imprimir-pb").addEventListener("change", () => {
    estado.imprimirPB = $("imprimir-pb").checked; salvar();
    $("aviso-pb").hidden = !estado.imprimirPB;
  });
  for (const [id, chave] of [["aporte", "aporte"], ["freq-aporte", "freqAporte"]]) {
    if (estado[chave] != null) $(id).value = estado[chave];
    $(id).addEventListener("change", () => { estado[chave] = $(id).value; salvar(); });
  }
  $("bt-max").addEventListener("click", () => { if (janelaMax) { $("inicio").value = janelaMax.inicio; $("fim").value = janelaMax.fim; } });
  $("bt-rodar").addEventListener("click", rodar);
  document.querySelectorAll("input[name=unidade]").forEach((r) => r.addEventListener("change", desenharGrafico));
  $("log").addEventListener("change", desenharGrafico);
  $("sel-mensal").addEventListener("change", desenharMensal);
  $("seg-janelas").addEventListener("change", (ev) => { estado.janela = Number(ev.target.value); salvar(); desenharJanelas(); });
  $("corr-cmp").addEventListener("change", desenharCorrelacao);
  let larguraAnterior = window.innerWidth;
  addEventListener("resize", () => { if ((window.innerWidth < 640) !== (larguraAnterior < 640)) { desenharGrafico(); desenharJanelas(); } larguraAnterior = window.innerWidth; });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => ultimoResultado && mostrarResultado(ultimoResultado, false));

  $("sel-salva").addEventListener("change", async (ev) => {
    const id = ev.target.value ? Number(ev.target.value) : null;
    estado.salvaId = id;
    $("bt-excluir").disabled = id == null;
    salvar();
    if (id == null) return;
    try { const c = await api(`/api/carteiras/${id}`); aplicarConfig(c.dados); aviso(`"${c.nome}" aberta.`); }
    catch (e) { aviso(e.message); }
  });
  $("lista-comparar").addEventListener("change", () => {
    estado.comparar = [...document.querySelectorAll("#lista-comparar input:checked")].map((i) => i.value);
    salvar(); limitarComparar();
  });
  $("bt-comparar").addEventListener("click", compararCarteiras);
  $("bt-comentar").addEventListener("click", () => comentar(false));
  $("sub-id").addEventListener("change", avaliarSubstituto);
  $("sub-id").addEventListener("input", () => { $("sub-usar").disabled = true; });
  $("sub-id").addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); avaliarSubstituto(); } });
  $("sub-usar").addEventListener("click", () => definirSubstituto(idSubstituto()));
  $("sub-remover").addEventListener("click", () => definirSubstituto(null));
  $("imp-arquivo").addEventListener("change", (ev) => analisarArquivoImportacao(ev.target.files[0]));
  $("imp-coluna").addEventListener("change", mostrarAmostraImportacao);
  $("imp-confirmar").addEventListener("click", confirmarImportacao);
  $("bt-importar-novo").addEventListener("click", () => abrirImportacao(""));
  $("lista-importados").addEventListener("click", (ev) => {
    const b = ev.target.closest("button");
    if (b?.dataset.trocar) abrirImportacao(b.dataset.trocar);
    if (b?.dataset.remover) removerImportado(b.dataset.remover);
  });
  carregarImportados().catch(() => {});
  $("bt-pdf").addEventListener("click", () => { $("erro-pdf").textContent = ""; baixarPDF(); });
  $("bt-imprimir").addEventListener("click", () => {
    prepararImpressao($("imprimir-pb").checked ? "pb" : "cor");
    // print() precisa ser chamado dentro do próprio toque: o Safari do iOS ignora a chamada
    // se ela vier depois de um setTimeout. O redesenho do gráfico acima é síncrono.
    window.print();
    // No desktop o print() bloqueia até fechar a janela; no iOS volta na hora. A tela é
    // restaurada pelo afterprint, pela mudança da mídia "print" ou, em último caso, no
    // primeiro toque depois que a janela de impressão fechar.
    setTimeout(() => addEventListener("pointerdown", restaurarDepoisDeImprimir, { once: true }), 1500);
  });
  // Ctrl+P / "Imprimir" do menu do navegador também funcionam: prepara antes e restaura depois
  addEventListener("beforeprint", () => { if (!impressao) prepararImpressao($("imprimir-pb").checked ? "pb" : "cor"); });
  addEventListener("afterprint", restaurarDepoisDeImprimir);
  const midiaImpressao = matchMedia("print");
  midiaImpressao.addEventListener?.("change", (e) => {
    if (e.matches && !impressao) prepararImpressao($("imprimir-pb").checked ? "pb" : "cor");
    if (!e.matches) restaurarDepoisDeImprimir();
  });
  $("bt-exportar-csv").addEventListener("click", () => {
    if (ultimoResultado) exportarCSV(ultimoResultado, { versao: versaoApp, parametros: parametrosDoPedido(ultimoPedido) });
  });
  $("bt-salvar").addEventListener("click", salvarAtual);
  $("bt-salvar-como").addEventListener("click", salvarComo);
  $("bt-excluir").addEventListener("click", excluirAtual);
  $("bt-importar").addEventListener("click", () => $("arq-importar").click());
  $("arq-importar").addEventListener("change", (ev) => { if (ev.target.files[0]) importarArquivo(ev.target.files[0]); ev.target.value = ""; });

  aplicarModo();
  atualizarJanela();
  carregarSalvas().catch((e) => aviso("Não foi possível carregar as carteiras salvas: " + e.message));
}

iniciar().catch((e) => { $("erro").textContent = "Falha ao iniciar: " + e.message; });
