"""Checks of what a card says against its page: equations by their meaning, and a few kinds of mistake that word matching misses.

Every rule works from the page's own text. None of them knows a subject. Each returns a reason to look at the card, in words
the reader can act on. A check may only call a card proven when an equation or a list on the page settles it completely."""
import re
from collections import Counter
from functools import lru_cache
from . import algebra as A, maths as M
from .text import SMALL, akin, compact, fill, flat, has_signs, numbers, plain, same_text, shared, signed, signs, stem, stems, tokens, words_only

NEGATIVE = re.compile(r"\bNOT\b|\bEXCEPT\b|\bis not (a|an|one|part|included)\b|\b(incorrect|invalid|false) (expression|equation|form|formula|statement)\b")
CORRECT = re.compile(r"\b(correct|right|valid|true|proper|equivalent|incorrect|invalid|false)\b", re.I)
SEGMENT = re.compile(r"\$\$([^$]+)\$\$|\$([^$\n]+)\$")
LINK = re.compile(r"^\s*(?:is|are)?\s*(?:equal to|equals|given by|defined (?:as|by)|calculated (?:as|by|using)|expressed as|written as|equivalent to|is|=)\s*:?\s*$", re.I)
CASE = re.compile(r"\b(?:for|if|when|in) (?:an? |the )?((?:[\w-]+ ){0,5}[\w-]+)", re.I)
LIST_ITEM = re.compile(r"^\s*(?:[(]?(\d{1,2})[.)]|(?:step|stage|phase)\s+(\d{1,2}|one|two|three|four|five|six)\b[:.]?)\s+(?=\S)", re.I)
ORDER = {w: i + 1 for i, ws in enumerate((("first", "1st", "one"), ("second", "2nd", "two"), ("third", "3rd", "three"), ("fourth", "4th", "four"), ("fifth", "5th", "five"), ("sixth", "6th", "six"))) for w in ws}


def show(tex):
    return "$" + tex + "$"


# ---------- what a page says ----------
class Line:
    """One equation or expression on a page, with the words around it."""
    __slots__ = ("tex", "pairs", "sides", "before", "after", "row", "atomic")

    def __init__(self, tex, before, after, row):
        self.tex, self.before, self.after, self.row = tex, before, after, row
        self.pairs = [p for w in (False, True) for p in A.pairs(tex, w)]
        self.sides = A.sides(tex)
        names = [s for x in self.sides for s in A.symbols_in(x)]
        index = {s.partition("_")[2] for s in names}
        if len(index) == 1 and index.pop().isdigit():                                       # R_1 = L_1/(k_1 A_1) holds for any layer: R = L/(kA)
            free = lambda x: renamed(x, {s: s.partition("_")[0] for s in names})
            self.pairs = self.pairs + [(free(l), free(r)) for l, r in self.pairs]
        self.atomic = all(simple(x) for x in self.sides)                       # x = 0 or T = T_1: a condition, not a law


def simple(node):
    return node[0] in ("s", "n") or node[0] == "-" and simple(node[1])


class Facts:
    def __init__(self, text):
        self.vocab = M.vocabulary(text)
        self.text = M.mark(text, self.vocab, False)
        self.rows = [r for r in self.text.split("\n")]
        self.lines, self.struck, self.live, self.names = [], [], [], {}
        last = ""                                                               # the last words above, which name the equations below them
        for k, row in enumerate(self.rows):
            cells = list(SEGMENT.finditer(row))
            for i, m in enumerate(cells):
                body = M.tidy(m.group(1) or m.group(2))
                before = row[cells[i - 1].end() if i else 0:m.start()].strip()
                after = row[m.end():cells[i + 1].start() if i + 1 < len(cells) else len(row)].strip()
                if after[:1] in ".;" or i + 1 < len(cells) and re.search(r"[.;:]", after):
                    after = re.split(r"[.;:]", after)[0]
                if i and not stems(before) and self.lines:
                    before = self.lines[-1].before if self.lines[-1].row == k else before
                alone = [M.tidy(x.group(1) or x.group(2)) for x in cells[:i] if re.fullmatch(r"\s*(\\?[A-Za-z]+)(_\{?\w+\}?)?\s*", x.group(1) or x.group(2))]
                if body.startswith("=") and alone:                                          # "$R$ is the resistance of the solid $= B/k$"
                    body = alone[-1] + " " + body
                for p in M.pieces(body):
                    tex = re.sub(r"^=|\s*=$", "", p).strip()
                    if tex:
                        self.lines.append(Line(tex, before if stems(before) else last, after, k))
                struck = re.findall(r"\\cancel\s*\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}", body)
                self.struck += [bag(x) for x in struck if bag(x)]
                rest = re.sub(r"\\cancel\s*\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}", " ", body)
                self.live += [bag(x) for x in re.findall(r"\\text\s*\{([^{}]*)\}", rest) if len(bag(x)) > 1]
            w = words_only(row).strip()
            if stems(w):
                last = w
        self._names()

    def _names(self):
        """What the page calls its symbols: "s = one-half slab thickness", "$q_r$ (heat flux)" and "x_2 - x_1 = B = \\text{thickness}"."""
        for l in self.lines:
            ws = [x[1][2:] for x in l.sides if x[0] == "s" and x[1].startswith("w:")]
            for x in l.sides:
                if x[0] == "s" and not x[1].startswith("w:") and ws:
                    self.names.setdefault(x[1], []).append(ws[0])
            if len(l.sides) == 2 and l.sides[0][0] == "s" and l.sides[1][0] == "*":                 # x = \frac{1}{2} \text{ thickness}
                w = [y[1][2:] for y in l.sides[1][1] if y[0] == "s" and y[1].startswith("w:")]
                k = [y for y in l.sides[1][1] if not (y[0] == "s" and y[1].startswith("w:"))]
                if w and k and all(not A.symbols_in(y) for y in k):
                    self.names.setdefault(l.sides[0][1], []).append({0.5: "half ", 2.0: "twice "}.get(round((A.value(("*", k), 1) or 0).real, 6), "") + w[0])
        for row in self.rows:
            m = re.match(r"\s*(?:where |let |and )?\$([^$=]{1,40}?)\s*=?\s*\$\s*(?:=|is|:|,)?\s*([A-Za-z][^$.;]{3,60})", row)
            if m and (p := A.sides(m.group(1))) and p[0][0] == "s" and len(p) == 1:
                self.names.setdefault(p[0][1], []).append(A.words(m.group(2))[2:])


def titles(text):
    """The title lines at the top of a page."""
    out = []
    for r in [r for r in text.split("\n") if r.strip()][:5]:
        if "$" in r or len(r.split()) > 9 or re.search(r"[.;:,]\s*$", r):
            break
        out.append(r)
    return out


def bag(s):
    """All the words of a term, small ones such as "in" and "out" too."""
    return frozenset(stem(t) for t in tokens(plain(re.sub(r"\\text", "", s))) if t not in ("the", "a", "an", "of", "by", "text", "left", "right"))


@lru_cache(2048)
def facts(text):
    return Facts(text)


def renamed(node, names):
    if node[0] == "s":
        return ("s", names.get(node[1], node[1]))
    return tuple([renamed(y, names) if isinstance(y, tuple) else y for y in x] if isinstance(x, list) else renamed(x, names) if isinstance(x, tuple) else x for x in node)


