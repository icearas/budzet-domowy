// Budżet domowy: frontend bez kroku budowania (ES modules, czyste DOM API).
import { svg, catIcon } from "./icons.js";

const MONTHS = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień", "wrzesień", "październik", "listopad", "grudzień"];
const MONTHS_SHORT = ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru"];
const PALETTE = ["#12a150", "#3b82f6", "#a78bfa", "#f59e0b", "#ec4899", "#06b6d4", "#84cc16", "#f97316", "#6366f1", "#14b8a6", "#e11d48", "#94a3b8"];
const EMOJI = ["🏠", "🔑", "⚡", "💧", "🔥", "📱", "📺", "🛒", "🍽️", "☕", "⛽", "🚗", "🚲", "🅿️", "🚆", "✈️", "🏖️", "🎄", "🎁", "🎉", "👗", "👟", "💄", "🦷", "💊", "💆", "🏋️", "🧸", "🍼", "🎓", "📚", "🐶", "🛡️", "💳", "🏦", "💼", "💰", "💵", "➕", "📉", "🔧", "🧾", "🌬️", "🎲", "🎒", "👜", "👩", "👨", "🔁", "📁"];
const COLORS = ["#12a150", "#0f7a4f", "#e0a526", "#2f9e77", "#15803d", "#0e9aa7", "#3b82c4", "#5b6ee1", "#9b7bd4", "#d9467a", "#8a6d5a", "#8a8f98"];

const state = { user: null, tree: [], cats: new Map(), yearMode: "actual" };
const now = new Date();
const curY = now.getFullYear();
const curM = now.getMonth() + 1;

// ---------- pomocnicze ----------
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function fmt(cents, { sign = false, short = false } = {}) {
  const v = (cents || 0) / 100;
  const s = new Intl.NumberFormat("pl-PL", { minimumFractionDigits: short ? 0 : 2, maximumFractionDigits: short ? 0 : 2 }).format(Math.abs(v));
  const pre = v < 0 ? "−" : sign && v > 0 ? "+" : "";
  return `${pre}${s} zł`;
}
function parseMoney(str) {
  if (str == null) return null;
  let s = String(str).replace(/\s|zł|pln/gi, "").replace("−", "-");
  if (!s) return null;
  if (s.includes(",") && s.includes(".")) s = s.lastIndexOf(",") > s.lastIndexOf(".") ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  else s = s.replace(",", ".");
  const n = Number(s);
  return Number.isFinite(n) ? Math.round(n * 100) : null;
}
const centsToInput = (c) => (c ? (c / 100).toFixed(2).replace(".", ",").replace(",00", "") : "");
const iso = (d) => d.toISOString().slice(0, 10);
const todayIso = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return iso(d); };
const MONTHS_GEN = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września", "października", "listopada", "grudnia"];
function fmtDate(isoStr) {
  const [y, m, d] = isoStr.split("-").map(Number);
  return `${d} ${MONTHS_GEN[m - 1]} ${y}`;
}
function shiftMonth(y, m, d) { const t = y * 12 + (m - 1) + d; return [Math.floor(t / 12), (t % 12) + 1]; }

async function api(path, opts = {}) {
  const init = { credentials: "same-origin", headers: {}, ...opts };
  if (opts.json !== undefined) {
    init.body = JSON.stringify(opts.json);
    init.headers["Content-Type"] = "application/json";
    init.method = opts.method || "POST";
  }
  const res = await fetch(path, init);
  if (res.status === 401 && !path.endsWith("/login")) { state.user = null; renderLogin(); throw new Error("Zaloguj się."); }
  const ct = res.headers.get("content-type") || "";
  const body = ct.includes("json") ? await res.json() : await res.text();
  if (!res.ok) throw new Error((body && body.detail) || `Błąd ${res.status}`);
  return body;
}

let toastTimer;
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 2600);
}

async function loadCategories() {
  state.tree = await api("/api/categories?all=1");
  state.cats.clear();
  for (const g of state.tree) {
    state.cats.set(g.id, { ...g, group: g });
    for (const c of g.children) state.cats.set(c.id, { ...c, group: g });
  }
}

function categoryOptions(selected, { kind = null, allowEmpty = true, emptyLabel = "— bez kategorii —" } = {}) {
  let html = allowEmpty ? `<option value="">${emptyLabel}</option>` : "";
  const kindName = { income: "Przychody", expense: "Wydatki", transfer: "Przelewy" };
  for (const k of ["expense", "income", "transfer"]) {
    if (kind && kind !== k) continue;
    for (const g of state.tree.filter((g) => g.kind === k && !g.archived)) {
      html += `<optgroup label="${esc(g.name)} · ${kindName[k]}">`;
      html += `<option value="${g.id}" ${selected == g.id ? "selected" : ""}>${esc(g.name)} (ogólne)</option>`;
      for (const c of g.children.filter((c) => !c.archived || c.id == selected))
        html += `<option value="${c.id}" ${selected == c.id ? "selected" : ""}>${esc(c.name)}</option>`;
      html += `</optgroup>`;
    }
  }
  return html;
}

function chip(icon, color) {
  return `<span class="chip" style="background:${esc(color)}1f;color:${esc(color)}">${catIcon(icon)}</span>`;
}

// ---------- wykresy (SVG) ----------
function donut(segments, centerTop, centerBottom, size = 170) {
  const total = segments.reduce((a, s) => a + s.value, 0);
  const r = 62, c = 2 * Math.PI * r;
  let off = 0;
  const arcs = total ? segments.map((s) => {
    const len = (s.value / total) * c;
    const gap = segments.length > 1 ? Math.min(2, len / 3) : 0;
    const el = `<circle r="${r}" cx="85" cy="85" fill="none" stroke="${s.color}" stroke-width="22" stroke-dasharray="${Math.max(len - gap, 0)} ${c}" stroke-dashoffset="${-off}" transform="rotate(-90 85 85)"><title>${esc(s.label)}: ${fmt(s.value)}</title></circle>`;
    off += len;
    return el;
  }).join("") : `<circle r="${r}" cx="85" cy="85" fill="none" stroke="var(--line)" stroke-width="22"/>`;
  return `<svg class="chart-svg" viewBox="0 0 170 170" width="${size}" height="${size}" role="img">${arcs}
    <text x="85" y="82" text-anchor="middle" style="fill:var(--ink);font-size:16px;font-weight:700">${esc(centerTop)}</text>
    <text x="85" y="101" text-anchor="middle">${esc(centerBottom)}</text></svg>`;
}

function legend(segments) {
  const total = segments.reduce((a, s) => a + s.value, 0) || 1;
  return `<div class="legend">${segments.map((s) => `<div><i style="background:${s.color}"></i><span>${esc(s.label)}</span>
    <span class="num muted">${fmt(s.value, { short: true })} · ${Math.round((s.value / total) * 100)}%</span></div>`).join("")}</div>`;
}

function topN(items, n = 6) {
  if (items.length <= n) return items;
  const rest = items.slice(n - 1).reduce((a, s) => a + s.value, 0);
  return [...items.slice(0, n - 1), { label: "Pozostałe", value: rest, color: "#9aa1b0" }];
}

function barChart(months, mode, highlight) {
  const W = 640, H = 230, pad = { l: 44, r: 8, t: 34, b: 26 };
  const exp = months.map((m) => m[`${mode}_expense`]);
  const inc = months.map((m) => m[`${mode}_income`]);
  const max = Math.max(1, ...exp, ...inc);
  const step = niceStep(max / 4);
  const top = Math.ceil(max / step) * step;
  const cw = (W - pad.l - pad.r) / 12, bw = Math.min(26, cw * 0.55);
  const y = (v) => H - pad.b - (v / top) * (H - pad.t - pad.b);
  let g = "";
  for (let v = 0; v <= top; v += step) {
    g += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)" stroke-dasharray="${v ? "3 4" : ""}"/>`;
    g += `<text x="${pad.l - 6}" y="${y(v) + 4}" text-anchor="end">${v >= 100000 ? Math.round(v / 100000) + "k" : Math.round(v / 100)}</text>`;
  }
  let incPath = "";
  for (let i = 0; i < 12; i++) {
    const x = pad.l + i * cw + cw / 2;
    const hl = i + 1 === highlight;
    const h = H - pad.b - y(exp[i]);
    g += `<rect x="${x - bw / 2}" y="${y(exp[i])}" width="${bw}" height="${Math.max(h, 0)}" rx="7" fill="${hl ? "var(--accent-dark)" : "url(#gbar)"}"><title>${MONTHS[i]}: wydatki ${fmt(exp[i])}, przychody ${fmt(inc[i])}</title></rect>`;
    if (hl && exp[i]) {
      const tx = Math.min(Math.max(x, pad.l + 46), W - 50);
      g += `<rect x="${tx - 46}" y="${y(exp[i]) - 30}" width="92" height="22" rx="8" fill="var(--accent-soft)"/><text x="${tx}" y="${y(exp[i]) - 15}" text-anchor="middle" style="fill:var(--accent-dark);font-weight:700;font-size:12px">${fmt(exp[i], { short: true })}</text>`;
    }
    if (inc[i]) incPath += `${incPath ? "L" : "M"}${x},${y(inc[i])} `;
    g += `<text x="${x}" y="${H - 8}" text-anchor="middle" style="${hl ? "fill:var(--ink);font-weight:700" : ""}">${MONTHS_SHORT[i]}</text>`;
  }
  const dots = inc.map((v, i) => v ? `<circle cx="${pad.l + i * cw + cw / 2}" cy="${y(v)}" r="3.5" fill="var(--surface)" stroke="#3b82f6" stroke-width="2"/>` : "").join("");
  return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" preserveAspectRatio="xMidYMid meet">
    <defs><linearGradient id="gbar" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#4cc58c"/><stop offset="1" stop-color="#a8e6c7"/></linearGradient></defs>
    ${g}<path d="${incPath}" fill="none" stroke="#3b82f6" stroke-width="2" stroke-dasharray="5 4"/>${dots}</svg>
    <div class="row small muted" style="margin-top:6px"><span><b style="color:#4cc58c">■</b> wydatki</span><span><b style="color:#3b82f6">- -</b> przychody</span></div>`;
}
function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1))));
  const n = raw / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}

function ring(pct, label) {
  const r = 58, c = 2 * Math.PI * r, v = Math.min(Math.max(pct, 0), 100);
  const color = pct > 100 ? "var(--neg)" : "url(#gring)";
  return `<svg class="chart-svg" viewBox="0 0 150 150" width="150" height="150">
    <defs><linearGradient id="gring" x1="0" x2="1"><stop offset="0" stop-color="#12a150"/><stop offset="1" stop-color="#5fd3a0"/></linearGradient></defs>
    <circle r="${r}" cx="75" cy="75" fill="none" stroke="var(--line)" stroke-width="14"/>
    <circle r="${r}" cx="75" cy="75" fill="none" stroke="${color}" stroke-width="14" stroke-linecap="round" stroke-dasharray="${(v / 100) * c} ${c}" transform="rotate(-90 75 75)"/>
    <text x="75" y="76" text-anchor="middle" style="fill:var(--ink);font-size:26px;font-weight:800">${Math.round(pct)}%</text>
    <text x="75" y="96" text-anchor="middle">${esc(label)}</text></svg>`;
}

function hero({ hello, lead, label, cents, delta, deltaText, badge, art = "👛" }) {
  const v = fmt(cents).replace(" zł", "");
  const [whole, dec] = v.split(",");
  return `<section class="hero">
    ${badge ? `<span class="badge">${esc(badge)}</span>` : ""}
    <p class="hello">${esc(hello)}</p><p class="lead">${esc(lead)}</p>
    <div class="lbl">${esc(label)}</div>
    <div class="big num">${whole}<small>,${dec} zł</small></div>
    ${delta !== undefined ? `<div class="delta"><b class="${delta < 0 ? "down" : ""}">${delta < 0 ? "↓" : "↑"} ${fmt(Math.abs(delta), { short: true })}</b> ${esc(deltaText)}</div>` : ""}
    <span class="art" aria-hidden="true">${catIcon(art)}</span></section>`;
}

function greeting() {
  const h = new Date().getHours();
  const name = state.user ? state.user[0].toUpperCase() + state.user.slice(1) : "";
  return `${h < 5 || h >= 18 ? "Dobry wieczór" : "Dzień dobry"}, ${name}`;
}

function quickActions(y, m) {
  const items = [
    ["exp", "➖", "#fdecea", "Wydatek"], ["inc", "➕", "#e2f6ea", "Przychód"],
    [`#/import`, "📥", "#e8f0fe", "Import"], [`#/plan`, "🎯", "#f3ecff", "Plan"], ["#/kategorie", "🏷️", "#fff4e0", "Kategorie"],
  ];
  return `<div class="quick">${items.map(([k, i, bg, l]) => k.startsWith("#")
    ? `<a href="${k}"><span class="qi" style="background:${bg}">${catIcon(i)}</span>${l}</a>`
    : `<button type="button" data-q="${k}"><span class="qi" style="background:${bg}">${catIcon(i)}</span>${l}</button>`).join("")}</div>`;
}
function bindQuick(el) {
  $$("[data-q]", el).forEach((b) => b.addEventListener("click", () => openTxModal(null, b.dataset.q)));
}

function catList(items, total) {
  const max = Math.max(1, ...items.map((x) => x.value));
  return `<div class="cat-list">${items.map((x, i) => {
    const col = x.color || PALETTE[i % PALETTE.length];
    return `<div class="it"${x.id ? ` data-cat="${x.id}" role="link" tabindex="0"` : ""}>${chip(x.icon || "•", col)}<div style="min-width:0"><div class="row spread small" style="flex-wrap:nowrap"><b style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(x.name)}</b>
      <span class="muted">${total ? Math.round((x.value / total) * 100) + "%" : ""}</span></div><div class="bar"><i style="width:${(x.value / max) * 100}%;background:${col}"></i></div></div>
      <b class="num small">${fmt(x.value, { short: true })}</b></div>`;
  }).join("")}</div>`;
}

function progress(plan, actual, kind) {
  if (!plan) return actual ? `<span class="tag warn">poza planem</span>` : "";
  const pct = Math.round((actual / plan) * 100);
  let cls = "";
  if (kind === "expense") cls = pct > 100 ? "over" : pct > 85 ? "mid" : "";
  return `<div class="row" style="gap:8px;flex-wrap:nowrap"><div class="bar" style="flex:1"><i class="${cls}" style="width:${Math.min(pct, 100)}%"></i></div><span class="small num muted" style="width:40px;text-align:right">${pct}%</span></div>`;
}

