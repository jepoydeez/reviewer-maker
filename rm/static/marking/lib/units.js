// Numbers with units: 0.5 kW is 500 W. A unit is worked out as powers of m, kg, s, K, mol and A, and a factor.
const U = (f, m = 0, kg = 0, s = 0, K = 0, mol = 0, A = 0) => ({ f, d: [m, kg, s, K, mol, A] });
const BASIC = { m: U(1, 1), g: U(1e-3, 0, 1), s: U(1, 0, 0, 1), K: U(1, 0, 0, 0, 1), mol: U(1, 0, 0, 0, 0, 1), A: U(1, 0, 0, 0, 0, 0, 1), N: U(1, 1, 1, -2), Pa: U(1, -1, 1, -2), J: U(1, 2, 1, -2), W: U(1, 2, 1, -3), V: U(1, 2, 1, -3, 0, 0, -1), Ω: U(1, 2, 1, -3, 0, 0, -2), Hz: U(1, 0, 0, -1), L: U(1e-3, 3), l: U(1e-3, 3), bar: U(1e5, -1, 1, -2), cal: U(4.184, 2, 1, -2), eV: U(1.602177e-19, 2, 1, -2), P: U(0.1, -1, 1, -1), St: U(1e-4, 2, 0, -1), M: U(1000, -3, 0, 0, 0, 1), H: U(1, 2, 1, -2, 0, 0, -2), T: U(1, 0, 1, -2, 0, 0, -1), S: U(1, -2, -1, 3, 0, 0, 2) };
const OTHER = { min: U(60, 0, 0, 1), h: U(3600, 0, 0, 1), hr: U(3600, 0, 0, 1), day: U(86400, 0, 0, 1), d: U(86400, 0, 0, 1), yr: U(31557600, 0, 0, 1), in: U(0.0254, 1), ft: U(0.3048, 1), yd: U(0.9144, 1), mi: U(1609.344, 1), lb: U(0.45359237, 0, 1), lbm: U(0.45359237, 0, 1), oz: U(0.028349523, 0, 1), ton: U(907.18474, 0, 1), t: U(1000, 0, 1), tonne: U(1000, 0, 1), lbmol: U(453.59237, 0, 0, 0, 0, 1), lbf: U(4.4482216, 1, 1, -2), dyn: U(1e-5, 1, 1, -2), dyne: U(1e-5, 1, 1, -2), atm: U(101325, -1, 1, -2), psi: U(6894.757, -1, 1, -2), psia: U(6894.757, -1, 1, -2), torr: U(133.32237, -1, 1, -2), mmHg: U(133.32237, -1, 1, -2), BTU: U(1055.056, 2, 1, -2), Btu: U(1055.056, 2, 1, -2), hp: U(745.6999, 2, 1, -3), erg: U(1e-7, 2, 1, -2), gal: U(3.785411784e-3, 3), ha: U(1e4, 2), R: U(5 / 9, 0, 0, 0, 1), "°C": U(1, 0, 0, 0, 1), "°F": U(5 / 9, 0, 0, 0, 1), "°R": U(5 / 9, 0, 0, 0, 1), "°K": U(1, 0, 0, 0, 1), ppm: U(1e-6), "%": U(0.01), rad: U(1), rpm: U(2 * Math.PI / 60, 0, 0, -1), C: U(1, 0, 0, 1, 0, 0, 1), F: U(1, -2, -1, 4, 0, 0, 2), cc: U(1e-6, 3) };
const PRE = { p: 1e-12, n: 1e-9, µ: 1e-6, u: 1e-6, m: 1e-3, c: 1e-2, d: 0.1, k: 1e3, M: 1e6, G: 1e9 };
const ALL = { ...OTHER }; for (const [b, x] of Object.entries(BASIC)) { ALL[b] = x; for (const [p, f] of Object.entries(PRE)) ALL[p + b] ??= { f: f * x.f, d: x.d }; } ALL.hPa = U(100, -1, 1, -2); ALL.kBtu = ALL.kBTU = U(1055056, 2, 1, -2); ALL.kmol = U(1000, 0, 0, 0, 0, 1); ALL.min = OTHER.min; ALL.ft = OTHER.ft; ALL.cd = undefined; ALL.dT = undefined;
const LOWER = {}; for (const [k, x] of Object.entries(ALL)) if (x) (LOWER[k.toLowerCase()] ??= []).push(x);
const WORDS = { meter: "m", metre: "m", gram: "g", second: "s", sec: "s", kelvin: "K", mole: "mol", ampere: "A", amp: "A", newton: "N", pascal: "Pa", joule: "J", watt: "W", volt: "V", ohm: "Ω", hertz: "Hz", liter: "L", litre: "L", calorie: "cal", minute: "min", hour: "h", hr: "h", days: "day", day: "day", year: "yr", inch: "in", inche: "in", foot: "ft", feet: "ft", yard: "yd", mile: "mi", pound: "lb", lb: "lb", gallon: "gal", atmosphere: "atm", poise: "P", percent: "%", celsius: "°C", centigrade: "°C", fahrenheit: "°F", rankine: "°R", tonne: "t", ton: "ton", radian: "rad", horsepower: "hp", coulomb: "C", farad: "F", tesla: "T", molar: "M", mol: "mol", btu: "BTU" };
const PREFIX = { kilo: "k", milli: "m", micro: "µ", centi: "c", mega: "M", giga: "G", nano: "n", deci: "d" };
const UP = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", PLAIN = "0123456789+-";