def spoken(node, f):
    """A tree with the page's symbols in place of words such as \\text{thickness}, when only one symbol has that name."""
    out = {}
    for s in A.symbols_in(node):
        if s.startswith("w:"):
            want = {stem(w) for w in s[2:].split()}
            hits = [k for k, vs in f.names.items() if any(want <= {stem(w) for w in v.split()} for v in vs)]
            if len(set(hits)) == 1:
                out[s] = hits[0]
    return renamed(node, out) if out else node


class Source:
    """A card's page, with the rest of its file for equations that the page only refers to."""
    def __init__(self, page, others=(), clean=lambda p: p["text"]):
        self.page, self.f = page, facts(clean(page))
        self.others = [(o, facts(clean(o))) for o in others if o["id"] != page["id"]]
        self.others.sort(key=lambda x: abs(x[0].get("no", 0) - page.get("no", 0)))
        self.memo = {}

    def on_page(self, tex):
        """Is this equation on the page, however it is written?"""
        return self._in(self.f, tex)

    @staticmethod
    def _in(f, tex):
        for wide in (False, True):
            want = A.pairs(tex, wide)
            if not want:
                continue
            want = [(spoken(l, f), spoken(r, f)) for l, r in want]
            if all(any(A.follows(t, p) for l in f.lines for p in l.pairs) for t in want[:4]):
                return True
        k = A.maths_key(tex)
        return bool(k) and "=" in k and any(A.written_in(k, A.maths_key(l.tex)) for l in f.lines)

    def related(self, o, said):
        """May an equation on another page back up this card? Not if that page is about a different case the card doesn't name."""
        heads = lambda p: {s for r in titles(p["text"]) for s in stems(r)}
        other = heads(o) - heads(self.page) - set(stems(said))
        return not {w for w in other if not w[0].isdigit()} or abs(o.get("no", 0) - self.page.get("no", 0)) <= 1 and o["source"] == self.page["source"] and len(other) <= 1

    def supports(self, tex, said=""):
        """"page", "file" or "worked out" if the notes back up this equation, or "" if they don't."""
        if tex in self.memo:
            return self.memo[tex]
        out = self.given(tex)
        if out is not None:
            self.memo[tex] = out
            return out
        out = ""
        if self.on_page(tex):
            out = "page"
        else:
            hit = next((o for o, f in self.others if self._in(f, tex) and self.related(o, said)), None)
            if hit:
                out = "file"
            elif self.worked_out(tex):
                out = "worked out"
        self.memo[tex] = out
        return out

    def given(self, tex):
        """For a value such as k = 26: "page" if the page has it, "" if the page gives this symbol another value, None for anything else."""
        s = A.sides(tex)
        if len(s) != 2 or not A.is_equation(tex) or s[0][0] != "s" or A.symbols_in(s[1]) - {"degree"}:
            return None
        v, seen = A.value(s[1], 1), [A.value(l.sides[1], 1) for l in self.f.lines if len(l.sides) == 2 and l.sides[0] == s[0] and not A.symbols_in(l.sides[1]) - {"degree"}]
        if seen:
            return "page" if any(A.near(v, x) for x in seen) else ""
        return "page" if numbers(tex) - numbers(s[0][1]) <= numbers(self.f.text) else None

    def worked_out(self, tex):
        """Does it follow from two equations of the page?"""
        want = A.pairs(tex)
        laws = [p for l in self.f.lines if not l.atomic for p in l.pairs]
        laws = list({repr(p): p for p in laws}.values())[:24]
        return bool(want) and all(any(A.derives(t, a, b) for i, a in enumerate(laws) for j, b in enumerate(laws) if i != j) for t in want[:2])

    def same_solution(self, tex):
        """The page's general solution, with its constants named differently."""
        return next((l.tex for l in self.f.lines if len(l.pairs) and A.same_family(tex, l.tex)), "")

    def places(self, tex):
        """Where an expression without an equals sign stands on the page."""
        s = A.sides(tex)
        if len(s) != 1:
            return []
        want = spoken(s[0], self.f)
        out = [l for l in self.f.lines if any(A.same_value(want, x) for x in l.sides)]
        typed = re.sub(r"\((\w+)\)", r"\1", flat(tex)).replace(" ", "")               # "is k/B" in a sentence, which nothing marks as maths
        if not out and has_signs(typed) and re.fullmatch(r"[\w/+-]+", typed):
            for k, row in enumerate(self.f.rows):
                if m := re.search(r"(?<![\w/+-])" + re.escape(typed) + r"(?![\w/^])", words_only(row)):
                    out.append(Line(tex, row[:m.start()].strip(), "", k))
        return out


# ---------- what a card says ----------
def inside(key, whole):
    """Does this written form stand in the other one as itself? "k x" doesn't stand in "q = -k x"."""
    return any(not re.search(r"\\[A-Za-z]*$", whole[:m.start()]) and not (key[:1] != "-" and whole[:m.start()].rstrip()[-1:] == "-") for m in re.finditer(re.escape(key), whole))


def holds(text, part):
    """Is this part in the text, with its signs?"""
    if not compact(part) or compact(part) not in compact(text):
        return False
    f = formula(part)
    if not f:
        return not has_signs(part) or signs(part) in signs(text)
    key = A.maths_key(f)
    found = [A.maths_key(m.group(1) or m.group(2)) for m in SEGMENT.finditer(M.mark(str(text or ""), None, False))]
    return any(inside(key, w) for w in found) or not has_signs(part) and not found


def flipped(text, page):
    """Equations of a text that the page has with other signs: the words and numbers are the same, a minus sign isn't."""
    out = []
    there = [M.tidy(m.group(1) or m.group(2)) for m in SEGMENT.finditer(M.mark(str(page or ""), None, False))]
    there = [(p, compact(p)) for t in there for p in M.pieces(t)]
    for m in SEGMENT.finditer(M.mark(str(text or ""), None, False)):
        for p in M.pieces(M.tidy(m.group(1) or m.group(2))):
            twins = [q for q, k in there if k == compact(p)]
            if A.maths_key(p) and has_signs(p) and twins and not any(signs(q) == signs(p) or same_maths(show(q), show(p)) for q in twins):
                out.append((p, twins[0]))
    return out


def equations_in(text):
    """The equations of a field, also when words join their two sides: "$q/A$ is equal to $k x$"."""
    out, segs, text = [], list(SEGMENT.finditer(str(text or ""))), str(text or "")
    for i, m in enumerate(segs):
        body = M.tidy(m.group(1) or m.group(2))
        for p in M.pieces(body):
            if "=" in p and A.maths_key(p).strip("="):
                out.append(p)
        if "=" in body:
            continue
        gap = text[segs[i - 1].end() if i else 0:m.start()]
        if i and LINK.match(gap):
            left = M.tidy(segs[i - 1].group(1) or segs[i - 1].group(2))
            if "=" not in left:
                out.append(f"{left} = {body}")
        elif w := re.search(r"(?:^|\s)([A-Za-z]|[" + "".join(M.GREEK) + r"])\s+((?:is|are)\s+(?:defined as|given by|equal to|calculated as|expressed as))\s*$", gap):
            out.append(f"{M.tidy(w.group(1))} = {body}")
    return [re.sub(r"\s+", " ", x) for x in out]


def parts_of(choice):
    """The equations or expressions of a choice that is maths apart from a word or two, or []."""
    if len([w for w in stems(words_only(choice)) if not w[0].isdigit()]) > 1:
        return []
    return [p for m in SEGMENT.finditer(choice) for p in M.pieces(M.tidy(m.group(1) or m.group(2)))]


def is_law(tex):
    """An equation with something to compare, not a bare condition such as x = 0."""
    return A.is_equation(tex) and any(not simple(s) for s in A.sides(tex))


