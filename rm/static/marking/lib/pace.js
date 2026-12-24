// How long a card gets in Time pressure. The same rules as rm/pace.py in the Windows app; test/pace.json holds its answers for made-up cards.
import { words as plain } from "../read/html.js";
const WORD = 0.3, EQUATION = 1, SYMBOL = 0.2, LONGEST = 10, KINDS = { concept: 5, comparison: 9, calculation: 30 }, TYPES = { tf: 0, mc: 2, mtf: 2, id: 3, flip: 3 }, HARDER = { 1: 1, 2: 1.3, 3: 1.6 };
export const PACES = { relaxed: ["Relaxed, half as much time again", 1.5], normal: ["Normal", 1], fast: ["Fast, a quarter less time", 0.75] }, NEEDED = 20;
const SHORTEST = 8, KEPT = 80, SPEED = [0.6, 1.8];
const COMPARE = /\b(than|versus|vs|differ\w*|compar\w*|increas\w*|decreas\w*|doubl\w*|halv\w*|tripl\w*|rises?|falls?|drops?|what happens|most|least|high(?:er|est)|low(?:er|est)|great(?:er|est)|small(?:er|est)|larg(?:er|est)|fast(?:er|est)|slow(?:er|est)|except|not|proportional|ratio)\b/i;
const CALCULATE = /\b(calculate|compute|determine|estimate|evaluate|solve|how (?:much|many|long|far|fast|large)|find the|what is the value)\b/i;
const NOT_GIVEN = /\b(?:(?:[Pp]age|[Ss]lide|[Ll]esson|[Cc]hapter|[Ss]ection|[Ff]igure|[Ff]ig\.?|[Tt]able|[Ee]q\.?|[Ee]quation|[Ee]xample|[Pp]art|[Cc]lass|[Ss]tep)|[A-Z]{2,}\d*)\s*\(?\d+(?:[.-]\d+)*|\b[A-Z]+\d+\b|\b(?:19|20)\d\d\b/g;
const SEGMENT = /\$\$([^$]+)\$\$|\$([^$\n]+)\$/g;
const SPECIAL = { "\\cdot": "·", "\\times": "×", "\\le": "≤", "\\leq": "≤", "\\ge": "≥", "\\geq": "≥", "\\pm": "±", "\\equiv": "≡", "\\%": "%", "\\neq": "≠", "\\ne": "≠" }, ACCENT = { hat: "hat", widehat: "hat", bar: "bar", overline: "bar", tilde: "tilde", dot: "dot", vec: "vec", ddot: "ddot" };
const FUNCS = new Set("ln log exp sin cos tan sinh cosh tanh cot sec csc arcsin arccos arctan lim max min det".split(" ")), SKIP = new Set("()[]{},;:'’‘\"“”| \t\n_^&~"), NOTHING = new Set("\\left \\right \\big \\Big \\bigg \\Bigg \\quad \\qquad \\, \\; \\! \\  \\displaystyle \\limits \\{ \\} \\ldots \\cdots \\dots \\mathbf \\boldsymbol".split(" ").concat("\\ "));
const AS = { varepsilon: "epsilon", varphi: "phi", vartheta: "theta", to: "rightarrow" };
export const GREEK = Object.fromEntries("α:alpha β:beta γ:gamma δ:delta ε:varepsilon ϵ:epsilon ζ:zeta η:eta θ:theta ϑ:vartheta κ:kappa λ:lambda μ:mu µ:mu ν:nu ξ:xi π:pi ρ:rho σ:sigma τ:tau φ:phi ϕ:phi χ:chi ψ:psi ω:omega Γ:Gamma Δ:Delta ∆:Delta Θ:Theta Λ:Lambda Ξ:Xi Π:Pi Σ:Sigma Φ:Phi Ψ:Psi Ω:Omega".split(" ").map(x => x.split(":")));
const SIGNS = { "−": "-", "–": "-", "·": "\\cdot ", "⋅": "\\cdot ", "×": "\\times ", "÷": "\\div ", "∂": "\\partial ", "∇": "\\nabla ", "∞": "\\infty ", "∫": "\\int ", "∑": "\\sum ", "√": "\\sqrt ", "≤": "\\le ", "≥": "\\ge ", "≈": "\\approx ", "≠": "\\neq ", "→": "\\rightarrow ", "±": "\\pm ", "°": "^\\circ ", "∝": "\\propto ", "≡": "\\equiv " };
const pieces = w => w.length > 2 ? [w.toLowerCase()] : [...w];

export function symbols(tex) {
  let s = [...String(tex).trim()].map(c => GREEK[c] ? "\\" + GREEK[c] + " " : SIGNS[c] ?? c).join("").replace(/\s*\*\s*/g, " \\cdot ").replace(/\\tag\*?\s*\{[^{}]*\}/g, " ");
  for (let i = 0; i < 6; i++) { const t = s.replace(/\\[dt]?frac\s*\{((?:[^{}]|\{[^{}]*\})*)\}\s*\{((?:[^{}]|\{[^{}]*\})*)\}/g, "{$1}/{$2}"); if (t === s) break; s = t; }
  s = s.replace(/\\(?:text|mathrm|operatorname|mathbf|boldsymbol|mathit|textbf)\s*\{([^{}]*)\}/g, " $1 ");
  const out = []; let script = false;
  for (const [t] of s.matchAll(/\\[A-Za-z]+|\\.|\d|[A-Za-z]+|\S/g)) {
    const n = t.slice(1);
    if (Object.hasOwn(SPECIAL, t)) out.push(SPECIAL[t]);
    else if (t[0] === "\\" && FUNCS.has(n)) out.push(...pieces(n));
    else if (t[0] === "\\" && Object.hasOwn(ACCENT, n)) out.push("A:" + ACCENT[n]);
    else if (NOTHING.has(t)) continue;
    else if (/^\\(mathscr|mathcal|mathfrak)$/.test(t)) script = true;
    else if (t[0] === "\\") out.push("G:" + (AS[n] ?? n));
    else if (/^[A-Za-z]/.test(t) && script) { out.push("G:script" + t[0], ...(n ? pieces(n) : [])); script = false; }
    else if (/^[A-Za-z]/.test(t)) out.push(...pieces(t));
    else if (!SKIP.has(t)) out.push(t);
  }
  return out.filter((x, i) => x !== "." || (i > 0 && i < out.length - 1 && /^\d$/.test(out[i - 1]) && /^\d$/.test(out[i + 1])));
}
/** How alike two rows are, from 0 to 1, as Python's difflib measures it. */
export function ratio(a, b) {
  if (!a.length && !b.length) return 1;
  const go = (a0, a1, b0, b1) => {
    let best = 0, x = a0, y = b0, last = {};
    for (let i = a0; i < a1; i++) { const row = {}; for (let j = b0; j < b1; j++) if (a[i] === b[j]) { const k = row[j] = (last[j - 1] || 0) + 1; if (k > best) { best = k; x = i - k + 1; y = j - k + 1; } } last = row; }
    return best ? best + go(a0, x, b0, y) + go(x + best, a1, y + best, b1) : 0;
  };
  return 2 * go(0, a.length, 0, b.length) / (a.length + b.length);
}
function split(t) {
  t = String(t ?? "");
  const maths = [...t.matchAll(SEGMENT)].map(m => symbols(m[1] || m[2])), words = (t.replace(SEGMENT, " ").match(/[\p{L}\p{N}]+(?:[-'’/][\p{L}\p{N}]+)*/gu) || []).length;
  return [words + maths.filter(x => x.length <= 2).length, maths.filter(x => x.length > 2)];
}
const round = (x, n = 1) => { const k = 10 ** n; return Math.round((x + Number.EPSILON) * k) / k; };

const open = (t, pad) => t.replace(SEGMENT, (_, a, b) => pad + (a || b) + pad);
/** What a card asks of you: a concept, a comparison or a calculation. */
export function kind(card) {
  const c = { ...card, question: plain(card.question), answer: plain(card.answer) }, q = open(c.question, " "), a = open(c.answer, "").trim();
  const given = (q.replace(NOT_GIVEN, " ").replace(/[_^]\s*\{?-?\w+\}?/g, " ").match(/(?:^|[^\w.])-?\d+(?:[.,]\d+)*/g) || []).length;
  return c.type !== "flip" && /^-?\d/.test(a) && (given >= 2 || (given && CALCULATE.test(q))) ? "calculation" : COMPARE.test(c.question.replace(SEGMENT, " ")) || (c.type === "mc" && c.choices.filter(x => split(x)[1].length).length >= 2) ? "comparison" : "concept";
}

export function times(card) {
  const c = { ...card, question: plain(card.question), answer: plain(card.answer) };
  let words = 0; const eqs = [];
  for (const t of [c.question, c.note || "", ...(c.type === "mc" ? c.choices : [])]) { const [w, e] = split(t); words += w; eqs.push(...e); }
  let read = WORD * words;
  eqs.forEach((x, i) => { read += Math.min(LONGEST, EQUATION + SYMBOL * x.length) * (eqs.slice(Math.max(0, i - 12), i).some(y => ratio(x.slice(0, 200), y.slice(0, 200)) > 0.8) ? 0.5 : 1); });
  const think = (KINDS[kind(card)] + TYPES[c.type]) * (HARDER[c.difficulty] || 1), want = c.type === "id" ? c.answer : c.type === "mtf" ? c.correction || "" : "", letters = want.replace(/\\[A-Za-z]+|[\s${}\\]/g, "").length;
  const write = want ? Math.min(30, 5 * Math.ceil((4 + 0.35 * letters) / 5)) : 0;
  return { base: round(read + think + (c.type === "id" ? write : 2)), extra: c.type === "mtf" ? write : 0 };
}
export const allowed = (base, pace, own = 1) => Math.max(SHORTEST, Math.ceil(round(base * PACES[pace][1] * own, 6)));

/** Your own speed compared with the formula, from your timed answers, the newest first. */
export function ownSpeed(answers) {
  const r = [];
  for (const a of answers) {
    if (!a.base) continue;
    const x = a.secs / a.base;
    if (a.result === "right" || (a.result === "wrong" && x >= 1)) r.push(x); else if (a.result === "late") r.push(1.3 * Math.max(1, a.allowed / a.base));
    if (r.length >= KEPT) break;
  }
  if (r.length < NEEDED) return { own: 1, n: r.length };
  r.sort((a, b) => a - b);
  return { own: round(Math.min(SPEED[1], Math.max(SPEED[0], 1.15 * r[Math.ceil(0.75 * r.length) - 1])), 2), n: r.length };
}
