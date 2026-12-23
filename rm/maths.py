"""Finds the maths in a piece of text and puts it between dollar signs, so the app can show it as an equation.

AIs write the same equation as raw LaTeX without dollar signs, as plain text (k * A / L) or with Unicode (c₁, ∂²Y/∂X²).
mark() turns all of these into LaTeX. Words, units, numbers and chemical formulas stay as they are: a run of text only
becomes maths if it reads as a complete expression AND something in it can only be maths."""
import re

SUB = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₕₖₗₘₙₚₛₜᵢᵣᵤᵥⱼ", "0123456789+-=()aeoxhklmnpstiruvj"))
SUP = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ", "0123456789+-=()ni"))
GREEK = {"α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "varepsilon", "ϵ": "epsilon", "ζ": "zeta", "η": "eta", "θ": "theta", "ϑ": "vartheta", "κ": "kappa", "λ": "lambda",
         "μ": "mu", "µ": "mu", "ν": "nu", "ξ": "xi", "π": "pi", "ρ": "rho", "σ": "sigma", "τ": "tau", "φ": "phi", "ϕ": "phi", "χ": "chi", "ψ": "psi", "ω": "omega",
         "Γ": "Gamma", "Δ": "Delta", "∆": "Delta", "△": "Delta", "Θ": "Theta", "Λ": "Lambda", "Ξ": "Xi", "Π": "Pi", "Σ": "Sigma", "Φ": "Phi", "Ψ": "Psi", "Ω": "Omega"}
SIGNS = {"−": "-", "–": "-", "·": r"\cdot ", "⋅": r"\cdot ", "∙": r"\cdot ", "×": r"\times ", "÷": r"\div ", "∂": r"\partial ", "∇": r"\nabla ", "∞": r"\infty ", "∫": r"\int ", "∑": r"\sum ",
         "∏": r"\prod ", "√": r"\sqrt ", "≤": r"\le ", "≥": r"\ge ", "≈": r"\approx ", "≠": r"\neq ", "→": r"\rightarrow ", "⇒": r"\Rightarrow ", "±": r"\pm ", "…": r"\ldots ", "°": r"^\circ ",
         "∝": r"\propto ", "≡": r"\equiv ", "≅": r"\cong ", "′": "'"}
FUNCS = {"ln", "log", "exp", "sin", "cos", "tan", "sinh", "cosh", "tanh", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "lim", "max", "min", "det"}
OWN_FUNCS = {"erf", "erfc"}                                   # LaTeX has no command for these
NAMES = set("Bi Fo Nu Re Pr Gr Ra Sc Sh St Pe We Fr Ma Le Da Eu Gz Kn Ca pH pOH pKa pKb emf".split())                                    # numbers and quantities with a name of several letters
RELS = {"=", "<", ">", r"\le", r"\ge", r"\leq", r"\geq", r"\approx", r"\neq", r"\ne", r"\rightarrow", r"\to", r"\Rightarrow", r"\propto", r"\equiv", r"\cong", r"\sim", r"\implies"}
TIMES = {"*", r"\cdot", r"\times", r"\div"}
WORDS = set("""a i an am as at be by do go he if in is it me my no of on or so to up us we the and for not per all any are but can did end few get had has her him his how its let may new now off old
one our out own per put run say see she six set ten too top two use via was way who why yes you from into with when then than that this they them each both half have here only over same such very will
also unit rate heat mass area time gas oil air eg ie vs etc ok""".split())
ELEMENTS = set("""H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Nd Sm Eu Gd W Re Os Ir
Pt Au Hg Tl Pb Bi Po Rn Fr Ra Th Pa U Pu Am""".split())
MOLECULES = {"H2", "N2", "O2", "F2", "I2", "O3", "Cl2", "Br2", "P4", "S8"}
FORMULA = re.compile(r"(?:[A-Z][a-z]?_?\{?[\d₀-₉]*\}?|\((?:[A-Z][a-z]?_?\{?[\d₀-₉]*\}?)+\)_?\{?[\d₀-₉]*\}?)+(?![a-z])(?:\^?\{?\d?[+-](?![\w(\s]))?")
_U = (r"(?:[mckMGµμn]?(?:m|g|s|W|J|N|Pa|mol|V|A|L|l|Hz|eV|cal|bar|C|F|K|M|T|H|rad|Ω|S)|°\s?[CFKR]|K|ft|in|yd|mi|lb[mf]?|oz|gal|hr?|min|sec|days?|yr|years?|psi|atm|mmHg|torr|[Bb]tu|BTU|ppm|ppb|ohms?|rpm|deg|dyn|erg|"
      r"%|kWh|hp|cP|St|slug|poise|MGD|cfs|gpm|cu|sq|MPN)")
