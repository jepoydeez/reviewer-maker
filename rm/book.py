"""Picks pages from a book: reads its contents, matches printed page numbers to PDF pages, and suggests sections
for a coverage list. The book file is only ever read."""
import math, re
from collections import Counter
from difflib import SequenceMatcher
from .reader import PDFIUM, ReadError, join, ocr_image, rows, tokens
from . import equations

SKIP = re.compile(r"^(questions? for discussion|(end.of.chapter |review |homework |practice )?(problems|exercises)|review questions|references|bibliography|further reading|"
                  r"suggested (reading|references)|(literature|references) cited|general references)\b", re.I)
IGNORE = re.compile(r"^(solution\b|solution [ivx]+$|example\b|ex\.\s)", re.I)
FRONT = re.compile(r"^(cover|title page|copyright|dedication|(table of )?contents|preface|about the authors?|index|(author|subject) index|back cover|foreword|acknowledge?ments?)\b", re.I)
NUMBER = re.compile(r"^(?:\u00a7+\s*|section\s+)?(\d+(?:\s?\.\s?\d+)+\s?[A-Z]?|\d+[A-Z]?(?=\s*[.:]?\s+[A-Z]))[.:]?\s+(?=\S)", re.I)
CHAPTER = re.compile(r"^\s*chap\w*\s+(\d+|[ivxl]+)\b[\s:.\u2013-]*", re.I)
NOT_LINE = re.compile(r"[\s.\u2026\u00b7_]+$")


def split_title(title):
    """("10.2", "Heat Conduction ...", is it a chapter)"""
    t = " ".join(title.replace("\r", " ").replace("\n", " ").split())
    t = re.sub(r"^(\u00a7*\s*\d+\.\d+)\s?[O\u00b0\u25cb\u25e6\u2022\u00ba](?=\s)", r"\1", t)           # a small circle that marks optional sections
    t = re.sub(r"^(chap\w*\s+\d+)(?=[A-Z])", r"\1 ", t, flags=re.I)
    t = re.sub(r"^[S$](?=\d+\.\d+\s?[A-Z])", "\u00a7", t)                                # what OCR makes of the section sign
    t = re.sub(r"^(\u00a7*\s*\d+\.\d+)(?=[A-Z]{3})", r"\1 ", t)
    if m := CHAPTER.match(t):
        return m.group(1), t[m.end():].strip() or t, True
    if m := NUMBER.match(t):
        return m.group(1).replace(" ", ""), t[m.end():].strip(), "." not in m.group(1)
    return "", t, False


# ---------- opening the book ----------
class Book:
    """The text layer of a book, read once. Scanned pages are read by OCR, one at a time, only when asked for."""
    def __init__(self, path, progress=lambda a, b: None, cancelled=lambda: False):
        import pypdfium2 as pdfium
        try:
            with PDFIUM:
                self.pdf = pdfium.PdfDocument(str(path))
                self.n = len(self.pdf)
        except pdfium.PdfiumError as e:
            raise ReadError("This PDF is password-protected. Save an unlocked copy, then add that." if "password" in str(e).lower() else
                            "This PDF could not be opened. It may be damaged.")
        self.text, self.cancelled, self.seen = [], cancelled, {}
        for i in range(self.n):
            if i % 25 == 0:
                progress(i, self.n)
                if cancelled():
                    break
            with PDFIUM:
                p = self.pdf[i]
                tp = p.get_textpage()
                self.text.append(equations.readable(tp.get_text_bounded().replace("\r", "")))
                tp.close(); p.close()
        self.text += [""] * (self.n - len(self.text))
        full = sum(sum(c.isalnum() for c in t) > 150 for t in self.text)
        self.scanned = full < 0.4 * self.n

    def close(self):
        with PDFIUM:
            self.pdf.close()

    def page(self, i):
        """The text of a page, by OCR if the PDF holds none."""
        if not 0 <= i < self.n:
            return ""
        if sum(c.isalnum() for c in self.text[i]) > 40 or not self.scanned:
            return self.text[i]
        if i not in self.seen:
            with PDFIUM:
                p = self.pdf[i]
                img = p.render(scale=1600 / max(p.get_size())).to_pil()
                p.close()
            self.seen[i] = ocr_image(img)
        return join(self.seen[i])

    def contents(self, i):
        """The text of a contents page, one column after the other. On a scan, a row can hold entries from two columns."""
        text = self.page(i)
        ls = self.seen.get(i)
        if not ls:
            return text
        mids = [x / 100 for x in range(35, 66)]
        cross = {x: sum(l["b"][0] < x - .004 and l["b"][2] > x + .004 for l in ls) for x in mids}
        x = min(mids, key=lambda x: (cross[x], abs(x - .5)))
        sides = [[l for l in ls if (l["b"][0] + l["b"][2]) / 2 < x], [l for l in ls if (l["b"][0] + l["b"][2]) / 2 >= x]]
        if cross[x] > 0.05 * len(ls) or min(map(len, sides)) < 0.25 * len(ls):
            sides = [ls]
        return "\n".join(" ".join(l["t"] for l in r) for side in sides for r in rows(side))


