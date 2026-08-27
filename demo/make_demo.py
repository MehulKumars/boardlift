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
