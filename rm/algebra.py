"""Compares equations by what they say, not by how they are written.

An equation is read into a tree, its symbols get random values, and two forms are the same if they always come out equal.
So \\frac{T_2-T_1}{L}x and \\left(\\frac{T_2-T_1}{L}\\right)x are the same, and T_1-T_2 and T_2-T_1 are not. Anything this
module can't read is never called equal, so the checks fall back on the written form."""
import cmath, re, zlib
from functools import lru_cache
from . import maths

GREEK = set(maths.GREEK.values()) | {"epsilon", "varphi", "ell", "hbar", "Upsilon", "infty", "varrho", "nabla"}
DECOR = {"bar": "bar", "overline": "bar", "dot": "dot", "ddot": "ddot", "hat": "hat", "vec": "vec", "tilde": "tilde", "underline": "under", "mathbf": "", "boldsymbol": "", "mathit": "", "mathcal": ""}
DROP = {"left", "right", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr", "biggl", "biggr", "Biggl", "Biggr", "displaystyle", "textstyle", "limits", "nolimits", ",", ";", ":", "!", " ", "quad", "qquad", "boxed", "space"}
FUNC = {"ln": cmath.log, "log": lambda z: cmath.log(z) / cmath.log(10), "exp": cmath.exp, "sin": cmath.sin, "cos": cmath.cos, "tan": cmath.tan, "sinh": cmath.sinh, "cosh": cmath.cosh, "tanh": cmath.tanh,
        "cot": lambda z: 1 / cmath.tan(z), "sec": lambda z: 1 / cmath.cos(z), "csc": lambda z: 1 / cmath.sin(z), "arcsin": cmath.asin, "arccos": cmath.acos, "arctan": cmath.atan}
RELS = {"=": "=", "\\approx": "=", "\\equiv": "=", "\\cong": "=", "<": "<", ">": ">", "\\le": "<=", "\\leq": "<=", "\\ge": ">=", "\\geq": ">=", "\\neq": "!=", "\\ne": "!=", "\\propto": "~", "\\sim": "~"}
ARGS = set("x y z r t s X Y R \\tau \\theta \\xi \\eta \\phi".split())                       # T(x): the value of T at x, not T times x
VALUED = set("T Y C c u v V P p y f g F G q Q \\theta \\Theta \\phi \\rho \\psi N n A x h H E I i S W w".split())
DEPENDENT = set("T Y C u v V P p y q \\theta \\Theta \\phi \\psi N n".split())
NAMED = {"Bi", "Fo", "Nu", "Re", "Pr", "Gr", "Ra", "Sc", "Sh", "St", "Pe", "We", "Fr", "Ma", "Le", "Da", "Eu", "pH"}
CONSTANT = re.compile(r"(c|C|K)_\d$")
SMALL = set("the a an of in is to and at by for with its from on per that".split())


class Unreadable(Exception):
    pass


def _tokens(tex):
    tex = re.sub(r"\\(?:text|mathrm)\s*\{\s*([A-Z]{3,5})\s*\}", lambda m: " ".join(m.group(1)), tex)              # $NPV$ and \text{NPV}
    s = re.sub(r"\\(?:text|mathrm|operatorname)\s*\{\s*([A-Za-z]{1,2})\s*\}", lambda m: "{" + m.group(1) + "}" if len(m.group(1)) == 1 else m.group(1) if m.group(1) in NAMED else m.group(), maths.tidy(tex))
    ts = re.findall(r"\\(?:text|mathrm|operatorname|textbf)\s*\{[^{}]*\}|\\[A-Za-z]+|\\.|\d+(?:\.\d+)?|\.\d+|" + "|".join(NAMED) + r"|\.{2,}|\S", s)
    out = []
    for i, t in enumerate(ts):
        if t[0] == "\\" and t[1:] in DROP and t != "\\{":
            if t[1:] == "left" and i + 1 < len(ts) and ts[i + 1] == ".":
                ts[i + 1] = "\\ "
            continue
        out.append(t)
    return out


class Tree:
    """nodes: ("n", value) ("s", name) ("+", [nodes]) ("*", [nodes]) ("/", a, b) ("^", a, b) ("-", a) ("f", name, a) ("o", name, [nodes]) for anything opaque"""
    def __init__(self, tex, wide=False):
        self.t, self.i, self.wide = _tokens(tex), 0, wide
        j = " ".join(self.t)
        self.d = bool(re.search(r"\\partial|\\int|\\frac \{ d (\^ (\{ )?\d (\} )?)?(\\?[A-Za-z]+ )?.*?\} \{ d \\?[A-Za-z]|(?<![A-Za-z\\])d \\?[A-Za-z]+ (_ \S+ )?/ d ", j))
        self.parts = self.chain()
        if self.i < len(self.t):
            raise Unreadable

    def at(self, k=0):
        return self.t[self.i + k] if self.i + k < len(self.t) else ""

    def chain(self):
        out = [("", self.sum())]
        while self.at() in RELS:
            r = RELS[self.at()]; self.i += 1
            out.append((r, self.sum()))
        return out

    def sum(self):
        out, sign = [], 1
        while self.at() in ("+", "-"):
            sign = -sign if self.at() == "-" else sign; self.i += 1
        out.append(self.product() if sign > 0 else ("-", self.product()))
        while self.at() in ("+", "-"):
            sign = 1 if self.at() == "+" else -1; self.i += 1
            while self.at() in ("+", "-"):
                sign = -sign if self.at() == "-" else sign; self.i += 1
            x = self.product()
            out.append(x if sign > 0 else ("-", x))
        out = [x for x in out if not (x[0] == "cancel" or x[0] == "-" and x[1][0] == "cancel")] or [("n", 0)]        # a struck-out term is gone
        return out[0] if len(out) == 1 else ("+", out)

    STOP = {"+", "-", ")", "]", "}", "\\}", ",", "", "|", "&"}

    def product(self, first=None):
        out = [first or self.power()]
        while True:
            t = self.at()
            if t in self.STOP or t in RELS:
                break
            if t in ("\\cdot", "\\times", "*"):
                self.i += 1
                while self.at() == "-":
                    self.i += 1; out.append(("n", -1))
                out.append(self.power())
            elif t in ("/", "\\div"):
                self.i += 1
                b = self.power()
                if self.wide:
                    while self.at() not in self.STOP and self.at() not in RELS and self.at() not in ("\\cdot", "\\times", "*", "/", "\\div"):
                        b = ("*", [b, self.power()])
                out = [("/", ("*", out) if len(out) > 1 else out[0], b)]
            else:
                x = self.power()
                if out[-1][0] == "op":
                    out[-1] = ("o", out[-1][1], [self.product(x)])                      # d/dx acts on everything after it
                else:
                    out.append(x)
        if out[-1][0] == "op":
            raise Unreadable
        return out[0] if len(out) == 1 else ("*", out)

    def power(self):
        x = self.base()
        while True:
            t = self.at()
            if t == "^":
                self.i += 1
                if self.at() == "\\circ" or self.at() == "{" and self.at(1) == "\\circ":
                    self.i += 1 if self.at() == "\\circ" else 3
                    x = ("*", [x, ("s", "degree")]); continue
                x = ("^", x, self.arg())
            elif t == "_":
                self.i += 1
                x = ("*", [x, ("s", "at:" + self.name())])                             # (...)_x: the value at x
            elif t == "'" or t == "\\prime":
                self.i += 1; x = ("s", x[1] + "'") if x[0] == "s" else ("o", "'", [x])
            elif t in ("|", "\\|") and self.at(1) == "_":
                self.i += 2
                x = ("*", [x, ("s", "at:" + self.name())])
            elif t == "!":
                self.i += 1; x = ("o", "!", [x])
            else:
                return x

    def arg(self):
        """What follows ^ or \\frac: a group in braces, or one thing."""
        if self.at() == "{":
            self.i += 1
            x = self.sum()
            if self.at() != "}":
                raise Unreadable
            self.i += 1
            return x
        t = self.at()
        if t[:1].isdigit() and len(t) > 1 and "." not in t:                             # \frac12
            self.t[self.i:self.i + 1] = list(t)
        return self.base()

    def name(self):
        """A subscript as text."""
        if self.at() != "{":
            t = self.at(); self.i += 1
            return re.sub(r"\\(?:text|mathrm)\s*\{([^{}]*)\}", r"\1", t).strip("\\ ")
        n, out = 0, ""
        while True:
            t = self.at()
            if not t:
                raise Unreadable
            self.i += 1
            n += (t == "{") - (t == "}")
            if n == 0:
                return re.sub(r"[\s,]", "", out)
            if t not in "{}":
                out += re.sub(r"\\(?:text|mathrm|operatorname)\s*\{([^{}]*)\}", r"\1", t).strip("\\")

    def symbol(self, letter, deco=""):
        sub = ""
        while self.at() == "_" or self.at() == "^" and self.at(1) in ("*", "'", "\\ast"):
            s = self.at() == "_"; self.i += 1
            if s:
                sub += "_" + self.name()
            else:
                self.i += 1; sub += "*"
        name = deco + letter.lstrip("\\") + sub
        # T(x) and Y(\tau, X) name a value; k(T_1 - T_2) is a product
        if self.at() == "(" and letter in VALUED:
            k, seen = self.i + 1, []
            while k < len(self.t) and self.t[k] in ARGS | {","}:
                seen.append(self.t[k]); k += 1
            if seen and k < len(self.t) and self.t[k] == ")" and len(seen) % 2 and seen[0] != letter:
                self.i = k + 1
        return ("s", name)

    def base(self):
        t = self.at()
        if t in self.STOP and t != "|":
            raise Unreadable
        self.i += 1
        if t == "^" and self.at() == "\\circ":
            self.i += 1
            return ("s", "degree")
        if t[0].isdigit() or t[0] == "." and len(t) > 1 and t[1].isdigit():
            return ("n", float(t))
        if t in ("(", "[", "{", "\\{", "|"):
            x = self.sum()
            while self.at() == ",":
                self.i += 1
                x = ("o", "list", [x, self.sum()])
            if self.at() != {"(": ")", "[": "]", "{": "}", "\\{": "\\}", "|": "|"}[t]:
                raise Unreadable
            self.i += 1
            return ("o", "abs", [x]) if t == "|" else x
        if t == "d" and self.d or t in ("\\partial",):
            return self.differential()
        if t.isalpha():
            if t == "e" and self.at() == "^":
                self.i += 1
                return ("f", "exp", self.arg())
            return self.symbol(t)
        if re.fullmatch(r"\.{2,}", t):
            return ("s", "dots")
        if t[0] != "\\":
            raise Unreadable
        c = t[1:]
        m = re.fullmatch(r"\\(?:text|mathrm|operatorname|textbf)\s*\{([^{}]*)\}", t)
        if m:
            w = m.group(1).strip()
            if w in FUNC:
                return self.function(w)
            return ("s", words(w)) if len(w) > 2 or " " in w else self.symbol(w)
        if c in ("frac", "dfrac", "tfrac"):
            return self.fraction()
        if c == "sqrt":
            n = ("n", 2)
            if self.at() == "[":
                self.i += 1; n = self.sum()
                if self.at() != "]":
                    raise Unreadable
                self.i += 1
            return ("^", self.arg(), ("/", ("n", 1), n))
        if c in FUNC:
            return self.function(c)
        if c == "pi":
            return ("n", cmath.pi)
        if c in ("cdots", "ldots", "dots"):
            return ("s", "dots")
        if c in ("cancel", "bcancel", "xcancel"):
            return ("cancel", self.arg())
        if c in ("int", "sum", "prod", "lim", "oint", "iint"):
            marks = {}
            while self.at() in ("_", "^"):
                k = self.at(); self.i += 1; marks[k] = self.name()
            return ("o", c + "|" + marks.get("_", "").replace("rightarrow", "to") + "|" + marks.get("^", ""), [self.product()])
        if c == "Delta":
            n = self.at()
            if n.isalpha() or n[:1] == "\\" and n[1:] in GREEK:
                self.i += 1
                return self.symbol(n, "Δ")
            if n == "(":
                return ("op", "Delta")
            return ("s", "Delta")
        if c in DECOR:
            if self.at() != "{":
                n = self.at(); self.i += 1
                return self.symbol(n, DECOR[c])
            k = self.i
            self.i += 1
            n = self.at()
            if n.isalpha() or n[:1] == "\\" and n[1:] in GREEK | {"Delta"}:
                self.i += 1
                x = self.symbol(n, DECOR[c])
                if self.at() == "}":
                    self.i += 1
                    if self.at() == "_":
                        self.i += 1
                        x = ("s", x[1] + "_" + self.name())
                    return x
            self.i = k
            return ("o", c, [self.arg()])
        if c in GREEK:
            return self.symbol(t)
        if t == "\\%":
            return ("n", 0.01)
        raise Unreadable

    def function(self, name):
        n = None
        if self.at() == "_":
            self.i += 1; name += "_" + self.name()
        if self.at() == "^":
            self.i += 1; n = self.arg()
        if self.at() in ("(", "[", "{", "\\{"):
            x = self.power()
        else:
            x = [self.power()]
            while self.at() not in self.STOP and self.at() not in RELS and self.at() not in ("\\cdot", "\\times", "*", "/", "(", "[") and self.at()[1:] not in FUNC:
                x.append(self.power())
            x = x[0] if len(x) == 1 else ("*", x)
            if self.at() == "/" and self.at(1)[:1] not in ("(", "["):                    # ln a/b
                self.i += 1; x = ("/", x, self.power())
        x = ("f", name, x)
        return ("^", x, n) if n else x

    def fraction(self):
        k = self.i
        if self.at() == "{" and self.at(1) in ("d", "\\partial"):                    # \frac{d}{dx} and \frac{d^2}{dx^2} act on what follows
            j = self.i + 2
            if self.t[j:j + 1] == ["^"]:
                j += 4 if self.t[j + 1:j + 2] == ["{"] else 2
            if self.t[j:j + 1] == ["}"]:
                self.i = j + 1
                a = self.i
                x = self.arg()
                order = "".join(self.t[k + 2:j]).strip("^{}") or "1"
                return ("op", f"D{order}|" + key(x))
        self.i = k
        a = self.arg()
        return ("/", a, self.arg())

    def differential(self):
        """dT, d^2T and d(rT) as symbols of their own, so dT/dx is one divided by the other."""
        order = "1"
        if self.at() == "^":
            self.i += 1; order = self.name()
        n = self.at()
        if n == "(":
            return ("o", f"d{order}", [self.base()])
        if not (n.isalpha() or n[:1] == "\\" and n[1:] in GREEK | {"bar", "overline", "dot", "Delta", "hat"} or n.startswith(("\\text", "\\mathrm"))):
            raise Unreadable
        x = self.base()
        if x[0] == "s":
            return ("s", f"d{order}:{x[1]}")
        return ("o", f"d{order}", [x])


def words(w):
    """Words used as a symbol, by what they say: "rate of energy in" """
    return "w:" + " ".join(x for x in re.findall(r"[a-z0-9]+", w.lower()) if x not in SMALL or x in ("in",))


def key(node):
    """A name for a node, the same for equal nodes, so that opaque parts can be compared."""
    v = [value(node, t) for t in (101, 102)]
    return ",".join("?" if x is None else f"{x.real:.7g}{x.imag:+.5g}" for x in v)


def _rand(name, trial):
    h = zlib.crc32(f"{trial}/{name}".encode()) / 2 ** 32
    return (0.55 + 1.7 * ((h * 7919.137) % 1)) * (0.06 if trial == 2 else 1)              # once with small numbers, so e^{-75x} isn't lost


def value(node, trial, env=None):
    """The value of a tree with random numbers for its symbols, or None. env: symbols with a given value."""
    env = env or {}

    def go(n):
        k = n[0]
        if k == "n":
            return complex(n[1])
        if k == "s":
            return complex(env[n[1]]) if n[1] in env else complex(_rand(n[1], trial))
        if k == "+":
            return sum(go(x) for x in n[1])
        if k == "-":
            return -go(n[1])
        if k == "*":
            p = 1 + 0j
            for x in n[1]:
                p *= go(x)
            return p
        if k == "/":
            return go(n[1]) / go(n[2])
        if k == "^":
            a, b = go(n[1]), go(n[2])
            return a ** b if a else 0j
        if k == "f":
            f, _, base = n[1].partition("_")
            z = FUNC[f](go(n[2]))
            return z if not base or f != "log" else cmath.log(go(n[2])) / (cmath.log(float(base)) if base.replace(".", "").isdigit() else cmath.log(_rand("base" + base, trial)))
        if k == "cancel":
            return 0j
        if k == "o":                                                                   # equal insides give equal values, and nothing more is known
            return complex(_rand(n[1] + ";".join(f"{(z := go(x)).real:.8g}{z.imag:+.6g}" for x in n[2]), 7))
        raise Unreadable
    try:
        z = go(node)
        return z if cmath.isfinite(z) else None
    except (ZeroDivisionError, OverflowError, ValueError, KeyError, Unreadable):
        return None


def symbols_in(node):
    out = set()

    def go(n):
        if n[0] == "s":
            out.add(n[1])
        elif n[0] != "n":
            for x in n[1:]:
                for y in (x if isinstance(x, list) else [x]):
                    if isinstance(y, tuple):
                        go(y)
    go(node)
    return out


@lru_cache(4096)
def parse(tex, wide=False):
    """[(relation, tree)] for a chain such as a = b = c, or None if it can't be read."""
    try:
        return tuple(Tree(tex, wide).parts)
    except (Unreadable, IndexError, RecursionError, ValueError, TypeError):
        return None


def sides(tex, wide=False):
    p = parse(tex, wide)
    return [x for _, x in p] if p else []


def is_equation(tex):
    p = parse(tex)
    return bool(p) and any(r == "=" for r, _ in p)


def near(a, b, size=0.0):
    return a is not None and b is not None and abs(a - b) <= 1e-7 * max(abs(a), abs(b), size, 1e-9)


def same_value(a, b):
    """Two trees that always give the same number."""
    got = [(value(a, t), value(b, t)) for t in range(1, 5)]
    return all(near(x, y) for x, y in got)


@lru_cache(4096)
def pairs(tex, wide=False):
    """The single equations in a chain, as (left, right). A step that is only another way to write the same thing is left out."""
    p = parse(tex, wide) or ()
    s, out = [p[0][1]] if p else [], []
    for r, x in p[1:]:
        if r != "=":
            s = [x]; continue
        out += [(y, x) for y in s]
        s.append(x)
    return tuple(p for p in out if not same_value(*p))


def _solve(f, v0):
    """A root of f. Most equations are linear in the symbol chosen, so this usually takes three steps."""
    x0, x1 = v0, v0 * 1.31 + 0.07
    f0, f1 = f(x0), f(x1)
    for _ in range(40):
        if f0 is None or f1 is None or f1 == f0:
            return None
        x2 = x1 - f1 * (x1 - x0) / (f1 - f0)
        if not cmath.isfinite(x2) or abs(x2) > 1e9:
            return None
        if abs(x2 - x1) <= 1e-13 * max(1, abs(x2)):
            return x2
        x0, f0, x1, f1 = x1, f1, x2, f(x2)
        if f1 == 0:
            return x1
    return x1 if abs(f1 or 1) < 1e-11 else None


def _holds(target, trial, env, v):
    """Is l = r at this point, and not just because both sides never change?"""
    l, r = target
    if abs(env[v]) < 1e-9:                                                      # FV = PV(...) has the empty solution V = 0, which fits every equation
        return None
    a, b = value(l, trial, env), value(r, trial, env)
    if a is None or b is None:
        return None
    e2 = {**env, v: env[v] * 1.13 + 0.11}
    c, d = value(l, trial, e2), value(r, trial, e2)
    if c is None or d is None:
        return None
    moved = abs((a - b) - (c - d))
    if moved < 1e-6 * max(abs(a), abs(b), 1e-6):
        return None                                                             # this symbol doesn't matter here
    return abs(a - b) <= 1e-6 * moved


def follows(target, source, trials=3):
    """True if the equation target (l, r) holds wherever the equation source does."""
    st, ss = symbols_in(target[0]) | symbols_in(target[1]), symbols_in(source[0]) | symbols_in(source[1])
    if st != ss:                                                                 # a symbol in only one of them can't be ruled out by the other
        return False
    proven = 0
    for v in sorted(st, key=lambda n: (n.startswith("w:"), len(n), n))[:6]:             # every symbol has to agree, not just one
        good = 0
        for t in range(1, trials + 1):
            f = lambda x: (lambda a, b: None if a is None or b is None else a - b)(value(source[0], t, {v: x}), value(source[1], t, {v: x}))
            x = _solve(f, _rand(v, t))
            h = _holds(target, t, {v: x}, v) if x is not None else None
            if h is False:
                return False
            good += bool(h)
        proven += good >= 2
    return proven > 0


def same_equation(a, b):
    """Two equations (as LaTeX) that say the same thing."""
    for wide in (False, True):
        pa, pb = pairs(a, wide), pairs(b, wide)
        if pa and pb and all(any(follows(x, y) for y in pb) for x in pa[:3]):
            return True
    return False


def derives(target, one, two):
    """True if target follows from two equations taken together, by eliminating a symbol they share."""
    sy = lambda e: symbols_in(e[0]) | symbols_in(e[1])
    st, s1, s2 = sy(target), sy(one), sy(two)
    gone = (s1 & s2) - st
    if not gone or not (s1 | s2) - gone == st or len(gone) > 1:
        return False
    w = gone.pop()
    vs, proven = sorted(st & s2, key=lambda n: (len(n), n)), 0
    for v in vs[:3]:
        good = 0
        for t in (1, 2, 3):
            def w_at(x):
                f = lambda y: (lambda a, b: None if a is None or b is None else a - b)(value(one[0], t, {v: x, w: y}), value(one[1], t, {v: x, w: y}))
                return _solve(f, _rand(w, t))

            def g(x):
                y = w_at(x)
                a, b = (None, None) if y is None else (value(two[0], t, {v: x, w: y}), value(two[1], t, {v: x, w: y}))
                return None if a is None or b is None else a - b
            x = _solve(g, _rand(v, t))
            h = _holds(target, t, {v: x}, v) if x is not None else None
            if h is False:
                return False
            good += bool(h)
        proven += good >= 2
    return proven > 0


def arbitrary(tex):
    """Integration constants in an equation: c_1, C_2 and the word "constant". A lone C may be consumption or a concentration."""
    return {s for a in sides(tex) for s in symbols_in(a) if CONSTANT.match(s) or s in ("w:constant", "w:const")}


def same_family(a, b):
    """The same general solution with its constants named differently: -kT = c1 ln r + c2 and T = c1 ln r + c2."""
    pa, pb = pairs(a), pairs(b)
    if len(pa) != 1 or len(pb) != 1:
        return False
    (la, ra), (lb, rb) = pa[0], pb[0]
    ca, cb = arbitrary(a), arbitrary(b)
    if any(x[0] == "s" and x[1] in ca | cb for x in (la, ra, lb, rb)):                    # an equation for the constant itself
        return False
    if not ca or len(ca) != len(cb):
        return False
    sa, sb = symbols_in(la) | symbols_in(ra), symbols_in(lb) | symbols_in(rb)
    move = (sa & sb) - ca - cb                                                        # what varies; anything else is a fixed number
    usual = {s for s in move if ("\\" + s if len(s) > 1 else s) in ARGS | DEPENDENT}
    move = usual if len(usual) >= 2 else move
    if len(move) < 2:
        return False

    def fits(l1, r1, l2, r2, c2, y):
        """Can the constants of the second be chosen so it gives the points of the first?"""
        cs = sorted(c2)
        rows = []
        for t in range(1, len(cs) + 4):
            fixed = {s: _rand(s, 1) for s in (sa | sb) - move}
            e = {**fixed, **{s: _rand(s, t) for s in move}}
            x = _solve(lambda q: (lambda a, b: None if a is None or b is None else a - b)(value(l1, 1, {**e, y: q}), value(r1, 1, {**e, y: q})), _rand(y, t))
            if x is None:
                return False
            e[y] = x
            res = lambda cv: value(l2, 1, {**e, **cv}) - value(r2, 1, {**e, **cv})
            try:
                zero = res({c: 0 for c in cs})
                rows.append(([res({k: float(k == c) for k in cs}) - zero for c in cs], -zero))
            except TypeError:
                return False
        n = len(cs)
        m = [r[0][:] + [r[1]] for r in rows]
        for i in range(n):                                                             # the first n points give the constants
            p = max(range(i, n), key=lambda k: abs(m[k][i]))
            if abs(m[p][i]) < 1e-9:
                return False
            m[i], m[p] = m[p], m[i]
            for k in range(n):
                if k != i:
                    q = m[k][i] / m[i][i]
                    m[k] = [u - q * w for u, w in zip(m[k], m[i])]
        c = [m[i][n] / m[i][i] for i in range(n)]
        return all(near(sum(u * w for u, w in zip(r[0], c)), r[1], max(1.0, *(abs(u) for u in r[0]))) for r in rows[n:])          # and the others must agree
    for y in sorted(move):
        if len([s for s in move if s != y]) and fits(la, ra, lb, rb, cb, y):
            return fits(lb, rb, la, ra, ca, y)
    return False


def unplaced(node):
    """A tree without the marks that say where it is evaluated: a term "at x" and the same term "at x + Δx" become equal."""
    if node[0] == "s":
        return ("n", 1) if node[1].startswith("at:") else node
    if node[0] == "n":
        return node
    return tuple([unplaced(y) for y in x] if isinstance(x, list) else unplaced(x) if isinstance(x, tuple) else x for x in node)


def placed(node):
    return any(s.startswith("at:") for s in symbols_in(node))


def written_in(k, whole):
    """Is this written form a whole link of that chain? "b=c" is in "a=b=c", and "T=c" is not in "-kT=c"."""
    return any((i == 0 or whole[i - 1] == "=") and (i + len(k) == len(whole) or whole[i + len(k)] == "=") for i in (m.start() for m in re.finditer(re.escape(k), whole)))


def maths_key(tex):
    """One spelling for each equation, for comparing how two are written."""
    from .equations import key as written
    return written(maths.tidy(str(tex or "")))
