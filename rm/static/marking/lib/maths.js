// Reads an equation, in LaTeX or as people type it, and compares two of them by what they say, not by how they are written: the symbols get
// made-up values, and two forms are the same if they always come out equal. The same idea as rm/algebra.py in the Windows app.
// Nothing here runs text as code. What can't be read is never called equal: the caller asks for it again.
const GREEK = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon phi chi psi omega".split(" ");
const LETTERS = Object.fromEntries("α:alpha β:beta γ:gamma δ:delta ε:epsilon ϵ:epsilon ζ:zeta η:eta θ:theta ϑ:theta ι:iota κ:kappa λ:lambda μ:mu µ:mu ν:nu ξ:xi π:pi ρ:rho ϱ:rho σ:sigma τ:tau υ:upsilon φ:phi ϕ:phi χ:chi ψ:psi ω:omega Γ:Gamma Δ:Delta ∆:Delta Θ:Theta Λ:Lambda Ξ:Xi Π:Pi Σ:Sigma Φ:Phi Ψ:Psi Ω:Omega".split(" ").map(x => x.split(":")));
const SIGNS = { "−": "-", "–": "-", "—": "-", "·": "*", "⋅": "*", "×": "*", "∙": "*", "•": "*", "÷": "/", "⁄": "/", "∂": "\\partial ", "∇": "\\nabla ", "∞": "\\infty ", "√": "\\sqrt ", "∫": "\\int ", "∑": "\\sum ", "≤": "\\le ", "≥": "\\ge ", "≈": "=", "≅": "=", "≡": "=", "≠": "\\ne ", "∝": "\\propto ", "′": "'", "’": "'", "½": "(1/2)", "¼": "(1/4)", "¾": "(3/4)", "°": "\\circ " };
const UP = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", DOWN = "₀₁₂₃₄₅₆₇₈₉₊₋", PLAIN = "0123456789+-", LOW = { "ₐ": "a", "ₑ": "e", "ₕ": "h", "ᵢ": "i", "ⱼ": "j", "ₖ": "k", "ₗ": "l", "ₘ": "m", "ₙ": "n", "ₒ": "o", "ₚ": "p", "ᵣ": "r", "ₛ": "s", "ₜ": "t", "ᵤ": "u", "ᵥ": "v", "ₓ": "x" };
const FUNCS = { ln: Math.log, log: Math.log10, exp: Math.exp, sin: Math.sin, cos: Math.cos, tan: Math.tan, sinh: Math.sinh, cosh: Math.cosh, tanh: Math.tanh, cot: x => 1 / Math.tan(x), sec: x => 1 / Math.cos(x), csc: x => 1 / Math.sin(x), coth: x => 1 / Math.tanh(x), arcsin: Math.asin, arccos: Math.acos, arctan: Math.atan, erf: null, erfc: null };
const NAMES = Object.keys(FUNCS).sort((a, b) => b.length - a.length);
const NAMED = "Bi Fo Nu Re Pr Gr Ra Sc Sh St Pe We Fr Ma Le Da Eu NTU HTU".split(" ");                 // one symbol, although it has two letters
const DROP = new Set("left right big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr displaystyle textstyle limits nolimits quad qquad boxed space mathbf boldsymbol mathit mathcal vec , ; : !".split(" ")), DECOR = { bar: "bar", overline: "bar", dot: "dot", ddot: "ddot", hat: "hat", widehat: "hat", tilde: "tilde", widetilde: "tilde" };
const RELS = { "=": "=", "<": "<", ">": ">", "\\le": "≤", "\\leq": "≤", "\\ge": "≥", "\\geq": "≥", "\\ne": "≠", "\\neq": "≠", "\\approx": "=", "\\equiv": "=", "\\cong": "=", "\\propto": "∝", "\\sim": "∝" };
const POINTS = new Set("x y z r t s X Y R tau theta xi eta".split(" ")), VALUED = new Set("T Y C c u v V P p y f g F G q Q theta Theta phi rho psi N n".split(" "));       // T(x): the value of T at x, not T times x
const LONGEST = 1200, DEEP = 40;

export class Unreadable extends Error {}
const no = () => { throw new Unreadable(); };
const sub = s => s.replace(/\\infty|\\infinity|infinity|infty/g, "inf").replace(/\\(?:text|mathrm|rm)\b/g, "").replace(/[\\{}\s,_()]/g, "");
/** How a symbol is typed without a subscript or a decoration: T_s is Ts. */
const flat = n => n.replace(/^(bar|dot|ddot|hat|tilde) (.+?)(_.*)?$/, "$2$3").replace(/_/g, "");