# ---------- the contents ----------
def from_bookmarks(book):
    out = []
    with PDFIUM:
        for b in book.pdf.get_toc(max_depth=8):
            d = b.get_dest()
            i = d.get_index() if d else None
            if i is not None and b.get_title().strip():
                out.append({"level": b.level, "title": " ".join(b.get_title().split()), "at": i})
    pages = {e["at"] for e in out}
    return out if len(out) >= 8 and len(pages) >= 6 else []


HEAD = re.compile(r"^\W*(?:[ivxlc\d]+\s+)?(table of )?contents\W*(?:[ivxlc\d]+)?\W*$", re.I)
ENTRY = re.compile(r"^(.*?[A-Za-z\u201d)].*?)[\s.\u2026\u00b7_|]*?[\s.\u2026\u00b7_|](\d{1,4})\s*$")


def contents_pages(book):
    """The printed contents pages, near the front of the book."""
    first = None
    limit = min(book.n, 45)
    for i in range(limit):
        if book.cancelled():
            return []
        lines = [l.strip() for l in book.contents(i).split("\n") if l.strip()]
        if any(HEAD.match(l) for l in lines[:4] + lines[-2:]):
            first = i; break
    if first is None:
        return []
    out = [first]
    for i in range(first + 1, min(book.n, first + 40)):
        lines = [l.strip() for l in book.contents(i).split("\n") if l.strip()]
        if len(lines) < 4:
            if len(out) > 1 and not lines:
                continue
            break
        good = sum(bool(ENTRY.match(l) or NUMBER.match(l) or CHAPTER.match(l)) for l in lines)
        if good < 0.4 * len(lines) and not any(HEAD.match(l) or re.match(r"^([ivxlc]+\s+)?contents\b|\bcontents(\s+[ivxlc]+)?$", l, re.I) for l in lines[:3]):
            break
        out.append(i)
    return out


def from_print(book, pages):
    """Entries printed on the contents pages. "at" is unknown until the page numbers are matched."""
    out, held = [], ""
    numbered = 0
    for i in pages:
        for l in book.contents(i).split("\n"):
            for part in l.split(" | ") if l.count(" | ") and len(re.findall(r"\s\d{1,4}(?=\s*(?:\||$))", l)) > 1 else [l.replace(" | ", " ")]:
                t = " ".join(part.split())
                if not t or HEAD.match(t) or re.fullmatch(r"[ivxlc]+|\d+", t, re.I) or re.fullmatch(r"([ivxlc]+ )?contents( [ivxlc]+)?", t, re.I) or re.match(r"^part\s+([ivx]+|\w+)\b(?!.*\d$)", t, re.I):
                    continue
                starts = bool(NUMBER.match(t) or CHAPTER.match(t) or re.match(r"^(Ex\.|Example|Questions|Problems|References|Appendix|Preface|Index|Notation|About|Summary)\b", t))
                if starts and held:
                    out.append((held, None)); held = ""
                t = (held + " " + t).strip()
                held = ""
                m = ENTRY.match(t)
                if m:
                    out.append((m.group(1), int(m.group(2)))); numbered += 1
                elif len(t) < 180:
                    held = t
    if held:
        out.append((held, None))
    entries = []
    for t, no in out:
        t = NOT_LINE.sub("", t)
        num, name, chapter = split_title(t)
        if no is None and not num:
            continue
        entries.append({"level": 0 if chapter else num.count(".") + bool(re.search(r"\d[A-Z]$", num)) if num else 1, "title": t, "printed": no, "at": None})
    last = {}
    for e in entries:                                   # OCR reads the circle that marks an optional section as a zero: 4.20 after 4.1 is 4.2
        if m := re.match(r"^(\u00a7*\s*)(\d+)\.(\d)0(?=\s)", e["title"]):
            if last.get(m.group(2), 0) in (int(m.group(3)) - 1, int(m.group(3)) - 2):
                e["title"] = m.group(1) + f"{m.group(2)}.{m.group(3)}" + e["title"][m.end():]
        if m := re.match(r"^\u00a7*\s*(\d+)\.(\d+)(?=\s)", e["title"]):
            last[m.group(1)] = int(m.group(2))
    if numbered < 0.3 * max(1, len(entries)):           # an e-book's contents, without page numbers
        for e in entries:
            e["printed"] = None
    return entries if len(entries) >= 6 else []


