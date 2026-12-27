"""Local storage. Everything lives in one folder on this computer."""
import hashlib, json, os, sqlite3, sys, threading, time
from pathlib import Path


def data_dir():
    p = os.environ.get("REVIEWER_DATA")
    if p:
        base = Path(p)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ReviewerMaker"
    else:
        base = Path.home() / ".reviewermaker"
    (base / "pages").mkdir(parents=True, exist_ok=True)
    (base / "files").mkdir(exist_ok=True)
    return base


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS decks(id INTEGER PRIMARY KEY, name TEXT, local_only INTEGER DEFAULT 0, created REAL);
CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY, deck INTEGER REFERENCES decks(id) ON DELETE CASCADE,
  name TEXT, path TEXT, state TEXT DEFAULT 'queued', error TEXT DEFAULT '', note TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS pages(id INTEGER PRIMARY KEY, source INTEGER REFERENCES sources(id) ON DELETE CASCADE,
  no INTEGER, label TEXT, text TEXT, method TEXT, conf REAL, lines TEXT DEFAULT '[]', image TEXT,
  status TEXT DEFAULT 'ok', reasons TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS cards(id INTEGER PRIMARY KEY, deck INTEGER REFERENCES decks(id) ON DELETE CASCADE,
  page INTEGER REFERENCES pages(id) ON DELETE SET NULL, type TEXT, question TEXT, choices TEXT DEFAULT '[]',
  answer TEXT, accept TEXT DEFAULT '[]', correction TEXT DEFAULT '', explanation TEXT DEFAULT '',
  evidence TEXT DEFAULT '', topic TEXT DEFAULT '', difficulty INTEGER DEFAULT 1,
  status TEXT DEFAULT 'ok', reasons TEXT DEFAULT '[]', resolved TEXT DEFAULT '',
  seen INTEGER DEFAULT 0, correct INTEGER DEFAULT 0, last INTEGER, last_at REAL, created REAL);
CREATE TABLE IF NOT EXISTS batches(id INTEGER PRIMARY KEY, deck INTEGER REFERENCES decks(id) ON DELETE CASCADE,
  route TEXT, pages TEXT, mix TEXT, check2 INTEGER, status TEXT DEFAULT 'pending', error TEXT DEFAULT '',
  made INTEGER DEFAULT 0, dropped INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS answers(id INTEGER PRIMARY KEY, card INTEGER REFERENCES cards(id) ON DELETE CASCADE, at REAL,
  result TEXT, secs REAL, allowed REAL, base REAL, type TEXT, topic TEXT);
CREATE TABLE IF NOT EXISTS terms(id INTEGER PRIMARY KEY, uid TEXT UNIQUE, topic TEXT, shown TEXT, accept TEXT DEFAULT '[]', easy TEXT, medium TEXT, hard TEXT,
  source TEXT, credit TEXT DEFAULT '', evidence TEXT DEFAULT '', doubt TEXT DEFAULT '[]', status TEXT DEFAULT 'new', approved TEXT DEFAULT '', edited INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS suggestions(id TEXT PRIMARY KEY, player TEXT, name TEXT, at INTEGER, kind TEXT, state TEXT, reply TEXT DEFAULT '', changed INTEGER, about TEXT DEFAULT '{}', text TEXT,
  attached INTEGER DEFAULT 0, gone INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, player TEXT, name TEXT, at INTEGER, auto INTEGER, note TEXT DEFAULT '', data TEXT);
CREATE INDEX IF NOT EXISTS ix1 ON pages(source); CREATE INDEX IF NOT EXISTS ix2 ON cards(deck);
"""

DEFAULTS = {
    "route": "", "ollama_model": "", "device": "auto", "vram_limit": 0, "gemini_model": "auto",
    "gemini_consent": False, "use_office": True, "theme": "auto", "setup_done": False, "speed": {}, "make": {},
    "ocr": "cpu", "ocr_test": {}, "skip_steps": True, "news": "", "version": 1, "pace": "normal", "pace_own": True, "pages_news": {},
    "openai_model": "auto", "openai_consent": False, "claude_model": "auto", "claude_consent": False, "key_problem": {},      # {"gemini": what went wrong}
    "terms_pub": {},                                                                            # the crossword terms that were published last: see terms.py
    "feedback": {}, "usage": {},                                                                # what players sent, and how much of the free limit is used: see feedback.py
    "auto_check": True, "updates": {}, "trials": {}, "dismissed": [], "last_version": "",
    "online": {"url": "", "folder": "", "at": 0, "problem": "", "players": 0, "submitted": 0, "checks": 0},                                                  # your server: see online.py
}
JSON_COLS = {"lines", "reasons", "choices", "accept", "pages", "mix", "eqs", "opts", "doubt", "pub", "sent", "about", "data"}
NEW = {"batches": {"log": "TEXT DEFAULT ''"},                                            # columns added since version 1.0
       "decks": {"coverage": "TEXT DEFAULT ''", "uid": "TEXT DEFAULT ''",                # uid: a permanent ID. The row number can be used again after a deletion
                 "subject": "TEXT DEFAULT ''", "pub": "TEXT DEFAULT '{}'",               # pub: what was published last
                 "sent": "TEXT DEFAULT '{}'"},                                       # sent: which player sent this deck in
       "sources": {"role": "TEXT DEFAULT 'main'", "opts": "TEXT DEFAULT '{}'"},          # role: main or book
       "pages": {"eqs": "TEXT DEFAULT '[]'", "final": "INTEGER DEFAULT 0", "section": "TEXT DEFAULT ''",
                 "doubt": "TEXT DEFAULT '[]'", "second": "TEXT DEFAULT ''"},                                           # parts of a page that aren't certain: see doubts.py
       "cards": {"src": "TEXT DEFAULT ''", "note": "TEXT DEFAULT ''",
                 "aside": "TEXT DEFAULT ''", "keep": "INTEGER DEFAULT 0",                 # why a card was set aside, and whether you put it back
                 "uid": "TEXT DEFAULT ''",
                 "late": "INTEGER DEFAULT 0"}}                                            # how often time ran out


LAYOUT = 10                                                      # raise this when older data has to be brought up to date


class DB:
    def __init__(self, folder=None):
        self.dir = Path(folder) if folder else data_dir()
        self.lock = threading.RLock()
        self.con = sqlite3.connect(self.dir / "reviewer.db", check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.executescript(SCHEMA)
        # Work cut off by closing the app is marked so it can be redone.
        self.con.execute("UPDATE sources SET state='error', error='The app was closed while reading this file. Press Read again.' "
                         "WHERE state IN ('queued','reading','outline')")
        self.con.commit()
        self.upgrade()

    def upgrade(self):
        """Brings older data up to date, after saving a copy of it."""
        has = {t: {r[1] for r in self.con.execute(f"PRAGMA table_info({t})")} for t in NEW}
        v = self.settings()["version"]
        if v < LAYOUT and self.con.execute("SELECT 1 FROM decks").fetchone():
            self.backup()                                       # before anything else is touched
        for t, cols in NEW.items():
            for name, what in cols.items():
                if name not in has[t]:
                    self.con.execute(f"ALTER TABLE {t} ADD COLUMN {name} {what}")
        for t in ("decks", "cards"):                            # every new row gets its permanent ID by itself, whichever way it is added
            self.con.execute(f"CREATE TRIGGER IF NOT EXISTS {t}_uid AFTER INSERT ON {t} WHEN NEW.uid='' BEGIN "
                             f"UPDATE {t} SET uid=lower(hex(randomblob(16))) WHERE id=NEW.id; END")
        self.con.commit()
        if v >= LAYOUT:
            return
        for t, what in (("decks", "name"), ("cards", "question")):
            # Older rows get an ID worked out from what they are, so every copy of the same data, such as a backup, gets the same ones.
            for r in self.con.execute(f"SELECT id,created,{what} AS what FROM {t} WHERE uid=''").fetchall():
                uid = hashlib.sha256(json.dumps([t, r["id"], r["created"], r["what"]]).encode()).hexdigest()[:32]
                self.con.execute(f"UPDATE {t} SET uid=? WHERE id=?", (uid, r["id"]))
        self.con.commit()
        if v < 6:
            self.older(v)
        self.set(version=LAYOUT)

    def older(self, v):
        """Data from before version 2."""
        if v < 2:
            self.reorder()
        if v < 3:
            self.mend_ai_text()
        for c in self.rows("SELECT c.id, p.label, s.name FROM cards c JOIN pages p ON p.id=c.page JOIN sources s ON s.id=p.source WHERE c.src=''"):
            self.update("cards", c["id"], src=source_line(c["name"], c["label"]))
        from .repair import pages, upgrade
        pages(self)
        upgrade(self)

    def backup(self):
        """Saves a copy in the backups folder, before something that can't be undone."""
        (self.dir / "backups").mkdir(exist_ok=True)
        name, n = time.strftime("reviewer-%Y-%m-%d-%H%M%S"), 1
        path = self.dir / "backups" / f"{name}.db"
        while path.exists():                                    # two in the same second must not replace each other
            n += 1
            path = self.dir / "backups" / f"{name}-{n}.db"
        self.copy_to(path)

    def copy_to(self, path):
        """A complete copy in one file, including changes still waiting in the -wal file."""
        out = sqlite3.connect(path)
        try:
            with self.lock:
                self.con.backup(out)
            out.execute("PRAGMA journal_mode=DELETE")
        finally:
            out.close()

    def reorder(self):
        """Puts scanned text already stored into its proper reading order. The words stay the same."""
        from .reader import IN_PICTURES, join
        words = lambda t: sorted(t.replace("|", " ").split())
        for p in self.rows("SELECT id,text,method,lines FROM pages WHERE method IN ('ocr','mixed') AND status IN ('ok','unclear')"):
            if p["method"] == "ocr":
                old, new = p["text"], join(p["lines"])
                text = new
            elif IN_PICTURES in p["text"]:
                body, old = p["text"].split(IN_PICTURES, 1)
                new = join([l for l in p["lines"] if isinstance(l["c"], float)])       # OCR scores are decimals; stored text has 1
                text = body + IN_PICTURES + new
            else:
                continue
            if words(old) == words(new):
                self.update("pages", p["id"], text=text)

    def mend_ai_text(self):
        """Corrects words the AI misread on pages it re-read, where the first reading was sure."""
        from .cards import mend
        for p in self.rows("SELECT id,text,lines FROM pages WHERE method='ai' AND status IN ('ok','unclear')"):
            text = mend(p["text"], " ".join(l["t"] for l in p["lines"] if l["c"] >= 0.9))
            if text != p["text"]:
                self.update("pages", p["id"], text=text)

    def checkpoint(self):
        """Moves waiting changes into reviewer.db, so that file is complete by itself."""
        with self.lock:
            try:
                self.con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            except sqlite3.Error:
                pass

    def rows(self, sql, *a):
        with self.lock:
            out = [dict(r) for r in self.con.execute(sql, a)]
        for r in out:
            for k in JSON_COLS & r.keys():
                if isinstance(r[k], str):
                    r[k] = json.loads(r[k] or "[]")
        return out

    def row(self, sql, *a):
        r = self.rows(sql, *a)
        return r[0] if r else None

    def run(self, sql, *a):
        with self.lock:
            c = self.con.execute(sql, a)
            self.con.commit()
            return c.lastrowid

    @staticmethod
    def _enc(d):
        return {k: json.dumps(v, ensure_ascii=False) if k in JSON_COLS else v for k, v in d.items()}

    def insert(self, table, **d):
        d = self._enc(d)
        return self.run(f"INSERT INTO {table}({','.join(d)}) VALUES({','.join('?' * len(d))})", *d.values())

    def update(self, table, id, **d):
        d = self._enc(d)
        self.run(f"UPDATE {table} SET {','.join(k + '=?' for k in d)} WHERE id=?", *d.values(), id)

    def settings(self):
        s = dict(DEFAULTS)
        s.update({r["k"]: json.loads(r["v"]) for r in self.rows("SELECT * FROM settings")})
        return s

    def set(self, **kw):
        for k, v in kw.items():
            if k in DEFAULTS:
                self.run("INSERT OR REPLACE INTO settings VALUES(?,?)", k, json.dumps(v))

    def deck_pages(self, deck):
        """Every page of a deck, the main sources first and the books after them."""
        return self.rows("SELECT p.*, s.name AS source_name, s.role AS role FROM pages p JOIN sources s ON s.id=p.source "
                         "WHERE s.deck=? ORDER BY s.role='book', s.id, p.no", deck)


def source_line(name, label, section=""):
    """Where a card comes from, kept on the card itself so it stays even if the file is removed."""
    return f"{' '.join(Path(name).stem.replace('_', ' ').split())}, {label[:1].lower() + label[1:]}" + (f", {section}" if section else "")


def now():
    return time.time()