function tidy(s) {
  s = String(s ?? "").replace(/\$/g, " ").replace(/\*\*/g, "^");
  s = s.replace(/[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+/g, x => "^{" + [...x].map(c => PLAIN[UP.indexOf(c)]).join("") + "}").replace(/[₀-₉₊₋ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ]+/g, x => "_{" + [...x].map(c => LOW[c] ?? PLAIN[DOWN.indexOf(c)]).join("") + "}");
  s = [...s.normalize("NFC")].map(c => LETTERS[c] ? "\\" + LETTERS[c] + " " : SIGNS[c] ?? c).join("");
  s = s.replace(/<=|=</g, "\\le ").replace(/>=/g, "\\ge ").replace(/!=/g, "\\ne ").replace(/\\(?:cdot|times|ast)(?![A-Za-z])/g, "*").replace(/\\div(?![A-Za-z])/g, "/").replace(/\\(?:cdots|ldots|dots)(?![A-Za-z])|\.{3,}|…/g, "\\dots ").replace(/\\var(epsilon|phi|theta|rho|pi|sigma)/g, "\\$1");
  return s.replace(/\\tag\*?\s*\{[^{}]*\}/g, " ").replace(/(\d),(?=\d{3}(?!\d))/g, "$1").replace(/[.;,]\s*$/, "");
}

/** Splits a run of letters as it was typed, such as kA, Ts, dT or sqrt, with the names the card uses. */
function letters(run, names) {
  const out = [];
  for (let i = 0; i < run.length;) {
    const rest = run.slice(i), low = rest.toLowerCase(), known = names.find(n => rest.startsWith(n.flat)); let m;
    if (known) { if (known.d) out.push({ k: "d" }); out.push({ k: "s", v: known.name }); m = known.flat; }
    else if (names.named && (m = NAMED.find(n => rest.startsWith(n)))) out.push({ k: "s", v: m });
    else if (low.startsWith("sqrt")) { out.push({ k: "sqrt" }); m = "sqrt"; }
    else if ((m = NAMES.find(n => low.startsWith(n)))) out.push({ k: "f", v: m });
    else if ((m = /^(?:infinity|infty|inf)/.exec(low)?.[0])) out.push({ k: "s", v: "inf" });
    else if (low.startsWith("delta") && (rest.length > 5 || names.delta)) { out.push({ k: "D" }); m = "delta"; }
    else if ((m = GREEK.find(g => low.startsWith(g) && (g.length > 2 || g === "pi" || low === g)))) out.push(m === "pi" && rest[0] === "p" ? { k: "n", v: Math.PI } : { k: "s", v: /^[A-Z]/.test(rest) ? m[0].toUpperCase() + m.slice(1) : m });
    else { m = rest[0]; out.push({ k: "l", v: m }); }
    i += m.length;
  }
  return out;
}
function tokens(src, names) {
  const s = tidy(src), out = [];
  if (s.length > LONGEST) no();
  const re = /\\(?:text|mathrm|operatorname|textbf|rm)\s*\{([^{}]*)\}|\\([A-Za-z]+)|\\(.)|(\d+(?:\.\d+)?|\.\d+)(?:[eE]([-+]?\d+)(?![A-Za-z]))?|([A-Za-z]+)|(\S)/g;
  for (let m; (m = re.exec(s));) {
    if (m[1] !== undefined) {
      const w = m[1].trim();
      if (FUNCS[w] !== undefined) out.push({ k: "f", v: w }); else if (/^[A-Za-z]{2,3}$/.test(w) && names.named) out.push({ k: "s", v: w }); else if (/^[A-Za-z]{1,3}$/.test(w)) out.push({ k: "w", v: w }); else if (w) out.push({ k: "s", v: "w:" + w.toLowerCase().replace(/[^a-z0-9]+/g, "") });
    } else if (m[2]) {
      const w = m[2];
      if (DROP.has(w)) { if (w === "left" || w === "right") { if (s[m.index + m[0].length] === ".") out.push({ k: "skip" }); } }
      else if (RELS["\\" + w]) out.push({ k: "r", v: RELS["\\" + w] });
      else if (/^[dt]?frac$/.test(w)) out.push({ k: "frac" }); else if (w === "sqrt") out.push({ k: "sqrt" }); else if (FUNCS[w] !== undefined) out.push({ k: "f", v: w });
      else if (w === "partial") out.push({ k: "d", n: "1", p: true }); else if (w === "infty") out.push({ k: "s", v: "inf" }); else if (w === "pi") out.push({ k: "n", v: Math.PI }); else if (w === "Delta") out.push({ k: "D" });
      else if (w === "nabla") out.push({ k: "op", v: "nabla" }); else if (w === "dots") out.push({ k: "s", v: "dots" }); else if (DECOR[w]) out.push({ k: "deco", v: DECOR[w] }); else if (/^(int|sum|prod|lim|oint|iint)$/.test(w)) out.push({ k: "big", v: w });
      else if (w === "circ") out.push({ k: "s", v: "degree" }); else if (w === "prime") out.push({ k: "'" }); else if (GREEK.includes(w.toLowerCase())) out.push({ k: "s", v: w }); else no();
    } else if (m[3] !== undefined) { if (m[3] === "%") out.push({ k: "*" }, { k: "n", v: 0.01 }); else if (m[3] === "{") out.push({ k: "(", v: "{" }); else if (m[3] === "}") out.push({ k: ")", v: "}" }); else if (m[3] === "|") out.push({ k: "|" }); else if (!/[,;:! ]/.test(m[3])) no(); }
    else if (m[4] !== undefined) out.push({ k: "n", v: parseFloat(m[4]) * 10 ** +(m[5] || 0), raw: m[4], exact: /^\d+$/.test(m[4]) });
    else if (m[6] !== undefined) {
      const end = /^\d+/.exec(s.slice(re.lastIndex))?.[0], full = end && out.at(-1)?.k !== "_" && names.numbered.find(n => (m[6] + end).endsWith(n.flat));         // Ts1 for T_{s1}
      if (full) { const head = (m[6] + end).slice(0, -full.flat.length); if (head) out.push(...letters(head, names)); out.push({ k: "s", v: full.name }); re.lastIndex += end.length; }
      else out.push(...letters(m[6], out.at(-1)?.k === "_" ? [] : names).map((t, i) => i ? t : { ...t, run: m[6] }));
    }
    else {
      const c = m[7];
      if ("([".includes(c)) out.push({ k: "(", v: c }); else if (")]".includes(c)) out.push({ k: ")", v: c }); else if (c === "{") out.push({ k: "(", v: "{" }); else if (c === "}") out.push({ k: ")", v: "}" });
      else if (RELS[c]) out.push({ k: "r", v: RELS[c] }); else if ("+-*/^_|',!".includes(c)) out.push({ k: c }); else if (c === "%") out.push({ k: "*" }, { k: "n", v: 0.01 }); else no();
    }
  }
  return out.filter(t => t.k !== "skip");
}

// Trees: ["n", number, was it typed with decimals] ["s", name] ["+", …] ["*", …] ["/", a, b] ["^", a, b] ["-", a] ["f", name, a] ["o", name, …] for what is only compared with itself
class Reader {
  constructor(src, names, o) {
    this.src = tidy(src); this.t = tokens(src, names); this.names = names; this.o = o; this.i = 0; this.deep = 0;
    // d is a differential in dT/dx, and a symbol such as a diameter in L/d
    const j = this.t.map(t => t.k === "l" ? t.v : t.k === "s" ? "S" : t.k === "d" ? "d" : t.k).join(" ").replace(/\( /g, "").replace(/ \)/g, "");
    this.d = /frac d (\^ n )?[A-Za-z]?.*? d [A-Za-z]|(^|[^A-Za-z])d (\^ n )?[A-Za-z]( _ \S+)* \/ d [A-Za-z]|d (\^ n )?\/ d [A-Za-z]|big/.test(j);
    this.parts = this.chain(); if (this.i < this.t.length) no();
  }
  at(k = 0) { return this.t[this.i + k]?.k ?? ""; }
  tok(k = 0) { return this.t[this.i + k]; }
  into(f) { if (++this.deep > DEEP) no(); const x = f(); this.deep--; return x; }
  chain() { const out = [["", this.sum()]]; while (this.at() === "r") { const r = this.tok().v; this.i++; out.push([r, this.sum()]); } return out; }
  sum() {
    return this.into(() => {
      const out = []; let sign = 1, first = true;
      for (;;) {
        let some = first; while (this.at() === "+" || this.at() === "-") { if (this.at() === "-") sign = -sign; this.i++; some = true; }
        if (!some) break;
        const x = this.product(); out.push(sign > 0 ? x : ["-", x]); sign = 1; first = false;
      }
      return out.length === 1 ? out[0] : ["+", ...out];
    });
  }
  stop() { const k = this.at(); return !k || "+-),|r".includes(k); }
  /** Things written next to each other without a sign between them: kA, 2(x+1). */
  next() { const k = this.at(); return !this.stop() && k !== "*" && k !== "/"; }
  product() {
    let out = [this.signed()];
    while (!this.stop()) {
      if (this.at() === "*") { this.i++; out.push(this.signed()); }
      else if (this.at() === "/") {
        this.i++; let b = this.signed();
        if (!this.o.wide && this.next() && !(b[0] === "n" && out.every(x => x[0] === "n"))) this.narrow = true;
        if (this.o.wide) { const l = [b]; while (this.next()) l.push(this.power()); if (l.length > 1) b = ["*", ...l]; }                         // L/kA as people mean it: everything after the slash
        const small = x => (x[0] === "^" ? x[1] : x)[0] === "s" && /^d\d/.test((x[0] === "^" ? x[1] : x)[1]);
        if (out.length > 1 && small(out.at(-1)) && small(b)) { out.push(["/", out.pop(), b]); continue; }                       // k A dT/dx
        const a = out.length > 1 ? ["*", ...out] : out[0];
        if (a[0] === "op" || (a[0] === "*" && a.at(-1)[0] === "op")) no();
        out = [["/", a, b]];
      } else {
        const x = this.power(), l = out.at(-1);
        out.push(x);
        if (l[0] === "op") { out.splice(-2, 2); const rest = [x]; while (!this.stop() && this.at() !== "/") { if (this.at() === "*") this.i++; rest.push(this.power()); } out.push(["o", l[1], rest.length > 1 ? ["*", ...rest] : rest[0]]); }      // d/dx acts on what follows it
      }
    }
    if (out.some(x => x[0] === "op")) no();
    return out.length === 1 ? out[0] : ["*", ...out];
  }
  signed() { let s = 1; while (this.at() === "-" || this.at() === "+") { if (this.at() === "-") s = -s; this.i++; } const x = this.power(); return s < 0 ? ["-", x] : x; }
  power() {
    let x = this.base();
    for (;;) {
      if (this.at() === "^") {
        this.i++;
        if (x[0] === "op") { const n = this.group(); if (n[0] !== "n") no(); x = ["op", x[1] + n[1]]; continue; }
        const b = this.exponent(); if (b[0] === "s" && b[1] === "degree") { x = ["*", x, b]; continue; }
        x = x[0] === "s" && x[1] === "e" ? ["f", "exp", b] : ["^", x, b];
      } else if (this.at() === "_") { this.i++; x = x[0] === "s" && !x[1].includes("_") ? ["s", x[1] + "_" + this.name()] : ["*", x, ["s", "at:" + this.name()]]; }
      else if (this.at() === "|" && this.at(1) === "_") { this.i += 2; x = ["*", x, ["s", "at:" + this.name()]]; }
      else if (this.at() === "'") { this.i++; x = x[0] === "s" ? ["s", x[1] + "'"] : no(); }
      else if (this.at() === "!") { this.i++; x = ["o", "!", x]; }
      else return x;
    }
  }
  exponent() {
    let s = 1; while (this.at() === "-" || this.at() === "+") { if (this.at() === "-") s = -s; this.i++; }
    let b = this.group();
    if (this.o.loose) { const l = [b]; while (this.next() && "ls".includes(this.at())) l.push(this.group()); if (l.length > 1) b = ["*", ...l]; }                  // e^-kt as people mean it
    return s < 0 ? ["-", b] : b;
  }
  /** What belongs to ^, \frac or \sqrt: a group in brackets, or one thing. */
  group() { if (this.at() === "(") return this.inside(); return this.base(); }
  inside() {
    const o = this.tok().v; this.i++; let x = this.sum();
    while (this.at() === ",") { this.i++; x = ["o", "list", x, this.sum()]; }
    if (this.at() !== ")" || (o === "{") !== (this.tok().v === "}")) no();
    this.i++; return x;
  }
  /** A subscript, as text. */
  name() {
    const t = this.tok(); if (!t) no();
    if (t.k === "(") { let n = 0, s = ""; do { const u = this.tok(); if (!u) no(); if (u.k === "(") n++; else if (u.k === ")") n--; else s += u.k === "f" ? u.v : u.k === "D" ? "Delta" : u.k === "d" ? "d" : u.raw ?? u.v ?? (u.k === "sqrt" ? "sqrt" : u.k === "'" ? "'" : u.k); this.i++; } while (n); return sub(s).replace(/^w:/, ""); }
    if (t.run) { const n = t.run, l = letters(n, []).length; this.i += this.o.latex ? 1 : l; return this.o.latex ? sub(n[0]) : sub(n); }
    this.i++; return sub(String(t.raw ?? t.v ?? no())).replace(/^w:/, "");
  }
  symbol(n, pre = "") {
    let s = "";
    while (this.at() === "_" || (this.at() === "^" && (this.at(1) === "*" || this.at(1) === "'"))) { if (this.at() === "_") { this.i++; s += this.name(); } else { this.i += 2; s += "*"; } }
    if (!s && this.at() === "s" && this.tok().v === "inf") { s = "inf"; this.i++; }                                                            // T∞
    if (!s && /^[A-Za-z]$/.test(n) && this.tok()?.raw && this.tok().exact && this.i && /[A-Za-z]\d/.test(this.src) && this.src.includes(n + this.tok().raw)) { s = this.tok().raw; this.i++; }                // T1
    while (this.at() === "'") { this.i++; s += "'"; }
    if (this.at() === "(" && VALUED.has(n) && this.tok().v !== "{") {
      let k = 1, seen = 0; while (this.tok(k) && ((["l", "s"].includes(this.at(k)) && POINTS.has(this.tok(k).v) && this.tok(k).v !== n) || this.at(k) === ",")) { if (this.at(k) !== ",") seen++; k++; }
      if (seen && this.at(k) === ")" && k === 2 * seen) this.i += k + 1;
    }
    return ["s", pre + n + (s ? "_" + s : "")];
  }
  base() {
    const t = this.tok(); if (!t) no();
    switch (t.k) {
      case "n": this.i++; return ["n", t.v, !t.exact && !!t.raw];
      case "(": return this.into(() => this.inside());
      case "|": { this.i++; const x = this.into(() => this.sum()); if (this.at() !== "|") no(); this.i++; return ["o", "abs", x]; }
      case "s": this.i++; return t.v.includes("_") || t.v.includes(" ") ? ["s", t.v] : this.symbol(t.v);
      case "w": { this.i++; const l = [...t.v]; const last = this.symbol(l.pop()); return l.length ? ["*", ...l.map(x => ["s", x]), last] : last; }
      case "l": if (t.v === "d" && this.d) return this.differential(); this.i++; if (t.v === "e" && this.at() === "^") return ["s", "e"]; return this.symbol(t.v);
      case "d": return this.differential();
      case "D": { this.i++; const u = this.tok(); if (u && (u.k === "l" || u.k === "s")) { const x = this.base(); return x[0] === "s" ? ["s", "Δ" + x[1]] : no(); } return ["s", "Delta"]; }
      case "op": { this.i++; return ["op", t.v]; }
      case "deco": { this.i++; const g = this.at() === "("; if (g) this.i++; const u = this.tok(); if (!u || !["l", "s", "D"].includes(u.k)) no(); const x = this.base(); if (x[0] !== "s") no(); if (g) { if (this.at() !== ")") no(); this.i++; } const y = this.symbol("", ""); return ["s", t.v + " " + x[1] + y[1]]; }
      case "sqrt": { this.i++; let n = ["n", 2]; if (this.at() === "(" && this.tok().v === "[") n = this.inside(); return ["^", this.into(() => this.group()), ["/", ["n", 1], n]]; }
      case "f": return this.into(() => this.func());
      case "frac": return this.into(() => this.fraction());
      case "big": { this.i++; let marks = ""; while (this.at() === "_" || this.at() === "^") { const k = this.at(); this.i++; marks += k + this.limits(); } return ["o", t.v + marks, this.into(() => this.product())]; }
    }
    no();
  }
  limits() { if (this.at() !== "(") return this.name(); let n = 0, s = ""; do { const u = this.tok(); if (!u) no(); if (u.k === "(") n++; else if (u.k === ")") n--; else s += u.v ?? u.k; this.i++; } while (n); return s; }
  func() {
    let name = this.tok().v, p = null; this.i++;
    if (this.at() === "_") { this.i++; name += "_" + this.name(); }
    if (this.at() === "^") { this.i++; p = this.exponent(); }
    let x;
    if (this.at() === "(") x = this.power(); else {
      const l = [this.signed()]; while (this.next() && this.at() !== "f" && this.at() !== "(") l.push(this.power());
      x = l.length > 1 ? ["*", ...l] : l[0];
      if (this.at() === "/" && this.at(1) !== "(" && this.o.wide) { this.i++; x = ["/", x, this.power()]; }                 // ln a/b
    }
    x = ["f", name, x]; return p ? ["^", x, p] : x;
  }
  bare(k) {                                            // d or d^2 with nothing after it: how many tokens, and its order
    const t = this.tok(k); if (!t || !(t.k === "d" || (t.k === "l" && t.v === "d"))) return null;
    if (this.at(k + 1) !== "^") return [1, "1"];
    if (this.at(k + 2) === "n") return [3, this.tok(k + 2).raw];
    if (this.at(k + 2) === "(" && this.at(k + 3) === "n" && this.at(k + 4) === ")") return [5, this.tok(k + 3).raw];
    return null;
  }
  fraction() {
    this.i++;
    if (this.at() === "(") { const b = this.bare(1); if (b && this.at(1 + b[0]) === ")") { this.i += b[0] + 2; return ["op", `D${b[1]}|` + key(this.group())]; } }
    const t = this.tok(); if (t?.k === "n" && /^\d\d$/.test(t.raw || "")) { this.i++; return ["/", ["n", +t.raw[0]], ["n", +t.raw[1]]]; }                 // \\frac12
    const a = this.group(); return ["/", a, this.group()];
  }
  differential() {
    const b = this.bare(0) || no();
    if (this.at(b[0]) === "/") { this.i += b[0] + 1; const x = this.power(); return ["op", `D${b[1]}|` + key(x)]; }
    this.i += b[0]; const u = this.tok(); if (!u) no();
    if (u.k === "(") return ["o", "d" + b[1], this.inside()];
    if (!["l", "s", "D", "deco", "w"].includes(u.k)) no();
    const x = this.base(); return x[0] === "s" ? ["s", `d${b[1]}:${x[1]}`] : no();
  }
}

const rand = (name, trial) => { let h = 2166136261 ^ trial * 7919; for (let i = 0; i < name.length; i++) h = Math.imul(h ^ name.charCodeAt(i), 16777619); h ^= h >>> 15; h = Math.imul(h, 2246822507); h ^= h >>> 13; h = Math.imul(h, 3266489909); h ^= h >>> 16; return (0.55 + 1.7 * ((h >>> 0) / 4294967296)) * (trial % 4 === 3 ? 0.07 : 1); };       // now and then small numbers, so that e^(-75x) isn't lost
function value(n, trial, env) {
  switch (n[0]) {
    case "n": return n[1];
    case "s": return env && n[1] in env ? env[n[1]] : n[1] === "e" ? Math.E : rand(n[1], trial);
    case "+": { let s = 0; for (let i = 1; i < n.length; i++) s += value(n[i], trial, env); return s; }
    case "*": { let p = 1; for (let i = 1; i < n.length; i++) p *= value(n[i], trial, env); return p; }
    case "-": return -value(n[1], trial, env);
    case "/": return value(n[1], trial, env) / value(n[2], trial, env);
    case "^": { const a = value(n[1], trial, env), b = value(n[2], trial, env), o = 1 / b; return a < 0 && !Number.isInteger(b) && Math.abs(o - Math.round(o)) < 1e-12 && Math.round(o) % 2 ? -((-a) ** b) : a ** b; }
    case "f": { const [f, b] = n[1].split("_"), x = value(n[2], trial, env); if (b && f === "log") return Math.log(x) / Math.log(/^\d/.test(b) ? +b : rand("base" + b, trial)); return FUNCS[f] ? FUNCS[f](x) : rand(f + x.toPrecision(8), 7); }
    case "o": { let s = n[1]; for (let i = 2; i < n.length; i++) s += ";" + value(n[i], trial, env).toPrecision(8); return s.includes("NaN") ? NaN : rand(s, 7); }
  }
  return NaN;
}
const key = n => value(n, 101).toPrecision(7) + "," + value(n, 102).toPrecision(7);
function each(n, f) { f(n); for (let i = 1; i < n.length; i++) if (Array.isArray(n[i])) each(n[i], f); }
const symbolsIn = (...l) => { const s = new Set(); for (const n of l) each(n, x => { if (x[0] === "s" && x[1] !== "e" && x[1] !== "dots") s.add(x[1]); }); return s; };
const rounded = (...l) => { let r = false; for (const n of l) each(n, x => { if (x[0] === "n" && x[2]) r = true; }); return r; };
const setsEqual = (a, b) => a.size === b.size && [...a].every(x => b.has(x));

const TRIALS = 14, ENOUGH = 4;
function sameValue(a, b, tol = 1e-8) {
  let n = 0;
  for (let t = 1; t <= TRIALS && n < 6; t++) {
    const x = value(a, t), y = value(b, t), fx = Number.isFinite(x), fy = Number.isFinite(y);
    if (!fx || !fy) continue;
    if (Math.abs(x - y) > tol * Math.max(Math.abs(x), Math.abs(y), 1e-9)) return false;
    n++;
  }
  return n >= ENOUGH;
}
function root(f, v0) {
  let x0 = v0, x1 = v0 * 1.31 + 0.07, f0 = f(x0), f1 = f(x1);
  for (let i = 0; i < 40; i++) {
    if (!Number.isFinite(f0) || !Number.isFinite(f1) || f0 === f1) return f1 === 0 ? x1 : null;
    const x2 = x1 - f1 * (x1 - x0) / (f1 - f0); if (!Number.isFinite(x2) || Math.abs(x2) > 1e9) return null;
    if (Math.abs(x2 - x1) <= 1e-13 * Math.max(1, Math.abs(x2))) return x2;
    x0 = x1; f0 = f1; x1 = x2; f1 = f(x2);
  }
  return Math.abs(f1) < 1e-11 ? x1 : null;
}
/** Does the equation t hold wherever the equation s does? Each symbol in turn is worked out from s and tried in t. */
function follows(t, s, tol) {
  const vs = [...symbolsIn(...s)].sort((a, b) => a.length - b.length || (a < b ? -1 : 1)).slice(0, 6); let proven = 0;
  for (const v of vs) {
    let good = 0;
    for (let k = 1; k <= 8 && good < 3; k++) {
      const f = x => value(s[0], k, { [v]: x }) - value(s[1], k, { [v]: x }); let x = null;
      for (const from of [1, 0.3, 3]) { const y = root(f, rand(v, k) * from); if (y !== null && Math.abs(y) > 1e-9 && Math.abs(f(y)) <= 1e-8 * Math.abs(f(y * 1.13 + 0.11) - f(y))) { x = y; break; } }        // a real root, not a place where the curve is flat
      if (x === null) continue;
      const g = x => value(t[0], k, { [v]: x }) - value(t[1], k, { [v]: x }), a = g(x), b = g(x * 1.13 + 0.11), size = Math.max(Math.abs(value(t[0], k, { [v]: x })), Math.abs(value(t[1], k, { [v]: x })), 1e-6);
      if (!Number.isFinite(a) || !Number.isFinite(b) || Math.abs(a - b) < 1e-6 * size) continue;                                 // this symbol says nothing here
      if (Math.abs(a) > Math.max(1e-6 * Math.abs(a - b), tol * size)) return false;
      good++;
    }
    if (good >= 2) proven++;
  }
  return proven > 0;
}

/** How the card's symbols are typed: T_s as Ts, dT as one thing. */
function namesOf(l) {
  const out = [], numbered = [];
  for (const n of l) {
    const m = n.replace(/^d\d+:/, ""), f = flat(m);
    if (m !== n && /^[A-Za-z]+$/.test(f)) out.push({ flat: "d" + f, name: m, d: true });
    if (/^[A-Za-z]{2,}$/.test(f)) out.push({ flat: f, name: m }); else if (/^[A-Za-z]{2,}\d+$/.test(f)) numbered.push({ flat: f, name: m });
  }
  for (const n of l) { const m = /^(bar|dot|hat|tilde) (.+?)(_.*)?$/.exec(n); if (m && /^[A-Za-z]$/.test(m[2])) out.push({ flat: m[2] + m[1] + (m[3] || "").replace(/_/g, ""), name: n }); }                 // mdot
  out.sort((a, b) => b.flat.length - a.flat.length); out.numbered = numbered; out.delta = l.some(n => n.includes("Δ")); return out;
}
/** One reading of a text: [[relation, tree], …]. names: the symbols the card uses, so that Ts is known to be T_s. */
export function read(src, names = [], o = {}) {
  const l = namesOf(names); l.named = o.named !== false;
  try { const r = new Reader(src, l, { latex: /\\[A-Za-z]|[{}$]/.test(String(src)), wide: true, ...o }); return o.strict && r.narrow ? null : r.parts; } catch (e) { if (e instanceof Unreadable || e instanceof RangeError) return null; throw e; }
}
/** The ways a text can be meant. People leave out brackets in L/kA and e^-kt, so both readings of what they typed count.
 *  The card's own answer is read strictly: E/RT has RT below the line. */
function* readings(src, names, strict = false) {
  const seen = new Set(), text = tidy(src), braces = text.includes("{"), all = names.length ? [names, []] : [[]];
  // Another way to read it only matters where something can be read in two ways
  const wides = text.includes("/") || text.includes("frac") || strict ? [true, false] : [true], looses = strict ? [!braces] : text.includes("^") ? [true, false] : [true], nameds = NAMED.some(n => text.includes(n)) || /\\(?:text|mathrm)/.test(text) ? [true, false] : [true];
  for (const n of all) for (const named of nameds) for (const wide of wides) for (const loose of looses) { const p = read(src, n, { named, wide, loose, strict }); if (!p) continue; const k = JSON.stringify(p); if (!seen.has(k)) { seen.add(k); yield p; } }
}
export const symbols = parts => symbolsIn(...parts.map(p => p[1]));

const lone = n => n[0] === "s" ? n[1] : null;
/** The equations in a = b = c, as pairs. */
const pairs = p => { const out = []; for (let i = 1; i < p.length; i++) if (p[i][0] === "=") out.push([p[i - 1][1], p[i][1]]); return out; };
function sameParts(g, w, tol, isolated, named = false) {
  if (w.length === 1) {                                                        // an expression. "tau = RC" is fine for RC
    const x = g.length === 1 ? g[0][1] : g.length === 2 && g[1][0] === "=" && lone(g[0][1]) && !symbolsIn(w[0][1]).has(lone(g[0][1])) ? g[1][1] : null;
    return !!x && setsEqual(symbolsIn(x), symbolsIn(w[0][1])) && sameValue(x, w[0][1], tol);
  }
  const rel = w[1][0];
  if (w.length === 2 && rel !== "=") {                                          // Bi < 0.1, and 0.1 > Bi
    if (g.length !== 2) return false;
    const turn = { "<": ">", ">": "<", "≤": "≥", "≥": "≤", "≠": "≠", "∝": "∝" }, [a, b] = [g[0][1], g[1][1]], [c, d] = [w[0][1], w[1][1]], loose = r => r === "≤" ? "<" : r === "≥" ? ">" : r;
    if (rel === "∝") return g[1][0] === "∝" && sameValue(a, c, tol) && sameValue(b, d, tol);
    return (loose(g[1][0]) === loose(rel) && sameValue(a, c, tol) && sameValue(b, d, tol)) || (loose(turn[g[1][0]]) === loose(rel) && sameValue(a, d, tol) && sameValue(b, c, tol));
  }
  if (w.some((p, i) => i && p[0] !== "=")) return false;
  const left = lone(w[0][1]), want = pairs(w);
  if (g.length === 1) return (named || (!!left && !symbolsIn(g[0][1]).has(left))) && want.length > 0 && setsEqual(symbolsIn(g[0][1]), symbolsIn(w.at(-1)[1])) && sameValue(g[0][1], w.at(-1)[1], tol);       // only the right-hand side of T = …, or of q/A = … if the question asks for q/A
  if (g.some((p, i) => i && p[0] !== "=")) return false;
  const eq = (a, b) => {
    const la = lone(a[0]) || lone(a[1]), lb = lone(b[0]) || lone(b[1]);
    if (isolated && !(lone(a[0]) === left || lone(a[1]) === left)) return false;
    if (!setsEqual(symbolsIn(...a), symbolsIn(...b))) return false;
    if (la && la === lb) { const x = lone(a[0]) === la ? a[1] : a[0], y = lone(b[0]) === lb ? b[1] : b[0]; if (!symbolsIn(x).has(la) && !symbolsIn(y).has(la)) return sameValue(x, y, tol); }
    if ((sameValue(a[0], b[0], tol) && sameValue(a[1], b[1], tol)) || (sameValue(a[0], b[1], tol) && sameValue(a[1], b[0], tol))) return true;
    return follows(a, b, tol) && follows(b, a, tol);
  };
  const real = l => l.filter(p => !sameValue(p[0], p[1])), gs = real(pairs(g)), ws = real(want);
  return gs.length > 0 && ws.length > 0 && gs.every(a => ws.some(b => eq(a, b)));
}
/** T and t as the same letter, for a phone's keyboard, unless the card uses both. */
const fold = n => n.replace(/^d(\d):/, "d$1:").replace(/^(Δ?)(?:bar|dot|ddot|hat|tilde) /, "$1").toLowerCase();
const foldAll = p => p.map(([r, t]) => [r, (function go(n) { return n[0] === "s" ? ["s", fold(n[1])] : n.map((x, i) => i && Array.isArray(x) ? go(x) : x); })(t)]);

/** Compares a typed equation with the right one: "same", "other", "unread" (it can't be read) or "symbols" (it uses letters the question doesn't).
 *  question: the text of the question, for its symbols. */
export function compare(given, want, question = "") {
  const w0 = read(want); if (!w0) return "unsure";
  const asked = new Set(), restated = []; let named = false; for (const m of String(question).matchAll(/\$\$?([^$]+)\$\$?/g)) { const p = read(m[1]); if (p) { for (const s of symbols(p)) asked.add(s); if (p.length > 1) restated.push(p); else if (w0.length > 1 && w0[1][0] === "=" && sameValue(p[0][1], w0[0][1])) named = true; } }
  const own = symbols(w0), names = [...new Set([...own, ...asked])];
  const ws = [], more = readings(want, [], true), gs = [], isolated = restated.some(r => r.length === 2 && w0.length === 2 && lone(w0[0][1]) && lone(r[0][1]) !== lone(w0[0][1]) && sameParts(r, w0, 1e-8, false));
  const plain = names.filter(n => !n.startsWith("w:")).map(n => n.replace(/^d\d+:/, "")), alone = (l, f) => new Set(l.map(f)).size === new Set(l).size;
  const folds = alone(plain.map(n => n.split("_")[0]), n => n.toLowerCase()) && alone(plain, fold), exact = !rounded(...w0.map(p => p[1]));
  const wants = function* () { yield* ws; for (const w of more) { ws.push(w); yield w; } };                                    // read only as far as needed: the usual reading is nearly always enough
  for (const g of readings(given, names)) {
    gs.push(g); const tol = exact === rounded(...g.map(p => p[1])) ? 0.003 : 1e-8;                       // 0.693/k for ln 2/k. With decimals on both sides they have to agree
    for (const w of wants()) if (JSON.stringify(g) === JSON.stringify(w) || sameParts(g, w, tol, isolated, named) || (folds && sameParts(foldAll(g), foldAll(w), tol, isolated, named))) return "same";
  }
  if (!gs.length) return "unread";
  const known = new Set(names.map(fold));
  if ([...own].every(s => asked.has(s)) && gs.every(g => [...symbols(g)].some(s => !known.has(fold(s))))) return "symbols";
  return "other";
}
/** Whether two choices or answers say the same, for checking a card before it is published. */
export const same = (a, b) => compare(a, b) === "same";

// ---------- how the app understood it ----------
const GREEKS = new Set(GREEK.flatMap(g => [g, g[0].toUpperCase() + g.slice(1)]));
const nameTex = n => {
  if (n === "inf") return "\\infty"; if (n === "degree") return "{}^\\circ"; if (n === "dots") return "\\cdots";
  let m; if ((m = /^d(\d+):(.*)$/.exec(n))) return `d${m[1] > 1 ? `^{${m[1]}}` : ""}${nameTex(m[2])}`;
  if (n.startsWith("Δ")) return "\\Delta " + nameTex(n.slice(1));
  m = /^(?:(bar|dot|ddot|hat|tilde) )?([^_]*)(?:_(.*))?$/.exec(n); if (!m || /[^A-Za-z0-9'*]/.test(m[2] + (m[3] || ""))) throw new Unreadable();
  const b = GREEKS.has(m[2]) ? "\\" + m[2] : m[2].length > 1 ? `\\mathrm{${m[2]}}` : m[2];
  return (m[1] ? `\\${m[1]}{${b}}` : b) + (m[3] ? `_{${m[3] === "inf" ? "\\infty" : GREEKS.has(m[3]) ? "\\" + m[3] : m[3].length > 1 && /[a-z]/i.test(m[3]) ? `\\mathrm{${m[3]}}` : m[3]}}` : "");
};
/** 1: a sum, 2: a product, 3: one thing. Decides where brackets are needed. */
const level = n => n[0] === "+" || n[0] === "-" ? 1 : n[0] === "*" ? 2 : 3;
function tex(n, need = 0) {
  const s = (() => {
    switch (n[0]) {
      case "n": return Math.abs(n[1] - Math.PI) < 1e-12 ? "\\pi" : /e/.test(String(n[1])) ? String(n[1]).replace(/e\+?(-?\d+)/, "\\times 10^{$1}") : String(n[1]);
      case "s": return nameTex(n[1]);
      case "+": return n.slice(1).map((x, i) => { const y = tex(x, x[0] === "-" ? 0 : 1); return i && !y.startsWith("-") ? "+" + y : y; }).join("");
      case "-": return "-" + tex(n[1], 2);
      case "*": return n.slice(1).map((x, i) => { const y = tex(x, 2); return i && (/^[\d-]/.test(y) || x[0] === "n") ? "\\cdot " + y : (i ? " " : "") + y; }).join("");
      case "/": return `\\frac{${tex(n[1])}}{${tex(n[2])}}`;
      case "^": { const half = n[2][0] === "/" && n[2][1][1] === 1 && n[2][2][1] === 2; return half ? `\\sqrt{${tex(n[1])}}` : `{${tex(n[1], 4)}}^{${tex(n[2])}}`; }
      case "f": { const [f, b] = n[1].split("_"); return f === "exp" ? `e^{${tex(n[2])}}` : `${FUNCS[f] && !/^(sec|csc|erf|erfc)$/.test(f) ? "\\" + f : `\\operatorname{${f}}`}${b ? `_{${b}}` : ""}\\left(${tex(n[2])}\\right)`; }
    }
    throw new Unreadable();
  })();
  return level(n) < Math.min(need, 3) || (need === 4 && !/^(n|s)$/.test(n[0])) ? `\\left(${s}\\right)` : s;
}
const REL = { "=": "=", "<": "<", ">": ">", "≤": "\\le ", "≥": "\\ge ", "≠": "\\ne ", "∝": "\\propto " };
/** What someone typed, drawn as the app reads it, so that a missing bracket is seen before it is sent. "" if there is nothing to draw. */
export function drawn(given, question = "") {
  if (!/[\^/*=_\\<>√]|sqrt|\d\s*[A-Za-z(]|[A-Za-z]\d/.test(given) || /\p{L}{7,}/u.test(given)) return "";
  const names = new Set(); for (const m of String(question).matchAll(/\$\$?([^$]+)\$\$?/g)) { const p = read(m[1]); if (p) for (const s of symbols(p)) names.add(s); }
  const p = read(given, [...names], { loose: true, wide: !/\d\s*\/\s*\d+\s*[A-Za-z(\\]/.test(given) }); if (!p) return "";
  try { return p.map(([r, x]) => (r ? REL[r] : "") + tex(x)).join(" "); } catch { return ""; }
}
