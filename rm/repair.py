"""Runs the current checks on cards that already exist: when the app is updated, and from "Check cards again"."""
import json, re
from difflib import SequenceMatcher
from . import cards, checks, doubts, equations, glyphs, maths, symbols, worth
from .text import norm

TEXTS = ("question", "choices", "answer", "accept", "correction", "explanation", "evidence")
PAGE = "SELECT p.*, s.name AS source_name, s.role AS role FROM pages p JOIN sources s ON s.id=p.source WHERE p.id=?"
SECOND = re.compile(r'^A second check answered "(.*)" instead\.$', re.S)
KEEP = ("You flagged this", "The AI was not sure", "The second check did not run", "A second check")          # what only a person or an AI can take back


def file_pages(db, source):
    """The pages of a file that cards can be made from, without build-up slides."""
    return cards.tidy(db.rows("SELECT p.*, s.role AS role FROM pages p JOIN sources s ON s.id=p.source WHERE p.source=? AND p.status!='step' ORDER BY p.no", source))


def real_page(c, p):
    """Replaces page numbers that belonged to the AI's request by where the page really is."""
    n = cards.page_number(p)
    for k in ("question", "explanation"):
        c[k] = checks.right_page_numbers(c.get(k), n, checks.short_name(p["source_name"]), p["text"])


def second_answers(db, deck):
    """Everything second checks answered in this deck, because a card's reason only holds the first 80 characters."""
    out = []
    for b in db.rows("SELECT log FROM batches WHERE deck=?", deck):
        try:
            log = json.loads(b["log"] or "{}")
        except ValueError:
            continue
        for k in ("check", "check_again"):
            out += [str(a.get("answer", "")) for a in cards.parse_reply(log.get(k, ""), "answers")]
    return out


def replay(db, deck):
    """{card id: what the second check says about it}, worked out again from the answers saved with each request. A wrong-sign
    answer that an older version took for the right one is found this way, without asking the AI again."""
    out = {}
    have = db.rows("SELECT * FROM cards WHERE deck=?", deck)
    for b in db.rows("SELECT mix,log,made FROM batches WHERE deck=? AND status='done'", deck):
        try:
            log = json.loads(b["log"] or "{}")
        except ValueError:
            continue
        if not log.get("reply") or not log.get("check"):
            continue
        if log.get("asked"):
            kept = [{"type": t, "question": q} for t, q in log["asked"]]
            raw = []
        else:
            raw, kept = cards.parse_reply(log["reply"], "cards"), []
        gone = {x.split(": ", 1)[-1] for x in log.get("left_out", [])}
        for r in raw:
            t = str(r.get("type") or "").lower()
            if str(r.get("question"))[:120] not in gone and sum(str(k.get("type")).lower() == t for k in kept) < b["mix"].get(t, 0):
                kept.append(r)
        if len(kept) != b["made"]:
            continue                                                    # can't tell which answer belongs to which card
        mine = []
        for r in kept:
            q = plain_question(r.get("question"))
            hits = [c for c in have if c["type"] == str(r.get("type")).lower() and c["resolved"] != "edited" and SequenceMatcher(None, q, plain_question(c["question"]), autojunk=False).ratio() > 0.9]
            mine.append(max(hits, key=lambda c: SequenceMatcher(None, q, plain_question(c["question"]), autojunk=False).ratio(), default=None))
        said = {}
        for a in cards.parse_reply(log["check"], "answers"):
            said[str(a.get("n"))] = a
        blank = lambda a, r: not str((a or {}).get("answer", "")).strip() or norm(str(a["answer"])) in ("unknown", "not stated")
        left = [i for i in range(len(kept)) if blank(said.get(str(i + 1)), kept[i])]
        again = {str(a.get("n")): a for a in cards.parse_reply(log.get("check_again", ""), "answers")}
        if left and len(again) == len(left):
            for k, i in enumerate(left):
                if str(k + 1) in again:
                    said[str(i + 1)] = again[str(k + 1)]
        for i, c in enumerate(mine):
            a = said.get(str(i + 1))
            if c and a and not blank(a, None):
                out[c["id"]] = cards.second_check([c], [{**a, "n": 1}])[0]
    return out