# ---------- printed page numbers ----------
def printed_on(text):
    """Numbers at the very top or bottom of a page, where page numbers are printed."""
    ls = [" ".join(l.replace("|", " ").split()) for l in text.split("\n") if l.strip()]
    out = set()
    for l in ls[:2] + ls[-2:]:
        for m in re.finditer(r"^(\d{1,4})\b(?![.\d]*\d)|(?<![.\d-])\b(\d{1,4})$", l):
            out.add(int(m.group(1) or m.group(2)))
    return out


def page_numbers(book, samples=14):
    """{PDF page: printed number}. Plates and inserts can shift the numbering, so it is worked out in stretches."""
    labels = {}
    with PDFIUM:
        for i in range(book.n):
            l = book.pdf.get_page_label(i) or ""
            if l.isdigit():
                labels[i] = int(l)
    if len(labels) > 0.5 * book.n and len({i - v for i, v in labels.items()}) <= 6 and any(i - v for i, v in labels.items()):
        return labels, "the PDF's own page labels"
    if book.scanned:
        picks = sorted({round(book.n * (k + 1) / (samples + 1)) for k in range(samples)})
        found = {i: printed_on(book.page(i)) for i in picks if not book.cancelled()}
    else:
        found = {i: printed_on(t) for i, t in enumerate(book.text)}
    shifts = Counter(i - v for i, vs in found.items() for v in vs if -30 <= i - v <= 120)
    if not shifts:
        return {}, ""
    best = shifts.most_common(1)[0]
    if best[1] < max(3, 0.3 * len(found)):
        return {}, ""
    out, now = {}, None
    for i in range(book.n):
        here = {i - v for v in found.get(i, ())} & {k for k, c in shifts.items() if c >= max(2, 0.04 * len(found))}
        if here:
            now = now if now in here else min(here, key=lambda k: -shifts[k])
        k = now if now is not None else best[0]
        if i - k > 0:
            out[i] = i - k
    return out, "the numbers printed on the pages"


# ---------- finding a heading on its page ----------
squash = lambda s: "".join(tokens(s))


def heading_at(text, num, name, chapter=False):
    """How far down the page a heading is (0 to 1), or None. Running titles in the top and bottom line don't count,
    unless the page starts with the heading itself."""
    ls = [l.replace(" | ", " ").strip() for l in text.split("\n") if l.strip()]
    want, n = squash(name), len(ls)
    if not want and not num:
        return None
    for i in range(n):
        for k in (1, 2, 3):
            t = " ".join(ls[i:i + k])
            if len(t) > 1.8 * len(name) + 40:
                break
            hnum, hname, hch = split_title(t)
            got = squash(hname)
            alike = got and want and (got == want or (min(len(got), len(want)) > 6 and SequenceMatcher(None, got, want, autojunk=False).ratio() >= 0.86))
            if num:
                same = hnum.upper() == num.upper() and (alike or not want)
                if chapter and not same:
                    same = bool(re.match(rf"chap\w*\s+{re.escape(num)}\b", t, re.I)) and (i <= 3) or alike and i <= 6
            else:
                same = alike and len(t) < len(name) + 12
            if same:
                tail = re.search(r"\s\d{1,4}$", ls[i]) or re.match(r"^\d{1,4}\s", ls[i])
                if i == 0 and tail and not chapter:            # "§10.2 Heat Conduction ... 293" at the top is a running title
                    continue
                return i / max(1, n)
    return None


def is_list(text):
    """A page that lists sections (the contents, or the outline a chapter opens with), so a title on it is not the heading."""
    ls = [bool(NUMBER.match(l.strip()) and "." in split_title(l)[0] and len(equations.words(split_title(l)[1])) >= 2) for l in text.split("\n") if l.strip()]
    return any(sum(ls[i:i + 8]) >= 4 for i in range(len(ls)))


def seek(text, num, name, chapter=False):
    """heading_at, but on a page that opens a chapter with a list of its sections, only a title that comes back after the list counts."""
    if not num or chapter or not is_list(text):
        return heading_at(text, num, name, chapter)
    ls = [l for l in text.split("\n") if l.strip()]
    hits = [i for i, l in enumerate(ls) if split_title(l)[0].upper() == num.upper()]
    if len(hits) < 2:
        return None
    y = heading_at("\n".join(ls[hits[0] + 1:]), num, name)
    return None if y is None else (hits[0] + 1 + y * (len(ls) - hits[0] - 1)) / len(ls)