// ---------- powłoka ----------
const NAV = [
  ["rok", "chart-column", "Przegląd roku"],
  ["miesiac", "calendar-days", "Przegląd miesiąca"],
  ["plan", "target", "Planowanie"],
  ["transakcje", "receipt", "Transakcje"],
  ["kredyt", "house", "Kredyt"],
  ["kategorie", "tag", "Kategorie"],
  ["import", "download", "Import danych"],
  ["ustawienia", "settings", "Ustawienia i kopie"],
];
const TABS = [["rok", "chart-column", "Rok"], ["miesiac", "calendar-days", "Miesiąc"], ["plan", "target", "Plan"], ["transakcje", "receipt", "Transakcje"], ["wiecej", "menu", "Więcej"]];
const LOGO = `<svg class="brand-mark" viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" rx="16" fill="#0f7a4f"/><path d="M14 44h36M20 44V30M30 44V22M40 44V27M50 44V18" stroke="#fff" stroke-width="5" stroke-linecap="round"/></svg>`;

function renderShell() {
  const app = $("#app");
  app.className = "";
  app.innerHTML = `
  <div class="shell">
    <aside class="sidebar">
      <div class="brand">${LOGO}<span>Budżet</span></div>
      <nav class="nav">${NAV.map(([k, i, l]) => `<a href="#/${k}" data-k="${k}"><span class="ico">${svg(i)}</span>${l}</a>`).join("")}</nav>
      <div class="spacer"></div>
      <button class="btn primary" data-add>${svg("plus")} Dodaj transakcję</button>
    </aside>
    <header class="topbar"><div class="brand">${LOGO}<span>Budżet</span></div><button class="btn sm" data-add>${svg("plus")} Dodaj</button></header>
    <main class="main" id="view"></main>
    <nav class="tabbar">${TABS.map(([k, i, l]) => `<a href="#/${k}" data-k="${k}"><span class="ico">${svg(i)}</span>${l}</a>`).join("")}</nav>
    <button class="btn primary fab" data-add aria-label="Dodaj transakcję">${svg("plus")}</button>
  </div>`;
  $$("[data-add]").forEach((b) => b.addEventListener("click", () => openTxModal(null)));
}

function setActive(key) {
  const tabKey = ["kredyt", "kategorie", "import", "ustawienia", "wiecej"].includes(key) ? "wiecej" : key;
  $$(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.k === key));
  $$(".tabbar a").forEach((a) => a.classList.toggle("active", a.dataset.k === tabKey));
}

function head(eyebrow, title, actions = "") {
  return `<div class="page-head"><div class="eyebrow">${esc(eyebrow)}</div><div class="head-actions">${actions}</div><h1>${title}</h1></div>`;
}

