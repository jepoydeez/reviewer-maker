"""The link to your own server: publishing decks, managing players and saving a copy of everyone's progress.
Nothing is sent until you press Publish, and only what the preview showed is sent.

The app and the server share one secret. The app makes it, keeps it in Windows Credential Manager, and you paste it into Cloudflare once.
The app never sends the secret itself, only a key made from it, and only to the address you connected."""
import csv, hashlib, hmac, io, json, os, re, secrets, threading, time
from pathlib import Path
from urllib.parse import urlsplit
import requests
from . import cards, cloud, maths, pace
from .ai import AIError

NAME = "online"                                 # the name of the secret in Credential Manager
FOLDER = "Reviewer Maker progress"
EVERY = 1800                                    # seconds between two copies of the progress
KEEP = 30                                       # how many dated copies are kept
QUOTED = 12                                     # this many words in a row from the page is a quoted passage


# ---------- the connection ----------
def make_secret():
    s = secrets.token_urlsafe(32)
    if not cloud.set_key(NAME, s):
        cloud.set_key(NAME, "")
        raise AIError("Windows could not save the secret, so none was made. Try again.")
    return s


def owner_key(secret):
    h = lambda key, text: hmac.new(key, text.encode(), hashlib.sha256)
    return h(h(secret.encode(), "reviewer-maker/owner").digest(), "1").hexdigest()


def address(url):
    """The server's address in one form, or an error. Only https, so the key can't be read on the way."""
    u = str(url or "").strip()
    u = u if "://" in u else "https://" + u
    try:
        p = urlsplit(u)
        port = p.port
    except ValueError:
        p = None
    here = p and p.scheme == "http" and p.hostname == "127.0.0.1" and "REVIEWER_DATA" in os.environ       # only for tests
    if not p or not p.hostname or p.username or p.scheme != "https" and not here or "." not in p.hostname:
        raise AIError("That isn't a server address. It looks like https://reviewer-maker.your-name.workers.dev")
    return f"{p.scheme}://{p.hostname}{f':{port}' if port else ''}"


class Full(AIError):
    """Cloudflare's free limit for today is used up."""


def call(method, url, path="", data=None, timeout=60):
    secret = cloud.get_key(NAME)
    if not secret:
        raise AIError("Make the secret first.")
    try:
        r = requests.request(method, f"{url}/api/owner{path}", timeout=(10, timeout), allow_redirects=False, headers={"Authorization": "Bearer " + owner_key(secret), "Content-Type": "application/json"},
                             data=None if data is None else json.dumps(data, ensure_ascii=False).encode())
    except requests.RequestException:
        raise AIError("Could not reach the server. Check your internet connection and the server's address.")
    try:
        d = r.json()
    except ValueError:
        d = None
    if not isinstance(d, dict):
        raise AIError("There is no Reviewer Maker server at that address." if r.status_code < 500 and r.status_code != 429 else "The server had a problem. Try again in a moment.")
    if r.status_code == 401:
        raise AIError("The server doesn't accept this app's secret. Copy the secret again and paste it in Cloudflare.")
    if d.get("code") == "setup":
        raise AIError("The server doesn't have the secret yet. Paste it in Cloudflare, then try again.")
    if d.get("code") == "full":
        raise Full(str(d["error"])[:300])
    if not r.ok:
        raise AIError(str(d.get("error") or "The server refused that.")[:300])
    return d


def players(url):
    out, after = [], ""
    while after is not None:
        d = call("GET", url, "/players" + (f"?after={requests.utils.quote(after, safe='')}" if after else ""))
        out += d["players"]
        after = d["next"]
    return out


# ---------- what is published ----------
_words = lambda t: re.findall(r"[^\W_]+", str(t or "").lower())


def quotes(text, page):
    """Whether a text repeats a passage of the page word for word."""
    a, b = _words(text), " ".join(_words(page))
    return any(" ".join(a[i:i + QUOTED]) in b for i in range(len(a) - QUOTED + 1))