def locate(book, entries, printed, after=0, check=lambda e: True):
    """Gives every entry its PDF page, and checks it by looking for the heading there. after: the first page past the contents."""
    back = {}
    for i, v in printed.items():
        back.setdefault(v, i)
    order = sorted(printed.items(), key=lambda x: x[1])
    for e in entries:
        if book.cancelled():
            return
        num, name, chapter = split_title(e["title"])
        e.update(num=num, name=name, chapter=chapter, found=None, top=False)
        guess = e["at"]
        if guess is None and e.get("printed") is not None:
            guess = back.get(e["printed"])
            if guess is None and order:                   # number not seen on any page: count from the nearest one that was
                near = min(order, key=lambda x: abs(x[1] - e["printed"]))
                guess = near[0] + e["printed"] - near[1]
        if IGNORE.match(e["title"]) or (not num and not SKIP.match(e["title"])):
            e["at"] = guess
            continue
        if not check(e):
            e["at"] = guess
            continue
        if guess is None:                                 # no page number at all: see below
            continue
        else:
            reach = 2 if book.scanned else 4
            span = sorted((i for i in range(guess - reach, guess + reach + 1) if 0 <= i < book.n), key=lambda i: (abs(i - guess), i))
        for i in span:
            y = seek(book.page(i), num, name, chapter)
            if y is None and SKIP.match(e["title"]):
                y = next((0.5 for l in book.page(i).split("\n") if is_end(l) and squash(name)[:8] == squash(l)[:8]), None)
            if y is not None:
                e.update(at=i, found=True, top=y < 0.12)
                break
        else:
            e.update(at=max(0, min(book.n - 1, guess)), found=False)
    if not book.scanned:
        search(book, [e for e in entries if e["at"] is None and e["num"]], after)


def search(book, entries, after):
    """Finds headings by their text alone, for contents without page numbers. The headings must come in the same order as
    in the contents, so a stray match (a title quoted in another chapter) can't pull the rest along."""
    where = {}
    for i in range(after, book.n):
        for l in {x.strip() for x in book.text[i].split("\n")}:
            num, _, _ = split_title(l) if l[:1].isdigit() or l[:1] in "\u00a7Cc" else ("", "", False)
            if num:
                where.setdefault(num.upper(), []).append(i)
    spots = []
    for k, e in enumerate(entries):
        for i in where.get(e["num"].upper(), ())[:12]:
            y = seek(book.text[i], e["num"], e["name"], e["chapter"])
            if y is not None:
                spots.append((k, i, y))
    best, back = [], []                                    # the longest run of matches that keeps both orders
    for b, (k, i, y) in enumerate(spots):
        a = max((a for a in range(b) if spots[a][0] < k and spots[a][1:] <= (i, y)), key=lambda a: best[a], default=None)
        best.append(1 + (best[a] if a is not None else 0)); back.append(a)
    b = max(range(len(spots)), key=lambda x: best[x], default=None)
    while b is not None:
        k, i, y = spots[b]
        entries[k].update(at=i, found=True, top=y < 0.12)
        b = back[b]


# ---------- sections and their page ranges ----------
def ends_with_problems(book, a, b):
    """The first page from a to b where the problems or references start, or None."""
    for i in range(a, b + 1):
        for l in book.text[i].split("\n"):
            if is_end(l):
                return i
    return None


def sections(book, entries):
    """The numbered sections of the book, each with its first and last PDF page, and the parts to leave out."""
    use = [e for e in entries if e.get("at") is not None and not IGNORE.match(e["title"])]
    use = [e for i, e in enumerate(use) if e["num"] or SKIP.match(e["title"]) or FRONT.match(e["title"]) or e["level"] == 0]
    out, chapter = [], ""
    for k, e in enumerate(use):
        skip, front = bool(SKIP.match(e["title"])), bool(FRONT.match(e["title"]))
        if e["chapter"] or (e["level"] == 0 and not e["num"]):
            chapter = e["title"] if not front else ""
        nxt = use[k + 1] if k + 1 < len(use) else None
        later = next((x for x in use[k + 1:] if not (e["num"] and x["num"].startswith(e["num"]) and x["num"] != e["num"])), None)
        inner = bool(nxt and later is not nxt)                                      # it has sections of its own
        end = book.n - 1 if later is None else later["at"] - 1 if later["top"] and later["at"] > e["at"] else later["at"]
        row = {"id": len(out), "num": e["num"], "name": e["name"], "title": e["title"], "chapter": chapter, "is_chapter": e["chapter"], "first": e["at"], "last": max(e["at"], end),
               "found": e["found"], "skip": skip, "front": front, "inner": inner}
        if not skip and not front and not inner and not e["chapter"] and not book.scanned and row["last"] > row["first"]:
            p = ends_with_problems(book, row["first"], row["last"])
            if p is not None and p < row["last"]:
                out.append(row)
                out.append({**row, "id": len(out), "num": "", "name": "Problems and references", "title": "Problems and references", "first": p, "last": row["last"], "skip": True, "found": True})
                row["last"] = p
                continue
        out.append(row)
    return out