UNIT = re.compile(_U + r"(?![A-Za-z])")
_P = r"(?:\^\{?[-−]?\d\}?|(?<=m)[23](?!\d)|(?<=ft)[23]|(?<=in)[23]|[⁻¹²³⁴]+)?"
UNITS = re.compile(rf"{_U}{_P}(?:\s?[·⋅/*.\-]\s?\(?{_U}{_P}\)?| {_U}(?:\^?[-−]?\d|[⁻¹²³]+|(?=/)))*(?![A-Za-z_₀-₉(])")
TIGHT = "\u2009"                                             # written without a space, so it belongs together: 2πL / x
TOKEN = re.compile(r"\$\$(?:[^$])+\$\$|\$[^$\n]+\$|\\[A-Za-z]+|\\.|->|=>|\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+|[A-Za-z]+|\s+|.", re.S)
NOT_MATHS = re.compile(r"(?:N/A|n/a|A/C|I/O|w/o|c/o|a/c|B/L|[A-Z]-\d+|[A-Z]\d+)")
ARROWS = {r"\rightarrow": "→", r"\to": "→", r"\Rightarrow": "⇒", r"\implies": "⇒", r"\downarrow": "↓"}
CARET = str.maketrans({"0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "-": "⁻", "−": "⁻"})


def balanced(s):
    """True if every { has its }."""
    n = 0
    for i, c in enumerate(s):
        if c in "{}" and (i == 0 or s[i - 1] != "\\"):
            n += 1 if c == "{" else -1
            if n < 0:
                return False
    return n == 0


def tidy(tex):
    """LaTeX with every Unicode sign written as a command, and with the slips AIs make inside \\text{} put right."""
    s = re.sub("[½¼¾⅓⅔]", lambda m: "\\frac{" + {"½": "1}{2", "¼": "1}{4", "¾": "3}{4", "⅓": "1}{3", "⅔": "2}{3"}[m.group()] + "}", tex.strip())
    s = re.sub(r"\\text\s*\{\s*(ln|log|exp|sin|cos|tan|lim)\s*\}", r"\\\1 ", s)
    s = re.sub(r"\\text\s*\{\s*(dot|bar|hat)\s+([A-Za-z])\s*\}", r"\\\1{\2}", s)
    s = re.sub(r"(?<=\d)\s*\^\s*\{?\\text\s*\{\s*°?\s*([CF])\s*\}\}?", r"^\\circ\\text{\1}", s)                    # 30^\text{C}: the degree sign was lost
    # \text{α} or \text{Δx}: a symbol, not a word
    s = re.sub(r"\\text\s*\{\s*([^{}A-Za-z\s]*[" + "".join(GREEK) + r"∂∞∇][^{}\s]{0,3})\s*\}", lambda m: "{" + m.group(1) + "}" if len(m.group(1)) > 1 else m.group(1), s)
    out, i = [], 0
    while i < len(s):
        c = s[i]
        for table, mark_ in ((SUB, "_"), (SUP, "^")):
            if c in table:
                j = i
                while j < len(s) and s[j] in table:
                    j += 1
                x = "".join(table[k] for k in s[i:j])
                out.append(mark_ + ("{" + x + "}" if len(x) > 1 else x))
                i = j
                break
        else:
            out.append("\\" + GREEK[c] + " " if c in GREEK else SIGNS.get(c, c))
            i += 1
    s = "".join(out)
    s = re.sub(r"\s*\*\s*", r" \\cdot ", s)
    s = re.sub(r"(?<!\\)%", r"\\%", s)
    s = re.sub(r"\^\{\\circ \}|\^\s*\^\\circ", r"^\\circ", s)
    return re.sub(r"[ \t]{2,}", " ", s).strip()


def _closes_last(x):
    """Does the bracket at the start of x close at its very end?"""
    n = 0
    for i, c in enumerate(x):
        n += (c == "(") - (c == ")")
        if n == 0:
            return i == len(x) - 1
    return False


def pieces(tex):
    """The separate equations written on one line: "T = T_0, \\quad t = 0" is two."""
    out, cur, depth, i = [], "", 0, 0
    s = tex if "\\begin{cases}" in tex or "matrix}" in tex else re.sub(r"\\(begin|end)\{[a-z]+\*?\}(\{[^{}]*\})?|\\(nonumber|notag)|\\tag\*?\{[^{}]*\}|\\label\{[^{}]*\}", " ", tex)
    s = s.replace("&", " ") if "cases" not in s and "matrix" not in s else s
    cut = re.compile(r"\\\\(?:\[[^\]]*\])?|\\q?quad(?![A-Za-z])|\\(?:Rightarrow|implies|Longrightarrow|therefore|iff|Leftrightarrow|downarrow|Downarrow)(?![A-Za-z])|\\text\s*\{\s*,?\s*(?:and|or|so|where|with|then|at|when|for|if)\s*:?\s*\}|;")
    while i < len(s):
        c = s[i]
        if depth == 0:
            m = cut.match(s, i)
            if m:
                out.append(cur); cur = ""; i = m.end(); continue
            m = re.compile(r"\\(?:rightarrow|to|longrightarrow)(?![A-Za-z])").match(s, i)
            if m and "=" in cur and "=" in s[m.end():]:
                out.append(cur); cur = ""; i = m.end(); continue
            if c == "," and (re.search(r"=|\\approx|<|>", cur) and re.search(r"^[^,]*(=|\\approx|<|>|\\le|\\ge)", s[i + 1:]) or not s[i + 1:].strip()):
                out.append(cur); cur = ""; i += 1; continue
        if c == "\\" and i + 1 < len(s):
            m = re.compile(r"\\[A-Za-z]+|\\.").match(s, i)
            if m.group() in ("\\{", "\\}"):
                depth += 1 if m.group() == "\\{" else -1
            cur += m.group(); i = m.end(); continue
        depth += (c in "({[") - (c in ")}]")
        cur += c; i += 1
    out = [x for p in out + [cur] if (x := p.strip(" ,.;:"))]
    return [x[1:-1].strip() if x[0] == "(" and x[-1] == ")" and re.search(r"=", x) and _closes_last(x) else x for x in out]


# ---------- symbols a page uses ----------
SYMBOL = re.compile(r"(\\(?:dot|bar|overline|hat|tilde|vec)\s*\{\s*)?(\\[A-Za-z]+|[A-Za-z])(\s*\})?\s*_\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\\?[A-Za-z]+|\d)")


def vocabulary(text):
    """The symbols a text writes in LaTeX: {"T1": "T_1", "RT": "R_T"} and the single letters it uses as maths.
    With it, "T1" in a card is known to be the T₁ of the notes."""
    maths = [m.group(1) or m.group(2) for m in re.finditer(r"\$\$([^$]+)\$\$|\$([^$\n]+)\$", text or "")]
    long, letters, bare = {}, set(), set()
    for t in maths:
        t = tidy(t)
        for m in SYMBOL.finditer(t):
            base = m.group(2)
            if base[1:] in GREEK.values() or len(base) == 1:
                sub = re.sub(r"\\(?:text|mathrm|mathit)|[{}\s]", "", m.group(4))
                if re.fullmatch(r"[A-Za-z0-9]{1,3}", sub):
                    long.setdefault(base.lstrip("\\") + sub, base + ("_{" + sub + "}" if len(sub) > 1 else "_" + sub))
        letters |= set(re.findall(r"(?<![A-Za-z\\])[A-Za-z](?![A-Za-z])", re.sub(r"\\text\s*\{[^{}]*\}", " ", t)))
        bare |= set(re.findall(r"(?<![A-Za-z\\])([A-Za-z])(?![A-Za-z]|\s*_)", re.sub(r"\\text\s*\{[^{}]*\}", " ", re.sub(r"_\s*(\{[^{}]*\}|\\?\w)", "_ ", t))))
        for w in re.findall(r"(?<![A-Za-z\\])[A-Za-z]{2,4}(?![A-Za-z])", re.sub(r"\\(?:text|mathrm)\s*\{[^{}]*\}", " ", t)):
            letters |= set(w)
    plain = set(re.findall(r"[A-Za-z]{2,}", re.sub(r"\$\$[^$]*\$\$|\$[^$\n]*\$", " ", text or "")))
    apart = lambda k: len(k) == 2 and k.isalpha() and set(k) & bare                       # kA may be k times A
    return {k: v for k, v in long.items() if k not in plain and k.lower() not in WORDS and not apart(k)}, letters


# ---------- reading maths out of ordinary text ----------
class No(Exception):
    pass


class Reader:
    """Reads one expression from a list of tokens, starting anywhere. Raises No when it isn't maths."""
    def __init__(self, text, vocab):
        self.ts = [m.group() for m in TOKEN.finditer(text)]
        self.at = [0]
        for t in self.ts:
            self.at.append(self.at[-1] + len(t))
        self.text, (self.long, self.letters) = text, vocab
        self.inside = 0                                                        # how many "=" signs came before: right of one, "ma" is a product

    def tok(self, i):
        return self.ts[i] if i < len(self.ts) else ""

    def skip(self, i):
        return i + 1 if self.tok(i).isspace() and "\n" not in self.tok(i) else i

    def index(self, pos):
        """The token that starts at a place in the text, or None if the place is inside a token."""
        import bisect
        k = bisect.bisect_left(self.at, pos)
        return k if k < len(self.at) and self.at[k] == pos else None

    def chain(self, i):
        """expression (relation expression)*  ->  (latex, where it stops, what makes it maths)"""
        tex, i, ev = self.sum(i)
        while True:
            j = self.skip(i)
            t = self.tok(j)
            r = {"->": r"\rightarrow", "=>": r"\Rightarrow"}.get(t) or SIGNS.get(t, t).strip()
            if r not in RELS:
                break
            self.inside += 1
            try:
                more, k, e = self.sum(self.skip(j + 1))
            except No:
                break
            finally:
                self.inside -= 1
            tex, i, ev = f"{tex} {r} {more}", k, ev | e | {"rel"}
        return tex, i, ev

    def sum(self, i):
        t, sign = SIGNS.get(self.tok(i), self.tok(i)), ""
        if t in "+-" and t:
            sign, i = t, self.skip(i + 1)
        elif t.strip() in (r"\pm",):
            sign, i = t, self.skip(i + 1)
        tex, i, ev = self.product(i)
        tex = sign + tex
        while True:
            j = self.skip(i)
            t = SIGNS.get(self.tok(j), self.tok(j)).strip()
            if t not in ("+", "-", r"\pm"):
                break
            spaced = j > i, self.skip(j + 1) > j + 1
            if t == "-" and spaced == (False, False) and re.search(r"[A-Z]{2,}$|\d$", self.tok(j - 1)) and re.match(r"\d", self.tok(j + 1)) and "rel" not in ev and ("letters" in ev or re.match(r"-0\d|-\d+-", "".join(self.ts[j:j + 3]))):
                break                                                        # a code such as GR-13-76
            if t == "-" and spaced in ((False, False), (False, True)) and "sum" not in ev and not (ev & {"cmd", "sub", "sup"} or self.tok(j + 1)[:1].isdecimal() or len(self.tok(j - 1)) == 1):
                break                                                        # a hyphen, as in "steady-state"
            n = self.skip(j + 1)
            dots = re.match(r"\.{3,}|…|\\[lc]?dots", "".join(self.ts[n:n + 3]))
            if dots:
                k = self.index(self.at[n] + len(dots.group()))
                if k is None:
                    break
                tex, i, ev = tex + f" {t} \\cdots", k, ev | {"op"}
                continue
            try:
                more, k, e = self.product(n)
            except No:
                break
            tex, i, ev = f"{tex} {t} {more}", k, ev | e | {"op", "sum"}
        return tex, i, ev

    def product(self, i):
        tex, i, ev = self.group(i)
        while "end" not in ev:
            j = self.skip(i)
            if j > i and re.fullmatch(r"\\[A-Za-z]+", self.tok(i - 1)):
                i = j                                                            # LaTeX needs this space: \pi rL
            t = SIGNS.get(self.tok(j), self.tok(j)).strip()
            try:
                if t == "/":
                    more, k, e = self.group(self.skip(j + 1))
                    while "end" not in e and re.match(r"[A-Za-z\\]", self.tok(k)) or self.tok(k) in GREEK and self.tok(k):     # k/ρc_p has ρc_p below the line
                        if not self.beside(k, False, e):
                            break
                        m2, k, e2 = self.group(k)
                        more, e = more + TIGHT + m2, e | e2
                    if "unit" in e:
                        break
                    head, last = self.last(tex)
                    tex, i, ev = head + r"\frac{" + unwrap(last) + "}{" + unwrap(more) + "}", k, ev | e | {"op", "slash"}
                    if j > i:
                        ev |= {"spaced"}
                elif t in TIMES or t == "x" and re.fullmatch(r"[\d.]+", tex) and re.match(r"10", self.tok(self.skip(j + 1))) and self.tok(self.skip(j + 1)) == "10":
                    if t == "x":
                        k = self.skip(j + 1) + 1
                        m = re.match(r"\s?\^?\{?\s?([-−–]?\s?\d{1,2})(?![\d.])\}?", self.text[self.at[k]:])
                        e2 = self.index(self.at[k] + m.end()) if m else None
                        if e2 is None:
                            break
                        tex, i, ev = tex + r" \times 10^{" + re.sub(r"[−–]", "-", m.group(1)).replace(" ", "") + "}", e2, ev | {"power"}
                        n = self.skip(i)
                        slope = re.search(r"\d\s*[+−-]\s*[\d.]+\s?[x×]\s?10\S*\s*$", self.text[:self.at[n]])          # a + b·10⁻⁴ T: a slope times a variable
                        if UNITS.match(self.text, self.at[n]) and not self.is_factor(n, n > i) and not (slope and len(self.tok(n)) == 1 and self.tok(n + 1)[:1] not in ("/", "·")):
                            ev |= {"end"}
                        continue
                    more, k, e = self.group(self.skip(j + 1))
                    if "unit" in e:
                        break
                    tex, i, ev = tex + " " + (r"\cdot" if t == "*" else t) + " " + more, k, ev | e | {"op", "star"}
                elif t and self.beside(j, spaced=j > i, ev=ev):
                    more, k, e = self.group(j)
                    if "unit" in e or re.fullmatch(r"[\d.]+", more):
                        break
                    tex, i, ev = tex + (" " if j > i else TIGHT) + more, k, ev | e | {"beside"}
                else:
                    break
            except No:
                break
        return tex, i, ev

    @staticmethod
    def last(tex):
        """Splits off the last thing in a product, which is what a "/" after it divides."""
        k, depth, cut = 0, 0, 0
        for m in re.finditer(r"\\[A-Za-z]+|\\.|.", tex, re.S):
            x = m.group()
            depth += (x in "({[") - (x in ")}]") if len(x) == 1 else 0
            if depth == 0 and (x == " " or x.strip() in (r"\cdot", r"\times", r"\div")):
                cut = m.end()
        return tex[:cut], tex[cut:]

    def beside(self, j, spaced, ev):
        """May the next token be multiplied with what came before, without a sign between them?"""
        t = self.tok(j)
        if t.startswith("$"):
            return False
        if t[0] == "\\":
            return t not in (r"\text", r"\ce", r"\quad", r"\qquad", r"\,", r"\\", r"\n") and t not in RELS and not (t == r"\right" or t == r"\end") or t == r"\text" and not spaced
        if t in ("(", "["):
            return not spaced or bool(ev & {"cmd", "op", "sub", "num", "func", "greek"}) and (bool(ev & {"cmd", "op", "greek", "func"}) or self.tok(j + 1) not in ("", " "))
        if t in GREEK or t in ("∂", "∇", "√", "∫", "∑"):
            return True
        if t.isalpha():
            if t in FUNCS | OWN_FUNCS:
                return t not in ("min", "max")
            if not spaced:
                return True
            if len(t) == 1:
                return (t not in "aAI" or not re.match(r"\s*[A-Za-z]{2,}|\s*[A-Za-z] ", self.text[self.at[j + 1]:]) and self.text[self.at[j + 1]:].strip(" .,") != "") and (bool(ev & {"op", "cmd", "sub", "greek", "func", "sup", "power"}) or self.tok(j + 1) in ("^", "_") or
                        re.match(r"\s?=", self.text[self.at[j + 1]:]) or self.inside > 0 and not re.match(r"\s*[A-Za-z]{2,}", self.text[self.at[j + 1]:]))
            return (t in self.long or t[0] == "d" and len(t) == 2 and t not in WORDS) and bool(ev & {"op", "cmd", "sub", "greek", "func", "sup"})
        return False

    def group(self, i):
        """One thing with its subscripts and powers."""
        t, ev = self.tok(i), set()
        if not t or t.isspace():
            raise No
        if t[0] == "$" and len(t) > 2:
            return tidy(t.strip("$")), i + 1, {"cmd", "given"}
        if t[0].isdecimal() or t[0] == "." and len(t) > 1:
            tex, i, ev = t, i + 1, {"num"}
            if self.tok(i) == "°" and not re.match(r"°\s?[CFKR]\b", self.text[self.at[i]:]):
                return tex + r"^\circ", i + 1, ev
            if self.tok(i) in ("°",) or UNITS.match(self.text, self.at[i]) and not self.is_factor(i):
                return tex, i, ev | {"end"}
            m = re.match(r"\s", self.tok(i))
            if m and UNITS.match(self.text, self.at[i + 1]) and not self.is_factor(i + 1, True):
                return tex, i, ev | {"end"}
        elif t == "\\n" or t in (r"\right", r"\end", r"\quad", r"\qquad", r"\\") or t in RELS or t in TIMES:
            raise No
        elif t[0] == "\\":
            tex, i, ev = self.command(i)
        elif t in "([{" or t == "|":
            tex, i, ev = self.bracket(i)
        elif t in GREEK:
            tex, i, ev = "\\" + GREEK[t], i + 1, {"greek"}
            if t in "Δ∆δ" and re.fullmatch(r"[A-Za-z]+", self.tok(i)) and self.tok(i).lower() not in WORDS:
                w = self.tok(i)
                if len(w) > 3:
                    raise No
                tex, i = tex + TIGHT + TIGHT.join(w), i + 1
            elif re.fullmatch(r"[A-Za-z]{4,}", self.tok(i)) or self.tok(i) in GREEK and t not in "πΔ∆" and self.tok(i) not in "πΔ∆":
                raise No                                                    # a word that only starts with a Greek letter, or Greek text
            elif re.fullmatch(r"-", self.tok(i)) and re.fullmatch(r"[A-Za-z]{3,}", self.tok(i + 1)):
                raise No                                                    # β-lactam
        elif t in ("∂", "∇"):
            tex, i, ev = SIGNS[t].strip(), i + 1, {"cmd"}
            i2 = i
            while self.tok(i2) and self.tok(i2)[0] in SUP:
                i2 += 1
            if i2 > i:
                tex, i = tex + "^{" + "".join(SUP[x] for x in self.ts[i:i2]) + "}", i2
            elif self.tok(i) == "^" and self.tok(i + 1).isdecimal():
                tex, i = tex + "^" + self.tok(i + 1), i + 2
            if re.fullmatch(r"[A-Za-z]", self.tok(i)) or self.tok(i) in GREEK:
                more, i, e = self.group(i)
                return tex + TIGHT + more, i, ev | e
            if t == "∂":
                if self.tok(i) == "/":
                    return tex, i, ev
                raise No
        elif t == "√":
            more, i, e = self.group(i + 1)
            return r"\sqrt{" + unwrap(more) + "}", i, e | {"cmd"}
        elif t in "½¼¾⅓⅔" and self.tok(i + 1)[:1].isalpha():
            tex, i, ev = tidy(t), i + 1, {"num"}
        elif t in ("∫", "∑", "∏"):
            tex, i, ev = SIGNS[t].strip(), i + 1, {"cmd"}
        elif t == "∞":
            tex, i, ev = r"\infty", i + 1, {"cmd"}
        elif t.isascii() and t.isalpha():
            tex, i, ev = self.letters_(i)
        else:
            raise No
        tex, i, ev = self.marks(tex, i, ev)
        if "func" in ev or t in ("\\" + f for f in FUNCS):
            j = self.skip(i)
            if self.tok(j) in ("(", "[") or j > i and self.beside(j, True, ev | {"func"}) or j == i and self.beside(j, False, ev | {"func"}):
                try:
                    more, k, e = self.group(j)
                    tex, i, ev = tex + TIGHT + more, k, ev | e | {"func"}
                except No:
                    pass
        return tex, i, ev

    def is_factor(self, i, spaced=False):
        """After a number, "2x" or "4k" is a product, while "5 m" and "1.8m" are measurements."""
        t = self.tok(i)
        if t in GREEK and t and not spaced and self.inside and self.tok(i - 2 if not self.tok(i - 2).isspace() else i - 3) == "/":
            return True                                                          # R^2 / 2μL: μ times L, not microlitres
        if not re.fullmatch(r"[A-Za-z]+", t):
            return False
        nxt = self.tok(i + 1)
        if nxt in ("_", "^") and not re.match(_U + r"\^", self.text[self.at[i]:]) or nxt and nxt[0] in SUB:
            return True
        if spaced:
            return len(t) == 1 and t in self.letters and bool(re.match(r"\s?[+=*−]|\s-\s|\s?,\s?where " + t, self.text[self.at[i + 1]:]))
        return len(t) == 1 and (t in self.letters or t in "xyzkBDPQRrn") or t in self.long

    def letters_(self, i):
        w, ev = self.tok(i), {"var"}
        here = self.text[self.at[i]:]
        before = self.text[self.at[i] - 1] if self.at[i] else " "
        if before in "-/" and len(w) > 1 and self.at[i] > 1 and self.text[self.at[i] - 2].isalpha() and w not in self.long and not (w[0] == "d" and len(w) == 2):
            raise No
        nxt = self.tok(i + 1)
        after = nxt[:1]
        f = FORMULA.match(here)
        if f and chemical(f.group(), self.long, self.text):
            raise No
        if w in FUNCS | OWN_FUNCS:
            j = self.skip(i + 1)
            t = self.tok(j)
            if not (t and (t in "([{" or t[0] == "\\" or t in GREEK or after in SUP or after in SUB or after in ("^", "_") or re.fullmatch(r"[A-Za-z]", t) and t not in "aAI" or t in self.long or t[0].isdecimal() and w in ("ln", "log", "sin", "cos", "tan"))):
                raise No
            return ("\\" + w if w in FUNCS else r"\operatorname{" + w + "}"), i + 1, {"func"}
        if w in self.long and after not in ("_",) and not (after in SUB):
            return self.long[w], i + 1, {"sub", "vocab"}
        if len(w) == 1:
            if nxt.isdecimal() and len(nxt) <= 2 and (not self.tok(i + 2)[:1].isalpha() or self.inside or re.match(r"(?:[A-Za-z]\d){2,}\s*=", here)) or w in self.letters and nxt.isdecimal() and len(nxt) == 1:
                name = w + nxt
                ev = {"sub", "vocab"} if name in self.long else {"var", "index"}
                return w + ("_" + nxt if len(nxt) == 1 else "_{" + nxt + "}"), i + 2, ev
            return w, i + 1, ev | ({"small"} if w in "aAI" else set())
        if w in NAMES:
            return r"\mathrm{" + w + "}", i + 1, {"name"}
        if w == "BiFo":
            return r"\mathrm{Bi}\,\mathrm{Fo}", i + 1, {"name"}
        if w.lower() in WORDS or len(w) > 4:
            raise No
        if w[0] == "d" and len(w) == 2:
            num = nxt.isdecimal() and len(nxt) == 1
            return "d" + w[1] + ("_" + nxt if num else ""), i + 1 + num, {"diff"}
        if len(w) >= 3 and w.isupper():
            return r"\text{" + w + "}", i + 1, {"word"}
        if w.islower() and not set(w) <= self.letters | set("d") and not (self.inside and len(w) == 2 and not UNIT.fullmatch(w)):
            raise No
        if len(w) > 2 and not (set(w) <= self.letters) and w not in ("nRT", "mgh", "rho"):
            raise No
        last_index = nxt.isdecimal() and len(nxt) == 1
        return TIGHT.join(w) + ("_" + nxt if last_index else ""), i + 1 + last_index, {"letters"}

    def braces(self, i):
        """The text of a { } group starting at token i, and where it ends."""
        if self.tok(i) != "{":
            raise No
        n, k = 0, i
        while k < len(self.ts):
            n += (self.ts[k] == "{") - (self.ts[k] == "}")
            k += 1
            if n == 0:
                return "".join(self.ts[i:k]), k
        raise No

    def command(self, i):
        t = self.tok(i)
        n = {r"\frac": 2, r"\dfrac": 2, r"\tfrac": 2, r"\binom": 2, r"\sqrt": 1, r"\text": 1, r"\mathrm": 1, r"\mathbf": 1, r"\textbf": 1, r"\mathit": 1, r"\operatorname": 1, r"\bar": 1, r"\dot": 1, r"\ddot": 1,
             r"\hat": 1, r"\vec": 1, r"\tilde": 1, r"\overline": 1, r"\underline": 1, r"\cancel": 1, r"\boxed": 1, r"\ce": 1}.get(t)
        if t == r"\begin":
            m = re.match(r"\\begin\{([a-z]+\*?)\}.*?\\end\{\1\}", self.text[self.at[i]:], re.S)
            k = self.index(self.at[i] + m.end()) if m else None
            if k is None:
                raise No
            return " ".join(m.group().split()), k, {"cmd"}
        if t == r"\left":
            n, k = 0, i
            while k < len(self.ts):
                n += (self.ts[k] == r"\left") - (self.ts[k] == r"\right")
                k += 1
                if n == 0:
                    k += self.tok(k).isspace()
                    return tidy("".join(self.ts[i:k + 1])), k + 1, {"cmd"}
            raise No
        if t in (r"\{", r"\big", r"\Big", r"\bigg", r"\Bigg", r"\bigl", r"\Bigl", r"\biggl", r"\Biggl"):
            opener = "".join(self.ts[i:i + 2]) if t != r"\{" else t
            if opener[-1] == "|":
                return opener, i + 2, {"cmd"}
            depth, k = 0, i
            while k < len(self.ts):
                depth += (self.ts[k] in ("(", "[", r"\{")) - (self.ts[k] in (")", "]", r"\}"))
                k += 1
                if depth == 0 and self.ts[k - 1] in (")", "]", r"\}"):
                    return tidy("".join(self.ts[i:k])), k, {"cmd"}
            raise No
        if n:
            k, out = i + 1, t
            if t == r"\sqrt" and self.tok(k) == "[":
                while self.tok(k) not in ("]", ""):
                    out += self.tok(k); k += 1
                out += "]"; k += 1
            for _ in range(n):
                k = self.skip(k)
                if self.tok(k) == "{":
                    g, k = self.braces(k)
                elif self.tok(k)[:1].isalnum():
                    g, k = "{" + self.tok(k) + "}", k + 1
                else:
                    raise No
                out += g
            return tidy(out), k, {"word"} if t in (r"\text", r"\mathrm", r"\textbf") else {"cmd"}
        if t[1:].isalpha():
            k = i + 1
            if t in (r"\Delta", r"\partial", r"\nabla", r"\mathrm") and self.tok(self.skip(k)).isalpha() and len(self.tok(self.skip(k))) <= 3:
                k = self.skip(k)
                return t + TIGHT + TIGHT.join(self.tok(k)), k + 1, {"cmd"}
            return t, k, {"cmd"}
        raise No

    def bracket(self, i):
        o = self.tok(i)
        close = {"(": ")", "[": "]", "{": "}", "|": "|"}[o]
        if o == "{":
            g, k = self.braces(i)
            return tidy(g), k, {"brace"}
        if o == "|" or re.match(r"\s*\$[^$]*\$\s*\)", self.text[self.at[i + 1]:]):
            raise No
        u = UNITS.match(self.text, self.at[i + 1])
        if u and len(u.group()) > 1 and self.text[u.end():u.end() + 1] == close:         # (W/m³)
            raise No
        tex, k, ev = self.chain(self.skip(i + 1))
        k = self.skip(k)
        while self.tok(k) == ",":
            more, k, e = self.chain(self.skip(k + 1))
            tex, k, ev = tex + ", " + more, self.skip(k), ev | e
        if self.tok(k) != close:
            raise No
        tall = "\\frac" in tex or "\\sum" in tex
        return (r"\left" if tall else "") + o + tex + (r"\right" if tall else "") + close, k + 1, (ev - {"end"}) | {"paren"}

    def marks(self, tex, i, ev):
        """Subscripts, powers, primes and the bar that says where something is evaluated."""
        while True:
            t = self.tok(i)
            j = self.skip(i)
            if t and t[0] in SUB:
                k = i
                while self.tok(k) and self.tok(k)[0] in SUB:
                    k += 1
                x = "".join(SUB[y] for y in self.ts[i:k])
                tex, i, ev = tex + ("_{" + x + "}" if len(x) > 1 else "_" + x), k, ev | {"sub"}
            elif t and t[0] in SUP:
                k = i
                while self.tok(k) and self.tok(k)[0] in SUP:
                    k += 1
                x = "".join(SUP[y] for y in self.ts[i:k])
                tex, i, ev = tex + ("^{" + x + "}" if len(x) > 1 else "^" + x), k, ev | ({"sup"} if "num" not in ev else {"power"})
            elif t in ("_", "^") or self.tok(j) in ("_", "^") and "cmd" in ev:
                k = i if t in ("_", "^") else j
                sign, n = self.tok(k), self.skip(k + 1)
                x = self.tok(n)
                if x == "{":
                    g, k = self.braces(n)
                    g = tidy(g)
                elif sign == "^" and x in ("-", "−") and self.tok(n + 1).isdecimal():
                    g, k = "{-" + self.tok(n + 1) + "}", n + 2
                elif x[:1] == "\\" and len(x) > 1:
                    g, k, _ = self.command(n)
                    g = "{" + g + "}"
                elif x.isdecimal() or x and (x in GREEK or x == "∞"):
                    g, k = tidy(x).strip(), n + 1
                    g = "{" + g + "}" if len(g) > 1 else g
                elif x.isalpha():
                    if sign == "_" and (len(x) > 3 or "letters" in ev or self.tok(n + 1) == "_") and x not in NAMES:
                        raise No                                            # my_file_name
                    y = self.tok(n + 1)
                    more = y if y.isdecimal() and sign == "_" else ""
                    if sign == "^" and len(x) > 1:
                        raise No
                    x += more
                    g, k = "{" + x + "}" if len(x) > 1 else x, n + 1 + bool(more)
                elif sign == "^" and x == "(":
                    g, k, _ = self.bracket(n)
                    g = "{" + unwrap(g) + "}"
                else:
                    raise No
                tex, i, ev = tex + sign + g, k, ev | {"sub" if sign == "_" else "sup" if "num" not in ev or tex != "10" else "power"}
            elif t in ("'", "′") and ev & {"var", "sub"} and not self.tok(i + 1)[:1].isalpha():
                tex, i = tex + "'", i + 1
            elif t in (r"\big", r"\Big", r"\bigg", r"\Bigg", "|") and re.match(r"(\\[a-zA-Z]+)?\|\s?_", self.text[self.at[i]:]) or self.tok(j) in (r"\big", r"\Big", r"\bigg", r"\Bigg") and "|" in "".join(self.ts[j:j + 2]):
                k = i if t in (r"\big", r"\Big", r"\bigg", r"\Bigg", "|") else j
                bar = "".join(self.ts[k:k + 2]) if self.tok(k) != "|" else "|"
                tex, i, ev = tex + " " + bar, k + (2 if bar != "|" else 1), ev | {"cmd"}
            else:
                return tex, i, ev


def unwrap(tex):
    """(a + b) without its brackets, for the top or bottom of a fraction."""
    m = re.fullmatch(r"(?:\\left)?([(\[])(.*?)(?:\\right)?([)\]])", tex.strip(), re.S)
    if not m:
        return tex.strip()
    n = 0
    for x in re.findall(r"\\.|[()\[\]]|.", m.group(2), re.S):
        n += (x in "([") - (x in ")]")
        if n < 0:
            return tex.strip()
    return m.group(2).strip()


def chemical(s, known=(), text=""):
    """True for a chemical formula such as H2SO4, CO₂ or NaOH, and False for symbols such as T1 or PV."""
    flat = re.sub(r"[_{}]", "", "".join(SUB.get(c, c) for c in s))
    flat = re.sub(r"\^?\d?[+-]$", "", flat)
    if flat in known:
        return False
    if flat in MOLECULES:                                          # H2 may be hydrogen or the second enthalpy
        a = re.match(r"[A-Z][a-z]?", flat).group()
        return not re.search(rf"(?<![A-Za-z]){a}(_?[13]|[₁₃])(?![\d.])", text)
    parts = re.findall(r"[A-Z][a-z]?|\d+|[()]", flat)
    names = [p for p in parts if p[0].isalpha()]
    if "".join(parts) != flat or len(names) < 2 or any(p not in ELEMENTS for p in names):
        return False
    return any(p.isdecimal() for p in parts) or any(len(p) == 2 for p in names)


def is_maths(ev, whole, tex, reader):
    """Is there something in this run that only maths has?"""
    if "\\ce{" in tex:
        return True
    if ev & {"cmd", "sub", "sup", "diff"} and (ev - {"diff", "var"} or "slash" in ev):
        return "diff" not in ev or bool(ev & {"cmd", "sub", "sup", "slash", "rel"})
    if "rel" in ev:
        return bool(ev & {"var", "name", "letters", "greek", "index", "word"})
    has = bool(ev & {"var", "letters", "greek", "index", "name"})
    if "func" in ev and "paren" in ev or "func" in ev and has and "op" in ev:
        return True
    if "power" in ev:
        return True
    if not has:
        return False
    if whole:
        return bool(ev & {"op", "sum"}) or "greek" in ev or "beside" in ev and bool(ev & {"num", "greek", "paren"})
    known = set(re.findall(r"(?<![A-Za-z\\])[A-Za-z](?![A-Za-z])", tex)) <= reader.letters
    if "star" in ev or "sum" in ev and ev & {"slash", "star", "paren", "index"}:
        return "star" in ev and bool(ev & {"index", "greek", "paren", "num"}) or known and "small" not in ev
    if "slash" in ev:
        return known and "letters" not in ev and "small" not in ev or bool(ev & {"greek"})
    return "greek" in ev and bool(ev & {"beside", "paren"}) and known


BLOCKS = ((re.compile(r"\\\[(.+?)\\\]", re.S), "$$"), (re.compile(r"\\begin\{(?:equation|align|aligned|gather|displaymath|eqnarray|multline)(\*?)\}(.+?)\\end\{(?:equation|align|aligned|gather|displaymath|eqnarray|multline)\1\}", re.S), "$$"),
          (re.compile(r"\\\((.+?)\\\)", re.S), "$"))


def mark(text, vocab=None, whole=True):
    """_mark(), or the text as it was if something in it can't be read."""
    try:
        return _mark(text, vocab, whole)
    except (IndexError, RecursionError, KeyError, ValueError, AttributeError, TypeError):
        return str(text or "")


def _mark(text, vocab=None, whole=True):
    """The text with its maths between dollar signs. Running it twice changes nothing.
    vocab: vocabulary() of the page. whole: the text is one field of a card, so "x/2" by itself is an answer, not a date or a unit."""
    s = str(text or "")
    if not s.strip():
        return s
    vocab = vocab or ({}, set())
    s = re.sub(r"\\n(?![A-Za-z])", "\n", s)                                             # a line break the AI escaped twice
    for pat, d in BLOCKS:
        s = pat.sub(lambda m: d + " ".join((m.group(m.lastindex)).replace("$", " ").split()) + d, s)
    if s.count("$") % 2:                                                                 # one dollar sign was lost: read the text without them
        s = s.replace("$", "")
    return "\n".join(_line(l, vocab, whole and "\n" not in s) for l in s.split("\n"))


def _line(s, vocab, whole):
    if money(s):
        return s
    if "://" in s:                                                                       # a web address isn't maths
        return "".join(x if k % 2 else _line(x, vocab, whole) if x else "" for k, x in enumerate(re.split(r"(\S+://\S+)", s)))
    r, out, i = Reader(s, vocab), [], 0
    end = len(s.rstrip(" .;,"))
    while i < len(r.ts):
        t = r.ts[i]
        at = r.at[i]
        prev = s[at - 1] if at else " "
        if t[0] == "$" and len(t) > 2:
            j = r.skip(i + 1)
            nxt = {"->": r"\rightarrow", "=>": r"\Rightarrow"}.get(r.tok(j)) or SIGNS.get(r.tok(j), r.tok(j)).strip()
            if nxt not in RELS and r.tok(j) not in ("+", "*", "/", "·"):
                d = "$$" if t.startswith("$$") else "$"
                body = tidy(t.strip("$"))
                out.append(d + body + d if body else ""); i += 1; continue
        start = not (prev.isalnum() or prev in "_\\") or t[0] in "\\$" or t in GREEK or t[0] in SIGNS
        if t.isspace() or not start:
            out.append(t); i += 1; continue
        if t in (r"\quad", r"\qquad", r"\,", r"\;", r"\!"):
            out.append(" "); i += 1; continue
        if t in ARROWS and not (s[:at].rstrip().endswith("$") and s[at + len(t):].lstrip().startswith("$")):
            out.append(ARROWS[t]); i += 1; continue
        if t == r"\text" and r.tok(i + 1) == "{" and (m := re.match(r"\\text\{([^{}]*)\}", s[at:])) and (re.match(r"\s*(\(|with\b|and\b|or\b|where\b|if\b|for\b|at\b|so\b|then\b)", m.group(1)) or not re.match(r"\s*([=+\-/*]|\\)", s[at + m.end():])):
            out.append(m.group(1)); i = r.index(at + m.end()); continue                       # words the AI put in \text{} outside an equation
        m = FORMULA.match(s, at)
        if m and re.search(r"_\{?\d", m.group()) and chemical(m.group(), vocab[0], s) and (k := r.index(m.end())) is not None:
            out.append("$\\ce{" + re.sub(r"[_{}]", "", m.group()) + "}$"); i = k; continue        # H_2O shows its underscore as text
        if m and chemical(m.group(), vocab[0], s) and (k := r.index(m.end())) is not None:
            out.append(m.group()); i = k; continue
        if t[0].isalpha() or t == "°":
            u = UNITS.match(s, at)
            after = s[u.end():u.end() + 2].strip() if u else ""
            alone = u and u.group() == t
            if u and not (alone and (len(t) == 1 or t in vocab[0])) and not (alone and after[:1] in ("=", "_")) and (k := r.index(u.end())) is not None and not known_ratio(u.group(), vocab, s[:at]):
                out.append(powers(u.group())); i = k; continue
        try:
            tex, k, ev = r.chain(i)
        except (No, IndexError):
            out.append(t); i += 1; continue
        full = whole and not s[:at].strip() and r.at[k] >= end
        piece = s[at:r.at[k]]
        nxt = s[r.at[k]:r.at[k] + 1]
        rest = s[r.at[k]:]
        cut = re.match(r"\s?(?:[+*/^_=<>±×·÷√∂]|[-−]\s?[\w(\\]|" + ("" if "end" in ev else r"[(\[]\S|[b-zB-HJ-Z](?![A-Za-z'’.])|[Δ∆∂∇√∫∑αβγκλμπρστφω]|") + r"(?:" + "|".join(NAMES) + r")\s?[\^=(])", rest) \
            and not re.match(r"\s?\([^()]*[A-Za-z]{3,}|\s?-[A-Za-z]{3,}|\s?/\s?[A-Za-z]{3,}|\s?\([<>]", rest)              # the run stops in the middle of an equation
        cut = cut or "rel" in ev and re.search(r"(?:[=+*/^<>·×]|(?<![\w$'’])(?!(?:A|I)\s?$)[A-Z]{1,2}|(?<![\w$'’])[b-z])\s?$", s[:at])             # or it starts in the middle of one
        bad = cut or NOT_MATHS.fullmatch(piece.strip()) and not ev & {"vocab"} or not balanced(tex) or nxt and (nxt.isalnum() and nxt.isascii() and piece[-1].isalpha())
        if not bad and is_maths(ev, full, tex, r):
            tail = piece[len(piece.rstrip()):]
            n = re.match(r"[\d.,]+\s*$", s[r.at[k]:]) and None
            out.append("$" + clean_up(tex) + "$" + tail + (n or ""))
            i = k
            u = UNITS.match(s, r.at[i] + (s[r.at[i]:r.at[i] + 1] == " "))                    # the unit of a value stays text
            if "end" in ev and u and (k := r.index(u.end())) is not None:
                out.append(s[r.at[i]:u.start()] + powers(u.group())); i = k
            continue
        # nothing here: move past the first token, or past a whole word or number so that its middle isn't tried
        out.append(t); i += 1
    return "".join(out)


def clean_up(tex):
    s = re.sub(r"[ \t]{2,}", " ", tidy(tex.replace(TIGHT, " "))).strip()
    return re.sub(r"\s+([_^])", r"\1", s)


def known_ratio(u, vocab, before):
    """V/A is volts per ampere after a number, and a ratio of two symbols if the notes write it that way."""
    return re.fullmatch(r"[A-Za-z]\s?/\s?[A-Za-z]", u) and set(re.findall("[A-Za-z]", u)) <= vocab[1] and not re.search(r"\d\s?$", before)


def powers(u):
    """kg/m^3 as kg/m³."""
    return re.sub(r"\^\{?([-−]?\d)\}?", lambda m: m.group(1).translate(CARET), u)


def money(s):
    """Dollar signs that are prices, as in "from $5 to $10"."""
    m = re.findall(r"\$([^$\n]+)\$", s)
    return bool(m) and all(re.match(r"\d[\d,.]*\s*(?:[a-z]{2,}|$)", x) and "\\" not in x and not re.search(r"[=^_]", x) for x in m) and bool(re.search(r"\$\d[\d,.]*(?![\d.,]*\$)", s))


def alone(text):
    """The LaTeX of a field that is nothing but maths, or ""."""
    m = re.fullmatch(r"\s*(?:\$\$([^$]+)\$\$|\$([^$]+)\$)\s*[.,;]?\s*", str(text or ""))
    return (m.group(1) or m.group(2)).strip() if m else ""


def mark_card(c, vocab=None):
    """Marks every field of a card in place, the same way in the choices and the answer, so they still match."""
    def one(x, whole=True):
        return mark(x, vocab, whole)
    ch = list(c.get("choices") or [])
    new = [one(x) for x in ch]
    if any(alone(x) for x in new):                                  # k, r or τ among choices that are all maths
        new = [n if "$" in n or not symbol(x, vocab) else "$" + tidy(vocab[0].get(x.strip(), x.strip()) if vocab else x.strip()) + "$" for x, n in zip(ch, new)] if all(alone(n) or symbol(x, vocab) for x, n in zip(ch, new)) else new
    same = dict(zip(ch, new))
    c["answer"] = same.get(c["answer"], one(c["answer"])) if c.get("type") not in ("tf", "mtf") else c["answer"]
    if len(set(new)) == len(new):
        c["choices"] = new
    elif c.get("type") == "mc":
        c["answer"] = next((x for x in ch if same[x] == c["answer"]), c["answer"])          # two choices would become one: leave them to the checks
    for k in ("question", "explanation"):
        c[k] = one(c.get(k), False)
    c["correction"] = one(c.get("correction"))
    c["evidence"] = one(c.get("evidence"), False)
    c["accept"] = [one(x) for x in c.get("accept") or []]
    return c


def symbol(x, vocab):
    """One letter, or a symbol of the notes such as T1."""
    x = x.strip()
    return bool(re.fullmatch(r"[A-Za-z]", x)) or x in GREEK or bool(vocab) and x in vocab[0]


def raw(text):
    """What a student would still see as code: LaTeX commands, subscripts or powers outside dollar signs."""
    s = re.sub(r"\$\$[^$]+\$\$|\$[^$\n]+\$", " ", str(text or ""))
    return re.findall(r"\\[A-Za-z]+|(?<![A-Za-z])[A-Za-z]_\{?\w|\^\{?[-\w]", s)


# ---------- a page the AI wrote as LaTeX ----------
MATHS_ONLY = re.compile(r"\\(?:frac|dfrac|tfrac|sqrt|cdot|times|partial|nabla|int|sum|lim|text|circ|left|right|bar|hat|dot|overline|infty|mathrm|exp|ln|Delta|approx|le|ge|pm|quad|" + "|".join(set(GREEK.values())) + r")(?![A-Za-z])")
TAG = re.compile(r"\s*(?:\\tag\*?\s*)?[({]+\s*((?:\d+[A-Z]?|[A-Z])(?:\.\d+)*(?:\s?[-\u2010-\u2013]\s?\d+[a-z]?(?:\s?,\s?\d+[a-z]?)*)?)\s*[)}]+\s*$")
UNIT_WORDS = "btu|Btu|BTU|cal|kcal|kJ|kW|ft|in|cm|mm|km|kg|lb|lbm|lbf|hr|min|sec|mol|atm|psi|Pa|kPa|MPa|gal|bar|yd|oz"


def words_outside(line):
    """Words of a line that belong to a sentence, not to its maths."""
    s = re.sub(r"\$[^$]*\$", " ", line)
    s = re.sub(r"\\(?:text|mathrm|textbf|operatorname|begin|end|ce)\s*\{[^{}]*\}", " ", s)
    s = re.sub(r"\\[A-Za-z]+", " ", s)
    return [w for w in re.findall(r"[A-Za-z]{2,}", s) if not re.fullmatch(UNIT_WORDS + r"|" + "|".join(FUNCS | OWN_FUNCS), w) and not (len(w) == 2 and w[0] == "d")]


def from_latex(text):
    """Text with the commands that LaTeX uses for headings, bold words and footnotes taken out, so that only maths is left for mark().
    It also undoes what version 1.5 made of them, such as "$\\section \\cdot {12.3 Conduction}$"."""
    s = str(text or "")
    s = re.sub(r"\$\s*\\(?:sub)*section\s*(?:\\cdot|\*)?\s*\{(.*?)\}\s*\$(?=\s*(?:\n|$))", r"\1", s)
    s = re.sub(r"\$\s*\\(textbf|textit|emph|textsuperscript|textsubscript|tag|underline|textrm)\s*\$\s*(?=\{)", r"\\\1", s)
    s = s.replace("$\\S$", "\u00a7")
    s = re.sub(r"(=\s*)\(\$([^$]+)\$\)(?=[A-Za-z0-9^])", r"\1(\2)", s)                     # v = ($P_0 - P_L$)R^2 is one equation
    out = []
    for l in s.split("\n"):
        parts = re.split(r"(\$\$[^$]+\$\$|\$[^$]+\$)", l)
        for i in range(0, len(parts), 2):
            p = parts[i]
            p = re.sub(r"\\(?:sub)*(?:section|paragraph|chapter)\*?\s*\{((?:[^{}]|\{[^{}]*\})*)\}", r"\1", p)
            for _ in range(2):
                p = re.sub(r"\\(?:textbf|textit|emph|underline|textrm|textsc)\s*\{([^{}]*)\}", r"\1", p)
            p = re.sub(r"\\textsuperscript\s*\{\s*[\d,\s*a-z]{1,6}\}|\{\s*\}\s*\^\{?\s*\d{1,2}\s*\}?", "", p)
            p = re.sub(r"\\textsu(?:per|b)script\s*\{([^{}]*)\}", r"\1", p)
            p = re.sub(r"\\tag\*?\s*\{([^{}]*)\}", r"(\1)", p)
            p = re.sub(r"\\item(?![A-Za-z])\s*", "\u2022 ", p)
            p = re.sub(r"\\(?:begin|end)\s*\{(?:itemize|enumerate|center|table|figure|document|quote|flushleft|minipage)\*?\}(?:\[[^\]]*\]|\{[^{}]*\})*|\\(?:hline|centering|noindent|newpage|clearpage|bigskip|medskip|smallskip|toprule|midrule|bottomrule)(?![A-Za-z])", "", p)
            p = p.replace("\\S", "\u00a7") if re.search(r"\\S(?![A-Za-z])", p) else p
            parts[i] = re.sub(r"(?<!\\)\\([&#_])", r"\1", p)
        l = "".join(parts)
        out.append(whole_line(l))
    s = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", s)


def whole_line(l):
    """A line that is one equation, with only parts of it between dollar signs or none at all, as one equation."""
    outside = re.sub(r"\$\$[^$]+\$\$|\$[^$]+\$", " ", l)
    if l.count("$") % 2 or "|" in l or not re.search(r"=|\\approx|\u2248|<|>|\\le|\\ge", l) or re.match(r"\s*(?:Figure|\[Figure|B\.?\s?C|I\.?\s?C|\u2022|[a-z][.)]\s)", l):
        return l
    loose = MATHS_ONLY.search(outside) or re.search(r"[\u2202\u2207\u222b\u2211]|\^", outside) and re.search(r"\$[^$]+\$", l) or re.match(r"\s*\d*\s*(?:" + UNIT_WORDS + r")\b.*=", l) and TAG.search(l)
    if not loose or words_outside(l):
        return l
    body = l.strip()
    tag = TAG.search(body)
    if tag:
        body = body[:tag.start()]
    body = body.replace("$", "")
    body = re.sub(r"\u2202\s*\^\s*\{?2\}?\s*\\frac\{([^{}]+)\}\{\\partial", r"\\frac{\\partial^2 \1}{\\partial", tidy_keep(body))
    if re.match(r"\s*=?\s*\(?[\d.,]+\s", body):                                        # a conversion: 1 btu/h ft = 1.73 W/m K
        cells = re.split(r"(\\[A-Za-z]+(?:\{[^{}]*\})?)", body)
        cells[::2] = [re.sub(r"(?<![A-Za-z])(" + UNIT_WORDS + r"|[WJKNhmsg])(?![A-Za-z])", r"\\text{\1}", x) for x in cells[::2]]
        body = "".join(cells)
        body = re.sub(r"(\^\s*\{?\\circ\}?)\s*([CFR])(?![A-Za-z])", r"\1\\text{\2}", body)
    body = tidy(body)
    if not balanced(body) or not body:
        return l
    return "$$" + body + "$$" + (f" ({tag.group(1)})" if tag else "")


def tidy_keep(s):
    return s.replace("\u2202 ", "\u2202")


def join_lines(text):
    """An equation that goes on in the next line ("+ generation - consumption", or "= 5393 J") as one equation."""
    out = []
    disp = re.compile(r"^\s*\$\$([^$]+)\$\$(.*)$|^\s*\$([^$]+)\$\s*((?:\([^()]*\))?)\s*$")
    for l in text.split("\n"):
        m = disp.match(l)
        body = (m.group(1) or m.group(3)).strip() if m else ""
        k = next((i for i in range(len(out) - 1, -1, -1) if out[i].strip()), None)
        p = disp.match(out[k]) if m and k is not None else None
        goes_on = re.match(r"[+\-]", body) and "=" not in body or body.startswith("=")
        if p and goes_on and not (p.group(2) or p.group(4) or "").strip() and "\\tag" not in out[k] and re.search(r"=", p.group(1) or p.group(3)):
            out[k:] = ["$$" + (p.group(1) or p.group(3)).strip() + " " + body + "$$" + (m.group(2) or (" " + m.group(4) if m.group(4) else ""))]
        else:
            out.append(l)
    return "\n".join(out)
