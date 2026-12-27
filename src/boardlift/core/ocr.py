"""Reads text from pages so the PDF can be searched. Uses what the PC already has: Windows OCR, or Tesseract."""

from __future__ import annotations

import csv
import functools
import io
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass

import cv2
import numpy as np

from .rgb import top

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_lock = threading.Lock()  # the Windows engine returns nothing when two threads use it at once


@dataclass
class Word:
    text: str
    x: float
    y: float
    w: float
    h: float


Line = list[Word]


@functools.cache
def engine() -> str:
    if sys.platform == "win32":
        try:
            if _windows() is not None:
                return "windows"
        except Exception:
            pass
    return "tesseract" if shutil.which("tesseract") else "none"


@functools.cache
def _windows():
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine

    return OcrEngine.try_create_from_user_profile_languages() or OcrEngine.try_create_from_language(Language("en-US"))


def read(im: np.ndarray) -> list[Line]:
    """Lines of words with their boxes in pixels of `im`. Empty when no engine is available."""
    try:
        e = engine()
        if e == "windows":
            with _lock:
                return _read_windows(im)
        if e == "tesseract":
            return _read_tesseract(im)
    except Exception:  # text search is a bonus; never lose a PDF over it
        return []
    return []


def _read_windows(im: np.ndarray) -> list[Line]:
    import asyncio

    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    h, w = im.shape[:2]
    f = min(1.0, OcrEngine.max_image_dimension / max(h, w))
    if f < 1:
        im = cv2.resize(im, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    a = cv2.cvtColor(im, cv2.COLOR_BGR2BGRA)
    d = DataWriter()
    d.write_bytes(a.tobytes())
    bmp = SoftwareBitmap.create_copy_from_buffer(d.detach_buffer(), BitmapPixelFormat.BGRA8, a.shape[1], a.shape[0])

    async def go():
        return await _windows().recognize_async(bmp)

    res = asyncio.run(go())
    return [[Word(x.text, x.bounding_rect.x / f, x.bounding_rect.y / f, x.bounding_rect.width / f, x.bounding_rect.height / f) for x in ln.words] for ln in res.lines]


def _read_tesseract(im: np.ndarray) -> list[Line]:
    lines = _tesseract(im, 11)
    for x, y, w, h in _bars(im):
        # Tesseract passes over light text on a coloured bar, which is how most slides write their heading
        pad = max(4, h // 5)
        bar = cv2.copyMakeBorder(255 - top(im[y : y + h, x : x + w]), pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        got = [[Word(q.text, q.x - pad + x, q.y - pad + y, q.w, q.h) for q in ln] for ln in _tesseract(cv2.normalize(bar, None, 0, 255, cv2.NORM_MINMAX), 7)]
        if got:
            lines = [ln for ln in lines if not all(x <= q.x + q.w / 2 <= x + w and y <= q.y + q.h / 2 <= y + h for q in ln)] + got
    return lines


def _tsv(png: bytes, mode: int) -> str:
    r = subprocess.run(["tesseract", "stdin", "stdout", "--psm", str(mode), "tsv"], input=png, capture_output=True, creationflags=NO_WINDOW, timeout=90)
    return r.stdout.decode("utf-8", "replace")


def _tesseract(im: np.ndarray, mode: int) -> list[Line]:
    _ok, b = cv2.imencode(".png", im)
    lines: dict[tuple, Line] = {}
    for row in csv.DictReader(io.StringIO(_tsv(b.tobytes(), mode)), delimiter="\t", quoting=csv.QUOTE_NONE):
        t = (row.get("text") or "").strip()
        if t and float(row.get("conf") or 0) > 40:
            lines.setdefault((row["block_num"], row["par_num"], row["line_num"]), []).append(Word(t, float(row["left"]), float(row["top"]), float(row["width"]), float(row["height"])))
    return list(lines.values())


def _bars(im: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Wide dark bars with a line of light text on them."""
    h, w = im.shape[:2]
    f = max(1.0, w / 640)
    g = cv2.cvtColor(cv2.resize(im, (round(w / f), max(1, round(h / f))), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    if np.median(g) < 110:  # a dark board is no bar, and is read well as it is
        return []
    n, _, st, _ = cv2.connectedComponentsWithStats((cv2.medianBlur(g, 9) < 140).astype(np.uint8), connectivity=4)
    out = []
    for x, y, bw, bh, a in st[1:n]:
        if bw > 0.25 * g.shape[1] and 12 <= bh <= 0.17 * g.shape[0] and a > 0.75 * bw * bh and (g[y : y + bh, x : x + bw] > 185).mean() > 0.004:
            out.append((int(x * f), int(y * f), int(bw * f), int(bh * f)))
    return sorted(out, key=lambda b: b[1])[:6]


def title(lines: list[Line], w: int, h: int) -> str:
    """The most heading-like line: large and near the top."""
    if not readable(lines):
        return ""
    mid = float(np.median([x.h for ln in lines for x in ln]))
    best, top, lost = "", 0.0, 0.0
    for ln in lines:
        t = " ".join(x.text for x in ln).strip(_TRIM)
        letters = sum(c.isalpha() for c in t)
        if letters < 4 or len(t) > 70 or letters < 0.55 * len(t.replace(" ", "")):
            continue
        size = float(np.median([x.h for x in ln]))
        y = min(x.y for x in ln) / h
        words = [x.strip(_EDGE) for x in t.split() if sum(c.isalpha() for c in x) > 1]
        # headings are larger than the text, or sit right at the top
        if not words or not (size > 1.16 * mid or (y < 0.16 and size > 0.92 * mid)):
            continue
        if len(words) == 1 and (len(words[0]) < 5 or sum(c in "aeiouyAEIOUY" for c in words[0]) < 0.25 * len(words[0])):
            continue
        score = size / h * max(0.15, 1 - 1.5 * y) * min(1.0, 0.6 + 0.1 * len(words))
        start = next((c for c in t if c.isalpha()), "a")
        if start.islower() or any(_odd(x) or (len(x) > 2 and not _WORD.fullmatch(x)) for x in words):
            lost = max(lost, score)  # the line is cut off or misread; no title is better than a wrong one
            continue
        if score > top:
            best, top = t, score
    if lost > 1.25 * top:
        return ""
    if best.isupper() and len(best) > 5:
        best = " ".join(x if len(x) <= 4 and x not in _SMALL else x.capitalize() if x not in _SMALL else x.lower() for x in best.split())
        best = best[:1].upper() + best[1:]
    return best


def readable(lines: list[Line]) -> bool:
    """Print is read almost perfectly, handwriting comes out as a mix of odd tokens. Works without a dictionary."""
    words = [w.text.strip(_EDGE) for ln in lines for w in ln]
    words = [w for w in words if sum(c.isalpha() for c in w) >= 3]
    fine = sum(bool(_WORD.fullmatch(w)) and not _odd(w) for w in words)
    return fine >= 3 and fine / len(words) > (0.86 if len(words) > 12 else 0.75)


_EDGE = "().,:;!?-\"'" + "".join(map(chr, (0x2013, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022)))
_TRIM = _EDGE.replace("?", "").replace("!", "").replace(")", "") + " *|_~"
_WORD = re.compile(r"(?:[A-Z]?[a-z]+|[A-Z]+s?)(?:[-/'&](?:[A-Z]?[a-z]+|[A-Z]+))*")


def _odd(w: str) -> bool:
    """Capitals in the middle of a word, accents next to capitals, no vowel at all: signs of misread handwriting."""
    a = "".join(c for c in w if c.isalpha())
    if len(a) < 2 or a.isupper() or (a.endswith("s") and a[:-1].isupper()):
        return False
    if not any(c in "aeiouyAEIOUY" for c in a) and a.isascii() and len(a) > 3:
        return True
    return sum(c.isupper() for c in a[1:]) > 1 or (any(c.isupper() for c in a[1:]) and not a.isascii())


_SMALL = {"OF", "THE", "AND", "IN", "ON", "TO", "FOR", "A", "AN", "BY", "VS", "IS", "AT", "WITH", "FROM", "OR", "AS"}
