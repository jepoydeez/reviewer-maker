"""Which parts of a page aren't certain, so that one unclear equation doesn't block the rest of the page.

A page the AI read has up to three readings: the AI's text, its second look at the equations, and the text stored in the PDF, whose lost
signs are recovered by glyphs.py. An item is only trusted when two of them agree and none contradicts it. Whatever is left becomes a doubt:

  {"id", "kind", "tex": what the text says, "alt": the other reading, "why", "state": "open" or "out"}
  kind: "equation", "small" (inside a sentence), "words" (left out by the AI), "unknown" (found by an older version, which didn't note where)

A doubt with the state "out" was left out by you. The card maker never sees the parts in doubt, whatever their state."""
import re
from collections import Counter
from difflib import SequenceMatcher
from . import algebra as A, equations as E, glyphs, maths as M

SEGMENT = re.compile(r"\$\$([^$]+)\$\$|\$([^$\n]+)\$")
HOLE = "[An equation here isn't certain. Do not ask about it.]"
SPECIAL = {"\\cdot": "\u00b7", "\\times": "\u00d7", "\\le": "\u2264", "\\leq": "\u2264", "\\ge": "\u2265", "\\geq": "\u2265", "\\pm": "\u00b1", "\\equiv": "\u2261", "\\%": "%", "\\neq": "\u2260", "\\ne": "\u2260"}
ACCENT = {"hat": "hat", "widehat": "hat", "bar": "bar", "overline": "bar", "tilde": "tilde", "dot": "dot", "vec": "vec", "ddot": "ddot"}
OWN_ACCENT = {"\u02c6": "hat", "^": "hat", "\u00af": "bar", "\u02dc": "tilde", "\u02d9": "dot", "\u0302": "hat", "\u0304": "bar", "\u0303": "tilde", "\u0307": "dot"}
SKIP = set("()[]{},;:'\u2019\u2018\"\u201c\u201d| \t\n")


# ---------- one line of symbols ----------
def symbols(tex, slash=True):
    """LaTeX as a row of symbols in the order they are printed: letters, digits, signs, "G:theta" for a Greek letter or another special one."""
    s = M.tidy(tex)
    s = re.sub(r"\\(?:tag\*?)\s*\{[^{}]*\}", " ", s)
    for _ in range(6):
        new = re.sub(r"\\[dt]?frac\s*\{((?:[^{}]|\{[^{}]*\})*)\}\s*\{((?:[^{}]|\{[^{}]*\})*)\}", r"{\1}/{\2}" if slash else r"{\1} {\2}", s)
        if new == s:
            break
        s = new
    s = re.sub(r"\\(?:text|mathrm|operatorname|mathbf|boldsymbol|mathit|textbf)\s*\{([^{}]*)\}", r" \1 ", s)
    out, script = [], False
    for m in re.finditer(r"\\[A-Za-z]+|\\.|\d|[A-Za-z]+|\S", s):
        t = m.group()
        if t in SPECIAL:
            out.append(SPECIAL[t])
        elif t[0] == "\\" and t[1:] in M.FUNCS:
            out += pieces_of(t[1:])
        elif t[0] == "\\" and t[1:] in ACCENT:
            out.append("A:" + ACCENT[t[1:]])
        elif t in ("\\left", "\\right", "\\big", "\\Big", "\\bigg", "\\Bigg", "\\quad", "\\qquad", "\\,", "\\;", "\\!", "\\ ", "\\displaystyle", "\\limits", "\\{", "\\}", "\\ldots", "\\cdots", "\\dots", "\\mathbf", "\\boldsymbol"):
            continue
        elif t == "\\circ":
            out.append("G:circ")
        elif t in ("\\mathscr", "\\mathcal", "\\mathfrak"):
            script = True; continue
        elif t[0] == "\\":
            out.append("G:" + {"varepsilon": "epsilon", "varphi": "phi", "vartheta": "theta", "to": "rightarrow"}.get(t[1:], t[1:]))
        elif t.isalpha() and t.isascii() and script:
            out.append("G:script" + t[0]); out += pieces_of(t[1:]) if t[1:] else []; script = False
        elif t.isalpha() and t.isascii():
            out += pieces_of(t)
        elif t not in SKIP and t not in "_^&~":
            out.append(t)
    return [x for i, x in enumerate(out) if x != "." or 0 < i < len(out) - 1 and out[i - 1].isdigit() and out[i + 1].isdigit()]


def pieces_of(word):
    """A word stays whole. One or two letters are symbols that stand side by side."""
    return [word.lower()] if len(word) > 2 else list(word)


class Own:
    """The PDF's own text of a page, as the same kind of row. row[i] is a symbol and at[i] its place on the page."""
    def __init__(self, page):
        self.row, self.at, self.page = [], [], page
        word, box = "", None
        greek = {c: "G:" + n for c, n in M.GREEK.items()}
        other = {"\u2202": "G:partial", "\u2207": "G:nabla", "\u221e": "G:infty", "\u222b": "G:int", "\u2211": "G:sum", "\u221a": "G:sqrt", "\u00b0": "G:circ", "\u2192": "G:rightarrow", "\u2248": "G:approx", "\u2212": "-", "\u2013": "-", "\u2215": "/", "\u2217": "*"}

        def end():
            nonlocal word
            for x in pieces_of(word) if word else ():
                self.row.append(x); self.at.append(box)
            word = ""
        cut = False
        for i, c, b in accents(glyphs.settled(page)):
            if c == "\u00ad":
                cut = True; continue
            if b is None and c in "\r\n" and cut:
                continue
            cut = False
            if c.isascii() and c.isalpha():
                box = b if not word else box
                word += c; continue
            end()
            if c in SKIP or b is None:
                continue
            if i in page.ids:
                self.row.append(f"?{page.ids[i]}")
            elif c[:2] == "A:":
                self.row.append(c)
            else:
                x = greek.get(c) or other.get(c)
                if not x:
                    x = {"\u00b2": "2", "\u00b3": "3", "\u00b9": "1"}.get(c, c)
                self.row.append(x)
            self.at.append(b)
        end()
        keep = [k for k, x in enumerate(self.row) if x != "." or 0 < k < len(self.row) - 1 and self.row[k - 1].isdigit() and self.row[k + 1].isdigit()]
        self.row, self.at = [self.row[k] for k in keep], [self.at[k] for k in keep]

    @property
    def readable(self):
        return sum(len(x) > 2 and x.isalpha() for x in self.row) > 30


