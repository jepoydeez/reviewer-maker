"""The terms of the crossword. They come from a file, and none is used before you approved it. Your approval belongs to the exact text you saw: when a
term changes afterwards, it has to be approved again. Nothing is sent until you press Publish, and only what the preview showed is sent."""
import functools, hashlib, json, re, unicodedata, uuid
from collections import Counter
from . import online
from .ai import AIError

# The exam's topics and their share of the exam in percent: PRC Board of Chemical Engineering, Resolution No. 03, series of 2023, Annex A.
PARTS = ("Physical and Chemical Principles", "Chemical Engineering Principles", "General Engineering")
TOPICS = {k: {"part": p, "name": n, "weight": w} for p, l in enumerate((
    (("P1", "Chemistry for Engineers", 4.5), ("P2", "Analytical Chemistry", 4.5), ("P3", "Organic Chemistry", 4.5), ("P4", "Physical Chemistry for Engineers", 4.5), ("P5", "Material Science and Engineering", 4.5), ("P6", "Environmental Science and Engineering", 4.5), ("P7", "Introduction to Biochemical Engineering", 3.0)),
    (("C1", "Chemical Engineering Calculations", 5.33), ("C2", "Chemical Engineering Thermodynamics", 5.33), ("C3", "Solution Thermodynamics", 2.67), ("C4", "Transport Phenomena and Momentum Transfer", 2.67), ("C5", "Heat and Mass Transfer", 2.67), ("C6", "Particle Technology", 2.67), ("C7", "Separation Processes", 5.33),
     ("C8", "Chemical Reaction Engineering", 5.33), ("C9", "Plant Design", 5.33), ("C10", "Biochemical Engineering", 2.67)),
    (("G1", "Engineering Calculus", 3.0), ("G2", "Engineering Data Analysis", 3.0), ("G3", "Differential Equations", 3.0), ("G4", "Industrial Process Safety", 3.0), ("G5", "Engineering Economics", 3.0), ("G6", "Engineering Management", 3.0), ("G7", "Engineering Mechanics", 3.0), ("G8", "Laws and Ethics", 3.0),
     ("G9", "Process Control and Analysis", 1.8), ("G10", "Chemical Process Industries", 1.8), ("G11", "Industrial Waste Management and Control", 2.4)))) for k, n, w in l}
WANTED, LEAST = 300, 60                          # terms the crossword should have, and the fewest the server takes
CLUES, MOST = ("easy", "medium", "hard"), 200
SAID = ("topic", "shown", "accept", *CLUES, "source", "credit")            # what players can get to see. An approval covers all of it


def plain(s):
    """A word as it stands in the grid: capitals without accents, spaces or hyphens. The server does the same."""
    return re.sub(r"[^A-Za-z]", "", unicodedata.normalize("NFKD", str(s or ""))).upper()


def tells(clue, words):
    """Whether a clue holds the word."""
    c, l = plain(clue), re.findall(r"[A-Z]+", str(clue or "").upper())
    return any(w and (w in c if len(w) > 4 else w in l) for w in words)


def digest(t):
    return hashlib.sha256(json.dumps([t[k] for k in SAID], ensure_ascii=False).encode()).hexdigest()[:32]


TWICE = "Another approved term has the same word."


def wrong(t, others=()):
    """What makes a term unusable. It can't be approved before this is put right."""
    w, out = plain(t["shown"]), []
    if not 3 <= len(w) <= 15:
        out.append(f"The word has {len(w)} letters. The grid takes 3 to 15.")
    if re.search(r"\d", t["shown"]):
        out.append("A word with a number doesn't fit in a grid.")
    if t["topic"].split(".")[0] not in TOPICS:
        out.append("It has no topic from the PRC table.")
    for k in CLUES:
        if not t[k].strip():
            out.append(f"The {k} clue is missing.")
        elif len(t[k]) > MOST:
            out.append(f"The {k} clue is longer than {MOST} characters.")
        elif tells(t[k], [w, *map(plain, t["accept"])]):
            out.append(f"The {k} clue holds the word.")
        elif online.quotes(t[k], t.get("evidence")):
            out.append(f"The {k} clue repeats {online.QUOTED} words in a row from the source. Say it in other words.")
    if not t["source"].strip():
        out.append("The source is missing.")
    if "gold book" in t["source"].lower() and not re.search(r"CC BY-SA", t["credit"]):
        out.append("A term from the IUPAC Gold Book needs its credit with the licence, CC BY-SA 4.0.")
    return out + ([TWICE] if any(w == plain(o["shown"]) for o in others) else [])


