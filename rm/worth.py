"""Is a card worth studying? Finds the worked examples on a page, cards that only ask to remember what one of them gives, answers
that aren't answers, and wrong choices nobody would believe. Nothing here knows a subject: it goes by how examples are written."""
import re
from functools import lru_cache
from . import algebra as A, checks as K, maths as M
from .text import compact, fill, flat, numbers, plain, signs, stems, tokens

HEAD = re.compile(r"^\W*(?:(?:worked|sample|solved|illustrative|practice|numerical|class|design)[ -]+)*(example|problem|exercise|seatwork|quiz|drill|homework|assignment|board ?work|illustration)(s?)(?![A-Za-z])\s*(?:no\.?|#)?\s*"
                  r"((?:\d+[A-Z]?|[A-Z]|[ivx]+)(?:[.\-\u2013]\d+)*[a-z]?)?\s*(?:$|(?::\s*|[.)\u2013\u2014-]\s+)(.*)$|\s+(?=[A-Z])(.{0,90})$)", re.I)
SOLUTION = re.compile(r"^\W*(solution|answers?|sol['\u2019]?n)\b\s*(?:[:.\u2013-].*|\d*\s*)$|^\W*solution\s*:", re.I)
GIVEN = re.compile(r"^\W*(given|required|known|data)\s*:", re.I)
SECTION = re.compile(r"^\W*(?:\\(?:sub)*section|#{1,4}\s)|^\s*\u00a7?\s*\d+(?:\.\d+)+[A-Z]?\s+(?!and\b|to\b)[A-Z][A-Za-z]{2}|^\s*(summary|key (points|terms)|conclusion|recall|remember|theory|definition)\b", re.I)
ASK = re.compile(r"\b((?:calculate|compute|determine|estimate|evaluate|solve for)\b|find (?:the|its|their|how|out|(?:\$?\\?[A-Za-z]))|obtain the|how (?:long|much|many|far|fast|thick|large|high|deep|hot|big)|"
                 r"what (?:is|are|was|will|would|must|should|\w+ (?:of|is|are|will|would|must|should))\b[^.?]*\?)", re.I)
SETS_OUT = re.compile(r"^(an?|two|three|consider|suppose|given|if|the|in|water|air|steam|saturated|calculate|determine|compute|estimate|find|for|at|it)\b", re.I)
CONSTANT = re.compile(r"\b(gas|planck|boltzmann|avogadro|faraday|universal|gravitational|rydberg|coulomb|stefan|hubble|dielectric|euler)\b[\w\u2019' \u2013-]*\b(constant|number)\b|\bacceleration (due to|of) gravity\b|\bspeed of light\b|\babsolute zero\b|\bmolar volume\b", re.I)
NOT_AN_ANSWER = re.compile(r"^\W*((is |it is )?(unknown|unspecified|undetermined|undefined in the \w+)\b.*|(is |it is )?not (?:explicitly )?(given|stated|specified|provided|mentioned|known|listed|enough information)\b.*|"
                           r"(is |it is )?(to be|must be|has to be|needs to be) (calculated|determined|computed|found|solved)\b.*|(cannot|can't|can not) be (determined|known|calculated)\b.*|n/?a|no answer|see (the )?(notes?|slides?|example|page).*)\W*$", re.I)
OF_EXAMPLE = re.compile(r"\b(?:in|for|from|of|on)\s+(?:the|this|that|an?|each|sample|worked)?\s*(?:[\w\u2019'-]+\s+){0,4}?(example|sample problem|worked problem|problem statement|exercise|seatwork)\b", re.I)
WORDING = re.compile(r"\b(which|what) (exact )?(word|phrase|wording|sentence|title|heading|caption|bullet)s?\b.*\b(slides?|notes|page|lecture|lesson|heading)\b|\b(how|what) (do|does) the (slides?|notes|page|lecture|lesson)\b", re.I)
NUM = r"(?<![\w.])[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:\\times|[x\u00d7])\s*10\s*\^?\s*-?\d+)?"


def simple_line(s):
    s = flat(re.sub(r"\\circ|\u00b0", "\u00b0", str(s or ""))).replace("\\times", "\u00d7").replace("\\cdot", "\u00b7").replace("^\u00b0", "\u00b0")
    return re.sub(r"\u00b0\s+(?=[CFKR]\b)", "\u00b0", s)


