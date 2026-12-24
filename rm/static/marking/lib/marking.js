// Is a typed answer right? The server uses this for ranked rounds and the app for Study.
// Equations are compared by what they say (maths.js), amounts by their size and unit (units.js), and words with some freedom in form and order.
// Some answers can't be marked fairly at once: they can't be read, or the unit is missing. Then the player is asked to type it again.
import { compare, read as readMaths, symbols, drawn } from "./maths.js";
import { amount, range, compareAmounts, units, sameUnit } from "./units.js";
import { kind } from "./pace.js";

export const LONGEST = 400;
/** What the player reads when an answer has to be typed again. It never tells whether the answer was right. */
export const AGAIN = { unit: "Add the unit.", number: "Type only the number, without a unit.", unread: "The app can't read that. Check the brackets and signs, then send it again.", symbols: "Use the symbols in the question.", range: "Type both ends, for example 10 to 20, with the unit." };

const formula = s => (/[/+*=]|\s-\s/.test(s) && !/\p{L}{4,}/u.test(s.replace(/sqrt|sinh|cosh|tanh|alpha|beta|gamma|delta|epsilon|theta|kappa|lambda|sigma|omega/gi, ""))) || /[$\\^_=<>≤≥]|[₀-₉⁰-⁹²³¹α-ωΑ-Ω∂∇√∞]/.test(s), whole = s => /^\s*\$\$?[^$]+\$\$?\s*\.?\s*$/.test(s) || !s.includes("$");

