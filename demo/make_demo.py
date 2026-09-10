"""Draws an original demo lecture (slides, handwriting, presenter) and encodes it to MP4.

Every problem Boardlift has to solve is in here on purpose: a presenter covering text, zooming and
panning over one slide, going back to an earlier slide, handwriting that is erased again, a title card.

    python demo/make_demo.py demo/plate-tectonics.mp4
"""
from __future__ import annotations

import argparse
import itertools
import math
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parent.parent / "src" / "boardlift" / "web" / "fonts"
W, H, SS = 1920, 1080, 2  # page size in world units, supersampling of the page bitmaps
GAP = 60
INK, RED, BLUE, GREEN = (28, 30, 38), (196, 48, 43), (34, 84, 190), (28, 128, 84)


def font(size: float, kind: str = "ui", weight: int = 400) -> ImageFont.FreeTypeFont:
    if kind == "hand":
        return ImageFont.truetype(str(FONTS / ("Kalam-Bold.ttf" if weight > 500 else "Kalam-Regular.ttf")), int(size * SS))
    f = ImageFont.truetype(str(FONTS / "Figtree.ttf"), int(size * SS))
    f.set_variation_by_axes([weight])
    return f


class Page:
    def __init__(self, bg=(255, 255, 255)):
        self.im = Image.new("RGB", (W * SS, H * SS), bg)
        self.d = ImageDraw.Draw(self.im)

    def text(self, x, y, s, size=26, weight=400, fill=INK, anchor="la", kind="ui"):
        self.d.text((x * SS, y * SS), s, font=font(size, kind, weight), fill=fill, anchor=anchor)

    def box(self, x, y, w, h, fill=None, outline=None, width=2, r=0):
        self.d.rounded_rectangle([x * SS, y * SS, (x + w) * SS, (y + h) * SS], r * SS, fill=fill, outline=outline, width=width * SS)

    def poly(self, pts, fill=None, outline=None, width=2):
        self.d.polygon([(x * SS, y * SS) for x, y in pts], fill=fill)
        if outline:
            self.line([*pts, pts[0]], outline, width)

    def line(self, pts, fill=INK, width=3):
        self.d.line([(x * SS, y * SS) for x, y in pts], fill=fill, width=int(width * SS), joint="curve")

    def arrow(self, a, b, fill=INK, width=5, head=16):
        self.line([a, b], fill, width)
        t = math.atan2(b[1] - a[1], b[0] - a[0])
        self.poly([b, (b[0] - head * math.cos(t - .45), b[1] - head * math.sin(t - .45)), (b[0] - head * math.cos(t + .45), b[1] - head * math.sin(t + .45))], fill)

    def bullets(self, x, y, items, size=25, gap=42, fill=INK):
        for s in items:
            self.d.ellipse([(x) * SS, (y + size * .42) * SS, (x + 8) * SS, (y + size * .42 + 8) * SS], fill=fill)
            for k, part in enumerate(s.split("\n")):
                self.text(x + 24, y + k * size * 1.28, part, size, fill=fill)
            y += gap + (s.count("\n") * size * 1.28)


def header(p: Page, title: str, color=(32, 74, 110)):
    p.box(60, 44, 1800, 78, color)
    p.text(90, 83, title, 38, 700, (255, 255, 255), "lm")