QUANTITY = re.compile(r"(?<![\^_{])(?<![\^_{][-+])" + NUM + r"\s*-?\s?(?:" + M.UNITS.pattern + r"|percent\b|degrees?\b|dollars?\b|pesos?\b|persons?\b|tons?\b)(?!\s*[=_(<>])|[$\u20b1\u20ac\u00a3]\s?\d")


def quantities(s):
    """The measurements in a text, such as "25.4 mm"."""
    return [m.group().strip() for m in QUANTITY.finditer(simple_line(s)) if not re.fullmatch(r"0\s+in", m.group().strip())]           # "at y = 0 in the slab"


@lru_cache(4096)
def regions(text, before=""):
    """(what a problem gives and asks, how it is solved, the rest) for a page. before: how the page before it ends, "statement" or "solution",
    when an example runs on."""
    parts, state = {"statement": [], "solution": [], "": []}, before if before in ("statement", "solution") else ""
    out, start = [], 0
    for l in text.split("\n"):
        t = " ".join(l.replace("**", "").split())
        h = HEAD.match(t)
        if t and h and not (h.group(2) and not h.group(3)):                               # "Examples: acetone, ethanol" is a list
            state = "statement"
        elif t and SECTION.match(t) and state:
            state = ""
        elif t and SOLUTION.match(t):
            state = "solution"
        elif t and GIVEN.match(t) and not state and quantities(t):
            state = "statement"
        out.append([state, l])
    head = "\n".join(l for s, l in out if s == "statement")
    if head and not (ASK.search(head) or len(quantities(head)) >= 2 or re.search(r"\bgiven\b", head, re.I)):      # "Example: fireworks" isn't a problem
        out = [["" if s == "statement" else s, l] for s, l in out]
    for s, l in out:
        parts[s].append(l)
    rest = "\n".join(parts[""])
    # a problem nobody labelled: sentences with at least two measurements, up to the one that asks for something
    ss = K.sentences(rest)
    k = 0
    while k < len(ss):
        if ASK.search(ss[k]) and not re.search(r"\b(is|are|can be|was|be) (calculated|computed|determined|estimated|evaluated)\b", ss[k]):
            a = k
            while a > 0 and k - a < 9 and quantities(ss[a - 1]):
                a -= 1
            if a > 0 and not quantities(ss[a - 1]) and k - a < 9 and re.match(r"(An?|Two|Three|Consider|Suppose)\b", ss[a - 1]):
                a -= 1
            if len(quantities(" ".join(ss[a:k + 1]))) >= 2:
                parts["statement"] += ss[a:k + 1]
                rest = rest if not all(x in rest for x in ss[a:k + 1]) else rest
                for x in ss[a:k + 1]:
                    rest = cut(rest, x)
        k += 1
    return "\n".join(parts["statement"]).strip(), "\n".join(parts["solution"]).strip(), rest.strip()


def cut(text, sentence):
    """Takes a sentence out of a text whose lines break differently."""
    pat = r"\s+".join(re.escape(w) for w in sentence.split())
    return re.sub(pat, " ", text, count=1)


def ends_in(text, before=""):
    """Whether a page stops in the middle of an example, for the page after it."""
    state = before
    for l in text.split("\n"):
        t = " ".join(l.replace("**", "").split())
        h = HEAD.match(t)
        state = "statement" if t and h and not (h.group(2) and not h.group(3)) else "" if t and SECTION.match(t) else "solution" if t and SOLUTION.match(t) else state
    return state


def running(page, others):
    """How the page before this one ends, if this page carries on without a title of its own. Slides start afresh."""
    if page.get("role") != "book":
        return ""
    prev = next((o for o in others if o.get("source") == page.get("source") and o.get("no") == page.get("no", 0) - 1), None)
    return ends_in(prev["text"]) if prev else ""


def about(text, before=""):
    """The page's text for the AI, with its worked examples marked."""
    st, so, rest = regions(text, before)
    if not st and not so:
        return text
    mark = lambda x, w: f"[Worked example, {w}. Never ask for its numbers, materials or sizes. Ask about the method, the equation or the assumption.]\n{x}\n[End of example]"
    return "\n".join(x for x in (rest, st and mark(st, "the problem"), so and mark(so, "the solution")) if x)


# ---------- what a card asks ----------
def claim_of(c):
    if c["type"] in ("mc", "id"):
        return c["answer"]
    return c.get("correction") or c["question"] if c["answer"] == "false" else c["question"]


def share(words, text):
    return fill([w for w in words], text)


KEEP_TABLE = re.compile(r"standard|limit|criteri|allow|permissi|maxim|minim|require|recommend|range|typical|constant|threshold|class|regime", re.I)


