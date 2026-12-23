"""Draws the app's icon: a card with a check mark on ruled paper."""
import cairocffi as cairo
from PIL import Image
import io, sys


def draw(n):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, n, n); c = cairo.Context(s); c.scale(n / 64, n / 64)
    def box(x, y, w, h, r):
        c.new_sub_path(); c.arc(x + w - r, y + r, r, -1.5708, 0); c.arc(x + w - r, y + h - r, r, 0, 1.5708); c.arc(x + r, y + h - r, r, 1.5708, 3.1416); c.arc(x + r, y + r, r, 3.1416, 4.7124); c.close_path()
    box(2, 2, 60, 60, 13); c.set_source_rgb(.11, .392, .275); c.fill()
    c.save(); c.translate(32, 32); c.rotate(-.16); box(-19, -14, 36, 27, 3.5); c.set_source_rgba(.89, .94, .88, .45); c.fill(); c.restore()
    box(13, 19, 38, 28, 3.5); c.set_source_rgb(.98, .988, .97); c.fill()
    if n >= 32:
        c.set_source_rgb(.8, .86, .77); c.set_line_width(1.3)
        for y in (26, 40.5):
            c.move_to(18, y); c.line_to(29 if y > 30 else 46, y); c.stroke()
    c.set_source_rgb(.11, .392, .275); c.set_line_width(5 if n >= 32 else 6.5); c.set_line_cap(cairo.LINE_CAP_ROUND); c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.move_to(24, 34); c.line_to(30.5, 40); c.line_to(42, 27.5); c.stroke()
    b = io.BytesIO(); s.write_to_png(b); return Image.open(b).convert("RGBA")


sizes = (256, 128, 64, 48, 32, 24, 16)
ims = [draw(n) for n in sizes]
ims[0].save(sys.argv[1], format="ICO", append_images=ims[1:], sizes=[(n, n) for n in sizes])
ims[0].save(sys.argv[1].replace(".ico", ".png"))