def page_layers() -> Page:
    p = Page()
    header(p, "1.  Inside the Earth")
    cx, cy = 430, 640
    for r, c in ((372, (122, 88, 62)), (350, (206, 98, 60)), (262, (236, 142, 62)), (170, (247, 188, 78)), (92, (255, 232, 150))):
        p.d.pieslice([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS], 180, 360, fill=c)
    p.line([(cx - 372, cy), (cx + 372, cy)], INK, 3)
    for s, r, dy in (("Crust", 361, 0), ("Mantle", 306, 0), ("Outer core", 216, 0), ("Inner core", 60, 0)):
        p.text(cx, cy - r + (22 if r > 200 else -14), s, 25 if r < 340 else 19, 700, (255, 255, 255) if r > 200 else INK, "mm")
    p.text(cx, cy + 40, "A slice from the surface to the centre", 22, 400, (96, 102, 114), "ma")
    x, y, cw = 900, 180, (230, 250, 420)
    rows = [("Layer", "Thickness", "What it is like"), ("Crust", "5 to 70 km", "Thin, cold, brittle rock"), ("Mantle", "2,900 km", "Hot rock that flows slowly"),
            ("Outer core", "2,200 km", "Liquid iron and nickel"), ("Inner core", "1,220 km radius", "Solid iron, as hot as the Sun's\nsurface")]
    for i, r in enumerate(rows):
        h = 96 if i == 4 else 70
        xx = x
        for w, s in zip(cw, r):
            p.box(xx, y, w, h, (220, 232, 240) if i == 0 else (250, 251, 253), (150, 164, 180), 2)
            for k, part in enumerate(s.split("\n")):
                p.text(xx + 18, y + (35 if h == 70 else 33 + k * 32), part, 24, 700 if i == 0 or w == cw[0] else 400, INK, "lm")
            xx += w
        y += h
    p.box(900, 590, 900, 150, (255, 244, 214), (214, 178, 92), 2, 8)
    p.text(926, 612, "Lithosphere", 27, 700)
    p.text(926, 652, "The crust plus the stiff top of the mantle. It is broken into", 24)
    p.text(926, 686, "about 15 large pieces: the tectonic plates.", 24)
    p.text(900, 790, "Remember", 27, 700, RED)
    p.bullets(904, 836, ["Plates float on the softer mantle below (asthenosphere).", "They move 2 to 10 cm a year, about as fast as nails grow.", "Oceanic crust is thin and dense; continental crust is thick and light.",
                         "Most earthquakes and volcanoes sit on plate edges."], 24, 46)
    return p


def page_boundaries() -> Page:
    p = Page((250, 250, 252))
    header(p, "2.  Three kinds of plate boundary", (60, 84, 60))
    cols = [("DIVERGENT", "Plates move apart", (222, 238, 224), ["Magma rises and cools\ninto new crust", "Makes mid-ocean ridges\nand rift valleys", "Example: Mid-Atlantic Ridge,\nEast African Rift"]),
            ("CONVERGENT", "Plates push together", (252, 230, 218), ["Dense plate sinks under\nthe other (subduction)", "Makes trenches, volcanoes\nand fold mountains", "Example: Himalaya, Andes,\nJapan"]),
            ("TRANSFORM", "Plates slide past", (222, 230, 246), ["No crust is made\nor destroyed", "Plates stick, then slip:\nstrong earthquakes", "Example: San Andreas Fault,\nNorth Anatolian Fault"])]
    for i, (t, sub, c, b) in enumerate(cols):
        x = 60 + i * 610
        p.box(x, 160, 580, 840, (255, 255, 255), (176, 184, 196), 2, 10)
        p.box(x, 160, 580, 70, c, (176, 184, 196), 2, 10)
        p.text(x + 290, 195, t, 29, 800, INK, "mm")
        p.text(x + 290, 262, sub, 25, 400, (84, 92, 106), "mm")
        y, g, m = 350, (176, 148, 112), (226, 112, 62)
        if i == 0:
            p.box(x + 40, y + 100, 500, 60, m)
            p.poly([(x + 40, y + 20), (x + 240, y + 20), (x + 262, y + 100), (x + 40, y + 100)], g, INK)
            p.poly([(x + 340, y + 20), (x + 540, y + 20), (x + 540, y + 100), (x + 318, y + 100)], g, INK)
            p.poly([(x + 262, y + 100), (x + 290, y + 34), (x + 318, y + 100)], m)
            p.arrow((x + 190, y + 60), (x + 80, y + 60), (255, 255, 255), 8, 24)
            p.arrow((x + 390, y + 60), (x + 500, y + 60), (255, 255, 255), 8, 24)
        elif i == 1:
            p.box(x + 40, y + 100, 500, 60, m)
            p.poly([(x + 40, y + 40), (x + 280, y + 40), (x + 400, y + 160), (x + 320, y + 160), (x + 240, y + 92), (x + 40, y + 92)], (112, 132, 150), INK)
            p.poly([(x + 286, y + 40), (x + 350, y - 24), (x + 400, y + 20), (x + 540, y + 20), (x + 540, y + 100), (x + 346, y + 100)], g, INK)
            p.arrow((x + 80, y + 66), (x + 190, y + 66), (255, 255, 255), 8, 24)
            p.arrow((x + 510, y + 60), (x + 410, y + 60), (255, 255, 255), 8, 24)
        else:
            p.poly([(x + 60, y + 10), (x + 520, y + 10), (x + 500, y + 74), (x + 40, y + 74)], g, INK)
            p.poly([(x + 80, y + 82), (x + 540, y + 82), (x + 520, y + 150), (x + 60, y + 150)], (150, 160, 128), INK)
            p.arrow((x + 330, y + 42), (x + 170, y + 42), (255, 255, 255), 8, 24)
            p.arrow((x + 240, y + 116), (x + 400, y + 116), (255, 255, 255), 8, 24)
        p.bullets(x + 44, 580, b, 25, 78)
    return p


