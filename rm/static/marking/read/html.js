// Turns the HTML of a card into a small list of text and plain formatting. Everything else is dropped: scripts, styles, links, forms, frames and
// anything from the internet. The page builds its own elements from this list and never shows HTML from a deck.
//   "text"   {t:"b", c:[…]}   {t:"math", x:"LaTeX", d:true}   {t:"img", n:"name of the picture in the deck"}
export const INLINE = new Set(["b", "i", "u", "s", "sub", "sup", "code", "small", "mark", "cloze"]), BLOCK = new Set(["div", "ul", "ol", "li", "table", "tr", "td", "th", "pre", "hint", "h"]), EMPTY = new Set(["br", "hr"]);
const SAME = { strong: "b", em: "i", ins: "u", del: "s", strike: "s", kbd: "code", samp: "code", tt: "code", p: "div", blockquote: "div", section: "div", article: "div", center: "div", dl: "div", dt: "div", dd: "div", figure: "div", figcaption: "div",
  h1: "h", h2: "h", h3: "h", h4: "h", h5: "h", h6: "h" };
const RAW = new Set(["script", "style", "textarea", "title", "xmp", "noscript", "noembed", "noframes", "iframe"]), GONE = new Set(["svg", "math", "template", "object", "select", "button", "canvas", "audio", "video", "head"]);
const NAMED = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: "\u00a0", ndash: "–", mdash: "—", hellip: "…", lsquo: "‘", rsquo: "’", ldquo: "“", rdquo: "”", bull: "•", middot: "·", deg: "°", plusmn: "±", times: "×", divide: "÷", minus: "−", frac12: "½", frac14: "¼", frac34: "¾",
  sup1: "¹", sup2: "²", sup3: "³", micro: "µ", rarr: "→", larr: "←", harr: "↔", uarr: "↑", darr: "↓", rArr: "⇒", hArr: "⇔", le: "≤", ge: "≥", ne: "≠", asymp: "≈", cong: "≅", equiv: "≡", prop: "∝", infin: "∞", radic: "√", sum: "∑", prod: "∏", int: "∫", part: "∂", nabla: "∇", isin: "∈", copy: "©", reg: "®",
  trade: "™", eacute: "é", ntilde: "ñ", Ntilde: "Ñ", uuml: "ü", ouml: "ö", auml: "ä", aring: "å", Aring: "Å", szlig: "ß", oslash: "ø", thinsp: "\u2009", ensp: "\u2002", emsp: "\u2003", zwnj: "", zwj: "", shy: "" };
"alpha:α beta:β gamma:γ delta:δ epsilon:ε zeta:ζ eta:η theta:θ iota:ι kappa:κ lambda:λ mu:μ nu:ν xi:ξ pi:π rho:ρ sigma:σ tau:τ upsilon:υ phi:φ chi:χ psi:ψ omega:ω Gamma:Γ Delta:Δ Theta:Θ Lambda:Λ Xi:Ξ Pi:Π Sigma:Σ Phi:Φ Psi:Ψ Omega:Ω".split(" ").forEach(x => { NAMED[x.split(":")[0]] = x.split(":")[1]; });

export const entities = s => s.replace(/&(?:#(\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|([A-Za-z][A-Za-z0-9]{1,9}));?/g, (all, d, x, name) => {
  if (name) return Object.hasOwn(NAMED, name) ? NAMED[name] : all;
  const n = d ? +d : parseInt(x, 16);
  return n > 0 && n <= 0x10ffff && !(n >= 0xd800 && n < 0xe000) ? String.fromCodePoint(n) : "";
});
const clear = s => entities(s.replace(/<br\s*\/?>/gi, " ").replace(/<\/?[A-Za-z][^<>]*>/g, "")).replace(/\u00a0/g, " ").trim();

