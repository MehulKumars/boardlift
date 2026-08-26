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
