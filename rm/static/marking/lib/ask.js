// What a card may show before it is answered. The server uses this for ranked rounds, the app to draw them and for Study.
import { words } from "../read/html.js";
/** A statement without bold and italics: they can point at the wrong word. */
export const calm = s => String(s ?? "").split(/(\$\$[^$]+\$\$|\$[^$\n]+\$)/).map((p, i) => i % 2 ? p : p.replace(/\*\*/g, "").replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, "$1$2")).join("");
const cuts = s => [...s.matchAll(/(?:[^\s$]*\$\$[^$]+\$\$|[^\s$]*\$[^$\n]+\$)[^\s$]*|\S+/g)].map(m => ({ t: m[0], from: m.index, to: m.index + m[0].length }));
/** The parts of a statement a player can tap: its words, and each equation as one. */
export const parts = question => cuts(calm(question)).map(x => x.t);
const SMALL = /^(?:the|a|an|of|is|are|be|to|in|on|at|by|as|and|or)$/i;
/** Which of those parts are wrong. A card keeps the wrong words of its statement as its first accepted text. Empty if they can't be found. */
export function wrongParts(c) {
  const s = calm(c.question), w = calm(c.accept?.[0] || "").trim(), low = s.toLowerCase(), at = w ? low.indexOf(w.toLowerCase()) : -1;
  if (c.type !== "mtf" || c.answer !== "false" || at < 0) return [];
  const l = cuts(s).map((x, i) => ({ ...x, i })).filter(x => x.to > at && x.from < at + w.length), big = l.filter(x => !SMALL.test(x.t));
  return (big.length ? big : l).map(x => x.i);
}
const tokens = s => words(s || "").toLowerCase().match(/[\p{L}\p{N}]{3,}/gu) || [];
/** Whether the note holds the answer. Then it waits until after it. */
export const tells = c => { const n = new Set(tokens(c.note)); return tokens(typeof c.answer === "string" ? c.answer + " " + c.correction : c.answer).some(t => n.has(t)); };
