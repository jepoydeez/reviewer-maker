"""Background work: reading files, making cards, downloading models."""
import json, queue, re, threading, time, traceback
from collections import Counter
from pathlib import Path
from . import ai, book, cards, cloud, doubts, equations, glyphs, hardware, maths, reader, repair, symbols, trial, updates, worth
from .db import now, source_line

LIMITS = {"ollama": (3000, 6), "gemini": (14000, 18), "openai": (14000, 18), "claude": (14000, 18), "paste": (12000, 15)}     # characters and cards per request


PAGE = repair.PAGE


def latex_marks(text):
    """The AI's transcription with every equation between dollar signs, which is what the app shows as maths."""
    text = (text or "").strip()
    text = re.sub(r"^```\w*\n?|\n?```$", "", text).strip()
    text = re.sub(r"\\\[(.+?)\\\]", lambda m: "$$" + " ".join(m.group(1).split()) + "$$", text, flags=re.S)
    text = re.sub(r"\\\((.+?)\\\)", lambda m: "$" + m.group(1).strip() + "$", text)
    text = re.sub(r"\$\$([^$]+)\$\$", one_line, text)                                   # first, because the rest works line by line
    return maths.join_lines(maths.from_latex(text))


def one_line(m):
    """An equation the AI spread over several lines, on one line, with its number behind it."""
    t = " ".join(m.group(1).split())
    t = re.sub(r"(?:\\q?quad\s*|\\[;,!]\s*)+$", "", t).strip()
    no = re.search(r"(?:\\q?quad\s*)*(?:\\text\s*\{\s*)?(\(\s*\d+(?:\.\d+)*[A-Z]?\s?[-\u2013]\s?\d+[a-z]?(?:\s*,\s*\d+[a-z]?)?\s*\))\s*\}?$", t)
    if no and no.start():
        return "$$" + re.sub(r"(?:\\q?quad\s*|\\[;,!]\s*)+$", "", t[:no.start()]).strip() + "$$ " + no.group(1)
    return "$$" + t + "$$"


def second_list(text):
    """The equations of a reply that should hold nothing else, even if the AI left out some dollar signs."""
    text = latex_marks(text)
    return equations.listed(text) or [l.strip(" -*") for l in text.split("\n") if "=" in l or "\\" in l]


def compare_readings(text, two, both_ways, lines, second=""):
    """Reasons to check a page: equations the two readings give differently, and numbers the scan reader saw that the AI left out."""
    one = equations.listed(text)
    bad = equations.disagree(two, one, text) + ([(b, a) for a, b in equations.disagree(equations.listed(text, False), two, second or "\n".join(two)) if not b] if both_ways else [])
    why = [f"Two readings of an equation differ. In the text: ${b}$. In the second reading: ${a}$." if a and b else
           f"Only one of two readings has this equation: ${a or b}$." for a, b in bad[:4]]
    if len(bad) > 4:
        why.append(f"{len(bad) - 4} more equations differ between the two readings.")
    if lost := equations.missing_numbers(lines, text):
        why.append("These numbers are in the picture but not in the AI's text: " + ", ".join(lost[:6]) + ".")
    return why


def missing_numbers(lines, text):
    """(doubts, reasons for the whole page) for numbers the scan reader saw that the AI's text lacks. If it is clear which equation the
    number belongs to, only that one is in doubt."""
    out, stay = [], []
    items = [(m.group(1) or m.group(2)) for m in doubts.SEGMENT.finditer(text)]
    for x in equations.missing_numbers(lines, text):
        l = next((l["t"] for l in lines if x in l["t"].replace(",", "")), "")
        near = max(items, key=lambda t: doubts.SequenceMatcher(None, equations.flow(l), equations.flow(t)).ratio(), default="")
        if near and doubts.SequenceMatcher(None, equations.flow(l), equations.flow(near)).ratio() > 0.6:
            out.append(doubts.doubt("equation", near, "", f"The picture has the number {x} here, and the text doesn't.", own=l))
        else:
            stay.append(x)
    return out, [doubts.NUMBERS + ": " + ", ".join(stay[:6]) + "."] if stay else []