def same_maths(a, b):
    """Two choices that are the same equation or expression written differently."""
    pa, pb = M.alone(a), M.alone(b)
    if not pa or not pb:
        return False
    if A.is_equation(pa) and A.is_equation(pb):
        return A.same_equation(pa, pb) and A.same_equation(pb, pa)
    for wide in (False, True):                                          # k/hx is read both ways, as k/(hx) and as (k/h)x
        sa, sb = A.sides(pa, wide), A.sides(pb, wide)
        if len(sa) == len(sb) and sa and [r for r, _ in A.parse(pa, wide)] == [r for r, _ in A.parse(pb, wide)] and (len(sa) == 1 or not A.is_equation(pa)) and all(A.same_value(x, y) for x, y in zip(sa, sb)):
            return True
    return False


def formula(s):
    """The LaTeX of a text that is only maths, even if nobody marked it, or "". """
    s = str(s or "").strip()
    a = M.mark(s)
    if M.alone(a):
        return M.alone(a)
    if re.search(r"[=\\_^/<>]", s) and not [w for w in re.findall(r"(?<!\\)\b[A-Za-z]{4,}", re.sub(r"\\(?:text|mathrm|frac|operatorname)\s*\{[^{}]*\}", " ", s)) if w.lower() not in M.FUNCS]:
        return M.alone(M.mark("$" + s.strip("$") + "$"))
    return ""


def letters_used(tex):
    return {s for x in A.sides(tex) for s in A.symbols_in(x)}


def alike(a, b):
    """The same answer: the same words with the same signs, or the same maths written another way. q = -k x and q = k x are not alike,
    and neither are \\frac{a}{b} c and \\frac{a}{b c}."""
    fa, fb = formula(a), formula(b)
    if fa and fb:
        if A.maths_key(fa) == A.maths_key(fb):
            return True
        if A.parse(fa) and A.parse(fb):
            return same_maths(show(fa), show(fb))
        return same_text(a, b) and re.findall(r"[()]", flat(fa)) == re.findall(r"[()]", flat(fb))
    if not same_text(a, b):
        return False
    pa, pb = ([M.tidy(m.group(1) or m.group(2)) for m in SEGMENT.finditer(M.mark(str(x)))] for x in (a, b))
    return len(pa) != len(pb) or all(A.maths_key(x) == A.maths_key(y) or not (A.parse(x) and A.parse(y)) or same_maths(show(x), show(y)) for x, y in zip(pa, pb))


def one_side(a, b):
    """One is an expression and the other gives it a name: "-k x" and "q = -k x"."""
    fa, fb = formula(a), formula(b)
    if not fa or not fb or ("=" in fa) == ("=" in fb):
        return False
    e, x = (fa, fb) if "=" in fa else (fb, fa)
    s, t = A.sides(e), A.sides(x)
    return len(t) == 1 and len(s) >= 2 and simple(s[0]) and s[0][0] != "n" and any(A.same_value(t[0], y) for y in s[1:])


def meant(answer, choices):
    """The choice a second reader's answer stands for, even if it writes the equation another way, or None."""
    a = str(answer or "").strip()
    if not any(re.match(r"\(?[A-Da-d][.)]\s", x) for x in choices):
        a = re.sub(r"^\(?[A-Da-d][.)]\s+", "", a)
    hits = [x for x in choices if x.strip() == a] or [x for x in choices if alike(a, x)]
    if not hits and formula(a):
        hits = [x for x in choices if one_side(a, x)]
        if not hits and "=" not in formula(a):                                    # one whole side of one choice
            t = A.sides(formula(a))
            if len(t) == 1 and not simple(t[0]):
                hits = [x for x in choices if M.alone(x) and any(A.same_value(t[0], y) for y in A.sides(M.alone(x)))]
                if not hits and len(A.symbols_in(t[0])) >= 2:                    # a part that stands in one choice only, with its sign
                    hits = [x for x in choices if M.alone(x) and inside(A.maths_key(formula(a)), A.maths_key(M.alone(x)))]
    if len(hits) != 1 and len(unmarked(a)) > 2:                                   # the same text, with its backslashes or dollar signs lost
        hits = [x for x in choices if unmarked(x) == unmarked(a)]
    return hits[0] if len(hits) == 1 else None


def unmarked(s):
    """A choice without LaTeX's own marks. Every letter, number, sign and bracket stays."""
    s = re.sub(r"\\?\b(?:left|right|text|mathrm|mathbf|displaystyle)\b", "", str(s or ""))
    return re.sub(r"\\?\b(?:bullet|cdot)\b|[\u00b7\u2022\u22c5]", "*", s).translate(str.maketrans("", "", "\\$ {}\t\n"))


def label(l):
    return set(stems(l.before + " " + l.after))


def tells_apart(question, mine, his):
    """Does the question use a word that belongs to the answer's equation and not to the other one?"""
    q = set(stems(words_only(question)))
    a, b = label(mine), label(his)
    only_a, only_b = {w for w in a if not shared({w}, b)}, {w for w in b if not shared({w}, a)}
    return len(shared(only_a, q)) > len(shared(only_b, q))


def multiple_choice(c, src):
    """(reasons, choices whose equations were compared, True if the page settles the card)"""
    why, q, ans = [], c["question"], c["answer"]
    rest = [x for x in c["choices"] if x != ans]
    negative = bool(NEGATIVE.search(q))
    mine = parts_of(ans)
    seen = {x for x in c["choices"] if parts_of(x) and any(A.parse(p) for p in parts_of(x)) and not (len(parts_of(x)) == 1 and all(simple(s) for s in A.sides(parts_of(x)[0])))}
    for x in rest:
        if same_maths(ans, x):
            why.append(f"Two choices say the same thing in different ways, so both are right: {ans} and {x}." if not negative else f"Two choices are the same thing written differently: {ans} and {x}.")
        elif not negative and M.alone(ans) and M.alone(x) and A.same_family(M.alone(ans), M.alone(x)):
            why.append(f"These two choices have the same form, because the constants can be any numbers: {ans} and {x}.")
    if not mine or ans not in seen:
        return why, seen, False
    laws = [p for p in mine if is_law(p)]
    if negative and CORRECT.search(q) and laws:
        good = [p for p in laws if src.supports(p, q)]
        if len(good) == len(laws):
            why.append(f"Your notes give {show(laws[0])} as a right equation, but the card says it is the wrong one.")
        bad = [x for x in rest if x in seen and not all(src.supports(p, q) for p in parts_of(x) if is_law(p))]
        for x in bad[:1]:
            why.append(f"Your notes don't show that this other choice is right, so it may be a second answer: {x}.")
        return why, seen, not why and len(seen) == len(c["choices"])
    if negative:
        return why, seen, False
    if laws:
        ok = all(src.supports(p, q) for p in laws)
        right = [x for x in rest if (e := [p for p in parts_of(x) if is_law(p)]) and all(src.supports(p, q) for p in e)] if not ok else []
        if not ok and right:
            why.append(f"Your notes give a different choice: {right[0]}. The card's answer, {ans}, isn't in them.")
        for x in rest if ok else []:
            e = [p for p in parts_of(x) if is_law(p)]
            if not e or any(x in w for w in why) or not all(src.on_page(p) for p in e):
                continue
            a, b = place(src, laws[0]), place(src, e[0])
            if not a or not b or left(laws[0]) != left(e[0]) and len(shared(label(a), label(b))) < 0.5 * max(len(label(a)), len(label(b)), 1):
                continue                                                                # equations for different things: the question says which one it wants
            case = CASE.search(b.before) if b.before != a.before else None
            if case and not shared(set(stems(case.group(1))) - label(a), set(stems(q))) and not CASE.match(a.before) and "for a" not in a.before.lower():
                why.append(f"Your notes give more than one equation for this. Another choice, {x}, holds \"{b.before[:70]}\", and the question doesn't say which case it means.")
            elif not tells_apart(q, a, b):
                why.append(f"Another choice is also an equation in your notes: {x}.")
        return why[:3], seen, ok and not why and len(seen) >= len(c["choices"]) - 1
    # expressions without an equals sign
    if len(mine) == 1:
        at = src.places(mine[0])
        for x in rest:
            px = parts_of(x)
            if x not in seen or len(px) != 1 or "=" in px[0] or any(x in w for w in why):
                continue
            there = src.places(px[0])
            s, t = A.sides(mine[0]), A.sides(px[0])
            twin = len(s) == len(t) == 1 and (A.placed(s[0]) or A.placed(t[0])) and A.same_value(A.unplaced(s[0]), A.unplaced(t[0]))
            if twin and not re.search(r"\b(in|into|enter\w*|inlet|input|incoming|out|leav\w*|outlet|output|exit\w*|start|end|left|right|before|after|initial|final)\b(?! the\b| a\b| an\b| this\b)", words_only(q), re.I) \
                    and not any(tells_apart(q, a, b) for a in at for b in there):
                why.append(f"This choice is the same term at another place, and the question doesn't say which one it means: {x}.")
            elif at and there and not any(tells_apart(q, a, b) for a in at for b in there) and all(shared(label(b) - label(a), set(stems(words_only(q)))) for a in at for b in there):
                why.append(f"The words of the question fit another choice better in your notes: {x}.")
            elif not at and there and any(set(stems(words_only(q))) & label(b) for b in there):
                why.append(f"Your notes have a different choice, {x}, and not the card's answer, {ans}.")
        return why[:3], seen, bool(at) and not why and len(seen) >= len(c["choices"]) - 1
    return why[:3], seen, False