def accents(cs):
    """Puts every hat, bar or tilde right before the letter under it. One that stands over nothing is left out."""
    cs = list(cs)
    marks = [(k, OWN_ACCENT[c], b) for k, (_, c, b) in enumerate(cs) if b and c in OWN_ACCENT]
    gone, before = {k for k, _, _ in marks}, {}
    for k, name, b in marks:
        mid = (b[0] + b[2]) / 2
        under = [(abs(x[2][1] - b[3]), j) for j, x in enumerate(cs) if j not in gone and x[2] and x[1].isalpha() and x[2][0] - 0.002 <= mid <= x[2][2] + 0.002 and -0.012 < x[2][1] - b[1] < 0.02 and abs(j - k) < 4000]
        if under:
            before[min(under)[1]] = name
    for j, x in enumerate(cs):
        if j in before:
            yield x[0], "A:" + before[j], x[2]
        if j not in gone:
            yield x


loose = lambda x: "G" if x[:2] == "G:" or x[:1] == "?" and len(x) > 1 else x                          # a lost symbol can be any special one, but not a letter or a sign


class Reading:
    """The AI's text laid beside the PDF's own text. spans: every piece of maths in a sentence, with what the PDF has in its place."""
    def __init__(self, text, own):
        self.own, row, self.spans, self.lines = own, [], [], []
        owner = []                                                                # which span each symbol of the row belongs to
        for n, l in enumerate(text.split("\n")):
            shown = display(l)
            last = 0
            for m in SEGMENT.finditer(l):
                self.add(row, owner, l[last:m.start()], None, n)
                tex = m.group(1) or m.group(2)
                if not shown:
                    self.spans.append({"tex": tex, "line": n, "from": len(row)})
                    got = symbols(tex)
                    row += got; owner += [(len(self.spans) - 1, n)] * len(got)
                    self.spans[-1]["to"] = len(row)
                last = m.end()
            if not shown or l[last:].strip():
                self.add(row, owner, l[last:], None, n)
        self.row, self.owner = row, owner
        a, b = [loose(x) for x in row], [loose(x) for x in own.row]
        self.a, self.b, self.where = a, b, {}
        for k, x in enumerate(b):
            self.where.setdefault(x, []).append(k)
        self.ops = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
        self.names = Counter()                                                    # what the AI calls each unnamed shape of the PDF
        for op, i, j, k, l in self.ops:
            if op == "equal":
                for x, y in zip(row[i:j], own.row[k:l]):
                    if y[:1] == "?" and x[:2] == "G:":
                        self.names[y, x] += 1

    @staticmethod
    def add(row, owner, words, span, line):
        got = symbols(re.sub(r"[\\$]", " ", words)) if words.strip() else []
        row += got; owner += [(None, line)] * len(got)

    def find(self, i, j, row=None):
        """The same symbols in a row somewhere else in the PDF's text, with a neighbour on one side: books and AIs order a page differently."""
        for x, y in ((i - 3, j + 3), (i - 3, j), (i, j + 3), (i - 2, j + 1), (i - 1, j + 2)):
            if x < 0 or y > len(self.a) or y - x < 5:
                continue
            want = self.a[x:y] if row is None else self.a[x:i] + row + self.a[j:y]
            rare = min(range(len(want)), key=lambda n: len(self.where.get(want[n], ())))
            for k in self.where.get(want[rare], ()):
                if self.b[k - rare:k - rare + len(want)] == want and k >= rare:
                    return self.own.row[k - rare + i - x:k - rare + len(want) - (y - j)]
        return None

    def judge(self, s):
        """"same", "other" (with what the PDF has there) or "?" for one piece of maths."""
        i, j = s["from"], s["to"]
        s.pop("own", None)
        if i == j:
            return "?", []
        got, sure = [], True
        tall = re.search(r"\\(?:frac|int|sum|prod|lim|begin|overline)|\|_", s["tex"])               # its parts are stored in no fixed order
        for op, a, b, k, l in self.ops:
            if op == "insert":
                if i < a < j and not tall:
                    got += self.own.row[k:l]; sure = False
            elif b > i and a < j:
                if op == "equal":
                    x, y = max(a, i), min(b, j)
                    got += self.own.row[k + x - a:k + y - a]
                else:
                    sure = False
                    if op == "replace" and a >= i and b <= j:
                        got += self.own.row[k:l]
                    elif op == "replace":
                        got = None; break
        if sure or got and "".join(map(loose, got)).lower() == "".join(self.a[i:j]).lower():        # mcp and m c_p
            return "same", got
        if (hit := self.find(i, j)) is not None:
            return "same", hit
        if "\\frac" in s["tex"] and (hit := self.find(i, j, [loose(x) for x in symbols(s["tex"], False)])) is not None:      # a fraction drawn with a line has no slash
            return "same", hit
        spell = lambda row: Counter(x for x in row if x[:2] == "A:") + Counter("".join(x for x in map(loose, row) if x[:2] != "A:").lower())
        if not got or tall or spell(got) == spell(self.row[i:j]):                          # the same symbols in another order
            return "?", []
        # Is this really the same place? The symbols around it have to be in step, and most of its own too.
        firm = lambda lo, hi: any(op == "equal" and a <= lo and b >= hi for op, a, b, _, _ in self.ops)
        kept = sum(min(b, j) - max(a, i) for op, a, b, _, _ in self.ops if op == "equal" and min(b, j) > max(a, i))
        if i > 2 and firm(max(0, i - 3), i) and firm(j, min(len(self.row), j + 3)) and kept >= 0.5 * (j - i) and not within([loose(x) for x in got], self.a[i:j]):
            ks = [(k + max(i, a) - a, l - (b - min(j, b))) if op == "equal" else (k, l) for op, a, b, k, l in self.ops if b > i and a < j or op == "insert" and i < a < j]
            s["own"] = min(k for k, _ in ks), max(l for _, l in ks)
            return "other", got
        return "?", got