// ---------- router ----------
async function route() {
  if (!state.user) return;
  const parts = location.hash.replace(/^#\/?/, "").split("?")[0].split("/").filter(Boolean);
  const [view = "rok", a, b] = parts;
  setActive(view);
  const el = $("#view");
  try {
    if (view === "rok") await viewYear(el, +a || curY);
    else if (view === "miesiac") await viewMonth(el, +a || curY, +b || curM);
    else if (view === "plan" && (a === "rok" || !a)) await viewPlanYear(el, +b || (curM === 12 ? curY + 1 : curY));
    else if (view === "plan") await viewPlan(el, +a || curY, +b || curM);
    else if (view === "transakcje") await viewTransactions(el, +a || curY, b === undefined ? curM : +b);
    else if (view === "kredyt") await viewLoan(el);
    else if (view === "kategorie") await viewCategories(el);
    else if (view === "import") await viewImport(el);
    else if (view === "ustawienia") await viewSettings(el);
    else if (view === "wiecej") viewMore(el);
    else location.hash = "#/rok";
  } catch (e) {
    el.innerHTML = `<div class="card empty">${esc(e.message)}</div>`;
  }
  window.scrollTo(0, 0);
}

function rerender() { route(); }

// ---------- widok: rok ----------
async function viewYear(el, year) {
  const d = await api(`/api/years/${year}`);
  const noActual = !d.totals.actual_income && !d.totals.actual_expense;
  const hasPlan = d.totals.plan_income || d.totals.plan_expense;
  const mode = state.yearModeChosen ? state.yearMode : (noActual && hasPlan ? "plan" : "actual");
  const t = d.totals;
  const inc = t[`${mode}_income`], exp = t[`${mode}_expense`], bal = inc - exp;
  const incSeg = topN(d.income[mode].map((x, i) => ({ label: `${x.name} · ${x.group}`, value: x.value, color: PALETTE[i % PALETTE.length] })));
  const byGroup = new Map();
  for (const x of d.expense[mode]) byGroup.set(x.group, (byGroup.get(x.group) || 0) + x.value);
  const expSeg = [...byGroup].sort((a, b) => b[1] - a[1]).map(([g, v], i) => ({ label: g, value: v, color: PALETTE[i % PALETTE.length] }));
  const allExp = d.expense[mode].filter((x) => x.value > 0).map((x, i) => ({ ...x, color: PALETTE[i % PALETTE.length] }));
  const expLimit = matchMedia("(min-width: 900px)").matches ? 12 : 10;
  const expMore = allExp.length > expLimit
    ? `<button class="more-btn" id="exp-more">${state.expAll ? "Zwiń ▴" : `Pokaż wszystkie (${allExp.length}) ▾`}</button>` : "";
  const lastClosing = [...d.months].reverse().find((m) => m[`${mode}_income`] || m[`${mode}_expense`]);
  const hl = year === curY ? curM : lastClosing?.month;

  el.innerHTML = head(greeting(), `Rok ${year}`, `
      <div class="seg" id="mode"><button data-m="actual" class="${mode === "actual" ? "on" : ""}">Wykonanie</button><button data-m="plan" class="${mode === "plan" ? "on" : ""}">Plan</button></div>
      <div class="period"><button data-y="-1" aria-label="Poprzedni rok">‹</button><span>${year}</span><button data-y="1" aria-label="Następny rok">›</button></div>`) +
    hero({ hello: `Twój rok ${year}`, lead: mode === "actual" ? "Tak wyglądają Wasze finanse od początku roku." : "Tak wygląda plan na cały rok.",
      label: lastClosing ? `Narastająco do: ${MONTHS[lastClosing.month - 1]}` : "Narastająco", cents: lastClosing ? lastClosing.closing[mode] : 0,
      delta: bal, deltaText: "bilans roku (przychody minus wydatki)", badge: bal >= 0 ? "✓ Na plusie" : "Na minusie", art: "🌱" }) + `
    <div class="grid kpi">
      <div class="card" style="--bar:var(--pos)"><div class="label">Przychody</div><div class="value num">${fmt(inc)}</div><div class="sub">${mode === "actual" ? `plan: ${fmt(t.plan_income, { short: true })}` : `wykonanie: ${fmt(t.actual_income, { short: true })}`}</div></div>
      <div class="card" style="--bar:var(--neg)"><div class="label">Wydatki</div><div class="value num">${fmt(exp)}</div><div class="sub">${mode === "actual" ? `plan: ${fmt(t.plan_expense, { short: true })}` : `wykonanie: ${fmt(t.actual_expense, { short: true })}`}</div></div>
      <div class="card" style="--bar:#3b82f6"><div class="label">Stopa oszczędności</div><div class="value num">${inc ? Math.round((bal / inc) * 100) : 0}%</div><div class="sub">część przychodów, która została</div></div>
    </div>
    <div class="card" style="margin-bottom:14px"><h2>Miesiąc po miesiącu</h2>${barChart(d.months, mode, hl)}</div>
    <div class="grid two">
      <div class="card"><h2>Struktura wydatków</h2>${expSeg.length ? `<div class="donut-wrap">${donut(expSeg, fmt(exp, { short: true }), "wydatki")}${legend(expSeg)}</div>` : `<div class="empty">Brak wydatków</div>`}</div>
      <div class="card"><h2>Struktura przychodów</h2>${incSeg.length ? `<div class="donut-wrap">${donut(incSeg, fmt(inc, { short: true }), "przychody")}${legend(incSeg)}</div>` : `<div class="empty">Brak przychodów</div>`}</div>
    </div>
    <div class="grid two">
      <div class="card"><h2>Wydatki wg kategorii</h2>${allExp.length ? `<div id="exp-list" class="${state.expAll ? "" : "collapsed"}">${catList(allExp, exp)}</div>` + expMore : `<div class="empty">Brak danych</div>`}</div>
      <div class="card"><h2>Zestawienie miesięczne</h2><div class="table-wrap"><table class="table">
        <thead><tr><th>Miesiąc</th><th class="r hide-sm">Przychody</th><th class="r">Wydatki</th><th class="r">Wynik</th></tr></thead>
        <tbody>${d.months.map((m) => {
          const i = m[`${mode}_income`], e = m[`${mode}_expense`];
          if (!i && !e) return "";
          return `<tr data-month="${m.month}" style="cursor:pointer"><td>${MONTHS[m.month - 1]}</td><td class="r num pos">${fmt(i, { short: true })}</td><td class="r num neg">−${fmt(e, { short: true })}</td><td class="r num ${i - e >= 0 ? "pos" : "neg"}"><b>${fmt(i - e, { short: true, sign: true })}</b></td></tr>`;
        }).join("") || `<tr><td colspan="4" class="empty">Brak danych w tym roku</td></tr>`}</tbody>
      </table></div></div>
    </div>`;
  $$("#exp-list .it", el).forEach((it, i) => i >= expLimit && it.classList.add("extra"));
  $$("#exp-list [data-cat]", el).forEach((it) => it.addEventListener("click", () => (location.hash = `#/transakcje/${year}/0?k=${it.dataset.cat}`)));
  $("#exp-more", el)?.addEventListener("click", (e) => {
    state.expAll = !state.expAll;
    $("#exp-list", el).classList.toggle("collapsed", !state.expAll);
    e.target.textContent = state.expAll ? "Zwiń ▴" : `Pokaż wszystkie (${allExp.length}) ▾`;
  });
  $$("#mode button", el).forEach((b) => b.addEventListener("click", () => { state.yearMode = b.dataset.m; state.yearModeChosen = true; rerender(); }));
  $$("[data-y]", el).forEach((b) => b.addEventListener("click", () => (location.hash = `#/rok/${year + +b.dataset.y}`)));
  $$("tr[data-month]", el).forEach((tr) => tr.addEventListener("click", () => (location.hash = `#/miesiac/${year}/${tr.dataset.month}`)));
}

function periodNav(view, y, m) {
  return `<div class="period"><button data-p="-1" aria-label="Poprzedni miesiąc">‹</button><span>${MONTHS[m - 1]} ${y}</span><button data-p="1" aria-label="Następny miesiąc">›</button></div>`;
}
function bindPeriod(el, view, y, m) {
  $$("[data-p]", el).forEach((b) => b.addEventListener("click", () => {
    const [ny, nm] = shiftMonth(y, m, +b.dataset.p);
    location.hash = `#/${view}/${ny}/${nm}`;
  }));
}

// ---------- widok: miesiąc ----------
async function viewMonth(el, y, m) {
  const [d, txs] = await Promise.all([api(`/api/months/${y}/${m}`), api(`/api/transactions?year=${y}&month=${m}&limit=8`)]);
  const t = d.totals;
  const expGroups = d.groups.filter((g) => g.kind === "expense" && (g.actual || g.plan));
  const subs = expGroups.flatMap((g) => g.items.filter((i) => i.actual > 0).map((i) => ({ ...i, group: g.name })));
  subs.sort((a, b) => b.actual - a.actual);
  const mexpLimit = matchMedia("(min-width: 900px)").matches ? 12 : 10;
  const mexpMore = subs.length > mexpLimit
    ? `<button class="more-btn" id="mexp-more">${state.mexpAll ? "Zwiń ▴" : `Pokaż wszystkie (${subs.length}) ▾`}</button>` : "";
  const seg = topN(subs.map((i, k) => ({ label: i.name, value: i.actual, color: PALETTE[k % PALETTE.length] })));
  if (d.uncategorized.expense) seg.push({ label: "Bez kategorii", value: d.uncategorized.expense, color: "#94a3b8" });
  const planned = expGroups.flatMap((g) => g.items.filter((i) => i.plan).map((i) => ({ ...i, group: g.name })))
    .sort((a, b) => b.actual / b.plan - a.actual / a.plan).slice(0, 6);
  const pct = t.plan_expense ? (t.actual_expense / t.plan_expense) * 100 : 0;
  const change = d.closing.actual - d.opening.actual;
  const isCur = y === curY && m === curM;
  const over = t.plan_expense && t.actual_expense > t.plan_expense;

  el.innerHTML = head(greeting(), `${MONTHS[m - 1][0].toUpperCase() + MONTHS[m - 1].slice(1)} ${y}`, periodNav("miesiac", y, m)) +
    hero({ hello: isCur ? "Tak wygląda ten miesiąc" : `Podsumowanie: ${MONTHS[m - 1]} ${y}`, lead: over ? "Wydatki są ponad planem, warto zerknąć na kategorie." : "Budżet trzyma się planu. Tak trzymać!",
      label: "Narastająco od startu", cents: d.closing.actual, delta: change, deltaText: "w tym miesiącu",
      badge: over ? "Ponad plan" : "✓ W planie", art: "👛" }) +
    quickActions(y, m) +
    (!t.actual_income && !t.actual_expense ? `<div class="note" style="margin:0 0 14px">ℹ️ <span>W tym miesiącu nie ma jeszcze transakcji, więc wykonanie wynosi 0. Plan: przychody ${fmt(t.plan_income, { short: true })}, wydatki ${fmt(t.plan_expense, { short: true })}. <a href="#/import">Zaimportuj CSV</a> albo dodaj wydatek.</span></div>` : "") + `
    <div class="grid kpi">
      <div class="card" style="--bar:var(--pos)"><div class="label">Przychody</div><div class="value num pos">${fmt(t.actual_income)}</div><div class="sub">plan: ${fmt(t.plan_income, { short: true })}</div></div>
      <div class="card" style="--bar:var(--neg)"><div class="label">Wydatki</div><div class="value num">${fmt(t.actual_expense)}</div><div class="sub">plan: ${fmt(t.plan_expense, { short: true })}</div></div>
      <div class="card" style="--bar:#3b82f6"><div class="label">Bilans miesiąca</div><div class="value num ${t.actual_income - t.actual_expense >= 0 ? "pos" : "neg"}">${fmt(t.actual_income - t.actual_expense, { sign: true })}</div><div class="sub">wg planu: ${fmt(t.plan_income - t.plan_expense, { sign: true, short: true })}</div></div>
    </div>
    ${d.transfers.out || d.transfers.in ? `<div class="note" style="margin:0 0 14px">${svg("repeat")} <span><b>Przelewy własne</b> (nie liczą się do przychodów i wydatków): wysłane ${fmt(d.transfers.out, { short: true })}, otrzymane ${fmt(d.transfers.in, { short: true })}, netto ${fmt(d.transfers.out - d.transfers.in, { sign: true, short: true })} przesunięte na inne konta (np. oszczędności). <a href="#/transakcje/${y}/${m}?k=${state.tree.find((g) => g.kind === "transfer")?.id || ""}">Pokaż</a></span></div>` : ""}
    ${d.uncategorized.count ? `<a class="card row spread" href="#/transakcje/${y}/${m}?bez" style="margin-bottom:14px;text-decoration:none;border-color:#f59e0b"><span>⚠️ <b>${d.uncategorized.count}</b> transakcji bez kategorii</span><span class="btn sm">Przypisz</span></a>` : ""}
    <div class="grid two">
      <div class="card"><h2>Wydatki w tym miesiącu</h2>${seg.length ? `<div class="donut-wrap">${donut(seg, fmt(t.actual_expense, { short: true }), "wydano")}${legend(seg)}</div>` : `<div class="empty">Brak wydatków w tym miesiącu</div>`}</div>
      <div class="card"><h2>Realizacja budżetu <a class="btn sm" href="#/plan/${y}/${m}">Planuj</a></h2>
        ${t.plan_expense ? `<div class="ring-wrap">${ring(pct, "budżetu")}<div class="stack">${planned.map((i) => `
          <div><div class="row spread small" style="flex-wrap:nowrap"><span class="cat"><span class="ci">${catIcon(i.icon)}</span>${esc(i.name)}</span><span class="num"><b>${fmt(i.actual, { short: true })}</b> <span class="muted">/ ${fmt(i.plan, { short: true })}</span></span></div>${progress(i.plan, i.actual, "expense")}</div>`).join("")}</div></div>
          <div class="note ${over ? "bad" : ""}">${over ? "⚠️" : "🏆"} <span><b>${over ? "Uwaga, ponad plan." : "Idzie dobrze!"}</b> Wydano ${Math.round(pct)}% zaplanowanych wydatków (${fmt(t.actual_expense, { short: true })} z ${fmt(t.plan_expense, { short: true })}).</span></div>`
        : `<div class="empty">Brak planu na ten miesiąc. <a href="#/plan/${y}/${m}">Zaplanuj</a></div>`}</div>
    </div>
    <div class="grid two">
      <div class="card"><h2>Ostatnie transakcje <a class="btn sm" href="#/transakcje/${y}/${m}">Wszystkie</a></h2>${txList(txs)}</div>
      <div class="card"><h2>Wydatki wg kategorii</h2>${subs.length ? `<div id="mexp-list" class="${state.mexpAll ? "" : "collapsed"}">${catList(subs.map((i, k) => ({ id: i.id, name: i.name, icon: i.icon, value: i.actual, color: PALETTE[k % PALETTE.length] })), t.actual_expense)}</div>` + mexpMore : `<div class="empty">Brak danych</div>`}</div>
    </div>`;
  bindPeriod(el, "miesiac", y, m);
  $$("#mexp-list .it", el).forEach((it, i) => i >= mexpLimit && it.classList.add("extra"));
  $$("#mexp-list [data-cat]", el).forEach((it) => it.addEventListener("click", () => (location.hash = `#/transakcje/${y}/${m}?k=${it.dataset.cat}`)));
  $("#mexp-more", el)?.addEventListener("click", (e) => {
    state.mexpAll = !state.mexpAll;
    $("#mexp-list", el).classList.toggle("collapsed", !state.mexpAll);
    e.target.textContent = state.mexpAll ? "Zwiń ▴" : `Pokaż wszystkie (${subs.length}) ▾`;
  });
  bindTxList(el, txs);
  bindQuick(el);
}

// ---------- widok: plan ----------
async function viewPlan(el, y, m) {
  const d = await api(`/api/months/${y}/${m}`);
  const t = d.totals;
  const planBal = t.plan_income - t.plan_expense;
  const kinds = [["income", "Przychody"], ["expense", "Wydatki"]];
  const sections = kinds.map(([kind, title]) => {
    const groups = d.groups.filter((g) => g.kind === kind);
    return `<div class="card" style="margin-bottom:14px"><h2>${title}</h2>
      ${groups.map((g) => {
        const cat = state.cats.get(g.id);
        const children = cat ? state.tree.find((x) => x.id === g.id).children.filter((c) => !c.archived) : [];
        const byId = new Map(g.items.map((i) => [i.id, i]));
        const rows = children.map((c) => byId.get(c.id) || { id: c.id, name: c.name, icon: c.icon, plan: 0, actual: 0 });
        const general = byId.get(g.id);
        if (general) rows.push(general);
        return `<div style="margin-bottom:16px"><div class="group-head">${chip(g.icon, g.color)}<span class="name">${esc(g.name)}</span>
            <span class="num small"><b>${fmt(g.actual, { short: true })}</b> <span class="muted">/ ${fmt(g.plan, { short: true })}</span></span></div>
          <div class="plan-row head"><span>Pozycja</span><span class="r">Plan</span><span class="r">Wykonanie</span><span class="r">Różnica</span><span>Realizacja</span></div>
          ${rows.map((i) => {
            const diff = kind === "expense" ? i.plan - i.actual : i.actual - i.plan;
            return `<div class="plan-row"><span class="cat"><span class="ci">${catIcon(i.icon)}</span>${esc(i.name)}</span>
              <input inputmode="decimal" data-cat="${i.id}" value="${centsToInput(i.plan)}" placeholder="0" aria-label="Plan: ${esc(i.name)}">
              <span class="r num c-actual">${fmt(i.actual, { short: true })}</span>
              <span class="r num c-diff ${i.plan || i.actual ? (diff >= 0 ? "pos" : "neg") : "muted"}">${i.plan || i.actual ? fmt(diff, { sign: true, short: true }) : "—"}</span>
              <span class="c-bar">${progress(i.plan, i.actual, kind)}</span></div>`;
          }).join("")}</div>`;
      }).join("")}</div>`;
  }).join("");

  el.innerHTML = head("Planowanie", `Plan: ${MONTHS[m - 1]} ${y}`, `${planModeSeg("m", y, m)}${periodNav("plan", y, m)}`) + `
    <div class="grid kpi">
      <div class="card" style="--bar:var(--pos)"><div class="label">Planowane przychody</div><div class="value num">${fmt(t.plan_income)}</div><div class="sub">wykonanie: ${fmt(t.actual_income, { short: true })}</div></div>
      <div class="card" style="--bar:var(--accent)"><div class="label">Planowane wydatki</div><div class="value num">${fmt(t.plan_expense)}</div><div class="sub">wykonanie: ${fmt(t.actual_expense, { short: true })}</div></div>
      <div class="card" style="--bar:${planBal >= 0 ? "var(--pos)" : "var(--neg)"}"><div class="label">Nadwyżka planu</div><div class="value num ${planBal >= 0 ? "pos" : "neg"}">${fmt(planBal, { sign: true })}</div><div class="sub">saldo po miesiącu: ${fmt(d.closing.plan, { short: true })}</div></div>
    </div>
    <div class="row" style="justify-content:flex-end;margin:12px 0"><button class="btn sm" id="copy" title="Kopiuj plan z poprzedniego miesiąca">${svg("copy")} Kopiuj z poprzedniego miesiąca</button></div>${sections}`;
  bindPeriod(el, "plan", y, m);
  bindPlanMode(el);
  $$("input[data-cat]", el).forEach((inp) => inp.addEventListener("change", async () => {
    const cents = parseMoney(inp.value) ?? 0;
    if (cents < 0) { toast("Plan podaj jako kwotę dodatnią"); return; }
    await api(`/api/plans/${y}/${m}`, { method: "PUT", json: { category_id: +inp.dataset.cat, amount_cents: cents } });
    toast("Zapisano plan");
    const scroll = window.scrollY;
    await viewPlan(el, y, m);
    window.scrollTo(0, scroll);
  }));
  $("#copy", el).addEventListener("click", async () => {
    const r = await api(`/api/plans/${y}/${m}/copy-previous`, { method: "POST" });
    toast(r.copied ? `Skopiowano ${r.copied} pozycji (puste pola uzupełnione)` : "Nic do skopiowania lub plan już wypełniony");
    viewPlan(el, y, m);
  });
}

// ---------- plan roczny (prognoza) ----------
const FREQ_LABEL = { monthly: "co miesiąc", quarterly: "co kwartał", yearly: "raz w roku", once: "jednorazowo" };

function planModeSeg(on, y, m) {
  return `<div class="seg" id="planmode"><button type="button" data-h="#/plan/${y}/${m}" class="${on === "m" ? "on" : ""}">Miesiąc</button><button type="button" data-h="#/plan/rok${on === "y" || y > curY ? `/${y}` : ""}" class="${on === "y" ? "on" : ""}">Rok</button></div>`;
}

function bindPlanMode(el) {
  $$("#planmode [data-h]", el).forEach((b) => b.addEventListener("click", () => { location.hash = b.dataset.h; }));
}

function itemWhen(it) {
  const mon = (k) => MONTHS[(k || 1) - 1];
  let s = it.freq === "once" ? `${mon(it.month)} ${it.year || ""}` : it.freq === "yearly" ? `raz w roku · ${mon(it.month)}`
    : it.freq === "quarterly" ? `co kwartał od ${MONTHS_GEN[(it.month || 1) - 1]}` : "co miesiąc";
  const ym = (v) => { const [yy, mm] = v.split("-").map(Number); return `${MONTHS_SHORT[mm - 1]} ${yy}`; };
  if (it.freq !== "once" && it.start) s += ` · od ${ym(it.start)}`;
  if (it.freq !== "once" && it.end) s += ` · do ${ym(it.end)}`;
  return s;
}

function balanceChart(rows, key) {
  const W = 640, H = 230, pad = { l: 52, r: 10, t: 14, b: 26 };
  const fc = rows.filter((r) => r.mode === "forecast");
  const vals = fc.flatMap((r) => [r.balance, r[key]]);
  const lo = Math.min(0, ...vals), hi = Math.max(1, ...vals);
  const step = niceStep((hi - lo) / 4);
  const bot = Math.floor(lo / step) * step, top = Math.ceil(hi / step) * step;
  const bw = (W - pad.l - pad.r) / 12;
  const x = (i) => pad.l + bw * i + bw / 2;
  const y = (v) => pad.t + (top - v) / (top - bot) * (H - pad.t - pad.b);
  const lbl = (v) => Math.abs(v) >= 100000 ? `${Math.round(v / 100000)}k` : Math.round(v / 100);
  let g = "";
  for (let v = bot; v <= top + 1; v += step) {
    g += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)" ${v ? 'stroke-dasharray="3 4"' : 'stroke-width="1.4"'}/>`;
    g += `<text x="${pad.l - 6}" y="${y(v) + 4}" text-anchor="end">${v < 0 ? "−" : ""}${lbl(Math.abs(v))}</text>`;
  }
  rows.forEach((r, i) => {
    g += `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${MONTHS_SHORT[r.month - 1]}</text>`;
    if (r.mode !== "forecast") return;
    const y0 = y(0), y1 = y(r.balance);
    g += `<rect x="${x(i) - bw * 0.3}" y="${Math.min(y0, y1)}" width="${bw * 0.6}" height="${Math.max(1, Math.abs(y1 - y0))}" rx="3" fill="${r.balance >= 0 ? "var(--pos)" : "var(--neg)"}" opacity=".35"><title>${MONTHS[r.month - 1]}: bilans ${fmt(r.balance)}</title></rect>`;
  });
  const pts = rows.map((r, i) => r.mode === "forecast" ? [x(i), y(r[key]), r] : null).filter(Boolean);
  const d = pts.map(([px, py], k) => `${k ? "L" : "M"}${px.toFixed(1)},${py.toFixed(1)}`).join("");
  g += `<path d="${d}" fill="none" stroke="var(--accent)" stroke-width="2.4"/>`;
  g += pts.map(([px, py, r]) => `<circle cx="${px}" cy="${py}" r="3.5" fill="var(--surface)" stroke="var(--accent)" stroke-width="2"><title>${MONTHS[r.month - 1]}: saldo ${fmt(r[key])}</title></circle>`).join("");
  return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" preserveAspectRatio="xMidYMid meet">${g}</svg>
    <div class="row small muted" style="margin-top:6px;gap:14px"><span><b style="color:var(--accent)">━</b> saldo na koniec miesiąca</span><span><b style="color:var(--pos);opacity:.6">■</b> bilans miesiąca</span></div>`;
}

function fcItemRow(it, sug) {
  const cat = state.cats.get(it.category_id);
  const inc = cat?.kind === "income";
  return `<div class="tx" data-item="${esc(it.id)}">${chip(cat?.icon || "📁", cat?.color || "#8a8f98")}
    <div style="min-width:0"><div class="t1">${esc(it.name || cat?.name || "Pozycja")}</div>
    <div class="t2">${esc(itemWhen(it))}${cat ? ` · ${esc(cat.group.id !== cat.id ? cat.group.name + " › " : "")}${esc(cat.name)}` : ""}</div></div>
    <div class="amt num ${inc ? "pos" : ""}">${inc ? "+" : "−"}${fmt(it.amount_cents, { short: it.amount_cents % 100 === 0 })}</div></div>`;
}

async function saveForecast(body) {
  await api("/api/forecast", { method: "PUT", json: body });
}

function openFcItemModal(d, item, onSaved, once = false) {
  const it = item || { freq: once ? "once" : "monthly", month: once ? 7 : 1, year: d.year, amount_cents: 0 };
  const monthOpts = (sel) => MONTHS.map((n, k) => `<option value="${k + 1}" ${sel === k + 1 ? "selected" : ""}>${n}</option>`).join("");
  const isNew = !item;
  modal(`<h2>${isNew ? (once ? "Nowy większy wydatek/dochód" : "Nowa pozycja stała") : "Edytuj pozycję"}</h2>
    <form id="fcf" class="stack">
      <div class="form-grid">
        <label class="field full">Nazwa<input type="text" name="name" value="${esc(it.name || "")}" placeholder="${once ? "np. podatek PIT, wakacje, premia" : "np. wypłata, czynsz"}"></label>
        <label class="field">Kategoria<select name="category_id" required>${categoryOptions(it.category_id, { allowEmpty: true, emptyLabel: "— wybierz —" }).replace(/<optgroup label="[^"]*Przelewy">[\s\S]*$/, "")}</select></label>
        <label class="field">Kwota<input type="text" inputmode="decimal" name="amount" required value="${it.amount_cents ? centsToInput(it.amount_cents) : ""}" placeholder="0,00"></label>
        <label class="field">Jak często<select name="freq">${Object.entries(FREQ_LABEL).map(([k, v]) => `<option value="${k}" ${it.freq === k ? "selected" : ""}>${v}</option>`).join("")}</select></label>
        <label class="field" data-show="month">Miesiąc<select name="month">${monthOpts(it.month || 1)}</select></label>
        <label class="field" data-show="year">Rok<input type="text" inputmode="numeric" name="year" value="${it.year || d.year}"></label>
        <label class="field" data-show="range">Od (opcjonalnie)<input type="month" name="start" value="${esc(it.start || "")}"></label>
        <label class="field" data-show="range">Do (opcjonalnie)<input type="month" name="end" value="${esc(it.end || "")}"></label>
      </div>
      <div class="small muted" id="fchint"></div>
      <div class="row" style="justify-content:flex-end">${isNew ? "" : `<button type="button" class="btn danger left" id="fcdel">${svg("trash-2")} Usuń</button>`}
        <button type="button" class="btn" data-close>Anuluj</button><button class="btn primary">Zapisz</button></div>
    </form>`, (m, close) => {
    const f = $("#fcf", m);
    const sync = () => {
      const fr = f.freq.value;
      $$("[data-show]", f).forEach((l) => {
        const s = l.dataset.show;
        l.style.display = (s === "month" && fr !== "monthly") || (s === "year" && fr === "once") || (s === "range" && fr !== "once") ? "" : "none";
      });
      const lab = $("[data-show=month]", f).firstChild;
      lab.textContent = fr === "quarterly" ? "Pierwszy miesiąc kwartału" : "Miesiąc";
    };
    const hint = () => {
      const s = d.suggest?.[f.category_id.value];
      $("#fchint", m).textContent = s ? `Średnio z ostatnich 3 miesięcy w tej kategorii: ${fmt(s)} / mies.` : "";
      if (s && !f.amount.value && f.freq.value === "monthly") f.amount.value = centsToInput(Math.round(s / 1000) * 1000);
    };
    f.freq.addEventListener("change", sync);
    f.category_id.addEventListener("change", hint);
    sync(); hint();
    const items = d.items.slice();
    $("#fcdel", m)?.addEventListener("click", async () => {
      await saveForecast({ items: items.filter((x) => x.id !== it.id) });
      close(); toast("Usunięto pozycję"); onSaved();
    });
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const cents = parseMoney(f.amount.value);
      if (!f.category_id.value) { toast("Wybierz kategorię"); return; }
      if (cents == null || cents <= 0) { toast("Podaj kwotę większą od zera"); return; }
      const fr = f.freq.value;
      const next = { id: it.id, name: f.name.value.trim(), category_id: +f.category_id.value, amount_cents: cents, freq: fr };
      if (fr !== "monthly") next.month = +f.month.value;
      if (fr === "once") next.year = +f.year.value || d.year;
      else { if (f.start.value) next.start = f.start.value; if (f.end.value) next.end = f.end.value; }
      const list = isNew ? [...items, next] : items.map((x) => (x.id === it.id ? next : x));
      await saveForecast({ items: list });
      close(); toast("Zapisano"); onSaved();
    });
  });
}

async function viewPlanYear(el, year) {
  const d = await api(`/api/forecast/${year}`);
  const noVar = !!state.fcNoVar;
  const key = noVar ? "cumulative_novar" : "cumulative";
  const fc = d.months.filter((r) => r.mode === "forecast");
  const sum = (f) => fc.reduce((a, r) => a + f(r), 0);
  const inc = sum((r) => r.income), fixed = sum((r) => r.fixed), once = sum((r) => r.once), vari = noVar ? 0 : sum((r) => r.variable);
  const net = inc - fixed - once - vari;
  const end = fc.length ? fc[fc.length - 1][key] : d.start_balance;
  const avg = fc.length ? Math.round(net / fc.length) : 0;
  const [sy, sm] = d.start_month.split("-").map(Number);
  const [py, pm] = shiftMonth(sy, sm, -1);
  const fixedItems = d.items.filter((i) => i.freq !== "once").sort((a, b) => (state.cats.get(a.category_id)?.kind === "income" ? 0 : 1) - (state.cats.get(b.category_id)?.kind === "income" ? 0 : 1) || b.amount_cents - a.amount_cents);
  const onceItems = d.items.filter((i) => i.freq === "once").sort((a, b) => (a.year - b.year) || (a.month - b.month));
  const loanRow = d.loan.available ? `<div class="tx">${chip("🏦", "#3b82c4")}
      <div style="min-width:0"><div class="t1">Rata kredytu mieszkaniowego</div><div class="t2">z harmonogramu w zakładce Kredyt · ${fmt(d.loan.first_payment)} / mies.</div></div>
      <label class="check small"><input type="checkbox" id="fcloan" ${d.include_loan ? "checked" : ""}> wliczaj</label></div>` : "";
  const fyear = fc.length ? `${MONTHS_SHORT[fc[0].month - 1]}–gru` : "";

  el.innerHTML = head("Planowanie", `Plan roczny ${year}`, `${planModeSeg("y", year, year === curY ? curM : 1)}
      <div class="period"><button data-yp="-1" aria-label="Poprzedni rok">‹</button><span>${year}</span><button data-yp="1" aria-label="Następny rok">›</button></div>`) +
    (d.draft ? `<div class="note" style="margin:0 0 14px">${svg("sparkles")}<span>To propozycja na start: przychody i opłaty stałe ze średniej z ostatnich 3 miesięcy (zaokrąglone). Popraw kwoty albo dodaj własne pozycje. Zmiana dowolnej pozycji zapisze listę.</span></div>` : "") +
    hero({ hello: `Prognoza na ${year}`, lead: `Start: ${fmt(d.start_balance, { short: true })} na koniec ${MONTHS_GEN[pm - 1]} ${py}${d.start_override != null ? " (wpisane ręcznie)" : ""}`,
      label: `Na koniec ${year} zostanie`, cents: end, art: "🎯", badge: noVar ? "bez wydatków zmiennych" : "z wydatkami zmiennymi",
      delta: fc.length ? avg : undefined, deltaText: avg >= 0 ? "średnio na miesiąc do odłożenia lub nadpłaty" : "średnio na miesiąc brakuje" }) + `
    <div class="row" style="margin:14px 0"><div class="seg" id="fcvar"><button type="button" data-v="0" class="${noVar ? "" : "on"}">Ze zmiennymi</button><button type="button" data-v="1" class="${noVar ? "on" : ""}">Bez zmiennych</button></div>
      <button class="btn" id="fcapply">${svg("target")} Wpisz do planu miesięcy</button></div>
    <div class="grid kpi">
      <div class="card" style="--bar:var(--pos)"><div class="label">Przychody ${fyear}</div><div class="value num">${fmt(inc, { short: true })}</div><div class="sub">pozycje stałe</div></div>
      <div class="card" style="--bar:var(--accent)"><div class="label">Opłaty stałe i kredyt</div><div class="value num">${fmt(fixed, { short: true })}</div><div class="sub">${fmt(Math.round(fixed / Math.max(fc.length, 1)), { short: true })} / mies.</div></div>
      <div class="card" style="--bar:#a78bfa"><div class="label">Większe wydatki</div><div class="value num">${fmt(once, { short: true })}</div><div class="sub">${onceItems.filter((i) => i.year === year && state.cats.get(i.category_id)?.kind !== "income").length} zaplanowane</div></div>
      <div class="card" style="--bar:#f59e0b"><div class="label">Wydatki zmienne</div><div class="value num">${noVar ? "—" : fmt(vari, { short: true })}</div><div class="sub">${fmt(d.variable_total, { short: true })} / mies. (średnia ${d.avg_months} mies.)</div></div>
    </div>
    ${fc.length ? `<div class="card" style="margin-top:14px"><h2>Saldo miesiąc po miesiącu</h2>${balanceChart(d.months, key)}</div>` : ""}
    <div class="card" style="margin-top:14px"><h2>Miesiące</h2><div class="table-wrap"><table class="table num small" id="fctab">
      <thead><tr><th>Miesiąc</th><th class="r hide-sm">Przychody</th><th class="r hide-sm">Stałe</th><th class="r hide-sm">Zmienne</th><th class="r hide-sm">Większe</th><th class="r">Wydatki</th><th class="r">Bilans</th><th class="r">Saldo</th></tr></thead>
      <tbody>${d.months.map((r) => {
        if (r.mode === "actual") return `<tr class="muted"><td>${MONTHS_SHORT[r.month - 1]} <span class="small">(wykonanie)</span></td><td class="r hide-sm">${fmt(r.income, { short: true })}</td><td class="r hide-sm">—</td><td class="r hide-sm">—</td><td class="r hide-sm">—</td><td class="r">${fmt(r.expense, { short: true })}</td><td class="r">${fmt(r.balance, { sign: true, short: true })}</td><td class="r">—</td></tr>`;
        const v = noVar ? 0 : r.variable, b = r.income - r.fixed - r.once - v;
        const onceNames = r.lines.filter((l) => l.once).map((l) => l.name).join(", ");
        return `<tr${onceNames ? ` title="${esc(onceNames)}"` : ""}><td>${MONTHS_SHORT[r.month - 1]}</td><td class="r pos hide-sm">${fmt(r.income, { short: true })}</td><td class="r hide-sm">${fmt(r.fixed, { short: true })}</td>
          <td class="r hide-sm">${noVar ? "—" : fmt(v, { short: true })}</td><td class="r hide-sm">${r.once ? fmt(r.once, { short: true }) : "—"}</td><td class="r">${fmt(r.fixed + r.once + v, { short: true })}</td>
          <td class="r ${b >= 0 ? "pos" : "neg"}">${fmt(b, { sign: true, short: true })}</td><td class="r"><b class="${r[key] < 0 ? "neg" : ""}">${fmt(r[key], { short: true })}</b></td></tr>`;
      }).join("")}</tbody></table></div>
      <div class="small muted" style="margin-top:8px">Saldo liczone od stanu na koniec ${MONTHS_GEN[pm - 1]} ${py} wg transakcji w aplikacji. <a href="#" id="fcstart">Zmień saldo startowe</a></div></div>
    <div class="grid two" style="margin-top:14px">
      <div class="card"><div class="row" style="justify-content:space-between"><h2 style="margin:0">Dochody i opłaty stałe</h2><button class="btn sm" id="fcadd">${svg("plus")} Dodaj</button></div>
        <div style="margin-top:8px">${fixedItems.map((i) => fcItemRow(i)).join("") || `<div class="empty">Dodaj wypłaty, czynsz, żłobek…</div>`}${loanRow}</div></div>
      <div class="card"><div class="row" style="justify-content:space-between"><h2 style="margin:0">Większe wydatki/dochody</h2><button class="btn sm" id="fcaddonce">${svg("plus")} Dodaj</button></div>
        <div class="small muted" style="margin-top:4px">Podatek do zapłaty, wakacje, premia, zwrot podatku… Raz w roku albo jednorazowo.</div>
        <div style="margin-top:8px">${onceItems.map((i) => fcItemRow(i)).join("") || `<div class="empty">Brak zaplanowanych większych wydatków ani dochodów</div>`}</div></div>
    </div>
    <div class="card" style="margin-top:14px"><div class="row" style="justify-content:space-between"><h2 style="margin:0">Wydatki zmienne</h2>
      <div class="row" style="gap:8px"><button class="btn sm" id="fcvadd">${svg("plus")} Dodaj kategorię</button><div class="seg" id="fcavg"><button type="button" data-n="3" class="${d.avg_months === 3 ? "on" : ""}">Średnia 3 mies.</button><button type="button" data-n="6" class="${d.avg_months === 6 ? "on" : ""}">6 mies.</button></div></div></div>
      <div class="small muted" style="margin:4px 0 8px">Kategorie bez pozycji stałej. Kwoty miesięczne, możesz je zmienić.${noVar ? " Teraz nie są wliczane (przełącznik „Bez zmiennych”)." : ""}</div>
      <div class="table-wrap"><table class="table small"><thead><tr><th>Kategoria</th><th class="r hide-sm">3 mies.</th><th class="r hide-sm">6 mies.</th><th class="r">Na miesiąc</th></tr></thead>
      <tbody>${d.variable.map((v) => `<tr><td><span class="cat"><span class="ci">${catIcon(v.icon)}</span><span style="line-height:1.25">${esc(v.name)}<span class="small muted" style="display:block">${esc(v.group || "")}</span></span></span></td>
        <td class="r num hide-sm muted">${fmt(v.avg3, { short: true })}</td><td class="r num hide-sm muted">${fmt(v.avg6, { short: true })}</td>
        <td class="r"><span class="row" style="justify-content:flex-end;gap:4px;flex-wrap:nowrap">${v.edited ? `<button class="btn sm ghost" data-reset="${v.category_id}" title="Przywróć średnią">${svg("undo-2")}</button>` : ""}
          <input type="text" inputmode="decimal" class="fcvar-in" data-var="${v.category_id}" value="${centsToInput(v.amount)}" style="width:96px;text-align:right${v.edited ? ";font-weight:700" : ""}">
          <button class="btn sm ghost danger" data-vdel="${v.category_id}" title="Usuń z prognozy" aria-label="Usuń ${esc(v.name)}">${svg("trash-2")}</button></span></td></tr>`).join("") || `<tr><td colspan="4" class="empty">Brak kategorii. Dodaj je przyciskiem „Dodaj kategorię”.</td></tr>`}</tbody>
      <tfoot><tr><td>Razem</td><td class="hide-sm"></td><td class="hide-sm"></td><td class="r num">${fmt(d.variable_total)}</td></tr></tfoot></table></div></div>`;

  const reload = async () => { const s = window.scrollY; await viewPlanYear(el, year); window.scrollTo(0, s); };
  bindPlanMode(el);
  $$("[data-yp]", el).forEach((b) => b.addEventListener("click", () => { location.hash = `#/plan/rok/${year + +b.dataset.yp}`; }));
  $$("#fcvar [data-v]", el).forEach((b) => b.addEventListener("click", () => { state.fcNoVar = b.dataset.v === "1"; reload(); }));
  $$("#fcavg [data-n]", el).forEach((b) => b.addEventListener("click", async () => { await saveForecast({ avg_months: +b.dataset.n }); reload(); }));
  $("#fcloan", el)?.addEventListener("change", async (e) => { await saveForecast({ include_loan: e.target.checked }); reload(); });
  $("#fcadd", el).addEventListener("click", () => openFcItemModal(d, null, reload));
  $("#fcaddonce", el).addEventListener("click", () => openFcItemModal(d, null, reload, true));
  $$("[data-item]", el).forEach((r) => r.addEventListener("click", () => openFcItemModal(d, d.items.find((i) => i.id === r.dataset.item), reload)));
  $$("[data-var]", el).forEach((inp) => inp.addEventListener("change", async () => {
    const c = parseMoney(inp.value);
    if (c == null || c < 0) { toast("Podaj kwotę dodatnią"); return; }
    await saveForecast({ variable: { [inp.dataset.var]: c } }); reload();
  }));
  $$("[data-vdel]", el).forEach((b) => b.addEventListener("click", async () => {
    const c = state.cats.get(+b.dataset.vdel);
    await saveForecast({ exclude: [+b.dataset.vdel] }); toast(`Usunięto: ${c?.name || "kategoria"}`); reload();
  }));
  $("#fcvadd", el).addEventListener("click", () => {
    const taken = new Set([...d.variable.map((v) => v.category_id), ...d.covered]);
    const opts = state.tree.filter((g) => g.kind === "expense" && !g.archived).map((g) => {
      const ch = [g, ...g.children.filter((c) => !c.archived)].filter((c) => !taken.has(c.id) && !["nadpłata kredytu", "zwroty i korekty kartowe", "kredyt mieszkanie", "kredyt auto"].includes(c.name));
      return ch.length ? `<optgroup label="${esc(g.name)}">${ch.map((c) => `<option value="${c.id}">${esc(c.id === g.id ? g.name + " (ogólne)" : c.name)}${d.excluded.includes(c.id) ? " (usunięta)" : ""}</option>`).join("")}</optgroup>` : "";
    }).join("");
    modal(`<h2>Dodaj kategorię do wydatków zmiennych</h2><form id="fcvf" class="stack">
      <div class="form-grid"><label class="field">Kategoria<select name="c" required><option value="">— wybierz —</option>${opts}</select></label>
      <label class="field">Kwota na miesiąc<input type="text" inputmode="decimal" name="a" required placeholder="0,00"></label></div>
      <div class="small muted" id="fcvhint"></div>
      <div class="row" style="justify-content:flex-end"><button type="button" class="btn" data-close>Anuluj</button><button class="btn primary">Dodaj</button></div></form>`, (m, close) => {
      const f = $("#fcvf", m);
      f.c.addEventListener("change", () => {
        const s = d.suggest?.[f.c.value];
        $("#fcvhint", m).textContent = s ? `Średnio z ostatnich 3 miesięcy: ${fmt(s)} / mies.` : "Brak wydatków w tej kategorii w ostatnich miesiącach.";
        if (s && !f.a.value) f.a.value = centsToInput(s);
      });
      f.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const c = parseMoney(f.a.value);
        if (!f.c.value) { toast("Wybierz kategorię"); return; }
        if (c == null || c < 0) { toast("Podaj kwotę dodatnią"); return; }
        await saveForecast({ include: [+f.c.value], variable: { [f.c.value]: c } });
        close(); toast("Dodano kategorię"); reload();
      });
    });
  });
  $$("[data-reset]", el).forEach((b) => b.addEventListener("click", async () => { await saveForecast({ variable: { [b.dataset.reset]: null } }); reload(); }));
  $("#fcstart", el).addEventListener("click", (e) => {
    e.preventDefault();
    modal(`<h2>Saldo startowe</h2><form id="fcsf" class="stack">
      <div class="small muted">Wyliczone z transakcji: ${fmt(d.computed_start)}. Możesz wpisać inną kwotę, np. sumę środków na kontach na koniec ${MONTHS_GEN[pm - 1]}.</div>
      <label class="field">Kwota<input type="text" inputmode="decimal" name="v" value="${centsToInput(d.start_balance)}"></label>
      <div class="row" style="justify-content:flex-end">${d.start_override != null ? `<button type="button" class="btn left" id="fcsreset">Przywróć wyliczone</button>` : ""}<button type="button" class="btn" data-close>Anuluj</button><button class="btn primary">Zapisz</button></div></form>`, (m, close) => {
      $("#fcsreset", m)?.addEventListener("click", async () => { await saveForecast({ reset_start: true }); close(); reload(); });
      $("#fcsf", m).addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const c = parseMoney(ev.target.v.value);
        if (c == null) { toast("Podaj kwotę"); return; }
        await saveForecast({ start_override: c }); close(); reload();
      });
    });
  });
  $("#fcapply", el).addEventListener("click", () => {
    const from = fc.length ? MONTHS[fc[0].month - 1] : "";
    modal(`<h2>Wpisać prognozę do planu?</h2><form id="fcap" class="stack">
      <div>Kwoty z prognozy trafią do planu miesięcy ${esc(from)}–grudzień ${year}, tylko w kategoriach z prognozy (pozycje stałe, większe wydatki, rata kredytu${noVar ? "" : ", wydatki zmienne"}). Reszta planu zostaje bez zmian. Pojedynczy miesiąc możesz potem poprawić ręcznie w widoku Miesiąc.</div>
      <label class="check"><input type="checkbox" name="v" ${noVar ? "" : "checked"}> Wpisz też wydatki zmienne</label>
      <div class="row" style="justify-content:flex-end"><button type="button" class="btn" data-close>Anuluj</button><button class="btn primary">Wpisz do planu</button></div></form>`, (m, close) => {
      $("#fcap", m).addEventListener("submit", async (ev) => {
        ev.preventDefault();
        if (d.draft) await saveForecast({ items: d.items });
        const r = await api(`/api/forecast/${year}/apply`, { method: "POST", json: { include_variable: ev.target.v.checked } });
        close(); toast(`Wpisano plan (${r.written} pozycji)`); reload();
      });
    });
  });
}

