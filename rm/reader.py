"""Reads PDF, Word, PowerPoint, images and text into pages, with a confidence for each page."""
import gc, hashlib, io, os, re, shutil, subprocess, sys, tempfile, threading, time, unicodedata
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from . import equations, glyphs, gpu

PDFIUM = threading.Lock()          # PDFium is not thread-safe
DET_SIDE = 1280                    # finding text at this size takes half the time of 2000 and finds the same words
IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif"}
OFFICE = {".docx", ".pptx", ".doc", ".ppt"}
TEXTS = {".txt", ".md", ".markdown"}
SUPPORTED = IMAGES | OFFICE | TEXTS | {".pdf"}
WEAK_LINE, WEAK_PAGE = 0.75, 0.88
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class ReadError(Exception):
    pass


# ---------- helpers ----------
def tokens(s):
    s = re.sub(r"(\d),(?=\d{3}(?!\d))", r"\1", unicodedata.normalize("NFKC", s or "").lower())      # 2,100 is 2100
    return re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+", s)


def agreement(a, b):
    """Share of the tokens of a (3+ letters, or numbers) that also appear in b."""
    ta = [t for t in tokens(a) if len(t) > 2 or t[0].isdigit()]
    if not ta:
        return 1.0
    sb = set(tokens(b))
    return sum(t in sb for t in ta) / len(ta)


def garbled(text):
    vis = [c for c in text if not c.isspace()]
    if not vis:
        return 1.0
    bad = sum(c == "\ufffd" or unicodedata.category(c) in ("Co", "Cn", "Cc") for c in vis)
    return bad / len(vis)


# ---------- OCR engines ----------
def cores():
    import psutil
    return psutil.cpu_count(logical=False) or os.cpu_count() or 1