# ---------- the coverage list ----------
GROUP = re.compile(r"^(?:#+\s*)?((lesson|chapter|unit|module|week|topic|part|lecture)\s+(?:\d[\w.]*|[ivx]+|one|two|three|four|five|six)\b.*)$", re.I)
ITEM = re.compile(r"^\s*(?:\d{1,2}[.)]|[a-z][.)]|[-*\u2022\u2013\uf0b7])\s+(.*)$")


def coverage_items(text):
    """[{"lesson", "n", "text"}] from a pasted list. Lines that carry on from the one above are joined to it."""
    out, lesson, n = [], "", 0
    lines = (text or "").replace("\r", "").split("\n")
    listed = any(ITEM.match(l) for l in lines)
    for l in lines:
        if not l.strip():
            continue
        if m := ITEM.match(l):
            n += 1
            out.append({"lesson": lesson, "n": n, "text": m.group(1).strip()})
        elif m := GROUP.match(l if not listed or not out or not l[:1].isspace() else ""):
            lesson, n = m.group(1).strip(), 0
        elif listed and out and (l[:1].isspace() or out[-1]["lesson"] == lesson and n and not l.strip().isupper()):
            out[-1]["text"] += " " + l.strip()
        elif not listed:
            n += 1
            out.append({"lesson": lesson, "n": n, "text": l.strip()})
    return out


# ---------- matching ----------
PLAIN = set("""a an and are as at be been by can do does for from has have how in into is it its may not of on or that the their them then there these
they this those to was were what when where which who why will with than such used use using vs versus only when about part first most accurate strictly
meaning effect purpose terms term four three two example examples item section sections reading assigned assignment lesson high low between""".split())
STEMS = [(r"ivit(y|ies)$", "ive"), (r"(ation|ating|ated|ates|ate|ations)$", ""), (r"(ional|ions|ion|ing|ive|ed|es|s|al|ic|ity)$", "")]
ALIAS = {"generation": "source", "generated": "source", "sources": "source", "unsteady": "unsteady", "transient": "unsteady", "gurney": "chart", "lurie": "chart", "charts": "chart",
         "lumped": "lumped", "rod": "cylinder", "cylinders": "cylinder", "slab": "slab", "wall": "slab", "walls": "slab", "plate": "slab", "spherical": "sphere", "spheres": "sphere",
         "cylindrical": "cylinder", "layers": "layer", "multilayer": "layer", "electrical": "electr", "electrons": "electron", "conductors": "conduct", "conductor": "conduct"}


def root(w):
    if w in ALIAS:
        return ALIAS[w]
    for a, b in STEMS:
        if len(w) > 5 and re.search(a, w):
            return re.sub(a, b, w)[:8]
    return w[:8]


GENERIC = {root(w) for w in "state introduction analysis method methods system systems general basic basics concept concepts overview principle principles process processes equation equations".split()}


def terms(s):
    ws = [w for w in tokens(re.sub(r"(?<=\w)-(?=\w)", " ", s or "")) if not w[0].isdigit() and len(w) > 2 and w not in PLAIN]
    return [root(w) for w in ws]


def plain_words(text):
    return {ALIAS.get(w, w) for w in tokens(re.sub(r"(?<=\w)-(?=\w)", " ", text or ""))}


def opposites(texts):
    """Words of these texts that say the opposite of each other, both ways: unsteady and steady, irreversible and reversible."""
    ws = {w for t in texts for w in plain_words(t)} | {"steady"}
    out = {}
    for w in ws:
        for p in ("un", "non", "in", "ir", "im", "il", "dis"):
            if w.startswith(p) and len(w) - len(p) >= 5 and w[len(p):] in ws:
                out.setdefault(w, set()).add(w[len(p):]); out.setdefault(w[len(p):], set()).add(w)
    return out


def named_sections(item):
    """Section numbers written in a coverage item, such as "Sections 10.3-10.5"."""
    out = []
    for m in re.finditer(r"\bsect(?:ion|ions|\.)?\s*((?:\d+\.\d+[A-Z]?(?:\s*(?:-|\u2013|to|,|and|&)\s*)*)+)", item, re.I):
        parts = re.findall(r"\d+\.\d+[A-Z]?|-|\u2013|to", m.group(1))
        for k, x in enumerate(parts):
            if x in ("-", "\u2013", "to") and 0 < k < len(parts) - 1:
                a, b = parts[k - 1], parts[k + 1]
                if a.split(".")[0] == b.split(".")[0] and a.split(".")[1].isdigit() and b.split(".")[1].isdigit():
                    out += [f"{a.split('.')[0]}.{v}" for v in range(int(a.split(".")[1]), int(b.split(".")[1]) + 1)]
            elif x[0].isdigit():
                out.append(x)
    return list(dict.fromkeys(out))