def fit(ds, whole, text):
    """The doubts that concern the part of a page that belongs to the chosen section."""
    if whole.strip() == text.strip():
        return ds
    out, a, b = [], whole.split("\n"), text.split("\n")
    for d in ds:
        if d["tex"]:
            if d["tex"] in text:
                out.append(d)
        elif "line" in d:
            before = next((l for l in reversed(a[:d["line"] + 1]) if l.strip()), "")
            if before in b:
                out.append({**d, "line": b.index(before) + 1})
        elif d.get("rows"):
            if all(r in b for r in d["rows"]):
                out.append(d)
        elif d["alt"]:
            out.append(d)
    return doubts.number([{k: v for k, v in d.items() if k != "id"} for d in out])


WEAK = "not worth studying. "


class KeepGoing(Exception):
    """The cards were saved, but the AI cannot take more requests now."""


class Jobs:
    def __init__(self, db):
        self.db, self.q, self.list, self.n = db, queue.Queue(), {}, 0
        self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()
        self.side = queue.Queue()                       # downloads run beside other work
        threading.Thread(target=self._loop, args=(self.side,), daemon=True).start()

    def add(self, kind, title, fn, deck=None, side=False):
        with self.lock:
            self.n += 1
            j = {"id": self.n, "kind": kind, "title": title, "deck": deck, "done": 0, "total": 0, "msg": "Waiting",
                 "state": "queued", "stop": False}
            self.list[self.n] = j
        (self.side if side else self.q).put((j, fn))
        return j["id"]

    def _loop(self, q=None):
        q = q or self.q
        while True:
            j, fn = q.get()
            if j["stop"]:
                j.update(state="stopped", msg="Stopped"); continue
            j.update(state="running", msg="")
            try:
                fn(j)
                if j["state"] == "running":
                    j.update(state="stopped" if j["stop"] else "done")
            except (ai.AIError, reader.ReadError) as e:
                j.update(state="error", msg=str(e))
            except Exception as e:
                traceback.print_exc()
                with open(self.db.dir / "errors.log", "a", encoding="utf-8") as f:
                    f.write(traceback.format_exc() + "\n")
                j.update(state="error", msg=f"Something went wrong: {type(e).__name__}. Details are in errors.log.")
            self.db.checkpoint()

    def busy(self, deck=None, kind=None):
        return any(j["state"] in ("queued", "running") and (deck is None or j["deck"] == deck) and (kind is None or j["kind"] == kind)
                   for j in self.list.values())

    # ---------- reading ----------
    def read(self, source_id):
        s = self.db.row("SELECT * FROM sources WHERE id=?", source_id)
        self.db.update("sources", source_id, state="queued", error="")
        return self.add("read", s["name"], lambda j: self._read(j, source_id), s["deck"])

    def outline_file(self, sid):
        return self.db.dir / "files" / f"{sid}.outline.json"

    def outline(self, source_id):
        """Reads a book's contents and suggests sections. No page is added to the deck yet."""
        s = self.db.row("SELECT * FROM sources WHERE id=?", source_id)
        self.db.update("sources", source_id, state="outline", error="", role="book")
        return self.add("outline", s["name"], lambda j: self._outline(j, source_id), s["deck"])

    def _outline(self, j, sid):
        s = self.db.row("SELECT s.*, d.coverage FROM sources s JOIN decks d ON d.id=s.deck WHERE s.id=?", sid)
        if not s:
            return
        prog = lambda a, b, m="": j.update(done=a, total=b, msg=m or j["msg"])
        try:
            got = book.outline(s["path"], prog, lambda: j["stop"])
            if not got or j["stop"]:
                self.db.update("sources", sid, state="error", error="Reading was stopped."); return
            o, texts = got
            self.outline_file(sid).with_suffix(".text").write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
            self.suggest(sid, s["coverage"], o, texts)
            if o["scanned"] and o["matches"]:
                book.verify(s["path"], o, sorted({i for m in o["matches"] for i in m["sections"]}), prog, lambda: j["stop"])
                self.outline_file(sid).write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
            if self.db.row("SELECT id FROM sources WHERE id=?", sid):
                self.db.update("sources", sid, state="ready" if s["opts"].get("picks") else "pick")
        except reader.ReadError as e:
            self.db.update("sources", sid, state="error", error=str(e)); raise
        except Exception:
            self.db.update("sources", sid, state="error", error="The contents of this book could not be read."); raise

    def suggest(self, sid, coverage, o=None, texts=None):
        """Matches the coverage list to the book's sections again, for example after the list was changed."""
        f = self.outline_file(sid)
        o = o or json.loads(f.read_text(encoding="utf-8"))
        texts = texts or json.loads(f.with_suffix(".text").read_text(encoding="utf-8"))
        o["items"] = book.coverage_items(coverage)
        o["matches"] = book.match(o["items"], o["sections"], texts, o["front"]) if o["items"] else []
        o["matched_by"] = 2
        f.write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
        return o

    def _read(self, j, sid):
        s = self.db.row("SELECT * FROM sources WHERE id=?", sid)
        if not s:
            return
        # Pages keep their number in the database when a file is read again, so cards stay linked to them.
        old = {p["no"]: p for p in self.db.rows("SELECT id,no,status,method,reasons,doubt FROM pages WHERE source=?", sid)}
        self.db.update("sources", sid, state="reading")
        t0, reader.ocr.why = time.time(), ""
        j["msg"] = "Reading"
        prog = lambda a, b: j.update(done=a, total=b)
        how = {"skip_steps": s["opts"].get("steps", self.db.settings()["skip_steps"])}
        if s["role"] == "book":
            o = json.loads(self.outline_file(sid).read_text(encoding="utf-8"))
            only = {i for p in s["opts"].get("picks", []) for i in range(p["first"], p["last"] + 1)}
            how = {"skip_steps": False, "only": only, "names": {i: book.label(i, o["printed"]) for i in only}}
        try:
            n = steps = 0
            for p in reader.read_file(s["path"], self.db.dir / "pages", f"s{sid}", prog, lambda: j["stop"],
                                      self.db.settings()["use_office"], **how):
                if j["stop"]:
                    break
                if not self.db.row("SELECT id FROM sources WHERE id=?", sid):
                    return                                       # deleted while reading
                if s["role"] == "book":
                    p["section"] = "; ".join(dict.fromkeys(x["title"] for x in s["opts"]["picks"] if x["first"] <= p["no"] - 1 <= x["last"] and x["title"]))[:200]
                    p["text"] = self.trim(s, p["no"], p["text"])
                n += 1
                steps += p["status"] == "step"
                was = old.pop(p["no"], None)
                if not was:
                    self.db.insert("pages", source=sid, **p)
                elif was["status"] in ("fixed", "skipped"):                                    # your own corrections are kept
                    pass
                elif was["method"] == "ai":                                                    # and so is what the AI read
                    self.db.update("pages", was["id"], final=p["final"], eqs=p["eqs"], label=p["label"], section=p.get("section", ""),
                                   status="step" if p["status"] == "step" else "unclear" if was["reasons"] else "partly" if doubts.is_open(was) else "ok")
                else:
                    self.db.update("pages", was["id"], **p)
            if j["stop"]:
                self.db.update("sources", sid, state="error", error="Reading was stopped.")
            elif not n:
                raise reader.ReadError("Nothing was found in this file.")
            else:
                for p in old.values():
                    self.db.run("DELETE FROM pages WHERE id=?", p["id"])
                by = "graphics card" if reader.ocr.device == "gpu" else "processor"
                self.db.update("sources", sid, state="ready", note=f"Read in {time.time() - t0:.0f} s using the {by}." +
                               (" The graphics card failed, so the processor took over." if reader.ocr.why else ""))
        except reader.ReadError as e:
            self.db.update("sources", sid, state="error", error=str(e)); raise
        except Exception:
            self.db.update("sources", sid, state="error", error="This file could not be read."); raise

    def trim(self, s, no, text):
        """Cuts what belongs to a neighbouring section off the first and last page of each chosen range."""
        if s["role"] != "book":
            return text
        mine = [x for x in s["opts"].get("picks", []) if x["first"] <= no - 1 <= x["last"]]
        if not mine:
            return text
        start = mine[0] if all(x["first"] == no - 1 for x in mine) else None
        stop = mine[-1].get("next") if all(x["last"] == no - 1 for x in mine) else None
        return book.trim(text, start, stop, bool(s["opts"].get("problems")))

    def reread(self, deck, page_ids, route):
        return self.add("reread", f"Re-reading {len(page_ids)} page(s) with AI", lambda j: self._reread(j, page_ids, route), deck)

    def _reread(self, j, ids, route):
        known = {}
        j["total"] = len(ids)
        for k, pid in enumerate(ids):
            if j["stop"]:
                return
            p = self.db.row("SELECT * FROM pages WHERE id=?", pid)
            j.update(done=k, msg=p["label"] if p else "")
            if not p or not p["image"]:
                continue
            src = self.db.row("SELECT * FROM sources WHERE id=?", p["source"])
            text = latex_marks(self.ask(j, route, cards.READ_PROMPT, image=self.picture(src, p), json_=False))
            own = glyphs.read(src["path"], p["no"], known.setdefault(src["id"], {}))         # the PDF's own text, as one more reading
            own = own if own and doubts.Own(own).readable else None
            boxes = [b for b in p["eqs"] if b]
            footer = self.repeated(p["source"])                                       # a logo or slogan the AI was told to skip isn't missing
            sure = " ".join(l["t"] for l in p["lines"] if l["c"] >= 0.9 and not any(reader.inside(l, b) for b in boxes) and reader.squash(l["t"]) not in footer)
            sure = own.text() if own else sure
            whole = cards.labels_only(cards.EMPTY_FIGURE.sub("", cards.mend(text, sure)), " ".join(l["t"] for l in p["lines"])).strip()
            whole = maths.mark(whole, maths.vocabulary(whole), False)
            text = self.trim(src, p["no"], whole)
            why, unsure, raw = [], [], ""
            if text and not j["stop"]:
                if p["eqs"]:
                    j["msg"] = p["label"] + ", second look at its equations"
                    raw, all_of_it = self.second_look(j, route, src, p)
                two = second_list(raw) if p["eqs"] else equations.listed(whole)
                unsure = doubts.compare(whole, two, latex_marks(raw), bool(p["eqs"]) and all_of_it, own)
                if p["eqs"] and not own:
                    more, why = missing_numbers([l for l in p["lines"] if l["c"] < 1 and any(reader.inside(l, b) for b in boxes)], whole)
                    unsure = doubts.number(unsure + more)
                unsure = fit(unsure, whole, text)
            if not text:
                why.append("The AI returned no text for this page.")
            elif not sure and p["lines"] and not boxes:
                why.append("Only the AI could read this page, so there is no second reading to compare. Check it against the picture.")
            elif reader.agreement(cards.plain(sure), cards.plain(whole)) < 0.7 and not (own and reader.agreement(cards.plain(whole), cards.plain(sure)) >= 0.85):
                why.append("Two readings of this page disagree. Compare the text with the picture.")
            self.db.update("pages", pid, text=text or p["text"], method="ai", reasons=why, doubt=unsure if text else [], second=raw,
                           status="unclear" if why else "partly" if any(d["state"] == "open" for d in unsure) else "ok")
        j["done"] = len(ids)

    def repeated(self, source):
        """Lines that stand on many pages of a file, such as a footer."""
        ps = self.db.rows("SELECT lines FROM pages WHERE source=? AND status!='step'", source)
        n = Counter(k for p in ps for k in {reader.squash(l["t"]) for l in p["lines"]} if k)
        return {k for k, c in n.items() if len(ps) >= 5 and c >= max(3, 0.4 * len(ps))}

    def picture(self, src, p, box=None):
        """A sharp picture of the page (or part of it) for the AI, or the stored one if the file can't be drawn again."""
        img = None
        try:
            img = reader.draw_page(src["path"], p["no"], box)
        except Exception:
            pass
        if img is None:
            if not box:
                return self.db.dir / "pages" / p["image"]
            from PIL import Image
            with Image.open(self.db.dir / "pages" / p["image"]) as im:
                w, h = im.size
                img = im.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h))).convert("RGB")
        out = self.db.dir / "pages" / "_look.jpg"
        img.save(out, quality=95)
        return out

    def second_look(self, j, route, src, p):
        """Reads the equations a second time, from a close-up if their place is known. (the reply, True if it saw the whole page)"""
        boxes = [b for b in p["eqs"] if b]
        if boxes and len(boxes) == len(p["eqs"]):
            box = [max(0, min(b[0] for b in boxes) - .02), max(0, min(b[1] for b in boxes) - .02), min(1, max(b[2] for b in boxes) + .02), min(1, max(b[3] for b in boxes) + .02)]
        else:
            box = [0, .04, 1, .97]
        raw = self.ask(j, route, cards.EQUATION_PROMPT, image=self.picture(src, p, box), json_=False)
        return raw, reader.area(box) > 0.5

    # ---------- making cards ----------
    def ask(self, j, route, prompt, schema=None, image=None, json_=True, ctx=None):
        s = self.db.settings()
        if route in cloud.ALL:
            if not s[route + "_consent"]:                                        # the same rule as in the server, in case it was taken back meanwhile
                raise ai.AIError(f"Allow {cloud.ALL[route].name} in Settings first.", True)
            old = j["msg"]
            def wait(sec):
                j["msg"] = f"{cloud.ALL[route].name} asked the app to wait {sec} seconds"
            out = cloud.ALL[route].chat(s[route + "_model"], prompt, json_, image, lambda: j["stop"], wait, hardware.catalog().get("cloud", {}).get(route, ()))
            j["msg"] = old
            return out
        if not s["ollama_model"]:
            raise ai.AIError("Choose and download a local model in Settings first.", True)
        kv = s["speed"].get(s["ollama_model"], {}).get("kv", "f16")       # what the speed test found to work best
        return ai.ollama_chat(s["ollama_model"], prompt, schema, image, s["device"], ctx=ctx, kv=kv)[0]

    def generate(self, deck, first=(), route="", plan=None):
        """first: pages whose equations the AI should read before the cards are planned."""
        name = self.db.row("SELECT name FROM decks WHERE id=?", deck)["name"]

        def go(j):
            if first:
                j["msg"] = "Reading equations"
                self._reread(j, first, route)
            if j["stop"]:
                return
            if plan:
                plan()
            j.update(done=0, total=0)
            self._generate(j, deck)
        return self.add("generate", f"Making cards for {name}", go, deck)

    def file_pages(self, source):
        return repair.file_pages(self.db, source)

    def covers(self, pages):
        """The coverage items a book's pages were chosen for."""
        if not pages or pages[0].get("role") != "book":
            return []
        s = self.db.row("SELECT opts FROM sources WHERE id=?", pages[0]["source"])
        nos = {p["no"] - 1 for p in pages}
        return list(dict.fromkeys(t for x in s["opts"].get("picks", []) if nos & set(range(x["first"], x["last"] + 1)) for t in x.get("covers", [])))

    def batch_pages(self, b):
        """The pages of a request, with "notes": their text without lines repeated on every slide."""
        ps = [p for i in b["pages"] if (p := self.db.row("SELECT * FROM pages WHERE id=?", i))]
        tidy = {p["id"]: p for s in {p["source"] for p in ps} for p in self.file_pages(s)}
        return [tidy[p["id"]] for p in ps if p["id"] in tidy]

    def prompt(self, b):
        pages = self.batch_pages(b)
        return cards.make_prompt(pages, b["mix"], self.avoid(b), self.covers(pages))

    def avoid(self, b):
        ids = b["pages"] or [0]
        return [r["question"] for r in self.db.rows(
            f"SELECT question FROM cards WHERE page IN ({','.join('?' * len(ids))}) ORDER BY id DESC LIMIT 15", *ids)]

    def _generate(self, j, deck):
        todo = self.db.rows("SELECT * FROM batches WHERE deck=? AND status!='done' AND route!='paste' ORDER BY id", deck)
        j.update(total=len(todo), msg="Writing questions")
        # One context size for the whole job, because changing it makes Ollama load the model again.
        ctx = max((ai.context_for(len(self.prompt(b)) + 900, sum(b["mix"].values()))
                   for b in todo if b["route"] == "ollama"), default=4096)
        failed = 0
        for k, b in enumerate(todo):
            j["done"] = k
            if j["stop"]:
                return
            pages = self.batch_pages(b)
            if not pages:
                self.db.update("batches", b["id"], status="done"); continue
            log = {}
            try:
                raw = []
                for _ in range(2):
                    text = self.ask(j, b["route"], self.prompt(b), cards.SCHEMA, ctx=ctx)
                    raw = cards.parse_reply(text, "cards")
                    log["reply"] = text
                    none = re.search(r'"cards"\s*:\s*\[\s*\]', text)          # the AI may say these notes support no good card
                    if raw or none or j["stop"]:
                        break
                if not raw and none:
                    self.db.update("batches", b["id"], status="done", error="", log=json.dumps(log, ensure_ascii=False)); continue
                if not raw:
                    raise ai.AIError("The AI's reply could not be used.")
                good, dropped = self.prepare(deck, raw, b["mix"], log, pages)
                if log.get("weak") and not j["stop"]:                       # one more try for the cards nobody would ask in an exam
                    have = Counter(c["type"] for c in good)
                    more = {t: n - have[t] for t, n in b["mix"].items() if n > have[t]}
                    if more:
                        j["msg"] = "Replacing weak questions"
                        try:
                            text = self.ask(j, b["route"], cards.make_prompt(pages, more, self.avoid(b) + [c["question"] for c in good], self.covers(pages), log["weak"]), cards.SCHEMA, ctx=ctx)
                            log["reply_again"] = text
                            extra, lost = self.prepare(deck, cards.parse_reply(text, "cards"), more, log, pages, good)
                            good, dropped = good + extra, dropped + lost
                        except ai.AIError as e:
                            if e.fatal:
                                raise
                        j["msg"] = "Writing questions"
                log["asked"] = [[c["type"], c["question"]] for c in good]      # the order of the second check's answers
                stop_after = None
                if b["check2"] and good:
                    j["msg"] = "Checking answers"
                    try:
                        seconds = self.blind_check(j, b["route"], pages, good, ctx, log)
                    except ai.AIError as e:          # keep the cards already written
                        seconds = ["The second check did not run."] * len(good)
                        stop_after = e if e.fatal else None
                    for c, why in zip(good, seconds):
                        c["second"] = why
                    j["msg"] = "Writing questions"
                self.save(deck, good, pages)
                self.db.update("batches", b["id"], status="done", made=len(good), dropped=dropped, error="", log=json.dumps(log, ensure_ascii=False))
                if stop_after:
                    j["msg"] = str(stop_after)
                    if k + 1 < len(todo):
                        raise KeepGoing(str(stop_after))
            except KeepGoing as e:
                raise ai.AIError(str(e), True)
            except ai.AIError as e:
                self.db.update("batches", b["id"], status="failed", error=str(e), log=json.dumps(log, ensure_ascii=False))
                if e.fatal:
                    raise
                failed += 1
        j["done"] = len(todo)
        if failed:
            j.update(state="error", msg=f"{failed} of {len(todo)} parts failed. Press Continue to try them again.")

    def blind_check(self, j, route, pages, good, ctx, log):
        """Answers every question again without seeing the card's answer. Questions left unanswered get a second, shorter try."""
        text = self.ask(j, route, cards.check_prompt(pages, good), cards.CHECK_SCHEMA, ctx=ctx)
        log["check"] = text
        out = cards.second_check(good, cards.parse_reply(text, "answers"))
        left = [i for i, w in enumerate(out) if w == cards.UNSETTLED]
        if left and not j["stop"]:
            some = [good[i] for i in left]
            ids = {cards.judge(dict(c), pages)[0] for c in some}
            text = self.ask(j, route, cards.check_prompt([p for p in pages if p["id"] in ids], some), cards.CHECK_SCHEMA, ctx=ctx)
            log["check_again"] = text
            for i, w in zip(left, cards.second_check(some, cards.parse_reply(text, "answers"))):
                out[i] = w
        return out

    def prepare(self, deck, raw, mix, log=None, pages=(), more=()):
        """more: cards of the same request that aren't saved yet."""
        old = self.db.rows("SELECT type,question,answer FROM cards WHERE deck=?", deck) + list(more)
        good, left_out, vocab = [], [], cards.words_of(pages)
        for r in raw:
            c, why = cards.clean(r, [t for t, n in mix.items() if n], vocab)
            if c:
                c["page"] = cards.page_index(c["page"], pages)
            if c and cards.is_repeat(c, old):
                why = "repeats another card"
            elif c and pages and (w := worth.weak(c, cards.home(c, pages), pages)):
                why = WEAK + w
            if why:
                left_out.append(f"{why}: {str(r.get('question'))[:120]}")
                if log is not None and (why.startswith(WEAK) or why == "has no real answer"):
                    log.setdefault("weak", []).append((str(r.get("question"))[:140], why.replace(WEAK, "")))
                continue
            if sum(g["type"] == c["type"] for g in good) < mix[c["type"]]:      # ignore extras beyond what was asked
                old.append(c); good.append(c)
        if log is not None:
            log["left_out"] = log.get("left_out", []) + left_out
        return good, len(left_out)

    def save(self, deck, good, pages):
        if not self.db.row("SELECT id FROM decks WHERE id=?", deck):
            return 0
        flagged, near = 0, {}
        notes = symbols.Notes(self.db.deck_pages(deck)) if good else None
        for c in good:
            src = pages[0]["source"]
            near.setdefault(src, self.file_pages(src))
            pid, why = cards.judge(c, pages, near[src])
            if c.get("second") and not (c["proven"] and "second check" in c["second"].lower() and "did not run" not in c["second"]):
                why.append(c["second"])
            p = self.db.row(PAGE, pid)
            repair.real_page(c, p)
            note, more = notes.for_card(c, p)
            why += more
            flagged += bool(why)
            why = [maths.mark(w, None, False) for w in why]
            row = {k: c[k] for k in ("type", "question", "choices", "answer", "accept", "correction", "explanation", "evidence", "topic", "difficulty")}
            self.db.insert("cards", deck=deck, page=pid, reasons=why, status="flagged" if why else "ok", created=now(),
                           src=source_line(p["source_name"], p["label"], p["section"]), note=note, **row)
        return flagged

    def recheck(self, deck, confirmed=False):
        """Runs the checks that need no AI on cards made earlier. Cards you edited keep your words and stay in Study."""
        return repair.check(self.db, deck, confirmed)

    # ---------- models ----------
    def _download(self, j, tag):
        if not ai.ollama_start():
            raise ai.AIError("Ollama is not installed yet.", True)
        j["msg"] = "Downloading"
        def prog(a, b, m):
            j.update(done=a, total=b, msg="Downloading") if b else j.update(msg=m.capitalize() if m else j["msg"])
        ok = ai.ollama_pull(tag, prog, lambda: j["stop"])
        j.update(done=0, total=0)
        return ok

    def pull(self, tag):
        """Downloads a model. The first one is used right away. Later ones are compared with the one in use, and you choose."""
        def go(j):
            if not self._download(j, tag):
                return
            using = self.db.settings()["ollama_model"]
            if not using or using == tag:
                self.db.set(ollama_model=tag)
            j["msg"] = "Testing speed"
            self._speed(tag)
            if using and using != tag:
                self._compare(j, tag, using)
            j["msg"] = "Ready" if not using or using == tag else "Ready. See Settings for how it compares."
        return self.add("pull", tag, go, side=True)

    def digest(self, tag):
        return next((m["digest"] for m in ai.ollama_models() if m["tag"] == tag), "")

    def result(self, tag, digest=None):
        """The trial of the version of a model that is on this computer, or None."""
        return self.db.settings()["trials"].get(trial.key(tag, digest or self.digest(tag)))

    def _try(self, j, tag):
        """Runs the sample test unless this very version was tested before."""
        k = trial.key(tag, self.digest(tag))
        if k in self.db.settings()["trials"]:
            return self.db.settings()["trials"][k]
        s = self.db.settings()
        kv = s["speed"].get(tag, {}).get("kv", "f16")
        ask = lambda m, prompt, schema, image: ai.ollama_chat(m, prompt, schema, image, s["device"], kv=kv)[0]
        r = trial.run(tag, ask, lambda a, b, m: j.update(done=a, total=b, msg=f"{m} with {tag}"), lambda: j["stop"])
        j.update(done=0, total=0)
        if r:
            r["tag"] = tag
            t = self.db.settings()["trials"]
            self.db.set(trials=dict([*t.items(), (k, r)][-20:]))
        return r

    def _compare(self, j, new, old):
        a = self._try(j, old)
        return trial.compare(self._try(j, new), a) if a else ""

    def compare(self, tag):
        def go(j):
            using = self.db.settings()["ollama_model"]
            if not ai.ollama_start():
                raise ai.AIError("Ollama is not installed yet.", True)
            self._compare(j, tag, using) if tag != using else self._try(j, tag)
            j["msg"] = "Sample test finished"
        return self.add("trial", f"Testing {tag}", go, side=True)

    def renew(self, tag):
        """Updates a model to the version Ollama publishes now. The old version is kept until the new one has done at least as well on
        the sample pages, and comes back by itself if it did worse."""
        def go(j):
            if not ai.ollama_start():
                raise ai.AIError("Ollama is not installed yet.", True)
            self.mend_updates()
            before, kept = self._try(j, tag), ai.KEPT + tag.replace("/", "--")
            if j["stop"]:
                return
            if not before:
                raise ai.AIError("The current model could not be tested, so nothing was changed.")
            ai.ollama_copy(tag, kept)
            back = True
            try:
                if not self._download(j, tag):
                    return
                ai.stop_own()                                                     # so the new version is loaded, and not the one still in memory
                j["msg"] = "Testing speed"
                self._speed(tag)
                after = self._try(j, tag)
                back = not after or trial.compare(after, before) == "worse"
            finally:
                ai.stop_own()
                if back:
                    ai.ollama_copy(kept, tag)                                      # if this fails, the old version stays under its other name
                ai.ollama_delete(kept)
            u = self.db.settings()["updates"]
            new = u.get("models", {}).pop(tag, None)
            self.db.set(updates=u)
            if back and not j["stop"]:
                self.db.set(dismissed=[*self.db.settings()["dismissed"], (new or {}).get("digest", tag)][-50:])
                j["msg"] = "The new version did worse on the sample pages, so the old one is back"
            elif not back:
                j["msg"] = "Updated. It did at least as well on the sample pages."
        return self.add("renew", f"Updating {tag}", go, side=True)

    def mend_updates(self):
        """Puts back the old version of a model whose update was cut off."""
        for name, kept in ai.ollama_kept().items():
            ai.ollama_copy(kept, name.replace("--", "/"))
            ai.ollama_delete(kept)

    # ---------- updates ----------
    def check(self, version, hw):
        """Looks for updates. It downloads nothing."""
        def go(j):
            s = self.db.settings()
            if ai.ollama_version() and not self.busy(kind="renew"):
                self.mend_updates()
            have = ai.ollama_models() if ai.ollama_version() else []
            advice = lambda: hardware.better(hardware.recommend(hw(), s["vram_limit"], s["device"], {m["tag"] for m in have}, s["speed"]), s["ollama_model"])
            r = updates.check(self.db, version, have, s["ollama_model"], advice)
            for who, p in cloud.ALL.items():                                      # a key that stopped working is better found now than in the middle of a deck
                if s[who + "_consent"] and cloud.get_key(who):
                    try:
                        p.models(fresh=True)
                    except ai.AIError:
                        pass
            if r["problem"] and not j.get("quiet"):
                raise ai.AIError(r["problem"])
            j["msg"] = "Up to date" if not (r["app"] or r["models"] or r["suggest"]) else "There is something new"
        return self.add("check", "Checking for updates", go, side=True)

    def update_app(self, info, quit_app):
        def go(j):
            j["msg"] = "Downloading"
            f = updates.download(info, self.db.dir / "updates", lambda a, b: j.update(done=a, total=b), lambda: j["stop"])
            if not f:
                return
            if self.others_busy(j):
                raise ai.AIError("Something else is still running. Update when it has finished.")
            j["msg"] = "Saving a copy of your data"
            self.db.backup()
            self.db.checkpoint()
            j["msg"] = "Closing to install"
            updates.install(f)
            quit_app()
        return self.add("update", f"Reviewer Maker {info['version']}", go, side=True)

    def others_busy(self, me):
        return any(j["state"] in ("queued", "running") and j is not me for j in self.list.values())

    def speed(self, tag):
        def go(j):
            j["msg"] = "Testing speed"
            self._speed(tag)
            j["msg"] = "Speed test finished"
        return self.add("speed", tag, go, side=True)

    def test_ocr(self):
        """Tries the graphics card for reading scans, and only switches to it if it works and is faster."""
        def go(j):
            j["msg"] = "Testing on the graphics card"
            r = reader.ocr.test_card()
            reader.ocr.device = "gpu" if r["ok"] else "cpu"
            self.db.set(ocr=reader.ocr.device, ocr_test=r)
            if not r["ok"]:
                raise reader.ReadError(r["why"] + " Scans will be read with the processor.")
            j["msg"] = "The graphics card will read scans"
        return self.add("ocr", "Reading scans on the graphics card", go)

    def _speed(self, tag):
        s = self.db.settings()
        sp = dict(s["speed"]); sp[tag] = ai.speed_test(tag, s["device"])
        self.db.set(speed=sp)