class OCR:
    """RapidOCR on the processor, or on the graphics card with the processor as the fallback."""
    def __init__(self):
        self.device, self.why = "cpu", ""        # why: what went wrong the last time the GPU was tried
        self.workers = max(1, min(3, cores() // 4))
        self.idle, self.made, self.lock, self.card = [], 0, threading.Condition(), None
        gpu.register("ocr", self.free_card)

    def build(self, side=DET_SIDE, threads=-1):
        import logging
        from rapidocr import RapidOCR
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        return RapidOCR(params={"Global.log_level": "error", "Det.limit_type": "max", "Det.limit_side_len": side,
                                "EngineConfig.onnxruntime.intra_op_num_threads": threads})

    # processor: a few engines, so several pages are read at once
    def cpu(self, a):
        with self.lock:
            while not self.idle and self.made >= self.workers:
                self.lock.wait()
            e = self.idle.pop() if self.idle else None
            self.made += e is None
        try:
            e = e or self.build(threads=max(1, cores() // self.workers))
            return e(a)
        finally:
            with self.lock:
                if e:
                    self.idle.append(e)
                else:
                    self.made -= 1
                self.lock.notify()

    # graphics card
    @staticmethod
    def card_ready():
        try:
            import onnxruntime as ort
            return "DmlExecutionProvider" in ort.get_available_providers()
        except ImportError:
            return False

    def make_card(self):
        import onnxruntime as ort
        import rapidocr
        folder, e = Path(rapidocr.__file__).parent / "models", self.build()
        for part, name in ((e._load_det_model(), "det"), (e._load_rec_model(), "rec")):
            path = next(folder.glob(f"*_{name}_*.onnx"))
            o = ort.SessionOptions()
            o.log_severity_level, o.enable_mem_pattern = 4, False           # DirectML needs memory patterns off
            ses = ort.InferenceSession(str(path), o, providers=[
                # On laptops with two graphics chips this picks the faster one, not the one driving the screen.
                ("DmlExecutionProvider", {"performance_preference": "high_performance", "device_filter": "gpu"}), "CPUExecutionProvider"])
            if ses.get_providers()[0] != "DmlExecutionProvider":
                raise RuntimeError("Windows did not give the app access to the graphics card.")
            part.session.session = ses
        return e

    def on_card(self, a):
        with gpu.use("ocr"):
            if self.card is None:
                self.card = self.make_card()
            return self.card(a, use_cls=False)

    def free_card(self):
        self.card = None
        gc.collect()
        gpu.cleared("ocr")

    def __call__(self, a):
        if self.device == "gpu":
            try:
                return self.on_card(a)
            except Exception as x:
                self.device, self.why = "cpu", f"{type(x).__name__}: {str(x)[:300]}"
                self.free_card()
        return self.cpu(a)

    def test_card(self):
        """Reads a test picture both ways. The GPU is only used if it reads the same words, and faster."""
        self.why = ""
        if not self.card_ready():
            return {"ok": False, "why": "The graphics card part of the reader is not installed."}
        a, words = test_picture()
        known = lambda r: agreement(words, " ".join(r.txts or []))
        self.cpu(a); t = time.perf_counter(); r1 = self.cpu(a); c = time.perf_counter() - t
        try:
            self.on_card(a); self.on_card(a)                                 # the first runs include start-up work
            t = time.perf_counter(); r2 = self.on_card(a); g = time.perf_counter() - t
        except Exception as x:
            self.free_card()
            return {"ok": False, "cpu": round(c, 2), "why": f"The graphics card could not run it ({type(x).__name__}: {str(x)[:160]})."}
        out = {"cpu": round(c, 2), "gpu": round(g, 2)}
        # The processor reads several pages at once, so the GPU has to beat that, not just one page.
        if known(r2) < known(r1) - 0.02:
            why = "The graphics card misread the test page."
        elif g >= c / self.workers:
            why = "The graphics card was not faster than the processor."
        else:
            return {"ok": True, **out, "why": ""}
        self.free_card()
        return {"ok": False, **out, "why": why}


def test_picture():
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    words = ("Solid waste management Incineration reduces volume by 90 percent Leachate collection and treatment system "
             "Biodegradables 52 Recyclables 27 Residual 18 Special waste Groundwater monitoring well Closure procedure "
             "Reynolds number below 2100 laminar flow Heat transfer coefficient Conduction Convection Radiation").split()
    img = Image.new("RGB", (2000, 1125), "white")
    d = ImageDraw.Draw(img)
    for i in range(0, len(words), 3):
        k = i // 3
        d.text((90 + 960 * (k % 2), 70 + 88 * (k // 2)), " ".join(words[i:i + 3]), fill="black", font=ImageFont.load_default(26 + 4 * (k % 5)))
    return np.asarray(img)[:, :, ::-1], " ".join(words)


ocr = OCR()


def ocr_image(img):
    """Returns [{t, b:[x0,y0,x1,y1] as fractions of the picture, c}]."""
    import numpy as np
    img = img.convert("RGB")
    w, h = img.size
    r = ocr(np.asarray(img)[:, :, ::-1])
    out = []
    if r is None or r.boxes is None or r.txts is None:
        return out
    for box, t, c in zip(r.boxes, r.txts, r.scores):
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        if t.strip():
            out.append({"t": t, "b": [round(float(v), 4) for v in (min(xs) / w, min(ys) / h, max(xs) / w, max(ys) / h)],
                        "c": round(float(c), 3)})
    return out


def is_blank(img):
    lo, hi = img.convert("L").resize((200, 200)).getextrema()
    return hi - lo < 25


def ocr_verdict(lines, blank):
    """(confidence, reasons) for a page that was read by OCR."""
    n = sum(len(l["t"]) for l in lines)
    if n == 0:
        return (1.0, []) if blank else (0.0, ["No readable text was found on this page."])
    conf = sum(l["c"] * len(l["t"]) for l in lines) / n
    weak = sum(len(l["t"]) for l in lines if l["c"] < WEAK_LINE) / n
    reasons = []
    if conf < WEAK_PAGE or weak > 0.12:
        reasons.append(f"The scan is hard to read: about {max(1, round(weak * 100))}% of the text is uncertain.")
    return round(conf, 3), reasons


# ---------- reading order ----------
mid = lambda l: (l["b"][1] + l["b"][3]) / 2
tall = lambda l: max(1e-6, l["b"][3] - l["b"][1])


def rows(lines):
    """Lines that sit side by side, as rows of cells from left to right."""
    out = []
    for l in sorted(lines, key=mid):
        for r in reversed(out[-3:]):
            a = r[0]
            shared = min(l["b"][3], a["b"][3]) - max(l["b"][1], a["b"][1])
            if shared > 0.6 * min(tall(l), tall(a)) and max(tall(l), tall(a)) < 2.2 * min(tall(l), tall(a)) \
                    and all(l["b"][0] >= x["b"][2] - 0.005 or l["b"][2] <= x["b"][0] + 0.005 for x in r):
                r.append(l); break
        else:
            out.append([l])
    return [sorted(r, key=lambda l: l["b"][0]) for r in out]


def columns(lines):
    """Splits side-by-side columns of running text, but keeps tables together."""
    xs, best = sorted(lines, key=lambda l: l["b"][0]), None
    for i in range(1, len(xs)):
        gap = xs[i]["b"][0] - max(l["b"][2] for l in xs[:i])
        if gap > 0.012 and i >= 2 and len(xs) - i >= 2 and (best is None or gap > best[0]):
            best = gap, xs[:i], xs[i:]
    if len(lines) < 4 or not best:
        return [lines]
    left, right = best[1:]
    few, many = sorted((left, right), key=len)
    same = lambda a, b, k: abs(mid(a) - mid(b)) < k * min(tall(a), tall(b)) and max(tall(a), tall(b)) < 1.5 * min(tall(a), tall(b))
    paired = lambda k: sum(any(same(a, b, k) for b in many) for a in few) / len(few)
    figures = max(sum(bool(re.fullmatch(r"[\W\d]*\d[\W\d]*", l["t"])) for l in side) / len(side) for side in (left, right))
    if paired(0.35) >= 0.6 or (figures >= 0.5 and paired(1.3) >= 0.6):       # a column of numbers belongs to the labels beside it
        return [lines]
    return columns(left) + columns(right)


BULLET = re.compile(r"\s*[\u2022\u25aa\u25ab\u25cf\u25cb\u25e6\u25a0\u25a1\u25fc\u25fe\u2013\u2014\u00b7\uf0b7\uf0a7\u27a2-](?=\s|\w)")


def layout(text, lines):
    """A PDF's text loses table columns and how far bullets are indented, so cells run together and
    sub-points look like main points. This puts both back, using where each piece sits on the page."""
    out, k, starts, maybe = text.split("\n"), 0, {}, {}
    pack = lambda t: "".join(t.split())
    for i, t in enumerate(out):
        whole = pack(t)
        first = next((j for j in range(k, min(len(lines), k + 12)) if whole and whole.startswith(pack(lines[j]["t"]))), None)
        if first is None:
            continue
        if BULLET.match(t):
            starts[i] = lines[first]["b"][0]
        done, j, cuts = len(pack(lines[first]["t"])), first + 1, []
        while j < len(lines) and done < len(whole) and whole.startswith(pack(lines[j]["t"]), done):
            a, b = lines[j - 1], lines[j]
            if b["b"][0] - a["b"][2] > 0.012 and len(pack(a["t"])) + len(pack(b["t"])) > 2 and not BULLET.match(a["t"] + " x") and not re.fullmatch(r"\d{1,2}[.)]", a["t"]) and min(a["b"][3], b["b"][3]) > max(a["b"][1], b["b"][1]):
                cuts.append((done, b["b"][0], b["b"][0] - a["b"][2]))
            done += len(pack(b["t"])); j += 1
        k = j
        if cuts and not BULLET.match(t):
            maybe[i] = cuts
    # Justified text has wide gaps too, but at a different place in every line. Cells start at the same place in several rows.
    for i, found in maybe.items():
        cuts = [n for n, x, gap in found if gap > 0.045 or any(j != i and abs(x - y) < 0.004 for j, other in maybe.items() for _, y, _ in other)]
        if len(found) >= 4 and len(cuts) < 0.7 * len(found):
            cuts = [n for n, x, gap in found if gap > 0.045]
        if cuts:
            t = out[i]
            n, new = 0, ""
            for c in t:
                if not c.isspace():
                    if n in cuts:
                        new = new.rstrip() + " | "
                    n += 1
                new += c
            out[i] = new
    steps = []
    for x in sorted(starts.values()):
        if not steps or x - steps[-1] > 0.012:
            steps.append(x)
    if 2 <= len(steps) <= 4 and max(b - a for a, b in zip(steps, steps[1:])) < 0.1:     # wider apart means columns, not levels
        for i, x in starts.items():
            out[i] = "  " * max(n for n, v in enumerate(steps) if x >= v - 1e-6) + out[i].lstrip()
    return "\n".join(out)


def join(lines):
    """The text of OCR lines in reading order. Cells in the same row are separated by |."""
    return "\n".join(" | ".join(l["t"] for l in r) for part in columns(list(lines)) for r in rows(part)) if lines else ""


def save_image(img, out_dir, stem):
    img = img.convert("RGB")
    img.thumbnail((1500, 1500))
    name = f"{stem}.jpg"
    img.save(Path(out_dir) / name, quality=82)
    return name


def page(no, label, text, method, conf=1.0, lines=(), image=None, reasons=(), eqs=(), status=None, final=0):
    """eqs: where the equations are that can't be trusted yet, as boxes ([] when the place isn't known).
    status "step" is a build-up slide, and final is the page that finishes it."""
    return dict(no=no, label=label, text=text.strip(), method=method, conf=conf, lines=list(lines), image=image,
                reasons=list(reasons), status=status or ("unclear" if reasons else "ok"), eqs=list(eqs), final=final)


# ---------- PDF ----------
IN_PICTURES = "\n[Text inside pictures]\n"
IN_EQUATIONS = "\n[Equations the app can't read reliably]\n"


def pictures(p, w, h, raw):
    """[(what the picture is, [x0,y0,x1,y1] as fractions of the page)], largest first."""
    out, place = [], glyphs.placer(p, raw)
    for o in p.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
        x0, y0, x1, y1 = place(*o.get_bounds())
        box = [max(0, x0), max(0, y0), min(1, x1), min(1, y1)]
        if area(box) < 0.002 or box[2] <= box[0] or box[3] <= box[1]:
            continue
        try:
            data = hashlib.md5(bytes(o.get_data())).hexdigest()
        except Exception:
            data = str(len(out))
        out.append(((data, *(round(v, 2) for v in box)), box))
    return sorted(out, key=lambda x: -area(x[1]))


def area(b):
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def coverage(boxes):
    """Share of the page that is under pictures. Overlapping pictures count once."""
    import numpy as np
    g = np.zeros((100, 100), bool)
    for x0, y0, x1, y1 in boxes:
        g[round(y0 * 100):round(y1 * 100), round(x0 * 100):round(x1 * 100)] = True
    return float(g.mean())


def inside(l, b):
    return b[0] <= (l["b"][0] + l["b"][2]) / 2 <= b[2] and b[1] <= mid(l) <= b[3]


def overlap(l, others):
    """Share of a line that lies under other lines."""
    a, size = l["b"], max(1e-9, area(l["b"]))
    return sum(max(0, min(a[2], o["b"][2]) - max(a[0], o["b"][0])) * max(0, min(a[3], o["b"][3]) - max(a[1], o["b"][1])) for o in others) / size


def regions(boxes):
    """Joins pictures that touch, so each part of the page is read once."""
    out = [list(b) for b in boxes]
    i = 0
    while i < len(out):
        for j in range(i + 1, len(out)):
            a, b = out[i], out[j]
            if min(a[2], b[2]) - max(a[0], b[0]) > -0.01 and min(a[3], b[3]) - max(a[1], b[1]) > -0.01:
                out[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                del out[j]; i = -1; break
        i += 1
    if len(out) > 5:
        out = [[min(b[0] for b in out), min(b[1] for b in out), max(b[2] for b in out), max(b[3] for b in out)]]
    return out


def read_regions(img, boxes, seen):
    """OCR of the given parts of a page picture. The same picture on another page is not read twice."""
    lines, (w, h) = [], img.size
    for b in boxes:
        x0, y0, x1, y1 = (max(0, int((b[0] - .006) * w)), max(0, int((b[1] - .006) * h)),
                          min(w, int((b[2] + .006) * w) + 1), min(h, int((b[3] + .006) * h) + 1))
        crop = img.crop((x0, y0, x1, y1))
        key = hashlib.md5(crop.tobytes() + str(crop.size).encode()).hexdigest()
        if key not in seen:
            seen[key] = ocr_image(crop)
        cw, ch = crop.size
        for l in seen[key]:
            a = l["b"]
            lines.append({**l, "b": [round(v, 4) for v in ((x0 + a[0] * cw) / w, (y0 + a[1] * ch) / h, (x0 + a[2] * cw) / w, (y0 + a[3] * ch) / h)]})
    return lines


def draw_page(path, no, box=None, side=1500):
    """A sharp picture of a page, or of one part of it, drawn again from the file. None if that isn't possible."""
    import pypdfium2 as pdfium
    if Path(path).suffix.lower() != ".pdf" or not Path(path).exists():
        return None
    with PDFIUM:
        pdf = pdfium.PdfDocument(str(path))
        try:
            p = pdf[no - 1]
            w, h = p.get_size()
            x0, y0, x1, y1 = box or (0, 0, 1, 1)
            k = min(6, side / max((x1 - x0) * w, (y1 - y0) * h))
            return p.render(scale=k, crop=(x0 * w, (1 - y1) * h, (1 - x1) * w, y0 * h)).to_pil().convert("RGB")
        finally:
            pdf.close()


def read_pdf(path, out_dir, stem, progress, cancelled, word="Page", only=None, names=None, skip_steps=True):
    """only: the pages to read, counted from 0 (all if None). names: what to call them, such as a book's printed page numbers."""
    from . import steps
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    try:
        with PDFIUM:
            pdf = pdfium.PdfDocument(str(path))
            n = len(pdf)
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower():
            raise ReadError("This PDF is password-protected. Save an unlocked copy, then add that.")
        raise ReadError("This PDF could not be opened. It may be damaged.")
    seen, repeated, shown, names, known = {}, set(), set(), names or {}, {}
    todo = [i for i in (range(n) if only is None else sorted(set(only))) if 0 <= i < n]

    def look(i):
        """Everything PDFium knows about a page: its text layer, its pictures, and how it looks."""
        with PDFIUM:
            p = pdf[i]
            w, h = p.get_size()
            tp = p.get_textpage()
            own = glyphs.Page(p, tp, raw, known)
            text = own.text()
            broken = equations.in_text(text)
            messy = (own.lost + garbled(text) * len(text)) / max(1, sum(not c.isspace() for c in text))
            text = equations.readable(text)
            lines = glyphs.lines(own)
            # A logo or slide background repeated through the file is read once, on the first page that has it.
            found = pictures(p, w, h, raw)
            pics = [b for k, b in found if k not in repeated or not (k in shown or shown.add(k))]
            solid = sum(c.isalnum() for c in text) >= 40 and messy < (0.03 if not broken else 0.12)
            covered = coverage(pics)
            need = [[0, 0, 1, 1]] if not solid else [r for r in regions(pics) if area(r) > 0.003]
            img = p.render(scale=min(4, (2000 if need else 1500) / max(w, h))).to_pil().convert("RGB")
            tp.close(); p.close()
        if solid:
            text = layout(text, lines)
        return dict(i=i, text=text, lines=lines, solid=solid, pics=covered, need=need, img=img, boxes=pics, broken=broken)

    def finish(d, found):
        i, text, lines, img = d["i"], d["text"], d["lines"], d["img"]
        label = names.get(i) or f"{word} {i + 1}"
        image = save_image(img, out_dir, f"{stem}_{i + 1}")
        if not d["solid"]:
            conf, why = ocr_verdict(found, is_blank(img))
            if sum(c.isalnum() for c in join(found)) < sum(c.isalnum() for c in text) and garbled(text) < 0.03:
                return page(i + 1, label, text, "text", 1.0, lines, image)       # a short title page
            return page(i + 1, label, join(found), "ocr", conf, found, image, why, by_eye(found))
        if d["pics"] > 0.85 and agreement(join(found), text) < 0.75:
            # A scan whose built-in text layer disagrees with a fresh reading.
            conf, why = ocr_verdict(found, False)
            return page(i + 1, label, join(found), "ocr", conf, found, image,
                        why + ["The text stored inside this PDF disagrees with what is visible on the page."], by_eye(found))
        w, h = img.size
        eqs, mixed = [], []
        for b in d["boxes"]:
            if area(b) >= 0.0025 and area(b) < 0.95:
                crop = img.crop((int(b[0] * w), int(b[1] * h), max(int(b[0] * w) + 2, int(b[2] * w)), max(int(b[1] * h) + 2, int(b[3] * h))))
                k = equations.kind(crop, [l for l in found if inside(l, b)])
                (eqs if k == "equation" else mixed if k else []).append([round(v, 4) for v in b])
        maths = [l for l in found if any(inside(l, b) for b in eqs)]
        # The page's own text can lie over a picture and be read twice. Position tells, because words alone also match other sentences.
        whole = squash(text)
        new = lambda l: overlap(l, lines) < 0.5 and not (len(squash(l["t"])) > 12 and squash(l["t"]) in whole)
        extra = [l for l in found if l["c"] >= 0.6 and l not in maths and new(l)]
        n_all = sum(len(l["t"]) for l in extra)
        low = sum(len(l["t"]) for l in extra if l["c"] < WEAK_LINE)
        why = ["Some text inside a picture is hard to read."] if n_all > 40 and low / n_all > 0.35 else []
        text += (IN_PICTURES + join(extra) if extra else "") + (IN_EQUATIONS + join(maths) if maths else "")
        return page(i + 1, label, text, "mixed" if extra or maths else "text", 1.0, lines + extra + maths, image, why, eqs + mixed + [[]] * d["broken"])

    def by_eye(found):
        """Lines of a scan that are equations: signs, and hardly any words."""
        return [l["b"] for l in found if (equations.RELATION.search(l["t"]) or equations.OPERATOR.search(l["t"])) and len(equations.words(l["t"])) <= 2]

    def step_page(i, last):
        """A build-up slide is kept as a picture with its text, but isn't read or used."""
        with PDFIUM:
            p = pdf[i]
            tp = p.get_textpage()
            text = equations.readable(tp.get_text_bounded().replace("\r", ""))
            img = p.render(scale=min(4, 1500 / max(p.get_size()))).to_pil()
            tp.close(); p.close()
        return page(i + 1, names.get(i) or f"{word} {i + 1}", text, "text", 1.0, (), save_image(img, out_dir, f"{stem}_{i + 1}"), status="step", final=last + 1)

    pool = ThreadPoolExecutor(ocr.workers)
    try:
        step = steps.find(pdf, raw, PDFIUM, cancelled) if skip_steps and only is None and n >= 4 else {}
        keep = [i for i in todo if i not in step]
        if len(keep) >= 4:
            count = Counter()
            for i in keep:
                with PDFIUM:
                    p = pdf[i]
                    w, h = p.get_size()
                    count.update({k for k, _ in pictures(p, w, h, raw)})
                    p.close()
                if cancelled():
                    return
            repeated.update(k for k, c in count.items() if c >= max(3, 0.3 * len(keep)))
        waiting, done = deque(), 0
        for i in todo:
            if cancelled():
                return
            if i in step:
                waiting.append((i, None))
            else:
                d = look(i)
                waiting.append((d, pool.submit(read_regions, d["img"], d["need"], seen) if d["need"] else None))
            while len(waiting) > ocr.workers or (waiting and i == todo[-1]):
                if cancelled():
                    return
                d, job = waiting.popleft()
                progress(done, len(todo)); done += 1
                yield step_page(d, step[d]) if isinstance(d, int) else finish(d, job.result() if job else [])
        progress(len(todo), len(todo))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        with PDFIUM:
            pdf.close()


# ---------- images ----------
def open_image(src):
    from PIL import Image, ImageOps
    try:
        import pi_heif
        pi_heif.register_heif_opener()
    except ImportError:
        pass
    try:
        return ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    except Exception:
        raise ReadError("This picture could not be opened.")


def read_image(path, out_dir, stem, progress, cancelled):
    img = open_image(path)
    big = img.copy()
    big.thumbnail((2400, 2400))
    if max(big.size) < 1000:
        k = 1000 / max(big.size)
        big = big.resize((int(big.width * k), int(big.height * k)))
    lines = ocr_image(big)
    conf, why = ocr_verdict(lines, is_blank(big))
    yield page(1, "Picture", join(lines), "ocr", conf, lines, save_image(img, out_dir, f"{stem}_1"), why)


# ---------- Word and PowerPoint ----------
def xml_text(el):
    """Paragraph text including equation text, which python-docx and python-pptx leave out."""
    out, eq = [], False
    for n in el.iter():
        tag = n.tag.rsplit("}", 1)[-1] if isinstance(n.tag, str) else ""
        if tag == "t":
            out.append(n.text or "")
            eq = eq or "/math" in n.tag
        elif tag in ("tab", "br"):
            out.append(" ")
    return "".join(out).strip(), eq


def picture_lines(blob):
    try:
        img = open_image(io.BytesIO(blob))
    except ReadError:
        return None
    if min(img.size) < 60:
        return []
    img.thumbnail((2000, 2000))
    return ocr_image(img)


def split_text(text, size=2500):
    parts, cur = [], ""
    for para in re.split(r"\n\s*\n|\n(?=#)", text):
        while len(para) > size * 1.5:
            cut = para.rfind(" ", 0, size)
            cut = cut if cut > 0 else size
            parts.append((cur + "\n\n" + para[:cut]).strip()); cur, para = "", para[cut:]
        if cur and len(cur) + len(para) > size:
            parts.append(cur); cur = ""
        cur += ("\n\n" if cur else "") + para
    return [p for p in parts + [cur] if p.strip()]


def read_docx(path, progress, cancelled):
    import docx
    d = docx.Document(str(path))
    blocks, eq_any, missed = [], False, 0
    for el in d.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            t, eq = xml_text(el)
            eq_any |= eq
            style = el.find(".//{*}pStyle")
            head = style is not None and "heading" in (style.get(style.keys()[0]) or "").lower()
            if t:
                blocks.append(("# " if head else "") + t)
        elif tag == "tbl":
            rows = [" | ".join(xml_text(c)[0] for c in r.findall("./{*}tc")) for r in el.iter() if str(r.tag).endswith("}tr")]
            blocks.append("[Table]\n" + "\n".join(rows))
        for blip in el.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip"):
            rid = blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
            if rid in d.part.related_parts:
                ls = picture_lines(d.part.related_parts[rid].blob)
                if ls is None:
                    missed += 1
                elif ls:
                    blocks.append("[Text inside a picture]\n" + join(ls))
    parts = split_text("\n\n".join(blocks))
    for i, t in enumerate(parts):
        progress(i, len(parts))
        why = [f"{missed} picture(s) in this file could not be read."] if missed and i == 0 else []
        yield page(i + 1, f"Part {i + 1}", t, "mixed" if "[Text inside a picture]" in t or eq_any else "text", 1.0, reasons=why)


def read_pptx(path, progress, cancelled):
    from pptx import Presentation
    deck = Presentation(str(path))
    n = len(deck.slides)

    def walk(shapes):
        for s in shapes:
            if s.shape_type == 6:
                yield from walk(s.shapes)
            else:
                yield s
    for i, sl in enumerate(deck.slides):
        if cancelled():
            return
        progress(i, n)
        out, mixed, why, pics, unread = [], False, [], 0, 0
        for s in walk(sl.shapes):
            if getattr(s, "has_table", False) and s.has_table:
                out.append("[Table]\n" + "\n".join(" | ".join(c.text for c in r.cells) for r in s.table.rows))
            elif s.has_text_frame:
                for p in s.text_frame._txBody.findall("{*}p"):
                    t, eq = xml_text(p)
                    mixed |= eq
                    if t:
                        out.append(t)
            elif hasattr(s, "image"):
                pics += 1
                try:
                    ls = picture_lines(s.image.blob)
                except Exception:
                    ls = None
                if ls:
                    mixed = True
                    out.append("[Text inside a picture]\n" + join(ls))
                elif ls is None:
                    unread += 1
            elif s.shape_type is None or getattr(s, "has_chart", False):
                unread += 1
        if unread:
            why.append("This slide has a chart, diagram or picture the app could not read.")
        if sl.has_notes_slide and sl.notes_slide.notes_text_frame and sl.notes_slide.notes_text_frame.text.strip():
            out.append("[Speaker notes]\n" + sl.notes_slide.notes_text_frame.text)
        text = "\n".join(out)
        if not text.strip() and pics:
            why.append("No readable text was found on this slide.")
        yield page(i + 1, f"Slide {i + 1}", text, "mixed" if mixed else "text", 1.0, reasons=why)


PS_PPT = r"""$ErrorActionPreference='Stop'
$app = New-Object -ComObject PowerPoint.Application
try { $d = $app.Presentations.Open($env:RM_IN, -1, 0, 0); $d.SaveAs($env:RM_OUT, 32); $d.Close() }
finally { if ($app.Presentations.Count -eq 0) { $app.Quit() } }"""
PS_DOC = r"""$ErrorActionPreference='Stop'
$app = New-Object -ComObject Word.Application
$app.Visible = $false; $app.DisplayAlerts = 0
try { $d = $app.Documents.Open($env:RM_IN, $false, $true); $d.ExportAsFixedFormat($env:RM_OUT, 17); $d.Close($false) }
finally { if ($app.Documents.Count -eq 0) { $app.Quit() } }"""


def office_to_pdf(path, tmp):
    """Uses Microsoft Office or LibreOffice, if present, to get real page pictures. None if neither works."""
    path, out = Path(path).resolve(), Path(tmp) / "converted.pdf"
    if sys.platform == "win32":
        script = PS_PPT if path.suffix.lower().startswith(".ppt") else PS_DOC
        try:
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=150, check=True,
                           capture_output=True, creationflags=NO_WINDOW,
                           env={**os.environ, "RM_IN": str(path), "RM_OUT": str(out)})
            if out.exists():
                return out
        except (subprocess.SubprocessError, OSError):
            pass
    so = shutil.which("soffice") or next((p for p in (r"C:\Program Files\LibreOffice\program\soffice.exe",)
                                          if os.path.exists(p)), None)
    if so:
        try:
            subprocess.run([so, f"-env:UserInstallation={(Path(tmp) / 'lo').as_uri()}", "--headless", "--convert-to", "pdf",
                            "--outdir", str(tmp), str(path)], timeout=150, capture_output=True, creationflags=NO_WINDOW)
            made = Path(tmp) / (path.stem + ".pdf")
            if made.exists():
                return made
        except (subprocess.SubprocessError, OSError):
            pass
    return None


def office_extras(path):
    """Equations and speaker notes, which can go missing when a file is turned into a PDF.
    Returns [(slide number or None, nearby text, text to add)]."""
    out, ext = [], Path(path).suffix.lower()

    def equations(root):
        for p in root.iter():
            if str(p.tag).endswith("}p") and "/math" not in p.tag:
                full, eq = xml_text(p)
                if eq:
                    math = " ".join(xml_text(m)[0] for m in p.iter() if str(m.tag).endswith("}oMath"))
                    yield full.replace(math, "").strip(), math, full
    try:
        if ext == ".pptx":
            from pptx import Presentation
            for i, sl in enumerate(Presentation(str(path)).slides):
                out += [(i + 1, m, f"[Equation] {full}") for _, m, full in equations(sl.element)]
                if sl.has_notes_slide and sl.notes_slide.notes_text_frame and sl.notes_slide.notes_text_frame.text.strip():
                    out.append((i + 1, "", "[Speaker notes] " + sl.notes_slide.notes_text_frame.text.strip()))
        elif ext == ".docx":
            import docx
            out += [(None, near or m, f"[Equation] {full}") for near, m, full in equations(docx.Document(str(path)).element.body)]
    except Exception:
        pass
    return out


def slide_count(path):
    from pptx import Presentation
    return len(Presentation(str(path)).slides)


def squash(s):
    return "".join(tokens(s))


def add_extras(pages, extras, slides):
    """Puts back whatever the converted PDF lost."""
    for no, near, text in extras:
        body = text.split("] ", 1)[1]
        if any(squash(body) in squash(p["text"]) for p in pages):
            continue
        hit = next((p for p in pages if (p["no"] == no if no else squash(near) and squash(near) in squash(p["text"]))), None)
        if hit and (not no or slides):
            hit["text"] += "\n" + text
            if text.startswith("[Equation]") and hit["method"] == "text":
                hit["method"] = "mixed"
    return pages


# ---------- entry ----------
def read_file(path, out_dir, stem, progress=lambda a, b: None, cancelled=lambda: False, use_office=True, **how):
    ext = Path(path).suffix.lower()
    if ext == ".pdf":
        yield from read_pdf(path, out_dir, stem, progress, cancelled, **how)
    elif ext in IMAGES:
        yield from read_image(path, out_dir, stem, progress, cancelled)
    elif ext in TEXTS:
        raw = Path(path).read_bytes()
        try:
            text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", "replace")
        for i, t in enumerate(split_text(text)):
            yield page(i + 1, f"Part {i + 1}", t, "text")
    elif ext in OFFICE:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            pdf = office_to_pdf(path, tmp) if use_office or ext in (".doc", ".ppt") else None
            if pdf:
                found = list(read_pdf(pdf, out_dir, stem, progress, cancelled, "Slide" if ext.startswith(".ppt") else "Page",
                                      skip_steps=how.get("skip_steps", True) and ext.startswith(".ppt")))
                extras = office_extras(path)
                # Hidden slides shift the numbering, so notes are only added when the counts match.
                same = ext == ".pptx" and len(found) == slide_count(path)
                yield from add_extras(found, extras, same)
            elif ext in (".doc", ".ppt"):
                raise ReadError(f"Old {ext} files need Microsoft Office or LibreOffice. Open it and save as {ext}x, then add that.")
            else:
                try:
                    yield from (read_docx if ext == ".docx" else read_pptx)(path, progress, cancelled)
                except ReadError:
                    raise
                except Exception:
                    raise ReadError("This file could not be opened. It may be damaged or password-protected.")
    else:
        raise ReadError(f"{ext or 'This type of file'} isn't supported yet. Export it to PDF first.")