_stem = lambda x: re.sub(r"(?:ations?|ings?|ness|ment|ity|ics?|al|ed|er|or|es|s|e|y)$", "", x)


def doubts(t, others=()):
    """What is worth a closer look before approving."""
    out, ev = list(t.get("doubt") or []), t.get("evidence") or ""
    names = [t["shown"], *t["accept"]]
    if not ev.strip():
        out.append("There is no passage from the source to compare with.")
    elif not any(plain(n) in plain(ev) for n in names):
        out.append("The passage doesn't name this term.")
    own = {_stem(x) for x in re.findall(r"[a-z]{5,}", " ".join(names).lower())} - {""}
    for k in CLUES:
        if hit := next((x for x in re.findall(r"[a-z]{5,}", t[k].lower()) if len(_stem(x)) >= 4 and _stem(x) in own), None):
            out.append(f"The {k} clue uses “{hit}”, which gives part of the word away.")
    if len({t[k].strip().lower() for k in CLUES}) < 3:
        out.append("Two of its clues are the same.")
    return list(dict.fromkeys(out + shared(t, said_by(others))))


def said_by(rows):
    """{clue: [(id, term)]}, to find a clue that stands at two terms."""
    out = {}
    for o in rows:
        for k in CLUES:
            out.setdefault(re.sub(r"\W+", " ", o[k].lower()).strip(), []).append((o.get("id"), o["shown"]))
    return out


def shared(t, said):
    return [f"The {k} clue is also used for {o}." for k in CLUES if (o := next((n for i, n in said.get(re.sub(r"\W+", " ", t[k].lower()).strip(), ()) if i is None or i != t.get("id")), None))]


@functools.lru_cache(maxsize=8192)
def _alone(text):
    t = json.loads(text)
    return wrong(t), doubts(t)


def alone(t):
    """What a term says by itself, worked out once for each text. With hundreds of terms the page has to come back at once after every approval."""
    a, b = _alone(json.dumps({k: t.get(k) for k in (*SAID, "evidence", "doubt")}, ensure_ascii=False))
    return list(a), list(b)


def clean(d):
    """Only plain text of known fields, whatever the file holds."""
    s = lambda k, n: " ".join(str(d.get(k) or "").split())[:n]
    acc = d.get("accept") if isinstance(d.get("accept"), list) else []
    return {"topic": s("topic", 8), "shown": s("shown", 40), "accept": list(dict.fromkeys(a for a in (" ".join(str(x).split())[:40] for x in acc[:12]) if plain(a))), **{k: s(k, 400) for k in CLUES}, "source": s("source", 300), "credit": s("credit", 300)}


def listed(db):
    rows = db.rows("SELECT * FROM terms ORDER BY id")
    good, said = Counter(plain(r["shown"]) for r in rows if r["status"] == "ok"), said_by(r for r in rows if r["status"] != "out")
    order = {k: i for i, k in enumerate(TOPICS)}
    out = []
    for r in rows:
        w, own = plain(r["shown"]), alone(r)
        x = {**r, "digest": digest(r), "wrong": own[0] + ([TWICE] if good[w] > (r["status"] == "ok") else []), "doubts": own[1] + shared(r, said)}
        x["ok"] = r["status"] == "ok" and r["approved"] == x["digest"] and not x["wrong"]
        x["word"] = w
        out.append(x)
    # In the order of the exam's topics, and in each topic what needs a closer look first
    return sorted(out, key=lambda x: (order.get(x["topic"].split(".")[0], 99), not x["wrong"], not x["doubts"], x["shown"].lower()))