function tidy(s) {
  s = s.replace(/\$/g, "").replace(/\\(?:cdot|times)(?![A-Za-z])/g, "*").replace(/\\(?:text|mathrm|rm|textrm)\s*\{([^{}]*)\}/g, "$1").replace(/\\(?:Omega|ohm)(?![A-Za-z])/g, "Ω").replace(/\\mu(?![A-Za-z])\s*/g, "µ").replace(/\^\s*\{?\s*\\circ\s*\}?|\\circ|\\degree/g, "°").replace(/\\%/g, "%").replace(/\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, "($1)/($2)").replace(/\\[,;:! ]|~/g, " ");
  s = s.replace(/[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+/g, x => "^" + [...x].map(c => PLAIN[UP.indexOf(c)]).join("")).replace(/[·⋅×∙•]/g, "*").replace(/[−–]/g, "-").replace(/μ/g, "µ").replace(/[ΩΩ]/g, "Ω").replace(/[{}]/g, m => m === "{" ? "(" : ")").replace(/\^\s*\((-?\d+)\)/g, "^$1").replace(/℃/g, "°C").replace(/℉/g, "°F");
  s = s.replace(/\bdegrees?\s+(?=[CFKR]\b|celsius|fahrenheit|centigrade|rankine|kelvin)/gi, "").replace(/\bdeg(?:rees?)?\.?\s*(?=[CFKR]\b)/gi, "°").replace(/°\s*(?=[CFKR])/g, "°").replace(/\bper\b/gi, "/");
  s = s.replace(/\b(square|cubic|sq\.?|cu\.?)\s+([a-zµ]+)/gi, (_, p, u) => `${u}^${/^s/i.test(p) ? 2 : 3}`).replace(/([a-z]+)\s+(squared|cubed)\b/gi, (_, u, p) => `${u}^${/^s/i.test(p) ? 2 : 3}`);
  return s.replace(/[A-Za-z]{3,}/g, w => { const l = w.toLowerCase(), one = l.replace(/s$/, ""); if (ALL[w]) return w; if (WORDS[l] || WORDS[one]) return WORDS[l] || WORDS[one]; for (const [p, k] of Object.entries(PREFIX)) if (l.startsWith(p)) { const u = WORDS[l.slice(p.length)] || WORDS[one.slice(p.length)]; if (u) return k + u; } return w; }).trim();
}
/** What a run of letters can stand for. mK is a millikelvin, and in W/mK a metre times a kelvin. */
function meanings(w) {
  const of = x => ALL[x] ? [ALL[x]] : LOWER[x.toLowerCase()] || [], out = of(w).slice();
  if (/^[A-Za-zµΩ]{2,4}$/.test(w)) for (let i = 1; i < w.length; i++) for (const a of of(w.slice(0, i))) for (const b of of(w.slice(i))) out.push(times(a, b, 1));
  return out.slice(0, 12);
}
const times = (a, b, p) => ({ f: a.f * b.f ** p, d: a.d.map((x, i) => x + p * b.d[i]) });
/** Every meaning of a unit, or [] if it isn't one. After a slash everything is below it, as in W/m·K. */
export function units(text) {
  const s = tidy(String(text ?? "")); if (!s || s.length > 60) return [];
  const t = s.match(/°[CFKR]|[A-Za-zµΩ]+|%|\^\s*-?\d+|-?\d+|[()/*-]|\S/g) || []; let i = 0;
  const read = (sign, deep) => {
    let all = [U(1)], some = false, now = sign; const mix = (l, p) => { all = all.flatMap(a => l.map(b => times(a, b, p))).slice(0, 200); some = true; };
    while (i < t.length) {
      const x = t[i];
      if (x === ")") { if (!deep) return []; break; }
      i++;
      if (x === "/") { now = -sign; continue; } if (x === "*" || x === "-") continue;
      if (x === "(") { if (deep > 5) return []; const l = read(1, deep + 1); if (t[i] !== ")" || !l.length) return []; i++; mix(l, now * power()); continue; }
      if (x === "1" && !some && t[i] === "/") { some = true; continue; }
      const m = /[A-Za-zµΩ°%]/.test(x) ? meanings(x) : []; if (!m.length) return [];
      const p = power(); mix(p === 1 ? m : ALL[x] ? [ALL[x]] : m, now * p);
    }
    return some ? all : [];
  };
  const power = () => { const m = /^\^?\s*(-?\d+)$/.exec(t[i] ?? ""); if (!m || Math.abs(+m[1]) > 9) return 1; i++; return +m[1]; };
  const l = read(1, 0); return i < t.length ? [] : l;
}
const like = (a, b) => a.d.every((x, i) => x === b.d[i]);
/** The same unit in another spelling: Pa·s and N·s/m². */
export const sameUnit = (a, b) => { const x = units(a), y = units(b); return x.some(p => y.some(q => like(p, q) && Math.abs(p.f / q.f - 1) < 1e-4)); };

const NUMBER = "[+-]?(?:\\d{1,3}(?:,\\d{3})+(?!\\d)|\\d+)?(?:\\.\\d+)?", TIMES = "(?:\\s*[eE]([+-]?\\d+)(?![A-Za-z])|\\s*(?:[x×*·]|\\\\times|\\\\cdot)\\s*10\\s*(?:\\^\\s*[({]?\\s*([+-]?\\d+)\\s*[)}]?|([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)))?";
const ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(" ");
/** A number with what stands after it, or null: { n, unit, step }. step: the size of its last digit. */
export function amount(text) {
  let s = String(text ?? "").replace(/\$/g, "").replace(/[−–]/g, "-").replace(/\\[,;:! ]|~/g, " ").trim().replace(/^(?:≈|about|approximately|approx\.?|around)\s*/i, "");
  const w = /^([a-z]+)\b\s*(.*)$/i.exec(s); if (w && ONES.includes(w[1].toLowerCase())) return { n: ONES.indexOf(w[1].toLowerCase()), unit: w[2].trim(), step: 0, word: true };
  const f = /^([+-]?\d+)\s*\/\s*(\d+)(?![\d.])\s*(.*)$/.exec(s); if (f && +f[2]) return { n: +f[1] / +f[2], unit: f[3].trim(), step: 0 };
  const m = new RegExp(`^(${NUMBER})${TIMES}(.*)$`).exec(s); if (!m || !/\d/.test(m[1])) return null;
  const digits = m[1].replace(/,/g, ""), e = +(m[2] ?? m[3] ?? (m[4] ? [...m[4]].map(c => PLAIN[UP.indexOf(c)]).join("") : 0)), unit = m[5].trim();
  if (/^[.,]?\d/.test(unit)) return null;
  return { n: parseFloat(digits) * 10 ** e, unit: unit.replace(/\.$/, ""), step: 10 ** (e - (digits.split(".")[1] || "").length) };
}
/** 150 - 265 kg/m³ as [150, 265] with one unit. */
export function range(text) {
  const s = String(text ?? "").replace(/\$/g, "").replace(/\\(?:text|mathrm)\s*\{\s*(to|and)\s*\}/g, " $1 ").trim(), m = /^(?:between\s+|from\s+)?(.*?\d[^-–−]*?)\s*(?:[-–−]|\bto\b|\band\b)\s*(\+?[\d.].*)$/i.exec(s); if (!m) return null;
  const a = amount(m[1]), b = amount(m[2]); return a && b && (!a.unit || !b.unit || sameUnit(a.unit, b.unit) || a.unit === b.unit) ? [{ ...a, unit: a.unit || b.unit }, { ...b, unit: b.unit || a.unit }] : null;
}
const DEGREES = { "°C": x => x + 273.15, "°F": x => (x + 459.67) * 5 / 9, C: x => x + 273.15, F: x => (x + 459.67) * 5 / 9, K: x => x, "°K": x => x, "°R": x => x * 5 / 9, R: x => x * 5 / 9 };
/** Compares two amounts: "same", "other", "unit" (no unit was given), "unread" (that isn't a unit) or "number" (only a number is wanted). near: how far off it may be, as a share. */
export function compareAmounts(g, w, question = "", near = 0) {
  // More digits than the answer shows are fine if they round to it: 26.67 for 26.7
  const close = (a, b, step) => Math.abs(a - b) <= Math.max(1e-9 * Math.max(Math.abs(a), Math.abs(b)), near * Math.abs(b), step && g.step < step && (step < 1 || Math.abs(b) >= 100) ? step * 0.500001 : 0);
  const wu = w.unit && units(w.unit), clean = u => u.replace(/\\?%|\bpercent\b/g, "%").toLowerCase().replace(/[\s.]+/g, "").replace(/s$/, "");
  if (!w.unit) { if (!g.unit) return close(g.n, w.n, w.step) ? "same" : "other"; const u = units(g.unit); if (g.unit === "%" && !close(g.n, w.n, w.step)) return close(g.n / 100, w.n, w.step) ? "same" : "other"; const named = question.toLowerCase().includes(clean(g.unit)); return u.length || named ? named || /%|\bunits?\b|\bin (?:the )?[a-z°]/i.test(question) ? (close(g.n, w.n, w.step) ? "same" : "other") : "number" : "number"; }
  if (!wu.length) { if (!g.unit && !question.toLowerCase().includes(clean(w.unit))) return "unit"; return (!g.unit || clean(g.unit) === clean(w.unit)) && close(g.n, w.n, w.step) ? "same" : "other"; }      // 12 loaves
  const percent = clean(w.unit) === "%";
  if (!g.unit) return percent ? (close(g.n, w.n, w.step) || (g.n <= 1 && close(g.n * 100, w.n, w.step)) ? "same" : "other") : "unit";
  const a = tidy(g.unit), b = tidy(w.unit);
  if (DEGREES[b] && (b !== "C" && b !== "F")) { const k = DEGREES[a] || DEGREES[a.toUpperCase()] || DEGREES["°" + a.replace("°", "").toUpperCase()]; if (k) { const change = /difference|drop|rise|change|gradient|\\?Delta|Δ|driving force|approach/i.test(question); if (change) { const f = x => /F|R/i.test(x) ? 5 / 9 : 1; return close(g.n * f(a), w.n * f(b), w.step * f(b)) ? "same" : "other"; } const y = DEGREES[b](w.n), x = k(g.n), one = DEGREES[b](1) - DEGREES[b](0); return Math.abs(x - y) <= Math.max(0.16, near * Math.abs(w.n) * one, g.step < w.step ? w.step * one / 2 : 0) && !(a === b && !close(g.n, w.n, w.step)) ? "same" : "other"; } }
  const gu = units(g.unit); if (!gu.length) return "unread";
  for (const x of gu) for (const y of wu) if (like(x, y) && (close(g.n * x.f / y.f, w.n, w.step) || Math.abs(g.n * x.f / (w.n * y.f) - 1) < 1e-6)) return "same";
  return "other";
}