def is_this_book(item, front):
    """Whether an item that names section numbers means this book. front: the text of its first pages."""
    names = [w for w in re.findall(r"\b[A-Z][A-Za-z]{2,}\b", re.sub(r"\bSect\w*", "", item)) if w.lower() not in ("assigned", "read", "reading", "see", "lesson", "book", "chapter")]
    return not names or any(re.search(rf"\b{re.escape(w)}\b", front, re.I) for w in names)


def match(items, rows, texts, front=""):
    """[{"item", "sections": [row ids], "why"}]. Compares words, weighing the rare ones most, first in titles and then in the text."""
    leaf = [r for r in rows if not (r["skip"] or r["front"] or r["inner"] or r["is_chapter"]) and r["num"]]
    leaf = [r for r in leaf if not re.search(r"chapter objectives", r["name"], re.I)]
    if not leaf:
        return [{"item": k, "sections": [], "why": ""} for k in range(len(items))]
    title = {r["id"]: Counter(terms(r["name"])) for r in leaf}
    up = {r["id"]: set(terms(next((p["name"] for p in rows if p["inner"] and p["num"] and r["num"].startswith(p["num"]) and p["num"] != r["num"] and not p["is_chapter"]), "")) + terms(CHAPTER.sub("", r["chapter"]))) for r in leaf}
    body = {r["id"]: Counter(terms("\n".join(texts[r["first"]:r["last"] + 1]))) for r in leaf}
    size = {k: sum(v.values()) or 1 for k, v in body.items()}
    average = sum(size.values()) / len(size)
    N = len(leaf)
    has = Counter(t for r in leaf for t in body[r["id"]].keys() | title[r["id"]].keys() | up[r["id"]])
    idf = lambda t: math.log(1 + (N - has[t] + .5) / (has[t] + .5)) if has[t] else 0.0
    names = Counter(t for r in leaf for t in title[r["id"]].keys())
    rare = lambda t: math.log(1 + N / (1 + names[t]))

    def score(words, r, course):
        k, s = r["id"], 0.0
        for t, w in words.items():
            f = body[k][t]
            s += w * idf(t) * f * 2.2 / (f + 1.2 * (.25 + .75 * size[k] / average))
            s += w * rare(t) * (1.6 if t in title[k] else 0.35 if t in up[k] else 0)
        return s * 0.87 ** min(4, sum(t not in course for t in title[k]))          # a title about other things is likely another topic

    heads = lambda lesson: terms(re.sub(r"^\w+\s+[\w.]+\b[:.]?", "", lesson))

    def weigh(item):
        """The item's words: the topic before the colon counts double, and the lesson's title helps a little."""
        words = Counter({t: 1.0 for t in terms(item["text"])})
        for t in heads(item["lesson"]):
            words[t] = max(words[t], 0.5)
        for t in terms(re.split(r"[:.(]", item["text"])[0]):
            words[t] = 2.0
        return words

    pairs = opposites([r["name"] for r in rows] + [CHAPTER.sub("", r["chapter"]) for r in leaf] + [i["text"] for i in items])
    over = {r["id"]: " ".join(p["name"] for p in rows if p["num"] and r["num"].startswith(p["num"]) and p["num"] != r["num"] and not p["is_chapter"]) for r in leaf}
    common = {t for t in names if names[t] > max(4, 0.04 * N)}

    def against(text, r):
        """A section on steady conduction isn't about unsteady conduction, however many words they share. Its title decides, and if that
        doesn't say, the heading and the chapter it stands under. An item that names both sides fits either."""
        a = plain_words(text)
        for t in (r["name"], over[r["id"]], CHAPTER.sub("", r["chapter"])):
            b = plain_words(t)
            sides = {w for w in b if w in pairs}
            if any(o in b and w not in b and o not in a for w in a for o in pairs.get(w, ())):
                return True
            if sides & a:
                return False
        return False

    def lacking(text, hit):
        """The parts of an item that none of its sections is about."""
        out = []
        for part in re.split(r"[,;:().]| and | or | vs |/", re.sub(r"\betc\b\.?|\bvice[- ]versa\b", " ", text)):
            ws = {t for t in terms(part) if t not in GENERIC and has[t] <= 0.5 * N}
            if ws and not any(all(t in title[i] or body[i][t] > 1 or t in up[i] for t in ws) for i in hit):
                out.append(" ".join(part.split()))
        return list(dict.fromkeys(out))

    # A course uses a few chapters. Letting every item vote first keeps "shell balance" out of the momentum and mass chapters.
    about = {i["lesson"]: set(heads(i["lesson"])) | {t for j in items if j["lesson"] == i["lesson"] for t in terms(j["text"])} for i in items}
    raw = [None if named_sections(i["text"]) else {r["id"]: score(weigh(i), r, about[i["lesson"]]) * (0.1 if against(i["text"], r) else 1) for r in leaf} for i in items]
    chapter = {r["id"]: r["chapter"] for r in leaf}
    votes, by_lesson = Counter(), {}
    for item, got in zip(items, raw):
        if got:
            top = max(got.values()) or 1
            for c in set(chapter.values()):
                v = (max(x for k, x in got.items() if chapter[k] == c) / top) ** 2
                votes[c] += v
                by_lesson.setdefault(item["lesson"], Counter())[c] += v
    share = lambda c, v: v[c] / (max(v.values()) or 1)

    out = []
    for k, item in enumerate(items):
        want = named_sections(item["text"])
        if want:
            mine = is_this_book(item["text"], front)
            hit = [r["id"] for r in rows if r["num"] in want and not r["skip"]] if mine else []
            out.append({"item": k, "sections": hit, "why": "named in your list" if hit else "" if mine else "names another book"})
            continue
        words, mine = weigh(item), by_lesson[item["lesson"]]
        near = {c: 0.65 * share(c, votes) + 0.35 * share(c, mine) for c in set(chapter.values())}
        # An item can be the only one about its chapter (radiation, say). A strong match on the topic itself is enough then.
        best_raw = max(leaf, key=lambda r: raw[k][r["id"]])
        head = set(terms(re.split(r"[:.(]", item["text"])[0]))
        if raw[k][best_raw["id"]] >= 0.5 * sum(w * (idf(t) * 1.6 + rare(t) * 0.8) for t, w in words.items()) and head and head & title[best_raw["id"]].keys() - common and head <= title[best_raw["id"]].keys() | up[best_raw["id"]]:
            near[best_raw["chapter"]] = max(near[best_raw["chapter"]], 0.9)
        fit = {r["id"]: raw[k][r["id"]] * near[r["chapter"]] ** 2 * (0.6 if "summary" in r["name"].lower() else 1) for r in leaf}
        ranked = sorted(leaf, key=lambda r: -fit[r["id"]])
        first = ranked[0]
        full = sum(w * (idf(t) * 1.6 + rare(t) * 0.8) for t, w in words.items()) or 1
        said = set(terms(item["text"]))
        own = lambda r: sum(words[t] for t in title[r["id"]] if t in said)               # words of the item itself, not of its lesson
        unknown = sum(w * math.log(1 + N) for t, w in words.items() if t in said and not has[t])        # words this book never uses
        full += unknown
        level, best = raw[k][first["id"]] / full, fit[first["id"]]
        topic = sorted((t for t, w in words.items() if w == 2.0 and has[t]), key=lambda t: has[t])[:2]
        telling = any(has[t] <= max(2, 0.01 * N) and body[first["id"]][t] for t in topic)             # "lumped" is in one section of the book
        alone = {t: w for t, w in words.items() if t in said}                 # the lesson's title may help, but can't make a match by itself
        level2 = score(alone, first, about[item["lesson"]]) / (sum(w * (idf(t) * 1.6 + rare(t) * 0.8) for t, w in alone.items()) + unknown or 1)
        sure = level >= 0.28 and level2 >= 0.2 and (near[first["chapter"]] >= 0.45 or level >= 0.65) and (own(first) > 0 or telling or level >= 0.45)
        hit = [r["id"] for r in ranked[:6] if fit[r["id"]] >= 0.75 * best and (r is first or own(r) > 0 or topic and all(body[r["id"]][t] > 1 for t in topic))][:3] if sure else []
        # A section named after the lesson itself (Unsteady heat conduction) holds most of its items, if only a few sections are.
        for t in set(heads(item["lesson"])):
            named = [r for r in leaf if t in title[r["id"]]]
            if 0 < names[t] <= max(4, 0.01 * N) and not hit:
                hit += [r["id"] for r in named if near[r["chapter"]] >= 0.75 and
                        score(alone, r, about[item["lesson"]]) / (sum(w * (idf(t) * 1.6 + rare(t) * 0.8) for t, w in alone.items()) or 1) >= 0.05][:2]
        # An item can list several topics ("series, parallel, hollow cylinder"). Each one may have a section of its own.
        for part in re.split(r"[,;:().]| and | or | vs ", item["text"]):
            ws = set(terms(part))
            if not ws or not all(has[t] for t in ws):
                continue
            for r in ranked:
                if near[r["chapter"]] >= 0.4 and r["id"] not in hit and ws <= title[r["id"]].keys() and "summary" not in r["name"].lower() \
                        and min(names[t] for t in ws) <= max(4, 0.04 * N) and fit[r["id"]] >= 0.08 * best and not against(item["text"], r) and len(hit) < 6:
                    hit.append(r["id"]); break
        order = {r["id"]: i for i, r in enumerate(rows)}
        out.append({"item": k, "sections": sorted(hit, key=order.get), "why": "", "score": round(level, 2), "lacks": lacking(item["text"], hit) if hit else []})
    return out