def within(a, b):
    """Is a only b with some symbols left out? A PDF stores hats and tall fractions elsewhere, so that proves nothing."""
    it = iter(b)
    return all(any(x == y for y in it) for x in a)


def bands(page):
    """{"12.1-58": what the PDF has around that equation's number, as counts of letters and digits, for strips of several heights}"""
    prose, tags = set(), []
    for r in glyphs.runs_of(page):
        solid = [x for x in r if x[2] and not x[1].isspace()]
        t = "".join(x[1] if x[2] or x[1].isspace() else " " for x in r)
        words = [w for w in re.findall(r"[A-Za-z]{2,}", t) if w not in M.FUNCS and w not in M.OWN_FUNCS]
        if len(words) >= 4 and sum(len(w) > 2 for w in words) >= 3:
            prose |= {x[0] for x in r}
            continue
        for m in re.finditer(r"\((\d+\.\d+[A-Z]?-\d+[a-z]?)(?:,\s*\d+)*\)", "".join(x[1] for x in solid)):
            bs = solid[m.start():m.end()]
            if bs[0][2][0] > 0.6:
                tags.append((m.group(1), bs[0][2][0], (min(x[2][1] for x in bs) + max(x[2][3] for x in bs)) / 2))
                prose |= {x[0] for x in bs}
        for m in re.finditer(r"[BI]\.\s?C\.?\s?\d?:?|(?<=[a-z]{3} )a\b|[A-Za-z]{2,}", "".join(x[1] for x in r)):              # "or", "at", "B.C. 1:"
            w = m.group()
            if w[1:2] == "." or w.lower() in M.WORDS or len(w) > 3 and w not in M.FUNCS:
                prose |= {x[0] for x in r[m.start():m.end()]}
    rest = [(c, b) for i, (c, b) in enumerate(page.chars) if b and i not in prose and c.isascii() and c.isalnum()]
    return {no: [Counter(c for c, b in rest if abs((b[1] + b[3]) / 2 - y) < h and b[0] < x) for h in (.007, .010, .013, .016, .019, .022, .026, .031, .037, .045)] for no, x, y in tags}


def misspelled(tex, strips):
    """The letters and digits in which an equation differs from the PDF's own text: (too many, missing). None if they agree, or if so much
    differs that the strip must hold something else."""
    want = spelled(re.sub(r"\\text\s*\{[^{}]*\}", " ", tex))
    diff = min(((want - s, s - want) for s in strips), key=lambda d: sum(d[0].values()) + sum(d[1].values()))
    if diff[0]["0"] and diff[1]["o"]:                                                 # q_0 set with the letter o
        diff[0]["0"] -= 1; diff[1]["o"] -= 1
    diff = +diff[0], +diff[1]
    n = sum(diff[0].values()) + sum(diff[1].values())
    return diff if 0 < n <= max(1, min(3, 0.2 * sum(want.values()))) else None


def spelled(tex):
    """The letters and digits of an equation, whatever is Greek or a sign left out."""
    tex = re.sub(r"\\q?quad\s*(?:\\text\s*\{\s*)?\(\s*\d+\.\d+[A-Z]?-\d+[a-z]?\s*\)\s*\}?", " ", tex)
    return Counter(c for x in symbols(tex) if x[1:2] != ":" for c in x if c.isascii() and c.isalnum())


def display(line):
    """Is this line an equation by itself, not a sentence with maths in it?"""
    m = SEGMENT.search(line)
    if not m:
        return False
    rest = SEGMENT.sub(" ", line)
    return not re.search(r"[A-Za-z]", re.sub(r"\([^()]*\)", " ", rest)) and (bool(re.search(r"\$\$", line)) or E.real(m.group(1) or m.group(2)) and len(line) > 12)


def show_own(row):
    """What the PDF has, for people to read."""
    out = ""
    for x in row:
        x = "\u25a1" if x[:1] == "?" and len(x) > 1 else {"G:circ": "\u00b0", "G:infty": "\u221e", "G:partial": "\u2202"}.get(x) or next((c for c, n in M.GREEK.items() if x == "G:" + n), x[2:] if x[1:2] == ":" else x)
        out += (" " + x + " ") if len(x) > 2 or x in "=<>\u2264\u2265" else x
    return " ".join(out.split())


TAGGED = re.compile(r"(?:\\tag\*?\s*\{\s*|\()\s*(\d+\.\d+[A-Z]?-\d+[a-z]?)\s*[)}]")


