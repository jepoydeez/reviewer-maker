"""Says on a card which length a Fourier or Biot number uses, and when a symbol means something else in another source.

Every statement comes from what the sources themselves say. If the app can't find it, the card is flagged instead."""
import re
from .doubts import usable

ALWAYS = {"half": "the distance from the centre to the surface: half the slab thickness, or the radius of a cylinder or sphere",
          "full": "the full slab thickness", "va": "V/A, the volume over the surface area (r/3 for a sphere, r/2 for a long cylinder)"}
SAYS_LENGTH = re.compile(r"full (slab )?thickness|whole thickness|half[- ]?(the )?(slab )?thickness|half of the thickness|one[- ]half|half[- ]slab|\bradius\b|V\s*/\s*A\b|"
                         r"\\frac\{V\}\{A\}|volume[^.]{0,25}area|characteristic (length|dimension)", re.I)
CLAIMS = (("full", re.compile(r"\b(full|whole|entire|total) (slab |plate |wall )?thickness", re.I)), ("half", re.compile(r"\bhalf\b|\bradius\b", re.I)),
          ("va", re.compile(r"\bV\s*/\s*A\b|\(V\)/\(A\)|\bvolume\b", re.I)))
IN_WORDS = {"half": "half the thickness or the radius", "full": "the full thickness", "va": "V/A"}
FO = re.compile(r"\bFo\b|\bBiFo\b|_\{?(\\(text|mathrm)\{)?Fo|\bFourier(\W?s)? number|dimensionless time\b", re.I)
BI = re.compile(r"\bBi\b|_\{?(\\(text|mathrm)\{)?Bi\b|\bBiot\b|\bBiFo\b")
TAU = re.compile(r"\\tau\b|\u03c4")


def flat(text):
    """LaTeX, plain text and OCR text brought to one simple form: (a)/(b), a^2, x1."""
    s = str(text or "").replace("$", " ")
    s = re.sub(r"\\(left|right|,|;|!|quad|cdot|times|displaystyle)(?![A-Za-z])", " ", s)
    s = re.sub(r"\\(?:text|mathrm|mathit|operatorname)\s*\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\bar\s*\{([^{}]*)\}", r"\1", s)
    for _ in range(4):
        s = re.sub(r"\\[dt]?frac\s*\{((?:[^{}]|\{[^{}]*\})*)\}\s*\{((?:[^{}]|\{[^{}]*\})*)\}", r"(\1)/(\2)", s)
    s = s.replace("\\alpha", "\u03b1").replace("\\tau", "\u03c4").replace("\\Theta", "\u0398").replace("\\pi", "\u03c0").replace("\u00b2", "^2").replace("\u2212", "-")
    s = re.sub(r"[{}]", "", s)
    s = re.sub(r"_(?=\w)", "", s)
    return re.sub(r"[ \t]+", " ", s)


LENGTH = r"(V\s*/\s*A|\(V\)\s*/\s*\(A\)|x\s?1|y\s?1|x\s?c|r\s?m|r\s?0|L|R|H|b|s|r|a)"
FO_IS = re.compile(r"[\u03b1\u25a1\u221d]\s?t\s?[T\u03c4]?\s*\)?\s*/\s*\(*\s*" + LENGTH + r"\s*\)*\s*\^?\s?2")
FO_VA = re.compile(r"t\s*\)?\s*/\s*\(+\s*\(?V\)?\s*/\s*\(?A\)?\s*\)+\s*\^?\s?2")
BI_IS = re.compile(r"h\s?" + LENGTH + r"\s*\)?\s*/\s*\(?\s*k\b|h\s*\(+\s*\(?(V)\)?\s*/\s*\(?A\)?")


def kind_of(sym, page_text, source_text):
    sym = re.sub(r"[\s()]", "", sym)
    if sym in ("V/A", "xc", "V"):
        return "va"
    if sym in ("rm", "r0", "R", "r"):
        return "half"                      # the radius is the distance from the centre to the surface
    if sym == "x1" and re.search(r"characteristic (length|dimension)|volume\s*/\s*surface|x\s?1\s*=\s*\(?V", page_text, re.I):
        return "va"
    if sym == "L":
        if re.search(r"thickness (of |is )?(2\s?L)\b|x = \+ ?L and", source_text):
            return "half"
        return "full" if re.search(r"thickness (of )?L\b", source_text) else None
    return "half"                          # s, b, H, x1, y1 and a are half thicknesses in the sources this was written for


def on_page(text, which, source_text):
    """The lengths a page itself uses for Fo or Bi."""
    t, out = flat(text), []
    found = FO_IS.findall(t) if which == "Fo" else [a or b for a, b in BI_IS.findall(t)]
    for sym in found:
        k = kind_of(sym, t, source_text)
        if k:
            out.append(k)
    if which == "Fo" and FO_VA.search(t) or re.search(r"\blumped\b", t, re.I) and re.search(r"V\s*/\s*A|x\s?c\b|\bBi\b|biot", t, re.I):
        out.append("va")
    if which == "Bi" and re.search(r"characteristic (length|dimension)[^.]{0,40}(volume|V)", t, re.I | re.S):
        out.append("va")
    if re.search(r"gurney", t, re.I) and which == "Fo":
        out.append("half")                 # these charts are always drawn for the half thickness or the radius
    if re.search(r"(one[- ]half|half)\s?(the )?(slab ?)?thickness", t, re.I) and (FO.search(t) if which == "Fo" else re.search(r"\bh\s?x\s?1|biot", t, re.I)):
        out.append("half")
    return list(dict.fromkeys(out))


