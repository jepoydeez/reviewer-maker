"""Finds equations the app can't read reliably, and compares equations written in LaTeX."""
import re
from collections import Counter
from difflib import SequenceMatcher

NAMES = {"sin", "cos", "tan", "sinh", "cosh", "exp", "lim", "log", "erf", "erfc", "max", "min", "avg"}
# OCR reads a lone equals sign as the Chinese character for two.
RELATION = re.compile(r"[=\u4e8c\u2248\u2260\u2264\u2265]")
OPERATOR = re.compile(r"[\u2202\u2207\u220f\u2211\u221a\u222b]|\bln\b|\blim\b")


def words(text):
    return [w for w in re.findall(r"[^\W\d_]{3,}", text) if w.lower() not in NAMES]


# ---------- equations inside pictures ----------
def shapes(crop):
    """(fraction bars, equals signs, is it a drawing or photo) for a picture, from the shape of what is drawn."""
    import cv2, numpy as np
    a = np.asarray(crop.convert("RGB"))
    k = 900 / max(a.shape[:2])
    if k < 1:
        a = cv2.resize(a, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    H, W = a.shape[:2]
    g = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    grey = a.max(2).astype(int) - a.min(2) < 60                   # leaves out coloured circles, boxes and arrows drawn on top
    paper = int(np.bincount(g.ravel()).argmax())
    on = (np.abs(g.astype(int) - paper) > 70).astype(np.uint8)
    if on.mean() > 0.3:
        return 0, 0, True
    drawing = any(w > 0.3 * W and h > 0.45 * H and H > 60 and not (w > 0.9 * W and h > 0.85 * H and s < 0.08 * w * h)
                  for x, y, w, h, s in cv2.connectedComponentsWithStats((on & grey).astype(np.uint8))[2][1:])     # lines that join up across it
    bars, flat = 0, []
    for x, y, w, h, s in cv2.connectedComponentsWithStats(on)[2][1:]:
        if w >= 8 and h <= max(4, 0.25 * w) and s > 0.7 * w * h:
            flat.append((x, y, w, h))
        if w >= 14 and h <= max(5, 0.12 * w):
            near = max(10, int(0.05 * W), 3 * h)
            up, down = on[max(0, y - near):max(0, y - 1), x:x + w], on[y + h + 1:y + h + 1 + near, x:x + w]
            bars += bool(up.any() and down.any()) and w >= 1.2 * h
    pairs = sum(abs(a[0] - b[0]) <= 3 and abs(a[2] - b[2]) <= 4 and a[3] < b[1] - a[1] < 5 * a[3] + 4 and a[2] < 120
                for a in flat for b in flat)                      # two equal short lines, one above the other
    return bars, pairs, drawing


def kind(crop, lines):
    """What a picture holds: "equation", "mixed" (words with equations in them) or "" (words only, a drawing or a photo).
    lines: what OCR read inside it."""
    text = "\n".join(l["t"] for l in lines)
    bars, equals, drawing = shapes(crop)
    equals, signs = max(equals, len(RELATION.findall(text))), len(OPERATOR.findall(text))
    if drawing or not (bars or equals or signs):
        return ""
    few = len(words(text)) <= 2 + sum(c.isalnum() for c in text) // 40
    if few:
        return "equation" if equals or signs or bars and text else ""
    if bars and (equals or signs) or equals + signs >= 3 or re.search(r"[=\u4e8c]\s*[0Oo]?\s*$", text, re.M):
        return "mixed"
    return ""


# ---------- equations in a PDF's own text ----------
NUMBER = re.compile(r"\(\s*[A-Z]?\d+\.\d+[A-Z]?\s?[-\u2010-\u2013]\s?\d+[a-z]?\s*\)\s*$|^\s*\(\s*\d+\.\d+\s?[-\u2010-\u2013]\s?\d+[a-z]?\s*\)")


LOST = "\u25a1"


def odd(text):
    """Characters that a PDF's font turned into nonsense, such as a minus sign stored as a control code."""
    return [c for c in text if (ord(c) < 32 and c not in "\n\r\t\x02\x0c") or 0xe000 <= ord(c) < 0xf900 and c not in "\uf0b7\uf0a7"]


def in_text(text):
    """How many lines hold something whose text can't be trusted. Numbered equations and lost symbols give them away. A lost symbol
    counts in a sentence too: "\u25a1v is the dissipation function"."""
    n = 0
    for l in text.split("\n"):
        few = len(words(l)) <= 4
        if odd(l) and few or NUMBER.search(l) and few or LOST in l:
            n += 1
    return n


def readable(text):
    """The text without control codes. A lost symbol is shown as \u25a1 so nobody mistakes "T0  Tb" for a real expression."""
    text = re.sub(r"(?<=[^\W\d_])[\x02\u00ad]\n?(?=[a-z])", "", text)            # a word cut at the end of a line. After a space it is a lost symbol
    out = "".join("\u25a1" if c in "\ufffe\uffff" or (ord(c) < 32 and c not in "\n\t") else c for c in text)
    return re.sub(r"\u25a1{2,}", "\u25a1", out)


# ---------- comparing LaTeX ----------
DROP = set("""left right big Big bigg Bigg bigl bigr Bigl Bigr displaystyle textstyle limits nolimits quad qquad cdot times ast mathrm text mathit textit operatorname mathbf
boldsymbol textrm textbf rm it bf cancel bcancel xcancel boxed underline dfrac tfrac , ; : ! > space nonumber""".split()) - {"dfrac", "tfrac"}
RENAME = {"dfrac": "frac", "tfrac": "frac", "overline": "bar", "to": "rightarrow", "vert": "|", "mid": "|", "lvert": "|", "rvert": "|", "lbrace": "(", "rbrace": ")", "{": "(", "}": ")",
          "dots": "...", "ldots": "...", "cdots": "...", "varphi": "phi", "prime": "'", "ln": "ln", "exp": "exp", "%": "%", "leq": "le", "geq": "ge"}
PLAIN = {"[": "(", "]": ")", "\u2212": "-", "\u2013": "-", "\u00b7": "", "\u00d7": "", "\u2026": "...", "~": "", "&": "", "\u221e": "\\infty ", "\u03b1": "\\alpha ", "\u03c0": "\\pi ", "\u03c1": "\\rho ",
         "\u03c4": "\\tau ", "\u0394": "\\Delta ", "\u2206": "\\Delta ", "\u2202": "\\partial ", "\u25b3": "\\Delta "}
NAMED = {"ln", "exp", "sin", "cos", "tan", "lim", "log", "sinh", "cosh"}


def _parts(tex):
    return re.findall(r"\\[A-Za-z]+|\\.|[^\s]", tex)


def _read(ts, i, stop=None):
    """One spelling for a run of LaTeX, up to a closing brace. Returns (text, where it stopped)."""
    out = []

    def one(i):
        """The next single thing: a group in braces, a command with what belongs to it, or a character."""
        while i < len(ts) and ts[i][0] == "\\" and ts[i][1:] in DROP:
            i += 1
        if i >= len(ts):
            return "", i
        t = ts[i]
        if t == "{":
            x, j = _read(ts, i + 1, "}")
            return x, j + 1
        if t[0] == "\\":
            n = RENAME.get(t[1:], t[1:])
            if n == "frac":
                a, i = one(i + 1)
                b, i = one(i)
                return "\\frac{" + a + "}{" + b + "}", i
            if n in ("sqrt", "bar", "dot", "ddot", "hat", "vec", "tilde"):
                a, i = one(i + 1)
                return "\\" + n + "{" + a + "}", i
            if n in NAMED or not n[:1].isalpha() or n == "|":
                return n, i + 1
            return "\\" + n + " ", i + 1
        return PLAIN.get(t, t), i + 1
    while i < len(ts):
        t = ts[i]
        if t == stop:
            break
        if t[0] == "\\" and t[1:] in DROP:                                         # "\\cdot ^\\circ": the power that follows still is one
            i += 1
            continue
        if t in "_^":
            marks = {}
            while i < len(ts) and ts[i] in ("_", "^"):
                m = ts[i]
                x, i = one(i + 1)
                marks[m] = marks.get(m, "") + x
            out.append("".join(m + "{" + marks[m] + "}" for m in "_^" if m in marks))
            continue
        if t[0] == "\\" and t[1:] in ("begin", "end"):
            _, i = one(i + 1)
            continue
        if t[0] == "\\" and t[1:] == "tag":
            _, i = one(i + 1)
            continue
        if t == "\\\\":
            i += 1
            continue
        if t in ("\\left", "\\right") and i + 1 < len(ts) and ts[i + 1] == ".":
            i += 2
            continue
        x, i = one(i)
        out.append(x)
    return "".join(out), i


def key(tex):
    """One spelling for each equation, so \\dfrac{a}{b}, \\frac a b and a pair of extra braces count as the same."""
    s, i, ts = "", 0, _parts(str(tex or "").strip().strip("$"))
    while i < len(ts):
        x, i = _read(ts, i, "}")
        s += x
        i += 1
    s = re.sub(r"exp\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)", r"e^{\1}", s)
    s = re.sub(r"\.{2,}", "...", s)
    s = re.sub(r"\\(bar|dot|hat)\{([A-Za-z]|\\[A-Za-z]+ )(_\{[^{}]*\})\}", r"\\\1{\2}\3", s)              # a bar over T_b or over T alone
    return s.strip(".,;: ")


def listed(text, typed=True):
    """Every equation in a transcription, one by one: between dollar signs, in \\[ \\] or \\begin{equation}, or with no marks at all.
    typed=False leaves out values in running text, such as "k = 10 W/m K", which nobody set as an equation."""
    from . import maths
    text = text or ""
    if not typed:
        text = "\n".join(l if re.search(r"[$\\]|[A-Za-z]_[\w{]", l) else "" for l in text.split("\n"))
        text = re.sub(r"(\$\$[^$]+\$\$|\$[^$\n]+\$)|[^$\n\\]+(?=\$|\n|$)", lambda m: m.group(1) or " ", text) if "$" in text and "\\begin" not in text and "\\[" not in text else text
    out = []
    for m in re.finditer(r"\$\$([^$]+)\$\$|\$([^$\n]+)\$", maths.mark(text, maths.vocabulary(text), False)):
        out += maths.pieces(maths.tidy(m.group(1) or m.group(2)))
    return out


def real(tex):
    """An equation, not just a symbol such as $T_1$ in a sentence."""
    return not re.search(r"=\s*$|^\s*=", tex) and bool(re.search(r"=|\\frac|<|>|\\approx|\\le|\\ge|\\int|\\sum|\\lim", tex))


def close(a, b):
    return SequenceMatcher(None, key(a), key(b), autojunk=False).ratio()


def matches(a, others):
    return any(agree(a, b) for b in others)


def small_signs(tex):
    """What an algebraic comparison would forgive, but a transcription has to get right."""
    return Counter(re.findall(r"\\(?:partial|cancel|approx|propto|infty|le|ge|cdots)(?![A-Za-z])|\([a-z]\)|\([a-z]\)|<|>", re.sub(r"\\(left|right)", "", tex).replace(" ", "")))


def agree(a, b):
    """Two transcriptions of the same equation. Brackets around a fraction, spacing, and the order of a product don't matter.
    Every symbol, sign, number, bar and dot does."""
    from . import algebra
    ka, kb = key(a), key(b)
    if ka == kb:
        return True
    bare = lambda k: re.sub(r"[()\s]|\\(?:left|right)", "", re.sub(r"\(((?:\\frac\{(?:[^{}]|\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\})*\}){2})\)(?!\^)", r"\1", k))
    if ka.count("(") - kb.count("(") and sorted(re.sub(r"[()]", "", ka)) == sorted(re.sub(r"[()]", "", kb)) and bare(ka) == bare(kb) and (algebra.parse(a) is None or algebra.parse(b) is None):
        return True
    if small_signs(a) != small_signs(b) or Counter(re.findall(r"\d+(?:\.\d+)?", ka)) != Counter(re.findall(r"\d+(?:\.\d+)?", kb)):
        return False
    whole = lambda e: re.sub(r"\\[bx]?cancel(?![A-Za-z])", "", e)                       # a term that is struck out still has to be the same
    pa, pb = algebra.sides(whole(a)), algebra.sides(whole(b))
    if len(pa) != len(pb) or not pa:
        return False
    return all(algebra.same_value(x, y) for x, y in zip(pa, pb))                 # side by side, so a moved term still counts as different


def flow(text):
    """The words and signs of a text in order, whatever is a brace, a bracket or a command."""
    s = re.sub(r"\\(?:text|mathrm|left|right|cancel|quad|qquad|,|;)(?![A-Za-z])", " ", str(text or "")).replace("\u2212", "-").replace("\u2013", "-")
    return " ".join(re.findall(r"[^\W\d_]+|\d+(?:\.\d+)?|[-+=<>/]", s.lower()))


def disagree(one, two, text=""):
    """Equations of the first reading that the second reading doesn't confirm, as (first, nearest in the second or "").
    text: everything the second reading says, for equations it wrote as plain words."""
    from .algebra import written_in
    chains, lines, words_ = [key(x) for x in two], [key(l) for l in text.split("\n")], " " + flow(text) + " "
    out = []
    for e in one:
        k = key(e)
        if not real(e) or matches(e, two) or any(written_in(k, c) for c in chains if "=" in k) or any(k == l for l in lines):
            continue
        if len(words(re.sub(r"\\[A-Za-z]+", " ", e))) >= 2 and f" {flow(e)} " in words_:                     # "rate in - rate out = 0", typed as text
            continue
        best = max(two, key=lambda x: close(e, x), default="")
        out.append((e, best if best and close(e, best) > 0.5 else ""))
    return out


# ---------- numbers and letters the first reading was sure of ----------
def missing_numbers(lines, text):
    """Numbers with a decimal point, or of 2 digits or more, that OCR read confidently and the AI's text lacks."""
    have = Counter(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))
    # A scan reader writes x 10^3 as x103. That only counts if a multiplication sign stands before it, and the text has that power.
    powers = {"10" + n for n in re.findall(r"(?:\\times|\\cdot|\u00d7)\s*10\s*\^\s*\{?\s*(\d{1,2})", text)}
    lines = [{**l, "t": re.sub(r"(?<=[\u00d7xX*])\s*(10\d{1,2})(?!\d)", lambda m: " " if m.group(1) in powers else m.group(), l["t"])} for l in lines]
    sure = Counter(x for l in lines if l["c"] >= 0.9 for x in re.findall(r"(?<![\w.])\d+\.\d+(?![\w.])|(?<![\w.])\d{2,}(?![\w.])", l["t"].replace(",", "")))
    return [x for x in sure if x not in have]