def numbered(text):
    """{"12.1-58": the LaTeX of that equation} for the equations that carry a number, however the AI wrote it."""
    out = {}
    for l in text.split("\n"):
        cells = l.split("|") if l.count("|") > 1 and "\\big" not in l and "\\Big" not in l else [l]
        for x in cells:
            tags = re.findall(r"(?:\\tag\*?\s*\{\s*|\()\s*(\d+\.\d+[A-Z]?-\d+[a-z]?)\s*[)}]", x)
            if len(tags) != 1:
                continue
            segs = [m.group(1) or m.group(2) for m in SEGMENT.finditer(x)]
            words = SEGMENT.sub(" ", x).replace(tags[0], "")
            if not segs or len(re.findall(r"[A-Za-z]{3,}", words)) > 3:
                continue
            tex = " \\quad ".join(re.sub(r"\\quad\s*(?:\\text\s*\{)?\s*\(\s*" + re.escape(tags[0]) + r"\s*\)\s*\}?|\\tag\*?\s*\{[^{}]*\}", " ", s) for s in segs)
            lead = " ".join(re.findall(r"[A-Za-z]+", re.sub(r"[BI]\.?\s?C\.?\s*\d*", " ", words)))
            if tags[0] not in out:
                out[tags[0]] = (tex, (lead + " ") if lead else "")
    return {k: (r"\text{" + w + "}" if w else "") + v for k, (v, w) in out.items()}


# ---------- the equations of the two readings ----------
UNIT = re.compile(r"[A-Za-z\u00b0\u03a9\u03bc%]+")


def is_unit(tex):
    """A unit such as W/(m K), not an equation."""
    from .worth import dimension
    s = re.sub(r"\\left|\\right|[(){}]|\\,", " ", re.sub(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"\1/\2 ", re.sub(r"\\(?:text|mathrm)\s*\{([^{}]*)\}", r"\1", tex)))
    s = re.sub(r"\\cdot|\\times", " ", s.replace("\\circ", "\u00b0")).replace("^\u00b0", "\u00b0")
    return not re.search(r"[=<>]|\\(?!text|mathrm)[A-Za-z]{2,}", s) and bool(UNIT.search(s)) and dimension(re.sub(r"(?<=\u00b0)\s+", "", s)) is not None


LEAD = re.compile(r"^(?:\\text\s*\{\s*,?\s*(?i:at|for|when|where|if|as|with|in|and|or|let|then|thus|so|hence|here|now|also|is|on)(?:\s+all)?\s*,?\s*\}|(?:At|For|When|Where|If|As|With|And|Let|Then|Thus|at|for|when|where|if|as|with|and|let|then)\s+(?=[\\A-Za-z]))\s*")


def bare(tex):
    """An equation without the "At" in front of it, the comma after it and its number."""
    s = str(tex or "").strip()
    s = re.sub(r"\\q?quad\s*(?:\\text\s*\{\s*)?\(\s*\d+\.\d+[A-Z]?-\d+[a-z]?\s*\)\s*\}?|\\tag\*?\s*\{[^{}]*\}|\(\d+\.\d+[A-Z]?-\d+[a-z]?\)\s*$", " ", s)
    for _ in range(2):
        s = LEAD.sub("", s.strip())
    return s.strip(" ,.;:~")


def counts(b, carried=False):
    """Worth comparing: an equation, or the rest of one that started on the line above ("= -hA(T - T_1)")."""
    return E.real(b) or carried and len(symbols(b)) >= 3


def opened(p):
    """(a piece without an = sign in front of it, True if it had one)"""
    b = bare(p)
    rest = bare(re.sub(r"^\s*=", "", b))
    return rest, rest != b


def parts(tex):
    """The equations worth comparing in one piece of maths."""
    out = [opened(p) for p in M.pieces(M.tidy(re.sub(r"\\\|", "|", tex)))]
    return [b for b, carried in out if b and counts(b, carried) and not is_unit(b)]


def loose_parts(tex):
    """Expressions such as T_2 - T_1 in a sentence. Nobody expects a second look to list them, but if it has one, the signs must match."""
    return [b for p in M.pieces(M.tidy(tex)) if (b := bare(p)) and not E.real(b) and not is_unit(b) and len(symbols(b)) >= 3 and re.search(r"[A-Za-z0-9)}]\s*[-+/]", b)]


def confirmed(e, others, raw):
    """True if the other reading has this equation, by itself or as a part of a longer one. A sign in front of it counts."""
    if "=" in e:
        return not E.disagree([e], others, raw)
    if any(E.agree(e, x.strip()) for o in others for x in re.split(r"=|\\approx(?![a-z])|\\equiv(?![a-z])", o) if x.strip()):
        return True
    return E.real(e) and not E.disagree([e], others, raw)


def joined(texs):
    """Equations that run over several lines ("Q = q", then "= -hA(T - T_1)"), put together."""
    out = []
    for t in texs:
        for p in M.pieces(M.tidy(t)):
            b = bare(p)
            if out and re.match(r"\s*=", b):
                out[-1] += " " + b
            else:
                out.append(b)
    return [x for x in out if "=" in x]


def in_plain(e, text):
    """True if the text has this equation typed without dollar signs, signs included."""
    run = lambda s: re.sub(r"\s+", "", E.flow("".join(f" {M.GREEK[c]} " if c in M.GREEK else c for c in s)))
    a, b = run(e), run(text)
    return len(a) >= 5 and any(i == 0 or b[i - 1] not in "-+/" for i in (m.start() for m in re.finditer(re.escape(a), b)))


def second_parts(raw_lines):
    return [b for l in raw_lines for p in M.pieces(M.tidy(l)) if (b := opened(p)[0]) and not is_unit(b)]