def left(tex):
    s = A.sides(tex)
    return A.key(s[0]) if s else tex


def place(src, tex):
    """The line of the page that holds this equation."""
    want = A.pairs(tex)
    return next((l for l in src.f.lines if want and all(any(A.follows(t, p) for p in l.pairs) for t in want[:3])), None)


def in_words(phrase, sentence):
    """Is this phrase in the sentence outside its equations, or as a whole equation?"""
    return holds(sentence, phrase)


def swap(tex, old, new):
    """An equation with one part replaced, with and without brackets around the new part."""
    keep = lambda x: re.sub(r"\\text\s*\{[^{}]*\}", lambda m: m.group().replace(" ", "~"), re.sub(r"\\(?:mathrm|text)\s*\{(\w{1,3})\}", r"\1", M.tidy(x)))      # spaces between words matter
    a, b, c = ("".join(re.sub(r"\\(left|right|cdot|,|;|!)(?![A-Za-z])", "", keep(x)).split()) for x in (tex, old, new))
    if not b or b not in a or b == c:
        return []
    k = [m.start() for m in re.finditer(re.escape(b), a) if not (b[-1].isalnum() and re.match(r"[_^]" if len(b) == 1 else r"_", a[m.end():m.end() + 1] or " ") and a[m.end():m.end() + 1] == "_")]
    out = []
    for p in k:
        gap = lambda s: re.sub(r"(\\[A-Za-z]+)(?=[A-Za-z])", r"\1 ", s)
        for mid in (c, "(" + c + ")"):
            s = a[:p] + " " + mid + " " + a[p + len(b):]
            out.append(_spaced(s).replace("~", " "))
    return out


def _spaced(s):
    """Puts back the space that LaTeX needs between a command and a letter."""
    known = sorted(list(M.GREEK.values()) + ["frac", "dfrac", "tfrac", "sqrt", "partial", "infty", "nabla", "exp", "ln", "log", "sin", "cos", "tan", "sinh", "cosh", "tanh", "int", "sum", "lim", "bar", "dot", "hat", "overline", "text", "mathrm",
                                             "times", "big", "bigg", "Big", "Bigg", "rightarrow", "to", "circ", "cancel", "le", "ge", "approx", "cdots", "ldots", "pm"], key=len, reverse=True)
    return re.sub(r"\\(" + "|".join(known) + r")", r"\\\1 ", s)


def statement(c, src):
    """(reasons, True if the page proves the card) for a true-or-false card. Fills in the wrong part of the statement if the AI
    left it out and the equations show what it is."""
    why, q, fix = [], c["question"], c.get("correction") or ""
    eqs = [e for e in equations_in(q)]
    laws = [e for e in eqs if is_law(e)]
    if c["answer"] == "true":
        for e in eqs:
            if not src.supports(e, q):
                other = src.same_solution(e)
                if other:
                    continue
                why.append("This equation isn't written this way on the page: " + show(e))
                break
        return why, not why and bool(laws) and definition(q, laws, src)
    if c["type"] != "mtf":
        return why, False
    held = [e for e in laws if src.supports(e, q)]
    wrong = c["accept"][0] if c["accept"] else ""
    fixes = [p for m in SEGMENT.finditer(fix) for p in M.pieces(M.tidy(m.group(1) or m.group(2)))]
    whole = [p for p in fixes if is_law(p)]
    part = M.alone(fix) if fixes and not whole and M.alone(fix) else ""
    old = M.alone(wrong) or (wrong if re.fullmatch(r"[A-Za-z]\w?|.*[=/+\\_].*", wrong.strip()) else "")
    made = [s for e in laws or eqs for s in swap(e, old, part or fix)] if old and (part or len(fix) <= 3) else []
    loose = [M.tidy(m.group(1) or m.group(2)) for m in SEGMENT.finditer(q)] if part and not old else []           # which part should the correction replace?
    found = next((x for x in loose if len(A.sides(x)) == 1 and any(src.supports(s, q) for e in laws for s in swap(e, x, part))), "") if loose else ""
    if held and not fixes and wrong and not old:
        return why, False                                                             # the mistake is in the words, and the equation is right
    if held and (not wrong or old and made or whole):
        if not (whole and not all(e in held for e in laws)):
            why.append("The card says this is false, but your notes give the same equation: " + show(held[0]))
            return why, False
    if not eqs and loose_part(q) and (not wrong or old and A.maths_key(old) in A.maths_key(loose_part(q))):
        at = src.places(loose_part(q))
        if any(label(l) and len(shared(label(l), set(stems(words_only(q))))) >= 0.6 * len(label(l)) for l in at):
            why.append("The card says this is false, but your notes give the same thing: " + show(loose_part(q)))
            return why, False
    if not held and laws and (same := src.same_solution(laws[0])):
        why.append(f"The card says this is false, but it has the same form as {show(same)} in your notes, because the constants can be any numbers.")
    ok = bool(whole) and all(src.supports(p, q) for p in whole) or any(src.supports(s, q) for s in made) or bool(found)
    if (whole or made) and not ok and not why:
        bad = whole[0] if whole else made[0]
        why.append("With the correction put in, the equation still isn't one your notes give: " + show(bad))
    if ok and not wrong:
        if found:
            c["accept"] = [show(found)]
        elif len(laws) == 1:
            c["accept"] = [show(laws[0])]
    return why, ok and not why and bool(laws) and not held and shares_left(laws, whole or made or [laws[0]])


