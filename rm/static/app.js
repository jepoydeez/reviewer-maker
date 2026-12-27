"use strict";
const TOKEN = document.querySelector("meta[name=token]").content;
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const TYPES = {mc: "Multiple choice", tf: "True or false", mtf: "Modified true or false", id: "Identification"};
const ROUTES = {ollama: "Local AI", gemini: "Gemini", openai: "OpenAI", claude: "Claude", paste: "Copy and paste"};
const CLOUD = {gemini: "Google", openai: "OpenAI", claude: "Anthropic"};
// The AIs a deck can use: local AI, the cloud AIs you have set up, and copy and paste.
const usable = paste => ["ollama", ...(D.deck.local_only ? [] : S.ready), ...(paste && !D.deck.local_only ? ["paste"] : [])];
let S = {decks: [], jobs: [], settings: {}}, D = null, setup = null;
let view = {name: "home"}, study = null, seenJobs = {};
history.replaceState(null, "", "/");

// ---------- helpers ----------
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const low = t => t.slice(0, 1).toLowerCase() + t.slice(1);
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const isMoney = t => /^\$\d[\d,.]*\s+[a-z]{2,}/.test(t) && !/[\\=^_]/.test(t);          // "from $5 to $10" is not an equation
function rich(s) {
  return String(s ?? "").split(/(\$\$[^$]+\$\$|\$[^$\n]+\$)/).map((p, i) => {
    if (i % 2 && !isMoney(p)) {
      // Fractions get their full height, because a fraction squeezed into a line of text is hard to read. Long equations may wrap or scroll.
      const t = p.replace(/^\$+|\$+$/g, "").replace(/\\tag\*?\s*\{([^{}]*)\}/g, "\\qquad\\text{($1)}"), big = /\\frac|\\sum|\\int|\\lim/.test(t);
      try { return `<span class="${big ? "eq" : ""}">${katex.renderToString((big ? "\\displaystyle " : "") + t, {throwOnError: false, maxExpand: 200, errorColor: "var(--red)"})}</span>`; } catch { return esc(p); }
    }
    return esc(p).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|\s)\*([^*\s][^*]*)\*/g, "$1<em>$2</em>").replace(/\n/g, "<br>");
  }).join("");
}
async function api(path, method = "GET", body) {
  const o = {method, headers: {"X-Token": TOKEN}};
  if (body instanceof FormData) o.body = body;
  else if (method !== "GET") { o.body = JSON.stringify(body || {}); o.headers["Content-Type"] = "application/json"; }
  let r, d;
  try { r = await fetch("/api/" + path, o); } catch { throw Error("The app has stopped. Close this window and start it again."); }
  try { d = await r.json(); } catch { d = {}; }
  if (!r.ok) throw Error(d.error || "That didn't work. Try again.");
  return d;
}
async function copy(t) { try { await navigator.clipboard.writeText(t); } catch { const a = document.createElement("textarea"); a.value = t; ($("#dlg[open]") || document.body).append(a); a.select(); document.execCommand("copy"); a.remove(); } }
let toastT;
function toast(m) { const t = $("#toast"); t.textContent = m; t.style.display = "block"; clearTimeout(toastT); toastT = setTimeout(() => t.style.display = "none", 5500); }
const go = f => async (...a) => { try { return await f(...a); } catch (e) { toast(e.message); } };
const on = (sel, ev, f, r = document) => $$(sel, r).forEach(e => e.addEventListener(ev, go(x => f(x, e))));
const GREEK = {alpha: "α", beta: "β", gamma: "γ", delta: "δ", epsilon: "ε", varepsilon: "ε", zeta: "ζ", eta: "η", theta: "θ", vartheta: "ϑ", kappa: "κ", lambda: "λ", mu: "μ", nu: "ν", xi: "ξ", pi: "π", rho: "ρ", sigma: "σ", tau: "τ", phi: "φ", varphi: "φ", chi: "χ",
  psi: "ψ", omega: "ω", Gamma: "Γ", Delta: "Δ", Theta: "Θ", Lambda: "Λ", Xi: "Ξ", Pi: "Π", Sigma: "Σ", Phi: "Φ", Psi: "Ψ", Omega: "Ω"};
const FUNCS = new Set(["ln", "log", "exp", "sin", "cos", "tan", "sinh", "cosh", "tanh", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "lim", "max", "min", "det"]);
const toks = s => (String(s ?? "").replace(/\\(?:ce|text|mathrm|mathbf|textbf|mathit|operatorname)\s*\{([^{}]*)\}/g, "$1").replace(/\\([A-Za-z]+)\s*/g, (_, w) => GREEK[w] || (FUNCS.has(w) ? w + " " : " ")).replace(/[$*{}_^\\]/g, "")
  .normalize("NFKC").toLowerCase().replace(/(\d),(?=\d{3}(?!\d))/g, "$1").match(/\d+(?:[.,]\d+)*|\p{L}+/gu) || []);
const compact = s => toks(s).join("");
function dialog(html, wire) { const d = $("#dlg"); d.innerHTML = html; on("[data-close]", "click", () => d.close(), d); wire && wire(d); if (!d.open) d.showModal(); return d; }
function ask(title, text, yes, f) {
  dialog(`<div class="stack"><h2>${esc(title)}</h2><p>${esc(text)}</p><div class="row"><button class="btn main" id="yes">${esc(yes)}</button><button class="btn" data-close>Cancel</button></div></div>`,
    d => on("#yes", "click", async () => { d.close(); await f(); }, d));
}
const busy = (deck, kind) => S.jobs.some(j => ["queued", "running"].includes(j.state) && (!deck || j.deck === deck) && (!kind || j.kind === kind));

// ---------- polling ----------
async function refresh() {
  S = await api("state");
  document.documentElement.dataset.theme = S.settings.theme === "auto" ? (matchMedia("(prefers-color-scheme:dark)").matches ? "dark" : "light") : S.settings.theme;
  let changed = false, models = false;
  for (const j of S.jobs) {
    const was = seenJobs[j.id];
    if (was !== undefined && was !== j.state && ["done", "error", "stopped"].includes(j.state)) {
      if (D && j.deck === D.deck.id) changed = true;
      if (["pull", "speed", "ocr", "renew", "trial", "check"].includes(j.kind)) models = true;
      if (j.state === "error") toast(j.kind === "read" ? `${j.title}: ${j.msg}` : j.msg);
      else if (["renew", "check"].includes(j.kind) && j.state === "done") toast(j.msg + (/[.]$/.test(j.msg) ? "" : "."));
    }
    seenJobs[j.id] = j.state;
  }
  drawSide(); drawJobs();
  if (changed) { await loadDeck(D.deck.id); if (view.name === "deck" && !$("#dlg").open && !view.editing) { view.keep = true; draw(); } }
  if (models && ["settings", "start"].includes(view.name)) { setup = await api("setup"); if (!$("#main input[type=password]")?.value) { view.keep = true; draw(); } }
}
async function poll() {
  try { await refresh(); } catch (e) { drawJobs(e.message); }
  setTimeout(poll, S.jobs.some(j => ["queued", "running"].includes(j.state)) ? 900 : 4000);
}
const hidden = new Set();
function drawJobs(err) {
  const js = S.jobs.filter(j => ["queued", "running"].includes(j.state) || (j.state === "error" && ["pull", "speed", "renew", "trial", "update"].includes(j.kind) && !hidden.has(j.id))).slice(0, 4);
  const size = j => (["pull", "renew"].includes(j.kind) && j.total > 1e6 || j.kind === "update") && j.total ? `${(j.done / 1e9).toFixed(2)} of ${(j.total / 1e9).toFixed(2)} GB` : j.total && j.state !== "error" ? `${Math.min(j.done + 1, j.total)} of ${j.total}` : "";
  $("#jobs").innerHTML = (err ? `<div class="sheet red">${esc(err)}</div>` : "") + js.map(j => `<div class="sheet small"><div class="row"><b class="grow" style="overflow-wrap:anywhere">${esc(j.title)}</b>
    <button class="btn link" data-j="${j.id}" data-s="${j.state}">${j.state === "error" ? "Hide" : "Stop"}</button></div>
    <div class="${j.state === "error" ? "red" : "soft"}">${esc(j.msg)} ${size(j)}</div>
    ${j.state === "error" ? "" : `<div class="bar"><i style="width:${j.total ? 100 * j.done / j.total : 0}%"></i></div>`}</div>`).join("");
  on("#jobs [data-j]", "click", async (_, b) => { b.dataset.s === "error" ? hidden.add(+b.dataset.j) : await api(`jobs/${b.dataset.j}/stop`, "POST"); drawJobs(); });
}
function drawSide() {
  const cur = view.id;
  $("#side").innerHTML = `<div class="brand">Reviewer Maker</div>` + S.decks.map(d => `<button class="item" data-deck="${d.id}" aria-current="${cur === d.id}">
    <span title="${esc(d.name)}">${esc(d.name)}</span>${d.flags ? `<span class="tab-flag" title="${plural(d.flags, "flag")}">${d.flags}</span>` : `<span class="soft small">${d.cards || ""}</span>`}</button>`).join("") +
    `<button class="item" id="newdeck"><span class="ok">+ New deck</span></button><div class="foot">${notices()}<button class="item" id="xw" aria-current="${["terms", "termspub"].includes(view.name)}"><span>Crossword</span></button>${S.settings.online.url ? `<button class="item" id="fb" aria-current="${view.name === "feedback"}"><span>Feedback</span>${(S.settings.feedback.new || 0) + (S.settings.feedback.errors || 0) ? `<span class="tab-flag" title="${plural(S.settings.feedback.new || 0, "suggestion")} to answer, ${plural(S.settings.feedback.errors || 0, "new error")}">${(S.settings.feedback.new || 0) + (S.settings.feedback.errors || 0)}</span>` : ""}</button>` : ""}<button class="item" id="net" aria-current="${view.name === "online"}"><span>Online</span>${S.usage?.level ? `<span class="tab-flag ${S.usage.level}" title="${Math.floor(S.usage.percent)}% of today's free limit is used">${Math.floor(S.usage.percent)}%</span>` : ""}${(S.settings.online.submitted || 0) + (S.settings.online.checks || 0) ? `<span class="tab-flag" title="Decks and answers from players that wait for you">${(S.settings.online.submitted || 0) + (S.settings.online.checks || 0)}</span>` : ""}</button><button class="item" id="set" aria-current="${view.name === "settings"}"><span>Settings</span></button></div>`;
  on("#side [data-deck]", "click", (_, b) => openDeck(+b.dataset.deck));
  on("#newdeck", "click", newDeck); on("#set", "click", openSettings); on("#net", "click", openOnline); on("#fb", "click", () => openFeedback()); on("#xw", "click", () => openTerms()); on("#side [data-new]", "click", async (_, b) => { await openSettings(); $("#" + b.dataset.new)?.scrollIntoView(); });
}
// What needs your attention: a new version, a newer or better model, a key that stopped working.
const isNew = x => x && !S.settings.dismissed.includes(x);
function notices() {
  const u = S.settings.updates, bad = Object.keys(S.settings.key_problem).filter(k => S.settings[k + "_consent"]);
  const l = [...bad.map(k => ["keys", `${ROUTES[k]} key problem`, "bad"]), ...(u.app && isNew("app " + u.app.version) ? [["updates", `Version ${u.app.version} is ready`]] : []),
    ...(Object.entries(u.models || {}).some(([t, m]) => t === S.settings.ollama_model && isNew(m.digest)) || u.suggest && isNew("model " + u.suggest.tag) ? [["local", "Newer AI model"]] : [])];
  return l.map(([to, t, c]) => `<button class="item news ${c || ""}" data-new="${to}"><span title="${esc(t)}">${esc(t)}</span></button>`).join("");
}
function leaving() { return !(view.editing && !confirm("Leave without saving your changes?")); }

// ---------- navigation ----------
async function loadDeck(id) { D = await api("decks/" + id); }
async function openDeck(id, tab) { if (!leaving()) return; await loadDeck(id); study = null; view = {name: "deck", id, tab: tab || (D.cards.length ? "cards" : "files"), flag: 0, filter: ""}; draw(); drawSide(); }
async function openSettings() { if (!leaving()) return; study = null; view = {name: "settings"}; drawSide(); $("#main").innerHTML = `<div class="wrap soft">Checking this computer</div>`; setup = await api("setup"); draw(); }
function newDeck() {
  dialog(`<form class="stack"><h2>New deck</h2><label class="field">Name<input type="text" id="n" maxlength="80" required placeholder="Biology midterm"></label>
    <label class="pick"><input type="checkbox" id="lo"><span>Keep this deck on this computer<br><span class="soft small">Its notes can only be used with local AI.</span></span></label>
    <div class="row"><button class="btn main">Create deck</button><button type="button" class="btn" data-close>Cancel</button></div></form>`, d => on("form", "submit", async e => {
      e.preventDefault(); const r = await api("decks", "POST", {name: $("#n").value, local_only: $("#lo").checked}); d.close(); await refresh(); await openDeck(r.id, "files");
    }, d));
}
function draw() {
  const m = $("#main"), top = m.scrollTop;
  ({home: drawHome, start: drawStart, deck: drawDeck, settings: drawSettings, study: drawStudy, book: drawBook, online: drawOnline, publish: drawPublish, feedback: drawFeedback, terms: drawTerms, termspub: drawTermsPublish})[view.name]();
  m.scrollTop = view.keep ? top : 0; view.keep = false;
}
function drawHome() {
  $("#main").innerHTML = `<div class="wrap stack" style="max-width:640px;padding-top:9vh"><h1>Turn your notes into cards you can drill.</h1>
    <p>Create a deck, then add lecture files. The app reads PDFs, scans, photos, Word and PowerPoint files. Anything it can't read or isn't sure about gets a flag for you to check.</p>
    <div class="row"><button class="btn main" id="a">New deck</button><button class="btn" id="b">Choose your AI</button></div></div>`;
  on("#a", "click", newDeck); on("#b", "click", openSettings);
}