def near(a, b):
    """How much two equations look alike. The same symbols in another order, such as T_1 - T_2 and T_2 - T_1, look very much alike."""
    return max(E.close(a, b), 0.9 if sorted(symbols(a)) == sorted(symbols(b)) else 0)


def condition(tex):
    """t = 0 or T = T_1: small enough to be written inside a sentence."""
    return all(x[0] in ("s", "n") or x[0] == "-" for x in A.sides(tex)) and len(symbols(tex)) <= 8


def skeleton(tex):
    """The build of an equation: where its fractions, powers and signs are, whatever its letters."""
    return re.sub(r"\\(?:" + "|".join(sorted(set(M.GREEK.values()) | {"infty", "ell"}, key=len, reverse=True)) + r") ?|[A-Za-z0-9](?![a-z]*[{|])", "x", re.sub(r"\\(frac|sqrt|bar|hat|dot|tilde|vec|int|sum|partial|exp|ln)", lambda m: "\u0001" + str(len(m.group())), E.key(tex)))


class Page:
    """The text of a page with everything known about it, to decide which of its equations are certain."""
    def __init__(self, text, own_page=None, cut=False):
        """cut: only a part of the page belongs to the chosen section."""
        self.text, self.own, self.cut = text, None, cut
        self.strips, self.reading, self.printed = {}, None, own_page.text().replace("\u2212", "-").replace(",", "") if own_page is not None else ""
        if own_page is not None:
            own = Own(own_page)
            if own.readable:
                self.own, self.reading, self.strips = own, Reading(text, own), bands(own_page)
        self.items = []                                                          # every piece of maths: {"tex", "line", "small", "parts", "no"}
        spans = {(s["line"], s["tex"]): s for s in (self.reading.spans if self.reading else ())}
        for n, l in enumerate(text.split("\n")):
            shown = display(l)
            for m in SEGMENT.finditer(l):
                tex = m.group(1) or m.group(2)
                ps = parts(tex)
                no = TAGGED.findall(tex) or (TAGGED.findall(l) if len(TAGGED.findall(l)) == 1 else [])
                self.items.append({"tex": tex, "line": n, "small": not shown, "parts": ps, "span": spans.get((n, tex)), "no": no[0] if len(no) == 1 else None})

    def spelling(self, tex, no=None):
        """"right", "wrong" (with the difference) or "" for the letters and digits of an equation, by the PDF's own text."""
        if no in self.strips:
            m = misspelled(tex, self.strips[no])
            bare_ = spelled(re.sub(r"\\text\s*\{[^{}]*\}", " ", tex))
            exact = any(s in (spelled(tex), bare_) for s in self.strips[no])
            return ("right", None) if exact else ("wrong", m) if m else ("", None)
        n = sum(spelled(tex).values())
        if n >= 3 and any(spelled(tex) == s for strips in self.strips.values() for s in strips):
            return "right", None
        return "", None

    def check(self, item, alt="", missing=False):
        """A doubt about one piece of maths, or None if it is certain. alt: what the second reading has in its place. missing: the second
        reading doesn't have it at all."""
        tex = item["tex"]
        verdict, got = self.reading.judge(item["span"]) if item["span"] else ("?", [])
        if verdict == "other":
            fixed = mended(tex, got)
            return doubt("small" if item["small"] else "equation", tex, fixed or alt, "The PDF's own text differs from this.", own=self.passage(*item["span"]["own"]))
        if verdict == "same" and "\\frac" not in tex:                               # the AI and the PDF's own text agree, signs included
            return None
        state, diff = self.spelling(tex, item["no"]) if not item["small"] else ("", None)
        if state == "wrong":
            also = self.spelling(alt, item["no"])[0] == "right" if alt else False
            say = [f"it has {', '.join(diff[1].elements())}, which the text lacks" if diff[1] else "", f"it doesn't have the {', '.join(diff[0].elements())} of the text" if diff[0] else ""]
            return doubt("equation", tex, alt, "The PDF's own text has other letters or numbers here: " + " and ".join(x for x in say if x) + "." + (" It agrees with the second reading." if also else ""))
        if alt:
            if state == "right" and self.spelling(alt, item["no"])[0] != "right" and skeleton(tex) == skeleton(alt):
                return None                                                      # g read as 8: the PDF has the g, and nothing else differs
            return doubt("small" if item["small"] else "equation", tex, alt, "Two readings of this equation differ.")
        if verdict == "?" and item["small"] and self.own and (odd := self.unprinted(item)):
            return doubt("small", tex, "", f"The PDF's own text doesn't have the number {odd} anywhere on this page.")
        if missing and item["parts"]:
            if verdict == "same" or missing == "at" and state == "right":            # only "at x = 0" is missing, and the PDF has its number
                return None
            return doubt("small" if item["small"] else "equation", tex, "", "Only one reading has this" + (", and the PDF's own text doesn't confirm it." if self.own else "."))
        return None

    def unprinted(self, item):
        """A number of two or more digits in a sentence that the PDF's own text doesn't have, such as the 25 read where 1/2 z is printed.
        Only for sentences the PDF holds as text, because an equation in a picture isn't in there anyway."""
        tex, have = item["tex"], re.sub(r"\s+", " ", self.printed)
        near = [w for w in re.findall(r"[A-Za-z]{4,}", SEGMENT.sub(" ", self.text.split("\n")[item["line"]]))]
        if len(near) < 5 or sum(w in have for w in near) < 0.8 * len(near):
            return ""
        t = re.sub(r"\\tag\*?\s*\{[^{}]*\}|\(\s*\d+\.\d+[A-Z]?-\d+[a-z]?(?:\s*,\s*\d+)*\s*\)", " ", tex).replace(",", "")
        for n in re.findall(r"(?<![\d.])\d+(?:\.\d+)?(?![\d.]*\d)", t):
            if len(n) >= 2 and not re.search(r"(?<!\d)" + re.escape(n) + r"(?!\d)", have):
                return n
        return ""

    def odd_names(self):
        """A symbol the AI calls something else than on the rest of the page: xi for the shape it calls zeta everywhere else."""
        out = []
        if not self.reading:
            return out
        over, k = {}, self.own.row
        for x, y in zip(k, k[1:]):
            if x[:2] == "A:":
                over.setdefault(y[:1], set()).add(x[2:])
        for it in self.items:                                                    # a bar where the PDF only ever has a hat over that letter
            for m in re.finditer(r"\\(bar|overline|hat|widehat|tilde|dot)\s*\{?\s*([A-Za-z])", it["tex"]):
                a, have = ACCENT[m.group(1)], over.get(m.group(2))
                if have and a not in have and len(have) == 1:
                    b = next(iter(have))
                    out.append(doubt("small" if it["small"] else "equation", it["tex"], re.sub(r"\\" + m.group(1) + r"(?=\s*\{?\s*" + m.group(2) + ")", lambda _: "\\" + b, it["tex"]), f"The PDF has $\\{b}{{{m.group(2)}}}$ on this page, not $\\{a}{{{m.group(2)}}}$."))
                    break
        best = {}
        for (shape_, name), n in self.reading.names.items():
            best.setdefault(shape_, Counter())[name] += n
        for it in self.items:
            v, got = self.reading.judge(it["span"]) if it["span"] else ("?", [])
            if v != "same" or len(got) != it["span"]["to"] - it["span"]["from"]:
                continue
            for x, y in zip(self.reading.row[it["span"]["from"]:it["span"]["to"]], got):
                c = best.get(y)
                if c and x[:2] == "G:" and c.most_common(1)[0][0] != x and c.most_common(1)[0][1] >= 3 and c[x] <= 0.25 * c.most_common(1)[0][1]:
                    a, b = "\\" + x[2:], "\\" + c.most_common(1)[0][0][2:]
                    out.append(doubt("small", it["tex"], re.sub(re.escape(a) + r"(?![A-Za-z])", lambda m: b, it["tex"]), f"On the rest of the page this symbol is read as ${b}$."))
                    break
        return out

    def left_out(self):
        """Sentences and row labels of the PDF that the AI's text doesn't have."""
        if not self.reading:
            return []
        out, R, W = [], self.reading, {x for x in self.reading.a if len(x) > 2 and x.isalpha()}
        blocks = []                                                               # a lost sentence can share a few symbols with what follows it
        for op, i, j, k, l in R.ops:
            if op == "equal":
                if blocks and blocks[-1] and (j - i > 8 or sum(len(x) > 2 for x in R.row[i:j]) > 2):
                    blocks.append(None)
                elif blocks and blocks[-1]:
                    blocks[-1][4] = [i, j, k, l]
                continue
            if blocks and blocks[-1]:
                blocks[-1][1], blocks[-1][3], blocks[-1][4] = j, l, None
            else:
                blocks.append([i, j, k, l, None])
        for i, j, k, l, _ in filter(None, blocks):
            if l - k < 2 or self.cut and (i == 0 or j >= len(R.row)):              # the neighbouring section was cut off there
                continue
            words = [x for x in self.own.row[k:l] if len(x) > 2 and x.isalpha() and x not in M.FUNCS]
            mine = [x for x in R.row[i:j] if len(x) > 2 and x.isalpha()]
            if len(mine) > 0.4 * len(words):
                continue
            here = R.owner[min(i, len(R.owner) - 1)][1] if R.owner else 0
            line = self.text.split("\n")[here] if here is not None else ""
            boxes = [b for b in self.own.at[k:l] if b]
            if boxes and (max(b[3] for b in boxes) < 0.085 or min(b[1] for b in boxes) > 0.93):
                continue                                                          # the running title or the page number
            wide = max(b[2] for b in boxes) - min(b[0] for b in boxes) if boxes else 0
            if len(words) >= 8 and wide > 0.35 and sum(w not in W for w in words) >= 2 and len(words) >= 0.35 * (l - k):
                out.append(doubt("words", "", "", "The AI left this out.", own=self.passage(k, l), line=here))
            elif 2 <= len(words) and "|" in line and i > 0 and sum(w in W for w in words) < len(words):
                rows = sorted({R.owner[x][1] for x in (i - 1, min(i, len(R.owner) - 1), min(j, len(R.owner) - 1)) if "|" in self.text.split("\n")[R.owner[x][1]]})
                out.append(doubt("words", "", "", "The AI left these words out of the table, so the rows beside them may be mixed up.", own=self.passage(k, l), rows=[self.text.split("\n")[r] for r in rows]))
        return out[:6]

    def passage(self, k, l):
        """The PDF's text from one symbol of the row to another, as it is printed."""
        a, b = self.own.at[k], self.own.at[l - 1]
        cs = self.own.page.chars
        i = next((n for n, (c, x) in enumerate(cs) if x == a), 0)
        j = next((n for n in range(len(cs) - 1, -1, -1) if cs[n][1] == b), len(cs) - 1)
        if j < i or j - i > 3000:
            return " ".join(x if x[:1] != "?" else glyphs.LOST for x in self.own.row[k:l])
        while j + 1 < len(cs) and cs[j + 1][0] in ")].,:":
            j += 1
        word = lambda n, d: n if not cs[n][0].isalpha() or not (0 < n + d < len(cs)) or not cs[n + d][0].isalpha() else word(n + d, d)
        i, j = word(i, -1), word(j, 1)
        part = type("P", (), {"chars": cs[i:j + 1]})()
        return " ".join(glyphs.Page.text(part).split())