# ---------- the whole thing ----------
def outline(path, progress=lambda a, b, m="": None, cancelled=lambda: False):
    """Everything needed to show the choice: sections with page ranges, printed numbers, and how each was found."""
    book = Book(path, lambda a, b: progress(a, b, "Reading the book's text"), cancelled)
    try:
        progress(0, 0, "Reading the contents")
        entries, how, after = from_bookmarks(book), "bookmarks", 0
        if not entries:
            pages = contents_pages(book)
            after = max(pages, default=-1) + 1
            entries, how = from_print(book, pages), "scanned contents" if book.scanned else "printed contents"
            if not entries:
                how = "none"
        progress(0, 0, "Matching page numbers")
        printed, numbers_from = page_numbers(book)
        # Reading a scanned page takes time, so in a scan the headings are checked for the suggested sections only (see verify).
        locate(book, entries, printed, after, (lambda e: False) if book.scanned and printed else lambda e: True)
        if how != "bookmarks" and entries and sum(e.get("at") is not None for e in entries) < 0.4 * len(entries):
            entries, how = [], "none"
        rows = sections(book, entries)
        checked = [r for r in rows if r["found"] is not None]
        front = "\n".join(book.page(i) for i in range(min(4, book.n)))
        if cancelled():
            return None
        return {"pages": book.n, "how": how, "numbers_from": numbers_from, "printed": {str(i): v for i, v in printed.items()}, "sections": rows, "front": front[:6000],
                "scanned": book.scanned, "checked": sum(bool(r["found"]) for r in checked), "to_check": len(checked)}, book.text
    finally:
        book.close()