def loose_part(q):
    """The only expression in a statement, if it has just one."""
    xs = [M.tidy(m.group(1) or m.group(2)) for m in SEGMENT.finditer(q)]
    xs = [x for x in xs if len(A.sides(x)) == 1 and not simple(A.sides(x)[0])]
    return xs[0] if len(xs) == 1 else ""


def shares_left(a, b):
    return any(left(x) == left(y) for x in a for y in b)


def definition(q, laws, src):
    """True if a true statement only gives the name, the equation and the meaning of its symbols, and the page backs up all three:
    "The Biot number is defined as $Bi = hx/k$, where $x$ is the volume-to-surface-area ratio"."""
    if len(laws) != 1 or not src.on_page(laws[0]):
        return False
    m = re.match(r"^\s*(?:the |an? )?([\w\s'’-]{3,60}?)\s*(?:\$[^$=]+\$\s*)?(?:is|are)\s+(?:defined as|given by|calculated as|expressed as)\s+\$[^$]*=[^$]*\$\s*(?:,?\s*where\s+(.*))?[.\s]*$", q, re.I)
    if not m:
        return False
    at = place(src, laws[0])
    if at is None:
        return False
    window = " ".join(src.f.rows[max(0, at.row - 2):at.row + 2])
    if fill(stems(m.group(1)), window) < 0.99:
        return False
    if not m.group(2):
        return True
    for clause in re.split(r"\s*(?:,|\band\b)\s*(?=\$|[A-Za-z]\s+is\b)", m.group(2)):
        d = re.match(r"\$?([^$]+?)\$?\s+(?:is|=|are)\s+(?:the |an? )?(.+)$", clause.strip())
        if not d:
            return False
        sym = A.maths_key(M.tidy(d.group(1)))
        want = [w for w in stems(d.group(2)) if w not in ("ratio", "value", "charact")]
        rows = [r for r in src.f.rows if any(sym == A.maths_key(n) for l in SEGMENT.findall(r) for n in re.findall(M.SYMBOL.pattern + r"|[A-Za-z]", l[0] or l[1]) and symbols_of(l[0] or l[1]))]
        if not want or not any(fill(want, r) >= 0.99 for r in rows):
            return False
    return True


def symbols_of(tex):
    """The symbols in a piece of LaTeX, each as LaTeX."""
    t = M.tidy(tex)
    out = [m.group().strip() for m in M.SYMBOL.finditer(t)]
    return out + re.findall(r"(?<![A-Za-z\\])[A-Za-z](?![A-Za-z_])", t)


def quote_holds(evidence, src):
    """True if a quote is only equations, and the page has every one of them."""
    if len([w for w in stems(words_only(evidence)) if not w[0].isdigit()]) > 2:
        return False
    eqs = [p for m in SEGMENT.finditer(evidence) for p in M.pieces(M.tidy(m.group(1) or m.group(2))) if A.is_equation(p)]
    eqs = [re.sub(r"\\text\s*\{\s*\([^{}]*\)\s*\}", "", e) for e in eqs]
    return bool(eqs) and all(src.on_page(e) or src.same_solution(e) for e in eqs)


# ---------- lists, headings and terms struck out ----------
def struck_out(c, src):
    """(reasons, settled) for a question about the terms of an equation where the page crosses some of them out."""
    f = src.f
    if not f.struck:
        return [], False
    asks = re.search(r"\b(cross(ed)? out|cancel\w*|struck|neglected|dropped|eliminated)\b", c["question"], re.I)
    negative = NEGATIVE.search(c["question"])
    if not asks and not (negative and re.search(r"\b(term|part|included|appear|component)\b", c["question"], re.I)):
        return [], False
    state = {}
    for x in c["choices"]:
        b = bag(x)
        state[x] = "out" if b in f.struck and b not in f.live else "in" if b in f.live else None
    if sum(v is not None for v in state.values()) < 3:
        return [], False
    want = ("in" if negative else "out") if asks else "out"
    fits = [x for x in c["choices"] if state[x] == want or state[x] is None and want == "out" and not asks]
    if c["answer"] not in fits:
        return [f"On the page this term is {'not ' if want == 'out' else ''}crossed out, so it doesn't fit the question: \"{c['answer'][:80]}\"."], False
    more = [x for x in fits if x != c["answer"]]
    if more:
        return [f"The page {'also crosses out' if want == 'out' else 'also keeps'} \"{more[0][:80]}\", so there is a second right answer."], False
    return [], None not in state.values()


def wrong_heading(c, src):
    """In "which is NOT a boundary condition", a wrong choice that the page lists under another heading also fits."""
    if not NEGATIVE.search(c["question"]):
        return ""
    rows, q = src.f.rows, set(stems(words_only(c["question"])))
    head = lambda r: 0 < len(r.split()) <= 6 and "$" not in r and not re.search(r"[.;,]\s*$", r) and stems(r)

    def under(x):
        want = [A.maths_key(p) for p in parts_of(re.sub(r"\b(at|and|when|for)\b", " ", x))]
        for k, r in enumerate(rows):
            keys = [A.maths_key(p) for m in SEGMENT.finditer(r) for p in M.pieces(M.tidy(m.group(1) or m.group(2)))]
            if want and all(w in keys for w in want) or not want and stems(x) and not head(r) and fill(stems(x), r) >= 0.99:
                return next((rows[j].strip() for j in range(k - 1, -1, -1) if head(rows[j])), "")
        return ""
    heads = {x: under(x) for x in c["choices"] if x != c["answer"]}
    main = Counter(h for h in heads.values() if h).most_common(1)
    if not main or main[0][1] < 2:
        return ""
    name = main[0][0]
    for x, h in heads.items():
        only, his = set(stems(name)) - set(stems(h)), set(stems(h)) - set(stems(name))
        if h and h != name and only & q and his and not his & q:
            return f"Your notes list {x} under \"{h}\", not under \"{name}\", so it also fits the question."
    return ""


def numbered(text):
    out, cur = {}, None
    for r in text.split("\n"):
        m = LIST_ITEM.match(r)
        if m:
            n = m.group(1) or m.group(2)
            cur = int(n) if n.isdigit() else ORDER.get(n.lower())
            out[cur] = r[m.end():]
        elif cur and r.strip():
            out[cur] += " " + r
    return out


def step_settled(c, page_text):
    """True if the question asks for the second step (or the third ...) and only the answer fits that item of the page's list."""
    m = re.search(r"\b(first|second|third|fourth|fifth|sixth|1st|2nd|3rd|4th|5th|6th)\s+(step|stage|phase)\b|\b(?:step|stage|phase)\s+(\d|one|two|three|four|five|six)\b", c["question"], re.I)
    if not m or c["type"] != "mc" or NEGATIVE.search(c["question"]):
        return False
    w = (m.group(1) or m.group(3)).lower()
    n, items = int(w) if w.isdigit() else ORDER.get(w), numbered(page_text)
    if n not in items or len(items) < 2:
        return False

    def home(x):
        s = {i: fill(stems(x), t) for i, t in items.items()}
        best = max(s.values())
        top = [i for i, v in s.items() if v >= best - 0.01]
        return top[0] if len(top) == 1 and best >= 0.5 else None
    return home(c["answer"]) == n and all(home(x) != n for x in c["choices"] if x != c["answer"])


# ---------- what the words say ----------
def sentences(text):
    flat_ = re.sub(r"[ \t]*\n(?=\s*(?:\n|[•▪●○◦■–—-]\s|\d{1,2}[.)]\s))", ". ", text)
    flat_ = re.sub(r"\s*\n\s*", " ", flat_)
    return [s.strip() for s in re.split(r"(?<=[a-z)\]”\"0-9][.!?])\s+(?=[A-Z\"“$])|(?<=\. )\. ", flat_) if len(stems(s)) >= 3]