// ---------- transakcje ----------
function txList(txs) {
  if (!txs.length) return `<div class="empty">Brak transakcji</div>`;
  let html = "", lastDay = null;
  for (const t of txs) {
    if (t.date !== lastDay) { html += `<div class="day-head">${fmtDate(t.date)}</div>`; lastDay = t.date; }
    const cat = state.cats.get(t.category_id);
    const title = t.counterparty || t.description || (cat ? cat.name : "Transakcja");
    const sub = [cat ? `${cat.group.id !== cat.id ? cat.group.name + " › " : ""}${cat.name}` : "⚠️ bez kategorii", t.counterparty ? t.description : "", t.source.startsWith("csv") ? t.source.slice(4) : t.source === "excel" ? "Excel" : ""].filter(Boolean).join(" · ");
    html += `<div class="tx" data-id="${t.id}">${chip(cat ? cat.icon : "❔", cat ? cat.color : "#9aa1b0")}
      <div style="min-width:0"><div class="t1">${esc(title)}</div><div class="t2">${esc(sub)}</div></div>
      <div class="amt num ${t.amount_cents > 0 ? "pos" : ""}">${fmt(t.amount_cents, { sign: true })}</div></div>`;
  }
  return html;
}
function bindTxList(el, txs) {
  const byId = new Map(txs.map((t) => [t.id, t]));
  $$(".tx", el).forEach((row) => row.addEventListener("click", () => openTxModal(byId.get(+row.dataset.id))));
}