def mended(tex, got):
    """The LaTeX with the one letter, digit or sign changed that the PDF has differently, or "". """
    row = symbols(tex)
    if len(row) != len(got):
        return ""
    diff = [(k, a, b) for k, (a, b) in enumerate(zip(row, got)) if loose(a) != loose(b)]
    if diff and all(a[:2] == b[:2] == "A:" for _, a, b in diff) and len({(a, b) for _, a, b in diff}) == 1:                 # a bar read for a hat
        old = {"bar": r"\\(?:bar|overline)", "hat": r"\\(?:hat|widehat)"}.get(diff[0][1][2:], r"\\" + diff[0][1][2:])
        return re.sub(old + r"(?![A-Za-z])", lambda m: "\\" + diff[0][2][2:], tex) if len(diff) == sum(x == diff[0][1] for x in row) else ""
    if len(diff) != 1 or len(diff[0][1]) != 1 or len(diff[0][2]) != 1:
        return ""
    k, a, b = diff[0]
    nth = sum(x == a for x in row[:k])
    spots = [m.start() for m in re.finditer(r"(?<![\\A-Za-z])" + re.escape(a) + r"(?![A-Za-z])" if a.isalpha() else re.escape(a), tex)]
    return tex[:spots[nth]] + b + tex[spots[nth] + 1:] if nth < len(spots) and len(spots) == row.count(a) else ""