def plain_question(q):
    return " ".join(re.sub(r"\b[Pp]age \d+( of [^,.?]*)?", "page", maths.mark(str(q or ""))).split())


def still_stands(reason, c, answers):
    """Does an AI's or a person's reason still count, now that the app compares equations by meaning?"""
    if not reason.startswith(KEEP):
        return False
    if not reason.startswith("A second check"):
        return True
    if c.get("proven"):
        return False
    m = SECOND.match(reason)
    if m and c["type"] in ("mc", "id"):
        said = m.group(1)
        full = [a for a in answers if len(said) >= 80 and a.startswith(said)]
        said = full[0] if len(set(full)) == 1 else said
        if len(said) == 80 and not full:
            return True
        return cards.second_check([c], [{"n": 1, "answer": said, "also": []}])[0] != ""
    return True


def check(db, deck, confirmed=False):
    """Writes the maths of every card as maths and runs the checks that need no AI. Scores are never touched. Cards you
    edited keep your words, and flags you resolved stay resolved (unless confirmed is set, for the ones you only confirmed).
    Returns {"found": newly flagged, "cleared": flags that no longer apply, "shown": cards whose equations now display}."""
    near, seen, count, writes = {}, [], {"found": 0, "cleared": 0, "shown": 0, "aside": 0}, []
    notes, answers, second = symbols.Notes(db.deck_pages(deck)), None, replay(db, deck)
    for c in db.rows("SELECT * FROM cards WHERE deck=? ORDER BY id", deck):
        p = db.row(PAGE, c["page"]) if c["page"] else None
        vocab = cards.words_of([p]) if p else None
        new = {}
        old = {k: c[k] for k in TEXTS}
        again = c["status"] in ("ok", "flagged") or confirmed and c["resolved"] == "confirmed"
        d = None
        if p and c["status"] in ("ok", "flagged") and not c["aside"] and not c["keep"]:
            near.setdefault(p["source"], file_pages(db, p["source"]))
            if w := worth.weak(c, p, near[p["source"]]):
                new["aside"] = w; count["aside"] += 1
        if c["aside"] or new.get("aside"):                               # out of Study already, so it waits as it is
            again = False
        if again and p:
            d, why = cards.clean({**c, "page": 1}, list(cards.TYPES), vocab)
        if d:
            real_page(d, p)
            near.setdefault(p["source"], file_pages(db, p["source"]))
            why = cards.judge(d, [p], near[p["source"]])[1]
            if cards.is_repeat(d, seen):
                why.append("Another card already asks this.")
            note, more = notes.for_card(d, p)
            why += more
            if note != c["note"]:
                new["note"] = note
            text = {k: d[k] for k in TEXTS}
        else:
            text = maths.mark_card({"type": c["type"], **{k: old[k] for k in TEXTS}}, vocab)
            if p and c["resolved"] != "edited":
                real_page(text, p)
            text = {k: text[k] for k in TEXTS}
            why = [f"This card {why if why.startswith('asks') else 'has a problem: ' + why}."] if again and p else list(c["reasons"]) if c["status"] == "flagged" else []
        if again and (p or c["status"] == "flagged"):
            if answers is None:
                answers = second_answers(db, deck)
            if d or p:
                kept = [w for w in c["reasons"] if still_stands(w, d or c, answers)] * (c["status"] != "ok")
                if c["id"] in second:                                  # the saved answer decides, not the reason an older version wrote
                    kept = [w for w in kept if not w.startswith("A second check")]
                    if second[c["id"]] and second[c["id"]] != cards.UNSETTLED and not (d or c).get("proven"):
                        kept.append(second[c["id"]])
                why = kept + why
            why = [maths.mark(w, vocab, False) for w in dict.fromkeys(why)]
            if why and c["status"] != "flagged":
                new.update(status="flagged", resolved="", reasons=why); count["found"] += 1
            elif why and why != c["reasons"]:
                new["reasons"] = why
            elif not why and c["status"] == "flagged":
                new.update(status="ok", reasons=[]); count["cleared"] += 1
        new.update({k: v for k, v in text.items() if v != old[k]})
        count["shown"] += any(k in new for k in TEXTS)
        if new:
            writes.append((c["id"], new))
        if not (c["aside"] or new.get("aside")):
            seen.append({**c, **text})
    with db.lock:                                                  # all or nothing, so closing the app halfway leaves the old cards
        try:
            for id, new in writes:
                new = db._enc(new)
                db.con.execute(f"UPDATE cards SET {','.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), id))
            db.con.commit()
        except Exception:
            db.con.rollback()
            raise
    return count


def pages(db):
    """After an update: looks again at every page an AI read, with what this version knows. A page that was blocked by one difference
    is opened up again, except for the parts that still aren't certain."""
    known, count = {}, {"open": 0, "parts": 0}
    for p in db.rows("SELECT p.*, s.path, s.role FROM pages p JOIN sources s ON s.id=p.source WHERE p.status IN ('ok','unclear') ORDER BY p.source, p.no"):
        try:
            try:
                own = glyphs.read(p["path"], p["no"], known.setdefault(p["source"], {}))
            except Exception:                                                              # the copy of the file is gone
                own = None
            if p["method"] != "ai":
                if own and own.lost and p["method"] in ("text", "mixed"):
                    body, mark, rest = re.match(r"(.*?)(\n\[(?:Text inside pictures|Equations the app can't read reliably)\]\n|\Z)(.*)", p["text"], re.S).groups()
                    new = own.text().strip()
                    if body.count(equations.LOST) < new.count(equations.LOST):
                        from .reader import layout
                        new = layout(equations.readable(new), glyphs.lines(own)).strip()
                        if p["role"] == "book" and len(new) > 1.3 * len(body):                    # only a part of the page belongs to the section
                            continue
                        db.update("pages", p["id"], text=new + mark + rest, eqs=p["eqs"] or [[]] * equations.in_text(new))
                continue
            text, ds, stay = doubts.again(p["text"], p["reasons"], own, p["lines"], p["role"] == "book")
        except Exception:
            import traceback
            traceback.print_exc()
            continue                                                                   # this page stays as it was
        status = "unclear" if stay else "partly" if any(d["state"] == "open" for d in ds) else "ok"
        new = {k: v for k, v in dict(text=text, doubt=ds, reasons=stay, status=status).items() if v != p[k]}
        if own and p["lines"] and all(l["c"] == 1 for l in p["lines"]):
            new["lines"] = glyphs.lines(own)                                           # boxes that also fit on a cropped page
        if new:
            db.update("pages", p["id"], **new)
        if p["status"] == "unclear" and status != "unclear":
            count["open"] += 1; count["parts"] += status == "partly"
    db.set(pages_news=count)
    return count


def upgrade(db):
    """After an update: repairs the cards of every deck, and leaves a note that says what changed."""
    total = {"found": 0, "cleared": 0, "shown": 0, "aside": 0}
    for d in db.rows("SELECT id FROM decks"):
        for k, n in check(db, d["id"]).items():
            total[k] += n
    one = lambda n, w, a, b: f"{n} {w}{'' if n == 1 else 's'} {a if n == 1 else b}"
    pg = db.settings()["pages_news"] or {}
    say = []
    if pg.get("open"):
        some = pg["parts"]
        say.append(one(pg["open"], "page", "that was", "that were") + " blocked can be used now." +
                   (f" {some} of them still {'has' if some == 1 else 'have'} a part that isn't certain. No card is made from those parts until you settle them in Flags." if some else ""))
    if total["aside"]:
        say.append(one(total["aside"], "card", "only asks what one worked example says, or gives its answer away. It is", "only ask what one worked example says, or give their answer away. They are") +
                   " out of Study, under Set aside, where you can put them back or delete them.")
    if total["found"]:
        say.append(one(total["found"], "card", "failed the new checks and is in Flags.", "failed the new checks and are in Flags."))
    if total["cleared"]:
        say.append(one(total["cleared"], "card", "had a flag that no longer applies, and is back in Study.", "had a flag that no longer applies, and are back in Study."))
    if total["shown"]:
        say.append(one(total["shown"], "card", "was tidied.", "were tidied."))
    if say:
        db.set(news="Reviewer Maker 1.6 looked at your decks again.\n" + "\n".join(say) + "\nA copy of your data from before the update is in the backups folder.")
    return total