const OPEN = "\ue000", CLOSE = "\ue001";              // stand in for an equation while the rest is read
/** Takes the equations out first, because they may hold signs that look like tags. */
function equations(s, kept) {
  s = s.replace(/[\ue000\ue001]/g, "");
  for (const [from, to, big, fix] of [["\\(", "\\)", false], ["\\[", "\\]", true], ["[$$]", "[/$$]", true], ["[$]", "[/$]", false], ["[latex]", "[/latex]", false, x => x.replace(/^\s*(\${1,2})([^]*)\1\s*$/, "$2")]]) {
    let at = 0, out = "";
    for (;;) {
      const i = s.indexOf(from, at), j = i < 0 ? -1 : s.indexOf(to, i + from.length);
      if (j < 0) break;
      const tex = clear(s.slice(i + from.length, j));
      out += s.slice(at, i) + OPEN + (kept.push({ t: "math", x: (fix ? fix(tex) : tex).slice(0, 4000), d: big }) - 1) + CLOSE;
      at = j + to.length;
    }
    s = out + s.slice(at);
  }
  return s;
}

/** Finds the end of a tag that starts at i, minding quoted values. */
function tag(s, i) {
  let j = i + 1, q = "";
  for (; j < s.length; j++) {
    const c = s[j];
    if (q) { if (c === q) q = ""; } else if (c === ">") break; else if ((c === '"' || c === "'") && s[j - 1] === "=") q = c;
  }
  if (j >= s.length) { j = s.indexOf(">", i); if (j < 0) return null; }                  // a quote that never closes
  return { end: j + 1, body: s.slice(i + 1, j) };
}
const attribute = (body, name) => { const m = new RegExp(`\\s${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)'|([^\\s"'>]+))`, "i").exec(body); return m ? entities(m[1] ?? m[2] ?? m[3] ?? "") : ""; };