def is_end(line):
    """A line where the problems or references start: a heading of its own, or in capitals before the first problem."""
    l = line.strip()
    return bool(SKIP.match(l) and len(l) < 40 and not re.search(r"\s\d{1,4}$", l) or re.match(r"(PROBLEMS|QUESTIONS FOR DISCUSSION|REFERENCES)\b(?!\s\d{1,4}$)", l))


def verify(path, o, ids, progress=lambda a, b, m="": None, cancelled=lambda: False):
    """Checks the headings of some sections of a scanned book, and of the sections that end them. Changes o."""
    book = Book(path)
    try:
        rows = {r["id"]: r for r in o["sections"]}
        want = [r for i in ids for r in (rows.get(i), rows.get(i + 1)) if r and r["found"] is None and r["num"]]
        for k, r in enumerate(want):
            if cancelled():
                return
            progress(k, len(want), "Checking headings")
            for i in sorted((i for i in range(r["first"] - 1, r["first"] + 2) if 0 <= i < book.n), key=lambda i: (abs(i - r["first"]), i)):
                y = seek(book.page(i), r["num"], r["name"], r["is_chapter"])
                if y is not None:
                    before = rows.get(r["id"] - 1)
                    if before and not before["inner"]:
                        before["last"] = max(before["first"], i - 1 if y < 0.12 else i)
                    r.update(first=i, last=max(i, r["last"]), found=True)
                    break
            else:
                r["found"] = False
    finally:
        book.close()


def cut_problems(text):
    """The text of a page up to where the problems or references start."""
    ls = text.split("\n")
    for i, l in enumerate(ls):
        if is_end(l):
            return "\n".join(ls[:i]).rstrip()
    return text


def trim(text, start=None, stop=None, problems=False):
    """The part of a page that belongs to the chosen section. start and stop: {"num", "name"} of the section and of the next one."""
    ls = text.split("\n")
    full = [i for i, l in enumerate(ls) if l.strip()]

    def line_of(e):
        y = heading_at(text, e["num"], e["name"], e.get("is_chapter", False)) if e and e.get("num") else None
        return None if y is None else full[min(len(full) - 1, round(y * len(full)))]
    a, b = line_of(start), line_of(stop)
    if b is not None and b > (a or 0) and b > 1:
        ls = ls[:b]
    if a:
        ls = ls[a:]
    out = "\n".join(ls)
    out = out if problems else cut_problems(out)
    return out.strip() if sum(c.isalnum() for c in out) > 20 else text


def label(i, printed):
    """What to call PDF page i (from 0)."""
    v = printed.get(str(i))
    return f"Page {v}" + (f" (PDF page {i + 1})" if v != i + 1 else "") if v else f"PDF page {i + 1}"
