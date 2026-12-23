"""Finds build-up slides: pages that only repeat what the next page shows, with something added.

A page is skipped only when everything on it is also on the next page. Two ways to be sure of that:
  1. Nothing drawn on the page disappears on the next one, or
  2. every word and every picture is still there, and only an arrow or circle was taken away or something moved.
"""
import hashlib, re
from collections import Counter

WIDTH = 960            # pages are compared at this width
SPECKS = 12            # changed pixels that are only smoothing at the edge of a letter
STROKE = 800           # the most a removed arrow, circle or box outline may cover, of about 518,000 pixels


def ink(a):
    """Where something is drawn, whatever the background colour."""
    import cv2
    small = cv2.medianBlur(cv2.resize(a, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA), 31)
    return cv2.absdiff(a, cv2.resize(small, (a.shape[1], a.shape[0]))).max(2) > 40


def lost(a, b):
    """Pixels drawn on a that are empty on b."""
    import cv2, numpy as np
    if a.shape != b.shape:
        return np.ones(a.shape[:2], bool)
    near_b = cv2.dilate(ink(b).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    return ink(a) & (cv2.absdiff(a, b).max(2) > 40) & ~near_b


def letters(text):
    """Characters that carry meaning. Blanks to fill in ("apply ____.") and end punctuation don't."""
    return Counter(re.sub(r"[\s_?.,:;]+", "", text))


def facts(p, raw):
    """What PDFium knows about a page without drawing it."""
    w, h = p.get_size()
    tp = p.get_textpage()
    text = tp.get_text_bounded()
    boxes = [tp.get_rect(i) for i in range(tp.count_rects())]
    tp.close()
    pics = []
    for o in p.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
        l, b, r, t = o.get_bounds()
        try:
            key = hashlib.md5(bytes(o.get_data())).hexdigest()
        except Exception:
            key = ""
        pics.append((key, (l / w, 1 - t / h, r / w, 1 - b / h)))
    return {"letters": letters(text), "pics": pics, "words": [(l / w, 1 - t / h, r / w, 1 - b / h) for l, b, r, t in boxes]}


def area(gone, box, edge=0):
    H, W = gone.shape[:2]
    x0, y0, x1, y1 = box
    return slice(max(0, round(y0 * H) - edge), max(0, round(y1 * H)) + edge), slice(max(0, round(x0 * W) - edge), max(0, round(x1 * W)) + edge)


def still_there(pic, others, a, b):
    """The same picture, just moved. PowerPoint can reuse a picture with part of it cropped off or crossed out, so this looks at it."""
    key, box = pic
    size = lambda x: (x[2] - x[0], x[3] - x[1])
    here = a[area(a, box)]
    for k, other in others:
        if k and k == key and all(abs(p - q) < 0.01 for p, q in zip(size(box), size(other))):
            there = b[area(b, other)]
            h, w = min(here.shape[0], there.shape[0]), min(here.shape[1], there.shape[1])
            if h > 4 and w > 4 and lost(here[:h, :w], there[:h, :w]).sum() <= max(SPECKS, 0.03 * ink(here).sum()):
                return True
    return False


def repeats(fa, fb, a, b):
    """True if page a (facts fa, picture a) adds nothing to page b."""
    if fa["letters"] - fb["letters"]:
        return False
    gone = lost(a, b)
    if gone.sum() <= SPECKS:
        return True
    for pic in fa["pics"]:
        if gone[area(gone, pic[1])].sum() > SPECKS and not still_there(pic, fb["pics"], a, b):
            return False
    for box in fa["words"] + [x for _, x in fa["pics"]]:            # what is gone elsewhere can only be a line or shape
        gone[area(gone, box, 3)] = False
    return gone.sum() <= STROKE


def find(pdf, raw, lock, cancelled=lambda: False, progress=lambda i, n: None):
    """{page: the page that finishes it}, both counted from 0."""
    n, step, before = len(pdf), {}, None
    for i in range(n):
        if cancelled():
            return {}
        progress(i, n)
        with lock:
            p = pdf[i]
            now = facts(p, raw), p.render(scale=WIDTH / p.get_width()).to_numpy()[:, :, :3].copy()
            p.close()
        if before and repeats(before[0], now[0], before[1], now[1]):
            step[i - 1] = i
        before = now
    for i in sorted(step, reverse=True):            # follow the chain to the last step
        step[i] = step.get(step[i], step[i])
    return step