def page_blank() -> Page:
    return Page((255, 255, 255))


def page_evidence() -> Page:
    p = Page()
    header(p, "4.  How do we know the plates move?", (96, 60, 92))
    items = [("1912", "Wegener", "Continents fit like\na jigsaw"), ("1950s", "Tharp, Heezen", "Map the ocean floor\nand its ridge"), ("1963", "Vine, Matthews", "Magnetic stripes on\nthe sea bed"), ("Today", "GPS", "Motion measured\nin millimetres")]
    p.line([(150, 240), (1770, 240)], (150, 120, 148), 5)
    for i, (a, b, c) in enumerate(items):
        x = 230 + i * 470
        p.d.ellipse([(x - 13) * SS, 227 * SS, (x + 13) * SS, 253 * SS], fill=(96, 60, 92))
        p.text(x, 200, a, 30, 800, (96, 60, 92), "mm")
        p.text(x, 284, b, 25, 700, INK, "ma")
        for k, s in enumerate(c.split("\n")):
            p.text(x, 320 + k * 31, s, 23, 400, (70, 76, 88), "ma")
    p.box(60, 440, 860, 560, (246, 240, 246), (190, 168, 188), 2, 10)
    p.text(90, 466, "Clues on land", 29, 700)
    p.bullets(96, 526, ["The same fossils in South America and Africa\n(Mesosaurus, Glossopteris)", "Matching rock layers and mountain chains on\nboth sides of the Atlantic", "Marks of old ice sheets in places that are\nhot today, such as India", "Coal in Antarctica, which needs warm swamps"], 25, 70)
    p.box(960, 440, 900, 560, (238, 244, 250), (164, 184, 206), 2, 10)
    p.text(990, 466, "Clues under the sea", 29, 700)
    p.bullets(996, 526, ["Crust is youngest at the ridge and older away from it", "Magnetic stripes are mirror images on each side", "Sediment is thin near the ridge and thick far away", "Deep trenches show where old crust sinks",
                         "Oldest ocean floor: about 180 million years", "Oldest continental rock: about 4 billion years"], 25, 70)
    return p


# ---------------------------------------------------------------- ink on top of the pages
class Ink:
    """Something written live: fades in left to right between t0 and t0+dur, can be erased at t1."""

    def __init__(self, page, t0, dur, box, img, mask, t1=None, highlight=False):
        self.page, self.t0, self.dur, self.box, self.img, self.mask, self.t1, self.highlight = page, t0, dur, box, img, mask, t1, highlight


def ink_text(page, t0, x, y, s, size=44, color=INK, dur=None, t1=None, weight=400):
    f = font(size, "hand", weight)
    lines = s.split("\n")
    w = max(int(f.getlength(q)) for q in lines) + 12
    h = int(size * SS * 1.45) * len(lines) + 10
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    for k, q in enumerate(lines):
        d.text((4, int(k * size * SS * 1.4)), q, font=f, fill=255)
    mask = np.asarray(m, np.float32) / 255
    return Ink(page, t0, dur or max(.8, len(s) * .075), (x * SS, y * SS), np.full((h, w, 3), color, np.float32), mask, t1)


def ink_shape(page, t0, draw, box, color=INK, dur=.8, t1=None):
    x, y, w, h = (int(v * SS) for v in box)
    m = Image.new("L", (w, h), 0)
    draw(ImageDraw.Draw(m), SS)
    return Ink(page, t0, dur, (x, y), np.full((h, w, 3), color, np.float32), np.asarray(m, np.float32) / 255, t1)


def ink_arrow(page, t0, a, b, color=INK, t1=None, width=5):
    x0, y0 = min(a[0], b[0]) - 24, min(a[1], b[1]) - 24
    w, h = abs(a[0] - b[0]) + 48, abs(a[1] - b[1]) + 48

    def go(d, s):
        p, q = ((a[0] - x0) * s, (a[1] - y0) * s), ((b[0] - x0) * s, (b[1] - y0) * s)
        d.line([p, q], 255, int(width * s))
        t = math.atan2(q[1] - p[1], q[0] - p[0])
        for k in (-.5, .5):
            d.line([q, (q[0] - 20 * s * math.cos(t + k), q[1] - 20 * s * math.sin(t + k))], 255, int(width * s))
    return ink_shape(page, t0, go, (x0, y0, w, h), color, .5, t1)