async function viewTransactions(el, y, m) {
  const params = new URLSearchParams(location.hash.split("?")[1] || "");
  const f = { q: params.get("q") || "", cat: params.get("k") || "", bez: params.has("bez"), opis: params.has("opis") };
  const qs = new URLSearchParams({ year: y, limit: 2000 });
  if (m) qs.set("month", m);
  if (f.q) qs.set("q", f.q);
  if (f.cat) qs.set("category_id", f.cat);
  if (f.bez) qs.set("uncategorized", "true");
  if (f.opis) qs.set("gateway", "true");
  const txs = await api(`/api/transactions?${qs}`);
  const inc = txs.filter((t) => t.amount_cents > 0 && t.category_kind !== "transfer").reduce((a, t) => a + t.amount_cents, 0);
  const exp = -txs.filter((t) => t.amount_cents < 0 && t.category_kind !== "transfer").reduce((a, t) => a + t.amount_cents, 0);
  const monthOpts = `<option value="0" ${!m ? "selected" : ""}>Cały rok ${y}</option>` + MONTHS.map((n, i) => `<option value="${i + 1}" ${m === i + 1 ? "selected" : ""}>${n} ${y}</option>`).join("");

  el.innerHTML = head("Historia", "Transakcje", `<div class="period"><button data-yy="-1">‹</button><span>${y}</span><button data-yy="1">›</button></div>`) + `
    <div class="seg" id="span" style="margin-bottom:10px"><button data-s="m" class="${m ? "on" : ""}">Miesiąc</button><button data-s="y" class="${m ? "" : "on"}">Cały rok</button></div>
    <div class="filters">
      <input type="search" class="grow" id="q" placeholder="Szukaj (opis, kontrahent)…" value="${esc(f.q)}">
      <select id="month">${monthOpts}</select>
      <select id="cat">${categoryOptions(f.cat, { emptyLabel: "Wszystkie kategorie" })}</select>
    </div>
    <div class="row spread" style="margin-bottom:12px">
      <div class="row" style="gap:14px;flex-wrap:wrap"><label class="check small"><input type="checkbox" id="bez" ${f.bez ? "checked" : ""}> tylko bez kategorii</label>
      <label class="check small"><input type="checkbox" id="opis" ${f.opis ? "checked" : ""}> do opisania (PayPro/PayU bez sklepu)</label></div>
      <span class="small muted num">${txs.length} transakcji · <span class="pos">${fmt(inc, { sign: true, short: true })}</span> · ${fmt(-exp, { short: true })}</span>
    </div>
    ${f.opis ? `<div class="note" style="margin:0 0 14px">✍️ <span>Bank nie podał sklepu przy tych płatnościach. Otwórz transakcję, wpisz sklep w polu <b>Notatka</b> (np. „Zalando”) i w razie potrzeby zmień kategorię. Opisane znikają z tej listy.</span></div>` : ""}
    ${(f.cat || f.q) && txs.length ? merchantSummary(txs) : ""}
    <div class="card">${txList(txs)}</div>`;
  const go = () => {
    const p = new URLSearchParams();
    if ($("#q", el).value) p.set("q", $("#q", el).value);
    if ($("#cat", el).value) p.set("k", $("#cat", el).value);
    if ($("#bez", el).checked) p.set("bez", "");
    if ($("#opis", el).checked) p.set("opis", "");
    location.hash = `#/transakcje/${y}/${$("#month", el).value}${p.toString() ? "?" + p.toString().replace("bez=", "bez").replace("opis=", "opis") : ""}`;
  };
  $("#q", el).addEventListener("change", go);
  $("#month", el).addEventListener("change", go);
  $("#cat", el).addEventListener("change", go);
  $("#bez", el).addEventListener("change", go);
  $("#opis", el).addEventListener("change", go);
  $$("[data-yy]", el).forEach((b) => b.addEventListener("click", () => (location.hash = `#/transakcje/${y + +b.dataset.yy}/${m}`)));
  $$("#span button", el).forEach((b) => b.addEventListener("click", () => {
    $("#month", el).value = b.dataset.s === "y" ? "0" : String(m || (y === curY ? curM : 12));
    go();
  }));
  $$("#merch [data-mq]", el).forEach((it) => it.addEventListener("click", () => { $("#q", el).value = it.dataset.mq; go(); }));
  $("#merch-more", el)?.addEventListener("click", (e) => {
    const list = $("#merch-list", el);
    list.classList.toggle("collapsed");
    e.target.textContent = list.classList.contains("collapsed") ? e.target.dataset.more : "Zwiń ▴";
  });
  bindTxList(el, txs);
}

// Zestawienie "gdzie poszły pieniądze": transakcje pogrupowane po sklepie / kontrahencie.
function merchantName(t) {
  if (t.note && /paypro|payu|autopay|przelewy24|tpay|blue media|paynow/i.test(t.counterparty || "")) return t.note.trim().split(/\s+/).slice(0, 2).join(" ");
  let n = (t.counterparty || "").trim();
  if (!n || /^revolut$/i.test(n)) n = (t.description || "").split(" · ").pop();
  n = n.replace(/^revolut:\s*/i, "").replace(/\s*DATA TRANSAKCJI.*$/i, "").replace(/\s*(Płatność|Platnosc|Wypłata|PRZELEW|Nr karty|\*{3,}).*$/i, "");
  n = n.replace(/\/.*$/, "").replace(/\b(ul\.|sp\.? z o\.?o\.?|s\.a\.?|spółka|pol|poland|polska)\b.*$/i, "");
  n = n.replace(/\b\d[\d\s-]*\b/g, " ").replace(/^www\./i, "").replace(/\s+/g, " ").trim();
  n = n.replace(/\*.*$/, "").replace(/\.(pl|com|eu|net)\b/gi, "").replace(/[^\p{L}\p{N}&+ ]/gu, " ").replace(/\s+/g, " ").trim();
  const w = n.split(" ");
  // jedna nazwa dla wariantów typu "Allegro", "ALLEGRO.PL", "Allegro Poznan"; krótkie nazwy (np. "H M") z 2 słów
  return (w[0].length <= 3 && w[1] ? w.slice(0, 2).join(" ") : w[0]) || "inne";
}
function merchantSummary(txs) {
  const groups = new Map();
  for (const t of txs) {
    if (t.category_kind === "transfer") continue;
    const name = merchantName(t);
    const key = name.toLowerCase();
    const g = groups.get(key) || { name: name.length > 3 ? name[0].toUpperCase() + name.slice(1).toLowerCase() : name.toUpperCase(), n: 0, sum: 0 };
    g.n += 1; g.sum += t.amount_cents;
    groups.set(key, g);
  }
  const list = [...groups.values()].sort((a, b) => a.sum - b.sum);
  if (list.length < 2) return "";
  const total = list.reduce((a, g) => a + Math.abs(g.sum), 0) || 1;
  const limit = 10;
  const rows = list.map((g, i) => `<div class="merch-row${i >= limit ? " extra" : ""}" data-mq="${esc(g.name)}" role="link" tabindex="0">
      <span class="nm">${esc(g.name)}</span><span class="muted small">${g.n}×</span>
      <span class="muted small r">${Math.round((Math.abs(g.sum) / total) * 100)}%</span>
      <b class="num small r ${g.sum > 0 ? "pos" : ""}">${fmt(g.sum, { short: true })}</b></div>`).join("");
  const more = list.length > limit ? `Pokaż wszystkie (${list.length}) ▾` : "";
  return `<div class="card" id="merch" style="margin-bottom:14px"><h2>Sklepy i kontrahenci</h2>
    <div class="small muted" style="margin:-4px 0 8px">Kliknij nazwę, żeby zobaczyć tylko te transakcje.</div>
    <div id="merch-list" class="collapsed">${rows}</div>
    ${more ? `<button class="more-btn" id="merch-more" data-more="${more}">${more}</button>` : ""}</div>`;
}

// ---------- modal ----------
function modal(html, onMount) {
  const root = $("#modal-root");
  root.innerHTML = `<div class="modal-bg"><div class="modal" role="dialog" aria-modal="true">${html}</div></div>`;
  const bg = $(".modal-bg", root);
  const close = () => { root.innerHTML = ""; document.removeEventListener("keydown", onKey); };
  const onKey = (e) => e.key === "Escape" && close();
  document.addEventListener("keydown", onKey);
  bg.addEventListener("click", (e) => e.target === bg && close());
  $$("[data-close]", root).forEach((b) => b.addEventListener("click", close));
  onMount?.($(".modal", root), close);
}

