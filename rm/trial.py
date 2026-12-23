"""Tries a local model on sample pages with known answers, so a new one can be compared with the one in use before anything is switched.
The pages, questions and answers were written for this test. They are about several subjects and none of them comes from your decks."""
import hashlib, json, time
from collections import Counter
from pathlib import Path
from . import ai, cards, equations, worth

FOLDER = Path(__file__).parent / "samples"
VERSION = 1                             # raise this when the samples change, so old results aren't compared with new ones


def samples():
    return json.loads((FOLDER / "samples.json").read_text(encoding="utf-8"))


def run(model, ask, progress=lambda a, b, m: None, cancelled=lambda: False):
    """ask(model, prompt, schema, image) gives the reply. Returns the points for reading, answering and writing, or None if stopped."""
    from .jobs import latex_marks
    s = samples()
    pages = [{"id": i + 1, "no": i + 1, "source": 1, "label": f"Page {i + 1}", "status": "ok", "method": "text", "source_name": "Sample", "section": "", **p} for i, p in enumerate(s["pages"])]
    steps, done, out = len(s["pictures"]) + 1 + len(s["write"]), 0, {"version": VERSION, "wrong": []}
    t0 = time.time()

    def step(msg):
        nonlocal done
        progress(done, steps, msg)
        done += 1
    # reading equations off a picture
    right = total = 0
    for p in s["pictures"]:
        if cancelled():
            return None
        step("Reading a sample page")
        text = latex_marks(ask(model, cards.READ_PROMPT, None, FOLDER / p["file"]))
        got = equations.listed(text)
        for e in p["equations"]:
            total += 1
            if any(equations.agree(e, g) for g in got):
                right += 1
            else:
                out["wrong"].append(f"Read wrongly: ${e}$")
    out["read"] = [right, total]
    # answering questions with known answers
    if cancelled():
        return None
    step("Answering sample questions")
    qs = [{"accept": [], "choices": [], "correction": "", **q} for q in s["questions"]]
    reply = ask(model, cards.check_prompt(pages, qs), cards.CHECK_SCHEMA, None)
    said = cards.second_check(qs, cards.parse_reply(reply, "answers"))
    out["answer"] = [sum(not x for x in said), len(qs)]
    out["wrong"] += [f"Answered wrongly: {q['question'][:110]}" for q, x in zip(qs, said) if x]
    # writing cards that pass the app's own checks
    good = asked = 0
    for w in s["write"]:
        if cancelled():
            return None
        step("Writing sample cards")
        ps = [p for p in pages if p["id"] in w["pages"]]
        raw = cards.parse_reply(ask(model, cards.make_prompt(ps, w["mix"]), cards.SCHEMA, None), "cards")
        asked += sum(w["mix"].values())
        have, old = Counter(), []
        for r in raw:
            c, why = cards.clean(r, list(w["mix"]), cards.words_of(ps))
            if not c or have[c["type"]] >= w["mix"][c["type"]] or cards.is_repeat(c, old):
                continue
            c["page"] = cards.page_index(c["page"], ps)
            have[c["type"]] += 1
            old.append(c)
            if not worth.weak(c, cards.home(c, ps), ps) and not cards.judge(c, ps, ps)[1]:
                good += 1
    out["write"] = [good, asked]
    out["secs"] = round(time.time() - t0)
    return out


def score(r):
    """One number from 0 to 1. Reading and answering count more, because a misread equation or a wrong answer ends up on a card."""
    part = lambda k: r[k][0] / max(1, r[k][1])
    return 0.4 * part("read") + 0.35 * part("answer") + 0.25 * part("write")


def compare(new, old):
    """"better", "same" or "worse". One question more or less is luck, so small differences count as the same."""
    if not new or not old:
        return ""
    part = lambda r, k: r[k][0] / max(1, r[k][1])
    d = score(new) - score(old)
    drop = max(part(old, k) - part(new, k) for k in ("read", "answer"))
    return "worse" if d < -0.04 or drop > 0.13 else "better" if d > 0.04 else "same"


def key(tag, digest):
    return hashlib.sha256(f"{VERSION} {tag} {digest}".encode()).hexdigest()[:16]
