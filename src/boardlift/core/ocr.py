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
    _ok, b = cv2.imencode(".png", im)
    r = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11", "tsv"], input=b.tobytes(), capture_output=True, creationflags=NO_WINDOW, timeout=90)
    lines: dict[tuple, Line] = {}
    for row in csv.DictReader(io.StringIO(r.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        t = (row.get("text") or "").strip()
        if t and float(row.get("conf") or 0) > 40:
            lines.setdefault((row["block_num"], row["par_num"], row["line_num"]), []).append(Word(t, float(row["left"]), float(row["top"]), float(row["width"]), float(row["height"])))
    return list(lines.values())