function openTxModal(tx = null, startKind = "exp") {
  let kind = tx ? (tx.amount_cents > 0 ? "inc" : "exp") : startKind;
  modal(`<h2>${tx ? "Edytuj transakcję" : "Nowa transakcja"}</h2>
    <form id="txf" class="stack">
      <div class="type-toggle"><button type="button" data-t="exp" class="exp">Wydatek</button><button type="button" data-t="inc" class="inc">Przychód</button></div>
      <input class="amount-input" name="amount" inputmode="decimal" placeholder="0,00 zł" required value="${tx ? centsToInput(Math.abs(tx.amount_cents)) : ""}" autocomplete="off">
      <div class="form-grid">
        <label class="field">Data<input type="date" name="date" required value="${tx ? tx.date : todayIso()}"></label>
        <label class="field">Kategoria<select name="category_id"></select></label>
        <label class="field full">Opis<input type="text" name="description" value="${esc(tx?.description || "")}" placeholder="np. Biedronka"></label>
        <label class="field full">Notatka<input type="text" name="note" value="${esc(tx?.note || "")}"></label>
      </div>
      ${tx && tx.counterparty ? `<div class="small muted">Kontrahent: ${esc(tx.counterparty)}${tx.account ? " · konto " + esc(tx.account) : ""}</div>` : ""}
      <div class="actions">${tx ? `<button type="button" class="btn danger left" id="del">Usuń</button>` : ""}<button type="button" class="btn" data-close>Anuluj</button><button class="btn primary">Zapisz</button></div>
    </form>`, (m, close) => {
    const sel = $("[name=category_id]", m);
    const setKind = (k) => {
      kind = k;
      $$(".type-toggle button", m).forEach((b) => b.classList.toggle("on", b.dataset.t === k));
      const cur = sel.value || tx?.category_id || "";
      sel.innerHTML = categoryOptions(cur, { kind: null });
      // podpowiedź: przenieś na górę grupy pasujące do rodzaju
      const want = k === "exp" ? "expense" : "income";
      const groups = $$("optgroup", sel);
      groups.sort((a, b) => (b.label.includes(want === "expense" ? "Wydatki" : "Przychody") ? 1 : 0) - (a.label.includes(want === "expense" ? "Wydatki" : "Przychody") ? 1 : 0)).forEach((g) => sel.appendChild(g));
    };
    setKind(kind);
    $$(".type-toggle button", m).forEach((b) => b.addEventListener("click", () => setKind(b.dataset.t)));
    if (!tx) setTimeout(() => $("[name=amount]", m).focus(), 50);
    $("#txf", m).addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const cents = parseMoney(fd.get("amount"));
      if (!cents) { toast("Podaj kwotę"); return; }
      const body = {
        date: fd.get("date"), amount_cents: kind === "exp" ? -Math.abs(cents) : Math.abs(cents),
        category_id: fd.get("category_id") ? +fd.get("category_id") : null,
        description: fd.get("description"), note: fd.get("note"),
        counterparty: tx?.counterparty || "", account: tx?.account || "",
      };
      if (tx) await api(`/api/transactions/${tx.id}`, { method: "PUT", json: body });
      else await api("/api/transactions", { json: body });
      close();
      toast("Zapisano");
      rerender();
    });
    $("#del", m)?.addEventListener("click", async () => {
      if (!confirm("Usunąć tę transakcję?")) return;
      await api(`/api/transactions/${tx.id}`, { method: "DELETE" });
      close(); toast("Usunięto"); rerender();
    });
  });
}

// ---------- kategorie ----------
async function viewCategories(el) {
  await loadCategories();
  const kindName = { income: "Przychody", expense: "Wydatki", transfer: "Przelewy własne (nie liczą się do sum)" };
  el.innerHTML = head("Porządek w budżecie", "Kategorie", `<button class="btn primary" id="addg">+ Kategoria główna</button>`) +
    ["income", "expense", "transfer"].map((k) => `<div class="card cat-tree" style="margin-bottom:14px"><h2>${kindName[k]}</h2>
      ${state.tree.filter((g) => g.kind === k).map((g) => `<div class="group">
        <div class="cat-row ${g.archived ? "archived" : ""}">${chip(g.icon, g.color)}<b class="name">${esc(g.name)}</b>
          <button class="btn sm" data-sub="${g.id}">+ Podkategoria</button><button class="btn sm ghost" data-edit="${g.id}">Edytuj</button></div>
        <div style="padding-left:40px">${g.children.map((c) => `<div class="cat-row ${c.archived ? "archived" : ""}"><span class="ci">${catIcon(c.icon)}</span><span class="name">${esc(c.name)}${c.archived ? ' <span class="tag">ukryta</span>' : ""}</span><button class="btn sm ghost" data-edit="${c.id}">Edytuj</button></div>`).join("")}</div>
      </div>`).join("") || `<div class="empty">Brak</div>`}</div>`).join("");
  $("#addg", el).addEventListener("click", () => openCatModal(null, null));
  $$("[data-sub]", el).forEach((b) => b.addEventListener("click", () => openCatModal(null, +b.dataset.sub)));
  $$("[data-edit]", el).forEach((b) => b.addEventListener("click", () => openCatModal(state.cats.get(+b.dataset.edit))));
}

function openCatModal(cat, parentId) {
  const parent = parentId ? state.cats.get(parentId) : cat?.parent_id ? state.cats.get(cat.parent_id) : null;
  let icon = cat?.icon || parent?.icon || "📁";
  let color = cat?.color || parent?.color || COLORS[0];
  const isGroup = !(cat ? cat.parent_id : parentId);
  modal(`<h2>${cat ? "Edytuj kategorię" : parent ? `Nowa podkategoria w „${esc(parent.name)}”` : "Nowa kategoria główna"}</h2>
    <form id="cf" class="stack">
      <label class="field">Nazwa<input type="text" name="name" required maxlength="80" value="${esc(cat?.name || "")}"></label>
      ${isGroup ? `<label class="field">Rodzaj<select name="kind"><option value="expense">Wydatki</option><option value="income">Przychody</option><option value="transfer">Przelewy własne</option></select></label>` : ""}
      <div class="field">Ikona <span id="ic" class="chip" style="background:var(--accent-soft);color:var(--accent);vertical-align:middle">${catIcon(icon)}</span><div class="emoji-pick">${EMOJI.map((e) => `<button type="button" data-e="${e}" title="${e}">${catIcon(e)}</button>`).join("")}</div>
        <input type="text" name="icon_custom" placeholder="lub wklej własne emoji" maxlength="8" style="margin-top:6px"></div>
      <div class="field">Kolor<div class="swatches">${COLORS.map((c) => `<button type="button" data-c="${c}" style="background:${c}" class="${c === color ? "on" : ""}" aria-label="${c}"></button>`).join("")}</div></div>
      ${cat ? `<label class="check"><input type="checkbox" name="archived" ${cat.archived ? "checked" : ""}> Ukryj (zostaje w historii)</label>` : ""}
      <div class="actions">${cat ? `<button type="button" class="btn danger left" id="del">Usuń</button>` : ""}<button type="button" class="btn" data-close>Anuluj</button><button class="btn primary">Zapisz</button></div>
    </form>`, (m, close) => {
    if (isGroup && cat) $("[name=kind]", m).value = cat.kind;
    $$("[data-e]", m).forEach((b) => b.addEventListener("click", () => { icon = b.dataset.e; $("#ic", m).innerHTML = catIcon(icon); }));
    $("[name=icon_custom]", m).addEventListener("input", (e) => { if (e.target.value.trim()) { icon = e.target.value.trim(); $("#ic", m).innerHTML = catIcon(icon); } });
    $$("[data-c]", m).forEach((b) => b.addEventListener("click", () => { color = b.dataset.c; $$("[data-c]", m).forEach((x) => x.classList.toggle("on", x === b)); }));
    $("#cf", m).addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = { name: fd.get("name"), icon, color, kind: fd.get("kind") || parent?.kind || cat?.kind || "expense",
        parent_id: cat ? cat.parent_id : parentId, sort: cat?.sort ?? 99, archived: fd.get("archived") === "on" };
      if (cat) await api(`/api/categories/${cat.id}`, { method: "PUT", json: body });
      else await api("/api/categories", { json: body });
      close(); toast("Zapisano"); await loadCategories(); rerender();
    });
    $("#del", m)?.addEventListener("click", async () => {
      if (!confirm(`Usunąć „${cat.name}”${isGroup ? " razem z podkategoriami" : ""}? Jeśli są do niej transakcje, kategoria zostanie tylko ukryta.`)) return;
      const r = await api(`/api/categories/${cat.id}`, { method: "DELETE" });
      close(); toast(r.archived ? `Ukryto (ma ${r.transactions} transakcji)` : "Usunięto"); await loadCategories(); rerender();
    });
  });
}

// ---------- import ----------
async function viewImport(el) {
  const rules = await api("/api/rules");
  el.innerHTML = head("Dane z banku i Excela", "Import danych") + `
    <div class="grid two">
      <div class="card"><h2>Wyciąg CSV z banku</h2>
        <div class="stack">
          <label class="field">Bank<select id="bank"><option value="auto">Rozpoznaj automatycznie</option><option value="mbank">mBank</option><option value="ing">ING</option><option value="pekao">Bank Pekao</option><option value="revolut">Revolut</option></select></label>
          <label class="drop"><input type="file" id="csvf" accept=".csv,text/csv,text/plain">📄 Wybierz plik CSV z historią operacji</label>
          <div class="small muted">mBank: Historia → Eksportuj → CSV. ING: Historia → Pobierz → CSV. Pekao: Historia → Eksport → CSV. Duplikaty są pomijane, więc możesz importować nakładające się okresy.</div>
        </div></div>
      <div class="card"><h2>Arkusz budżetu (Excel)</h2>
        <div class="stack">
          <label class="field">Rok, jeśli nie ma go w arkuszu<input type="number" id="xy" value="${curY}"></label>
          <label class="drop"><input type="file" id="xlsf" accept=".xlsx,.xlsm">📊 Wybierz plik .xlsx</label>
          <div class="small muted">Kwoty z arkusza trafią do planu. Dla miesięcy, które już minęły, mogą też zostać zapisane jako wykonanie, żeby historia była widoczna w przeglądach.</div>
        </div></div>
    </div>
    <div id="preview"></div>
    <div class="card"><h2>Reguły automatycznego przypisywania <button class="btn sm" id="apply">Zastosuj do nieprzypisanych</button></h2>
      <form id="rulef" class="rulef">
        <input type="text" name="pattern" placeholder="tekst, np. biedronka" required minlength="2" style="flex:1">
        <select name="category_id" required style="flex:1"><option value="" disabled selected>wybierz kategorię…</option>${categoryOptions("", { allowEmpty: false })}</select>
        <button class="btn primary">Dodaj</button></form>
      ${rules.length ? `<input type="search" id="rulefind" placeholder="Szukaj reguły (np. orlen)…" style="margin-bottom:8px">
        <div class="small muted" style="margin-bottom:8px">Żeby zmienić kategorię, wybierz nową z listy przy regule. Dotychczasowe transakcje też się przeniosą.</div>
        <div class="rules-list">${rules.map((r) => `<div class="rule-row" data-p="${esc(r.pattern.toLowerCase())}"><code>${esc(r.pattern)}</code>
          <select data-rcat="${esc(r.pattern)}">${categoryOptions(r.category_id, { allowEmpty: false })}</select>
          <button class="btn sm ghost danger" data-rdel="${r.id}" aria-label="Usuń regułę">${svg("x")}</button></div>`).join("")}</div>`
        : `<div class="empty small">Reguły tworzą się same, gdy przy imporcie zaznaczysz „zapamiętaj”.</div>`}
    </div>`;
  $("#csvf", el).addEventListener("change", (e) => e.target.files[0] && csvPreview(el, e.target.files[0]));
  $("#xlsf", el).addEventListener("change", (e) => e.target.files[0] && excelPreview(el, e.target.files[0]));
  $("#rulef", el).addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const r = await api("/api/rules", { json: { pattern: fd.get("pattern"), category_id: +fd.get("category_id") } });
    toast(r.moved ? `Zapisano regułę · przeniesiono ${r.moved} transakcji` : "Zapisano regułę");
    viewImport(el);
  });
  $("#apply", el).addEventListener("click", async () => { const r = await api("/api/rules/apply", { method: "POST" }); toast(`Przypisano ${r.categorized} transakcji`); });
  $$("[data-rdel]", el).forEach((b) => b.addEventListener("click", async () => { await api(`/api/rules/${b.dataset.rdel}`, { method: "DELETE" }); viewImport(el); }));
  $$("[data-rcat]", el).forEach((sel) => sel.addEventListener("change", async () => {
    const r = await api("/api/rules", { json: { pattern: sel.dataset.rcat, category_id: +sel.value } });
    toast(r.moved ? `Zmieniono · przeniesiono ${r.moved} transakcji` : "Zmieniono kategorię reguły");
  }));
  $("#rulefind", el)?.addEventListener("input", (e) => {
    const q = e.target.value.trim().toLowerCase();
    $$(".rule-row", el).forEach((row) => row.classList.toggle("hidden", !!q && !row.dataset.p.includes(q)));
  });
}

function learnKey(r) {
  const src = (r.counterparty || r.description || "").replace(/\d{2,}.*$/, "").trim();
  return src.split(/\s+/).slice(0, 2).join(" ").toLowerCase();
}

async function csvPreview(el, file) {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("bank", $("#bank", el).value);
  const box = $("#preview", el);
  box.innerHTML = `<div class="card empty" style="margin-bottom:14px">Wczytuję…</div>`;
  let d;
  try { d = await api("/api/import/csv/preview", { method: "POST", body: fd }); }
  catch (e) { box.innerHTML = `<div class="card" style="margin-bottom:14px"><b class="neg">${esc(e.message)}</b></div>`; return; }
  const fresh = d.rows.filter((r) => !r.duplicate).length;
  const bankName = { mbank: "mBank", ing: "ING", pekao: "Pekao", inny: "nieznany bank" }[d.bank] || d.bank;
  box.innerHTML = `<div class="card" style="margin-bottom:14px">
    <h2>Podgląd: ${esc(bankName)} · ${d.rows.length} operacji <span class="small muted">${fresh} nowych${d.skipped ? `, ${d.skipped} pominiętych (blokady/puste)` : ""}</span></h2>
    <div class="table-wrap"><table class="table import-table"><thead><tr><th>Data</th><th>Kontrahent / opis</th><th class="r">Kwota</th><th>Kategoria</th><th title="Zapamiętaj regułę na przyszłość">Zapamiętaj</th></tr></thead>
    <tbody>${d.rows.map((r, i) => `<tr class="${r.duplicate ? "dup" : ""}"><td class="num small">${r.date}</td>
      <td><div style="font-weight:600">${esc(r.counterparty || r.description)}</div>${r.counterparty ? `<div class="small muted">${esc(r.description)}</div>` : ""}${r.duplicate ? `<span class="tag">już zaimportowana</span>` : ""}</td>
      <td class="r num ${r.amount_cents > 0 ? "pos" : ""}">${fmt(r.amount_cents, { sign: true })}</td>
      <td><select data-i="${i}" ${r.duplicate ? "disabled" : ""}>${categoryOptions(r.category_id)}</select></td>
      <td><label class="check small"><input type="checkbox" data-l="${i}" ${r.duplicate ? "disabled" : ""}> <input type="text" data-lt="${i}" value="${esc(learnKey(r))}" style="min-height:30px;padding:3px 6px;font-size:13px;width:130px" ${r.duplicate ? "disabled" : ""}></label></td></tr>`).join("")}</tbody></table></div>
    <div class="row spread" style="margin-top:14px"><span class="small muted">Wybrana kategoria z zaznaczonym „zapamiętaj” zostanie przypisana automatycznie przy kolejnych importach.</span>
      <button class="btn primary" id="commit">${fresh ? `Importuj ${fresh} operacji` : "Uzupełnij opisy"}</button></div></div>`;
  $$("select[data-i]", box).forEach((s) => s.addEventListener("change", () => {
    // ta sama kategoria dla identycznych kontrahentów
    const i = +s.dataset.i, key = learnKey(d.rows[i]);
    $$("select[data-i]", box).forEach((o) => { if (!o.disabled && o !== s && !o.value && learnKey(d.rows[+o.dataset.i]) === key) o.value = s.value; });
  }));
  $("#commit", box).addEventListener("click", async () => {
    const rows = d.rows.map((r, i) => {
      if (r.duplicate) return { date: r.date, amount_cents: r.amount_cents, category_id: null, description: r.description, counterparty: r.counterparty, account: r.account, import_hash: r.import_hash, learn: null };
      const cat = $(`select[data-i="${i}"]`, box).value;
      const learn = $(`input[data-l="${i}"]`, box).checked ? $(`input[data-lt="${i}"]`, box).value : null;
      return { date: r.date, amount_cents: r.amount_cents, category_id: cat ? +cat : null, description: r.description, counterparty: r.counterparty, account: r.account, import_hash: r.import_hash, learn };
    }).filter(Boolean);
    const res = await api("/api/import/csv/commit", { json: { bank: d.bank, rows } });
    toast(`Dodano ${res.added} operacji${res.updated ? `, uzupełniono opisy: ${res.updated}` : ""}${res.learned ? `, zapamiętano ${res.learned} reguł` : ""}`);
    viewImport(el);
  });
}