const MOST = 20000, DEEP = 40;
/** @param drop called with the kind of thing that was left out: "script" or "sound" */
export function read(html, drop = () => {}) {
  const kept = [], s = equations(String(html ?? "").slice(0, 400000), kept).replace(/\[sound:[^\]]*\]/g, () => { drop("sound"); return ""; }), low = s.toLowerCase();
  const top = { t: "", c: [] }, stack = [top];
  let i = 0, n = 0;
  const here = () => stack[stack.length - 1];
  const say = x => {
    if (!stack.some(e => e.t === "pre")) x = x.replace(/[ \t\r\n\f]+/g, " ");
    x = entities(x);
    let at = 0;
    const put = y => { if (!y) return; const c = here().c; if (typeof c[c.length - 1] === "string") c[c.length - 1] += y; else { c.push(y); n++; } };
    for (const m of x.matchAll(/\ue000(\d+)\ue001/g)) { put(x.slice(at, m.index)); if (kept[m[1]]) { here().c.push(kept[m[1]]); n++; } at = m.index + m[0].length; }
    put(x.slice(at));
  };
  const close = (t, stop) => { for (let k = stack.length - 1; k > 0; k--) { if (stack[k].t === t) { stack.length = k; return; } if (stop.includes(stack[k].t)) return; } };
  while (i < s.length && n < MOST) {
    const j = s.indexOf("<", i);
    if (j < 0) { say(s.slice(i)); break; }
    if (j > i) say(s.slice(i, j));
    if (s.startsWith("<!--", j)) { const e = s.indexOf("-->", j + 4); if (e < 0) break; i = e + 3; continue; }
    if (!/^<[/!?]?[A-Za-z?]/.test(s.slice(j, j + 3))) { say("<"); i = j + 1; continue; }
    const g = tag(s, j);
    if (!g) { say(s.slice(j)); break; }
    i = g.end;
    const m = /^(\/?)([A-Za-z][\w:-]*)/.exec(g.body);
    if (!m) continue;
    const end = !!m[1], given = m[2].toLowerCase();
    if (!end && (RAW.has(given) || GONE.has(given))) {
      if (given === "script" || given === "iframe") drop("script");
      if (given === "audio" || given === "video") drop("sound");
      if (/\/\s*$/.test(g.body) && !RAW.has(given)) continue;
      const e = low.indexOf("</" + given, i);
      if (e < 0) break;
      const f = s.indexOf(">", e); i = f < 0 ? s.length : f + 1;
      continue;
    }
    if (given === "anki-mathjax" && !end) {
      const e = low.indexOf("</anki-mathjax", i);
      if (e < 0) break;
      here().c.push({ t: "math", x: clear(s.slice(i, e)).slice(0, 4000), d: /^(true|1)$/i.test(attribute(g.body, "block")) }); n++;
      const f = s.indexOf(">", e); i = f < 0 ? s.length : f + 1;
      continue;
    }
    if (given === "img" && !end) { const name = attribute(g.body, "src"); if (name && !/^[a-z][a-z0-9+.-]*:|^\/\//i.test(name)) { here().c.push({ t: "img", n: safe(name) }); n++; } else if (name) drop("web"); continue; }
    let t = Object.hasOwn(SAME, given) ? SAME[given] : given;
    if (t === "span" || t === "font") {
      const style = attribute(g.body, "style");
      t = end ? "span" : /\bcloze\b/.test(attribute(g.body, "class")) ? "cloze" : /font-weight\s*:\s*(bold|[6-9]00)/i.test(style) ? "b" : /font-style\s*:\s*italic/i.test(style) ? "i" : /vertical-align\s*:\s*sub/i.test(style) ? "sub" : /vertical-align\s*:\s*super/i.test(style) ? "sup" : "span";
      if (end) { for (let k = stack.length - 1; k > 0; k--) if (stack[k].span) { stack.length = k; break; } else if (BLOCK.has(stack[k].t)) break; continue; }
      if (stack.length < DEEP) { const e = { t, c: [], span: true }; here().c.push(e); stack.push(e); n++; }
      continue;
    }
    if (EMPTY.has(t)) { if (!end) { here().c.push({ t }); n++; } continue; }
    if (!INLINE.has(t) && !BLOCK.has(t)) continue;
    if (end) { close(t, t === "li" || t === "td" || t === "th" || t === "tr" ? ["table", "ul", "ol"] : INLINE.has(t) ? ["td", "th", "li"] : []); continue; }
    if (t === "li") close("li", ["ul", "ol"]);
    if (t === "td" || t === "th") { close("td", ["tr", "table"]); close("th", ["tr", "table"]); }
    if (t === "tr") close("tr", ["table"]);
    if (stack.length < DEEP) { const e = { t, c: [] }; here().c.push(e); stack.push(e); n++; }
  }
  return trim(tidy(top.c));
}
const safe = n => { try { return decodeURIComponent(n).slice(0, 300); } catch { return n.slice(0, 300); } };
/** Spans that carry no formatting disappear, and so do elements with nothing in them. */
function tidy(list) {
  const out = [];
  for (const x of list) {
    if (typeof x === "string") { if (typeof out[out.length - 1] === "string") out[out.length - 1] += x; else if (x) out.push(x); continue; }
    if (!x.c) { out.push(x); continue; }
    const c = tidy(x.c);
    if (x.t === "span") { for (const y of c) if (typeof y === "string" && typeof out[out.length - 1] === "string") out[out.length - 1] += y; else out.push(y); }
    else if (c.length || x.t === "td" || x.t === "th") out.push({ t: x.t, c });
  }
  return out;
}
const blank = x => typeof x === "string" ? !x.trim() : x.t === "br" || (x.t === "div" && x.c.every(blank));
export function trim(list) {
  let a = 0, b = list.length;
  while (a < b && blank(list[a])) a++;
  while (b > a && blank(list[b - 1])) b--;
  const out = list.slice(a, b), z = out.length - 1;
  if (typeof out[0] === "string") out[0] = out[0].replace(/^[ \t\r\n]+/, "");
  if (typeof out[z] === "string") out[z] = out[z].replace(/[ \t\r\n]+$/, "");
  return out;
}
/** The words of a list, for searching and for recognising a card. */
export const words = list => typeof list === "string" ? list : list.map(x => typeof x === "string" ? x : x.t === "math" ? `$${x.x}$` : x.t === "img" ? "[picture]" : x.c ? words(x.c) + (BLOCK.has(x.t) ? " " : "") : " ").join("");
export const pictures = (list, out = new Set()) => { if (typeof list !== "string") for (const x of list) if (x.t === "img") out.add(x.n); else if (x.c) pictures(x.c, out); return out; };