// ---------- words ----------
const SMALL = new Set("the a an of is are be was were it its they do does did has have that which and".split(" ")), ORDER = /\b(to|from|than|into|over|per|before|after|by|under|above|below|then|not|no|without|versus|vs)\b/;
const NOT = new Set("not no non without never neither nor".split(" ")), THING = new Set("number law equation principle theorem effect cycle rule chart diagram method process model theory constant".split(" "));
const SHORT = { biot: "bi", reynolds: "re", nusselt: "nu", prandtl: "pr", fourier: "fo", grashof: "gr", rayleigh: "ra", schmidt: "sc", sherwood: "sh", stanton: "st", peclet: "pe", weber: "we", froude: "fr", mach: "ma", lewis: "le", damkohler: "da", euler: "eu", graetz: "gz", knudsen: "kn" };
const DIGIT = "zero one two three four five six seven eight nine ten eleven twelve".split(" ");
/** Words that look like a slip of the other and mean something else. */
const ENDINGS = [["ate", "ite"], ["ate", "ide"], ["ite", "ide"], ["ane", "ene"], ["ane", "yne"], ["ene", "yne"], ["ane", "ine"], ["ene", "ine"], ["anol", "anal"], ["ol", "al"], ["yl", "ol"], ["ium", "ia"], ["or", "er"], ["ee", "er"], ["ance", "ant"], ["e", "er"], ["er", "ed"], ["ion", "on"], ["ent", "ant"]];
const PAIRS = new Set("ethan|ethen propan|propen butan|buten pentan|penten hexan|hexen absor|adsor desor|absor molar|molal isotropic|isotopic tension|torsion tensile|tensible conductance|inductance solute|volute solvent|solute affluent|effluent influent|effluent hyper|hypo inter|intra endo|exo macro|micro anion|cation principal|principle elusion|elution specific|pacific diffusion|effusion refraction|refractive reflection|refraction convection|convention alkali|alkane creep|creed".split(" "));
const british = w => w.replace(/our(?=s|ed|ing|less|$)/, "or").replace(/sulph/g, "sulf").replace(/ae|oe/g, "e").replace(/(?<=[a-z]{3})is(?=e|ed|es|ing|ation)/, "iz").replace(/lys(?=e|ed|es|ing)/, "lyz").replace(/(?<=met|lit|cent|fib)re(?=s?$)/, "er").replace(/luminium/, "luminum");
const one = w => w.length > 4 && /ies$/.test(w) ? w.slice(0, -3) + "y" : /(?:ss|x|z|ch|sh)es$/.test(w) ? w.slice(0, -2) : w.length > 3 && /[^su i]s$/.test(w) && !/(?:is|us|ss)$/.test(w) ? w.slice(0, -1) : w;
const root = w => { let r = one(w); if (r.length > 5) r = r.replace(/(?:ed|ing|e)$/, ""); return r; };
const split = s => (String(s).normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/\bcan['’]?t\b|\bcannot\b/gi, "can not").replace(/n['’]t\b/gi, " not").replace(/['’]s\b/g, "").toLowerCase().match(/\p{L}+|\p{N}+(?:[.,]\p{N}+)*/gu) || []).map(british).map(w => DIGIT.includes(w) ? String(DIGIT.indexOf(w)) : w);

function slip(a, b) {
  if (a === b) return true;
  // The first letter has to be right: symmetric is the opposite of asymmetric, and methanol isn't ethanol
  if (Math.min(a.length, b.length) < 5 || Math.abs(a.length - b.length) > 1 || /\d/.test(a + b) || a[0] !== b[0]) return false;
  let i = 0; while (a[i] === b[i]) i++;
  const swapped = a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2);
  if (!swapped && a.slice(i + 1) !== b.slice(i + 1) && a.slice(i + 1) !== b.slice(i) && a.slice(i) !== b.slice(i + 1)) return false;
  for (const [x, y] of ENDINGS) for (const s of ["", "s"]) if ((a.endsWith(x + s) && b.endsWith(y + s) && a.slice(0, -(x + s).length) === b.slice(0, -(y + s).length)) || (a.endsWith(y + s) && b.endsWith(x + s) && a.slice(0, -(y + s).length) === b.slice(0, -(x + s).length))) return false;
  for (const p of PAIRS) { const [x, y] = p.split("|"); if ((a.includes(x) && b.includes(y)) || (a.includes(y) && b.includes(x))) return false; }
  return true;
}
const likeWord = alone => (a, b) => a === b || one(a) === one(b) || (alone && root(a) === root(b)) || slip(a, b) || slip(one(a), one(b));
function sameList(g, w, free) {
  if (g.length !== w.length || !w.length) return false;
  const like = likeWord(w.length === 1);
  if (g.every((x, i) => like(x, w[i]))) return true;
  if (!free) return false;
  const left = [...w]; for (const x of g) { const i = left.findIndex(y => like(x, y)); if (i < 0) return false; left.splice(i, 1); }
  return true;
}
/** An abbreviation in capitals stands for words that start with its letters: RA for Republic Act. */
function spelled(long, short) {
  const out = [];
  for (const w of short) { const L = w.toLowerCase(); if (/^[A-Z]{2,6}$/.test(w)) { const i = long.findIndex((_, i) => long.slice(i, i + L.length).map(x => x[0]).join("") === L && long.length >= i + L.length); if (i >= 0) { out.push(...long.slice(i, i + L.length)); continue; } } out.push(...split(w)); }
  return out;
}
const signs = s => (s.replace(/[−–]/g, "-").replace(/[\p{L}\p{N}]\s*[-+]/gu, " ").match(/[-+](?=[\p{L}\p{N}])|[<>≤≥≠]/gu) || []).join("");
export function sameWords(given, want, question = "") {
  if (signs(given) !== signs(want)) return false;
  let g = split(given), w = split(want); if (!g.length || !w.length) return false;
  if (g.join("") === w.join("") || (!/\d/.test(g.join("") + w.join("")) && Math.min(g.join("").length, w.join("").length) >= 6 && g.length !== w.length && slip(g.join(""), w.join("")))) return true;
  const free = !ORDER.test(want.toLowerCase()) && !ORDER.test(given.toLowerCase());
  if (sameList(g, w, free)) return true;
  const caps = s => String(s).match(/[A-Za-z]+|\d+(?:\.\d+)?/g) || [];
  if (caps(want).some(x => /^[A-Z]{2,6}$/.test(x))) { const l = spelled(g, caps(want)); if (l.join() !== w.join() && sameList(g, l, false)) return true; const n = g.filter(x => x !== "no" && x !== "number"); if (/\d/.test(want) && (sameList(n, l.filter(x => x !== "no" && x !== "number"), false) || sameList(n, w.filter(x => x !== "no" && x !== "number"), false))) return true; }
  const start = w.filter(x => !SMALL.has(x)); if (start.length >= 3 && /^[A-Za-z]{3,8}$/.test(given.trim()) && g[0] === start.map(x => x[0]).join("")) return true;
  if (NOT.has(g[0]) !== NOT.has(w[0]) || g.filter(x => NOT.has(x)).length !== w.filter(x => NOT.has(x)).length) return false;
  const lean = l => l.filter(x => !SMALL.has(x)); g = lean(g); w = lean(w);
  if (sameList(g, w, free)) return true;
  if (/\b(or|and)\b|[/,;]/i.test(given) && !/\b(or|and)\b|[/,;]/i.test(want)) return false;                                     // two answers at once
  // Words the question already gave may be left out or repeated: "pathological" for "pathological waste"
  const asked = new Set(split(question).filter(x => !NOT.has(x)).map(one)), cut = l => l.filter(x => !asked.has(one(x))), gc = cut(g), wc = cut(w);
  if (wc.length && gc.length && sameList(gc, wc, free)) return true;
  if (w.length === 2 && THING.has(w[1])) { if (g.length === 1 && w[0].length > 3 && slip(g[0], w[0])) return true; if (w[1] === "number" && g.length === 1 && SHORT[w[0]] === g[0]) return true; }
  return false;
}

// ---------- one answer against one right answer ----------
const UNITS = /\bunits?\b|\b(?:measured|expressed) in\b/i, clean = s => String(s ?? "").replace(/\*\*/g, "").replace(/\s+/g, " ").trim();
/** "same", "other", or why it has to be typed again: a key of AGAIN. */
export function judge(given, want, question = "", calculation = false) {
  given = clean(given).slice(0, LONGEST); want = clean(want); question = String(question ?? "");
  if (!given || !want) return "other";
  if (given === want) return "same";
  const near = calculation ? 0.01 : 0, wr = range(want), wa = !wr && amount(want);
  if (wr) {
    const gr = range(given); if (!gr) return amount(given) ? "range" : "other";
    if (wr[0].unit && !gr[0].unit) return "unit";
    const a = compareAmounts(gr[0], wr[0], question, near), b = compareAmounts(gr[1], wr[1], question, near); return a === "same" ? b : a === "other" ? "other" : a;
  }
  const ga = wa && amount(given);
  if (ga) { const r = compareAmounts(ga, wa, question, near); if (r !== "other" || !wa.unit || units(wa.unit).length || !/\p{L}/u.test(wa.unit) || ga.n !== wa.n) return r; }
  if (UNITS.test(question) && units(want).length) { if (sameUnit(given, want)) return "same"; return units(given).length ? "other" : "unread"; }
  if (formula(want) && want.includes("/") && units(want).length && sameUnit(given, want)) return "same";
  if (formula(want) && whole(want)) {
    const r = compare(given, want, question);
    if (r !== "unsure") return r === "other" && !/[=^/+<>≤≥\\*-]/.test((want + given).replace(/[\s$]/g, "")) && sameWords(given, want, question) ? "same" : r;
  }
  if (want.length <= 3 && /^\p{L}+$/u.test(want) && given.length <= 3) return given.toLowerCase() === want.toLowerCase() || slip(given, want) ? "same" : "other";
  if (formula(want)) return clean(given).replace(/[$\s{}\\]/g, "").toLowerCase() === want.replace(/[$\s{}\\]/g, "").toLowerCase() || sameWords(given.replace(/[$\\]/g, " "), want.replace(/[$\\]/g, " "), "") ? "same" : "other";
  return !(/[/+*=]/.test(given) && !/[/+*=]|\p{L}{4,}/u.test(want)) && sameWords(given, want, question) ? "same" : "other";
}
export const right = (given, want, question = "", calculation = false) => judge(given, want, question, calculation) === "same";

const wants = c => c.type === "mtf" ? [c.correction] : [c.answer, ...(c.accept || [])];
/** Marks a typed answer to a card: { ok } or, when it has to be typed again, { again: a key of AGAIN }. */
export function mark(c, given) {
  const q = c.type === "mtf" ? "" : c.question, calc = c.type === "id" && kind(c) === "calculation", l = wants(c).filter(Boolean).map(w => judge(given, w, q, calc));
  if (l.includes("same")) return { ok: true };
  return l.length && l[0] !== "other" && AGAIN[l[0]] ? { again: l[0] } : { ok: false };
}
export const answered = (c, given) => mark(c, given).ok === true;

/** Why a typed answer to this card may be marked wrong although it is right, for the host to check before the card is ranked. "no" means it can't be ranked. */
export function doubts(c) {
  if (c.type !== "id") return [];
  const out = [], a = clean(c.answer), n = !range(a) && amount(a), content = split(a).filter(x => !SMALL.has(x)), asked = new Set();
  for (const m of String(c.question).matchAll(/\$\$?([^$]+)\$\$?/g)) { const p = readMaths(m[1]); if (p) for (const s of symbols(p)) asked.add(s); }
  if (formula(a) && !n && !range(a) && !(UNITS.test(c.question) && units(a).length)) {
    const p = whole(a) && readMaths(a);
    if (!p) out.push("no"); else if (![...symbols(p)].every(s => asked.has(s)) && !/\b(symbol|letter|notation)\b/i.test(c.question)) out.push("symbols");
  } else if (!n && !range(a) && !units(a).length && content.length > 3) out.push("long");
  if (n?.unit && !units(n.unit).length && !String(c.question).toLowerCase().includes(n.unit.toLowerCase())) out.push("unit");
  return [...new Set(out)];
}

/** What was typed, as LaTeX to draw under the box while typing. "" for words and amounts. */
export const preview = (given, question = "") => { given = clean(given).slice(0, LONGEST); const a = amount(given); return a && (!a.unit || units(a.unit).length) ? "" : drawn(given, question); };