def take(db, data):
    """Adds the terms of a file. What you already approved, changed or rejected stays as it is."""
    try:
        d = json.loads(data.decode("utf-8-sig"))
        l = d["terms"]
        assert d.get("kind") == "reviewer-maker-terms" and isinstance(l, list) and len(l) <= 5000
    except (ValueError, KeyError, TypeError, AssertionError, UnicodeDecodeError):
        raise AIError("That isn't a file with crossword terms.")
    have = {r["uid"]: r for r in db.rows("SELECT * FROM terms")}
    new = same = changed = 0
    for x in l:
        if not isinstance(x, dict):
            continue
        t = clean(x)
        uid = x.get("uid") if re.fullmatch(r"[0-9a-f]{32}", str(x.get("uid"))) else uuid.uuid4().hex
        if not t["shown"]:
            continue
        more = {"evidence": str(x.get("evidence") or "").strip()[:3000], "doubt": [str(y)[:300] for y in (x.get("doubt") or [])[:8]] if isinstance(x.get("doubt"), list) else []}
        if old := have.get(uid):
            if old["status"] == "new" and not old["edited"] and any(old[k] != v for k, v in {**t, **more}.items()):
                db.update("terms", old["id"], **t, **more)
                changed += 1
            else:
                same += 1
            continue
        db.insert("terms", uid=uid, status="new", **t, **more)
        new += 1
    return {"new": new, "changed": changed, "same": same}


def approve(db, seen):
    """seen: {id: digest of the text on screen}. A term whose text is another by now is left alone."""
    done, left, rows = 0, [], listed(db)
    have = {t["word"]: t["id"] for t in rows if t["status"] == "ok"}
    for t in rows:
        if t["id"] in seen:
            if t["digest"] != seen[t["id"]] or alone(t)[0] or have.get(t["word"], t["id"]) != t["id"]:
                left.append(t["shown"])
                continue
            have[t["word"]] = t["id"]
            db.update("terms", t["id"], status="ok", approved=t["digest"])
            done += 1
    return {"done": done, "left": left}


# ---------- what is published ----------
def package(db, rows=None):
    """(what is sent, how many stay here). Only approved terms whose text is still what you approved."""
    rows = listed(db) if rows is None else rows
    out = []
    for t in rows:
        if t["ok"]:
            k = t["topic"].split(".")[0]
            out.append({"id": t["uid"], "part": TOPICS[k]["part"], "topic": k, "weight": TOPICS[k]["weight"], "word": t["word"], "shown": t["shown"], "accept": t["accept"], **{c: t[c] for c in CLUES}, "source": t["source"], "credit": t["credit"]})
    out.sort(key=lambda t: t["id"])
    return {"terms": out, "hash": hashlib.sha256(json.dumps(out, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}, len(rows) - len(out)


def publish(db, url, seen):
    body, _ = package(db)
    if body["hash"] != seen:
        raise AIError("The terms changed after the preview. Look at the new preview first.")
    if len(body["terms"]) < LEAST:
        raise AIError(f"The crossword needs at least {LEAST} approved terms.")
    r = online.call("PUT", url, "/crossword", body, 120)
    if r.get("hash") != seen or r.get("terms") != len(body["terms"]):
        raise AIError("The server's answer doesn't match what was sent. Publish the terms again.")
    db.set(terms_pub={"hash": seen, "at": r["updated"], "terms": r["terms"], "version": r["version"]})
    return r


def settle(db, url, uid, key, text, ok):
    """Your word on an answer. If it is right, whoever asked gets the points, and the term here accepts it too. That is your approval of the new spelling."""
    r = online.call("POST", url, "/crossword/asks", {"term": uid, "key": key, "ok": bool(ok)})
    t = db.row("SELECT * FROM terms WHERE uid=?", uid)
    if ok and t and plain(text) not in [plain(a) for a in (t["shown"], *t["accept"])]:
        was = t["status"] == "ok" and t["approved"] == digest(t)
        t["accept"] = [*t["accept"], " ".join(text.split())[:40]]
        db.update("terms", t["id"], accept=t["accept"], **({"approved": digest(t)} if was else {}))
    return r