RUNNING_HEAD = re.compile(r"^\W*(?:\d{1,4}\s+(?:chapter|section|part|unit|\u00a7)\b.*|(?:chapter|section|part|unit|\u00a7)\s?[\d.]+.{0,90}\s\d{1,4})\s*$", re.I)
EXAMPLE_HEAD = re.compile(r"^\W*(?:example|problem|exercise)\s+\d[\d.\-\u2013]*[a-z]?\b[^.?!]{0,60}$", re.I)


def without_titles(text):
    """The page without its running head and the titles of its examples, which are names and not sentences."""
    out, after = [], False
    for l in text.split("\n"):
        t = l.replace("**", "").strip()
        head = bool(RUNNING_HEAD.match(t) or EXAMPLE_HEAD.match(t))
        if not head and not (after and t and not re.search(r"[.?!]\s*$", t)):
            out.append(l)
        after = bool(EXAMPLE_HEAD.match(t)) or after and not t
    return "\n".join(out)


def another_sentence(c, text):
    """The question repeats one sentence of the notes, but the answer comes from a different one."""
    if c["type"] not in ("mc", "id") or NEGATIVE.search(c["question"]):
        return ""
    text = without_titles(text)
    rest = [set(stems(x)) for x in c.get("choices") or [] if x != c["answer"]]
    own = set(stems(c["answer"]))
    own -= set().union(*rest) if rest else set()
    ask = [w for w in dict.fromkeys(stems(c["question"])) if w not in own and not w[0].isdigit()]
    ss = sentences(text)
    top = {s for r in titles(text) for s in stems(r)}
    if len(ask) < 5 or not own or len(ss) < 2 or shared(own, top):                       # the answer is what the whole page is about
        return ""
    cover = [fill(ask, s) for s in ss]
    k = max(range(len(ss)), key=cover.__getitem__)
    has = lambda s: bool(shared(own, set(stems(s))))
    mine = max((v for v, s in zip(cover, ss) if has(s)), default=None)
    nxt = ss[k + 1] if k + 1 < len(ss) else ""
    if mine is None or has(ss[k]) or cover[k] < 0.7 or cover[k] * len(ask) < 5 or cover[k] - mine < 0.25 or re.match(r"(This|These|It|They|Such|Its|Their)\b", nxt) and has(nxt):
        return ""
    return f"The question repeats this sentence of your notes, which isn't about the answer: \"{ss[k][:170]}\"."


CAUSE = re.compile(r"\b(?:derived|obtained|deduced|follows?|results?|arises?|comes?|originates?)(?: directly)? from (.+)|\b(?:caused by|due to|because of|driven by|governed by|the result of) (.+)", re.I)
BROAD = set("equat law expres formula method theory princip model process approac relatio basic general".split()) | {stem(w) for w in ("equation", "expression", "principle", "relationship", "balance", "number", "value", "state", "system")}


def unsupported_cause(c, body):
    """A true statement says one thing comes from another, but the page never mentions the other."""
    if c["type"] not in ("tf", "mtf") or c["answer"] != "true":
        return ""
    m = CAUSE.search(words_only(c["question"]))
    if not m:
        return ""
    what = re.split(r"[.,;:]|\b(?:using|by|with|when|where|which|that|and|at|in|for)\b", m.group(1) or m.group(2))[0]
    want = [w for w in stems(what) if w not in BROAD] or stems(what)
    if not want or fill(want, body) >= 0.5:
        return ""
    return f"The card says this comes from \"{what.strip()}\", but the page doesn't say that."


PER = re.compile(r"\bper (?:unit )?(area|volume|length|mass|time|mole|square \w+|cubic \w+|person|capita|year|day|hour)\b", re.I)


def per_what(c):
    """The explanation says "per unit area" and the question doesn't, or the other way round for the answer's own notes."""
    if c["type"] not in ("mc", "id"):
        return ""
    m = PER.search(c.get("explanation") or "")
    q = c["question"] + " " + c["answer"]
    if not m or PER.search(q) or re.search(r"\b(flux|divid\w+|density|intensity|specific|rate per)\b|/", q, re.I):
        return ""
    return f"The explanation says the answer is \"{m.group()}\", but the question doesn't. One of them is wrong."


HALF = re.compile(r"\bhalf\b|\\frac\s*\{?1\}?\s*\{?2\}?|½|\b1/2\b", re.I)
TWICE = re.compile(r"\b(twice|double|two times)\b", re.I)


def half_or_whole(c, src):
    """The question calls x the thickness, but on the page x is half the thickness."""
    if c["type"] in ("tf", "mtf") and c["answer"] != "true":
        return ""
    q = c["question"]
    for sym, names in src.f.names.items():
        for n in names:
            pat, word = (HALF, "half") if HALF.search(n) else (TWICE, "twice") if TWICE.search(n) else (None, "")
            noun = [w for w in n.split() if stem(w) not in ("half", "one", "twice", "double", "two", "time", "slab") and w not in SMALL]
            if not pat or not noun:
                continue
            k = A.maths_key(sym) if "_" in sym or len(sym) == 1 else sym
            for m in (m for w in noun for m in re.finditer(r"([\w\s-]{0,40}?)\b(" + re.escape(w) + r")\b\s*,?\s*\$?\\?([A-Za-z]\w*(?:_\{?\w+\}?)?)\$?(?![\w])|\$([^$=]{1,20})\$ (?:is|as|=) (?:the |its )?([\w\s-]{0,30}?)\b(" + re.escape(w) + r")\b", q)):
                said, lead = (m.group(3), m.group(1)) if m.group(3) else (m.group(4), m.group(5))
                if A.maths_key(said or "") == k and not pat.search(lead or ""):
                    return f"The question calls {show(said)} the {m.group(2) or m.group(6)}, but on the page it is {word} the {m.group(2) or m.group(6)}."
    return ""


DOUBT = re.compile(r"\b(units? mismatch|mismatch —|wait,|let me|re-?check|on second thought|correction:|this is wrong|should be recalculated|not matching)", re.I)


def argues_with_itself(c):
    x = c.get("explanation") or ""
    if m := DOUBT.search(x):
        return f"The AI's own explanation corrects itself (\"{m.group().strip()}\"), so work it out again."
    if c["type"] in ("tf", "mtf") and c["answer"] == "true":
        m = re.search(r"\b(reciprocal|inverse) of\b", x, re.I)
        if m and not re.search(r"\b(reciprocal|inverse\w*)\b", c["question"], re.I):
            return f"The explanation says one is the {m.group(1).lower()} of the other, but the statement says they are the same."
    return ""


def reads_badly(c):
    """Putting the correction into the statement repeats words: "maintained at a temperature that is maintained at T0"."""
    if c["type"] != "mtf" or c["answer"] != "false" or not c["accept"] or not c.get("correction"):
        return ""
    q, old, new = c["question"], c["accept"][0], c["correction"]
    k = q.find(old)
    if k < 0:
        return ""
    before, lead = tokens(plain(q[:k]))[-14:], tokens(plain(new))[:4]
    for n in range(len(lead), 1, -1):
        run = lead[:n]
        if any(t not in SMALL and len(t) > 3 for t in run) and any(before[i:i + n] == run for i in range(len(before) - n + 1)):
            return f"With the correction put in, the statement repeats itself (\"{' '.join(run)}\"), so the statement isn't clear."
    return ""