def package(db, deck, subject):
    """(what is sent when this deck is published, what is left out). The preview shows exactly this."""
    d = db.row("SELECT * FROM decks WHERE id=?", deck)
    rows = db.rows("SELECT c.*, p.text AS page_text, p.label AS page_label, s.name AS file FROM cards c LEFT JOIN pages p ON p.id=c.page LEFT JOIN sources s ON s.id=p.source WHERE c.deck=? ORDER BY c.id", deck)
    out, left = [], {"flagged": 0, "aside": 0, "quoting": 0}
    for c in rows:
        if c["aside"]:
            left["aside"] += 1; continue
        if c["status"] not in ("ok", "resolved"):              # anything the app doesn't know as passed or resolved stays here
            left["flagged"] += 1; continue
        t = pace.times(c)
        why = c["explanation"] or ""
        if quotes(why, (c["page_text"] or "") + "\n" + (c["evidence"] or "")):
            why = ""; left["quoting"] += 1
        from .db import source_line
        out.append({"id": c["uid"], "type": c["type"], "question": c["question"], "choices": c["choices"] if c["type"] == "mc" else [], "answer": c["answer"], "accept": c["accept"] or [],
                    "correction": c["correction"] or "", "explanation": why, "note": c["note"] or "", "topic": c["topic"] or "", "difficulty": min(3, max(1, c["difficulty"] or 1)),
                    "source": (c["src"] or (source_line(c["file"], c["page_label"]) if c["file"] else ""))[:300], "base": t["base"], "extra": t["extra"]})
    body = {"name": d["name"], "subject": subject, "cards": out}
    if (d.get("sent") or {}).get("player"):                    # its answers are no news to the player who sent it, so it earns them little
        body.update(author=d["sent"]["player"], sent=d["sent"]["id"])
    return {**body, "hash": hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}, left


KINDS = {"ranked": "decks", "study": "shared"}      # what a deck is published for, and where the server keeps it. A deck is one or the other, because sharing shows the answers


def link(url, code):
    """The address players open for a deck."""
    return f"{url}/d/{code[:5]}-{code[5:]}" if code else ""


def on_server(url):
    """Every deck on the server, each with its kind."""
    out = [{**d, "kind": "ranked"} for d in call("GET", url, "/decks")["decks"]]
    try:
        return out + [{**d, "kind": "study"} for d in call("GET", url, "/shared")["decks"]]
    except AIError as e:
        if "nothing here" in str(e):                # a server from before version 1.1 knows only ranked decks
            return out
        raise


def status(db, d):
    """How the published copy of a deck compares with the one here."""
    p = d["pub"] or {}
    return {**p, "link": link(db.settings()["online"]["url"], p.get("code") or ""), "changed": bool(p.get("hash")) and package(db, d["id"], d["subject"])[0]["hash"] != p["hash"]}


def publish(db, deck, subject, seen, kind="ranked"):
    """Sends a deck, for ranked play or shared for Study. `seen` is the checksum of the preview, so what is sent is what was shown."""
    d = db.row("SELECT * FROM decks WHERE id=?", deck)
    body, _ = package(db, deck, subject)
    if body["hash"] != seen:
        raise AIError("This deck changed after the preview. Look at the new preview first.")
    r = call("PUT", db.settings()["online"]["url"], f"/{KINDS[kind]}/{d['uid']}", body, 120)
    if r.get("hash") != seen or r.get("cards") != len(body["cards"]):
        raise AIError("The server's answer doesn't match what was sent. Publish this deck again.")
    db.update("decks", deck, subject=subject, pub={**({"was": True} if kind == "study" or (d["pub"] or {}).get("was") else {}), "kind": kind, "code": r.get("code") or "", "hash": seen, "version": r["version"], "at": r["updated"], "cards": r["cards"], "subject": subject})
    return r


def sync(db, on_server):
    """The server knows best what is published. Corrects this computer's notes about it, for example after a publish whose answer got lost."""
    live, was = {d["id"]: d for d in on_server if d["live"]}, {d["id"] for d in on_server if d["kind"] == "study"}
    for d in db.rows("SELECT id,uid,subject,pub FROM decks"):
        s = live.get(d["uid"])
        new = {"kind": s["kind"], "code": s.get("code") or "", "hash": s["hash"], "version": s["version"], "at": s["updated"], "cards": s["cards"], "subject": s["subject"]} if s else {}
        if d["uid"] in was:                         # it was shared for Study at some time, so its answers are out
            new["was"] = True
        if new != (d["pub"] or {}):
            db.update("decks", d["id"], pub=new, **({"subject": s["subject"]} if s else {}))


# ---------- decks players send in, and typed answers they want checked ----------
def missing(e):
    """The server is from before version 1.2, which didn't know these."""
    return "nothing here" in str(e)


def inbox(url):
    """(decks waiting for you, answers players want checked)"""
    try:
        return call("GET", url, "/submitted")["decks"], call("GET", url, "/checks")["checks"]
    except AIError as e:
        if missing(e):
            return [], []
        raise


