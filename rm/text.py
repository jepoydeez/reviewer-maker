"""Small helpers for comparing pieces of text, shared by the card and equation checks."""
import re
from functools import lru_cache
from . import maths
from .reader import tokens

LETTER = {v: k for k, v in reversed(list(maths.GREEK.items()))}
LETTER.update(epsilon="ε", phi="φ", mu="μ", Delta="Δ", varphi="φ")


def plain(s):
    """Text with LaTeX markup removed, for comparisons. \\pi and π come out the same, and so do \\ln and ln."""
    s = re.sub(r"\\(?:ce|text|mathrm|mathbf|textbf|mathit|operatorname)\s*\{([^{}]*)\}", r"\1", str(s or ""))
    s = re.sub(r"\\([A-Za-z]+)\s*", lambda m: LETTER[m.group(1)] if m.group(1) in LETTER else m.group(1) + " " if m.group(1) in maths.FUNCS else " ", s)
    return re.sub(r"[$*{}_^\\]", "", s).replace("∆", "Δ")


def norm(s):
    return " ".join(tokens(plain(s)))


def compact(s):
    return "".join(tokens(plain(s)))


def numbers(s):
    s = re.sub(r"(?<=[A-Za-z}])\s?\^\{?-?\d\}?|[\u00b2\u00b3\u00b9\u2070-\u2089]", " ", str(s or ""))     # the 3 in kg/m^3 is not a value
    return {t.replace(",", "").rstrip(".") for t in tokens(plain(s)) if t[0].isdigit()}


# Words that carry no subject matter, so sharing them proves nothing.
SMALL = set("""a an and are as at be been being by can do does for from has have how in into is it its may not of on or that the their them
then there these they this those to was were what when where which who why will with than such use used using following example
name called term type kind describe describes best defined definition considered stated given listed statement true false
correct correctly represent represents expression""".split())


def stem(t):
    return re.sub(r"(ies|ing|ed|es|s)$", "", t)[:7] if len(t) > 3 else t


@lru_cache(20000)
def _stems(s):
    return tuple(stem(t) for t in tokens(plain(s)) if t not in SMALL and (len(t) > 1 or t.isdigit()))


def stems(s):
    """The words that say what a sentence is about."""
    return list(_stems(str(s or "")))


def fill(want, text):
    """Share of the wanted words that are in the text."""
    have = set(stems(text))
    return sum(w in have for w in want) / len(want) if want else 0.0


def akin(a, b):
    """cylinder and cylindrical: the same word for telling cases apart."""
    return a == b or len(a) >= 5 and len(b) >= 5 and a[:6] == b[:6]


def shared(want, have):
    return {w for w in want if any(akin(w, h) for h in have)}


def words_only(s):
    """Text without its maths."""
    return re.sub(r"\$\$[^$]*\$\$|\$[^$\n]*\$", " ", str(s or ""))


# ---------- the same text, maths included ----------
SIGNS = {"\\leq": "≤", "\\le": "≤", "\\geq": "≥", "\\ge": "≥", "\\neq": "≠", "\\ne": "≠", "\\approx": "=", "\\pm": "±", "\\mp": "∓", "\\rightarrow": "→", "\\to": "→"}


def flat(tex):
    """LaTeX, Unicode or plain text as one line of plain signs: (a)/(b), x^2."""
    s = maths.tidy(str(tex or "").replace("$", " "))
    s = re.sub(r"\\(?:text|mathrm|mathbf|textbf|mathit|operatorname|ce)\s*\{([^{}]*)\}", r"\1", s)
    for _ in range(5):
        s = re.sub(r"\\[dt]?frac\s*\{((?:[^{}]|\{[^{}]*\})*)\}\s*\{((?:[^{}]|\{[^{}]*\})*)\}", r"(\1)/(\2)", s)
    s = re.sub(r"\\sqrt\s*(\[[^\]]*\])?", " √", s)
    return re.sub(r"\\[A-Za-z]+", lambda m: SIGNS.get(m.group(), m.group() + " "), s).replace("\u2212", "-").replace("\u2013", "-")


def _hyphen(s, i):
    """Is the "-" at i part of a word (steady-state, 10-cm, GR-13), and not a minus sign?"""
    a = re.search(r"[A-Za-z]*$", s[:i]).group()
    b = re.match(r"[A-Za-z]*", s[i + 1:]).group()
    left, right = s[i - 1:i], s[i + 1:i + 2]
    return bool(a and b and max(len(a), len(b)) >= 3 or left.isdigit() and len(b) >= 2 or len(a) >= 2 and right.isdigit())


@lru_cache(20000)
def signs(s):
    """The signs of a text in order: minus, plus, equals, less than, division bars, powers and roots. tokens() and norm() drop all
    of these, so two texts are only the same if their words AND their signs are."""
    s = flat(s)
    s = re.sub(r"(?<=\d)\s*(\^\{?\\?circ\}?\s*)?" + maths.UNITS.pattern, " u ", s)                      # 5 kg/m^3 and 5 kg/m3 are the same
    return "".join(c for i, c in enumerate(s) if c in "+-=<>≤≥≠±∓/^√→" and not (c == "-" and _hyphen(s, i) or c == "/" and re.search(r"[A-Za-z]{3}$", s[:i]) and re.match(r"[A-Za-z]{3}", s[i + 1:])))


def same_text(a, b):
    """Two texts with the same words, numbers and signs, however they are spaced or marked."""
    return bool(compact(a)) and compact(a) == compact(b) and signs(str(a)) == signs(str(b))


def has_signs(s):
    """Does it hold maths that norm() would damage?"""
    return bool(signs(str(s or "")))


def signed(s):
    """The numbers of a text with their minus signs, those in powers too: {"-1.39", "10", "-4"}."""
    s = flat(s)
    return {("-" if m.group(1) and not _hyphen(s, m.start(1)) and not re.search(r"[\w)\]]\s*$", s[:m.start(1)]) else "") + m.group(2).replace(",", "").rstrip(".")
            for m in re.finditer(r"(?:(-)\s?)?(?<![\w.])(\d+(?:[.,]\d+)*)", s)}