def table_value(c, text):
    """Is the answer one measured value out of a table of data, such as a property of one substance at one temperature? Limits and
    standards are worth knowing, and so is which of several is the highest."""
    from .cards import cell_number, rows_of
    if c["type"] in ("mc", "id"):
        nums = numbers(c["answer"])
        if len(nums) != 1 or [w for w in stems(re.sub(M.UNITS.pattern, " ", simple_line(c["answer"]))) if not w[0].isdigit() and len(w) > 2]:
            return False
    elif c["answer"] == "true":
        nums = numbers(c["question"])
    else:
        nums = numbers(c.get("correction") or "")
    rows = [(r, [cell_number(x) for x in r]) for r in rows_of(text) if len(r) >= 3]
    data = [(r, n) for r, n in rows if sum(x is not None for x in n) >= 2]
    if not nums or len(data) < 4 or KEEP_TABLE.search(" ".join(" ".join(r) for r, n in rows if not any(n))) or KEEP_TABLE.search(c["question"]):
        return False
    outside = numbers("\n".join(l for l in text.split("\n") if "|" not in l))
    ask = set(stems(c["question"]))
    for r, n in data:
        name = set(stems(r[0]))
        hit = [x for x in n if x in nums and x not in outside]
        if hit and (name and name <= ask or any(x in numbers(c["question"]) for x in n if x and x not in hit[:1])):
            return True
    return False


def recall_only(c, page, others=()):
    """Why a card only tests memory of one worked example or of a slide's wording, or ""."""
    q, claim = c["question"], claim_of(c)
    for x in {c["answer"] if c["type"] in ("mc", "id") else "", c.get("correction") or ""}:
        if x and NOT_AN_ANSWER.match(plain(x)):
            return f"\"{x}\" isn't an answer you could give in an exam."
    if WORDING.search(q):
        return "It asks how the notes word something, not what it means."
    if CONSTANT.search(q):
        return ""
    text = page["text"]
    if table_value(c, text):
        return "It asks you to remember one value from a table of data."
    st, so, rest = regions(text, running(page, others))
    named = bool(OF_EXAMPLE.search(q))
    if not (st or so) and not named:
        return ""
    from .cards import evidence_score                                              # the quote says which part of the page the card is about
    ev = c.get("evidence") or ""
    score = lambda t: evidence_score(ev, t) if t and ev else 0.0
    a, b, r = score(st), score(so), score(rest)
    if not named and len(quantities(st + "\n" + so)) < 2:                             # worked out in symbols only: the result holds in general
        return ""
    if max(a, b) < 0.8 and not named or r >= max(a, b, 0.8) and not named:
        return ""
    nums = {n for n in numbers(claim)}
    worded = [w for w in stems(re.sub(r"\([^)]*\)", " ", claim)) if not w[0].isdigit()]
    law = "=" in claim and all(re.search(r"[A-Za-z]", re.sub(r"\\(?:text|mathrm)\s*\{[^{}]*\}", "", x)) for x in re.split(r"=", re.sub(r"\\tag\s*\{[^{}]*\}", "", claim)))
    measured = bool(quantities(claim)) or bool(nums) and not worded and not law
    example = "\n".join((st, so)) if st or so else text
    if nums and measured and nums <= numbers(example) and not (nums <= numbers(rest) and rest and len(rest) > 60 and quantities(rest)):
        if not (re.search(r"[<>\u2264\u2265]|\\le\b|\\ge\b", claim) and not quantities(claim)):                    # a criterion such as Bi < 0.1 stays
            return "It asks for a value that belongs to one worked example."
    if a >= 0.8 or named and st and not b >= 0.8:
        if c["type"] in ("mc", "id"):
            if nums and nums <= numbers(st):
                return "It asks for something that one worked example gives."
            if stems(claim) and share(stems(claim), st) >= 0.99:
                return "It asks for a detail that one worked example gives."
        elif share([w for w in stems(q) if w not in stems(" ".join([*(c.get("accept") or []), "example"]))], st) >= 0.65:
            return "It only repeats what one worked example gives."
    return ""