def take(db, url, id):
    """Brings a deck a player sent to this computer. Every card is flagged, and only you can clear that: there is no page to check it against."""
    if had := next((d for d in db.rows("SELECT id,sent FROM decks") if (d["sent"] or {}).get("id") == id), None):
        return had["id"]
    d = call("GET", url, "/submitted/" + id)
    who = str(d["from_name"])[:40]
    deck = db.insert("decks", name=str(d["name"])[:80], subject=str(d["subject"])[:40], created=time.time(), sent={"id": id, "player": str(d["player"]), "name": who, "at": d["at"]})
    seen = []
    for c in d["cards"]:
        t = {k: str(c.get(k) or "").strip() for k in ("question", "answer", "correction", "explanation", "topic", "note")}
        kind, choices, accept = c.get("type"), [str(x) for x in c.get("choices") or []], [str(x) for x in c.get("accept") or [] if str(x).strip()]
        why = [f"{who} sent this card. Check that it is right before it is ranked."]
        if kind == "flip" or kind not in cards.TYPES:
            kind = "id"
            why.append("It was a flip card. Shorten the answer to what a player can type, or delete the card.")
        if kind == "mtf" and t["answer"] == "false" and not t["correction"]:
            kind = "tf"
        if kind == "mtf" and t["answer"] == "false" and not (accept and accept[0] in t["question"]):
            why.append("The app doesn't know which part of the statement is wrong. Press Edit and type it.")
        row = maths.mark_card({"type": kind, "choices": choices if kind == "mc" else [], "accept": accept, "evidence": "", **t})
        if kind == "mc" and row["answer"] not in row["choices"]:
            row.update(choices=choices, answer=t["answer"])
        if cards.is_repeat(row, seen):
            why.append("Another card already asks this.")
        seen.append(row)
        src = str(c.get("source") or "").strip()
        db.insert("cards", deck=deck, type=kind, **{k: row[k] for k in ("question", "choices", "answer", "accept", "correction", "explanation")}, note=t["note"], topic=t["topic"][:60], difficulty=min(3, max(1, int(c.get("difficulty") or 1))),
                  status="flagged", reasons=why, src=(src or f"Sent by {who}")[:300], created=time.time())
    call("POST", url, "/submitted/" + id, {"state": "taken"})
    return deck


def settle(db, url, uid, key, text, ok):
    """Your word on a typed answer. If it is right, the server gives everyone who typed it the points, and the card here accepts it too."""
    r = call("POST", url, "/checks", {"card": uid, "key": key, "ok": bool(ok)})
    if ok:
        for c in db.rows("SELECT id,accept FROM cards WHERE uid=? AND type='id'", uid):
            if text not in c["accept"]:
                db.update("cards", c["id"], accept=[*c["accept"], text])
    return r


# ---------- a copy of everyone's progress ----------
def _write(path, data):
    """Replaces a file only once the new one is complete."""
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    os.replace(part, path)


def rounds(url, out, ids, fresh=False, what="rounds"):
    """Every ranked round, or every puzzle, one in a line. Only the new ones are asked for; all of them again after a decision changed old ones."""
    path, kept, last = out / f"{what}.jsonl", [], 0
    if path.exists() and not fresh:
        try:
            for l in path.read_text(encoding="utf-8").splitlines():
                r = json.loads(l)
                last = max(last, r["seq"])
                if r["player"] in ids:                           # a deleted account leaves this copy too
                    kept.append(r)
        except (ValueError, KeyError, TypeError):                # damaged: start over
            kept, last = [], 0
    after = last
    while after is not None:
        d = call("GET", url, f"/progress?what={what}&after={after}")
        if what not in d:                                        # a server from before version 1.3
            return 0
        kept += [r for r in d[what] if r["player"] in ids]
        after = d["next"]
    _write(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept).encode())
    return len(kept)


