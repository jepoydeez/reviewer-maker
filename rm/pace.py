"""How long a card gets in Time Pressure: reading time + thinking time + answering time, times your pace.

    reading   = words x 0.3 s (200 words a minute), in the question, its note and every choice
                + for each equation 1 s + 0.2 s for each symbol, sign and number in it, at most 10 s.
                  A choice that is nearly the same equation as one before it takes half of that
    thinking  = (concept 5 s, comparison 9 s or calculation 30 s
                 + true or false 0 s, multiple choice 2 s, modified true or false 2 s, identification 3 s) x difficulty (1, 1.3 or 1.6)
    answering = 2 s to pick a choice, or 4 s + 0.35 s a letter to type, rounded up to 5 s so that it doesn't tell how long the answer is
    allowed   = (reading + thinking + answering) x pace (Relaxed 1.5, Normal 1, Fast 0.75) x your own speed, at least 8 s"""
import math, re
from difflib import SequenceMatcher
from .checks import SEGMENT
from .doubts import symbols

WORD, EQUATION, SYMBOL, LONGEST = 0.3, 1.0, 0.2, 10.0
KINDS = {"concept": 5, "comparison": 9, "calculation": 30}
TYPES = {"tf": 0, "mc": 2, "mtf": 2, "id": 3}
HARDER = {1: 1.0, 2: 1.3, 3: 1.6}
PICK, TYPE, LETTER = 2.0, 4.0, 0.35
PACES = {"relaxed": 1.5, "normal": 1.0, "fast": 0.75}
SHORTEST = 8
NEEDED, KEPT = 20, 80                                                             # answers before your own speed counts, and how many it looks back
SPEED = (0.6, 1.8)

COMPARE = re.compile(r"\b(than|versus|vs|differ\w*|compar\w*|increas\w*|decreas\w*|doubl\w*|halv\w*|tripl\w*|rises?|falls?|drops?|what happens|most|least|high(?:er|est)|low(?:er|est)|great(?:er|est)|small(?:er|est)|larg(?:er|est)|"
                     r"fast(?:er|est)|slow(?:er|est)|except|\bnot\b|proportional|ratio)\b", re.I)
CALCULATE = re.compile(r"\b(calculate|compute|determine|estimate|evaluate|solve|how (?:much|many|long|far|fast|large)|find the|what is the value)\b", re.I)
NOT_GIVEN = re.compile(r"\b(?:(?i:page|slide|lesson|chapter|section|figure|fig\.?|table|eq\.?|equation|example|part|class|step)|[A-Z]{2,}\d*)\s*\(?\d+(?:[.-]\d+)*|\b[A-Z]+\d+\b|\b(?:19|20)\d\d\b")
AMOUNT = re.compile(r"(?<![\w.])-?\d+(?:[.,]\d+)*")


def split(text):
    """(number of words, [the symbols of each equation])"""
    text = str(text or "")
    maths = [symbols(m.group(1) or m.group(2)) for m in SEGMENT.finditer(text)]
    words = len(re.findall(r"[^\W_]+(?:[-'\u2019/][^\W_]+)*", SEGMENT.sub(" ", text)))
    return words + sum(len(x) <= 2 for x in maths), [x for x in maths if len(x) > 2]        # $T_1$ reads like a word


def reading(c):
    words, equations = 0, []
    for t in [c["question"], c.get("note") or "", *(c["choices"] if c["type"] == "mc" else [])]:
        w, e = split(t)
        words += w; equations += e
    secs = WORD * words
    for i, x in enumerate(equations):
        seen = any(SequenceMatcher(None, x, y, autojunk=False).ratio() > 0.8 for y in equations[:i])
        secs += min(LONGEST, EQUATION + SYMBOL * len(x)) * (0.5 if seen else 1)
    return secs, words, [len(x) for x in equations]


def kind(c):
    """What a card asks of you: a concept, a comparison or a calculation."""
    q, a = SEGMENT.sub(lambda m: " " + (m.group(1) or m.group(2)) + " ", str(c["question"])), SEGMENT.sub(lambda m: m.group(1) or m.group(2), str(c["answer"]))
    given = len(AMOUNT.findall(re.sub(r"[_^]\s*\{?-?\w+\}?", " ", NOT_GIVEN.sub(" ", q))))
    if AMOUNT.match(a.strip()) and (given >= 2 or given and CALCULATE.search(q)):
        return "calculation"
    if COMPARE.search(SEGMENT.sub(" ", str(c["question"]))) or c["type"] == "mc" and sum(bool(split(x)[1]) for x in c["choices"]) >= 2:
        return "comparison"
    return "concept"


def typing(c):
    """Seconds to type the answer. For a modified true or false card it is added when the box for the correction opens, not before,
    because a longer time from the start would tell that the statement is false."""
    if c["type"] not in ("id", "mtf"):
        return 0
    want = c["answer"] if c["type"] == "id" else c.get("correction") or ""
    letters = len(re.sub(r"\\[A-Za-z]+|[\s${}\\]", "", want))
    return min(30, 5 * math.ceil((TYPE + LETTER * letters) / 5)) if want else 0


def times(c):
    """The time a card gets at Normal, in parts."""
    read, words, eqs = reading(c)
    k = kind(c)
    think = (KINDS[k] + TYPES.get(c["type"], 0)) * HARDER.get(c.get("difficulty") or 1, 1.0)
    write = typing(c)
    answer = write if c["type"] == "id" else PICK
    return {"read": round(read, 1), "think": round(think, 1), "answer": round(answer, 1), "extra": write if c["type"] == "mtf" else 0,
            "base": round(read + think + answer, 1), "kind": k, "words": words, "equations": eqs}


def allowed(base, pace="normal", own=1.0):
    return max(SHORTEST, math.ceil(base * PACES.get(pace, 1.0) * own))


def own_speed(answers):
    """(your speed, answers that count). answers: dicts with result ("right", "wrong", "late"), secs, allowed and base, the newest first.
    It is the time that would have been enough for three out of four of your answers, plus 15 %, compared with the formula. A wrong answer
    given in less time than the formula allows says nothing about your speed, so it is left out. Where time ran out you needed more than you had."""
    r = []
    for a in answers:
        if not a["base"] or a["secs"] is None:
            continue
        x = a["secs"] / a["base"]
        if a["result"] == "right" or a["result"] == "wrong" and x >= 1:
            r.append(x)
        elif a["result"] == "late":
            r.append(1.3 * max(1.0, a["allowed"] / a["base"]))
        if len(r) >= KEPT:
            break
    if len(r) < NEEDED:
        return 1.0, len(r)
    r.sort()
    return round(min(SPEED[1], max(SPEED[0], 1.15 * r[math.ceil(0.75 * len(r)) - 1])), 2), len(r)
