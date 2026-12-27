"""The app's own small web server. It only answers this computer, and only with the secret token."""
import json, os, re, secrets, subprocess, sys, threading, time, webbrowser
from pathlib import Path
from flask import Flask, abort, jsonify, request, send_from_directory
from . import __version__
from . import ai, cards, cloud, doubts, feedback, gpu, hardware, launch, maths, online, pace, report, terms, trial, updates
from .db import DB, now
from .jobs import Jobs, LIMITS
from .reader import PDFIUM, SUPPORTED, draw_page, ocr

STATIC = Path(__file__).parent / "static"
VERSION = __version__
UPDATED = "Reviewer Maker was updated to version"
BOOK_PAGES = 200            # a PDF longer than this is treated as a book, so nobody reads 900 pages by accident


def make_app(folder=None):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 600 * 2**20
    db = DB(folder)
    jobs = Jobs(db)
    token = secrets.token_urlsafe(24)
    app.token, app.db, app.jobs, app.last_seen = token, db, jobs, now()
    cache = {}
    app.quit = lambda: None                      # app.py sets this
    app.pick_folder = None                       # and this, when the app has its own window
    hardware.DOWNLOADED = db.dir / "models.json"

    def key_problem(who, text):
        """Remembers that a key stopped working, so the app can say it before the next deck."""
        now_ = db.settings()["key_problem"]
        if now_.get(who, "") != text:
            db.set(key_problem={**{k: v for k, v in now_.items() if k != who}, **({who: text} if text else {})})
    cloud.problem = key_problem

    def parts():
        if "hw" not in cache:
            cache["hw"] = hardware.scan()
        return cache["hw"]
    ai.PID_FILE = db.dir / "ollama.pid"
    ai.clear_leftover()
    ocr.device = "gpu" if db.settings()["ocr"] == "gpu" and ocr.card_ready() else "cpu"

    @app.before_request
    def guard():
        app.last_seen = now()
        if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
            abort(403)
        if request.path == "/favicon.ico":
            return "", 204
        if request.path.startswith("/static/"):
            return
        # The cookie only opens the first page again, so refreshing the window works. Everything else needs the token.
        again = request.cookies.get("again") if request.path == "/" else None
        if not secrets.compare_digest((request.headers.get("X-Token") or request.args.get("k") or again or "").encode(), token.encode()):
            abort(403)

    @app.after_request
    def headers(r):
        r.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                                "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        r.headers["Referrer-Policy"] = "no-referrer"
        if not request.path.startswith("/static/katex"):
            r.headers["Cache-Control"] = "no-store"
        return r

    def bad(msg, code=400):
        r = jsonify(error=msg); r.status_code = code
        return r

    app.register_error_handler(413, lambda e: bad("That file is too large (over 600 MB)."))
    app.register_error_handler(ai.AIError, lambda e: bad(str(e)))

    def deck_or_404(id):
        return db.row("SELECT * FROM decks WHERE id=?", id) or abort(404)

    def allow(route, deck):
        """Nothing leaves this computer without consent, and never for a private deck."""
        s = db.settings()
        if route in cloud.ALL:
            name = cloud.ALL[route].name
            if deck["local_only"]:
                return f"This deck is set to stay on this computer, so it can't use {name}."
            if not s[route + "_consent"]:
                return f"Allow {name} in Settings first."
            if not cloud.get_key(route):
                return f"Add your {name} API key in Settings first."
        elif route == "ollama":
            if not s["ollama_model"]:
                return "Choose and download a local model in Settings first."
        elif route == "paste":
            if deck["local_only"]:
                return "This deck is set to stay on this computer, so it can't use copy and paste."
        else:
            return "Choose an AI first."

    # ---------- pages of the app ----------
    @app.get("/")
    def index():
        r = app.make_response((STATIC / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", token))
        r.set_cookie("again", token, httponly=True, samesite="Strict")
        return r

    @app.get("/static/<path:p>")
    def static_files(p):
        return send_from_directory(STATIC, p, mimetype="text/javascript" if p.endswith(".js") else None)     # some programs change what Windows says a .js file is

    @app.get("/page-image/<name>")
    def page_image(name):
        return send_from_directory(db.dir / "pages", name)

    @app.get("/book-page/<int:id>/<int:i>")
    def book_page(id, i):
        """A page of a book, drawn when it is looked at, so a choice can be checked before anything is added."""
        import io
        from flask import send_file
        s = db.row("SELECT * FROM sources WHERE id=?", id) or abort(404)
        try:
            img = draw_page(s["path"], i + 1, side=1300)
        except Exception:
            img = None
        if img is None:
            abort(404)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=80)
        out.seek(0)
        return send_file(out, "image/jpeg")

    # ---------- state ----------
    @app.get("/api/state")
    def state():
        decks = db.rows("""SELECT d.*,
            (SELECT COUNT(*) FROM cards c WHERE c.deck=d.id) AS cards,
            (SELECT COUNT(*) FROM cards c WHERE c.deck=d.id AND c.status!='flagged' AND c.aside='') AS ready,
            (SELECT COUNT(*) FROM cards c WHERE c.deck=d.id AND c.status='flagged' AND c.aside='') +
            (SELECT COUNT(*) FROM pages p JOIN sources s ON s.id=p.source WHERE s.deck=d.id AND p.status IN ('unclear','partly')) AS flags
            FROM decks d ORDER BY d.created DESC""")
        s = db.settings()
        js = sorted((j for j in jobs.list.values() if not j.get("quiet")), key=lambda j: -j["id"])[:30]
        return jsonify(decks=decks, jobs=[{k: v for k, v in j.items() if k != "stop"} for j in js], settings={**db.settings(), "feedback": {k: v for k, v in db.settings()["feedback"].items() if k in ("new", "errors")}}, usage=feedback.meter(db.settings()["usage"]),
                       ready=[k for k in cloud.ALL if s[k + "_consent"] and cloud.has_key(k)])

    @app.post("/api/jobs/<int:id>/stop")
    def stop(id):
        if id in jobs.list:
            jobs.list[id]["stop"] = True
            jobs.list[id]["msg"] = "Stopping after the current step"
        return jsonify(ok=True)

    # ---------- decks ----------
    @app.post("/api/decks")
    def new_deck():
        name = (request.json.get("name") or "").strip()[:80]
        if not name:
            return bad("Give the deck a name.")
        return jsonify(id=db.insert("decks", name=name, local_only=int(bool(request.json.get("local_only"))), created=now()))

    @app.patch("/api/decks/<int:id>")
    def edit_deck(id):
        deck_or_404(id)
        d = request.json
        if d.get("name", "").strip():
            db.update("decks", id, name=d["name"].strip()[:80])
        if "coverage" in d:
            db.update("decks", id, coverage=str(d["coverage"] or "")[:20000])
        if "local_only" in d:
            db.update("decks", id, local_only=int(bool(d["local_only"])))
        return jsonify(ok=True)

    def forget_files(sources):
        for s in sources:
            for p in db.rows("SELECT image FROM pages WHERE source=?", s["id"]):
                if p["image"]:
                    (db.dir / "pages" / p["image"]).unlink(missing_ok=True)
            if s["path"]:
                Path(s["path"]).unlink(missing_ok=True)
            for f in (jobs.outline_file(s["id"]), jobs.outline_file(s["id"]).with_suffix(".text")):
                f.unlink(missing_ok=True)

    @app.delete("/api/decks/<int:id>")
    def del_deck(id):
        deck_or_404(id)
        if jobs.busy(id):
            return bad("This deck is still being worked on. Stop that first.")
        forget_files(db.rows("SELECT * FROM sources WHERE deck=?", id))
        db.run("DELETE FROM decks WHERE id=?", id)
        return jsonify(ok=True)

    @app.get("/api/decks/<int:id>")
    def deck(id):
        d = deck_or_404(id)
        pages = db.deck_pages(id)
        for p in pages:
            p["chars"] = len(p["text"])
        cs = db.rows("SELECT * FROM cards WHERE deck=? ORDER BY id", id)
        used = {c["page"] for c in cs}
        for p in pages:
            p["used"] = p["id"] in used
        for c in cs:
            c["time"] = pace.times(c)
        own, n = pace.own_speed(db.rows("SELECT * FROM answers ORDER BY id DESC LIMIT 400"))
        d["online"] = online.status(db, d)
        return jsonify(deck=d, pace={"own": own, "n": n, "needed": pace.NEEDED, "paces": pace.PACES, "shortest": pace.SHORTEST}, sources=db.rows("SELECT * FROM sources WHERE deck=? ORDER BY id", id), pages=pages, cards=cs,
                       batches=db.rows("SELECT id,route,status,error,made,dropped,mix FROM batches WHERE deck=? ORDER BY id", id))

    # ---------- files ----------
    @app.post("/api/decks/<int:id>/files")
    def add_files(id):
        deck_or_404(id)
        added, errors, books = 0, [], []
        for f in request.files.getlist("files"):
            name = Path((f.filename or "file").replace("\\", "/")).name
            ext = Path(name).suffix.lower()
            if ext not in SUPPORTED:
                errors.append(f"{name}: this type isn't supported yet. Export it to PDF first."); continue
            sid = db.insert("sources", deck=id, name=name, path="")
            path = db.dir / "files" / f"{sid}{ext}"
            f.save(path)
            db.update("sources", sid, path=str(path))
            if ext == ".pdf" and (request.form.get("book") or length(path) > BOOK_PAGES):
                jobs.outline(sid); books.append(sid)
            else:
                jobs.read(sid)
            added += 1
        return jsonify(added=added, errors=errors, books=books)

    def length(path):
        import pypdfium2 as pdfium
        try:
            with PDFIUM:
                pdf = pdfium.PdfDocument(str(path))
                n = len(pdf)
                pdf.close()
            return n
        except pdfium.PdfiumError:
            return 0

    # ---------- books ----------
    def book_or_404(id):
        s = db.row("SELECT * FROM sources WHERE id=? AND role='book'", id) or abort(404)
        if not jobs.outline_file(id).exists():
            abort(404)
        return s

    def book_view(s, o):
        return jsonify(source=s, items=o.get("items", []), matches=o.get("matches", []), pages=o["pages"], how=o["how"], numbers_from=o["numbers_from"],
                       printed=o["printed"], scanned=o["scanned"], checked=o["checked"], to_check=o["to_check"],
                       sections=[r for r in o["sections"] if not r["front"]], coverage=db.row("SELECT coverage FROM decks WHERE id=?", s["deck"])["coverage"])

    @app.get("/api/sources/<int:id>/outline")
    def get_outline(id):
        s = book_or_404(id)
        o = json.loads(jobs.outline_file(id).read_text(encoding="utf-8"))
        if o.get("matched_by") != 2:                                              # suggestions of an older version
            try:
                o = jobs.suggest(id, db.row("SELECT coverage FROM decks WHERE id=?", s["deck"])["coverage"])
            except OSError:
                pass
        return book_view(s, o)

    @app.post("/api/sources/<int:id>/coverage")
    def set_coverage(id):
        s = book_or_404(id)
        text = str(request.json.get("text") or "")[:20000]
        db.update("decks", s["deck"], coverage=text)
        return book_view(s, jobs.suggest(id, text))

    @app.post("/api/sources/<int:id>/picks")
    def set_picks(id):
        """Saves the chosen page ranges (PDF pages, from 0) and reads them. The book itself is never changed."""
        s = book_or_404(id)
        if jobs.busy(s["deck"]):
            return bad("Wait for the current work on this deck to finish.")
        o = json.loads(jobs.outline_file(id).read_text(encoding="utf-8"))
        rows = {r["id"]: r for r in o["sections"]}
        picks = []
        for p in request.json.get("picks", []):
            try:
                a, b = int(p["first"]), int(p["last"])
            except (KeyError, TypeError, ValueError):
                return bad("Type page numbers as whole numbers.")
            if not 0 <= a <= b < o["pages"]:
                return bad(f"\"{str(p.get('title') or 'Your pages')[:60]}\" has a page range that isn't in this book.")
            r = rows.get(p.get("id"))
            after = next((x for x in o["sections"] if r and x["id"] > r["id"] and (x["num"] or x["skip"]) and x["first"] >= r["first"]), None)
            same = r and a == r["first"] and b == r["last"]              # an edited range is taken exactly as typed
            picks.append({"first": a, "last": b, "title": str(p.get("title") or "")[:120], "num": r["num"] if same else "", "name": r["name"] if same else "", "is_chapter": bool(r and r["is_chapter"]),
                          "next": {k: after[k] for k in ("num", "name", "is_chapter")} if same and after and after["num"] else None,
                          "covers": [o["items"][m["item"]]["text"] for m in o.get("matches", []) if r and r["id"] in m["sections"]], "id": p.get("id")})
        if not picks:
            return bad("Tick at least one section, or type a page range.")
        n = len({i for p in picks for i in range(p["first"], p["last"] + 1)})
        if n > 600:
            return bad(f"That is {n} pages. Choose 600 or fewer.")
        picks.sort(key=lambda p: (p["first"], p["last"]))
        db.update("sources", id, opts={**s["opts"], "picks": picks, "problems": bool(request.json.get("problems"))})
        jobs.read(id)
        return jsonify(pages=n)

    @app.post("/api/sources/<int:id>/steps")
    def set_steps(id):
        """Turns skipping of build-up slides on or off for one file, and reads the file again."""
        s = db.row("SELECT * FROM sources WHERE id=?", id) or abort(404)
        if jobs.busy(s["deck"]):
            return bad("Wait for the current work on this deck to finish.")
        db.update("sources", id, opts={**s["opts"], "steps": bool(request.json.get("skip"))})
        jobs.read(id)
        return jsonify(ok=True)

    @app.post("/api/sources/<int:id>/read")
    def read_again(id):
        s = db.row("SELECT * FROM sources WHERE id=?", id) or abort(404)
        if jobs.busy(s["deck"]):
            return bad("Wait for the current work on this deck to finish.")
        if s["role"] == "book" and not (s["opts"].get("picks") and jobs.outline_file(id).exists()):
            jobs.outline(id)
        else:
            jobs.read(id)
        return jsonify(ok=True)

    @app.delete("/api/sources/<int:id>")
    def del_source(id):
        s = db.row("SELECT * FROM sources WHERE id=?", id) or abort(404)
        if jobs.busy(s["deck"]):
            return bad("Wait for the current work on this deck to finish.")
        forget_files([s])
        db.run("DELETE FROM sources WHERE id=?", id)
        return jsonify(ok=True)

    @app.patch("/api/pages/<int:id>")
    def fix_page(id):
        p = db.row("SELECT * FROM pages WHERE id=?", id) or abort(404)
        d = request.json
        if d.get("action") == "skip":
            db.update("pages", id, status="skipped", doubt=[])
        else:
            text = d.get("text", p["text"]).strip()
            if not text:
                return bad("Type the text of this page, or choose Skip page.")
            db.update("pages", id, text=text, status="fixed", doubt=[])
        return jsonify(ok=True)

    @app.post("/api/pages/<int:id>/doubt")
    def settle(id):
        """Your decision about one part of a page: the text is right, the other reading is right, what you typed, or leave it out."""
        p = db.row("SELECT * FROM pages WHERE id=?", id) or abort(404)
        d = request.json
        if d.get("action") not in ("first", "second", "typed", "out", "add") or not any(x["id"] == d.get("id") for x in p["doubt"]):
            return bad("That part was settled already.")
        try:
            text, left = doubts.settle(p, d["id"], d["action"], str(d.get("text") or ""))
        except ValueError as e:
            return bad(str(e))
        p.update(text=text, doubt=left)
        db.update("pages", id, text=text, doubt=left, status="unclear" if p["reasons"] else "partly" if doubts.is_open(p) else "ok")
        return jsonify(open=sum(x["state"] == "open" for x in left))

    @app.post("/api/decks/<int:id>/reread")
    def reread(id):
        d, b = deck_or_404(id), request.json
        if msg := (allow(b["route"], d) or ("Copy and paste can't read pictures." if b["route"] == "paste" else None)):
            return bad(msg)
        mine = {p["id"] for p in db.deck_pages(id) if p["image"]}
        ids = [i for i in b.get("pages", []) if i in mine]
        if not ids:
            return bad("These pages have no picture to read. Save the file as PDF and add that instead.")
        jobs.reread(id, ids, b["route"])
        return jsonify(ok=True)

    # ---------- making cards ----------
    def planned(id, b):
        ps = [p for s in db.rows("SELECT id FROM sources WHERE deck=? ORDER BY role='book', id", id) for p in jobs.file_pages(s["id"])]
        if b.get("scope") == "new":
            used = {r["page"] for r in db.rows("SELECT DISTINCT page FROM cards WHERE deck=?", id)}
            ps = [p for p in ps if p["id"] not in used]
        elif b.get("scope") == "aside":                                         # better cards from the pages of the ones set aside
            of = {r["page"] for r in db.rows("SELECT DISTINCT page FROM cards WHERE deck=? AND aside!=''", id)}
            ps = [p for p in ps if p["id"] in of]
        elif b.get("source"):
            ps = [p for p in ps if p["source"] == b["source"]]
        types = [t for t in cards.TYPES if t in b.get("types", [])]
        size, most = LIMITS.get(b.get("route"), LIMITS["ollama"])
        return cards.plan(ps, types, max(0, min(500, int(b.get("count") or 0))), size, most)

    def unread(id, b):
        """Pages in this selection with equations nobody has read properly yet."""
        ps = [p for p in db.deck_pages(id) if p["eqs"] and p["image"] and p["method"] != "ai" and p["status"] in ("ok", "unclear")]
        return [p["id"] for p in ps if not b.get("source") or b["source"] == p["source"]]

    @app.post("/api/decks/<int:id>/plan")
    def plan(id):
        deck_or_404(id)
        b = request.json
        g = planned(id, b)
        twice = 2 if b.get("check") and b.get("route") != "paste" else 1
        todo = unread(id, b)
        return jsonify(requests=len(g) * twice, cards=sum(sum(x["mix"].values()) for x in g), equations=len(todo))

    @app.post("/api/decks/<int:id>/generate")
    def generate(id):
        d, b = deck_or_404(id), request.json
        if msg := allow(b.get("route"), d):
            return bad(msg)
        if jobs.busy(id):
            return bad("Wait for the current work on this deck to finish.")
        first = unread(id, b) if b.get("equations") and b["route"] != "paste" else []
        if not planned(id, b) and not first:
            return bad("There are no readable pages to make cards from. Add a file, or check the flagged pages first.")

        def plan_now():
            db.run("DELETE FROM batches WHERE deck=?", id)
            for x in planned(id, b):
                db.insert("batches", deck=id, route=b["route"], pages=x["pages"], mix=x["mix"], check2=int(bool(b.get("check"))))
        if not first:
            plan_now()
        if b["route"] != "paste":
            jobs.generate(id, first, b["route"], plan_now if first else None)
        return jsonify(ok=True)

    @app.post("/api/decks/<int:id>/continue")
    def cont(id):
        d = deck_or_404(id)
        if jobs.busy(id):
            return bad("Wait for the current work on this deck to finish.")
        route = (request.json or {}).get("route")
        if route == "ollama" or route in cloud.ALL:
            db.run("UPDATE batches SET route=? WHERE deck=? AND status!='done'", route, id)
        r = db.row("SELECT route FROM batches WHERE deck=? AND status!='done' LIMIT 1", id)
        if not r:
            return bad("There is nothing left to continue.")
        if msg := allow(r["route"], d):
            return bad(msg)
        jobs.generate(id)
        return jsonify(ok=True)

    @app.post("/api/decks/<int:id>/recheck")
    def recheck(id):
        deck_or_404(id)
        if jobs.busy(id):
            return bad("Wait for the current work on this deck to finish.")
        return jsonify(jobs.recheck(id, bool(request.json.get("confirmed"))))

    @app.delete("/api/decks/<int:id>/batches")
    def drop_batches(id):
        if jobs.busy(id, "generate"):
            return bad("Stop the current work first.")
        db.run("DELETE FROM batches WHERE deck=?", id)
        return jsonify(ok=True)

    @app.get("/api/batches/<int:id>/prompt")
    def prompt(id):
        b = db.row("SELECT * FROM batches WHERE id=?", id) or abort(404)
        if deck_or_404(b["deck"])["local_only"]:
            return bad("This deck is set to stay on this computer.")
        return jsonify(prompt=jobs.prompt(b))

    @app.post("/api/batches/<int:id>/reply")
    def reply(id):
        b = db.row("SELECT * FROM batches WHERE id=?", id) or abort(404)
        if b["status"] == "done":
            return bad("The cards for this part were already added.")
        raw = cards.parse_reply(request.json.get("text", ""), "cards")
        if not raw:
            return bad("No cards were found in that reply. Copy the AI's whole answer, including the { } parts, and try again.")
        good, dropped = jobs.prepare(b["deck"], raw, b["mix"], None, jobs.batch_pages(b))
        if not good:
            return bad(f"All {dropped} cards were unusable or repeated. Ask the AI to try again.")
        flagged = jobs.save(b["deck"], good, jobs.batch_pages(b))
        db.update("batches", id, status="done", made=len(good), dropped=dropped)
        return jsonify(made=len(good), dropped=dropped, flagged=flagged)

    # ---------- cards ----------
    @app.patch("/api/cards/<int:id>")
    def edit_card(id):
        c = db.row("SELECT * FROM cards WHERE id=?", id) or abort(404)
        d = request.json
        act = d.get("action")
        if act == "confirm":
            if c["type"] == "mc" and c["answer"] not in c["choices"]:
                return bad("Pick the correct choice first (press Edit).")
            db.update("cards", id, status="resolved", resolved="confirmed")
        elif act == "flag":
            db.update("cards", id, status="flagged", resolved="", reasons=[("You flagged this: " + d.get("why", "").strip()[:300]).rstrip(": ") + "."])
        elif act == "edit":
            t = c["type"]
            new = {k: str(d.get(k, c[k]) or "").strip() for k in ("question", "answer", "correction", "explanation", "topic", "note")}
            new["accept"] = [str(x).strip() for x in d.get("accept", c["accept"]) if str(x).strip()]
            new["choices"] = [str(x).strip() for x in d.get("choices", c["choices"]) if str(x).strip()] if t == "mc" else []
            if not new["question"] or not new["answer"]:
                return bad("The question and the answer can't be empty.")
            if t == "mc" and (len(set(new["choices"])) < 2 or len(set(new["choices"])) != len(new["choices"]) or new["answer"] not in new["choices"]):
                return bad("Multiple choice needs at least two different choices, with one marked correct.")
            if t in ("tf", "mtf") and new["answer"] not in ("true", "false"):
                return bad("The answer must be true or false.")
            if t == "mtf" and new["answer"] == "false" and not new["correction"]:
                return bad("Type the right word in Correction.")
            p = db.row("SELECT * FROM pages WHERE id=?", c["page"]) if c["page"] else None
            new.update({k: v for k, v in maths.mark_card({"type": t, **new, "evidence": c["evidence"]}, cards.words_of([p]) if p else None).items() if k in new})
            db.update("cards", id, status="resolved", resolved="edited", aside="", keep=1, **new)
        else:
            return bad("Unknown action.")
        return jsonify(db.row("SELECT * FROM cards WHERE id=?", id))

    @app.post("/api/decks/<int:id>/aside")
    def set_aside(id):
        """Puts cards that were set aside back, or deletes them. All of them, unless some are named."""
        deck_or_404(id)
        if jobs.busy(id):
            return bad("Wait for the current work on this deck to finish.")
        d = request.json
        ids = [r["id"] for r in db.rows("SELECT id FROM cards WHERE deck=? AND aside!=''", id) if not d.get("ids") or r["id"] in d["ids"]]
        if not ids:
            return bad("There is nothing set aside.")
        some = ",".join("?" * len(ids))
        if d.get("action") == "restore":
            db.run(f"UPDATE cards SET aside='', keep=1 WHERE id IN ({some})", *ids)
        elif d.get("action") == "delete":
            db.backup()
            db.run(f"DELETE FROM cards WHERE id IN ({some})", *ids)
        else:
            return bad("Unknown action.")
        return jsonify(n=len(ids), flagged=db.row(f"SELECT COUNT(*) AS n FROM cards WHERE id IN ({some}) AND status='flagged'", *ids)["n"])

    @app.delete("/api/decks/<int:id>/flagged")
    def del_flagged(id):
        deck_or_404(id)
        if jobs.busy(id):
            return bad("Wait for the current work on this deck to finish.")
        n = db.row("SELECT COUNT(*) AS n FROM cards WHERE deck=? AND status='flagged' AND aside=''", id)["n"]
        if n:
            db.backup()
            db.run("DELETE FROM cards WHERE deck=? AND status='flagged' AND aside=''", id)
        return jsonify(deleted=n)

    @app.delete("/api/cards/<int:id>")
    def del_card(id):
        db.run("DELETE FROM cards WHERE id=?", id)
        return jsonify(ok=True)

    @app.post("/api/cards/<int:id>/mark")
    def mark_typed(id):
        """Marks a typed answer. Equations are compared by meaning, so k dT/dx is not taken for -k dT/dx."""
        c = db.row("SELECT * FROM cards WHERE id=?", id) or abort(404)
        given = str(request.json.get("given") or "")
        return jsonify(ok=any(cards.typed(given, x) for x in ([c["correction"]] if c["type"] == "mtf" else [c["answer"], *c["accept"]])))

    @app.post("/api/cards/<int:id>/answered")
    def answered(id):
        c = db.row("SELECT * FROM cards WHERE id=?", id) or abort(404)
        d = request.json
        late = bool(d.get("late"))                          # time ran out: missed, but not the same as wrong
        ok = int(bool(d.get("ok")) and not late)
        if d.get("redo"):                                  # the user overrode the app's marking of the last answer
            db.update("cards", id, correct=max(0, c["correct"] + (ok - (c["last"] or 0))), last=ok)
            db.run("UPDATE answers SET result=? WHERE id=(SELECT MAX(id) FROM answers WHERE card=?) AND ?", "right" if ok else "wrong", id, int(bool(d.get("timed"))))
        else:
            db.update("cards", id, seen=c["seen"] + 1, correct=c["correct"] + ok, last=ok, last_at=now(), late=c["late"] + late)
            if d.get("timed"):
                t = pace.times(c)
                db.insert("answers", card=id, at=now(), result="late" if late else "right" if ok else "wrong", secs=round(float(d.get("secs") or 0), 2),
                          allowed=float(d.get("allowed") or 0), base=t["base"] + (t["extra"] if d.get("extra") else 0), type=c["type"], topic=c["topic"])
        return jsonify(ok=True)

    # ---------- settings ----------
    @app.get("/api/setup")
    def setup():
        s = db.settings()
        if request.args.get("rescan"):
            cache.pop("hw", None)
        hw = parts()
        hw["disk_free_gb"] = hardware.free_gb(hw["models_folder"])
        ver = ai.ollama_version()
        have = ai.ollama_models() if ver else []
        return jsonify(hardware=hw, installed=have, ollama={"version": ver, "found": bool(ver or ai.ollama_exe())},
                       ocr={"device": ocr.device, "ready": ocr.card_ready(), "test": s["ocr_test"], "problem": ocr.why}, version=VERSION,
                       cloud=[{"id": p.id, "name": p.name, "company": p.company, "paid": p.paid, "privacy": p.privacy, "key": bool(cloud.get_key(p.id)), "allowed": s[p.id + "_consent"],
                               "model": s[p.id + "_model"], "problem": s["key_problem"].get(p.id, "")} for p in cloud.ALL.values()],
                       trials={m["tag"]: t for m in have if (t := jobs.result(m["tag"], m["digest"]))}, busy_parts=sorted({j["kind"] for j in jobs.list.values() if j["state"] in ("queued", "running")}),
                       verdicts=verdicts(s, have), installed_app=updates.FROZEN, page=updates.PAGE, data_folder=str(db.dir), windows=sys.platform == "win32",
                       advice=hardware.recommend(hw, s["vram_limit"], s["device"], {m["tag"] for m in have}, s["speed"]))

    def verdicts(s, have):
        """How each tested model did against the one in use."""
        using = next((m for m in have if m["tag"] == s["ollama_model"]), None)
        mine = using and jobs.result(using["tag"], using["digest"])
        return {m["tag"]: trial.compare(t, mine) for m in have if mine and m is not using and (t := jobs.result(m["tag"], m["digest"]))}

    @app.patch("/api/settings")
    def settings():
        d = request.json
        if d.get("route") not in (None, "", "ollama", "paste", *cloud.ALL) or d.get("device", "auto") not in ("auto", "cpu") or d.get("pace", "normal") not in pace.PACES:
            return bad("That setting isn't valid.")
        if "vram_limit" in d:
            d["vram_limit"] = max(0, float(d["vram_limit"] or 0))
        for k in ("speed", "ocr", "ocr_test", "version", "updates", "trials", "key_problem", "dismissed", "last_version", "online", "feedback", "usage", "terms_pub"):
            d.pop(k, None)
        db.set(**d)
        return jsonify(db.settings())

    @app.post("/api/ocr")
    def set_ocr():
        if request.json.get("device") == "gpu":
            if not ocr.card_ready():
                return bad("This needs Windows and the graphics card part of the reader, which isn't installed here.")
            if jobs.busy(kind="ocr"):
                return bad("The test is already running.")
            jobs.test_ocr()
        else:
            ocr.device = "cpu"
            if ocr.card:
                with gpu.use("ocr"):
                    ocr.free_card()
            db.set(ocr="cpu")
        return jsonify(ok=True)

    @app.post("/api/report")
    def make_report():
        try:
            cache["report"] = report.build(db, parts(), VERSION)
        except (OSError, ValueError) as e:
            return bad(str(e) if isinstance(e, ValueError) else "The report could not be saved in your Downloads folder.")
        return jsonify(name=cache["report"].name, folder=str(cache["report"].parent))

    # ---------- AI keys ----------
    @app.post("/api/key/<who>")
    def key(who):
        """Adds, replaces or removes a key. A new key is tried first, so a slip never costs you a key that works."""
        p = cloud.ALL.get(who) or abort(404)
        k = (request.json.get("key") or "").strip()
        if not k:
            cloud.set_key(who, "")
            key_problem(who, "")
            db.set(**{who + "_consent": False})
            if db.settings()["route"] == who:
                db.set(route="")
            return jsonify(ok=True)
        if len(k) > 400 or not re.fullmatch(r"[\x21-\x7e]+", k):
            return bad("That doesn't look like a key. Copy only the key itself, with no spaces or line breaks.")
        saved = cloud.try_key(who, k)
        return jsonify(ok=True, saved=saved, auto=p.pick("auto", wanted(who)))

    def wanted(who):
        return hardware.catalog().get("cloud", {}).get(who, ())

    @app.post("/api/key/<who>/test")
    def test_key(who):
        p = cloud.ALL.get(who) or abort(404)
        n = len(p.models(fresh=True))
        return jsonify(ok=True, models=n)

    @app.get("/api/cloud-models/<who>")
    def cloud_models(who):
        p = cloud.ALL.get(who) or abort(404)
        return jsonify(models=p.models(), auto=p.pick("auto", wanted(who)))

    # ---------- your server ----------
    keeper = app.keeper = online.Keeper(db)

    def server_url():
        return db.settings()["online"]["url"] or abort(409)
    app.register_error_handler(409, lambda e: bad("Connect your server on the Online page first."))

    @app.get("/api/online")
    def online_state():
        """Everything the Online page shows. Without internet it still opens, and says so."""
        out = {"secret": bool(cloud.get_key(online.NAME)), "url": db.settings()["online"]["url"], "problem": "", "decks": [], "players": [], "submitted": [], "checks": [], "crossword": None, "asks": [], "folders": bool(app.pick_folder), "usage": None}
        if out["url"]:
            try:
                keeper.usage(online.call("GET", out["url"]).get("usage"))
                out["decks"], out["players"] = online.on_server(out["url"]), online.players(out["url"])
                online.sync(db, out["decks"])
                out["submitted"], out["checks"] = online.inbox(out["url"])
                out["crossword"], out["asks"] = terms_there(out["url"])
                keeper.set(submitted=len(out["submitted"]), checks=len(out["checks"]) + len(out["asks"]))
            except online.Full as e:
                keeper.usage(None, True)
                out["problem"] = str(e)
            except ai.AIError as e:
                out["problem"] = str(e)
            out["usage"] = feedback.meter(db.settings()["usage"])
        here = {d["uid"]: d for d in db.rows("SELECT id,uid,name,pub FROM decks")}
        out["decks"] = [{**d, "here": here[d["id"]]["id"] if d["id"] in here else None, "link": online.link(out["url"], d.get("code") or "")} for d in out["decks"] if d["live"]]
        return jsonify({**out, "backup": {k: v for k, v in db.settings()["online"].items() if k != "url"}})

    # ---------- what players sent ----------
    @app.get("/api/feedback")
    def all_feedback():
        """The page. It opens without internet too, with what is on this computer."""
        problem, known, url = "", True, server_url()
        try:
            known = feedback.sync(db, url)
        except ai.AIError as e:
            problem = str(e)
        return jsonify({**feedback.page(db), "problem": problem, "known": known, "kinds": feedback.KINDS, "states": feedback.STATES})

    @app.post("/api/feedback/seen")
    def feedback_seen():
        feedback.looked(db)
        return jsonify(ok=True)

    @app.post("/api/feedback/hide")
    def hide_error():
        feedback.hide(db, str(request.json.get("key") or ""), bool(request.json.get("on")))
        return jsonify(ok=True)

    @app.post("/api/feedback/export")
    def export_feedback():
        out = report.downloads() / time.strftime("Reviewer feedback %Y-%m-%d %H%M%S.json")
        try:
            out.write_text(json.dumps(feedback.export(db, request.json.get("names") is True), indent=1, ensure_ascii=False), encoding="utf-8")
        except OSError:
            return bad("The file could not be saved in your Downloads folder.")
        cache["feedback"] = out
        return jsonify(name=out.name, folder=str(out.parent))

    @app.post("/api/feedback/<sid>")
    def answer_feedback(sid):
        d = request.json
        feedback.decide(db, server_url(), player_id(sid), str(d.get("state")), str(d.get("reply") or "").strip())
        return jsonify(ok=True)

    # ---------- the crossword's terms ----------
    def terms_there(url):
        """(what the server has, answers players want checked). None from a server that doesn't know the crossword yet."""
        try:
            r = online.call("GET", url, "/crossword")
            db.set(terms_pub={**db.settings()["terms_pub"], "hash": r["hash"], "at": r["updated"], "terms": r["terms"], "version": r["version"]} if r["live"] else {})
            return r, online.call("GET", url, "/crossword/asks")["asks"]
        except ai.AIError as e:
            if online.missing(e):
                return None, []
            raise

    def term_or_404(id):
        return db.row("SELECT * FROM terms WHERE id=?", id) or abort(404)

    @app.get("/api/terms")
    def all_terms():
        rows = terms.listed(db)
        body, _ = terms.package(db, rows)
        pub = db.settings()["terms_pub"]
        return jsonify(terms=rows, topics=[{"id": k, **v} for k, v in terms.TOPICS.items()], parts=terms.PARTS, wanted=terms.WANTED, least=terms.LEAST, pub={**pub, "changed": bool(pub.get("hash")) and pub["hash"] != body["hash"]})

    @app.post("/api/terms/file")
    def add_terms():
        f = request.files.get("file") or abort(400)
        return jsonify(terms.take(db, f.read(20 * 2**20)))

    @app.post("/api/terms/approve")
    def approve_terms():
        """{id: digest of what the page showed}. Text that changed meanwhile isn't approved."""
        seen = request.json.get("seen")
        if not isinstance(seen, dict) or not all(re.fullmatch(r"\d{1,9}", k) and isinstance(v, str) for k, v in seen.items()):
            return bad("Nothing was approved.")
        return jsonify(terms.approve(db, {int(k): v for k, v in seen.items()}))

    @app.patch("/api/terms/<int:id>")
    def change_term(id):
        t, d = term_or_404(id), request.json
        if (to := d.get("status")) in ("new", "out"):
            db.update("terms", id, status=to, approved="")
        elif isinstance(d.get("text"), dict):                    # what you type yourself is approved by saving it, if nothing speaks against it
            n = terms.clean({**t, **d["text"]})
            others = [x for x in db.rows("SELECT * FROM terms WHERE status='ok'") if x["id"] != id]
            if why := terms.wrong({**t, **n}, others):
                return bad(" ".join(why))
            db.update("terms", id, **n, edited=1, status="ok", approved=terms.digest(n), doubt=[])
        else:
            return bad("That didn't work. Try again.")
        return jsonify(ok=True)

    @app.post("/api/terms/preview")
    def preview_terms():
        """What would be sent. Nothing leaves this computer."""
        url = server_url()
        body, left = terms.package(db)
        return jsonify(send=body, left=left, url=url, pub=db.settings()["terms_pub"], topics=terms.TOPICS, wanted=terms.WANTED, least=terms.LEAST)

    @app.post("/api/terms/publish")
    def publish_terms():
        return jsonify(terms.publish(db, server_url(), str(request.json.get("hash") or "")))

    @app.delete("/api/online/crossword")
    def close_crossword():
        r = online.call("DELETE", server_url(), "/crossword")
        db.set(terms_pub={})
        return jsonify(r)

    @app.post("/api/online/asks")
    def settle_ask():
        d = request.json
        if not re.fullmatch(r"[0-9a-f]{32}", str(d.get("term"))) or not isinstance(d.get("ok"), bool):
            return bad("That answer isn't valid.")
        r = terms.settle(db, server_url(), d["term"], str(d.get("key") or ""), str(d.get("text") or "").strip(), d["ok"])
        keeper.fresh = True                                      # puzzles that were saved before have changed
        return jsonify(r)

    @app.post("/api/online/secret")
    def online_secret():
        """Makes the secret once, or takes one you saved. Returned so the page can copy it; it is never shown or logged."""
        d = request.json
        if given := str(d.get("secret") or "").strip():
            if not re.fullmatch(r"[\x21-\x7e]{32,200}", given):
                return bad("That doesn't look like the secret. Copy only the secret itself, with no spaces or line breaks.")
            return jsonify(ok=True, saved=cloud.set_key(online.NAME, given))
        return jsonify(secret=cloud.get_key(online.NAME) or online.make_secret())

    @app.post("/api/online/connect")
    def online_connect():
        url = online.address(request.json.get("url"))
        r = online.call("GET", url)
        keeper.set(url=url)
        online.sync(db, online.on_server(url))
        return jsonify(ok=True, players=r["players"], decks=r["decks"])

    @app.post("/api/online/folder")
    def online_folder():
        """Where the copies of everyone's progress go. Windows' own folder window opens, or a path can be typed."""
        path = str(request.json.get("path") or "").strip().strip('"')
        if not path:
            if not app.pick_folder:
                return bad("Type the folder's path.")
            path = app.pick_folder()
            if not path:
                return jsonify(ok=False)
        if not Path(path).is_absolute() or not Path(path).is_dir():
            return bad("That folder doesn't exist. Type its whole path, such as C:\\Users\\you\\Documents.")
        keeper.set(folder=str(Path(path)), problem="", at=0)
        return jsonify(ok=True, saved=keeper.save() if db.settings()["online"]["url"] else None)

    @app.post("/api/online/save")
    def online_save():
        if not db.settings()["online"]["folder"]:
            return bad("Choose a folder first.")
        server_url()
        return jsonify(players=keeper.save())

    @app.post("/api/online/players/<pid>/reset")
    def reset_player(pid):
        return jsonify(online.call("POST", server_url(), f"/players/{player_id(pid)}/reset"))

    @app.delete("/api/online/players/<pid>")
    def remove_player(pid):
        return jsonify(online.call("DELETE", server_url(), f"/players/{player_id(pid)}"))

    @app.post("/api/online/submitted/<sid>/take")
    def take_deck(sid):
        """A deck a player sent comes to this computer, every card flagged. The server then drops its copy of the cards."""
        deck = online.take(db, server_url(), player_id(sid))
        keeper.look()
        return jsonify(deck=deck)

    @app.post("/api/online/submitted/<sid>/decline")
    def decline_deck(sid):
        return jsonify(online.call("POST", server_url(), "/submitted/" + player_id(sid), {"state": "declined", "note": str(request.json.get("note") or "").strip()[:300]}))

    @app.post("/api/online/checks")
    def settle_check():
        d = request.json
        if not re.fullmatch(r"[0-9a-f]{32}", str(d.get("card"))) or not isinstance(d.get("ok"), bool):
            return bad("That answer isn't valid.")
        r = online.settle(db, server_url(), d["card"], str(d.get("key") or ""), str(d.get("text") or "").strip(), d["ok"])
        keeper.fresh = True                                      # rounds that were saved before have changed
        return jsonify(r)

    def player_id(pid):
        return pid if re.fullmatch(r"[0-9a-f]{24}", pid) else abort(404)

    @app.delete("/api/online/<any(decks,shared):where>/<uid>")
    def unpublish(where, uid):
        """Takes a deck off the server, whether it is ranked or shared for Study."""
        if not re.fullmatch(r"[0-9a-f]{32}", uid):
            abort(404)
        r = online.call("DELETE", server_url(), f"/{where}/{uid}")
        for d in db.rows("SELECT id,pub FROM decks WHERE uid=?", uid):
            db.update("decks", d["id"], pub={"was": True} if where == "shared" or (d["pub"] or {}).get("was") else {})
        return jsonify(r)

    def may_publish(id):
        d = deck_or_404(id)
        server_url()
        if jobs.busy(id):
            return bad("Wait for the current work on this deck to finish.")
        if d["local_only"]:
            return bad("This deck is set to stay on this computer. Turn that off in Deck options to publish it.")

    def subject_of(d):
        return " ".join(str(request.json.get("subject") or d["subject"] or "").split())[:40]

    @app.post("/api/decks/<int:id>/preview")
    def preview(id):
        """What would be sent. The current checks run first, so a card made with older ones doesn't slip through. Nothing leaves this computer."""
        if no := may_publish(id):
            return no
        found = jobs.recheck(id, False) if request.json.get("check") else None
        body, left = online.package(db, id, subject_of(deck_or_404(id)))
        d = deck_or_404(id)
        subjects = sorted({x["subject"] for x in db.rows("SELECT subject FROM decks WHERE subject!=''")}, key=str.lower)
        return jsonify(send=body, left=left, found=found, pub=d["pub"], url=server_url(), subjects=subjects)

    @app.post("/api/decks/<int:id>/publish")
    def publish(id):
        if no := may_publish(id):
            return no
        subject = subject_of({"subject": ""})
        if not subject:
            return bad("Choose a subject first.")
        kind = str(request.json.get("kind") or "ranked")
        if kind not in online.KINDS:
            return bad("Choose ranked play or Study.")
        r = online.publish(db, id, subject, str(request.json.get("hash") or ""), kind)
        return jsonify({**r, "link": online.link(server_url(), r.get("code") or "")})
    threading.Thread(target=keeper.run, daemon=True).start()

    # ---------- updates ----------
    @app.post("/api/updates/<what>")
    def update(what):
        u = db.settings()["updates"]
        if what == "check":
            if not jobs.busy(kind="check"):
                jobs.check(VERSION, parts)
        elif what == "install":
            info = u.get("app")
            if not info:
                return bad("There is no new version to install. Press Check now.")
            if not (updates.FROZEN and sys.platform == "win32"):
                webbrowser.open(updates.PAGE)
                return jsonify(ok=True, opened=True)
            if jobs.busy():
                return bad("Wait for the current work to finish, or stop it, then update.")
            jobs.update_app(info, app.quit)
        elif what == "later":
            x = str(request.json.get("what") or "")[:120]
            if x:
                db.set(dismissed=[*[d for d in db.settings()["dismissed"] if d != x], x][-50:])
        else:
            abort(404)
        return jsonify(ok=True)

    def daily():
        """Once a day while the app is open, unless it was turned off."""
        time.sleep(20)
        for f in (db.dir / "updates").glob("*"):              # the installer of the last update isn't needed any more
            try:
                f.unlink()
            except OSError:
                pass
        while True:
            s = db.settings()
            if s["auto_check"] and s["setup_done"] and now() - (s["updates"].get("at") or 0) > 20 * 3600 and not jobs.busy(kind="check"):
                jobs.list[jobs.check(VERSION, parts)]["quiet"] = True
            time.sleep(1800)
    if updates.FROZEN or "REVIEWER_CHECK" in os.environ:
        threading.Thread(target=daily, daemon=True).start()

    @app.post("/api/ollama/<what>")
    def ollama(what):
        tag = (request.json or {}).get("tag", "")
        if what == "start":
            return jsonify(ok=True) if ai.ollama_start() else bad("Ollama is not installed yet.")
        if what == "install":
            if sys.platform != "win32":
                return bad("Install Ollama from ollama.com.")
            # A visible window, so the user sees and accepts winget's own questions.
            # The same command brings an older Ollama up to date.
            launch.start(["cmd", "/c", "winget install --id Ollama.Ollama -e & echo. & echo You can close this window when it says it is finished. & pause"], creationflags=subprocess.CREATE_NEW_CONSOLE)
            return jsonify(ok=True)
        if not re.fullmatch(r"[\w.\-/]+(:[\w.\-]+)?", tag):
            return bad("That model name isn't valid.")
        if what == "pull":
            if jobs.busy(kind="pull"):
                return bad("A model is already downloading.")
            jobs.pull(tag)
        elif what == "look":                                   # a model that isn't on the list
            tag = tag if ":" in tag else tag + ":latest"
            got = updates.published(tag)
            if not got:
                return bad(f"Ollama has no model called {tag}. Check the name on ollama.com/library.")
            need = round((got[2] * 1e9 / 2**30 + 1.6) / hardware.USABLE, 1)
            return jsonify(tag=tag, size_gb=got[1], vram_gb=need, fits=any(need <= g["vram_gb"] for g in parts()["nvidia"]))
        elif what in ("renew", "compare"):
            if jobs.busy():
                return bad("Wait for the current work to finish first, because this uses the graphics card.")
            if tag not in {m["tag"] for m in ai.ollama_models()}:
                return bad("That model isn't on this computer.")
            (jobs.renew if what == "renew" else jobs.compare)(tag)
        elif what == "speed":
            jobs.speed(tag)
        elif what == "delete":
            ai.ollama_delete(tag)
            if db.settings()["ollama_model"] == tag:
                db.set(ollama_model="")
        return jsonify(ok=True)

    LINKS = {"ollama": "https://ollama.com/download", "library": "https://ollama.com/search?c=vision", "releases": updates.PAGE,
             "cloudflare": "https://dash.cloudflare.com/?to=/:account/workers-and-pages",
             **{f"{p.id}-key": p.keys for p in cloud.ALL.values()}, **{f"{p.id}-limits": p.limits for p in cloud.ALL.values()}}

    @app.post("/api/open/<what>")
    def open_link(what):
        if what == "progress" and sys.platform == "win32":
            f = Path(db.settings()["online"]["folder"] or "?") / online.FOLDER
            if not f.is_dir():
                return bad("Nothing was saved there yet.")
            os.startfile(f)
        elif what == "data" and sys.platform == "win32":
            os.startfile(db.dir)
        elif what in ("report", "feedback") and sys.platform == "win32" and cache.get(what):
            subprocess.Popen(f'explorer /select,"{cache[what]}"')
        elif what in LINKS:
            webbrowser.open(LINKS[what])
        return jsonify(ok=True)

    s = db.settings()
    if s["last_version"] != VERSION:                       # the first start of this version
        old = s["news"] if not s["news"].startswith(UPDATED) else ""           # a message about an earlier update is out of date
        u = s["updates"]
        if u.get("app") and not updates.newer(u["app"]["version"], VERSION):
            db.set(updates={**u, "app": None})             # that is the version that was just installed
        if db.row("SELECT id FROM decks LIMIT 1"):
            db.backup()                                    # also when the installer was run by hand
            db.set(news=old or f"{UPDATED} {VERSION}. Your decks, scores and settings are as you left them.")
            if not s["setup_done"]:
                db.set(setup_done=True)
        db.set(last_version=VERSION)
    return app