def save_progress(url, folder, today=None, fresh=False, more_files=None):
    """Saves players.csv, points.csv, rounds.jsonl and progress.json, and one dated copy a day. Returns the number of players."""
    base = Path(folder)
    if not base.is_dir():
        raise AIError("The folder for the progress copies can't be found. If it is on another drive, connect it, or choose a new folder.")
    ps, ds = players(url), call("GET", url, "/decks")["decks"]
    try:
        more = call("GET", url, "/progress")
    except AIError as e:
        if not missing(e):
            raise
        more = None
    out, names = base / FOLDER, {p["id"]: p["name"] for p in ps}
    day = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))

    def table(head, rows):
        t = io.StringIO()
        w = csv.writer(t, lineterminator="\r\n")
        w.writerow(head)
        w.writerows(rows)
        return t.getvalue().encode("utf-8-sig")
    st = {s["player"]: s for s in (more or {}).get("stats", [])}
    lists = {"players.csv": table(["Username", "Joined", "Last used", "Devices signed in", "Waiting for a new PIN", "Ranked rounds", "Answers", "Right"],
                                  ([p["name"], day(p["created"]), day(p["seen"]), p["devices"], "yes" if p["reset"] else "", *(st.get(p["id"], {}).get(k, 0) for k in ("rounds", "answers", "right"))] for p in ps))}
    if more:
        lists["points.csv"] = table(["Username", "Subject", "Points", "Answers", "Last played"], ([names[r["player"]], r["subject"], r["points"], r["answers"], day(r["last"])] for r in sorted([*more["ratings"], *({**x, "subject": "Crossword"} for x in more.get("crossword", []))], key=lambda r: (r["subject"], -r["points"])) if r["player"] in names))
    whole = json.dumps({"saved": time.strftime("%Y-%m-%d %H:%M:%S"), "server": url, "players": [{k: p[k] for k in ("id", "name", "created", "seen")} for p in ps],
                        "decks": [{k: d[k] for k in ("id", "name", "subject", "live", "version", "cards", "created", "updated")} for d in ds], **(more or {})}, indent=1, ensure_ascii=False).encode()
    try:
        (out / "history").mkdir(parents=True, exist_ok=True)
        for name, data in lists.items():
            _write(out / name, data)
        for name, data in (more_files or {}).items():
            _write(out / name, data)
        if more:
            rounds(url, out, set(names), fresh)
            rounds(url, out, set(names), fresh, "puzzles")
        _write(out / "progress.json", whole)
        _write(out / "history" / f"progress-{today or time.strftime('%Y-%m-%d')}.json", whole)
        dated = sorted(p for p in (out / "history").glob("progress-*.json") if re.fullmatch(r"progress-\d{4}-\d\d-\d\d\.json", p.name))
        for old in dated[:-KEEP]:
            old.unlink(missing_ok=True)
    except OSError as e:
        raise AIError(f"The progress could not be saved in that folder. Close players.csv and points.csv if they are open in Excel. ({e.strerror or type(e).__name__})")
    return len(ps)


class Keeper:
    """Saves the progress while the app is open: soon after it starts, then every half hour. It only downloads."""
    def __init__(self, db):
        self.db, self.lock, self.tried, self.fresh = db, threading.Lock(), 0, True

    def set(self, **kw):
        self.db.set(online={**self.db.settings()["online"], **kw})

    def save(self):
        with self.lock:
            self.tried = time.time()
            o = self.db.settings()["online"]
            try:
                self.feedback(o["url"])
                from . import feedback
                n = save_progress(o["url"], o["folder"], fresh=self.fresh, more_files={"feedback.json": feedback.copy(self.db)})
                self.fresh = False
            except AIError as e:
                self.set(problem=str(e))
                raise
            self.set(at=time.time(), problem="", players=n)
            self.look()
            return n

    def look(self):
        """Counts what players sent, so that the menu can show it."""
        url = self.db.settings()["online"]["url"]
        try:
            r = call("GET", url)
            self.usage(r.get("usage"))
            self.set(submitted=int(r.get("submitted") or 0), checks=int(r.get("checks") or 0) + int(r.get("words") or 0))
        except Full:
            self.usage(None, True)
        except AIError:
            pass

    def usage(self, u, full=False):
        """Notes how much of today's free limit is used. full: the server refused because nothing is left."""
        if u or full:
            old = self.db.settings()["usage"]
            self.db.set(usage={**(u or old), "at": time.time(), **({"full": int(time.time() // 86400)} if full else {})})

    def feedback(self, url):
        """Suggestions and reports. A problem with them must not stop the copy of the progress."""
        from . import feedback
        try:
            feedback.sync(self.db, url)
        except Full:
            self.usage(None, True)
        except AIError:
            pass

    def due(self):
        o = self.db.settings()["online"]
        return bool(o["url"] and o["folder"]) and time.time() - self.tried >= EVERY

    def run(self):
        time.sleep(15)
        while True:
            try:
                if self.due():
                    self.save()
                elif self.db.settings()["online"]["url"] and time.time() - self.tried >= EVERY:      # no folder chosen
                    self.tried = time.time()
                    self.feedback(self.db.settings()["online"]["url"])
                    self.look()
            except AIError:
                pass                                             # kept in the settings and shown on the Online page
            except Exception as e:
                self.set(problem=f"The progress could not be saved ({type(e).__name__}).")
            time.sleep(60)
