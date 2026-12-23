"""Symbols that a PDF shows but can't name. Many books store "=", "-" or a Greek letter in a font of its own, so the copied text says
"t  0" for "t = 0". This finds every such symbol, tells the simple ones by their drawn shape, and marks the rest as lost."""
import ctypes, re

LOST = "\u25a1"
PI_FONTS = re.compile(r"(^|\+)(Symbol|SymbolMT)\b|MathematicalPi|MathPi|GreekwithMathPi|CommPi|EuropeanPi|\w{3,}Pi(?![a-z])|MT-?Extra|Wingdings|Webdings|ZapfDingbats", re.I)


def shape(ink):
    """The sign a small black and white picture shows, or "" if it isn't one of the simple ones."""
    import cv2, numpy as np
    ys, xs = np.where(ink)
    if len(ys) < 6:
        return ""
    a = ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.uint8)
    H, W = a.shape
    n, _, st, _ = cv2.connectedComponentsWithStats(a, connectivity=8)
    parts = sorted((st[i] for i in range(1, n) if st[i][4] > 0.03 * a.sum()), key=lambda s: s[1])
    bar = lambda s: s[2] > 3 * s[3] and s[4] > 0.8 * s[2] * s[3]
    flat = lambda s: a[s[1]:s[1] + s[3], s[0]:s[0] + s[2]]

    def one(p, squat=False):
        """A single piece: + < > × ·. squat: the plus of ± is wider than it is tall."""
        h, w = p.shape
        if min(h, w) < 5:
            return ""
        third = lambda n, k: slice(int(n * k / 3), max(int(n * k / 3) + 1, int(n * (k + 1) / 3)))
        z = [[p[third(h, i), third(w, j)].mean() for j in range(3)] for i in range(3)]
        corners = [z[0][0], z[0][2], z[2][0], z[2][2]]
        arms = [z[0][1], z[1][0], z[1][2], z[2][1]]
        holes = cv2.connectedComponents(1 - np.pad(p, 1), connectivity=4)[0] - 2
        if holes:
            return ""
        if max(corners) < 0.02 and min(arms) > 0.12 and 0.7 < w / h < (2 if squat else 1.4) and p[int(h * .3):int(h * .7) + 1].mean(1).max() > 0.95 and p[:, w // 2].mean() > 0.95:
            return "+"
        if p.mean() > 0.7 and 0.75 < w / h < 1.33:
            return "\u00b7"
        rows = [np.where(r)[0] for r in p]
        if all(len(r) for r in rows) and 0.55 < w / h < 1.9:
            mid = np.array([r.mean() for r in rows]) / w
            top, middle, bottom = mid[: max(1, h // 10)].mean(), mid[int(.45 * h):int(.55 * h) + 1].mean(), mid[-max(1, h // 10):].mean()
            thin = max(r.max() - r.min() + 1 for r in rows) < 0.62 * w and all(r.max() - r.min() + 1 == len(r) for r in rows)
            if thin and top > 0.72 and bottom > 0.72 and middle < 0.35:
                return "<"
            if thin and top < 0.28 and bottom < 0.28 and middle > 0.65:
                return ">"
        if min(corners) > 0.15 and max(arms) < 0.12 and z[1][1] > 0.3 and 0.7 < w / h < 1.4:
            return "\u00d7"
        return ""
    if len(parts) == 1:
        return "-" if bar(parts[0]) else one(flat(parts[0]))
    if len(parts) == 2 and bar(parts[1]):
        if bar(parts[0]):
            return "=" if abs(parts[0][2] - parts[1][2]) <= 0.1 * W and parts[1][1] - parts[0][1] < 0.8 * W else ""
        s = one(flat(parts[0]), True)
        return {"<": "\u2264", ">": "\u2265", "+": "\u00b1"}.get(s, "")
    if len(parts) == 3 and all(bar(p) for p in parts):
        return "\u2261"
    return ""


def placer(page, raw):
    """A function that turns a rectangle in a PDF's own coordinates into fractions of the page as you see it. A page can be cropped or
    turned, and then its coordinates don't start at the corner."""
    x, y, n = ctypes.c_int(), ctypes.c_int(), 1000000

    def at(px, py):
        raw.FPDF_PageToDevice(page, 0, 0, n, n, 0, px, py, x, y)
        return x.value / n, y.value / n

    def box(l, b, r, t):
        (x0, y0), (x1, y1) = at(l, t), at(r, b)
        return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)
    return box


def number(ink, known):
    """The number of a shape among those seen before in this file."""
    import cv2, numpy as np
    ys, xs = np.where(ink)
    if len(ys) < 6:
        return None
    a = ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32)
    small, ratio = cv2.resize(a, (24, 24), interpolation=cv2.INTER_AREA), a.shape[1] / a.shape[0]
    shapes = known.setdefault("shapes", [])
    for i, (b, r) in enumerate(shapes):
        if 0.85 < ratio / r < 1.18 and float(np.abs(small - b).mean()) < 0.07:
            return i
    shapes.append((small, ratio))
    return len(shapes) - 1


class Page:
    """The characters of one PDF page in reading order: (character, box as fractions of the page). A lost symbol is \u25a1, unless its shape
    names it. known: every shape met in the file so far, so the same unnamed symbol gets the same number on every page. (A code can't do that:
    two fonts with the same name can use one code for "=" and for a Greek letter.) Call with the PDFium lock held."""
    def __init__(self, page, tp, raw, known):
        self.lost, self.named, self.chars, self.ids, here = 0, 0, [], {}, {}
        place = placer(page, raw)
        n = raw.FPDFText_CountChars(tp)
        buf, flags = ctypes.create_string_buffer(256), ctypes.c_int()
        l, b, r, t = (ctypes.c_double() for _ in range(4))
        for i in range(n):
            u = raw.FPDFText_GetUnicode(tp, i)
            made = raw.FPDFText_IsGenerated(tp, i) == 1
            c = chr(u) if u else ""
            box = None
            if not made:
                raw.FPDFText_GetCharBox(tp, i, l, r, b, t)
                box = place(l.value, b.value, r.value, t.value)
                if box[2] < 0 or box[0] > 1 or box[3] < 0 or box[1] > 1:
                    continue                                                  # outside the page, so nobody sees it
            if raw.FPDFText_IsHyphen(tp, i) == 1:
                c = "\u00ad"                                                    # a word cut at the end of a line
            elif not made:
                font = ""
                odd = raw.FPDFText_HasUnicodeMapError(tp, i) == 1 or u == 0 or u < 32 and u not in (9, 10, 13) or 0xe000 <= u < 0xf900 or u in (0xfffd, 0xfffe, 0xffff)
                if odd or u < 0x250 and chr(u).isalnum():
                    m = raw.FPDFText_GetFontInfo(tp, i, buf, 256, flags)
                    font = buf.value.decode("latin-1") if m else ""
                    odd = odd or bool(PI_FONTS.search(font)) and chr(u).isalpha()       # "a" in the Symbol font is drawn as an alpha
                if odd and box[2] > box[0] and u not in (0xf0b7, 0xf0a7):
                    key = font, u, round((box[2] - box[0]) / max(1e-6, box[3] - box[1]), 1)
                    if key not in here:
                        here[key] = self.look(page, box, raw, known)
                    name, id = here[key]
                    c = name or LOST
                    if name:
                        self.named += 1
                    else:
                        self.lost += 1
                        self.ids[len(self.chars)] = id
                elif odd:
                    continue
            self.chars.append((c, box))

    @staticmethod
    def look(page, box, raw, known):
        """Draws one symbol large. (its name by its shape or "", its number in known)"""
        import numpy as np
        w, h = page.get_size()
        x0, y0, x1, y1 = box
        k = min(40, 90 / max((x1 - x0) * w, (y1 - y0) * h, 0.5))
        pad = 3 / k
        try:
            crop = (max(0, x0 * w - pad), max(0, (1 - y1) * h - pad), max(0, (1 - x1) * w - pad), max(0, y0 * h - pad))
            a = np.asarray(page.render(scale=k, crop=crop).to_pil().convert("L"))
        except Exception:
            return "", None
        ring = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])                    # what is around the symbol is paper
        ink = np.abs(a.astype(int) - int(np.median(ring))) > 90
        n = min(2, (min(ink.shape) - 1) // 2)
        ink = ink[n:-n, n:-n] if n > 0 else ink
        name = shape(ink)
        return name, None if name else number(ink, known)

    def text(self):
        """The page's text. PDFium ends a line after every raised or lowered letter, so a line only ends here if the next letter is elsewhere."""
        out, cs, i = [], self.chars, 0
        while i < len(cs):
            c, box = cs[i]
            if c in "\r\n" and box is None:
                k = i
                while k < len(cs) and cs[k][0] in "\r\n " and cs[k][1] is None:
                    k += 1
                a = next((cs[j][1] for j in range(i - 1, max(-1, i - 6), -1) if cs[j][1] and not cs[j][0].isspace()), None)
                b = next((cs[j] for j in range(k, min(len(cs), k + 4)) if cs[j][1] and not cs[j][0].isspace()), None)
                if a and b and (beside(a, b[1]) or b[0] in ".,;:)" and 0 <= b[1][0] - a[2] < 0.7 * (a[3] - a[1]) and 0 < b[1][3] - a[1] < 3 * (a[3] - a[1])):
                    tight = b[1][0] - a[2] < 0.12 * max(a[3] - a[1], b[1][3] - b[1][1])
                    out.append("" if tight or b[0] in ".,;:)]" or k < len(cs) and cs[k][0].isspace() else " ")
                else:
                    out.append("\n")
                i = k
                continue
            out.append(c)
            i += 1
        s = re.sub("(?<=[^\\W\\d_])\u00ad\\n?(?=[a-z])", "", "".join(out).replace("\r", "\n"))
        return s.replace("\u00ad", "-")


def beside(a, b):
    """Does b carry on the line of a, a little higher or lower at most?"""
    tall = max(a[3] - a[1], b[3] - b[1])
    return -0.3 * tall < b[0] - a[2] < 1.2 * tall and min(a[3], b[3]) - max(a[1], b[1]) > -0.15 * tall and abs((a[1] + a[3]) - (b[1] + b[3])) < 1.5 * tall


def lines(page):
    """The page's text as pieces with their place, the way the rest of the app wants them: a new piece at every line end and wide gap."""
    out, cur, box, last, cut = [], "", None, None, False

    def end():
        nonlocal cur, box
        if cur.strip() and box:
            out.append({"t": " ".join(cur.replace("\u00ad", "-").split()), "b": [round(v, 4) for v in box], "c": 1})
        cur, box = "", None
    for c, b in page.chars:
        if c in "\r\n" and b is None:
            cut = True
            continue
        if cut and b and not c.isspace():
            cut = False
            if not (last and beside(last, b)):
                end()
        if b is None or c.isspace():
            cur += " " if cur else ""
            continue
        if box:
            tall = max(min(box[3] - box[1], 0.05), b[3] - b[1], 1e-6)
            if b[0] - box[2] > max(0.012, 0.6 * tall) or b[0] < box[0] - 0.01 or min(b[3], box[3]) - max(b[1], box[1]) < -0.6 * tall:
                end()
        cur, last = cur + c, b
        box = [min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3])] if box else list(b)
    end()
    return out