def says_both(c):
    """A false statement that already says what is true: "X is dimensionless and has units of K", corrected to "dimensionless"."""
    if c["type"] != "mtf" or c["answer"] != "false" or not c["accept"] or not c.get("correction"):
        return ""
    q, old, new = plain(c["question"]), plain(c["accept"][0]).strip(), plain(c["correction"]).strip(" .")
    k = q.find(old) if old else -1
    if k < 0 or not stems(new):
        return ""
    rest = " ".join((q[:k] + " " + q[k + len(old):]).split())
    verb = r"(?:is|are|was|were|has|have|had|can|cannot|does|do|therefore|so|it)"
    if re.search(r"\b(?:is|are|was|were|has|have)\s+(?:\w+\s+){0,2}?" + re.escape(re.sub(r"^(?:is|are|was|were|has|have|an?|the)\s+", "", new)) + r"\b\s*,?\s+(?:and|but|yet)\s+" + verb + r"\b", rest, re.I):
        return f"The statement already says \"{new}\" as well as the opposite, so it contradicts itself."
    return ""


OPERATION = re.compile(r"\b(slope|derivative|gradient|rate of change|intercept)\b(?:\s+(?:of|is|was|equals?|equal to|given by|as|at the wall|at the surface))*\s*:?\s*\$([^$]+)\$", re.I)


def function_or_slope(c, src):
    """The card calls an expression the slope of something, but the page gives it as the thing itself: v(y) = a y / R."""
    if c["type"] == "tf" and c["answer"] == "false":
        return ""
    said = [(m.group(1), m.group(2)) for m in OPERATION.finditer(c["question"] if c["type"] in ("tf", "mtf") else "")]
    if c["type"] in ("mc", "id") and (m := re.search(r"\bwhat (?:is|gives) the (?:\w+ ){0,2}?(slope|derivative|gradient|rate of change|intercept)\b", words_only(c["question"]), re.I)) and M.alone(c["answer"]):
        said.append((m.group(1), M.alone(c["answer"])))
    if c["type"] == "mtf" and c["answer"] == "false" and c["accept"]:
        said = [(w, e) for w, e in said if plain(c["accept"][0]) not in (plain(e), w)]
    for word, e in said:
        if "=" in e or re.search(r"\\(?:partial|nabla|Delta)|\\frac\s*\{\s*(?:d|\\mathrm\{d\})", e):
            continue
        mine = A.sides(M.tidy(e))
        if len(mine) != 1 or simple(mine[0]):
            continue
        for law in (x for x in equations_in(src.page["text"]) if x.count("=") == 1):
            l, r = law.split("=")
            f = re.match(r"\s*(\\?[A-Za-z]+(?:_\{?[^{}()\s]+\}?)?)\s*\\?(?:left)?\(\s*(\\?[A-Za-z]+(?:_\{?\w+\}?)?)\s*(?:,[^)]*)?\\?(?:right)?\)\s*$", l)
            t = A.sides(M.tidy(r))
            if f and len(t) == 1 and A.same_value(mine[0], t[0]) and any(A.maths_key(f.group(2)) == A.maths_key(x) for x in re.findall(r"\\?[A-Za-z]+(?:_\{?\w+\}?)?", r)):
                return f"The card calls {show(e)} the {word.lower()}, but on the page that is {show(l.strip())} itself."
    return ""


MOST = {"highest": max, "largest": max, "greatest": max, "biggest": max, "maximum": max, "longest": max, "lowest": min, "smallest": min, "least": min, "minimum": min, "shortest": min}


def most_or_least(c):
    """For "which has the highest k" when the choices give the values: "" if the answer has it, a reason if not, None if it can't be told."""
    w = next((t for t in tokens(plain(c["question"])) if t in MOST), None)
    if c["type"] != "mc" or not w:
        return None
    val = {}
    for x in c["choices"]:
        n = re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?:\s*\\times\s*10\^\{?(-?\d+)\}?)?", re.sub(r"\d+\s?%", "", x))
        m = re.findall(r"(?<![\w.])(-?\d+(?:\.\d+)?)(?:\s*\\times\s*10\^\{?(-?\d+)\}?)?", re.sub(r"\d+\s?%\s", "", x))
        if len(m) == 1:
            val[x] = float(m[0][0]) * 10 ** int(m[0][1] or 0)
        elif len(n) > 1:
            return None
    units = {re.sub(r"\s", "", re.sub(r".*\d\}?\$?", "", x)) for x in val}
    if len(val) < 2 or len(val) < len(c["choices"]) - 1 or c["answer"] not in val or len(units) > 1:
        return None
    best = MOST[w](val.values())
    if val[c["answer"]] != best:
        return f"The question asks for the {w}, but another choice is {'higher' if MOST[w] is max else 'lower'}: \"{next(x for x in val if val[x] == best)[:80]}\"."
    return ""


def gives_it_away(c):
    """The question already states its answer, as in "$Nu = 3.66$ holds. What is Nu?" """
    if c["type"] not in ("mc", "id"):
        return ""
    a = M.alone(c["answer"]) or (c["answer"] if re.fullmatch(r"\s*-?[\d.]+\s*", c["answer"]) else "")
    s = A.sides(a) if a and "=" not in a else []
    if len(s) == 1 and not NEGATIVE.search(c["question"]):
        for e in equations_in(c["question"]):
            t = A.sides(e)
            if len(t) == 2 and A.same_value(t[1], s[0]) and re.search(r"\b(what|which|value|calculate|find)\b", words_only(c["question"]), re.I) and not (simple(t[1]) and t[1][0] == "n" and t[1][1] == 0):
                return f"The question already gives the answer: {show(e)}."
    return ""


def wrong_way(c, src):
    """Bi > 0.1 in the card, Bi < 0.1 on the page."""
    said = [c["correction"]] if c["type"] == "mtf" and c["answer"] == "false" else [] if c["type"] == "tf" and c["answer"] == "false" else [c["question"], c["answer"] if c["type"] in ("mc", "id") else ""]
    if NEGATIVE.search(c["question"]):
        return ""
    get = lambda t: [(A.key(p[0][1]), p[1][0][0], A.key(p[1][1]), e) for m in SEGMENT.finditer(t) for e in M.pieces(M.tidy(m.group(1) or m.group(2))) if (p := A.parse(e)) and len(p) == 2 and p[1][0][:1] in ("<", ">")]
    page = [x for l in src.f.rows for x in get(l)]
    for a, r, b, e in [x for t in said for x in get(t)]:
        same = [y for y in page if y[0] == a and y[2] == b]
        if same and all(y[1] != r for y in same):
            return f"The card says {show(e)}, but the page says {show(same[0][3])}."
    return ""


PAGE_NO = re.compile(r"\s*,?\s*\(?\b(?:(on|in|from|of|at)\s+)?(?:the\s+)?([Pp]age|[Ss]lide)\s+(\d{1,4})\b\)?")


def short_name(name):
    """Lesson_1_Biology.pdf as "Lesson 1 Biology"."""
    return " ".join(re.sub(r"\.\w{2,4}$", "", str(name or "")).replace("_", " ").split())


def without_page(text, page):
    """Text without "page 97 of Lesson 3", whose numbers aren't facts from the notes."""
    s = str(text or "")
    if page.get("source_name"):
        s = s.replace(" of " + short_name(page["source_name"]), " ")
    return PAGE_NO.sub(" ", s)