def doubt(kind, tex, alt, why, **more):
    return {"kind": kind, "tex": tex, "alt": alt, "why": why, "state": "open", **more}


def number(ds):
    """Gives every doubt an id, and leaves out the ones that say the same thing twice."""
    out, seen = [], set()
    for d in ds:
        k = d["kind"], d["tex"], d["alt"], d.get("own", "")
        if d["tex"] and any(o["tex"] == d["tex"] for o in out) or k in seen:
            continue
        seen.add(k)
        out.append({"id": len(out) + 1, **d})
    return out


def compare(text, second, raw="", both_ways=True, own_page=None, cut=False):
    """The doubts about a page the AI has just read. second: the equations of its second look, raw: that whole reply."""
    pg = Page(text, own_page, cut)
    two = second_parts(second)
    ds, used = [], set()
    pool = [(it, p) for it in pg.items for p in it["parts"] + loose_parts(it["tex"])]
    mine, theirs = [p for _, p in pool] + joined([it["tex"] for it in pg.items]), two + joined(second)
    apart = {}                                                                   # equations of the second reading that the text doesn't have, by the nearest one
    alone = []
    for q in two:
        if not counts(q, True) or confirmed(q, mine, text) or in_plain(q, text):
            continue
        no = next((n for n, t in numbered(raw).items() if E.key(q) in E.key(t)), None)
        best = max(pool, key=lambda x: (x[0]["no"] == no and no is not None, near(q, x[1])), default=None)
        if best and (near(q, best[1]) > 0.5 or best[0]["no"] == no and no) and not confirmed(best[1], theirs, raw):
            apart.setdefault(id(best[0]), (best[0], best[1], q))
        else:
            alone.append(q)
    for it in pg.items:
        if id(it) in apart:
            _, p, q = apart[id(it)]
            if "=" in p and p in it["tex"]:
                q = next((x for x in joined(second) if q in x and x.count("=") >= p.count("=")), q)
            alt = it["tex"].replace(p, q) if p in it["tex"] else q if len(it["parts"]) == 1 else q
            d = pg.check(it, alt=alt)
        else:
            gone = [p for p in it["parts"] if not confirmed(p, theirs, raw or "\n".join(two))] if both_ways else []
            missing = bool(gone) and ("at" if len(gone) < len(it["parts"]) and all(condition(p) for p in gone) else True)
            d = pg.check(it, missing=missing)
        if d:
            ds.append(d)
    for q in alone:
        if "=" in q and not condition(q) and len(symbols(q)) >= 5 and (not pg.strips or pg.spelling(q)[0] == "right"):
            ds.append(doubt("equation", "", q, "Only the second reading has this equation."))
    ds += pg.odd_names() + pg.left_out()
    for n, l in enumerate(text.split("\n")):
        if "[unreadable]" in l.lower():
            ds.append(doubt("line", l, "", "The AI could not read part of this line."))
    return number(ds)


# ---------- a page read by an older version ----------
DIFFER = re.compile(r"^Two readings of an equation differ\. In the text: \$(.*)\$\. In the second reading: \$(.*)\$\.$", re.S)
ONLY = re.compile(r"^Only one of two readings has this equation: \$(.*)\$\.$", re.S)
MORE = re.compile(r"^(\d+) more equations differ between the two readings\.$")
NUMBERS = "These numbers are in the picture but not in the AI's text"
APART = "Two readings of this page disagree"


def cleaned(text):
    """A stored text with the slips of older versions put right."""
    new = M.join_lines(M.from_latex(text))
    if new == text:
        return text
    old = text.split("\n")
    vocab = M.vocabulary(new)
    return "\n".join(l if l in old else M.mark(l, vocab, False) for l in new.split("\n"))