def ink_ring(page, t0, x, y, w, h, color=RED, t1=None):
    return ink_shape(page, t0, lambda d, s: d.ellipse([6 * s, 6 * s, (w - 6) * s, (h - 6) * s], outline=255, width=int(4.5 * s)), (x, y, w, h), color, .7, t1)


def ink_mark(page, t0, x, y, w, h=36, color=(255, 226, 92), t1=None):
    i = ink_shape(page, t0, lambda d, s: d.rounded_rectangle([0, 0, w * s - 1, h * s - 1], 6 * s, fill=200), (x, y, w, h), color, .9, t1)
    i.highlight = True
    return i


PAGES = [page_layers, page_boundaries, page_blank, page_evidence]
HANDWRITING = [
    # on slide 1
    ink_mark(0, 12, 922, 650, 640), ink_mark(0, 14, 922, 684, 440), ink_ring(0, 17, 1122, 258, 200, 60), ink_mark(0, 20, 924, 878, 330),
    # slide 3: the whiteboard
    ink_text(2, 46, 700, 50, "Why do plates move?", 62, INK, 2.2, weight=700),
    ink_arrow(2, 49, (880, 160), (480, 250)), ink_arrow(2, 49.6, (960, 160), (960, 250)), ink_arrow(2, 50.2, (1040, 160), (1440, 250)),
    ink_text(2, 51, 300, 270, "1. Slab pull", 48, RED, weight=700), ink_text(2, 53, 250, 350, "cold, heavy plate sinks\nand drags the rest along", 38),
    ink_text(2, 57, 800, 270, "2. Ridge push", 48, BLUE, weight=700), ink_text(2, 59, 770, 350, "new crust is high and hot,\nso it slides downhill", 38),
    ink_text(2, 63, 1330, 270, "3. Convection", 48, GREEN, weight=700), ink_text(2, 65, 1290, 350, "hot rock rises,\ncool rock sinks", 38),
    ink_text(2, 69, 250, 490, "strongest force!", 40, RED, weight=700), ink_ring(2, 71, 226, 478, 360, 80),
    # a worked example that gets erased again
    ink_text(2, 74, 250, 640, "Example: Atlantic is 5,000 km wide", 42, BLUE, 2.4, t1=93), ink_text(2, 78, 250, 710, "speed = 2.5 cm a year", 42, INK, t1=93.4),
    ink_text(2, 81, 250, 780, "time = 5,000 km / 2.5 cm = 200 million years", 42, INK, 3, t1=93.8), ink_ring(2, 86, 770, 772, 420, 74, RED, t1=94),
    ink_text(2, 96, 250, 660, "Plate sizes:", 46, INK, weight=700), ink_text(2, 98, 250, 735, "Pacific = largest", 40), ink_text(2, 100, 250, 800, "Juan de Fuca = one of the smallest", 40, dur=2),
    # slide 4
    ink_mark(3, 112, 120, 528, 520), ink_mark(3, 115, 1020, 666, 560), ink_text(3, 118, 700, 880, "Pangaea!", 50, RED, weight=700), ink_ring(3, 120, 1000, 800, 590, 60),
]
# (time, page, zoom, centre x, centre y): the camera eases between these
CAMERA = [(0, -1, 1, 960, 540), (4, -1, 1, 960, 540), (4.01, 0, 1, 960, 540), (9, 0, 1, 960, 540), (10, 0, 1.6, 1290, 720), (22, 0, 1.6, 1290, 720), (23, 0, 1, 960, 540), (27, 0, 1, 960, 540),
          (28, 1, 1, 960, 540), (43, 1, 1, 960, 540), (44.2, 2, 1, 960, 540), (72.5, 2, 1, 960, 540), (73.5, 2, 1.25, 820, 660), (92, 2, 1.25, 820, 660), (102, 2, 1.25, 820, 660), (103, 2, 1, 960, 540), (105, 2, 1, 960, 540),
          (106.2, 3, 1, 960, 540), (124, 3, 1, 960, 540), (125.5, 1, 1, 960, 540), (132, 1, 1, 960, 540), (133.5, 3, 1, 960, 540), (140, 3, 1, 960, 540)]