def read(path, no, known=None):
    """The PDF's own reading of one page (counted from 1), or None if the file can't be opened."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    from .reader import PDFIUM
    from pathlib import Path
    if not path or Path(path).suffix.lower() != ".pdf" or not Path(path).exists():
        return None
    try:
        with PDFIUM:
            pdf = pdfium.PdfDocument(str(path))
            try:
                p = pdf[no - 1]
                tp = p.get_textpage()
                out = Page(p, tp, raw, {} if known is None else known)
                tp.close(); p.close()
                return out
            finally:
                pdf.close()
    except Exception:
        return None


def runs_of(page):
    """The characters in pieces that were written in one go: [(place in page.chars, character, box)]"""
    runs, cur, last, cut = [], [], None, False
    for i, (c, b) in enumerate(page.chars):
        if c in "\r\n" and b is None:
            cut = True; continue
        if b is None and not cur:
            continue
        if cut and b and not c.isspace():
            cut = False
            if cur and not (last and beside(last, b)):
                runs.append(cur); cur = []
            elif cur and b[0] - last[2] > 0.12 * max(last[3] - last[1], b[3] - b[1]):
                cur.append((None, " ", None))
        cur.append((i, c, b))
        if b and not c.isspace():
            last = b
    if cur:
        runs.append(cur)
    return runs


def settled(page):
    """[(place in page.chars, character, box)] with stray pieces put where they stand on the page. A PDF often stores a hat, a small fraction
    or a root after the sentence it belongs to."""
    runs = runs_of(page)
    real = lambda r: [x for x in r if x[2] and not x[1].isspace()]
    long_, short = [], []
    for r in runs:
        n = real(r)
        if n:
            (long_ if len(n) > 14 and re.search(r"[A-Za-z]{3}", "".join(x[1] for x in r)) else short).append((r, n))
    left = []
    for r, n in sorted(short, key=lambda x: (x[1][0][2][1], x[1][0][2][0])):
        x0, y0, x1, y1 = min(c[2][0] for c in n), min(c[2][1] for c in n), max(c[2][2] for c in n), max(c[2][3] for c in n)
        home = None
        if len(n) <= 12:
            for L in long_:
                m = [c for c in L[1] if c[2][2] - c[2][0] > 0]
                tall = sorted(c[2][3] - c[2][1] for c in m)[len(m) // 2]
                near = [c for c in m if min(abs(c[2][0] - x1), abs(x0 - c[2][2])) < 0.12]
                if not near:
                    continue
                top, low = min(c[2][1] for c in near), max(c[2][3] for c in near)
                if not (top - 0.9 * tall < (y0 + y1) / 2 < low + 0.4 * tall) or y1 - y0 > 3 * tall:
                    continue
                before = [k for k, c in enumerate(L[0]) if c[2] and not c[1].isspace() and c[2][0] < x0 + 0.3 * (x1 - x0) and (c[2][2] <= x0 + 0.5 * tall or n[0][1] in "\u02c6\u02dc\u00af\u02d9^~")]
                after = [c for c in m if c[2][0] >= x1 - 0.5 * tall]
                gap = before and (not after or min(c[2][0] for c in after) - max(L[0][k][2][2] for k in before) > 0.55 * (x1 - x0) or n[0][1] in "\u02c6\u02dc\u00af\u02d9^~")
                if gap:
                    far = abs(x0 - max(L[0][k][2][2] for k in before))
                    if home is None or far < home[2]:
                        home = L, max(before), far
        if home:
            L, k, _ = home
            L[0][k + 1:k + 1] = r
            L[1][:] = real(L[0])
        else:
            left.append(r)
    keep = {id(r) for r, _ in long_} | {id(r) for r in left}
    return [x for r in runs if id(r) in keep for x in r + [(None, "\n", None)]]