async function excelPreview(el, file) {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("year", $("#xy", el).value);
  const box = $("#preview", el);
  box.innerHTML = `<div class="card empty" style="margin-bottom:14px">Wczytuję…</div>`;
  let d;
  try { d = await api("/api/import/excel/preview", { method: "POST", body: fd }); }
  catch (e) { box.innerHTML = `<div class="card" style="margin-bottom:14px"><b class="neg">${esc(e.message)}</b></div>`; return; }
  const months = [...new Set(d.entries.map((e) => `${e.year}-${String(e.month).padStart(2, "0")}`))].sort();
  const curKey = `${curY}-${String(curM).padStart(2, "0")}`;
  const byMonth = months.map((k) => {
    const es = d.entries.filter((e) => `${e.year}-${String(e.month).padStart(2, "0")}` === k);
    const inc = es.filter((e) => e.kind === "income").reduce((a, e) => a + Math.abs(e.amount_cents), 0);
    const exp = es.filter((e) => e.kind === "expense").reduce((a, e) => a + Math.abs(e.amount_cents), 0);
    return { k, inc, exp, n: es.length };
  });
  const groups = [...new Set(d.entries.map((e) => e.group))];
  box.innerHTML = `<div class="card" style="margin-bottom:14px"><h2>Podgląd arkusza · ${d.entries.length} kwot</h2>
    <div class="table-wrap"><table class="table"><thead><tr><th>Miesiąc</th><th class="r">Pozycji</th><th class="r">Przychody</th><th class="r">Wydatki</th><th class="r">Bilans</th></tr></thead>
    <tbody>${byMonth.map((r) => { const [y, m] = r.k.split("-").map(Number); return `<tr><td>${MONTHS[m - 1]} ${y}</td><td class="r">${r.n}</td><td class="r num pos">${fmt(r.inc, { short: true })}</td><td class="r num">${fmt(r.exp, { short: true })}</td><td class="r num"><b>${fmt(r.inc - r.exp, { sign: true, short: true })}</b></td></tr>`; }).join("")}</tbody></table></div>
    <p class="small muted">Grupy: ${groups.map(esc).join(", ")}. Wiersz „Nadwyżka” jest pomijany: aplikacja sama przenosi saldo między miesiącami.</p>
    <div class="row spread"><label class="check"><input type="checkbox" id="act"> Zapisz też jako wykonanie (przyjmij, że plan się wykonał) miesiące przed ${MONTHS[curM - 1]} ${curY}</label>
      <button class="btn primary" id="xcommit">Importuj plan</button></div></div>`;
  $("#xcommit", box).addEventListener("click", async () => {
    const r = await api("/api/import/excel/commit", { json: { entries: d.entries, actuals_before: $("#act", box).checked ? curKey : null } });
    toast(`Zapisano ${r.plans} pozycji planu${r.transactions ? ` i ${r.transactions} wykonań` : ""}${r.created_categories ? `, nowe kategorie: ${r.created_categories}` : ""}`);
    await loadCategories();
    location.hash = `#/rok/${months[0].slice(0, 4)}`;
  });
}

// ---------- ustawienia ----------
async function viewSettings(el) {
  const s = await api("/api/settings");
  el.innerHTML = head("Konto i dane", "Ustawienia i kopie zapasowe") + `
    <div class="grid two">
      <div class="card"><h2>Saldo początkowe</h2>
        <form id="sf" class="stack">
          <div class="small muted">Od tego miesiąca aplikacja przenosi saldo („nadwyżkę”) na kolejne miesiące.</div>
          <div class="form-grid">
            <label class="field">Miesiąc startowy<input type="month" name="opening_month" value="${esc(s.opening_month || s.effective_opening_month || "")}"></label>
            <label class="field">Saldo na start<input inputmode="decimal" name="bal" value="${centsToInput(s.opening_balance_cents)}" placeholder="0"></label>
          </div>
          <div><button class="btn primary">Zapisz</button></div>
        </form></div>
      <div class="card"><h2>Kopie zapasowe</h2>
        <div class="stack">
          <div class="small muted">Na Macu mini kopia bazy robi się co noc automatycznie. Tutaj możesz pobrać kopię ręcznie.</div>
          <div class="row"><a class="btn" href="/api/backup/db" download>${svg("download")} Baza (.db)</a><a class="btn" href="/api/backup/json" download>${svg("download")} Eksport (.json)</a></div>
          <details><summary class="small">Przywróć z eksportu JSON</summary>
            <form id="rf" class="stack" style="margin-top:10px">
              <input type="file" name="file" accept=".json,application/json" required>
              <label class="field">Wpisz PRZYWRÓĆ, aby nadpisać obecne dane<input type="text" name="confirm" autocomplete="off"></label>
              <div><button class="btn danger">Przywróć</button></div>
            </form></details>
        </div></div>
    </div>
    <div class="card" style="margin-bottom:14px"><h2>Wyczyść dane</h2>
      <form id="clf" class="stack">
        <div class="small muted">Przed czyszczeniem aplikacja sama robi kopię bazy (data/backups). Kategorie i reguły zostają.</div>
        <label class="field">Co usunąć<select name="what">
          <option value="excel">Wszystko z importu Excela (plan + wykonanie z Excela)</option>
          <option value="plans">Tylko plan (wszystkie miesiące)</option>
          <option value="transactions">Wszystkie transakcje</option>
          <option value="all">Wszystko: plan, transakcje i saldo początkowe</option>
        </select></label>
        <label class="field">Wpisz USUŃ, aby potwierdzić<input type="text" name="confirm" autocomplete="off"></label>
        <div><button class="btn danger">Wyczyść</button></div>
      </form></div>
    <div class="card" style="margin-bottom:14px"><h2>Aktualizacja aplikacji</h2>
      <div class="small muted" id="upver">Wersja: …</div>
      <div class="small muted" style="margin:6px 0 10px">Pobiera najnowszy kod z GitHuba, robi kopię bazy i restartuje aplikację na Macu. Zmiany danych (reguły, kategorie, plan) wykonują się przy starcie.</div>
      <div class="row"><button class="btn primary" id="upbtn">${svg("refresh-cw")} Zainstaluj aktualizację</button></div>
      <pre id="uplog" class="small" style="display:none;white-space:pre-wrap;margin-top:10px;max-height:240px;overflow:auto"></pre></div>
    <div class="card row spread"><span>Zalogowano jako <b>${esc(state.user)}</b></span><button class="btn" id="logout">Wyloguj</button></div>`;
  api("/api/health").then((h) => { $("#upver", el).textContent = `Wersja: ${h.version} · uruchomiona ${new Date(h.started * 1000).toLocaleString("pl-PL")}`; }).catch(() => {});
  $("#upbtn", el).addEventListener("click", async (e) => {
    const btn = e.currentTarget, logEl = $("#uplog", el);
    btn.disabled = true; btn.textContent = "Aktualizuję…";
    const before = (await api("/api/health")).started;
    await api("/api/admin/update", { method: "POST" });
    let back = null;
    for (let i = 0; i < 60 && !back; i++) {
      await new Promise((r) => setTimeout(r, 2000));
      try { const h = await api("/api/health"); if (h.started !== before) back = h; } catch { /* restart w toku */ }
    }
    let log = "";
    try { log = (await api("/api/admin/update-log")).log; } catch { /* ignoruj */ }
    logEl.style.display = ""; logEl.textContent = log;
    if (!back) { btn.disabled = false; btn.textContent = "Spróbuj ponownie"; toast("Aplikacja nie wróciła po restarcie, sprawdź log"); return; }
    toast(`Zaktualizowano (${back.version}), odświeżam…`);
    try { const reg = await navigator.serviceWorker?.getRegistration(); await reg?.update(); } catch { /* bez SW */ }
    setTimeout(() => location.reload(), 1500);
  });
  $("#sf", el).addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    await api("/api/settings", { method: "PUT", json: { opening_month: fd.get("opening_month") || null, opening_balance_cents: parseMoney(fd.get("bal")) ?? 0 } });
    toast("Zapisano");
  });
  $("#rf", el).addEventListener("submit", async (e) => {
    e.preventDefault();
    try { const r = await api("/api/backup/restore", { method: "POST", body: new FormData(e.target) }); toast(`Przywrócono (${r.transactions} transakcji)`); await loadCategories(); }
    catch (err) { toast(err.message); }
  });
  $("#clf", el).addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      const r = await api("/api/admin/clear", { json: { what: fd.get("what"), confirm: fd.get("confirm") } });
      toast(`Usunięto: ${Object.entries(r).map(([k, v]) => `${v} (${k === "plans" ? "plan" : "transakcje"})`).join(", ") || "nic"}`);
      e.target.reset();
    } catch (err) { toast(err.message); }
  });
  $("#logout", el).addEventListener("click", async () => { await api("/api/logout", { method: "POST" }); state.user = null; renderLogin(); });
}

// ---------- widok: kredyt hipoteczny ----------
const LOAN_STATUS = { paid: ["✓ zapłacona", "pos"], partial: ["częściowo", "warn"], due: ["brak wpłaty", "neg"], future: ["", "muted"] };

// Symulacja spłaty od bieżącego salda. Kwoty w groszach, r = stopa miesięczna.
function loanSimulate({ balance, r, payment, n, oneOff = 0, oneOffIdx = -1, monthly = 0, mode = "shorter" }) {
  let B = balance, P = payment, interestSum = 0, i = 0;
  const points = [{ i: 0, balance: B, interest: 0 }];
  const annuity = (b, k) => (k <= 0 ? b : r === 0 ? Math.round(b / k) : Math.round((b * r) / (1 - Math.pow(1 + r, -k))));
  let firstPayment = null, extraSum = 0;
  while (B > 0 && i < 720) {
    const interest = Math.round(B * r);
    let principal = Math.min(P - interest, B);
    if (principal < 0) principal = 0;
    B -= principal;
    interestSum += interest;
    const extra = Math.min(B, monthly + (i === oneOffIdx ? oneOff : 0));
    B -= extra;
    extraSum += extra;
    i++;
    if (extra > 0 && B > 0 && mode === "lower") {
      P = annuity(B, n - i);
      if (firstPayment === null) firstPayment = P;
    }
    points.push({ i, balance: B, interest: interestSum });
  }
  return { points, interest: interestSum, count: i, payment: P, firstLowerPayment: firstPayment, extra: extraSum };
}