// ---------- deck ----------
const pageOf = c => D.pages.find(p => p.id === c.page);
const srcOf = c => { const p = pageOf(c); return c.src || (p ? `${p.source_name}, ${low(p.label)}` : ""); };
// A note is shown with the question, unless it would give the answer away.
const leaks = c => { const n = new Set(toks(c.note)); return toks(c.answer + " " + c.correction).some(t => t.length > 2 && n.has(t)) || /length|thick|radius|meant|stand for|symbol|differ/i.test(c.question); };
const noteBox = c => c.note ? `<div class="note small cardnote">${rich(c.note)}</div>` : "";
const unreadEq = p => p.eqs.length && p.image && p.method !== "ai" && ["ok", "unclear"].includes(p.status);
const blurred = p => p.status === "unclear" || p.status === "partly";
const openDoubts = p => (p.doubt || []).filter(d => d.state === "open");
const inStudy = c => c.status !== "flagged" && !c.aside;                                       // everything else waits for you
const flagsOf = () => [...D.pages.filter(blurred).map(p => ({page: p})), ...D.cards.filter(c => c.status === "flagged" && !c.aside).map(c => ({card: c, page: pageOf(c)}))];
function drawDeck() {
  const d = D.deck, f = flagsOf(), ready = D.cards.filter(inStudy).length, aside = D.cards.filter(c => c.aside).length, paste = D.batches.filter(b => b.route === "paste" && b.status !== "done");
  const left = D.batches.filter(b => b.route !== "paste" && b.status !== "done"), working = busy(d.id);
  const readable = D.pages.some(p => ["ok", "fixed", "partly"].includes(p.status));
  if (view.tab === "aside" && !aside) view.tab = "cards";
  const strong = ready ? "study" : readable ? "make" : "";
  $("#main").innerHTML = `<div class="wrap">${S.settings.news ? `<div class="note row" style="margin-bottom:18px"><div class="grow">${esc(S.settings.news).replace(/\n/g, "<br>")}</div><button class="btn" id="seen">Got it</button></div>` : ""}<div class="row"><div class="grow"><h1>${esc(d.name)}</h1>
      <p class="soft">${plural(ready, "card")} ready${f.length ? `, ${plural(f.length, "flag")} to check` : ""}${d.local_only ? ". Stays on this computer" : ""}${pubLine(d.online)}</p></div>
      <button class="btn" id="opts">Deck options</button>
      <button class="btn" id="pub" ${ready && !working ? "" : "disabled"}>${d.online.at ? d.online.kind === "study" ? "Update shared deck" : "Update published deck" : "Publish or share"}</button>
      <button class="btn ${strong === "make" ? "main" : ""}" id="make" ${readable && !working ? "" : "disabled"}>Make cards</button>
      <button class="btn ${strong === "study" ? "main" : ""}" id="study" ${ready ? "" : "disabled"}>Study</button></div>
    ${left.length && !working ? `<div class="note red row" style="margin-top:16px"><div class="grow">${plural(left.length, "part")} of your notes still ${left.length === 1 ? "needs" : "need"} cards. ${esc(left.find(b => b.error)?.error || "")}</div>
      <select id="croute" style="width:auto" aria-label="AI to continue with">${usable().map(r => `<option value="${r}" ${r === left[0].route ? "selected" : ""}>${ROUTES[r]}</option>`).join("")}</select>
      <button class="btn" id="cont">Continue</button><button class="btn link" id="drop">Dismiss</button></div>` : ""}
    ${paste.length ? pasteBox(paste) : ""}
    <div class="tabs" role="tablist">${[["cards", "Cards", D.cards.length - aside], ["flags", "Flags", f.length], ...(aside ? [["aside", "Set aside", aside]] : []), ["files", "Files", D.sources.length]].map(([k, t, n]) =>
      `<button role="tab" data-tab="${k}" aria-selected="${view.tab === k}">${t} ${k === "flags" && n ? `<span class="tab-flag">${n}</span>` : `<span class="soft">${n}</span>`}</button>`).join("")}</div>
    <div id="tab"></div></div>`;
  on("[data-tab]", "click", (_, b) => { if (!leaving()) return; view.editing = false; view.tab = b.dataset.tab; view.keep = true; draw(); });
  on("#seen", "click", async () => { S.settings = await api("settings", "PATCH", {news: ""}); view.keep = true; draw(); });
  on("#make", "click", () => makeDialog()); on("#study", "click", () => studyDialog()); on("#opts", "click", deckOptions); on("#pub", "click", openPublish);
  on("#cont", "click", async () => { await api(`decks/${d.id}/continue`, "POST", {route: $("#croute").value}); await refresh(); draw(); });
  on("#drop", "click", async () => { await api(`decks/${d.id}/batches`, "DELETE"); await loadDeck(d.id); draw(); });
  wirePaste(paste);
  ({cards: tabCards, flags: tabFlags, aside: tabAside, files: tabFiles})[view.tab]($("#tab"));
}
function deckOptions() {
  const d = D.deck;
  dialog(`<div class="stack"><h2>Deck options</h2><label class="field">Name<input type="text" id="n" maxlength="80" value="${esc(d.name)}"></label>
    <label class="pick"><input type="checkbox" id="lo" ${d.local_only ? "checked" : ""}><span>Keep this deck on this computer</span></label>
    <div class="row"><button class="btn main" id="save">Save</button><button class="btn" data-close>Cancel</button><span class="grow"></span><button class="btn bad" id="del">Delete deck</button></div></div>`, x => {
      on("#save", "click", async () => { await api("decks/" + d.id, "PATCH", {name: $("#n").value, local_only: $("#lo").checked}); x.close(); await loadDeck(d.id); await refresh(); draw(); }, x);
      on("#del", "click", () => ask("Delete this deck?", `This removes ${plural(D.cards.length, "card")} and the app's copies of its files. Your original files are not touched. It can't be undone.${d.online.at ? " The copy on your server stays until you take it down on the Online page." : ""}`, "Delete deck",
        async () => { await api("decks/" + d.id, "DELETE"); D = null; view = {name: "home"}; await refresh(); draw(); }), x);
    });
}
// cards tab
const shown = c => c.type === "tf" || c.type === "mtf" ? (c.answer === "true" ? "True" : "False" + (c.correction ? `: ${c.accept[0] ? `“${c.accept[0]}” should be ` : ""}“${c.correction}”` : "")) : c.answer;
function tabCards(t) {
  const all = D.cards.filter(c => !c.aside);
  if (!all.length) { t.innerHTML = `<p class="soft">${D.pages.length ? "No cards yet. Press Make cards to write some from your files." : "No cards yet. Add a file first, in the Files tab."}</p>`; return; }
  const kinds = Object.keys(TYPES).filter(k => all.some(c => c.type === k));
  const list = all.filter(c => !view.filter || c.type === view.filter);
  t.innerHTML = `<div class="row small" style="margin-bottom:10px"><label class="row">Show <select id="fl" style="width:auto"><option value="">All types (${all.length})</option>${kinds.map(k =>
      `<option value="${k}" ${view.filter === k ? "selected" : ""}>${TYPES[k]} (${all.filter(c => c.type === k).length})</option>`).join("")}</select></label><span class="grow"></span><button class="btn" id="rk" ${busy(D.deck.id) ? "disabled" : ""}>Check cards again…</button></div>
    <div class="sheet lines">${list.map(c => `<div class="row" style="align-items:flex-start;flex-wrap:nowrap"><div class="grow stack tight"><div class="q">${rich(c.question)}</div><div class="ok q">${rich(shown(c))}</div>${noteBox(c)}
      <div class="soft small">${TYPES[c.type]}${c.topic ? ", " + esc(c.topic) : ""}${srcOf(c) ? `. ${esc(srcOf(c))}` : ""}${c.status === "flagged" ? ` <span class="red">Flagged</span>` : c.resolved ? ` ${c.resolved === "edited" ? "Edited" : "Confirmed"} by you` : ""}</div></div>
      <button class="btn link" data-edit="${c.id}">Edit</button></div>`).join("")}</div>`;
  on("#rk", "click", recheckDialog);
  on("#fl", "change", e => { view.filter = e.target.value; view.keep = true; draw(); });
  on("[data-edit]", "click", (_, b) => editDialog(D.cards.find(c => c.id === +b.dataset.edit)));
}
function recheckDialog() {
  const n = D.cards.filter(c => c.resolved === "confirmed").length;
  dialog(`<div class="stack"><h2>Check cards again</h2><p>Runs the app's current checks on the cards you already have. It takes a moment, uses no AI, and sends nothing anywhere. Cards with a problem move to Flags and stay out of Study until you resolve them. A flag the app raised by itself goes away if the current checks find nothing wrong. Flags you raised stay.</p>
    ${n ? `<label class="pick"><input type="checkbox" id="rc"><span>Include the ${plural(n, "card")} I confirmed</span></label>` : ""}
    <div class="row"><button class="btn main" id="y">Check cards</button><button class="btn" data-close>Cancel</button></div></div>`, d => on("#y", "click", async () => {
      const r = await api(`decks/${D.deck.id}/recheck`, "POST", {confirmed: !!$("#rc")?.checked}); d.close(); await loadDeck(D.deck.id); await refresh();
      if (r.found) { view.tab = "flags"; view.flag = 0; } draw();
      toast((r.found ? `${plural(r.found, "card")} flagged for you to check.` : "No new problems found.") + (r.cleared ? ` ${plural(r.cleared, "flag")} no longer ${r.cleared === 1 ? "applies" : "apply"}.` : "") + (r.shown ? ` ${plural(r.shown, "card")} tidied.` : "") + (r.aside ? ` ${plural(r.aside, "card")} set aside.` : ""));
    }, d));
}
function editForm(c) {
  const tf = c.type === "tf" || c.type === "mtf";
  return `<label class="field">${tf ? "Statement" : "Question"}<textarea id="eq">${esc(c.question)}</textarea></label>
    ${c.type === "mc" ? `<div class="field">Choices, with the correct one marked${[...c.choices, ...Array(Math.max(0, 4 - c.choices.length)).fill("")].map((x, i) => `<div class="row" style="flex-wrap:nowrap"><input type="radio" name="ec" value="${i}" aria-label="Choice ${i + 1} is correct" ${x && x === c.answer ? "checked" : ""}><input type="text" data-ch aria-label="Choice ${i + 1}" value="${esc(x)}"></div>`).join("")}</div>` : ""}
    ${tf ? `<div class="row">Answer ${["true", "false"].map(v => `<label class="pick"><input type="radio" name="et" value="${v}" ${c.answer === v ? "checked" : ""}>${v === "true" ? "True" : "False"}</label>`).join("")}</div>` : ""}
    ${c.type === "mtf" ? `<label class="field">Wrong word in the statement (if false)<input type="text" id="ew" value="${esc(c.accept[0] || "")}"></label><label class="field">Correction (if false)<input type="text" id="ek" value="${esc(c.correction)}"></label>` : ""}
    ${c.type === "id" ? `<label class="field">Answer<input type="text" id="ea" value="${esc(c.answer)}"></label><label class="field">Other accepted answers, separated by semicolons<input type="text" id="eo" value="${esc(c.accept.join("; "))}"></label>` : ""}
    <label class="field">Explanation<textarea id="ex">${esc(c.explanation)}</textarea></label>
    <label class="field">Note about symbols or lengths<textarea id="en" style="min-height:52px">${esc(c.note || "")}</textarea></label><div class="soft small">Write formulas between dollar signs, such as $T_c$ or $\\ce{H2O}$. The app adds the signs if it recognises an equation without them.</div>`;
}
function readForm(c, r) {
  const o = {action: "edit", question: $("#eq", r).value, explanation: $("#ex", r).value, note: $("#en", r).value};
  if (c.type === "mc") { const v = $$("[data-ch]", r).map(x => x.value.trim()), k = $("input[name=ec]:checked", r); o.choices = v.filter(Boolean); o.answer = k ? v[+k.value] : ""; }
  if (c.type === "tf" || c.type === "mtf") o.answer = $("input[name=et]:checked", r)?.value || "";
  if (c.type === "mtf") { const no = o.answer === "false"; o.accept = no && $("#ew", r).value.trim() ? [$("#ew", r).value] : []; o.correction = no ? $("#ek", r).value : ""; }
  if (c.type === "id") { o.answer = $("#ea", r).value; o.accept = $("#eo", r).value.split(";"); }
  return o;
}
function editDialog(c, after) {
  dialog(`<div class="stack"><h2>Edit card</h2>${editForm(c)}<div class="row"><button class="btn main" id="sv">Save</button><button class="btn" data-close>Cancel</button><span class="grow"></span><button class="btn bad" id="dl">Delete card</button></div></div>`, d => {
    const done = async () => { d.close(); await loadDeck(D.deck.id); await refresh(); view.keep = true; after ? after() : draw(); };
    on("#sv", "click", async () => { await api("cards/" + c.id, "PATCH", readForm(c, d)); await done(); }, d);
    on("#dl", "click", async () => { await api("cards/" + c.id, "DELETE"); await done(); }, d);
  });
}
// source picture with the quoted line marked
function sourceView(p, evidence, weak) {
  if (!p) return `<p class="soft">${D?.deck.sent?.player ? `There is no page to compare this with: ${esc(D.deck.sent.name)} sent the card. Check it against your notes or book.` : "The page this came from was removed."}</p>`;
  const ev = new Set(toks(evidence)), ec = compact(evidence);
  const hit = l => { const t = toks(l.t); if (!ec || !t.length) return false; const n = t.filter(x => ev.has(x)).length / t.length; return compact(l.t).includes(ec) || (t.length > 2 && n >= .75) || (t.length === 2 && n === 1 && ec.includes(compact(l.t))); };
  const boxes = p.lines.map(l => { const w = weak && l.c < .75; if (!w && !hit(l)) return ""; const [a, b, c, d] = l.b; return `<i class="${w ? "weak" : ""}" style="left:${a * 100}%;top:${b * 100}%;width:${(c - a) * 100}%;height:${(d - b) * 100}%"></i>`; }).join("");
  const head = `<div class="soft small" style="margin-bottom:6px">${esc(p.source_name)}, ${esc(low(p.label))}${p.section ? `. ${esc(p.section)}` : ""}</div>`;
  if (p.image) return head + `<div class="src"><div class="in"><img src="/page-image/${encodeURIComponent(p.image)}?k=${TOKEN}" alt="Picture of ${esc(p.label)}" title="Click to zoom">${boxes}</div></div>`;
  if (evidence && !p.text.includes(evidence)) evidence = evidence.replace(/\$/g, "");                // the page may have the equation without dollar signs
  const i = evidence ? p.text.indexOf(evidence) : -1;
  return head + `<div class="sheet srctext">${i < 0 ? esc(p.text) : esc(p.text.slice(0, i)) + "<mark>" + esc(evidence) + "</mark>" + esc(p.text.slice(i + evidence.length))}</div>`;
}
function wireSource() {
  $$(".src").forEach(s => {
    const im = $("img", s), first = () => { const b = $("i", s); if (b) s.scrollTop = Math.max(0, b.offsetTop - 90); };
    im.complete ? first() : im.addEventListener("load", first);
    im.addEventListener("click", e => { const x = e.offsetX / im.clientWidth, y = e.offsetY / im.clientHeight; if (s.classList.toggle("zoom")) { s.scrollLeft = x * im.clientWidth - s.clientWidth / 2; s.scrollTop = y * im.clientHeight - s.clientHeight / 2; } });
  });
}
// set aside tab: cards that only test memory of the slides. You decide what happens to them.
function tabAside(t) {
  const l = D.cards.filter(c => c.aside), idle = !busy(D.deck.id), pages = new Set(l.map(c => c.page).filter(Boolean)).size;
  t.innerHTML = `<div class="stack"><p>An exam wouldn't ask these. They only test whether you remember one worked example, or they give their answer away. They stay out of Study until you put them back.</p>
    <div class="row"><button class="btn main" id="ab" ${idle && pages ? "" : "disabled"}>Make better cards from these pages</button><button class="btn" id="ar" ${idle ? "" : "disabled"}>Put all ${l.length} back</button><span class="grow"></span><button class="btn bad" id="ad" ${idle ? "" : "disabled"}>Delete all ${l.length}</button></div>
    <div class="sheet lines">${l.map(c => `<div class="row" style="align-items:flex-start;flex-wrap:nowrap"><div class="grow stack tight"><div class="q">${rich(c.question)}</div><div class="ok q">${rich(shown(c))}</div>
      <div class="red small q">${rich(c.aside)}</div><div class="soft small">${TYPES[c.type]}${srcOf(c) ? `. ${esc(srcOf(c))}` : ""}${c.status === "flagged" ? ". Also flagged, so it goes to Flags if you put it back" : ""}</div></div>
      <button class="btn link" data-back="${c.id}">Put back</button><button class="btn link" data-gone="${c.id}">Delete</button></div>`).join("")}</div></div>`;
  const act = async (action, ids) => { const r = await api(`decks/${D.deck.id}/aside`, "POST", {action, ids}); await loadDeck(D.deck.id); await refresh(); view.keep = true; draw();
    toast(action === "restore" ? `${plural(r.n, "card")} put back.${r.flagged ? ` ${r.flagged} of them ${r.flagged === 1 ? "is" : "are"} in Flags.` : ""}` : `Deleted ${plural(r.n, "card")}.`); };
  on("#ab", "click", () => makeDialog("aside")); on("#ar", "click", () => act("restore"));
  on("#ad", "click", () => ask(`Delete ${plural(l.length, "card")}?`, "The app saves a backup copy first, but there is no undo button.", "Delete them", () => act("delete")));
  on("[data-back]", "click", (_, b) => act("restore", [+b.dataset.back])); on("[data-gone]", "click", (_, b) => act("delete", [+b.dataset.gone]));
}
// flags tab
const maths = t => rich(`$$${t}$$`);
const SETTLED = {first: "Kept as it is.", second: "The other reading is used now.", typed: "Your equation is used now.", out: "Left out. No card will ask about it.", add: "Added to the page."};
function doubtBox(d) {
  const b = (a, t, main) => `<button class="btn ${main ? "main" : ""}" data-settle="${d.id}" data-act="${a}">${t}</button>`;
  const own = d.own ? `<div class="small"><span class="soft">The PDF's own text:</span> ${esc(d.own)}</div>` : "";
  if (d.kind === "words") return `<div class="sheet stack tight"><div>${rich(d.why)}</div><blockquote class="q">${esc(d.own)}</blockquote>${d.rows ? `<div class="srctext small">${esc(d.rows.join("\n"))}</div>` : ""}
    <div class="row">${d.rows ? b("first", "The table is right") + b("out", "Leave these rows out") : b("add", "Add these words", true) + b("first", "Not needed")}</div></div>`;
  if (d.kind === "unknown") return `<div class="sheet stack tight"><div>${rich(d.why)}</div><details><summary class="small">${plural(d.texs.length, "equation")} left out until then</summary><div class="q">${d.texs.map(maths).join("<br>")}</div></details>
    <div class="row"><button class="btn main" data-again-ai>Read again with AI</button>${b("first", "I checked, they are all right")}${b("out", "Leave them out")}</div></div>`;
  return `<div class="sheet stack tight"><div>${rich(d.why)}</div><div class="two">${d.tex ? `<div class="stack tight"><b class="small">In the text</b><div class="q">${d.kind === "line" ? esc(d.tex) : maths(d.tex)}</div>${d.kind === "line" ? "" : `<div>${b("first", "This is right", !d.alt)}</div>`}</div>` : ""}
      ${d.alt ? `<div class="stack tight"><b class="small">${d.tex ? "Other reading" : "Missing from the text"}</b><div class="q">${maths(d.alt)}</div><div>${b("second", d.tex ? "Use this one" : "Add it", true)}</div></div>` : ""}</div>${own}
    <form class="row" data-typed="${d.id}" data-line="${d.kind === "line" ? 1 : ""}"><input type="text" class="grow" aria-label="Type it yourself" placeholder="Or type it yourself" value=""><button class="btn">Use mine</button>${b("out", "Leave it out")}</form><div class="q" data-look></div></div>`;
}
function tabFlags(t) {
  const f = flagsOf();
  if (!f.length) { t.innerHTML = `<p class="soft">${D.cards.length ? "No flags. Every card passed the checks or was confirmed by you." : "No flags yet. Pages the app can't read and cards it isn't sure about will show up here."}</p>`; return; }
  view.flag = Math.min(view.flag, f.length - 1);
  const {card: c, page: p} = f[view.flag], isPage = !c;
  const why = isPage ? p.reasons : c.reasons, ds = isPage ? openDoubts(p) : [], partly = isPage && p.status === "partly";
  const old = D.pages.filter(x => x.image && blurred(x) && openDoubts(x).some(d => d.kind === "unknown"));
  t.innerHTML = `<div class="row" style="margin-bottom:14px"><button class="btn" id="pv" ${view.flag ? "" : "disabled"}>Previous</button><button class="btn" id="nx" ${view.flag < f.length - 1 ? "" : "disabled"}>Next</button>
      <span class="soft">Flag ${view.flag + 1} of ${f.length}</span><span class="grow"></span>${f.some(x => x.card) ? `<button class="btn bad" id="da" ${busy(D.deck.id) ? "disabled" : ""}>Delete all flagged cards</button>` : ""}</div>
    ${isPage && old.length > 1 ? `<div class="note row" style="margin-bottom:14px"><div class="grow">${plural(old.length, "page")} here ${old.length === 1 ? "was" : "were"} read by an older version, which didn't note every difference it found. Reading them again with AI settles this.</div><button class="btn" id="olds" ${busy(D.deck.id) ? "disabled" : ""}>Read these ${old.length} again…</button></div>` : ""}
    <div class="split"><div>${sourceView(p, c?.evidence || "", isPage && !partly)}</div><div class="stack">
      ${why.length ? `<ul class="why">${why.map(w => `<li>${rich(w)}</li>`).join("")}</ul>` : ""}
      ${isPage ? `${ds.length ? `<div><b>${plural(ds.length, "part")} of this page ${ds.length === 1 ? "isn't" : "aren't"} certain</b><p class="soft small">${partly ? `The rest of the page is used for cards. Nothing is made from ${ds.length === 1 ? "this part" : "these parts"} until you settle ${ds.length === 1 ? "it" : "them"}.` : "Compare them with the picture."}</p></div>${ds.map(doubtBox).join("")}` : ""}
        <details id="whole" ${partly && !view.whole ? "" : "open"}><summary>${partly ? "Correct the whole page yourself" : "What the app read on this page"}</summary><div class="stack" style="margin-top:8px"><textarea id="pt" aria-label="Text of the page" style="min-height:260px">${esc(p.text)}</textarea>
        ${/\$/.test(p.text) ? `<div class="field"><b>How it looks</b><div class="sheet q" id="pv2" style="max-height:44vh;overflow:auto">${rich(p.text)}</div></div>` : ""}
        ${partly ? "" : `<p class="soft small">No cards are made from this page until you check it. Red boxes mark the weakest text.</p>`}<div><button class="btn ${partly ? "" : "main"}" id="ps">Text is correct now</button></div></div></details>
        <div class="row">${p.image ? `<button class="btn" id="pa">Read again with AI</button>` : ""}<button class="btn" id="pk">Skip page</button></div>`
      : view.editing ? `<div id="ef" class="stack">${editForm(c)}<div class="row"><button class="btn main" id="sv">Save and resolve</button><button class="btn" id="cx">Cancel</button></div></div>`
      : `<div class="sheet stack"><div class="soft small">${TYPES[c.type]}</div><div class="q" style="font-size:17px">${rich(c.question)}</div>
        ${c.type === "mc" ? `<ul class="choices">${c.choices.map(x => `<li class="q ${x === c.answer ? "ok" : ""}">${x === c.answer ? "<b>✓</b> " : ""}${rich(x)}</li>`).join("")}</ul>` : `<div class="ok q"><b>${rich(shown(c))}</b></div>`}
        ${c.explanation ? `<div class="q">${rich(c.explanation)}</div>` : ""}${noteBox(c)}${c.evidence ? `<div class="soft small q">Quoted passage: ${rich(c.evidence)}</div>` : ""}<div class="soft small">${esc(srcOf(c))}</div></div>
        <div class="row"><button class="btn main" id="cf">Confirm, it's correct</button><button class="btn" id="ed">Edit</button><button class="btn bad" id="dl">Delete card</button></div>`}
    </div></div>`;
  wireSource();
  const step = n => { if (!leaving()) return; view.editing = false; view.flag += n; view.keep = true; draw(); };
  on("#pv", "click", () => step(-1)); on("#nx", "click", () => step(1));
  on("#da", "click", () => { if (!leaving()) return; view.editing = false; const n = f.filter(x => x.card).length, pg = f.length - n;
    ask(`Delete ${plural(n, "flagged card")}?`, `Your other ${plural(D.cards.length - n, "card")} stay${D.cards.length - n === 1 ? "s" : ""}.${pg ? ` ${plural(pg, "flagged page")} stay${pg === 1 ? "s" : ""} here for you to check.` : ""} The app saves a backup copy first, but there is no undo button.`, `Delete ${plural(n, "card")}`,
      async () => { const r = await api(`decks/${D.deck.id}/flagged`, "DELETE"); await loadDeck(D.deck.id); await refresh(); view.flag = 0; draw(); toast(`Deleted ${plural(r.deleted, "flagged card")}.`); }); });
  const done = async () => { view.editing = false; await loadDeck(D.deck.id); await refresh(); view.keep = true; draw(); };
  on("#cf", "click", async () => { await api("cards/" + c.id, "PATCH", {action: "confirm"}); await done(); });
  on("#ed", "click", () => { view.editing = true; view.keep = true; draw(); }); on("#cx", "click", () => { view.editing = false; view.keep = true; draw(); });
  on("#sv", "click", async () => { await api("cards/" + c.id, "PATCH", readForm(c, $("#ef"))); await done(); });
  on("#dl", "click", async () => { await api("cards/" + c.id, "DELETE"); await done(); });
  on("[data-settle]", "click", async (e, b) => { e.preventDefault(); if (!leaving()) return; await api(`pages/${p.id}/doubt`, "POST", {id: +b.dataset.settle, action: b.dataset.act}); await done(); toast(SETTLED[b.dataset.act]); });
  on("[data-typed] input", "input", (e, i) => { const f = i.closest("form"); if (!f.dataset.line) f.nextElementSibling.innerHTML = i.value.trim() ? maths(i.value.replace(/\$/g, "")) : ""; });
  on("[data-typed]", "submit", async (e, f) => { e.preventDefault(); if (!leaving()) return; await api(`pages/${p.id}/doubt`, "POST", {id: +f.dataset.typed, action: "typed", text: $("input", f).value}); await done(); toast(SETTLED.typed); });
  on("[data-again-ai]", "click", () => { if (leaving()) { view.editing = false; rereadDialog([p]); } }); on("#olds", "click", () => { if (leaving()) { view.editing = false; rereadDialog(old); } });
  on("#pt", "input", () => { view.editing = true; if ($("#pv2")) $("#pv2").innerHTML = rich($("#pt").value); });
  on("#ps", "click", async () => { await api("pages/" + p.id, "PATCH", {text: $("#pt").value}); await done(); });
  on("#pk", "click", async () => { await api("pages/" + p.id, "PATCH", {action: "skip"}); await done(); });
  on("#pa", "click", () => { if (leaving()) { view.editing = false; rereadDialog([p]); } });
}
function rereadDialog(pages) {
  const can = usable(), cur = can.includes(S.settings.route) ? S.settings.route : can[0];
  const scans = pages.filter(p => p.method === "ocr"), eq = pages.filter(unreadEq), one = pages.length === 1;
  const sets = [["eq", "Pages with equations the app can't read reliably", eq], ["scans", "Scanned pages only", scans], ["all", "Every page that has a picture", pages]].filter(([k, , l]) => l.length && (k === "all" || l.length < pages.length));
  const chosen = d => one ? pages : sets.find(x => x[0] === ($("[name=rs]:checked", d)?.value || sets[0][0]))[2];
  dialog(`<div class="stack"><h2>${one ? "Read this page again with AI" : "Re-read pictures with AI"}</h2><p>The AI looks at the page picture and writes out the text, including equations. The result replaces the current text, and is flagged if it disagrees with the first reading. Equations are read twice. Any that differ are left out of your cards until you settle them. ${one ? "" : "You only need this if the text the app read looks wrong."}</p>
    ${one || sets.length < 2 ? "" : `<div class="field"><b>Pages</b>${sets.map(([k, t, l], i) => `<label class="pick"><input type="radio" name="rs" value="${k}" ${i ? "" : "checked"}><span>${t} (${l.length})</span></label>`).join("")}</div>`}
    <label class="field">AI<select id="r">${can.map(r => `<option value="${r}" ${r === cur ? "selected" : ""}>${ROUTES[r]}</option>`).join("")}</select></label>
    <p class="soft small" id="rq"></p>
    <div class="row"><button class="btn main" id="y">${one ? "Read page" : "Re-read pages"}</button><button class="btn" data-close>Cancel</button></div></div>`, d => {
      const say = () => $("#rq").textContent = `Uses ${plural(chosen(d).length + chosen(d).filter(p => p.eqs.length).length, "request")}. ` + (CLOUD[$("#r").value] ? `The page pictures are sent to ${CLOUD[$("#r").value]}.` : "The page pictures stay on this computer.");
      on("input,select", "input", say, d); say();
      on("#y", "click", async () => { await api(`decks/${D.deck.id}/reread`, "POST", {pages: chosen(d).map(p => p.id), route: $("#r").value}); d.close(); await refresh(); draw(); }, d);
    });
}
// files tab
// The start of a page, without the lines that every slide of the file repeats.
const often = new WeakMap();
function gist(p) {
  if (!often.has(D)) { const n = {}; for (const q of D.pages) for (const l of new Set(q.text.replace(/ \| /g, " ").split("\n").map(l => l.trim()))) n[q.source + l] = (n[q.source + l] || 0) + 1; often.set(D, n); }
  const n = often.get(D), all = D.pages.filter(q => q.source === p.source).length, ls = p.text.replace(/ \| /g, " ").split("\n").map(l => l.trim()).filter(Boolean);
  return (all < 5 ? ls : ls.filter(l => n[p.source + l] < .4 * all)).join(" ").slice(0, 110) || ls.join(" ").slice(0, 110);
}
const METHOD = {text: "Text", mixed: "Text and pictures", ocr: "Scan", ai: "Read by AI"};
function tabFiles(t) {
  t.innerHTML = `<div class="stack"><div class="drop" id="dz"><p><b>Drop files here</b> or <button class="btn" id="ch">Choose files</button></p><p class="soft small" style="margin-top:8px">PDF, Word, PowerPoint, photos and scans (JPG, PNG, HEIC, WEBP, TIFF), text and Markdown</p>
      <p style="margin-top:12px"><button class="btn" id="bk">Add a book and pick its pages…</button></p><input type="file" id="fi" multiple hidden accept=".pdf,.docx,.pptx,.doc,.ppt,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff,.heic,.heif,.txt,.md"></div>
    ${[...D.sources].sort((a, b) => (a.role === "book") - (b.role === "book")).map(s => { if (s.role === "book" && s.state !== "ready") return bookRow(s); const ps = D.pages.filter(p => p.source === s.id), bad = ps.filter(p => p.status === "unclear"), part = ps.filter(p => p.status === "partly"), scans = ps.filter(p => p.image && p.status !== "step" && (["ocr", "mixed"].includes(p.method) || unreadEq(p))), steps = ps.filter(p => p.status === "step"), eq = ps.filter(unreadEq), slides = /\.(pdf|pptx?)$/i.test(s.name) && s.role !== "book", skipping = s.opts.steps ?? S.settings.skip_steps, idle = !busy(D.deck.id);
      return `<div class="sheet stack tight"><div class="row"><h3 class="grow" style="overflow-wrap:anywhere">${esc(s.name)} <span class="soft small" style="font-weight:400">${s.role === "book" ? "Book, adds depth" : "Main source"}</span></h3>${s.role === "book" ? `<button class="btn" data-pick="${s.id}" ${idle ? "" : "disabled"}>Change pages…</button>` : ""}${s.state === "error" ? `<button class="btn" data-again="${s.id}">Read again</button>` : ""}
        ${scans.length ? `<button class="btn" data-ai="${s.id}" ${idle ? "" : "disabled"}>Re-read pictures with AI…</button>` : ""}${s.state === "ready" ? `<button class="btn link" data-again="${s.id}" ${idle ? "" : "disabled"}>Read file again</button>` : ""}<button class="btn link" data-rm="${s.id}">Remove</button></div>
        <div class="${s.state === "error" ? "red" : "soft"}">${s.state === "ready" ? `${plural(ps.length - steps.length, "page")} read${bad.length ? `, ${bad.length} flagged` : ""}${part.length ? `, ${part.length} with a part that isn't certain` : ""}. ${esc(s.note)}` : s.state === "error" ? esc(s.error) : "Reading this file"}</div>
        ${s.state === "ready" && slides && (steps.length || !skipping) ? `<label class="pick"><input type="checkbox" data-steps="${s.id}" ${skipping ? "checked" : ""} ${idle ? "" : "disabled"}><span>Skip build-up slides${steps.length ? `: <b>${steps.length} skipped</b> of ${ps.length}, because everything on them is also on a later slide` : ""}</span></label>` : ""}
        ${eq.length ? `<div class="note row"><div class="grow">${plural(eq.length, "page")} ${eq.length === 1 ? "has" : "have"} equations the app can't read reliably. Let the AI read ${eq.length === 1 ? "it" : "them"} before you make cards.</div><button class="btn" data-eq="${s.id}" ${idle ? "" : "disabled"}>Read equations with AI…</button></div>` : ""}
        ${ps.length ? `<details data-src="${s.id}" ${view.open === s.id ? "open" : ""}><summary class="small">Show pages</summary><div class="lines" style="margin-top:8px">${ps.map(p => `<div class="row small"><button class="btn link" data-pg="${p.id}">${esc(p.label)}</button><span class="soft">${METHOD[p.method]}${unreadEq(p) ? ", equations" : ""}</span>
          <span class="grow soft" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(gist(p)) || "Blank"}</span><span class="${blurred(p) ? "red" : "soft"}">${{partly: `${plural(openDoubts(p).length, "part")} to check`, ok: "", fixed: "Checked by you", skipped: "Skipped", unclear: "Flagged", step: `Build-up of page ${p.final}`}[p.status]}</span></div>`).join("")}</div></details>` : ""}</div>`; }).join("")}</div>`;
  const send = async files => {
    if (!files.length) return;
    const fd = new FormData(); for (const f of files) fd.append("files", f);
    toast("Adding " + plural(files.length, "file"));
    const r = await api(`decks/${D.deck.id}/files`, "POST", fd);
    if (r.errors.length) toast(r.errors.join(" "));
    else if (r.books.length) toast("That is a long PDF, so it is treated as a book. You choose which pages to use.");
    await refresh(); await loadDeck(D.deck.id); draw();
  };
  const dz = $("#dz");
  on("#bk", "click", addBook); on("[data-pick]", "click", (_, b) => openBook(+b.dataset.pick));
  on("[data-eq]", "click", (_, b) => rereadDialog(D.pages.filter(p => p.source === +b.dataset.eq && unreadEq(p))));
  on("[data-steps]", "change", (e, b) => { const skip = b.checked; ask(skip ? "Skip build-up slides?" : "Use every slide?", skip ? "The file is read again. Slides that only repeat part of a later slide are left out when cards are made. Cards you already have stay." : "The file is read again with every slide. Repeated slides can lead to repeated cards.", "Read file again",
    async () => { await api(`sources/${b.dataset.steps}/steps`, "POST", {skip}); await refresh(); await loadDeck(D.deck.id); draw(); }); b.checked = !skip; });
  on("#ch", "click", () => $("#fi").click()); on("#fi", "change", e => send([...e.target.files]));
  dz.ondragover = e => { e.preventDefault(); dz.classList.add("over"); }; dz.ondragleave = () => dz.classList.remove("over");
  dz.ondrop = go(async e => { e.preventDefault(); dz.classList.remove("over"); await send([...e.dataTransfer.files]); });
  on("[data-again]", "click", (_, b) => { const s = D.sources.find(x => x.id === +b.dataset.again), f = async () => { await api(`sources/${s.id}/read`, "POST"); await refresh(); await loadDeck(D.deck.id); draw(); };
    s.state === "error" ? f() : ask("Read this file again?", "The text of its pages is replaced with a new reading. Your cards stay, and so do pages you corrected or skipped and pages read by AI.", "Read file again", f); });
  on("[data-ai]", "click", (_, b) => rereadDialog(D.pages.filter(p => p.source === +b.dataset.ai && p.image && p.status !== "step" && (["ocr", "mixed"].includes(p.method) || unreadEq(p)))));
  on("[data-rm]", "click", (_, b) => ask("Remove this file?", "The app's copy and its page pictures are deleted. Cards already made from it stay, and still say which file and page they came from.", "Remove file", async () => { await api("sources/" + b.dataset.rm, "DELETE"); await loadDeck(D.deck.id); await refresh(); draw(); }));
  $$("details[data-src]").forEach(d => d.ontoggle = () => { if (d.open) view.open = +d.dataset.src; });
  on("[data-pg]", "click", (_, b) => { const p = D.pages.find(x => x.id === +b.dataset.pg);
    const d = dialog(`<div class="stack"><div class="row"><h2 class="grow">${esc(p.label)}</h2><button class="btn" data-close>Close</button></div><div class="split"><div>${sourceView({...p, lines: p.lines}, "", p.method === "ocr")}</div><div class="stack"><label class="field">Text used for cards<textarea id="tx" style="min-height:46vh">${esc(p.text)}</textarea></label><div class="row"><button class="btn main" id="sv">Save text</button></div></div></div></div>`, d =>
      on("#sv", "click", async () => { await api("pages/" + p.id, "PATCH", {text: $("#tx").value}); d.close(); await loadDeck(D.deck.id); await refresh(); view.keep = true; draw(); }, d));
    d.style.width = "min(1100px,95vw)"; d.addEventListener("close", () => d.style.width = "", {once: true}); wireSource(); });
}
// ---------- books ----------
function bookRow(s) {
  const idle = !busy(D.deck.id);
  return `<div class="sheet stack tight"><div class="row"><h3 class="grow" style="overflow-wrap:anywhere">${esc(s.name)} <span class="soft small" style="font-weight:400">Book, adds depth</span></h3>
    ${s.state === "pick" ? `<button class="btn main" data-pick="${s.id}">Choose pages</button>` : s.state === "error" ? `<button class="btn" data-again="${s.id}">Read again</button>` : ""}<button class="btn link" data-rm="${s.id}">Remove</button></div>
    <div class="${s.state === "error" ? "red" : "soft"}">${s.state === "pick" ? "The contents are read. Nothing is added to the deck until you choose the pages." : s.state === "error" ? esc(s.error) : s.state === "outline" ? "Reading the contents" : "Reading the pages you chose"}</div></div>`;
}
function addBook() {
  dialog(`<form class="stack"><h2>Add a book</h2><p>The app reads the book's contents and suggests sections for your coverage list. You choose the pages before anything is added. Your original file is never changed.</p>
    <label class="field">Book (PDF)<input type="file" id="bf" accept=".pdf" required></label>
    <label class="field">Coverage list<textarea id="cv" style="min-height:200px" placeholder="Unit 1: Waves\n1. Kinds of waves\n2. Speed of a wave\n…">${esc(D.deck.coverage)}</textarea><span class="soft small">Paste it as it is. It is kept with this deck and used for every book. You can leave it blank and pick sections yourself.</span></label>
    <div class="row"><button class="btn main">Add book</button><button type="button" class="btn" data-close>Cancel</button></div></form>`, d => on("form", "submit", async e => {
      e.preventDefault(); const f = $("#bf").files[0]; if (!f) return;
      const b = $(".btn.main", d); b.disabled = true; b.textContent = "Adding";
      try {
        await api("decks/" + D.deck.id, "PATCH", {coverage: $("#cv").value});
        const fd = new FormData(); fd.append("book", "1"); fd.append("files", f);
        const r = await api(`decks/${D.deck.id}/files`, "POST", fd);
        if (r.errors.length) throw Error(r.errors.join(" "));
      } finally { b.disabled = false; b.textContent = "Add book"; }
      d.close(); await refresh(); await loadDeck(D.deck.id); draw();
    }, d));
}
let B = null;                                    // the book being picked from
const HOW = {bookmarks: "its bookmarks", "printed contents": "its printed contents pages", "scanned contents": "its scanned contents pages"};
async function openBook(id) { if (!leaving()) return; const o = await api(`sources/${id}/outline`); setBook(o); view = {name: "book", id: D.deck.id, all: o.how === "none" ? false : !o.matches.some(m => m.sections.length), find: ""}; draw(); }
function setBook(o, keep) {
  o.back = {}; for (const [i, v] of Object.entries(o.printed)) if (!(v in o.back)) o.back[v] = +i;
  o.numbered = Object.keys(o.printed).length > 0;
  const hit = {}; for (const m of o.matches) for (const k of m.sections) (hit[k] ??= []).push(m.item);
  const picks = o.source.opts.picks || [], was = new Map((keep || picks.map(p => ({...p, on: true}))).filter(p => p.id != null).map(p => [p.id, p]));
  o.rows = o.sections.filter(r => r.num || r.skip).map(r => ({...r, hits: hit[r.id] || [], on: was.has(r.id) ? was.get(r.id).on : !keep && picks.length ? false : !!hit[r.id], first: was.get(r.id)?.first ?? r.first, last: was.get(r.id)?.last ?? r.last}));
  o.own = keep ? B.own : picks.filter(p => p.id == null).map(p => ({...p, on: true}));
  o.problems = keep ? B.problems : !!o.source.opts.problems;
  B = o;
}
const pageNo = i => B.printed[i] ?? (B.numbered ? null : i + 1);                             // what the book prints on PDF page i
const showNo = i => pageNo(i) ?? `pdf ${i + 1}`;
function readNo(t) {                                                                           // back from what was typed
  t = t.trim().toLowerCase(); const m = t.match(/^pdf\s*(\d+)$/); if (m) return m[1] - 1;
  if (!/^\d+$/.test(t)) return NaN; return B.numbered ? B.back[+t] ?? NaN : t - 1;
}
const chosenRows = () => [...B.rows.filter(r => r.on && (!r.skip || B.problems)), ...B.own.filter(r => r.on)];
function drawBook() {
  const o = B, q = view.find.toLowerCase(), items = o.items;
  const visible = o.rows.filter(r => (!r.skip || o.problems) && (q ? (r.num + " " + r.name).toLowerCase().includes(q) : view.all || r.hits.length || r.on));
  const weak = o.how === "none" ? [] : o.matches.filter(m => m.sections.length && m.lacks?.length), later = (o.source.opts.picks || []).length ? o.rows.filter(r => r.hits.length && !r.on) : [];
  const missing = o.matches.filter(m => !m.sections.length), chapters = [...new Set(visible.map(r => r.chapter))];
  const tag = k => { const i = items[k], l = (i.lesson.match(/^\w+\s+([\w.]+)/) || [])[1]; return (l ? l + "." : "") + i.n; };
  const row = (r, k, own) => `<div class="pickrow ${r.on ? "" : "off"}"><input type="checkbox" data-on="${k}" ${own ? "data-own" : ""} ${r.on ? "checked" : ""} aria-label="Use ${esc(r.title)}">
    <div class="grow"><div>${r.num ? `<b>${esc(r.num)}</b> ` : ""}${esc(r.name || r.title || "Pages you added")}${r.is_chapter ? ` <span class="soft small">whole chapter</span>` : r.inner ? ` <span class="soft small">with its subsections</span>` : ""}</div>
      ${r.hits?.length ? `<div class="small soft">${r.hits.map(h => `<span class="chip" title="${esc(items[h].text)}">${esc(tag(h))}</span> ${esc(items[h].text.split(/[:.]/)[0].slice(0, 60))}`).join(" &nbsp; ")}</div>` : ""}</div>
    <div class="small ${r.found === false ? "red" : "soft"}">${own || r.found ? "" : r.found === false ? "Heading not found. Check the page." : r.num ? "Heading not checked" : ""}</div>
    <div class="range"><input type="text" data-a="${k}" ${own ? "data-own" : ""} value="${showNo(r.first)}" aria-label="First page"> to <input type="text" data-b="${k}" ${own ? "data-own" : ""} value="${showNo(r.last)}" aria-label="Last page"></div>
    <button class="btn link" data-see="${k}" ${own ? "data-own" : ""}>See page</button></div>`;
  const n = new Set(chosenRows().flatMap(r => Array.from({length: Math.max(0, r.last - r.first + 1)}, (_, i) => r.first + i))).size;
  $("#main").innerHTML = `<div class="wrap stack" style="padding-bottom:90px"><div class="row"><h1 class="grow">Choose pages</h1><button class="btn" id="bx">Back to deck</button></div>
    <p>${esc(o.source.name)}, ${o.pages} pages. ${o.how === "none" ? "This book has no contents the app could use, so type the pages you want." : `Sections come from ${HOW[o.how]}.${o.to_check ? ` ${o.checked} of ${o.to_check} headings were found on their pages.` : ""}`}
      ${o.numbered ? `Page numbers are the ones printed in the book, matched using ${esc(o.numbers_from)}.` : "Page numbers count from the first page of the PDF."}</p>
    <details ${items.length ? "" : "open"}><summary>Your coverage list (${plural(items.length, "item")})</summary><div class="stack" style="margin-top:10px"><textarea id="cv" style="min-height:220px" aria-label="Coverage list">${esc(o.coverage)}</textarea><div><button class="btn" id="cm">Match again</button></div></div></details>
    ${missing.length && items.length && o.how !== "none" ? `<div class="note red stack tight"><b>${plural(missing.length, "coverage item")} with no match in this book</b>${missing.map(m => `<div class="small">${esc(tag(m.item))}. ${esc(items[m.item].text)}${m.why ? ` <span class="soft">(${m.why === "names another book" ? "names sections of another book" : esc(m.why)})</span>` : ""}</div>`).join("")}</div>` : ""}
    ${weak.length ? `<div class="note stack tight"><b>${plural(weak.length, "coverage item")} only partly matched</b>${weak.map(m => `<div class="small">${esc(tag(m.item))}. No suggested section is clearly about ${m.lacks.map(x => `“${esc(x)}”`).join(", ")}.</div>`).join("")}<div class="small soft">Look for it with Find a section, or add its pages yourself. The book may not cover it.</div></div>` : ""}
    ${later.length ? `<div class="note row"><div class="grow">${plural(later.length, "suggested section")} ${later.length === 1 ? "isn't" : "aren't"} in your deck: ${later.map(r => esc(r.num)).join(", ")}.</div><button class="btn" id="tk">Tick ${later.length === 1 ? "it" : "them"}</button></div>` : ""}
    ${o.how === "none" ? "" : `<div class="row"><input type="text" id="fd" placeholder="Find a section" value="${esc(view.find)}" style="max-width:260px" aria-label="Find a section"><label class="pick"><input type="checkbox" id="al" ${view.all ? "checked" : ""}><span>Show every section, not just the suggested ones</span></label></div>`}
    ${chapters.map(c => `<section class="stack tight"><h3>${esc(c || "Other")}</h3><div class="sheet lines">${visible.filter(r => r.chapter === c).map(r => row(r, r.id)).join("")}</div></section>`).join("")}
    <section class="stack tight"><h3>Pages you add yourself</h3><div class="sheet lines">${o.own.map((r, i) => row(r, i, true)).join("")}
      <form class="row" id="ow"><input type="text" id="oa" placeholder="From page" style="width:110px" aria-label="From page"> to <input type="text" id="ob" placeholder="To page" style="width:110px" aria-label="To page"><input type="text" id="ot" placeholder="What it covers (optional)" style="flex:1;min-width:180px" aria-label="What it covers"><button class="btn">Add pages</button></form>
      ${o.numbered ? `<p class="soft small">For a page without a printed number, type pdf and its place in the file, such as pdf 12.</p>` : ""}</div></section>
    <label class="pick"><input type="checkbox" id="pb" ${o.problems ? "checked" : ""}><span>Include end-of-chapter problems and references<br><span class="soft small">Off: they are cut from the last page of a section too.</span></span></label></div>
    <div class="dock row"><b class="grow">${plural(n, "page")} chosen from ${plural(chosenRows().length, "section")}</b><button class="btn main" id="go" ${n && !busy(D.deck.id) ? "" : "disabled"}>Add these pages to the deck</button></div>`;
  const get = b => b.hasAttribute("data-own") ? B.own[+Object.values(b.dataset).find(v => v !== "")] : B.rows.find(r => r.id === +Object.values(b.dataset).find(v => v !== ""));
  const again = () => { view.keep = true; draw(); };
  on("#bx", "click", () => openDeck(D.deck.id, "files"));
  on("[data-on]", "change", (_, b) => { get(b).on = b.checked; again(); });
  for (const [sel, k] of [["[data-a]", "first"], ["[data-b]", "last"]]) on(sel, "change", (_, b) => { const i = readNo(b.value), r = get(b);
    if (Number.isNaN(i) || i < 0 || i >= B.pages) { again(); throw Error("That page number isn't in this book."); } r[k] = i; if (r.last < r.first) r[k === "first" ? "last" : "first"] = i; r.on = true; again(); });
  on("[data-see]", "click", (_, b) => { const r = get(b); let i = r.first;
    const d = dialog(`<div class="stack"><div class="row"><h2 class="grow" id="bt"></h2><button class="btn" id="bp">Previous</button><button class="btn" id="bn">Next</button><button class="btn" data-close>Close</button></div><div class="src" style="max-height:74vh"><div class="in"><img id="bi" alt=""></div></div></div>`, d => {
      const show = () => { $("#bt").textContent = `${r.num || ""} ${r.name || r.title || ""}`.trim() + `: page ${showNo(i)}`; $("#bi").src = `/book-page/${B.source.id}/${i}?k=${TOKEN}`; $("#bi").alt = `Page ${showNo(i)}`; };
      on("#bp", "click", () => { i = Math.max(0, i - 1); show(); }, d); on("#bn", "click", () => { i = Math.min(B.pages - 1, i + 1); show(); }, d); show(); });
    d.style.width = "min(900px,95vw)"; d.addEventListener("close", () => d.style.width = "", {once: true}); });
  on("#tk", "click", () => { later.forEach(r => r.on = true); again(); });
  on("#al", "change", e => { view.all = e.target.checked; again(); });
  on("#fd", "input", e => { view.find = e.target.value; const at = e.target.selectionStart; again(); $("#fd").focus(); $("#fd").setSelectionRange(at, at); });
  on("#pb", "change", e => { B.problems = e.target.checked; again(); });
  on("#cm", "click", async () => { setBook(await api(`sources/${B.source.id}/coverage`, "POST", {text: $("#cv").value})); D.deck.coverage = B.coverage; again(); toast(`${plural(B.matches.filter(m => m.sections.length).length, "coverage item")} matched.`); });
  on("#ow", "submit", e => { e.preventDefault(); const a = readNo($("#oa").value), z = readNo($("#ob").value || $("#oa").value);
    if (Number.isNaN(a) || Number.isNaN(z) || z < a || z >= B.pages || a < 0) throw Error("Type a first and last page that are in this book."); B.own.push({first: a, last: z, title: $("#ot").value.trim(), name: $("#ot").value.trim(), num: "", on: true}); again(); });
  on("#go", "click", async () => { const r = await api(`sources/${B.source.id}/picks`, "POST", {problems: B.problems, picks: chosenRows().map(r => ({id: r.id ?? null, first: r.first, last: r.last, title: r.title || r.name || ""}))});
    await refresh(); await openDeck(D.deck.id, "files"); toast(`Reading ${plural(r.pages, "page")} of the book.`); });
}
// ---------- make cards ----------
function makeDialog(scope) {
  const s = S.settings, last = s.make, types = last.types || ["mc", "tf", "id"];
  const routes = usable(true), cur = routes.includes(s.route) ? s.route : routes[0];
  const ready = D.sources.filter(x => D.pages.some(p => p.source === x.id)), bad = D.pages.filter(p => p.status === "unclear").length, part = D.pages.filter(p => p.status === "partly").length, aside = D.cards.filter(c => c.aside).length;
  const NOTE = {ollama: s.ollama_model ? `Uses ${s.ollama_model}. Your notes stay on this computer.` : "No local model is set up yet. Open Settings to download one.", gemini: "Sends the text of your notes to Google. On a free key, Google may use it to improve its products.", openai: "Sends the text of your notes to OpenAI. Each request is billed to your OpenAI account.", claude: "Sends the text of your notes to Anthropic. Each request is billed to your Claude Console account.", paste: "The app writes the prompts. You paste them into any AI, then paste its replies back."};
  dialog(`<div class="stack"><h2>Make cards</h2>
    <div class="field"><b>Question types</b>${Object.entries(TYPES).map(([k, v]) => `<label class="pick"><input type="checkbox" name="ty" value="${k}" ${types.includes(k) ? "checked" : ""}>${v}</label>`).join("")}</div>
    <label class="field"><b>How many</b><input type="number" id="ct" min="0" max="500" placeholder="Automatic, based on how much text there is"></label>
    <label class="field"><b>From</b><select id="sc"><option value="all">All files${D.sources.some(x => x.role === "book") ? " (slides first, fewer cards from books)" : ""}</option>${D.cards.length ? `<option value="new">Only pages that have no cards yet</option>` : ""}${aside ? `<option value="aside" ${scope === "aside" ? "selected" : ""}>Only pages of the ${plural(aside, "card")} set aside</option>` : ""}${ready.length > 1 ? ready.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join("") : ""}</select></label>
    <label class="field"><b>Written by</b><select id="rt">${routes.map(r => `<option value="${r}" ${r === cur ? "selected" : ""}>${ROUTES[r]}</option>`).join("")}</select><span class="soft small" id="rn"></span></label>
    <label class="pick" id="ckl"><input type="checkbox" id="ck" ${last.check === false ? "" : "checked"}><span>Check every answer a second time<br><span class="soft small">The AI answers each question again without seeing the first answer. Mismatches are flagged. Takes twice the requests.</span></span></label>
    <label class="pick note" id="eql" style="display:none"><input type="checkbox" id="eq" checked><span id="eqt"></span></label>
    ${bad ? `<div class="note red">${plural(bad, "flagged page")} will be left out until you check ${bad === 1 ? "it" : "them"} in the Flags tab.</div>` : ""}
    ${part ? `<p class="soft small">${plural(part, "page")} ${part === 1 ? "has a part" : "have parts"} that ${part === 1 ? "isn't" : "aren't"} certain. The rest of ${part === 1 ? "it" : "them"} is used.</p>` : ""}
    <p id="est" class="soft"></p><div class="row"><button class="btn main" id="mk">Make cards</button><button class="btn" data-close>Cancel</button></div></div>`, d => {
      const val = () => { const sc = $("#sc").value; return {types: $$("[name=ty]:checked", d).map(x => x.value), count: +$("#ct").value || 0, scope: ["new", "aside"].includes(sc) ? sc : "all", source: +sc || 0, route: $("#rt").value, check: $("#ck").checked, equations: $("#eq").checked}; };
      const est = go(async () => { const v = val(); $("#rn").textContent = NOTE[v.route]; $("#ckl").style.display = v.route === "paste" ? "none" : "";
        const r = v.types.length ? await api(`decks/${D.deck.id}/plan`, "POST", v) : {cards: 0}; const q = r.equations || 0, first = q && v.equations && v.route !== "paste"; $("#mk").disabled = !r.cards && !first;
        $("#eql").style.display = q ? "" : "none"; $("#eq").style.display = v.route === "paste" ? "none" : "";
        $("#eqt").innerHTML = v.route === "paste" ? `${plural(q, "page")} ${q === 1 ? "has" : "have"} equations the app can't read reliably. They are left out of the prompts. To include them, first use Read equations with AI in the Files tab.` :
          `Read the equations with AI first (${plural(q, "page")}, ${2 * q} more requests)<br><span class="soft small">The app can't read these equations reliably. Without this, cards leave them out or get flagged. Pages where two AI readings differ are flagged for you.${CLOUD[v.route] ? ` The page pictures are sent to ${CLOUD[v.route]}.` : ""}</span>`;
        $("#est").textContent = !v.types.length ? "Pick at least one question type." : r.cards ? `About ${plural(r.cards, "card")}, using ${plural(r.requests + (first ? 2 * q : 0), v.route === "paste" ? "prompt" : "request")}.${first ? " The number can change once the equations are read." : ""}` : "There are no readable pages to use."; });
      on("input,select", "input", est, d); est();
      on("#mk", "click", async () => { const v = val(); await api(`decks/${D.deck.id}/generate`, "POST", v); await api("settings", "PATCH", {make: {types: v.types, check: v.check}}); d.close(); await refresh(); await loadDeck(D.deck.id); draw(); }, d);
    });
}
function pasteBox(p) {
  const all = D.batches.filter(b => b.route === "paste").length;
  return `<div class="sheet stack" style="margin-top:16px"><div class="row"><h3 class="grow">Copy and paste, part ${all - p.length + 1} of ${all}</h3><button class="btn link" id="pd">Cancel the rest</button></div>
    <div class="row"><button class="btn" id="pc">Copy the prompt</button><span class="soft">Paste it into ChatGPT, Gemini, Claude or any other AI, in a new chat.</span></div>
    <label class="field">Paste the AI's whole reply here<textarea id="pr"></textarea></label><div><button class="btn main" id="pg">Add these cards</button></div></div>`;
}
function wirePaste(p) {
  if (!p.length) return;
  on("#pd", "click", async () => { await api(`decks/${D.deck.id}/batches`, "DELETE"); await loadDeck(D.deck.id); draw(); });
  on("#pc", "click", async () => { await copy((await api(`batches/${p[0].id}/prompt`)).prompt);
    toast("Prompt copied. Paste it into your AI."); });
  on("#pg", "click", async () => { const r = await api(`batches/${p[0].id}/reply`, "POST", {text: $("#pr").value}); await loadDeck(D.deck.id); await refresh(); view.tab = r.flagged ? "flags" : "cards"; draw();
    toast(`Added ${plural(r.made, "card")}${r.flagged ? `, ${r.flagged} flagged` : ""}${r.dropped ? `. ${r.dropped} unusable or repeated` : ""}.`); });
}

// ---------- study ----------
const shuffle = a => { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
function studyDialog() {
  const ready = D.cards.filter(inStudy), kinds = Object.keys(TYPES).filter(k => ready.some(c => c.type === k));
  const sets = {all: ["All cards", () => true], fresh: ["Cards I haven't seen", c => !c.seen], miss: ["Cards I missed last time", c => c.last === 0], ...(ready.some(c => c.late) ? {late: ["Cards that ran out of time before", c => c.late > 0]} : {})};
  const pc = D.pace, st = S.settings;
  dialog(`<div class="stack"><h2>Study</h2><div class="field"><b>Question types</b>${kinds.map(k => `<label class="pick"><input type="checkbox" name="ty" value="${k}" checked>${TYPES[k]}</label>`).join("")}</div>
    <label class="field"><b>Cards</b><select id="wh">${Object.entries(sets).map(([k, [t, f]]) => `<option value="${k}">${t} (${ready.filter(f).length})</option>`).join("")}</select></label>
    <label class="field"><b>How many this round</b><input type="number" id="ct" min="1" value="${Math.min(20, ready.length)}"></label>
    <div class="field"><b>Style</b><label class="pick"><input type="radio" name="st" value="quiz" checked><span>Quiz: answer, then see if you were right</span></label><label class="pick"><input type="radio" name="st" value="flip"><span>Flip cards: recall it, reveal it, mark yourself</span></label>
      <label class="pick"><input type="radio" name="st" value="timed"><span>Time pressure: a quiz where every card has its own countdown</span></label></div>
    <div class="note stack tight" id="tp" style="display:none"><label class="row">Pace <select id="pa" style="width:auto">${[["relaxed", "Relaxed, half as much time again"], ["normal", "Normal"], ["fast", "Fast, a quarter less time"]].map(([k, t]) => `<option value="${k}" ${st.pace === k ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label class="pick"><input type="checkbox" id="po" ${st.pace_own ? "checked" : ""}><span>Adjust to my own speed<br><span class="soft small">${pc.n >= pc.needed ? `Worked out from your last ${pc.n} timed answers: ${pc.own} × the usual time. Rushed wrong answers don't count.` : `Starts after ${pc.needed} timed answers. You have ${pc.n}. Rushed wrong answers don't count.`}</span></span></label>
      <p class="small" id="pt"></p>
      <details><summary class="small">How the time is worked out</summary><div class="small stack tight" style="margin-top:6px"><p>Reading: 200 words a minute, for the question and every choice, plus 1 to 10 seconds for each equation depending on its length.</p><p>Thinking: 5 seconds for a concept, 9 for a comparison, 30 for a calculation, up to 3 more for the question type, and up to 60% more for harder cards.</p><p>Answering: 2 seconds to pick, or longer if you have to type. For a correction, that time is added when the box opens.</p></div></details></div>
    <div class="row"><button class="btn main" id="go">Start</button><button class="btn" data-close>Cancel</button></div></div>`, d => { const say = () => { $("#tp").style.display = $("[name=st]:checked", d).value === "timed" ? "" : "none";
      const l = ready.map(c => allowed(c, $("#pa").value, $("#po").checked)).sort((a, b) => a - b); $("#pt").textContent = l.length ? `Your cards get ${l[0]} to ${l[l.length - 1]} seconds each, ${l[l.length >> 1]} for a typical one.` : ""; }; on("[name=st],#pa,#po", "change", say, d); say();
      on("#go", "click", async () => {
      const ty = $$("[name=ty]:checked", d).map(x => x.value), l = shuffle(ready.filter(c => ty.includes(c.type) && sets[$("#wh").value][1](c))).slice(0, Math.max(1, +$("#ct").value || 20));
      if (!l.length) throw Error("No cards match that. Change the types or the set.");
      const mode = $("[name=st]:checked", d).value;
      if (mode === "timed") S.settings = await api("settings", "PATCH", {pace: $("#pa").value, pace_own: $("#po").checked});
      d.close(); startStudy(l, mode);
    }, d); });
}
// ---------- time pressure ----------
// The parts of a card's time come from the app (pace.py). What is left here is your pace, your own speed and the clock.
const allowed = (c, pace = S.settings.pace, own = S.settings.pace_own, extra = 0) => Math.max(D.pace.shortest, Math.ceil((c.time.base + extra) * D.pace.paces[pace] * (own ? D.pace.own : 1)));
const clockSecs = k => (k.spent + (k.since ? performance.now() - k.since : 0)) / 1000;
function clockStop(k) { if (k?.since) { k.spent += performance.now() - k.since; k.since = 0; } }
async function clockStart(st) {                                                              // only once the card and its equations are really on the screen
  const i = st.i, k = st.clock;
  await Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, 3000))]);
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  if (study !== st || st.i !== i || st.now || st.paused || k.since || k.done) return;
  k.since = performance.now();
}
function clockShow(st) {
  const k = st.clock, left = Math.max(0, k.total - clockSecs(k)), t = $("#cs"), b = $("#cb");
  if (!t) return;
  t.textContent = left > 0 ? `${Math.ceil(left)} s` : "0 s"; b.style.width = 100 * left / k.total + "%"; $("#clock").classList.toggle("low", left <= Math.max(3, k.total / 4));
}
setInterval(go(async () => {
  const st = study;
  if (view.name !== "study" || !st?.clock || st.now || st.paused || !st.clock.since) return;
  clockShow(st);
  if (clockSecs(st.clock) >= st.clock.total && !st.clock.done) {
    const k = st.clock, c = st.list[st.i].c; k.done = true; clockStop(k); k.spent = k.total * 1000;
    st.now = {ok: false, late: true, secs: k.total, allowed: k.total}; st.pend = null; draw();
    await api(`cards/${c.id}/answered`, "POST", {ok: false, late: true, timed: true, secs: k.total, allowed: k.total, extra: k.extra > 0});
  }
}), 100);
function pause(on = true) { const st = study; if (!st?.clock || st.now || st.clock.done || !!st.paused === on) return; if (on) { clockStop(st.clock); st.draft = $("#ti")?.value || ""; } st.paused = on; draw(); if (!on) clockStart(st); }
document.addEventListener("visibilitychange", () => { if (document.hidden && view.name === "study") pause(); });
function startStudy(list, mode) { study = {list: list.map(c => ({c, order: shuffle([...c.choices])})), i: 0, mode, res: [], shown: false}; view = {name: "study", id: D.deck.id}; draw(); }
function drawStudy() {
  const st = study, m = $("#main");
  if (st.i >= st.list.length) return drawResult();
  const {c, order} = st.list[st.i], a = st.now, quiz = st.mode !== "flip", timed = st.mode === "timed", tf = c.type === "tf" || c.type === "mtf";
  const p = pageOf(c), opts = c.type === "mc" ? order : tf ? ["true", "false"] : [];
  if (timed && !st.clock) { st.clock = {total: allowed(c), spent: 0, since: 0, extra: 0}; clockStart(st); }
  let input = "";
  if (quiz && opts.length) input = `<div class="choices">${opts.map((o, i) => `<button class="opt ${a ? (o === c.answer ? "right" : o === a.given ? "wrong" : "") : o === st.pend ? "right" : ""}" data-o="${i}" ${a || st.pend ? "disabled" : ""}><kbd>${i + 1}</kbd><span class="q">${tf ? (o === "true" ? "True" : "False") : rich(o)}</span></button>`).join("")}</div>`;
  if (quiz && !a && (c.type === "id" || st.pend)) input += `<form class="row" id="tf" style="flex-wrap:nowrap"><input type="text" id="ti" autocomplete="off" aria-label="Your answer" placeholder="${st.pend ? "What should the wrong word be?" : "Type your answer"}"><button class="btn main">Check</button></form>`;
  if (!quiz && c.type === "mc") input = `<ul class="choices">${order.map(o => `<li class="q">${rich(o)}</li>`).join("")}</ul>`;
  if (!quiz && !a) input += `<div><button class="btn main" id="rv">Show answer</button></div>`;
  m.innerHTML = `<div class="wrap" style="max-width:760px"><div class="row" style="margin-bottom:12px"><div class="bar grow" role="progressbar" aria-label="Progress" aria-valuenow="${st.i}" aria-valuemax="${st.list.length}"><i style="width:${100 * st.i / st.list.length}%"></i></div>${timed && !a ? `<button class="btn" id="pz">${st.paused ? "Resume" : "Pause"}</button>` : ""}<button class="btn" id="end">End round</button></div></div>
    <div class="pad"><div class="strip small"><div>${esc(D.deck.name)}</div><div>${esc(c.topic || TYPES[c.type])}</div><div>${st.i + 1} of ${st.list.length}</div></div>
    ${timed && !a ? `<div class="clock" id="clock" role="timer" aria-label="Time left"><div class="bar"><i id="cb"></i></div><b id="cs"></b></div>` : ""}${st.paused ? `<div class="body"><div class="stack tight"><h2>Paused</h2><p class="soft">The clock has stopped and the card is hidden until you resume.</p></div><div><button class="btn main" id="rs">Resume</button></div></div></div>` : `
    <div class="body"><div class="stack tight"><div class="soft small">${TYPES[c.type]}</div><div class="q">${rich(c.question)}</div></div>${c.note && (a || !leaks(c)) ? noteBox(c) : ""}${input}
    ${a ? `<div class="answer">${a.ok === null ? "" : `<h3 class="${a.ok ? "ok" : "red"}">${a.ok ? "Correct" : a.late ? "Out of time" : "Not quite"}${a.allowed ? ` <span class="soft small" style="font-weight:400">${a.late ? `This card had ${a.allowed} seconds.` : `${a.secs.toFixed(1)} of ${a.allowed} seconds`}</span>` : ""}</h3>`}${a.typed ? `<div class="soft">You wrote: ${/[\\$_^]/.test(a.typed) ? rich(a.typed) : esc(a.typed)}</div>` : ""}
      ${c.type === "mc" && quiz && !a.late ? "" : `<div class="q"><b>${rich(shown(c))}</b></div>`}${c.explanation ? `<div class="q">${rich(c.explanation)}</div>` : ""}
      <div class="small soft">Source: ${esc(srcOf(c) || "not recorded")}</div>
      ${c.evidence ? `<details><summary class="small soft">Show the passage</summary><p class="small q" style="margin-top:6px">${rich(c.evidence)}</p>${p ? `<div style="margin-top:8px">${sourceView(p, c.evidence)}</div>` : ""}</details>` : ""}</div>
      <div class="row">${a.ok === null ? `<button class="btn main" id="g1">I knew it</button><button class="btn" id="g0">I missed it</button>` : `<button class="btn main" id="nxt">${st.i + 1 < st.list.length ? "Next card" : "See results"}</button>${a.typed && !a.ok ? `<button class="btn" id="cr">My answer was right</button>` : ""}`}
      <span class="grow"></span><button class="btn link" id="fg">Flag this card</button></div>` : ""}</div></div>`}`;
  if (timed && !a) { clockShow(st); on("#pz,#rs", "click", () => pause(!st.paused)); if (st.paused) $("#rs").focus(); else if (st.draft && $("#ti")) $("#ti").value = st.draft; }
  wireSource();
  const k = st.clock;
  const mark = async (ok, given, typed) => { st.now = {ok, given, typed, ...(timed ? {secs: clockSecs(k), allowed: k.total} : {})}; st.pend = null; await api(`cards/${c.id}/answered`, "POST", timed ? {ok, timed, secs: clockSecs(k), allowed: k.total, extra: k.extra > 0} : {ok}); draw(); };
  const stopped = () => { if (!timed) return true; if (k.done || st.paused) return false; k.done = true; clockStop(k); return true; };      // false if the time ran out first
  st.next = () => { st.res.push({c, ok: st.now.ok, ...st.now}); st.now = st.pend = st.clock = st.draft = null; st.i++; draw(); };
  on("[data-o]", "click", async (_, b) => { const o = opts[+b.dataset.o]; if (c.type === "mtf" && o === "false" && c.answer === "false") { st.pend = "false"; if (timed && !k.done) { k.extra = c.time.extra; k.total = allowed(c, undefined, undefined, k.extra); } draw(); return; } if (stopped()) await mark(o === c.answer, o); });
  on("#tf", "submit", async e => { e.preventDefault(); const v = $("#ti").value.trim(); if (!v || !stopped()) return; await mark((await api(`cards/${c.id}/mark`, "POST", {given: v})).ok, st.pend, v); });
  ($("#ti") || $("#nxt"))?.focus();
  on("#rv", "click", () => { st.now = {ok: null}; draw(); });
  for (const k of [0, 1]) on("#g" + k, "click", async () => { await api(`cards/${c.id}/answered`, "POST", {ok: !!k}); st.now = {ok: !!k}; st.next(); });
  on("#nxt", "click", () => st.next()); on("#end", "click", () => { if (st.now && st.now.ok !== null) st.res.push({c, ok: st.now.ok, ...st.now}); st.i = st.list.length; st.now = st.pend = st.clock = null; st.paused = false; draw(); });
  on("#cr", "click", async () => { await api(`cards/${c.id}/answered`, "POST", {ok: true, redo: true, timed}); st.now.ok = true; draw(); });
  on("#fg", "click", () => dialog(`<form class="stack"><h2>Flag this card</h2><label class="field">What looks wrong? (optional)<input type="text" id="wy" maxlength="300"></label><p class="soft small">It moves to the Flags tab and stays out of study until you resolve it.</p><div class="row"><button class="btn main">Flag card</button><button type="button" class="btn" data-close>Cancel</button></div></form>`, d => on("form", "submit", async e => {
    e.preventDefault(); await api("cards/" + c.id, "PATCH", {action: "flag", why: $("#wy").value}); d.close(); await refresh(); toast("Flagged. You'll find it in the Flags tab."); if (st.now.ok === null) { st.now = null; st.i++; draw(); } else st.next(); }, d)));
}
document.addEventListener("keydown", e => {
  if (view.name !== "study" || !study || $("#dlg").open || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
  if (/^[1-9]$/.test(e.key)) $(`[data-o="${e.key - 1}"]:not(:disabled)`)?.click();
  if (e.key.toLowerCase() === "p" && $("#pz")) pause(!study.paused);
  if (e.key === " " && $("#rv")) { e.preventDefault(); $("#rv").click(); }
});
async function drawResult() {
  const r = study.res, ok = r.filter(x => x.ok).length, miss = r.filter(x => !x.ok), mode = study.mode, timed = mode === "timed" && r.length, late = r.filter(x => x.late).length;
  if (timed && !study.fresh) { study.fresh = true; await loadDeck(D.deck.id); }                       // your own speed may have changed
  const by = {}; for (const x of timed ? r : []) (by[x.c.topic || "No topic"] ??= []).push(x);
  const mean = (l, f) => l.reduce((a, x) => a + f(x), 0) / l.length, slow = Object.entries(by).map(([t, l]) => ({t, n: l.length, late: l.filter(x => x.late).length, secs: mean(l, x => x.secs), share: mean(l, x => x.secs / x.allowed)})).sort((a, b) => b.share - a.share).slice(0, 3);
  $("#main").innerHTML = `<div class="wrap stack" style="max-width:760px"><h1>${r.length ? `${ok} of ${r.length} correct` : "Round ended"}</h1>
    ${timed ? `<div class="sheet stack"><table><tbody><tr><td class="soft">Wrong</td><td>${miss.length - late}</td></tr><tr><td class="soft">Ran out of time</td><td>${late}</td></tr><tr><td class="soft">Average time</td><td>${mean(r, x => x.secs).toFixed(1)} s of ${mean(r, x => x.allowed).toFixed(1)} s</td></tr>
      <tr><td class="soft">Your speed</td><td>${D.pace.n >= D.pace.needed ? `${D.pace.own} × the usual time${S.settings.pace_own ? "" : " (not used)"}` : `Known after ${D.pace.needed} timed answers. You have ${D.pace.n}.`}</td></tr></tbody></table></div>
      <h2>Slowest topics</h2><div class="sheet lines">${slow.map(x => `<div class="row"><b class="grow">${esc(x.t)}</b><span class="soft">${x.secs.toFixed(1)} s on average, ${Math.round(100 * x.share)}% of the time given, ${plural(x.n, "card")}${x.late ? `, <span class="red">${x.late} out of time</span>` : ""}</span></div>`).join("")}</div>` : ""}
    ${miss.length ? `<h2>Cards to go over</h2><div class="sheet lines">${miss.map(x => `<div class="stack tight"><div class="q">${rich(x.c.question)}</div><div class="ok q">${rich(shown(x.c))}</div>${timed ? `<div class="small ${x.late ? "red" : "soft"}">${x.late ? "Ran out of time" : "Wrong"}</div>` : ""}</div>`).join("")}</div>` : r.length ? `<p>You got every card in this round.</p>` : ""}
    <div class="row">${miss.length ? `<button class="btn main" id="ag">Drill the ones I missed</button>` : ""}<button class="btn" id="bk">Back to deck</button></div></div>`;
  on("#bk", "click", () => openDeck(D.deck.id, "cards"));
  on("#ag", "click", async () => { await loadDeck(D.deck.id); const ids = miss.map(x => x.c.id), l = D.cards.filter(c => ids.includes(c.id) && inStudy(c)); if (!l.length) throw Error("Those cards are flagged now. Resolve them first."); startStudy(shuffle(l), mode); });
}

// ---------- settings ----------
function drawSettings() {
  const s = S.settings, h = setup.hardware, a = setup.advice, o = setup.ollama, g = h.nvidia[0];
  const save = async x => { S.settings = await api("settings", "PATCH", x); setup = await api("setup"); await refresh(); view.keep = true; draw(); };
  const mostly = m => m.speed ? `Mostly fits on your GPU (${m.speed.gpu_pct}%)` : "";
  const place = m => m.state === "mostly" ? mostly(m) : m.state === "gpu" ? `Fits on your GPU (${m.speed.gpu_pct}%)` : m.state === "likely" && m.fits ? "Should fit on your GPU" : m.fits ? "Fits, but runs on the processor and is slow" : esc(m.why_not);
  const oc = setup.ocr, ot = oc.test || {}, testing = busy(null, "ocr");
  const sp = x => x ? `${x.sec_per_card ? `About ${x.sec_per_card} s per card` : "Not measured"}${x.other_gb ? `. Another program was using ${x.other_gb} GB of the card through Ollama` : ""}` : "";
  $("#main").innerHTML = `<div class="wrap stack" style="gap:26px;max-width:860px"><h1>Settings</h1>
  <section class="stack"><div class="row"><h2 class="grow">This computer</h2><button class="btn" id="rs">Scan again</button></div>
    <div class="sheet"><table><tbody><tr><td class="soft">Graphics</td><td>${h.nvidia.map(x => `${esc(x.name)}, ${x.vram_gb} GB memory (${x.free_gb} GB free), driver ${esc(x.driver)}`).concat(h.other_gpus.map(x => esc(x) + ", shares normal memory")).join("<br>") || "No graphics card found"}</td></tr>
      <tr><td class="soft">Processor</td><td>${esc(h.cpu)}, ${plural(h.cores, "core")}</td></tr><tr><td class="soft">Memory</td><td>${h.ram_gb} GB (${h.ram_free_gb} GB free)</td></tr>
      <tr><td class="soft">Storage</td><td>${h.disk_free_gb} GB free where models are kept</td></tr></tbody></table></div>
    ${h.warning ? `<div class="note red">${esc(h.warning)}</div>` : ""}<div class="note"><b>${ROUTES[a.route]} is recommended.</b> ${esc(a.text)}</div></section>
  <section class="stack"><h2>Which AI writes your cards</h2>${Object.entries({ollama: "Free and private. Runs on this computer and works offline once a model is downloaded.", gemini: "Uses your own Google key, with a free daily limit. Good for computers without a strong GPU.", openai: "Uses your own OpenAI key. OpenAI bills you for each request.", claude: "Uses your own Claude Console key. Anthropic bills you for each request.", paste: "Works with any AI you already use, including free ones."}).filter(([k]) => !CLOUD[k] || k === "gemini" || S.ready.includes(k) || s.route === k).map(([k, t]) =>
      `<label class="pick"><input type="radio" name="rt" value="${k}" ${s.route === k ? "checked" : ""}><span><b>${ROUTES[k]}</b>${a.route === k ? ` <span class="ok small">Recommended</span>` : ""}<br><span class="soft">${t}${CLOUD[k] && !S.ready.includes(k) ? " Add your key under AI keys first." : ""}</span></span></label>`).join("")}<p class="soft small">To use OpenAI or Claude, add your key under AI keys below.</p></section>
  <section class="stack" id="local"><h2>Local AI</h2>
    ${o.version ? `<div class="row"><p class="soft">Ollama ${esc(o.version)} is running.</p>${setup.windows ? `<button class="btn link" id="oi">Update Ollama</button>` : ""}</div>` : o.found ? `<div class="row"><p>Ollama is installed but not running.</p><button class="btn" id="os">Start it</button></div>` :
      `<div class="sheet stack"><p>Local AI needs Ollama, a free program that runs the models.</p><div class="row">${setup.windows ? `<button class="btn main" id="oi">Install Ollama</button>` : ""}<button class="btn" data-open="ollama">Open its download page</button><button class="btn" id="oc">I've installed it</button></div></div>`}
    ${modelNews(s)}
    <div class="sheet scroll"><table><thead><tr><th>Model</th><th>Download</th><th>On this computer</th><th></th></tr></thead><tbody>${a.models.map(m => `<tr><td><b>${esc(m.name)}</b>${m.labels.map(l => `<br><span class="small ${/^(Rec|Best)/.test(l) ? "ok" : "soft"}">${esc(l)}</span>`).join("")}</td><td style="white-space:nowrap">${m.size_gb} GB</td>
      <td>${place(m)}${m.speed ? `<br><span class="soft small">${m.old_test ? "Measured with the old settings. Press Test speed to measure again." : sp(m.speed)}</span>` : ""}${tested(m.tag)}</td>
      <td><div class="row">${m.installed ? (s.ollama_model === m.tag ? `<span class="ok">In use</span>` : `<button class="btn" data-use="${esc(m.tag)}">Use</button>`) + `<button class="btn link" data-sp="${esc(m.tag)}">Test speed</button><button class="btn link" data-cmp="${esc(m.tag)}">Test quality</button><button class="btn link" data-del="${esc(m.tag)}">Delete</button>` : `<button class="btn ${a.best === m.tag && a.route === "ollama" && o.version ? "main" : ""}" data-pull="${esc(m.tag)}" ${o.found ? "" : "disabled"}>Download</button>`}</div></td></tr>`).join("")}
      ${setup.installed.filter(x => !a.models.some(m => m.tag === x.tag)).map(x => `<tr><td><b>${esc(x.tag)}</b><br><span class="small soft">Already on your computer</span></td><td>${x.size_gb} GB</td><td><span class="soft">Not on this app's list</span>${s.speed[x.tag] ? `<br><span class="soft small">${s.speed[x.tag].gpu_pct ?? 0}% on your GPU. ${sp(s.speed[x.tag])}</span>` : ""}${tested(x.tag)}</td><td><div class="row">${s.ollama_model === x.tag ? `<span class="ok">In use</span>` : `<button class="btn" data-use="${esc(x.tag)}">Use</button>`}<button class="btn link" data-cmp="${esc(x.tag)}">Test quality</button><button class="btn link" data-del="${esc(x.tag)}">Delete</button></div></td></tr>`).join("")}</tbody></table></div>
    <p class="soft small">Model list last updated ${esc(a.updated)}. ${esc(a.note)} Models are kept in ${esc(h.models_folder)}.</p>
    <details><summary>Try another model</summary><div class="stack" style="margin-top:10px"><p class="small">Any Ollama model that can see pictures works here. The app downloads it, tests it on sample pages next to the one you use now, and shows you both results. Nothing is switched until you press Use.</p>
      <form id="lk" class="row" style="flex-wrap:nowrap"><input type="text" id="lt" list="ot" autocomplete="off" aria-label="Model name on Ollama" placeholder="Name on Ollama, such as ${esc((a.others[0] || {}).tag || "qwen3.5:9b")}"><datalist id="ot">${a.others.map(m => `<option value="${esc(m.tag)}">${esc(m.name)}</option>`).join("")}</datalist><button class="btn">Look it up</button></form>
      <div class="row"><button class="btn link" data-open="library">See models on ollama.com</button></div></div></details>
    <p class="soft small">Test quality uses sample pages that come with the app: 12 equations to read, 14 questions to answer and 9 cards to write. It takes a few minutes for each model and shows roughly how good it is, not how good it is on your lectures.</p>
    <div class="row" style="align-items:flex-start;gap:24px"><label class="field">Run local AI on<select id="dv"><option value="auto">Automatic (GPU when it fits)</option><option value="cpu" ${s.device === "cpu" ? "selected" : ""}>Processor only</option></select></label>
      <label class="field" style="max-width:420px">Biggest model to recommend, by graphics card size (GB)<input type="number" id="vl" min="0" max="${g ? g.vram_gb : 99}" step="0.5" value="${s.vram_limit || ""}" placeholder="No limit"><span class="soft small">Leave blank for no limit. This only changes which model is labelled Recommended. It doesn't limit how much memory a model uses, or which ones you can download.</span></label></div></section>
  <section class="stack"><h2>Reading scans and pictures</h2><label class="field" style="max-width:420px">Read them with<select id="oc2" ${testing ? "disabled" : ""}><option value="cpu">Processor</option><option value="gpu" ${oc.device === "gpu" || testing ? "selected" : ""} ${oc.ready ? "" : "disabled"}>Graphics card</option></select></label>
    <p class="soft small">${testing ? "Testing the graphics card now." : !oc.ready ? "The graphics card option isn't available on this computer." : `Choosing the graphics card runs a short test first. If it fails, or isn't faster, the app stays on the processor. The local AI is cleared off the card before scans are read, so the two never share its memory.`}${ot.cpu && !testing ? `<br>Last test: processor ${ot.cpu} s for one page${ot.gpu ? `, graphics card ${ot.gpu} s` : ""}. ${esc(ot.why || "")}` : ""}${oc.problem && !testing ? `<br><span class="red">The graphics card stopped working while reading, so the processor took over.</span>` : ""}</p></section>
  <section class="stack" id="keys"><h2>AI keys</h2><p>Only needed for cloud AI. Each key is kept in Windows Credential Manager on this computer, never in your decks or reports. Nothing is sent until you tick the box for that AI, and never for a deck you marked to stay on this computer.</p>
    <div class="sheet lines">${setup.cloud.map(c => `<div class="stack tight" style="padding:14px 2px"><div class="row"><b class="grow">${c.name}${c.name === c.company ? "" : ` <span class="soft">from ${c.company}</span>`}</b>${c.problem ? `<span class="red">Not working</span>` : c.key ? `<span class="ok">Key saved</span>` : `<span class="soft">No key</span>`}</div>
      ${c.problem ? `<div class="note red">${esc(c.problem)}</div>` : ""}
      ${c.key ? `<p class="small soft">${esc(c.privacy)}</p><label class="pick"><input type="checkbox" data-allow="${c.id}" ${c.allowed ? "checked" : ""}><span>Allow this app to send my notes to ${c.company}</span></label>
        <label class="field" style="max-width:360px">Model<select data-model="${c.id}"><option value="auto">Automatic${c.id === "gemini" ? " (newest Flash-Lite)" : " (a small, cheaper one)"}</option>${c.model !== "auto" ? `<option selected>${esc(c.model)}</option>` : ""}</select></label>
        <div class="row"><button class="btn link" data-tk="${c.id}">Test key</button><button class="btn link" data-rk="${c.id}">Replace key</button><button class="btn link" data-dk="${c.id}">Remove key</button><button class="btn link" data-open="${c.id}-limits">See my usage</button></div>` :
        `<div class="row"><button class="btn" data-rk="${c.id}">Add key</button><button class="btn link" data-open="${c.id}-key">${c.paid ? `Create a key at ${c.company}` : "Get a free key from Google"}</button>${c.paid ? `<span class="soft small">Paid. A ${c.id === "openai" ? "ChatGPT" : "Claude"} subscription doesn't include it.</span>` : ""}</div>`}</div>`).join("")}</div></section>
  <section class="stack"><h2>App</h2><label class="field" style="max-width:280px">Colors<select id="th">${[["auto", "Same as Windows"], ["light", "Light"], ["dark", "Dark"]].map(([k, t]) => `<option value="${k}" ${s.theme === k ? "selected" : ""}>${t}</option>`).join("")}</select></label>
    <label class="pick"><input type="checkbox" id="ss" ${s.skip_steps ? "checked" : ""}><span>Skip build-up slides in new files<br><span class="soft small">Leaves out slides that only show part of a later slide. You can change it for each file in its Files tab.</span></span></label>
    <label class="pick"><input type="checkbox" id="uo" ${s.use_office ? "checked" : ""}><span>Use Microsoft Office or LibreOffice to read Word and PowerPoint files<br><span class="soft small">Shows the real slide when you check a flag. Turn this off if files get stuck while reading.</span></span></label>
    <div class="row"><span class="soft small grow" style="overflow-wrap:anywhere">Decks and files are kept in ${esc(setup.data_folder)}</span><button class="btn" data-open="data">Open folder</button></div>
    <div class="row" style="align-items:flex-start"><div class="grow">Report for troubleshooting<br><span class="soft small">Saves a zip in your Downloads folder with your decks and the text of your notes, error logs, and details of this computer. It never includes your AI keys, original files or page pictures. Nothing is sent anywhere.</span></div><button class="btn" id="rp">Export report for troubleshooting</button></div>
    </section>${updateSection(s)}</div>`;
  on("#rs", "click", async () => { setup = await api("setup?rescan=1"); view.keep = true; draw(); toast("Scan finished."); });
  on("[name=rt]", "change", (_, x) => save({route: x.value, setup_done: true}));
  on("#dv", "change", e => save({device: e.target.value})); on("#vl", "change", e => save({vram_limit: +e.target.value || 0}));
  on("#th", "change", e => save({theme: e.target.value})); on("#uo", "change", e => save({use_office: e.target.checked})); on("#ss", "change", e => save({skip_steps: e.target.checked}));
  on("#oc2", "change", async e => { await api("ocr", "POST", {device: e.target.value}); await refresh(); setup = await api("setup"); view.keep = true; draw(); });
  on("#rp", "click", async (_, b) => { b.disabled = true; b.textContent = "Exporting"; try { const r = await api("report", "POST"); toast(`Saved ${r.name} in ${r.folder}`); await api("open/report", "POST"); } finally { b.disabled = false; b.textContent = "Export report for troubleshooting"; } });
  on("[data-open]", "click", (_, b) => api("open/" + b.dataset.open, "POST"));
  on("#os", "click", async () => { await api("ollama/start", "POST"); setup = await api("setup"); view.keep = true; draw(); });
  on("#oc", "click", async () => { try { await api("ollama/start", "POST"); } catch { throw Error("Ollama still isn't found. Finish its installer, then try again."); } setup = await api("setup"); view.keep = true; draw(); });
  on("#oi", "click", async () => { await api("ollama/install", "POST"); toast("Follow the steps in the window that opened, then press “I've installed it”."); });
  on("[data-use]", "click", (_, b) => save({ollama_model: b.dataset.use}));
  on("[data-pull]", "click", (_, b) => { const m = a.models.find(x => x.tag === b.dataset.pull), f = async () => { await api("ollama/pull", "POST", {tag: m.tag}); await refresh(); };
    ask(`Download ${m.name}?`, `This downloads ${m.size_gb} GB from Ollama. You can stop and continue later.` + (m.fits ? "" : ` It may not run well here: ${m.why_not.toLowerCase()}.`), "Download", f); });
  on("[data-sp]", "click", async (_, b) => { await api("ollama/speed", "POST", {tag: b.dataset.sp}); await refresh(); });
  on("[data-del]", "click", (_, b) => ask("Delete this model?", `${b.dataset.del} will be removed from Ollama on this computer. You can download it again later.`, "Delete model", async () => { await api("ollama/delete", "POST", {tag: b.dataset.del}); await refresh(); setup = await api("setup"); draw(); }));
  on("[data-allow]", "change", (e, b) => save({[b.dataset.allow + "_consent"]: b.checked}));
  on("[data-rk]", "click", (_, b) => keyDialog(setup.cloud.find(c => c.id === b.dataset.rk)));
  on("[data-tk]", "click", async (_, b) => { b.disabled = true; b.textContent = "Testing"; try { await api(`key/${b.dataset.tk}/test`, "POST"); toast(`Your ${ROUTES[b.dataset.tk]} key works.`); } finally { setup = await api("setup"); await refresh(); view.keep = true; draw(); } });
  on("[data-dk]", "click", (_, b) => ask(`Remove your ${ROUTES[b.dataset.dk]} key?`, `It is deleted from this computer. To stop it from working anywhere, delete it on ${CLOUD[b.dataset.dk]}'s website too.`, "Remove key", async () => { await api("key/" + b.dataset.dk, "POST", {key: ""}); await redo(); }));
  $$("[data-model]").forEach(m => { const c = setup.cloud.find(x => x.id === m.dataset.model); m.onfocus = go(async () => { m.onfocus = null; const l = await api("cloud-models/" + c.id); m.innerHTML = `<option value="auto">Automatic (${esc(l.auto)})</option>` + l.models.map(x => `<option ${c.model === x ? "selected" : ""}>${esc(x)}</option>`).join(""); }); m.onchange = go(() => save({[c.id + "_model"]: m.value})); });
  on("[data-cmp]", "click", (_, b) => { const other = s.ollama_model && b.dataset.cmp !== s.ollama_model && !setup.trials[s.ollama_model];
    ask("Test quality?", `Runs ${b.dataset.cmp} on sample pages that come with the app.${other ? ` ${s.ollama_model} is tested too, so you can compare them.` : ""} It takes a few minutes for each model and uses the graphics card.`, "Test", async () => { await api("ollama/compare", "POST", {tag: b.dataset.cmp}); await refresh(); }); });
  on("#lk", "submit", async e => { e.preventDefault(); const t = $("#lt").value.trim(); if (!t) return; const m = await api("ollama/look", "POST", {tag: t});
    ask(`Download ${m.tag}?`, `This downloads ${m.size_gb} GB from Ollama. ` + (m.fits ? "It should fit on your graphics card." : `It needs a graphics card with about ${m.vram_gb} GB, so it will be slow here.`) + (s.ollama_model ? " After that it is tested next to the one you use now, which takes a few minutes." : ""), "Download", async () => { await api("ollama/pull", "POST", {tag: m.tag}); await refresh(); }); });
  on("[data-renew]", "click", (_, b) => ask("Update this model?", `Downloads up to ${b.dataset.gb} GB. The app tests the old and the new version on sample pages. If the new one does worse, the old one comes back by itself.`, "Update", async () => { await api("ollama/renew", "POST", {tag: b.dataset.renew}); await refresh(); }));
  on("[data-later]", "click", async (_, b) => { await api("updates/later", "POST", {what: b.dataset.later}); await redo(); });
  on("#uc", "click", async () => { await api("updates/check", "POST"); await refresh(); toast("Checking for updates."); });
  on("#ua", "change", e => save({auto_check: e.target.checked}));
  on("#ui", "click", () => ask(`Update to ${s.updates.app.version}?`, "The app downloads the new version, checks that the file is the published one, saves a copy of your data, closes, and opens again by itself. Your decks, scores, keys and settings stay.", "Update", async () => { const x = await api("updates/install", "POST"); if (x.opened) toast("The download page is open in your browser."); await refresh(); }));
}
const redo = async () => { setup = await api("setup"); await refresh(); view.keep = true; draw(); };
function keyDialog(c, after) {
  dialog(`<form class="stack"><h2>${c.key ? "Replace" : "Add"} your ${c.name} key</h2><p>${esc(c.privacy)}</p>
    ${c.key ? "" : `<div class="row"><button type="button" class="btn" id="gk">${c.paid ? `Create a key at ${c.company}` : "Get a free key from Google"}</button></div>`}
    <label class="field">Key<input type="password" id="kv" autocomplete="off" required placeholder="Paste your key here"></label>
    <label class="pick"><input type="checkbox" id="ka" ${c.allowed ? "checked" : ""}><span>Allow this app to send my notes to ${c.company}</span></label>
    <p class="soft small">The app tries the key first${c.key ? ". If it doesn't work, your old key stays" : ""}. That check is free.</p>
    <div class="row"><button class="btn main" id="ks">Save key</button><button type="button" class="btn" data-close>Cancel</button></div></form>`, d => {
      on("#gk", "click", () => api(`open/${c.id}-key`, "POST"), d);
      on("form", "submit", async e => { e.preventDefault(); const b = $("#ks"); b.disabled = true; b.textContent = "Trying the key";
        try { const r = await api("key/" + c.id, "POST", {key: $("#kv").value}); await api("settings", "PATCH", {[c.id + "_consent"]: $("#ka").checked}); d.close(); await redo(); after?.(); toast(r.saved ? `Key saved. It uses ${r.auto}.` : "The key works, but could only be kept until you close the app."); }
        finally { if ($("#ks")) { b.disabled = false; b.textContent = "Save key"; } } }, d);
    });
}
// How a model did on the sample pages, and against the one in use.
function tested(tag) {
  const t = setup.trials[tag], v = setup.verdicts[tag];
  if (!t) return "";
  return `<br><span class="small">Sample test: read ${t.read.join(" of ")} equations, answered ${t.answer.join(" of ")}, ${t.write.join(" of ")} cards passed, ${t.secs} s</span>${v ? `<br><span class="small ${v === "worse" ? "red" : "ok"}">${{better: "Did better than the one you use", same: "About as good as the one you use", worse: "Did worse than the one you use"}[v]}</span>` : ""}`;
}
function modelNews(s) {
  const u = s.updates, now = (u.models || {})[s.ollama_model], g = u.suggest;
  return (now && isNew(now.digest) ? `<div class="note row"><div class="grow"><b>There is a newer version of ${esc(s.ollama_model)}.</b><br>The app can try it on sample pages first and keep whichever does better.</div><button class="btn main" data-renew="${esc(s.ollama_model)}" data-gb="${now.size_gb}">Update</button><button class="btn link" data-later="${esc(now.digest)}">Not now</button></div>` : "") +
    (g && isNew("model " + g.tag) && !setup.installed.some(m => m.tag === g.tag) ? `<div class="note row"><div class="grow"><b>${esc(g.name)} fits your graphics card.</b><br>It is a bigger model than the one you use. The app downloads it (${g.size_gb} GB), tests both and lets you choose.</div><button class="btn main" data-pull="${esc(g.tag)}">Download</button><button class="btn link" data-later="model ${esc(g.tag)}">Not now</button></div>` : "");
}
function updateSection(s) {
  const u = s.updates, a = u.app, when = u.at ? new Date(u.at * 1000).toLocaleString([], {dateStyle: "medium", timeStyle: "short"}) : "";
  return `<section class="stack" id="updates"><h2>Updates</h2>
    ${a ? `<div class="note stack tight"><div class="row"><b class="grow">Version ${esc(a.version)} is ready.</b><button class="btn main" id="ui">${setup.installed_app ? "Update" : "Open download page"}</button>${isNew("app " + a.version) ? `<button class="btn link" data-later="app ${esc(a.version)}">Not now</button>` : ""}</div>${a.notes ? `<div class="small" style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(a.notes.replace(/^#+ */gm, "").replace(/\*\*/g, ""))}</div>` : ""}</div>` : ""}
    <div class="row"><span class="grow">Reviewer Maker ${esc(setup.version)}${when ? `<br><span class="soft small">Last checked ${esc(when)}.${u.problem ? ` <span class="red">${esc(u.problem)}</span>` : a ? "" : " This is the newest version."}</span>` : ""}</span><button class="btn" id="uc" ${busy(null, "check") ? "disabled" : ""}>Check now</button></div>
    <label class="pick"><input type="checkbox" id="ua" ${s.auto_check ? "checked" : ""}><span>Check once a day<br><span class="soft small">Looks for a new version of the app, of your AI model and of the model list, and tries the AI keys you allowed. It fetches public files from GitHub and Ollama and sends nothing about you or your decks. Nothing is installed until you press the button.</span></span></label></section>`;
}

// ---------- first start ----------
async function openStart() { view = {name: "start"}; drawSide(); $("#main").innerHTML = `<div class="wrap soft">Checking this computer</div>`; setup = await api("setup"); draw(); }
let waiting = null;
function drawStart() {
  const s = S.settings, a = setup.advice, o = setup.ollama, best = a.models.find(m => m.tag === a.best), g = setup.hardware.nvidia[0], gem = setup.cloud.find(c => c.id === "gemini");
  const mode = view.mode || (view.mode = a.route), pulling = busy(null, "pull"), have = s.ollama_model && setup.installed.some(m => m.tag === s.ollama_model);
  const step = (n, t, done, body) => `<div class="stack tight" style="padding:16px 2px"><h3>${done ? `<span class="ok">Done</span> ` : `${n}. `}${t}</h3>${done ? "" : body}</div>`;
  const ok = mode === "ollama" ? have && !pulling : mode === "gemini" ? S.ready.includes("gemini") : true;
  $("#main").innerHTML = `<div class="wrap stack" style="max-width:680px;padding-top:5vh;gap:22px"><h1>Set up Reviewer Maker</h1>
    <p>The app needs an AI to write cards from your notes. ${g ? `This computer has an ${esc(g.name)} with ${g.vram_gb} GB of memory.` : "No NVIDIA graphics card was found on this computer."} ${esc(a.text)}</p>
    <div class="field">${[["ollama", "AI on this computer", "Free and private, and it works offline."], ["gemini", "Gemini, with a free Google key", "Your notes are sent to Google."], ["paste", "Copy and paste with an AI you already use", "Nothing to set up."]].map(([k, t, x]) => `<label class="pick"><input type="radio" name="md" value="${k}" ${mode === k ? "checked" : ""}><span><b>${t}</b>${a.route === k ? ` <span class="ok small">Recommended</span>` : ""}<br><span class="soft">${x}</span></span></label>`).join("")}</div>
    ${mode === "paste" ? "" : `<div class="sheet lines" style="padding-top:4px;padding-bottom:4px">${mode === "ollama" ?
      step(1, "Install Ollama, the free program that runs the AI", o.found, `<p class="soft">${waiting ? "Follow the steps in the window that opened. This page goes on by itself when it is finished." : "Windows downloads it from its maker. It is a large download, so it can take a while."}</p><div class="row">${setup.windows ? `<button class="btn ${waiting ? "" : "main"}" id="si">${waiting ? "Open the installer again" : "Install Ollama"}</button>` : ""}<button class="btn link" data-open="ollama">Use its download page instead</button></div>`) +
      step(2, `Download the model${best ? `, ${esc(best.name)}` : ""}`, have && !pulling, !best ? `<p class="red">No model fits this computer. Choose another way above.</p>` : pulling ? `<p class="soft">Downloading. You can already create a deck and add files.</p>` : `<p class="soft">${best.size_gb} GB, once. It is chosen for your computer, and you can change it in Settings.</p><div><button class="btn ${o.found ? "main" : ""}" id="sm" ${o.found ? "" : "disabled"}>Download ${best.size_gb} GB</button></div>`) :
      step(1, "Add a Google key", S.ready.includes("gemini"), `<p class="soft">You need a Google account. The key is free and has a daily limit.</p><div><button class="btn main" id="sg">Add key</button></div>`)}</div>`}
    <div class="row"><button class="btn ${ok || pulling ? "main" : ""}" id="sd">${ok || pulling ? "Create your first deck" : "Do this later"}</button><button class="btn link" id="so">Open all settings</button></div>
    <p class="soft small">Once a day the app looks for a new version of itself and of the AI model. It sends nothing about you, installs nothing by itself, and can be turned off in Settings.</p></div>`;
  on("[name=md]", "change", (_, b) => { view.mode = b.value; view.keep = true; draw(); });
  on("[data-open]", "click", (_, b) => { api("open/" + b.dataset.open, "POST"); watchOllama(); });
  on("#si", "click", async () => { await api("ollama/install", "POST"); watchOllama(); draw(); });
  on("#sm", "click", async () => { await api("ollama/pull", "POST", {tag: best.tag}); await api("settings", "PATCH", {route: "ollama"}); await refresh(); view.keep = true; draw(); });
  on("#sg", "click", () => keyDialog({...gem, allowed: true}, () => api("settings", "PATCH", {route: "gemini"})));
  const leave = async () => { clearInterval(waiting); waiting = null; await api("settings", "PATCH", {setup_done: true, route: mode}); await refresh(); };
  on("#sd", "click", async () => { await leave(); if (ok || pulling) { view = {name: "home"}; draw(); newDeck(); } else { view = {name: "home"}; draw(); } });
  on("#so", "click", async () => { await leave(); await openSettings(); });
}
// Looks every few seconds whether Ollama has been installed, so nobody has to press "I've installed it".
function watchOllama() {
  if (waiting) return;
  waiting = setInterval(async () => { if (view.name !== "start") { clearInterval(waiting); waiting = null; return; }
    try { const x = await api("setup"); if (x.ollama.found) { clearInterval(waiting); waiting = null; await api("ollama/start", "POST").catch(() => {}); setup = await api("setup"); view.keep = true; draw(); } } catch {} }, 5000);
}

// ---------- your server: publishing, players and the copies of everyone's progress ----------
let N = null, P = null;                           // what the Online page and the preview show
const date = t => t ? new Date(t * 1000).toLocaleDateString([], {dateStyle: "medium"}) : "";
const moment = t => t ? new Date(t * 1000).toLocaleString([], {dateStyle: "medium", timeStyle: "short"}) : "";
const pubLine = p => p.at ? `. ${p.kind === "study" ? "Shared for Study" : "Published"} ${esc(date(p.at))}${p.changed ? `, <b class="red">changed since</b>` : ""}` : "";
async function openOnline() { if (!leaving()) return; study = null; view = {name: "online"}; drawSide(); $("#main").innerHTML = `<div class="wrap soft">Asking your server</div>`; N = await api("online"); await refresh(); if (view.name === "online") draw(); }
async function redoOnline() { N = await api("online"); await refresh(); if (view.name === "online") { view.keep = true; draw(); } }
function drawOnline() {
  const n = N, b = n.backup, on_ = n.url && !n.problem, step = (i, t, body) => `<div class="stack tight" style="padding:16px 2px"><h3>${i}. ${t}</h3>${body}</div>`;
  const link = `<div class="sheet lines" style="padding-top:4px;padding-bottom:4px">
      ${step(1, "Give your server the secret", `<p class="soft">The app and your server recognise each other by one shared secret. It is kept in Windows Credential Manager. Press Copy secret, then paste it in Cloudflare as a secret named SERVER_SECRET. Don't send it to anyone.</p><div class="row"><button class="btn ${n.url ? "" : "main"}" id="cs">Copy secret</button><button class="btn link" data-open="cloudflare">Open Cloudflare</button>${n.secret ? "" : `<button class="btn link" id="us">Use a secret I saved</button>`}</div>`)}
      ${step(2, "Connect", `<form id="cf" class="row" style="flex-wrap:nowrap"><input type="text" id="cu" autocomplete="off" spellcheck="false" aria-label="Your server's address" value="${esc(n.url)}" placeholder="https://reviewer-maker.your-name.workers.dev"><button class="btn">Connect</button></form>`)}</div>`;
  $("#main").innerHTML = `<div class="wrap stack" style="gap:26px;max-width:900px"><div class="row"><h1 class="grow">Online</h1>${n.url ? `<button class="btn" id="again">Refresh</button>` : ""}</div>
  ${n.url ? "" : `<p>Connect your own server to publish decks for the mobile app. Nothing is sent until you press Publish on a deck.</p>${link}`}
  ${n.problem ? `<div class="note red">${esc(n.problem)}</div>` : ""}
  ${n.usage ? meter(n.usage) : ""}
  ${on_ && n.submitted.length ? `<section class="stack"><h2>Decks players sent you</h2><p class="soft">Check deck brings a copy to this computer with every card flagged. It is ranked only after you resolve the cards and publish the deck yourself.</p><div class="sheet scroll"><table><thead><tr><th>Deck</th><th>From</th><th>Subject</th><th>Cards</th><th>Sent</th><th></th></tr></thead><tbody>${n.submitted.map(d =>
      `<tr><td><b>${esc(d.name)}</b></td><td>${esc(d.from_name)}</td><td>${esc(d.subject)}</td><td>${d.cards}</td><td>${esc(date(d.at))}</td><td><div class="row"><button class="btn" data-tk="${d.id}">Check deck</button><button class="btn link red" data-dc="${d.id}">Don't take it</button></div></td></tr>`).join("")}</tbody></table></div></section>` : ""}
  ${on_ && n.checks.length ? `<section class="stack"><h2>Answers players want checked</h2><p class="soft">These typed answers were marked wrong. If one is right, press Accept: everyone who typed it gets the points they missed, and the card accepts it from now on.</p><div class="sheet lines">${n.checks.map((c, i) =>
      `<div class="stack tight"><div class="q">${c.question ? rich(c.question) : `<span class="soft">This card is no longer on the server.</span>`}</div><div>Right answer: <b class="ok">${c.answer ? rich(c.answer) : "unknown"}</b>${c.accept.length ? `, also ${c.accept.map(rich).join(", ")}` : ""}</div><div>Typed by ${plural(c.typed, "player")}: <b>${esc(c.text)}</b></div><div class="soft small">${esc(c.name || "")}</div><div class="row"><button class="btn" data-ck="${i}" data-ok="1">Accept</button><button class="btn link" data-ck="${i}">Keep it wrong</button></div></div>`).join("")}</div></section>` : ""}
  ${on_ && n.asks.length ? `<section class="stack"><h2>Crossword answers players want checked</h2><p class="soft">These were marked wrong. If one is another spelling of the word, press Accept: whoever asked gets the points, and the term accepts it from now on.</p><div class="sheet lines">${n.asks.map((c, i) =>
      `<div class="stack tight"><div>Clue: ${esc(c.easy || "This term is no longer on the server.")}</div><div>Word: <b class="ok">${esc(c.shown || "unknown")}</b>${c.accept.length ? `, also ${c.accept.map(esc).join(", ")}` : ""}</div><div>Typed by ${plural(c.typed, "player")}: <b>${esc(c.text)}</b></div><div class="row"><button class="btn" data-xk="${i}" data-ok="1">Accept</button><button class="btn link" data-xk="${i}">Keep it wrong</button></div></div>`).join("")}</div></section>` : ""}
  ${on_ && n.crossword ? `<section class="stack"><h2>Crossword</h2><div class="row"><span class="grow">${n.crossword.live ? `Open, with ${plural(n.crossword.terms, "term")}. Last sent ${esc(moment(n.crossword.updated))}.` : "Closed. It opens when you publish approved terms."}</span><button class="btn link" id="xo">Terms</button>${n.crossword.live ? `<button class="btn link red" id="xc">Close it</button>` : ""}</div></section>` : ""}
  ${on_ ? `${[["ranked", "Ranked decks", "None yet. Open a deck and press Publish or share.", "Players only see the name and the number of cards. Their link adds the deck to the Ranked list."], ["study", "Shared for Study", "None yet.", "Anyone with the link gets every card with its answer."]].map(([k, title, none, what]) => { const l = n.decks.filter(d => d.kind === k); return `<section class="stack"><h2>${title}</h2>${l.length ? `<p class="soft">${what}</p><div class="sheet scroll"><table><thead><tr><th>Deck</th><th>Subject</th><th>Cards</th><th>Last sent</th><th></th></tr></thead><tbody>${l.map(d =>
      `<tr><td><b>${esc(d.name)}</b>${d.here ? "" : `<br><span class="soft small">No longer on this computer</span>`}</td><td>${esc(d.subject)}</td><td>${d.cards}</td><td>${esc(moment(d.updated))}</td><td><div class="row">${d.link ? `<button class="btn link" data-ln="${d.id}">Copy link</button>` : ""}${d.here ? `<button class="btn link" data-deck2="${d.here}">Open</button>` : ""}<button class="btn link red" data-un="${d.id}">${k === "study" ? "Stop sharing" : "Unpublish"}</button></div></td></tr>`).join("")}</tbody></table></div>` : `<p class="soft">${none}</p>`}</section>`; }).join("")}
    <section class="stack"><h2>Players</h2>${n.players.length ? `<div class="sheet scroll"><table><thead><tr><th>Username</th><th>Joined</th><th>Last used</th><th>Signed in on</th><th></th></tr></thead><tbody>${n.players.map(p =>
      `<tr><td><b>${esc(p.name)}</b>${p.reset ? `<br><span class="soft small">Waiting for a new PIN</span>` : p.locked ? `<br><span class="soft small">Waiting after wrong attempts</span>` : ""}</td><td>${esc(date(p.created))}</td><td>${esc(date(p.seen))}</td><td>${plural(p.devices, "device")}</td>
      <td><div class="row"><button class="btn link" data-rp="${p.id}">Reset PIN</button><button class="btn link red" data-xp="${p.id}">Remove</button></div></td></tr>`).join("")}</tbody></table></div>` : `<p class="soft">Nobody has made an account yet.</p>`}</section>` : ""}
  ${n.url ? `<section class="stack"><h2>Copy of everyone's progress</h2><p>While the app is open with internet, it saves everyone's points, ranked rounds, puzzles, suggestions and reports to a folder every half hour, with one dated copy of the points for each of the last 30 days. The rounds, puzzles and suggestions hold what players typed, so keep the folder to yourself. PINs are never in it.</p>
      <div class="row"><span class="grow" style="overflow-wrap:anywhere">${b.folder ? `${esc(b.folder)}\\Reviewer Maker progress<br><span class="soft small">${b.at ? `Last saved ${esc(moment(b.at))}, ${plural(b.players, "player")}.` : "Nothing saved yet."}</span>` : "No folder chosen."}</span>
        ${b.folder ? `<button class="btn link" data-open="progress">Open folder</button><button class="btn" id="sn">Save now</button>` : ""}<button class="btn ${b.folder ? "" : "main"}" id="fo">${b.folder ? "Change folder" : "Choose folder"}</button></div>
      ${b.problem ? `<div class="note red">${esc(b.problem)}</div>` : ""}</section>
    <details ${n.problem ? "open" : ""}><summary>Connection</summary><div style="margin-top:10px">${link}</div></details>` : ""}</div>`;
  wireMeter();
  const deckOf = id => n.decks.find(d => d.id === id), playerOf = id => n.players.find(p => p.id === id);
  on("#again", "click", openOnline);
  on("#cs", "click", async () => { const r = await api("online/secret", "POST"); await copy(r.secret); toast("Secret copied. Paste it in Cloudflare, and nowhere else."); await redoOnline(); });
  on("#us", "click", () => dialog(`<form class="stack"><h2>Use a secret I saved</h2><p>For when you set up the app on another computer.</p><label class="field">Secret<input type="password" id="sv" autocomplete="off" required></label><div class="row"><button class="btn main">Save</button><button type="button" class="btn" data-close>Cancel</button></div></form>`,
    d => on("form", "submit", async e => { e.preventDefault(); await api("online/secret", "POST", {secret: $("#sv").value}); d.close(); await redoOnline(); toast("Secret saved."); }, d)));
  on("#cf", "submit", async e => { e.preventDefault(); const r = await api("online/connect", "POST", {url: $("#cu").value}); await redoOnline(); toast(`Connected. ${plural(r.decks, "ranked deck")}, ${plural(r.players, "player")}.`); });
  on("#main [data-open]", "click", (_, x) => api("open/" + x.dataset.open, "POST"));
  on("[data-deck2]", "click", (_, x) => openDeck(+x.dataset.deck2));
  on("[data-ln]", "click", async (_, x) => { await copy(deckOf(x.dataset.ln).link); toast("Link copied."); });
  on("[data-un]", "click", (_, x) => { const d = deckOf(x.dataset.un), st = d.kind === "study"; ask(st ? "Stop sharing this deck?" : "Unpublish this deck?", `"${d.name}" and its ${plural(d.cards, "card")} are removed from the server${st ? ". Copies that people already added stay on their devices" : ", and players can't use it any more"}. The deck on this computer stays as it is.`, st ? "Stop sharing" : "Unpublish", async () => { await api(`online/${st ? "shared" : "decks"}/${d.id}`, "DELETE"); await redoOnline(); toast(st ? "No longer shared." : "Unpublished."); }); });
  on("[data-xp]", "click", (_, x) => { const p = playerOf(x.dataset.xp); ask(`Remove ${p.name}?`, "Their account, points, ranked rounds, puzzles, suggestions and reports are deleted from the server, and from the copy on this computer the next time it is saved. It can't be undone. They can still make a new account.", "Remove player", async () => { await api("online/players/" + p.id, "DELETE"); await redoOnline(); toast(`${p.name} was removed.`); }); });
  on("[data-rp]", "click", (_, x) => { const p = playerOf(x.dataset.rp); ask(`Reset the PIN of ${p.name}?`, "Make sure it is really them asking. Their old PIN and recovery code stop working and they are signed out everywhere. You get a one-time code to give them.", "Reset PIN", async () => {
    const r = await api(`online/players/${p.id}/reset`, "POST"); await redoOnline();
    dialog(`<div class="stack"><h2>One-time code for ${esc(p.name)}</h2><p style="font:600 22px/1.4 Consolas,monospace;user-select:all">${esc(r.code)}</p><p>Give it to them privately. They choose Forgot PIN, then type their username, this code and a new PIN. It works once, for ${r.hours} hours, and isn't shown again.</p><div class="row"><button class="btn main" id="cc">Copy code</button><button class="btn" data-close>Done</button></div></div>`,
      d => on("#cc", "click", async () => { await copy(r.code); toast("Code copied."); }, d)); }); });
  on("[data-tk]", "click", async (_, x) => { const r = await api(`online/submitted/${x.dataset.tk}/take`, "POST"); await refresh(); await openDeck(r.deck); view.tab = "flags"; view.flag = 0; view.keep = true; draw(); toast("Every card is flagged until you have looked at it."); });
  on("[data-dc]", "click", (_, x) => { const s = n.submitted.find(d => d.id === x.dataset.dc); dialog(`<form class="stack"><h2>Don't take ${esc(s.name)}?</h2><p>The cards are removed from the server. ${esc(s.from_name)} sees that you didn't take the deck.</p><label class="field">Reason, if you want to give one<input type="text" id="dw" maxlength="300"></label><div class="row"><button class="btn main">Don't take it</button><button type="button" class="btn" data-close>Cancel</button></div></form>`,
    d => on("form", "submit", async e => { e.preventDefault(); await api(`online/submitted/${s.id}/decline`, "POST", {note: $("#dw").value}); d.close(); await redoOnline(); toast("Declined."); }, d)); });
  on("[data-ck]", "click", async (_, x) => { const c = n.checks[+x.dataset.ck], ok = !!x.dataset.ok; const r = await api("online/checks", "POST", {card: c.card, key: c.key, text: c.text, ok}); await redoOnline(); toast(ok ? `Accepted. ${plural(r.changed, "answer")} corrected. The deck shows as changed until you update it.` : "Kept as wrong."); });
  on("[data-xk]", "click", async (_, x) => { const c = n.asks[+x.dataset.xk], ok = !!x.dataset.ok; await api("online/asks", "POST", {term: c.term, key: c.key, text: c.text, ok}); await redoOnline(); toast(ok ? "Accepted." : "Kept as wrong."); });
  on("#xo", "click", () => openTerms()); on("#xc", "click", () => ask("Close the crossword?", "The terms are removed from the server and nobody can start a puzzle. It stops counting for Overall. Everyone's crossword points stay, for when you open it again.", "Close it", async () => { await api("online/crossword", "DELETE"); await redoOnline(); toast("The crossword is closed."); }));
  on("#sn", "click", async () => { try { const r = await api("online/save", "POST"); toast(`Saved the progress of ${plural(r.players, "player")}.`); } finally { await redoOnline(); } });
  on("#fo", "click", async () => { if (n.folders) { const r = await api("online/folder", "POST"); await redoOnline(); if (r.ok) toast("Folder chosen."); } else
    dialog(`<form class="stack"><h2>Folder for the copies</h2><label class="field">Path<input type="text" id="fp" required value="${esc(b.folder)}"></label><div class="row"><button class="btn main">Save</button><button type="button" class="btn" data-close>Cancel</button></div></form>`,
      d => on("form", "submit", async e => { e.preventDefault(); await api("online/folder", "POST", {path: $("#fp").value}); d.close(); await redoOnline(); }, d)); });
}

// ---------- how much of today's free limit is used ----------
const LIMIT = {written: "Written database rows", requests: "Requests to the server", read: "Read database rows"}, many = x => Math.round(x).toLocaleString("en-US"), pct = x => x > 0 && x < 1 ? "under 1%" : `${Math.floor(x)}%`;
const utcDay = t => new Date(t * 1000).toLocaleDateString([], {timeZone: "UTC", month: "short", day: "numeric"});
function meter(u) {
  const top = Math.max(...u.days.map(d => d.percent)), max = [5, 10, 25, 50, 100].find(x => x >= top) || 100, W = 700, H = 150, L = 40, B = 22, w = (W - L) / 14, y = v => 8 + (H - 8) * (1 - Math.min(v, max) / max);
  const bars = u.days.map((d, i) => { const h = H - y(d.percent), x = L + i * w + 5, bw = w - 10, r = Math.min(4, h); return `<g class="day" data-i="${i}" tabindex="0" aria-label="${esc(utcDay(d.day))}: ${pct(d.percent)}"><rect x="${L + i * w}" y="0" width="${w}" height="${H}" fill="transparent"/>${h > 0.3 ? `<path d="M${x} ${H}V${H - h + r}q0 ${-r} ${r} ${-r}h${bw - 2 * r}q${r} 0 ${r} ${r}V${H}z" fill="var(--green)"/>` : ""}
    ${i % 2 || i === 13 ? `<text x="${x + bw / 2}" y="${H + 16}" text-anchor="middle">${i === 13 ? "Today" : esc(utcDay(d.day))}</text>` : ""}</g>`; }).join("");
  const line = (v, t) => v <= max ? `<line x1="${L}" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="${t ? "var(--red)" : "var(--rule)"}" ${t ? `stroke-dasharray="4 4"` : ""}/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v}%</text>` : "";
  return `<section class="stack" id="meter"><h2>Today's free limit</h2><div class="sheet stack">
    ${u.full ? `<div class="note red"><b>The limit is reached.</b> Ranked rounds and signing in stop until ${esc(moment(u.resets))}. Study still works.</div>` : u.level ? `<div class="note ${u.level === "alarm" ? "red" : ""}"><b>${u.level === "alarm" ? "Almost used up." : "Getting close."}</b> At 100% ranked rounds and signing in stop until ${esc(moment(u.resets))}. Study still works.</div>` : ""}
    <div class="row" style="align-items:baseline"><b style="font-size:30px;line-height:1">${pct(u.percent)}</b><span class="grow">of ${LIMIT[u.of].toLowerCase()} used, the closest to its limit. It starts again at ${esc(moment(u.resets))}.</span></div>
    <div class="gauge ${u.level}" role="img" aria-label="${pct(u.percent)} used, warnings at 70% and 90%"><i style="width:${Math.max(0.5, u.percent)}%"></i><s style="left:70%"></s><s style="left:90%"></s></div>
    <table class="small"><tbody>${Object.keys(LIMIT).map(k => `<tr><td>${LIMIT[k]}</td><td class="num">about ${many(u.used[k])} of ${many(u.limits[k])}</td><td class="num">${pct(100 * u.used[k] / u.limits[k])}</td></tr>`).join("")}</tbody></table>
    <div><h3>The last 14 days</h3><p class="soft small">Percent of the day's limit, for whichever was closest.${max < 100 ? ` The scale ends at ${max}%.` : ""}</p>
      <div class="chart"><svg viewBox="0 0 ${W} ${H + B}" role="group" aria-label="Percent of the free limit used on each of the last 14 days">${line(0)}${line(max / 2)}${max === 100 ? line(70, 1) + line(90, 1) : ""}${line(max)}${bars}</svg><div class="tip small" hidden></div></div>
      <details class="small"><summary>Show the numbers</summary><table><thead><tr><th>Day</th><th class="num">Written rows</th><th class="num">Requests</th><th class="num">Read rows</th><th class="num">Used</th></tr></thead><tbody>${[...u.days].reverse().map(d => `<tr><td>${esc(utcDay(d.day))}</td><td class="num">${many(d.written)}</td><td class="num">${many(d.requests)}</td><td class="num">${many(d.read)}</td><td class="num">${pct(d.percent)}</td></tr>`).join("")}</tbody></table></details></div>
    <p class="soft small"><b>These numbers are an estimate.</b> Your server counts its own rows and requests, but writes down only about one in a hundred, because the counting would otherwise use up the limit itself. Below a few percent they are rough; near the limit they are off by a few percent. A day begins at 8 AM in the Philippines. Other projects on the same Cloudflare account aren't counted. Cloudflare's own page has the exact numbers${u.at ? `. Last asked ${esc(moment(u.at))}` : ""}. <button class="btn link small" data-open="cloudflare">Open Cloudflare</button></p></div></section>`;
}
function wireMeter() {
  const box = $("#meter .chart"); if (!box) return; const tip = $(".tip", box);
  const show = e => { const g = e.target.closest?.(".day"); if (!g) return hide(); const d = N.usage.days[+g.dataset.i], r = g.getBoundingClientRect(), b = box.getBoundingClientRect(); tip.innerHTML = `<b>${esc(utcDay(d.day))}: ${pct(d.percent)}</b><br>${many(d.written)} written rows<br>${many(d.requests)} requests<br>${many(d.read)} read rows`; tip.hidden = false; tip.style.left = Math.max(0, Math.min(b.width - tip.offsetWidth, r.left - b.left + r.width / 2 - tip.offsetWidth / 2)) + "px"; }, hide = () => { tip.hidden = true; };
  box.addEventListener("pointermove", show); box.addEventListener("pointerleave", hide); box.addEventListener("focusin", show); box.addEventListener("focusout", hide);
}

// ---------- what players sent ----------
let F = null;
const KIND = {error: "Error", page: "A page that didn't open", file: "A file that couldn't be read", server: "The server", crash: "Crash", refused: "Refused by the server", message: "Message"};
async function openFeedback(tab) {
  if (!leaving()) return; study = null; view = {name: "feedback", tab: tab || (S.settings.feedback.errors && !S.settings.feedback.new ? "reports" : "suggestions"), kind: "", state: "open", all: false}; drawSide(); $("#main").innerHTML = `<div class="wrap soft">Asking your server</div>`;
  F = await api("feedback"); await refresh(); if (view.name !== "feedback") return; draw(); if (F.known) { await api("feedback/seen", "POST"); await refresh(); }
}
async function redoFeedback() { F = await api("feedback"); await refresh(); if (view.name === "feedback") { view.keep = true; draw(); } }
const openOne = s => !s.gone && (s.state === "new" || s.state === "planned");
function drawFeedback() {
  const list = F.suggestions.filter(s => (!view.kind || s.kind === view.kind) && (!view.state || (view.state === "open" ? openOne(s) : s.state === view.state))), errs = F.errors.filter(g => view.all || !g.hidden), hid = F.errors.length - F.errors.filter(g => !g.hidden).length, fresh = F.errors.filter(g => g.new).length, n = F.suggestions.filter(s => s.state === "new" && !s.gone).length;
  const about = s => { const a = s.about; if (!a) return s.kind === "card" ? `<p class="soft small">The player didn't say which one.</p>` : ""; const c = a.card, t = a.term;
    return `<div class="note stack tight">${c ? `<div class="q">${rich(c.question)}</div><div>Answer: <b class="ok">${rich(shown(c))}</b></div><div class="soft small">${esc(TYPES[c.type] || "")}. ${esc(c.src || "")}</div>` : t ? `<div>${esc(t[a.level] || a.title)}</div><div>Word: <b class="ok">${esc(t.shown)}</b> <span class="soft small">${esc(CLUE[a.level] || "")} clue. ${esc(t.source)}</span></div>` : `<div class="q">${rich(a.title || "")}</div><div class="soft small">${a.kind === "term" ? "This term" : "This card"} is no longer on this computer.</div>`}
      ${c || t ? `<div class="row"><button class="btn" data-go="${s.id}">Open the ${c ? "card" : "term"}</button>${(c && c.question !== a.title && a.title && !c.question.replace(/\*/g, "").startsWith(a.title.slice(0, 200))) || (t && t[a.level] !== a.title && a.title && !/[₀-₉⁰-⁹]/.test(a.title)) ? `<span class="soft small">The player saw: ${esc(a.title)}</span>` : ""}</div>` : ""}</div>`; };
  const report = d => `<details class="small"><summary>Troubleshooting data</summary><div class="stack tight" style="margin-top:8px"><div>${esc([d.device.model, d.device.system, d.device.browser].filter(Boolean).join(", "))}. App ${esc(d.app.version)}, ${esc(d.app.kind)}. The app has ${esc(d.device.view)} of the screen.</div><div>${plural(d.server.calls, "request")}, ${d.server.lost} without a connection, ${plural(d.crashes, "crash").replace("crashs", "crashes")}.</div>${d.errors.length ? `<ul class="why">${[...d.errors].reverse().map(e => `<li>${esc(e.text || e.kind)} <span class="soft">${esc(moment(e.at))}, page ${esc(e.page)}${e.what ? ", " + esc(e.what) : ""}${e.where.length ? ", " + esc(e.where[0]) : ""}</span></li>`).join("")}</ul>` : `<div class="soft">No errors.</div>`}</div></details>`;
  $("#main").innerHTML = `<div class="wrap stack" style="gap:18px;max-width:900px"><div class="row"><h1 class="grow">Feedback</h1><button class="btn" id="fx" ${F.suggestions.length || F.reports ? "" : "disabled"}>Save as a file for Claude</button><button class="btn" id="fa">Refresh</button></div>
    ${F.problem ? `<div class="note red">${esc(F.problem)} This is what was here before.</div>` : F.known ? "" : `<div class="note">Your server doesn't know feedback yet. It needs version 1.4.0.</div>`}
    <div class="tabs" role="tablist" style="margin:0">${[["suggestions", "Suggestions", n], ["reports", "Reports", fresh]].map(([k, t, c]) => `<button role="tab" data-ft="${k}" aria-selected="${view.tab === k}">${t} ${c ? `<span class="tab-flag">${c}</span>` : ""}</button>`).join("")}</div>
    ${view.tab === "suggestions" ? `<div class="row"><select id="fk" aria-label="Kind" style="width:auto"><option value="">Every kind (${F.suggestions.length})</option>${Object.entries(F.kinds).map(([k, t]) => `<option value="${k}" ${view.kind === k ? "selected" : ""}>${t} (${F.suggestions.filter(s => s.kind === k).length})</option>`).join("")}</select>
        <select id="fs" aria-label="State" style="width:auto"><option value="open" ${view.state === "open" ? "selected" : ""}>New and planned (${F.suggestions.filter(openOne).length})</option>${Object.entries(F.states).map(([k, t]) => `<option value="${k}" ${view.state === k ? "selected" : ""}>${t} (${F.suggestions.filter(s => s.state === k).length})</option>`).join("")}<option value="" ${view.state ? "" : "selected"}>Every state</option></select></div>
      ${list.map(s => `<article class="sheet stack tight" data-s="${s.id}"><div class="row small"><b>${esc(F.kinds[s.kind] || s.kind)}</b><span class="soft grow">${esc(s.name)}, ${esc(moment(s.at))}</span><span class="${s.state === "done" ? "ok" : s.state === "new" ? "red" : "soft"}">${esc(F.states[s.state] || s.state)}</span></div>
        <div class="said">${esc(s.text)}</div>${about(s)}${s.report ? report(s.report) : ""}
        ${s.gone ? `${s.reply ? `<div class="small said"><b>Your reply:</b> ${esc(s.reply)}</div>` : ""}<p class="soft small">No longer on the server, so the player doesn't see it any more.</p>` : `<form class="row answer-to" data-id="${s.id}"><input type="text" class="grow" maxlength="500" value="${esc(s.reply)}" placeholder="A short reply, if you want" aria-label="Reply"><select aria-label="State" style="width:auto">${Object.entries(F.states).map(([k, t]) => `<option value="${k}" ${s.state === k ? "selected" : ""}>${t}</option>`).join("")}</select><button class="btn">Save</button></form>`}</article>`).join("") || `<p class="soft">${F.suggestions.length ? "Nothing here. Choose another kind or state." : "Nobody has written yet. Players find “Write to the host” in Account and at the end of a round or puzzle."}</p>`}`
    : `${errs.length ? `<div class="sheet lines">${errs.map(g => `<div class="stack tight"><div class="row" style="align-items:baseline"><b class="grow" style="overflow-wrap:anywhere">${g.new ? `<span class="tab-flag">New</span> ` : ""}${esc(g.text || KIND[g.kind] || g.kind)}</b><span>${plural(g.players, "player")}</span></div>
        <div class="small">${esc(KIND[g.kind] || g.kind)}${g.what ? ` at ${esc(g.what)}` : ""}, ${g.times === 1 ? "once" : `${g.times} times`}, last ${esc(moment(g.last))}. Page: ${esc(g.pages.join(", "))}.</div><div class="small soft">${esc(g.phones.join("; "))}. App ${esc(g.versions.join(", "))}.${g.where.length ? ` In ${esc(g.where.join(", "))}` : ""}</div>
        <div class="row"><button class="btn link small" data-hi="${g.key}" data-on="${g.hidden ? "" : 1}">${g.hidden ? "Show it again" : "Hide until it happens again"}</button></div></div>`).join("")}</div>` : `<p class="soft">${F.reports ? "No errors in the reports." : "No reports yet. They come from players who said Yes to them, or who pressed Send."}</p>`}
      ${hid ? `<div><button class="btn link" id="fh">${view.all ? "Leave out hidden errors" : `Show ${plural(hid, "hidden error")}`}</button></div>` : ""}
      ${F.phones.length ? `<h2>Phones</h2><p class="soft small">The last report from each. The time is what a player waits for one answer of the server, in the middle and at most.</p><div class="sheet scroll"><table class="small"><thead><tr><th>Player</th><th>Phone</th><th>App</th><th>Server</th><th>Lost connection</th><th>Crashes</th><th>Last report</th></tr></thead><tbody>${F.phones.map(p => `<tr><td>${esc(p.name)}</td><td>${esc(p.phone)}</td><td>${esc(p.app)}</td><td>${p.middle === null ? "" : `${(p.middle / 1000).toFixed(2)} s, ${(p.worst / 1000).toFixed(1)} s`}</td><td>${p.lost} of ${p.calls}</td><td>${p.crashes}</td><td>${esc(moment(p.at))}</td></tr>`).join("")}</tbody></table></div>` : ""}`}</div>`;
  on("#fa", "click", () => redoFeedback()); on("[data-ft]", "click", (_, b) => { view.tab = b.dataset.ft; draw(); }); on("#fk", "change", (_, b) => { view.kind = b.value; draw(); }); on("#fs", "change", (_, b) => { view.state = b.value; draw(); }); on("#fh", "click", () => { view.all = !view.all; view.keep = true; draw(); });
  on("[data-hi]", "click", async (_, b) => { await api("feedback/hide", "POST", {key: b.dataset.hi, on: !!b.dataset.on}); await redoFeedback(); });
  on(".answer-to", "submit", async (e, f) => { e.preventDefault(); const st = $("select", f).value; await api("feedback/" + f.dataset.id, "POST", {state: st, reply: $("input", f).value}); await redoFeedback(); toast(`Saved. The player sees “${F.states[st]}”${$("input", f).value.trim() ? " and your reply" : ""}.`); });
  on("[data-go]", "click", async (_, b) => { const a = F.suggestions.find(s => s.id === b.dataset.go).about; if (a.card) { await openDeck(a.card.deck, a.card.aside ? "aside" : "cards"); const x = $(`[data-edit="${a.card.id}"]`)?.closest(".row"); x?.scrollIntoView({block: "center"}); x?.classList.add("found"); }
    else { await openTerms(a.term.status === "ok" ? "ok" : a.term.status === "out" ? "out" : "new"); let i = termsShown().findIndex(t => t.id === a.term.id); if (i < 0) for (const k of ["ok", "new", "out"]) { view.show = k; i = termsShown().findIndex(t => t.id === a.term.id); if (i >= 0) break; } view.at = Math.max(0, i); draw(); $(`.term[data-i="${view.at}"]`)?.scrollIntoView({block: "center"}); } });
  on("#fx", "click", () => dialog(`<form class="stack"><h2>Save as a file for Claude</h2><p>One file with ${plural(F.suggestions.length, "suggestion")}, ${plural(F.errors.length, "error")} and ${plural(F.reports, "report")}. Cards and terms that somebody reported are in it with their answers. It is saved in your Downloads folder, and nothing is sent.</p>
    <label class="pick"><input type="checkbox" id="fn"><span>Include usernames<br><span class="soft small">Without them, players are called Player 1, Player 2 and so on, also inside messages.</span></span></label><div class="row"><button class="btn main">Save file</button><button type="button" class="btn" data-close>Cancel</button></div></form>`,
    d => on("form", "submit", async e => { e.preventDefault(); const r = await api("feedback/export", "POST", {names: $("#fn").checked}); d.close(); toast(`Saved ${r.name} in ${r.folder}`); await api("open/feedback", "POST"); }, d)));
}

// ---------- the crossword's terms ----------
// One page: grouped by the exam's topics, what needs a closer look first, the source beside each term. A approves, R rejects, E edits, arrows move.
let T = null;
const CLUE = {easy: "Easy", medium: "Medium", hard: "Hard"}, topicOf = t => T.topics.find(x => x.id === t.topic.split(".")[0]);
async function openTerms(show) { if (!leaving()) return; study = null; T = await api("terms"); view = {name: "terms", show: show || (T.terms.some(t => t.status === "new") ? "new" : "ok"), topic: "", at: 0}; draw(); drawSide(); }
async function redoTerms() { T = await api("terms"); if (view.name === "terms") { view.keep = true; draw(); } }
const stateOf = t => t.ok ? "ok" : t.status === "out" ? "out" : "new";
const termsShown = () => { const l = T.terms.filter(t => stateOf(t) === view.show && (!view.topic || topicOf(t)?.id === view.topic)), odd = t => t.wrong.length || t.doubts.length; return view.show === "new" ? [...l.filter(odd), ...l.filter(t => !odd(t))] : l; };
function mark(text, t) {                                                                         // the term itself, highlighted in the passage
  const names = [t.shown, ...t.accept].filter(x => x.length > 2).map(x => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/[\s-]+/g, "[\\s-]+")); if (!names.length) return esc(text);
  return String(text).split(new RegExp(`(${names.join("|")})`, "i")).map((p, i) => i % 2 ? `<mark>${esc(p)}</mark>` : esc(p)).join("");
}
function drawTerms() {
  const n = s => T.terms.filter(t => stateOf(t) === s).length, list = termsShown(), ok = n("ok"), odd = t => t.wrong.length || t.doubts.length; view.at = Math.max(0, Math.min(view.at, list.length - 1));
  const have = Object.fromEntries(T.topics.map(x => [x.id, T.terms.filter(t => t.ok && topicOf(t)?.id === x.id).length])), aim = x => Math.round(T.wanted * x.weight / 100), sure = list.filter(t => !odd(t)); let last = "";
  $("#main").innerHTML = `<div class="wrap stack" style="gap:18px"><div class="row"><h1 class="grow">Crossword terms</h1><button class="btn" id="tf">Add terms from a file</button><input type="file" id="ff" accept=".json" hidden><button class="btn ${ok >= T.wanted ? "main" : ""}" id="tp" ${ok ? "" : "disabled"}>${T.pub.hash ? T.pub.changed ? "Update the crossword" : "Published" : "Publish"}</button></div>
    ${T.terms.length ? "" : `<div class="sheet stack"><p>No terms yet. Add the file with the drafted terms. Nothing in it is used before you approve it, and nothing is sent before you press Publish.</p></div>`}
    ${T.terms.length ? `<div class="sheet stack tight"><div class="row"><b class="grow">${ok} of ${T.wanted} approved</b><span class="soft small">${T.pub.hash ? `${T.pub.terms} are on the server${T.pub.changed ? ", and something changed since" : ""}.` : "Not published yet."}</span></div><div class="bar"><i style="width:${Math.min(100, 100 * ok / T.wanted)}%"></i></div></div>
    <div class="row"><div class="tabs grow" role="tablist" style="margin:0">${[["new", "To check"], ["ok", "Approved"], ["out", "Rejected"]].map(([k, t]) => `<button role="tab" aria-selected="${view.show === k}" data-show="${k}">${t} <span class="soft small">${n(k)}</span></button>`).join("")}</div>
      <select id="tt" aria-label="Topic" style="width:auto;max-width:380px"><option value="">Every topic</option>${T.parts.map((p, i) => `<optgroup label="${esc(p)}">${T.topics.filter(x => x.part === i).map(x => `<option value="${x.id}" ${view.topic === x.id ? "selected" : ""}>${esc(x.name)} (${have[x.id]} of ${aim(x)})</option>`).join("")}</optgroup>`).join("")}</select></div>
    ${view.show === "new" && list.length ? `<p class="soft small">Keys: <b>A</b> approve, <b>R</b> reject, <b>E</b> edit, <b>↑</b> <b>↓</b> move. What needs a closer look comes first.</p>` : ""}
    <div class="stack" id="tl">${list.map((t, i) => { const h = view.show === "new" && odd(t) ? "Look at these first" : topicOf(t)?.name || "Without a topic", head = h !== last ? `<h2 style="margin-top:12px">${esc(h)}${view.show !== "new" || !odd(t) ? ` <span class="soft small">${have[topicOf(t)?.id] || 0} of ${topicOf(t) ? aim(topicOf(t)) : 0} approved</span>` : ""}</h2>` : ""; last = h;
      return `${head}<article class="sheet term" data-i="${i}" tabindex="-1" aria-current="${i === view.at}"><div class="split"><div class="stack tight"><div class="row"><b style="font-size:18px">${esc(t.shown)}</b><span class="soft small">${t.word.length} letters${view.show === "new" && odd(t) ? `, ${esc(topicOf(t)?.name || "")}` : ""}</span></div>${t.accept.length ? `<div class="small">Also accepted: ${t.accept.map(esc).join(", ")}</div>` : ""}
        ${Object.entries(CLUE).map(([k, n]) => `<div><span class="soft small">${n}</span><br>${esc(t[k])}</div>`).join("")}</div>
        <div class="stack tight"><div class="small"><b>${esc(t.source)}</b></div>${t.evidence ? `<blockquote class="small" style="max-height:15em;overflow:auto">${mark(t.evidence, t)}</blockquote>` : `<p class="soft small">No passage from the source.</p>`}${t.credit ? `<div class="soft small">${esc(t.credit)}</div>` : ""}</div></div>
        ${t.wrong.length || t.doubts.length ? `<ul class="why small" style="margin-top:12px">${[...t.wrong.map(x => `<li class="red">${esc(x)}</li>`), ...t.doubts.map(x => `<li>${esc(x)}</li>`)].join("")}</ul>` : ""}
        <div class="row" style="margin-top:12px">${view.show === "new" ? `<button class="btn main" data-ap="${t.id}" ${t.wrong.length ? "disabled" : ""}>Approve</button><button class="btn" data-ed="${t.id}">Edit</button><button class="btn link red" data-rj="${t.id}">Reject</button>` : `<button class="btn" data-ed="${t.id}">Edit</button>${view.show === "ok" ? `<button class="btn link red" data-rj="${t.id}">Reject</button>` : ""}<button class="btn link" data-bk="${t.id}">Check again</button>`}</div></article>`; }).join("") || `<p class="soft">${view.show === "new" ? "Nothing left to check here." : "None."}</p>`}</div>
    ${view.show === "new" && view.topic && sure.length > 1 ? `<div class="row"><button class="btn" id="all">Approve the ${sure.length} above without remarks</button></div>` : ""}` : ""}</div>`;
  const t = id => T.terms.find(x => x.id === +id), card = i => $(`.term[data-i="${i}"]`), move = i => { view.at = Math.max(0, Math.min(i, list.length - 1)); $$(".term").forEach((x, k) => x.setAttribute("aria-current", k === view.at)); card(view.at)?.scrollIntoView({block: "nearest"}); };
  const approve = async l => { const r = await api("terms/approve", "POST", {seen: Object.fromEntries(l.map(x => [x.id, x.digest]))}); await redoTerms(); if (r.left.length) toast(`Not approved, look again: ${r.left.join(", ")}.`); else if (l.length > 1) toast(`${plural(r.done, "term")} approved.`); $(`.term[data-i="${view.at}"]`)?.scrollIntoView({block: "nearest"}); };
  const status = async (id, s) => { await api("terms/" + id, "PATCH", {status: s}); await redoTerms(); }, edit = x => editTerm(x);
  view.keys = e => { const x = list[view.at], k = e.key.toLowerCase(); if (!x || e.ctrlKey || e.metaKey || e.altKey) return; if (k === "arrowdown" || k === "arrowup") { e.preventDefault(); return move(view.at + (k === "arrowdown" ? 1 : -1)); } if (view.show !== "new" || view.busy) return;
    const f = k === "a" && !x.wrong.length ? () => approve([x]) : k === "r" ? () => status(x.id, "out") : k === "e" ? () => edit(x) : null; if (!f) return; e.preventDefault(); view.busy = true; go(f)().finally(() => { view.busy = false; }); };
  on("[data-show]", "click", (_, b) => { view.show = b.dataset.show; view.at = 0; draw(); }); on("#tt", "change", (_, b) => { view.topic = b.value; view.at = 0; draw(); });
  on(".term", "click", (_, b) => { view.at = +b.dataset.i; $$(".term").forEach(x => x.setAttribute("aria-current", x === b)); });
  on("[data-ap]", "click", (_, b) => approve([t(b.dataset.ap)])); on("[data-rj]", "click", (_, b) => status(b.dataset.rj, "out")); on("[data-bk]", "click", (_, b) => status(b.dataset.bk, "new")); on("[data-ed]", "click", (_, b) => edit(t(b.dataset.ed)));
  on("#all", "click", () => ask(`Approve ${sure.length} terms?`, "Only do this if you read each of them. Approved terms can be used in ranked puzzles once you publish.", "Approve them", () => approve(sure)));
  on("#tf", "click", () => $("#ff").click()); on("#ff", "change", async (_, b) => { if (!b.files[0]) return; const f = new FormData(); f.append("file", b.files[0]); const r = await api("terms/file", "POST", f); view.show = "new"; view.at = 0; await redoTerms(); toast(`${plural(r.new, "new term")}${r.changed ? `, ${r.changed} updated` : ""}${r.same ? `, ${r.same} left as they were` : ""}.`); });
  on("#tp", "click", openTermsPublish);
}
document.addEventListener("keydown", e => { if (view.name === "terms" && view.keys && !$("#dlg").open && !/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) view.keys(e); });
function editTerm(t) {
  dialog(`<form class="stack"><h2>Edit ${esc(t.shown)}</h2><label class="field">Term<input type="text" name="shown" maxlength="40" required value="${esc(t.shown)}"></label><label class="field">Other accepted spellings, with a comma between them<input type="text" name="accept" value="${esc(t.accept.join(", "))}"></label>
    ${Object.entries(CLUE).map(([k, n]) => `<label class="field">${n} clue<textarea name="${k}" maxlength="200" required style="min-height:58px">${esc(t[k])}</textarea></label>`).join("")}
    <label class="field">Topic<select name="topic">${T.topics.map(x => `<option value="${x.id === topicOf(t)?.id ? esc(t.topic) : x.id}" ${x.id === topicOf(t)?.id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label><label class="field">Source and page<input type="text" name="source" maxlength="300" required value="${esc(t.source)}"></label>
    <p class="red" id="tw" role="alert" hidden></p><div class="row"><button class="btn main">Save and approve</button><button type="button" class="btn" data-close>Cancel</button></div></form>`,
    d => on("form", "submit", async e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); f.accept = f.accept.split(",").map(x => x.trim()).filter(Boolean); try { await api("terms/" + t.id, "PATCH", {text: f}); } catch (x) { $("#tw").textContent = x.message; $("#tw").hidden = false; return; } d.close(); await redoTerms(); toast("Saved and approved."); }, d));
}
let TP = null;
async function openTermsPublish() { if (!S.settings.online.url) { await openOnline(); return toast("Connect your server first."); } TP = await api("terms/preview", "POST"); view = {name: "termspub"}; draw(); drawSide(); }
function drawTermsPublish() {
  const s = TP.send.terms, n = s.length, few = n < TP.least, by = Object.entries(TP.topics).map(([k, x]) => [x, s.filter(t => t.topic === k)]).filter(x => x[1].length), none = Object.values(TP.topics).filter(x => !by.some(y => y[0] === x));
  $("#main").innerHTML = `<div class="wrap stack" style="max-width:860px;gap:20px"><div><h1>${TP.pub.hash ? "Update" : "Publish"} the crossword</h1><p class="soft">Nothing has been sent yet. This page shows everything that will be.</p></div>
    ${few ? `<div class="note red">The crossword needs at least ${TP.least} approved terms. You have ${n}.</div>` : n < TP.wanted ? `<div class="note">You planned ${TP.wanted} terms and have ${n}. With fewer, players meet the same words sooner.</div>` : ""}${none.length ? `<div class="note">No approved terms yet for ${none.map(x => esc(x.name)).join(", ")}.</div>` : ""}
    <div class="sheet stack"><div><b>Sent to ${esc(TP.url)}:</b> ${plural(n, "term")}. For each: the word, its other spellings, its three clues, its topic, and the name of its source and page.</div><div><b>Stays on this computer:</b> the passages from your books and slides${TP.left ? `, and ${plural(TP.left, "term")} you haven't approved or have rejected` : ""}.</div>
      ${TP.pub.hash ? "" : `<div>As soon as you publish, players with version 1.2.0 of the app can play, and the crossword counts for a quarter of Overall. Whoever hasn't played it gets 700 points for that quarter.</div>`}
      <div class="row"><button class="btn main" id="yes" ${few ? "disabled" : ""}>${TP.pub.hash ? "Update" : "Publish"} ${plural(n, "term")}</button><button class="btn" id="no">Cancel</button></div></div>
    ${by.map(([x, l]) => `<section class="stack"><h2>${esc(x.name)} <span class="soft small">${l.length}</span></h2><div class="sheet lines">${l.map(t => `<div class="stack tight"><div><b>${esc(t.shown)}</b>${t.accept.length ? ` <span class="small">also ${t.accept.map(esc).join(", ")}</span>` : ""}</div>${Object.keys(CLUE).map(k => `<div class="small"><span class="soft">${CLUE[k]}:</span> ${esc(t[k])}</div>`).join("")}<div class="soft small">${esc(t.source)}${t.credit ? ". " + esc(t.credit) : ""}</div></div>`).join("")}</div></section>`).join("")}</div>`;
  on("#no", "click", () => openTerms("ok")); on("#yes", "click", async (_, b) => { b.disabled = true; try { const r = await api("terms/publish", "POST", {hash: TP.send.hash}); await openTerms("ok"); toast(`Published ${plural(r.terms, "term")}.`); } finally { b.disabled = false; } });
}

// The preview: exactly what Publish sends
let marker = null;                                // how ranked rounds mark a typed answer: the same files as on the server
const DOUBT = {no: "Ranked rounds can't mark this answer, so this card stays out of them. Shorten the answer to one term, number or equation.", symbols: "The question doesn't say which symbols to use, so a right equation with other letters would be marked wrong. Name them in the question.", long: "This answer is long, so players may word it differently. Shorten it, or add other accepted answers.", unit: "The app doesn't know this unit, so players have to type it exactly like this.", part: "The wrong part can't be found in the statement, so players can't tap it. Edit the card to correct that."};
const doubtsOf = c => c.type === "mtf" ? c.answer === "false" && !marker.ask.wrongParts(c).length ? ["part"] : [] : marker.mark.doubts(c);
async function openPublish() {
  if (!leaving()) return;
  if (!S.settings.online.url) { await openOnline(); return toast("Connect your server first."); }
  const p = await api(`decks/${D.deck.id}/preview`, "POST", {check: true});
  marker ??= {mark: await import("/static/marking/lib/marking.js"), ask: await import("/static/marking/lib/ask.js")};
  await loadDeck(D.deck.id); await refresh(); P = p; study = null; view = {name: "publish", id: D.deck.id, subject: p.send.subject, kind: p.pub.at ? p.pub.kind || "ranked" : ""}; draw(); drawSide();
}
function drawPublish() {
  const s = P.send, l = P.left, f = P.found, out = [l.flagged && `${plural(l.flagged, "flagged card")}`, l.aside && `${plural(l.aside, "card")} set aside`].filter(Boolean);
  const odd = view.kind === "study" ? [] : s.cards.map((c, i) => [i, doubtsOf(c)]).filter(x => x[1].length), typed = s.cards.filter(c => c.type === "id").length;
  const k = view.kind, n = plural(s.cards.length, "card"), verb = !k ? "Choose what it is for" : P.pub.at ? `Update ${n}` : k === "study" ? `Share ${n}` : `Publish ${n}`;
  $("#main").innerHTML = `<div class="wrap stack" style="max-width:860px;gap:20px"><div><h1>${P.pub.at ? "Update" : "Publish or share"} ${esc(s.name)}</h1><p class="soft">Nothing has been sent yet. This page shows everything that will be.</p></div>
    ${f?.found || f?.aside ? `<div class="note red">The current checks found something: ${[f.found && `${plural(f.found, "card")} flagged`, f.aside && `${plural(f.aside, "card")} set aside`].filter(Boolean).join(" and ")}. They stay here until you look at them.</div>` : ""}
    ${P.send.author ? `<div class="note">A player sent this deck. Its cards earn that player little, because they know the answers.</div>` : ""}
    ${odd.length ? `<div class="note red">${plural(odd.length, "card")} may be marked unfairly in ranked rounds: ${odd.map(([i]) => `<a href="#pc${i}">${i + 1}</a>`).join(", ")}. The reason is under each card.</div>` : typed && k !== "study" ? `<div class="note">${plural(typed, "card")} with a typed answer. Under each you can try what players might type.</div>` : ""}
    <div class="sheet stack">${P.pub.at ? `<p>${k === "study" ? "This deck is <b>shared for Study</b>. Players with the link are offered the new version." : "This deck is <b>ranked</b>."} To change that, take it down on the Online page first.</p>`
      : `<div class="field"><b>What is it for?</b><label class="pick"><input type="radio" name="kd" value="ranked" ${k === "ranked" ? "checked" : ""}><span>Ranked play<br><span class="soft small">Answers stay on the server. A card is only shown when a player gets it in a ranked round.</span></span></label>
        <label class="pick"><input type="radio" name="kd" value="study" ${k === "study" ? "checked" : ""}><span>Study, with a link<br><span class="soft small">Anyone with the link gets every card with its answer, and can pass it on. A deck shared this way can't be ranked.</span></span></label></div>`}
      ${P.pub.was && k !== "study" ? `<div class="note red">This deck was shared for Study before. Whoever added it then still has its answers, so ranked rounds on it won't be fair.</div>` : ""}
      <label class="field" style="max-width:360px">Subject<input type="text" id="sj" list="sl" maxlength="40" value="${esc(view.subject)}" placeholder="Heat Transfer"><datalist id="sl">${P.subjects.map(x => `<option value="${esc(x)}">`).join("")}</datalist><span class="soft small">Players are ranked by subject. Use the same words for decks that belong together.</span></label>
      <div><b>Sent to ${esc(P.url)}:</b> the deck's name, its subject and ${plural(s.cards.length, "card")}. For each card, the text below, its difficulty, the time it should take and the name of its source and page.${P.send.author ? " Also which player sent the deck." : ""}</div>
      <div><b>Stays on this computer:</b> ${out.length ? out.join(", ") + ", " : ""}your files, the text and pictures of their pages, the quoted passages and your scores.${l.quoting ? ` The explanation of ${plural(l.quoting, "card")} is left out because it repeats a passage word for word.` : ""}</div>
      <div class="row"><button class="btn main" id="yes" ${s.cards.length && k ? "" : "disabled"}>${verb}</button><button class="btn" id="no">Cancel</button></div></div>
    <div class="sheet lines">${s.cards.map((c, i) => `<div class="stack tight" id="pc${i}"><div class="q">${i + 1}. ${rich(c.question)}</div>${c.choices.length ? `<ul class="choices small">${c.choices.map(x => `<li class="${x === c.answer ? "ok" : ""}">${rich(x)}${x === c.answer ? " (right answer)" : ""}</li>`).join("")}</ul>` : `<div class="ok q">${rich(shown(c))}</div>`}
      ${c.accept.length && c.type === "id" ? `<div class="small">Also accepted: ${c.accept.map(rich).join(", ")}</div>` : ""}${c.explanation ? `<div class="small">${rich(c.explanation)}</div>` : ""}${noteBox(c)}
      ${k === "study" ? "" : `${doubtsOf(c).map(x => `<div class="red small">${DOUBT[x]}</div>`).join("")}${c.type === "id" ? `<div class="row small" style="flex-wrap:nowrap"><input type="text" data-try="${i}" autocomplete="off" spellcheck="false" aria-label="Try an answer to card ${i + 1}" placeholder="Try what a player might type" style="max-width:320px"><span data-said="${i}" role="status"></span></div>` : ""}`}
      <div class="soft small">${TYPES[c.type]}${c.topic ? ", " + esc(c.topic) : ""}, difficulty ${c.difficulty}, ${Math.round(c.base + c.extra)} s. ${esc(c.source)}</div></div>`).join("")}</div>
    <details><summary>The same as raw data</summary><pre class="sheet small" style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:50vh;overflow:auto">${esc(JSON.stringify(s, null, 1))}</pre></details></div>`;
  on("#no", "click", () => openDeck(view.id));
  on("[data-try]", "input", (_, x) => { const c = s.cards[+x.dataset.try], t = x.value.trim(), r = t ? marker.mark.mark(c, t) : null, o = $(`[data-said="${x.dataset.try}"]`); o.className = r?.ok ? "ok" : r?.again ? "soft" : "red"; o.textContent = !r ? "" : r.again ? marker.mark.AGAIN[r.again] : r.ok ? "Right" : "Wrong"; });
  on("#sj", "input", e => { view.subject = e.target.value; });
  on("[name=kd]", "change", e => { view.kind = e.target.value; view.keep = true; draw(); });
  on("#yes", "click", async (_, b) => {
    const subject = view.subject.trim().replace(/\s+/g, " ");
    if (!subject) { $("#sj").focus(); return toast("Choose a subject first."); }
    b.disabled = true;
    try {
      if (subject !== P.send.subject) { const cards = JSON.stringify(P.send.cards), p = await api(`decks/${view.id}/preview`, "POST", {subject}); const same = JSON.stringify(p.send.cards) === cards; P = p; if (!same) { view.keep = true; draw(); return toast("The deck changed. Look at the new preview first."); } }
      const r = await api(`decks/${view.id}/publish`, "POST", {subject, hash: P.send.hash, kind: k});
      await openDeck(view.id); if (!r.link) return toast(`Published ${plural(r.cards, "card")}.`);
      dialog(`<div class="stack"><h2>${k === "study" ? "Shared" : "Published"} ${plural(r.cards, "card")}</h2><p>${k === "study" ? "Send this link to whoever should get the deck." : "Send this link to players, so that the deck shows in their Ranked list."} On an iPhone they paste it in the app, under Add a deck.</p><p style="font:600 17px/1.5 Consolas,monospace;user-select:all;overflow-wrap:anywhere">${esc(r.link)}</p><div class="row"><button class="btn main" id="cl">Copy link</button><button class="btn" data-close>Done</button></div></div>`,
        d => on("#cl", "click", async () => { await copy(r.link); toast("Link copied."); }, d));
    } finally { if (b.isConnected) b.disabled = false; }
  });
}

// ---------- start ----------
go(async () => { await refresh(); if (!S.settings.setup_done && !S.decks.length) await openStart(); else if (S.decks.length) await openDeck(S.decks[0].id); else draw(); })().then(() => setTimeout(poll, 900));