def right_page_numbers(text, real, name, notes):
    """The AI sees page numbers of its own request. Any page number that isn't the real one is replaced by where the page really is."""
    def one(m):
        if m.group(3) == str(real) or re.search(rf"\b(?:page|slide|p\.?)\s*{m.group(3)}\b", notes, re.I):
            return m.group()
        lead = "" if not m.group(1) else " " + m.group(1)
        return f"{lead} {m.group(2).lower()} {real} of {name}" if m.group(1) else f" {m.group(2)} {real} of {name}"
    out = PAGE_NO.sub(one, text or "")
    return out if out != text else text


# ---------- what happens when something changes ----------
CHANGES = [(re.compile(p, re.I), k) for p, k in ((r"\bdoubl(?:ed|es|ing|e)\b|\btwice\b|\btwo times\b", 2), (r"\bhalv(?:ed|es|ing|e)\b|\b(?:cut|reduced) (?:in|to|by) (?:one-)?half\b", .5), (r"\btripl(?:ed|es|ing|e)\b|\bthree times\b", 3),
                                                 (r"\bquadrupl(?:ed|es|ing|e)\b|\bfour times\b|\bfactor of (?:4|four)\b", 4), (r"\b(?:one[- ]quarter|one[- ]fourth|a quarter|a fourth)\b", .25), (r"\bone[- ]half\b|\bhalf (?:of|as)\b", .5),
                                                 (r"\bincreas(?:ed|es|ing|e)\b|\brais(?:ed|ing|es)\b|\bris(?:es|ing|e)\b|\bhigher\b|\bgreater\b|\blarger\b|\bgrows?\b|\bthicker\b", "up"),
                                                 (r"\bdecreas(?:ed|es|ing|e)\b|\breduc(?:ed|es|ing|e)\b|\blower(?:ed|ing|s)?\b|\bfalls?\b|\bdrops?\b|\bsmaller\b|\bthinner\b", "down"),
                                                 (r"\bunchanged\b|\bno (?:change|effect)\b|\b(?:stays?|remains?) (?:the same|constant)\b|\bdoes(?:n't| not) change\b|\bnot affected\b", 1))]


def change_in(text):
    """The one change a piece of text names: a factor, "up", "down" or 1 for no change. None if it names none or several."""
    found = []
    for pat, k in CHANGES:
        if pat.search(text) and not (k in ("up", "down") and found):
            found.append(k)
    return found[0] if len(set(found)) == 1 else None


@lru_cache(512)
def called(text):
    """[(symbol, name)] from phrases such as "$k$ is the thermal conductivity" and "the wall thickness $L$"."""
    out = []
    for pat, s, n in ((r"\$([^$=]{1,30})\$\s*(?:is|=|are|:)\s*(?:the |its |an? )?([A-Za-z][A-Za-z -]{3,40})", 1, 2), (r"\b((?:[A-Za-z]{3,} ){0,2}[A-Za-z]{4,}) \$([^$=]{1,30})\$(?!\s*(?:is|are|=))", 2, 1)):
        for m in re.finditer(pat, text):
            x = A.sides(M.tidy(m.group(s)))
            w = [t for t in re.split(r"\b(?:where|and|when|with|for|in|of|at|that|which)\b", m.group(n).lower())[0 if n == 2 else -1].split() if t not in SMALL]
            if len(x) == 1 and x[0][0] == "s" and w and len(" ".join(w)) > 3:
                out.append((x[0][1], " ".join(w[:3])))
    return tuple(dict.fromkeys(out))


def said_symbols(text, f):
    """The symbols a text means, in order: written as $k$, or by the name the page gives them."""
    out = []
    for m in SEGMENT.finditer(text):
        s = A.sides(M.tidy(m.group(1) or m.group(2)))
        if len(s) == 1 and s[0][0] == "s":
            out.append((m.start(), s[0][1]))
    low = " ".join(words_only(text).lower().split())
    for sym, name in called(f.text):
        if (m := re.search(r"\b" + re.escape(name) + r"\b", low)):
            out.append((len(text) + m.start() if out else m.start(), sym))
    return list(dict.fromkeys(s for _, s in sorted(out)))


def what_if(c, src):
    """("", False) if this isn't such a card. For "the thickness is doubled, so the heat flux ...", works the change out from an equation
    on the page and returns (what is wrong, True if the answer is right)."""
    q, tf = c["question"], c["type"] in ("tf", "mtf")
    if tf:
        if c["answer"] == "false" and c["type"] == "tf":
            return "", False
        said = q
        if c["answer"] == "false":
            if not c["accept"] or c["accept"][0] not in q:
                return "", False
            said = q.replace(c["accept"][0], c["correction"], 1)
        m = re.match(r"^(.*?(?:,| then | will | would ))(.*)$", said) or re.match(r"^(.*?)(\b(?:doubles|halves|triples|increases|decreases|quadruples)\b.*)$", said)
        first, then = (m.group(1), m.group(2)) if m else ("", "")
    else:
        first, then = q, c["answer"]
    a, b = change_in(first), change_in(then)
    if a is None or b is None or a == 1:
        return "", False
    syms = said_symbols(q, src.f)
    if len(syms) != 2:
        return "", False
    got = set()
    for l in src.f.lines:
        for left_, right_ in l.pairs:
            names = A.symbols_in(left_) | A.symbols_in(right_)
            if not set(syms) <= names or any(x.startswith(("d1:", "d2:")) for x in names):
                continue
            for cause, effect in (syms, syms[::-1]):
                near_ = [k for k, s in enumerate((first, then if tf else "")) if cause in said_symbols(s, src.f)]
                if not tf and re.search(r"(happens? to|effect on|change in|how (?:does|will|would)|what (?:is|will|would))[^.?]*\??\s*$", q, re.I) is None:
                    continue
                if tf and near_ != [0] or not tf and first_changed(q, src.f) != cause:
                    continue
                r = ratio(left_, right_, cause, effect, 1.3 if a == "up" else .7 if a == "down" else a)
                if r is not None:
                    got.add(round(r, 4))
    if len(got) != 1:
        return "", False
    r = got.pop()
    right = r > 1.0001 if b == "up" else r < .9999 if b == "down" else abs(r - b) < 1e-3
    if right:
        return "", True
    word = "doesn't change" if abs(r - 1) < 1e-3 else f"becomes {r:g} times as large" if not isinstance(a, str) else "goes up" if r > 1 else "goes down"
    return f"Worked out from the equation on the page, it {word}, which isn't what the card says.", False


def first_changed(q, f):
    """The symbol whose change the question names: "if $L$ is doubled", "doubling the thickness"."""
    for part in re.split(r"[,;?]|\bwhat happens\b|\bhow (?:does|will|would)\b", q):
        if change_in(part) is not None and (s := said_symbols(part, f)):
            return s[0]
    return None


def ratio(l, r, cause, effect, k):
    """How much one symbol of an equation changes when another is multiplied by k and the rest stay as they are."""
    out = []
    for t in (1, 3):
        v0 = A._rand(cause, t)
        ys = []
        for v in (v0, v0 * k):
            f = lambda y: (lambda p, s: None if p is None or s is None else p - s)(A.value(l, t, {cause: v, effect: y}), A.value(r, t, {cause: v, effect: y}))
            ys.append(A._solve(f, A._rand(effect, t)))
        if None in ys or abs(ys[0]) < 1e-9 or abs((ys[1] / ys[0]).imag) > 1e-6:
            return None
        out.append((ys[1] / ys[0]).real)
    return out[0] if abs(out[0] - out[1]) < 1e-3 * max(1, abs(out[0])) else None                   # not a plain ratio, as in T_1 - T_2
