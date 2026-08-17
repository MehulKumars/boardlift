"""Writes the finished PDF: one page per board, contents, bookmarks, links back to the video and searchable text."""

from __future__ import annotations

import functools
import io
import os
import re
import tempfile
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from . import ocr
from .job import Job, UserError
from .model import Page, Project, replace

FONTS = Path(__file__).resolve().parent.parent / "web" / "fonts"
PAPER = {"a4": (841.89, 595.28), "letter": (792.0, 612.0), "screen": (960.0, 540.0)}


@dataclass
class Layout:
    paper: str = "a4"  # a4 | letter | screen
    per_page: int = 1  # 1 | 2 | 4
    cover: bool = True
    contents: bool = True
    times: bool = True
    notes: bool = True  # say where text stayed covered
    search: bool = True
    quality: str = "normal"  # small | normal | print

    @classmethod
    def of(cls, d: dict[str, Any] | None) -> Layout:
        ok = {f.name for f in fields(cls)}
        o = cls(**{k: v for k, v in (d or {}).items() if k in ok})
        o.paper = o.paper if o.paper in PAPER else "a4"
        o.per_page = o.per_page if o.per_page in (1, 2, 4) else 1
        o.quality = o.quality if o.quality in ("small", "normal", "print") else "normal"
        return o


def clock(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def moment(url: str, t: float) -> str:
    """A link that opens the video at this second, where the site supports it."""
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/)([\w-]{11})", url)
    if m:
        return f"https://www.youtube.com/watch?v={m[1]}&t={int(t)}s"
    if "vimeo.com" in url:
        return f"{url.split('#')[0]}#t={int(t)}s"
    return ""


def picture(root: Path, pg: Page) -> np.ndarray:
    im = cv2.imread(str(root / "pages" / pg.file))
    if im is None:
        raise UserError(f'The picture for "{pg.title}" is missing. Run this video again.')
    if pg.crop:
        h, w = im.shape[:2]
        x0, y0, x1, y1 = pg.crop
        im = im[int(y0 * h) : max(int(y0 * h) + 8, int(y1 * h)), int(x0 * w) : max(int(x0 * w) + 8, int(x1 * w))]
    return im