# ---------- believable choices ----------
E, P = (1, 2, -2, 0, 0, 0), (1, 2, -3, 0, 0, 0)                                          # mass, length, time, temperature, amount, current
BASE = {**dict.fromkeys("m cm mm km um \u03bcm \u00b5m nm ft in yd mi inch inches feet foot meters metres".split(), (0, 1, 0, 0, 0, 0)), **dict.fromkeys("s sec h hr hrs min ms day days d yr year years week weeks month months seconds minutes hours".split(), (0, 0, 1, 0, 0, 0)),
        **dict.fromkeys("kg g mg lb lbm lbs oz ton tons tonne tonnes slug".split(), (1, 0, 0, 0, 0, 0)), **dict.fromkeys("K \u00b0C \u00b0F \u00b0R \u00b0K C F R degF degC".split(), (0, 0, 0, 1, 0, 0)),
        **dict.fromkeys("mol kmol mmol gmol lbmol".split(), (0, 0, 0, 0, 1, 0)), **dict.fromkeys("J kJ MJ GJ Btu btu BTU cal kcal eV kWh erg Wh".split(), E), **dict.fromkeys("W kW MW mW hp".split(), P),
        **dict.fromkeys("N kN lbf dyn dyne".split(), (1, 1, -2, 0, 0, 0)), **dict.fromkeys("Pa kPa MPa GPa psi psia psig atm bar mbar torr mmHg".split(), (1, -1, -2, 0, 0, 0)), **dict.fromkeys("L mL l ml gal liters litres".split(), (0, 3, 0, 0, 0, 0)),
        **dict.fromkeys("A mA".split(), (0, 0, 0, 0, 0, 1)), **dict.fromkeys("V mV kV".split(), (1, 2, -3, 0, 0, -1)), **dict.fromkeys("\u03a9 ohm ohms k\u03a9".split(), (1, 2, -3, 0, 0, -2)), **dict.fromkeys("Hz kHz MHz rpm".split(), (0, 0, -1, 0, 0, 0)),
        **dict.fromkeys("P cP poise".split(), (1, -1, -1, 0, 0, 0)), **dict.fromkeys("% ppm ppb percent".split(), (0,) * 6), "cfs": (0, 3, -1, 0, 0, 0), "gpm": (0, 3, -1, 0, 0, 0)}


def dimension(unit):
    """What a unit measures, as powers of the base quantities, or None if a part of it isn't known. After the first "/" everything is below the line."""
    s = simple_line(unit).replace("(", " ").replace(")", " ").replace("\u207b", "-")
    out, sign = [0] * 6, 1
    parts = re.findall(r"/|%|\u00b0?[A-Za-z\u03bc\u00b5\u03a9]+|\^?\s?-?\d+", s)
    last = None
    for p in parts:
        if p == "/":
            sign, last = -1, None
        elif re.fullmatch(r"\^?\s?-?\d+", p):
            if last is None:
                return None
            n = int(p.strip("^ "))
            out = [o + x * (n - 1) * last[1] for o, x in zip(out, last[0])]
            last = None
        elif p in BASE:
            last = BASE[p], sign
            out = [o + x * sign for o, x in zip(out, BASE[p])]
        elif p.lower() == "per":
            sign, last = -1, None
        else:
            return None
    return tuple(out) if last or parts else None


def measured(choice):
    """The unit of a choice that is one measurement, or None."""
    s = simple_line(choice).strip()
    m = re.match(r"^(?:about |approximately |around )?" + NUM + r"(?:\s*(?:-|to)\s*" + NUM + r")?\s*(\S.*)$", s)
    return m.group(1).strip(" .") if m and len(m.group(1)) < 24 and dimension(m.group(1)) is not None else None


def unlikely_choices(c):
    """Why the wrong choices give the answer away, or ""."""
    if c["type"] != "mc" or re.search(r"\bunits?\b|\bdimensions?\b", c["question"], re.I):
        return ""
    ans, rest = c["answer"], [x for x in c["choices"] if x != c["answer"]]
    u = measured(ans)
    if u:
        for x in rest:
            v = measured(x)
            if v and dimension(v) != dimension(u):
                return f"A wrong choice is a different kind of quantity, so it gives the answer away: {x} beside {ans}."
    if K.NEGATIVE.search(c["question"]) or len(rest) < 2:
        return ""
    forms = {x: K.formula(x) for x in c["choices"]}
    if all(forms.values()):
        whole = [x for x in c["choices"] if A.is_equation(forms[x])]
        if whole == [ans]:
            return "The answer is the only full equation among the choices, so it gives itself away."
    return ""


def weak(c, page, others=()):
    """The reason to leave this card out of Study, or ""."""
    try:
        return recall_only(c, page, others) or unlikely_choices(c)
    except Exception:
        import traceback
        traceback.print_exc()                                                      # a card this can't judge goes on to the other checks
        return ""