def meaning_of_q(text):
    """What q stands for in a text: "flux", "rate" or "made" (heat generated per unit volume)."""
    t = flat(text)
    out = []
    if re.search(r"heat flux(?! ?(is|in|=)? ?q\s?\w?\s?/)[^.\n]{0,40}(\bq[xyzr]?\b)(?!\s*\)?\s*/\s*\(?\s*d?A)|\bq[xyzr]\s*=\s*\(?\s*\\?(dot)?\s*Q|means .heat flux|designated by q", t):
        out.append("flux")
    if re.search(r"\bd?q is (the )?(heat[- ]transfer rate|heat flow|rate of heat (transfer|flow))|\bd?q[xyzr]?\s*\)?\s*/\s*\(?\s*d?A\b", t):
        out.append("rate")
    if re.search(r"q is (the )?rate of heat generat|rate of heat generation\W{1,12}(in volume[^\n]{0,30})?q", t, re.I):
        out.append("made")
    return out


Q_WORDS = {"flux": "the heat flux (W/m\u00b2)", "rate": "the heat rate (W), and the flux is q/A", "made": "the heat generated per unit volume (W/m\u00b3)"}


class Notes:
    """Definitions gathered from the pages of a deck. pages: dicts with id, source, source_name, no, label, text, role ("main" or "book")."""
    def __init__(self, pages):
        self.by, self.q = {}, {}
        for p in pages:
            if p.get("doubt"):
                p = {**p, "text": usable(p)}
            if p["status"] in ("ok", "fixed", "partly", "unclear"):
                self.by.setdefault(p["source"], []).append(p)
        self.text = {s: "\n".join(p["text"] for p in ps) for s, ps in self.by.items()}
        self.uses = {"Fo": {}, "Bi": {}}                                     # page id -> lengths
        for s, ps in self.by.items():
            whole = flat(self.text[s])
            for p in ps:
                for w in self.uses:
                    if k := on_page(p["text"], w, whole):
                        self.uses[w][p["id"]] = k
                if m := meaning_of_q(p["text"]):
                    self.q[p["id"]] = m

    def where(self, p):
        name = re.sub(r"\.\w{2,4}$", "", p["source_name"]).replace("_", " ")
        lab = re.sub(r" \(PDF page \d+\)$", "", p["label"])
        return f"{' '.join(name.split())}, {lab[:1].lower() + lab[1:]}"

    def lengths(self, page, which):
        """The lengths meant on a page: its own definition, or else the last one given before it in the same file."""
        if page["id"] in self.uses[which]:
            return self.uses[which][page["id"]]
        same = [p for p in self.by.get(page["source"], []) if p["id"] in self.uses[which]]
        before, after = [p for p in same if p["no"] < page["no"]], [p for p in same if p["no"] > page["no"]]
        if before and page["no"] - before[-1]["no"] <= 40:
            return self.uses[which][before[-1]["id"]]
        return self.uses[which][after[0]["id"]] if after and after[0]["no"] - page["no"] <= 10 else []            # used a slide or two before it is defined

    def other(self, kind, which, page):
        """A page that uses another length, the main sources first."""
        ps = [p for ps in self.by.values() for p in ps if self.uses[which].get(p["id"]) == [kind]]
        return min(ps, key=lambda p: (p["role"] != "main", p["source"] != page["source"], p["source"], p["no"]), default=None)

    def number(self, which, page, said):
        """(note, problem) for a card that uses Fo or Bi."""
        ks = self.lengths(page, which)
        if len(ks) > 1:
            m = [k for k, pat in (("half", r"half|radius|gurney|chart"), ("full", r"(full|whole) (slab )?thickness|series"), ("va", r"V\s*/\s*A|volume|lumped")) if k in ks and re.search(pat, said, re.I)]
            if len(m) != 1:
                return "", "" if SAYS_LENGTH.search(said) else f"This page uses {which} with more than one length ({' and '.join({'half': 'half the thickness', 'full': 'the full thickness', 'va': 'V/A'}[k] for k in ks)}). Say in the question which one is meant."
            ks = m
        if not ks:
            return "", "" if SAYS_LENGTH.search(said) else f"The card uses {which}, but the app can't tell which length it is based on. Add it: full thickness, half thickness, radius or V/A."
        k = ks[0]
        note = f"{which} here uses {ALWAYS[k]}."
        if k in ("full", "half"):
            o = self.other("half" if k == "full" else "full", which, page)
            if o:
                size = {("Fo", "full"): "4 times as large", ("Fo", "half"): "one quarter as large", ("Bi", "full"): "half as large", ("Bi", "half"): "twice as large"}[which, k]
                note += f" {self.where(o)} uses {'half the' if k == 'full' else 'the full'} thickness instead, so its {which} is {size} for the same slab."
        elif o := self.other("half", which, page):
            note += f" The charts and series ({self.where(o)}) use half the thickness or the radius instead."
        return note, ""

    def for_card(self, c, page):
        """(note, problems) for a card made from this page."""
        said = " ".join([c["question"], c["answer"], c.get("correction") or "", *(c.get("choices") or [])])
        core = " ".join([c["question"], c["answer"], c.get("correction") or ""])                      # a wrong choice may name anything
        claim = {"true": c["question"], "false": c.get("correction") or ""}.get(c["answer"], c["answer"])
        t, mine = flat(said), flat(page["text"])
        notes, problems = [], []
        time = bool(TAU.search(core)) and bool(FO.search(self.text.get(page["source"], "")) or FO_IS.search(mine))
        for which, pat in (("Fo", FO), ("Bi", BI)):
            if pat.search(core) or which == "Fo" and time:
                n, bad = self.number(which, page, said)
                notes += [n] if n else []
                problems += [bad] if bad else []
                means, says = self.lengths(page, which), [k for k, p in CLAIMS if p.search(flat(claim))]
                if means and says and not set(means) & set(says) and (pat.search(claim) or not (FO if which == "Bi" else BI).search(core)):
                    problems.append(f"The card says {which} uses {IN_WORDS[says[0]]}, but in your notes it uses {IN_WORDS[means[0]]}.")
        if re.search(r"one side only", mine, re.I) and (FO.search(said) or re.search(r"thickness", said, re.I)):
            notes.append("On this page the slab is heated from one side only. Then s is the whole thickness, because the insulated face behaves like the centre of a slab twice as thick.")
        # q means the flux in one source and the rate in another
        maths = " ".join(re.findall(r"\$([^$]+)\$", said)) or " ".join(re.findall(r"(?<![A-Za-z])q[xyzr]?(?![A-Za-z])", said))
        if re.search(r"(?<![A-Za-z\\])q[xyzr]?(?![A-Za-z])", flat(maths)) and not re.search(r"\\dot\s*\{?\s*q", maths) and not re.search(r"q\s*\)?\s*/\s*\(?\s*d?A", flat(maths)):
            here = self.q.get(page["id"]) or sorted({m for p in self.by.get(page["source"], []) for m in self.q.get(p["id"], [])})
            if len(here) == 1:
                o = min((p for ps in self.by.values() for p in ps
                          if p["source"] != page["source"] and (page["role"] == "book" and p["role"] == "main" or page["role"] == "main") and self.q.get(p["id"]) and here[0] not in self.q[p["id"]]),
                        key=lambda p: (p["role"] != "main", self.q[p["id"]][0] != "rate", p["source"], p["no"]), default=None)
                if o:
                    notes.append(f"q here is {Q_WORDS[here[0]]}. In {self.where(o)}, q is {Q_WORDS[self.q[o['id']][0]]}.")
        main = "\n".join(flat(self.text[s]) for s, ps in self.by.items() if ps[0]["role"] == "main")
        if "\\Theta" in said or "\u0398" in said:
            if page["role"] == "book" and re.search(r"Y = dimensionless temperature|Y\s*=\s*\(T\s?1\s?-\s?T\)", main):
                same, flipped = re.search(r"T\s?1\s?-\s?T\s*\)\s*/", mine), re.search(r"T\s?-\s?T\s?0\s*\)\s*/", mine)
                notes.append("\u0398 here is the Y of your slides." if same and not flipped else "\u0398 here equals 1 \u2212 Y, where Y is the dimensionless temperature of your slides." if flipped and not same else
                             "\u0398 is a dimensionless temperature like the Y of your slides. Check which way round the page defines it.")
        if re.search(r"(?<![A-Za-z\\])X(?![A-Za-z])", flat(maths)) and re.search(r"X[x]?\s*=\s*\(?\s*[\u03b1\u25a1]\s?t", mine) and not re.search(r"\\sum|sin", said):
            notes.append("X here is a dimensionless time, \u03b1t/x\u2081\u00b2. In the series solution of your slides, X is the dimensionless length x/L.")
        if re.search(r"(?<![A-Za-z\\])m(?![A-Za-z^])", flat(maths)) and re.search(r"m\s*=\s*\(?\s*k\s*\)?\s*/|gurney", mine, re.I):
            notes.append("On these charts m = k/(hx\u2081), which is 1/Bi, and n = x/x\u2081.")
        if re.search(r"\\dot\s*\{?\s*q", said) and page["role"] == "book" and re.search(r"\bS\w? = rate of heat production", main):
            notes.append("q\u0307 here is the heat generated per unit volume. Your slides write it as S.")
        if re.search(r"x\s?c\b", t) and page["role"] == "book" and re.search(r"characteristic length", main, re.I):
            notes.append("x_c here is the x\u2081 = V/A of your slides.")
        return " ".join(notes), problems