LENGTH = 140.0
# (time, horizontal shift, arm raise): the presenter leans left now and then, which is when hidden words show
PRESENTER = [(0, 0, 0), (12, 0, .2), (16, -30, .9), (20, 10, 0), (30, 0, .3), (34, -300, .8), (37, -300, .2), (40, 0, 0), (60, 10, .4), (80, 30, .7), (90, 0, 0), (109, 0, .2), (113, -360, .5), (117, -360, .9), (121, 0, .1), (130, 20, .5), (140, 0, 0)]


def ease(a, b, u):
    u = min(max(u, 0), 1)
    u = u * u * (3 - 2 * u)
    return a + (b - a) * u


def at(track, t):
    for a, b in itertools.pairwise(track):
        if a[0] <= t <= b[0]:
            u = (t - a[0]) / max(b[0] - a[0], 1e-6)
            return [ease(p, q, u) for p, q in zip(a[1:], b[1:])]
    return list(track[-1][1:])


def presenter(t: float, dx: float, arm: float) -> np.ndarray:
    """A friendly cartoon teacher in an office chair, RGBA, 620x600."""
    s = 2
    im = Image.new("RGBA", (620 * s, 600 * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    sway, nod = 5 * math.sin(t * 1.3), 4 * math.sin(t * 2.1)

    def e(x, y, rx, ry, c):
        d.ellipse([(x - rx) * s, (y - ry) * s, (x + rx) * s, (y + ry) * s], fill=c)
    hoodie, dark, skin, shade, hair = (52, 66, 92), (40, 52, 74), (201, 148, 112), (178, 126, 94), (38, 30, 30)
    cx = 320 + sway
    d.rounded_rectangle([168 * s, 190 * s, 474 * s, 620 * s], 46 * s, fill=(34, 36, 42))
    d.polygon([(x * s, y * s) for x, y in [(cx - 150, 620), (cx - 138, 420), (cx - 70, 344), (cx + 70, 344), (cx + 138, 420), (cx + 150, 620)]], fill=hoodie)
    e(cx - 98, 420, 60, 74, hoodie)
    e(cx + 98, 420, 60, 74, hoodie)
    d.rectangle([(cx - 28) * s, 290 * s, (cx + 28) * s, 366 * s], fill=shade)
    d.polygon([(x * s, y * s) for x, y in [(cx - 54, 346), (cx, 400), (cx + 54, 346), (cx + 40, 336), (cx, 372), (cx - 40, 336)]], fill=dark)
    hx, hy = cx + sway * .6, 226 + nod
    e(hx, hy - 22, 88, 92, hair)
    e(hx - 74, hy + 8, 14, 20, shade)
    e(hx + 74, hy + 8, 14, 20, shade)
    e(hx, hy + 8, 72, 86, skin)
    d.pieslice([(hx - 82) * s, (hy - 112) * s, (hx + 82) * s, (hy + 20) * s], 180, 360, fill=hair)
    for k in (-27, 27):
        e(hx + k, hy + 6, 15, 15, (250, 250, 250))
        e(hx + k + 2, hy + 8, 6, 7, (40, 34, 34))
        d.ellipse([(hx + k - 22) * s, (hy - 16) * s, (hx + k + 22) * s, (hy + 28) * s], outline=(34, 34, 40), width=4 * s)
    d.line([(hx - 6) * s, (hy + 5) * s, (hx + 6) * s, (hy + 5) * s], fill=(34, 34, 40), width=4 * s)
    op = 5 + 7 * abs(math.sin(t * 5.3))
    e(hx, hy + 52, 18, op, (122, 48, 48))
    ax, ay = cx - 150 - 60 * arm, 500 - 190 * arm
    d.line([((cx - 126) * s, 440 * s), ((cx - 178) * s, 540 * s), (ax * s, ay * s)], fill=hoodie, width=62 * s, joint="curve")
    e(cx - 178, 540, 31, 31, hoodie)
    e(ax, ay, 33, 33, skin)
    for k in range(4):
        a = math.radians(-120 + k * 22)
        d.line([(ax * s, ay * s), ((ax + 50 * math.cos(a)) * s, (ay + 50 * math.sin(a)) * s)], fill=skin, width=15 * s)
    return np.asarray(im.resize((620, 600), Image.LANCZOS), np.float32)


def title_card() -> np.ndarray:
    im = Image.new("RGB", (W * SS, H * SS), (18, 22, 30))
    d = ImageDraw.Draw(im)
    d.text((W * SS / 2, H * SS / 2 - 70), "PLATE TECTONICS", font=font(112, weight=900), fill=(255, 255, 255), anchor="mm")
    d.text((W * SS / 2, H * SS / 2 + 110), "Earth science in one lesson", font=font(44), fill=(255, 214, 92), anchor="mm")
    return np.asarray(im, np.float32)


def render(out: Path, fps: int = 12, scale: float = 1.0, presenter_on: bool = True, length: float = LENGTH):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    base = [np.asarray(p().im, np.float32) for p in PAGES]
    card = title_card()
    vw, vh = int(W * scale) // 2 * 2, int(H * scale) // 2 * 2
    out.parent.mkdir(parents=True, exist_ok=True)
    px = subprocess.Popen([ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{vw}x{vh}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                           "-pix_fmt", "yuv420p", "-g", str(fps * 4), "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    cache: dict[int, tuple[tuple, np.ndarray]] = {}

    def page(i: int, t: float) -> np.ndarray:
        live = tuple((k, round(min(max((t - n.t0) / n.dur, 0), 1), 3)) for k, n in enumerate(HANDWRITING) if n.page == i and n.t0 <= t and (n.t1 is None or t < n.t1))
        if i in cache and cache[i][0] == live:
            return cache[i][1]
        a = base[i].copy()
        for k, u in live:
            n = HANDWRITING[k]
            h, w = n.mask.shape
            x, y = int(n.box[0]), int(n.box[1])
            w2 = min(int(w * u) + 1, w)
            r, m = a[y:y + h, x:x + w2], n.mask[: a.shape[0] - y, :w2, None]
            c = n.img[: r.shape[0], :w2]
            r[:] = r * (1 - m) + (r * c / 255 if n.highlight else c) * m
        cache[i] = (live, a)
        return a

    total = int(length * fps)
    for f in range(total):
        t = f / fps
        i, zoom, cx, cy = at(CAMERA, t)
        if i < 0:
            frame = cv2.resize(card, (vw, vh), interpolation=cv2.INTER_AREA)
        else:
            # pages sit under each other like in a PDF viewer; a fractional page index scrolls between them
            lo, hi = math.floor(i + 1e-6), math.ceil(i - 1e-6)
            vis = np.full((vh, vw, 3), (46, 50, 58), np.float32)
            for k in {max(0, min(lo, 3)), max(0, min(hi, 3))} | ({1, 2} if hi - lo == 0 and lo not in (0, 1, 2, 3) else set()):
                oy = (k - i) * (H + GAP)
                f_ = zoom * vw / W
                M = np.float32([[f_ / SS, 0, vw / 2 - cx * f_], [0, f_ / SS, vh / 2 - (cy - oy) * f_]])
                src = page(k, t)
                if f_ / SS < .75:
                    src = cv2.resize(src, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
                    M[:, :2] *= 2
                part = cv2.warpAffine(src, M, (vw, vh), flags=cv2.INTER_LINEAR, borderValue=(-1, -1, -1))
                ok = part[..., 0] >= 0
                vis[ok] = part[ok]
            frame = vis
            if presenter_on:
                dx, arm = at(PRESENTER, t)
                q = presenter(t, dx, arm)
                q = cv2.resize(q, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale != 1 else q
                x0, y0 = int((1270 + dx) * scale), vh - q.shape[0]
                x1 = min(vw, x0 + q.shape[1])
                r = frame[y0:, x0:x1]
                al = q[:, : x1 - x0, 3:] / 255
                r[:] = r * (1 - al) + q[:, : x1 - x0, :3] * al
        px.stdin.write(np.clip(frame, 0, 255).astype(np.uint8).tobytes())
        if f % (fps * 10) == 0:
            print(f"\r{t:5.0f} / {length:.0f} s", end="", file=sys.stderr)
    px.stdin.close()
    if px.wait():
        raise SystemExit("ffmpeg failed")
    print(file=sys.stderr)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path, nargs="?", default=Path("demo/plate-tectonics.mp4"))
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--scale", type=float, default=1.0, help="1.0 is 1920x1080")
    ap.add_argument("--length", type=float, default=LENGTH)
    ap.add_argument("--no-presenter", action="store_true")
    a = ap.parse_args()
    render(a.out, a.fps, a.scale, not a.no_presenter, a.length)