function lineChart(series, startY, startM) {
  const W = 640, H = 220, pad = { l: 48, r: 10, t: 14, b: 26 };
  const len = Math.max(...series.map((s) => s.values.length));
  const max = Math.max(1, ...series.flatMap((s) => s.values));
  const step = niceStep(max / 4), top = Math.ceil(max / step) * step;
  const x = (i) => pad.l + (i / Math.max(len - 1, 1)) * (W - pad.l - pad.r);
  const y = (v) => H - pad.b - (v / top) * (H - pad.t - pad.b);
  let g = "";
  for (let v = 0; v <= top; v += step) {
    g += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)" stroke-dasharray="${v ? "3 4" : ""}"/>`;
    g += `<text x="${pad.l - 6}" y="${y(v) + 4}" text-anchor="end">${v >= 100000 ? Math.round(v / 100000) + "k" : Math.round(v / 100)}</text>`;
  }
  const years = Math.ceil(len / 12), every = years > 12 ? 4 : years > 6 ? 2 : 1;
  for (let k = 0; k <= len; k++) {
    const [yy, mm] = shiftMonth(startY, startM, k);
    if (mm === 1 && (yy % every === 0)) g += `<text x="${x(k)}" y="${H - 8}" text-anchor="middle">${yy}</text>`;
  }
  const paths = series.map((s) => {
    const d = s.values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
    return `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="2.2" ${s.dash ? 'stroke-dasharray="6 5"' : ""}/>`;
  }).join("");
  return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" preserveAspectRatio="xMidYMid meet">${g}${paths}</svg>
    <div class="row small muted" style="margin-top:6px;gap:14px">${series.map((s) => `<span><b style="color:${s.color}">${s.dash ? "- -" : "━"}</b> ${esc(s.label)}</span>`).join("")}</div>`;
}

function loanMetaForm(meta) {
  const opt = (vals, cur) => vals.map((v) => `<option ${v === cur ? "selected" : ""}>${v}</option>`).join("");
  return `<form id="lmeta" class="stack">
    <div class="form-grid">
      <label class="field">Kwota kredytu<input type="text" inputmode="decimal" name="amount" value="${centsToInput(meta.amount_cents)}" placeholder="np. 250 000"></label>
      <label class="field">Data uruchomienia<input type="date" name="start_date" value="${esc(meta.start_date || "")}"></label>
      <label class="field">Oprocentowanie (%)<input type="text" inputmode="decimal" name="rate" value="${meta.rate_pct != null ? String(meta.rate_pct).replace(".", ",") : ""}" placeholder="np. 5,85"></label>
      <label class="field">Oprocentowanie<select name="rate_type">${opt(["zmienne", "okresowo stałe", "stałe"], meta.rate_type || "zmienne")}</select></label>
      <label class="field">Raty<select name="installment_type">${opt(["równe", "malejące"], meta.installment_type || "równe")}</select></label>
      <label class="field">Wartość mieszkania (do LTV)<input type="text" inputmode="decimal" name="property" value="${centsToInput(meta.property_value_cents)}" placeholder="opcjonalnie"></label>
    </div>
    <div><button class="btn primary">Zapisz dane kredytu</button></div>
  </form>`;
}

function loanUploadForm() {
  return `<form id="lup" class="stack">
    <div class="small muted">Plik CSV z kolumnami: lp, termin (RRRR-MM-DD), rata, kapital, odsetki, pozostaly_kapital. Nowy plik zastępuje poprzedni harmonogram (np. po zmianie stóp albo nadpłacie).</div>
    <label class="drop"><input type="file" name="file" id="lfile" accept=".csv,text/csv,text/plain,text/comma-separated-values">${svg("upload")} Wybierz plik z harmonogramem (CSV)</label>
  </form>`;
}

function bindLoanForms(el) {
  $("#lmeta", el)?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const rate = String(fd.get("rate") || "").replace(",", ".").trim();
    const body = { start_date: fd.get("start_date") || "", rate_type: fd.get("rate_type"), installment_type: fd.get("installment_type") };
    const amt = parseMoney(fd.get("amount")), prop = parseMoney(fd.get("property"));
    if (amt != null) body.amount_cents = amt;
    body.property_value_cents = prop ?? 0;
    if (rate) body.rate_pct = Number(rate);
    try { await api("/api/loan/meta", { method: "PUT", json: body }); toast("Zapisano dane kredytu"); rerender(); }
    catch (err) { toast(err.message); }
  });
  $("#lfile", el)?.addEventListener("change", async (e) => {
    if (!e.target.files[0]) return;
    const fd = new FormData();
    fd.append("file", e.target.files[0]);
    try {
      const r = await api("/api/loan/schedule", { method: "POST", body: fd });
      toast(`Wczytano ${r.count} rat (${r.first} – ${r.last})`);
      rerender();
    } catch (err) { toast(err.message); }
  });
}

async function viewLoan(el) {
  const d = await api("/api/loan");
  const meta = d.meta || {};
  if (!d.has_schedule) {
    el.innerHTML = head("Kredyt hipoteczny", "Kredyt") + `
      <div class="grid two">
        <div class="card"><h2>1. Harmonogram spłat</h2>${loanUploadForm()}</div>
        <div class="card"><h2>2. Dane kredytu</h2>${loanMetaForm(meta)}</div>
      </div>`;
    bindLoanForms(el);
    return;
  }
  const c = d.card, next = c.next;
  const sched = d.schedule;
  // stopa miesięczna z harmonogramu (odsetki najbliższej raty / saldo przed nią) albo z oprocentowania
  const r = next ? next.interest / (next.balance + next.principal) : (meta.rate_pct || 0) / 1200;
  const ratePct = meta.rate_pct ?? Math.round(r * 1200 * 100) / 100;
  const [sy, sm] = next ? next.due.split("-").map(Number) : [curY, curM];
  const ltv = meta.property_value_cents ? (c.balance / meta.property_value_cents) * 100 : null;
  const years = [...new Set([...sched.map((x) => +x.due.slice(0, 4)), ...Object.keys(d.payments).map((k) => +k.slice(0, 4))])].sort((a, b) => a - b);
  if (!state.loanYear || !years.includes(state.loanYear)) state.loanYear = years.includes(curY) ? curY : years[0];

  el.innerHTML = head("Kredyt hipoteczny", "Kredyt") +
    hero({ hello: meta.name || "Kredyt mieszkaniowy", lead: next ? `Następna rata ${fmt(next.payment)} · ${fmtDate(next.due)}` : "Kredyt spłacony",
      label: "Pozostało do spłaty (kapitał)", cents: c.balance, badge: c.paid_pct != null ? `${String(c.paid_pct).replace(".", ",")}% spłacone` : "", art: "🏠" }) + `
    <div class="grid kpi">
      <div class="card" style="--bar:var(--accent)"><div class="label">Kwota kredytu</div><div class="value num">${c.amount ? fmt(c.amount, { short: true }) : "—"}</div><div class="sub">${meta.start_date ? `od ${fmtDate(meta.start_date)}` : "uzupełnij dane kredytu"}</div></div>
      <div class="card" style="--bar:#3b82f6"><div class="label">Rat do końca</div><div class="value num">${c.remaining_count}</div><div class="sub">ostatnia ${fmtDate(c.end_date)}</div></div>
      <div class="card" style="--bar:var(--neg)"><div class="label">Odsetki do końca</div><div class="value num">${fmt(c.remaining_interest, { short: true })}</div><div class="sub">${String(ratePct).replace(".", ",")}% ${esc(meta.rate_type || "")} · raty ${esc(meta.installment_type || "równe")}</div></div>
    </div>
    ${c.paid_pct != null ? `<div class="card" style="margin-bottom:14px"><div class="small" style="margin-bottom:6px"><b>Spłacono ${fmt(c.amount - c.balance, { short: true })} z ${fmt(c.amount, { short: true })}</b></div>${progress(c.amount, c.amount - c.balance, "income")}
      ${ltv != null ? `<div class="row spread small" style="margin-top:10px"><span>LTV <b>${ltv.toFixed(1).replace(".", ",")}%</b></span><span>Majątek netto w mieszkaniu <b class="pos">${fmt(meta.property_value_cents - c.balance, { short: true })}</b></span></div>` : ""}</div>` : ""}
    <div class="grid two">
      <div class="card"><h2>Symulator nadpłat</h2>
        <form id="sim" class="stack">
          <div class="form-grid">
            <label class="field">Jednorazowa nadpłata<input type="text" inputmode="decimal" name="one" placeholder="0" value="${esc(state.loanSim?.one || "")}"></label>
            <label class="field">W miesiącu<input type="month" name="when" value="${esc(state.loanSim?.when || `${sy}-${String(sm).padStart(2, "0")}`)}"></label>
            <label class="field">Co miesiąc dodatkowo<input type="text" inputmode="decimal" name="monthly" placeholder="0" value="${esc(state.loanSim?.monthly || "")}"></label>
          </div>
          <div class="seg" id="simmode"><button type="button" data-m="shorter" class="${(state.loanSim?.mode || "shorter") === "shorter" ? "on" : ""}">Krótszy okres</button><button type="button" data-m="lower" class="${state.loanSim?.mode === "lower" ? "on" : ""}">Niższa rata</button></div>
        </form>
        <div id="simres" style="margin-top:12px"></div>
        ${d.overpaid_total ? `<div class="note">${svg("piggy-bank")}<span>Wykonane nadpłaty (kategoria „nadpłata kredytu”): <b>${fmt(d.overpaid_total)}</b></span></div>` : ""}
      </div>
      <div class="card"><h2>Saldo i odsetki w czasie</h2><div id="simchart"></div></div>
    </div>
    <div class="card" style="margin-bottom:14px"><h2>Harmonogram <select id="lyear" style="width:auto;min-height:34px;padding:4px 8px">${years.map((y) => `<option value="${y}" ${y === state.loanYear ? "selected" : ""}>${y}</option>`).join("")}</select></h2>
      <div id="lsched"></div></div>
    <div class="grid two">
      <div class="card"><h2>Dane kredytu</h2>${loanMetaForm(meta)}</div>
      <div class="card"><h2>Harmonogram z banku</h2><div class="small muted" style="margin-bottom:8px">${sched.length} rat, ${fmtDate(sched[0].due)} – ${fmtDate(sched[sched.length - 1].due)}</div>${loanUploadForm()}</div>
    </div>`;

  const renderSched = () => {
    const y = state.loanYear;
    const rows = sched.filter((x) => +x.due.slice(0, 4) === y);
    const box = $("#lsched", el);
    if (!rows.length) {
      const pays = Object.entries(d.payments).filter(([k]) => +k.slice(0, 4) === y).flatMap(([, v]) => v);
      const sum = pays.reduce((a, p) => a + p.amount, 0);
      box.innerHTML = pays.length ? `<div class="small muted" style="margin-bottom:8px">Ten rok jest sprzed harmonogramu z banku. Raty z transakcji (kategoria „kredyt mieszkanie”): ${pays.length}, razem <b>${fmt(sum)}</b>.</div>
        <div class="table-wrap"><table class="table"><thead><tr><th>Data</th><th class="r">Wpłata</th></tr></thead><tbody>${pays.map((p) => `<tr><td>${fmtDate(p.date)}</td><td class="r num">${fmt(p.amount)}</td></tr>`).join("")}</tbody></table></div>`
        : `<div class="empty">Brak danych za ${y}</div>`;
      return;
    }
    const sum = (k) => rows.reduce((a, x) => a + x[k], 0);
    box.innerHTML = `<div class="row small" style="gap:18px;margin-bottom:8px;flex-wrap:wrap"><span>Kapitał w ${y}: <b>${fmt(sum("principal"))}</b></span><span>Odsetki w ${y}: <b class="neg">${fmt(sum("interest"))}</b></span><span class="muted">Raty razem: ${fmt(sum("payment"))}</span></div>
      <div class="table-wrap"><table class="table"><thead><tr><th>Termin</th><th class="r">Rata</th><th class="r">Kapitał</th><th class="r">Odsetki</th><th class="r hide-sm">Saldo po racie</th><th>Status</th></tr></thead>
      <tbody>${rows.map((x) => { const [lbl, cls] = LOAN_STATUS[x.status]; return `<tr><td class="num">${x.due.slice(8)}.${x.due.slice(5, 7)}</td><td class="r num">${fmt(x.payment)}</td><td class="r num">${fmt(x.principal)}</td><td class="r num">${fmt(x.interest)}</td><td class="r num hide-sm">${fmt(x.balance, { short: true })}</td><td class="small ${cls}">${lbl}${x.status === "paid" && Math.abs(x.paid - x.payment) > 100 ? ` <span class="muted">(${fmt(x.paid)})</span>` : ""}</td></tr>`; }).join("")}</tbody></table></div>`;
  };

  const renderSim = () => {
    const fd = new FormData($("#sim", el));
    const mode = $("#simmode .on", el)?.dataset.m || "shorter";
    state.loanSim = { one: fd.get("one"), when: fd.get("when"), monthly: fd.get("monthly"), mode };
    const one = parseMoney(fd.get("one")) || 0, monthly = parseMoney(fd.get("monthly")) || 0;
    const [wy, wm] = String(fd.get("when") || "").split("-").map(Number);
    const idx = wy ? (wy * 12 + wm) - (sy * 12 + sm) : 0;
    const base = { balance: c.balance, r, payment: next ? next.payment : 0, n: c.remaining_count };
    const b = loanSimulate(base);
    const s = loanSimulate({ ...base, oneOff: one, oneOffIdx: Math.max(idx, 0), monthly, mode });
    const saved = b.interest - s.interest, fewer = b.count - s.count;
    const [ey, em] = shiftMonth(sy, sm, s.count - 1);
    const any = one || monthly;
    $("#simres", el).innerHTML = !any ? `<div class="small muted">Wpisz kwotę nadpłaty, żeby zobaczyć, ile zaoszczędzisz. Bez nadpłat zostaje ${fmt(b.interest, { short: true })} odsetek.</div>` : `
      <div class="grid kpi" style="margin:0">
        <div class="card" style="--bar:var(--pos)"><div class="label">Mniej odsetek</div><div class="value num pos">${fmt(saved, { short: true })}</div><div class="sub">${fmt(s.interest, { short: true })} zamiast ${fmt(b.interest, { short: true })}</div></div>
        ${mode === "shorter"
          ? `<div class="card" style="--bar:#3b82f6"><div class="label">Krócej o</div><div class="value num">${Math.floor(fewer / 12)} l. ${fewer % 12} mies.</div><div class="sub">koniec ${MONTHS[em - 1]} ${ey}</div></div>`
          : `<div class="card" style="--bar:#3b82f6"><div class="label">Nowa rata</div><div class="value num">${fmt(s.firstLowerPayment || s.payment)}</div><div class="sub">teraz ${fmt(base.payment)}${monthly ? `, na koniec ${fmt(s.payment)}` : ""}</div></div>`}
      </div>
      <div class="small muted" style="margin-top:8px">Nadpłacisz razem ${fmt(s.extra, { short: true })}. Każda złotówka nadpłaty oszczędza ${(saved / Math.max(s.extra, 1)).toFixed(2).replace(".", ",")} zł odsetek. Symulacja zakłada stałe oprocentowanie ${String(ratePct).replace(".", ",")}%.</div>`;
    const series = [{ label: "saldo bez nadpłat", color: "#94a3b8", dash: true, values: b.points.map((p) => p.balance) },
      { label: "odsetki narastająco", color: "#e0483e", dash: true, values: b.points.map((p) => p.interest) }];
    if (any) {
      series.splice(1, 0, { label: "saldo z nadpłatami", color: "#12a150", values: s.points.map((p) => p.balance) });
      series.push({ label: "odsetki z nadpłatami", color: "#f59e0b", values: s.points.map((p) => p.interest) });
    } else series[0] = { ...series[0], color: "#12a150", dash: false, label: "saldo" };
    $("#simchart", el).innerHTML = lineChart(series, sy, sm);
  };

  renderSched();
  renderSim();
  $("#lyear", el).addEventListener("change", (e) => { state.loanYear = +e.target.value; renderSched(); });
  $("#sim", el).addEventListener("input", renderSim);
  $("#sim", el).addEventListener("submit", (e) => e.preventDefault());
  $$("#simmode button", el).forEach((b) => b.addEventListener("click", () => {
    $$("#simmode button", el).forEach((x) => x.classList.toggle("on", x === b));
    renderSim();
  }));
  bindLoanForms(el);
}

function viewMore(el) {
  el.innerHTML = head("Więcej", "Menu") + `<div class="card">${NAV.slice(4).map(([k, i, l]) => `<a class="cat-row" href="#/${k}" style="text-decoration:none;padding:14px 4px"><span class="chip" style="background:var(--accent-soft);color:var(--accent)">${svg(i)}</span><span class="name"><b>${l}</b></span><span class="muted">›</span></a>`).join("")}</div>`;
}

// ---------- logowanie / start ----------
function renderLogin() {
  const app = $("#app");
  app.className = "";
  app.innerHTML = `<div class="login"><div class="card">
    <div class="brand">${LOGO}<span>Budżet</span></div><p class="muted">Domowe finanse pod kontrolą</p>
    <form id="lf"><label class="field">Login<input type="text" name="username" autocomplete="username" autocapitalize="none" required></label>
    <label class="field">Hasło<input type="password" name="password" autocomplete="current-password" required></label>
    <div class="err" id="lerr"></div><button class="btn primary">Zaloguj</button></form></div></div>`;
  $("#lf").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      const r = await api("/api/login", { json: { username: fd.get("username"), password: fd.get("password") } });
      state.user = r.user;
      await start();
    } catch (err) { $("#lerr").textContent = err.message; }
  });
}

async function start() {
  await loadCategories();
  renderShell();
  route();
}

window.addEventListener("hashchange", route);
(async () => {
  try {
    const r = await fetch("/api/me", { credentials: "same-origin" });
    if (r.ok) { state.user = (await r.json()).user; await start(); }
    else renderLogin();
  } catch { renderLogin(); }
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