def again(text, reasons, own_page=None, lines=(), cut=False):
    """(text, doubts, reasons that still hold for the whole page) for a page that version 1.4 or 1.5 marked unclear. It only kept the
    first four differences between the two readings, so when it found more, the equations it can't vouch for stay in doubt."""
    from .reader import agreement
    was = [p for m in SEGMENT.finditer(text) for p in parts(m.group(1) or m.group(2))]
    text = cleaned(text)
    pg = Page(text, own_page, cut)
    ds, stay, more, last, only_first = [], [], 0, -1, False
    pool = [(n, it, p) for n, it in enumerate(pg.items) for p in it["parts"]]

    def home(tex):
        b = bare(cleaned("$" + tex + "$").strip("$ ")) if "$" not in tex else bare(tex)
        hit = next((x for x in pool if E.agree(x[2], b)), None) or next((x for x in pool if E.key(b) and E.key(b) in E.key(x[1]["tex"])), None)
        return b, hit
    for w in reasons:
        if m := DIFFER.match(w):
            a, hit = home(m.group(1))
            b = bare(m.group(2))
            if not E.agree(a, b) and not is_unit(b) and not (hit and E.agree(hit[2], b)) and not any(E.agree(p, b) for _, _, p in pool):
                if hit and E.close(a, b) > 0.75:
                    alt = hit[1]["tex"].replace(hit[2], b) if hit[2] in hit[1]["tex"] else b
                    if d := pg.check(hit[1], alt=alt):
                        ds.append(d)
                elif hit and (d := pg.check(hit[1], missing=True)):
                    ds.append(d)
        elif m := ONLY.match(w):
            b, hit = home(m.group(1))
            if is_unit(b):
                continue
            if hit and not E.matches(b, was):
                continue                                                          # the second reading had it, and now that the text is put right they agree
            if hit:
                last, only_first = max(last, hit[0]), True
                if d := pg.check(hit[1], missing=True):
                    ds.append(d)
            elif "=" in b and not condition(b) and len(symbols(b)) >= 5 and not any(E.close(b, p) > 0.9 for _, _, p in pool) and (not pg.strips or pg.spelling(b)[0] == "right"):
                ds.append(doubt("equation", "", b, "Only the second reading has this equation."))
        elif m := MORE.match(w):
            more = int(m.group(1))
        elif w.startswith(NUMBERS):
            if lost := E.missing_numbers(lines, text):
                stay.append(NUMBERS + ": " + ", ".join(lost[:6]) + ".")
        elif w.startswith(APART):
            if pg.own is None:
                stay.append(w)
            elif agreement(own_page.text(), text) < 0.7 and agreement(text, own_page.text()) < 0.85:
                stay.append(w)
        else:
            stay.append(w)
    for it in pg.items:                                                            # what the PDF's own text says about the rest
        if not any(d["tex"] == it["tex"] for d in ds) and (d := pg.check(it)):
            ds.append(d)
    ds += pg.odd_names() + pg.left_out()
    if more:
        # Older versions listed the differences in the order of the page, and what only the first reading had came last.
        rest = [it for n, it in enumerate(pg.items) if (n > last or not only_first) and it["parts"] and not any(d["tex"] == it["tex"] for d in ds)]
        rest = [it for it in rest if not (it["span"] and pg.reading.judge(it["span"])[0] == "same" and "\\frac" not in it["tex"])]
        if rest:
            ds.append(doubt("unknown", "", "", f"An older version found {more} more difference{'s' if more > 1 else ''} between its two readings here, but didn't note where. Read the page again with AI to settle this.", texs=list(dict.fromkeys(it["tex"] for it in rest))))
    return text, number(ds), stay


# ---------- using a page that is only partly certain ----------
def hidden(p):
    """The pieces of maths and the lines of a page that nobody may ask about."""
    out = []
    for d in p.get("doubt") or []:
        out += [d["tex"]] if d["tex"] else []
        out += d.get("texs") or []
        out += d.get("rows") or []
    return out


def usable(p, hole=HOLE):
    """The text of a page without the parts in doubt."""
    text = p["text"]
    gone = hidden(p)
    if not gone:
        return text
    rows = {r for d in p["doubt"] for r in d.get("rows") or []} | {d["tex"] for d in p["doubt"] if d["kind"] == "line"}
    out = []
    for l in text.split("\n"):
        if l in rows:
            l = hole
        else:
            full = display(l)
            for t in gone:
                for m in (f"$${t}$$", f"${t}$"):
                    if m in l:
                        l = hole if full else l.replace(m, "[unclear]")
        if l != hole or not out or out[-1] != hole:
            out.append(l)
    return "\n".join(out)


def settle(p, id, action, typed=""):
    """(new text, doubts left) after you decided about one doubt. first: the text is right. second: the other reading is right.
    typed: what you wrote instead. out: nobody may ask about it. add: put the words the AI left out into the text."""
    d = next(x for x in p["doubt"] if x["id"] == id)
    text, left = p["text"], [x for x in p["doubt"] if x["id"] != id]
    new = d["alt"] if action == "second" else typed.strip().strip("$").strip() if action == "typed" else ""
    if action in ("second", "typed"):
        if not new:
            raise ValueError("Type the equation first.")
        if d["tex"] and d["kind"] != "line":
            text = text.replace("$" + d["tex"] + "$", "$" + new + "$")
        elif d["kind"] == "line":
            text = text.replace(d["tex"], typed.strip())
        else:
            text = text.rstrip() + "\n$$" + new + "$$"
    elif action == "add":
        ls = text.split("\n")
        n = min(d.get("line", len(ls)), len(ls))
        ls[n:n] = [d["own"]]
        text = "\n".join(ls)
    elif action == "out":
        if d["kind"] != "words" or d.get("rows"):
            left = [{**x, "state": "out"} if x["id"] == id else x for x in p["doubt"]]
    return text, left


def is_open(p):
    return any(d["state"] == "open" for d in p.get("doubt") or [])
